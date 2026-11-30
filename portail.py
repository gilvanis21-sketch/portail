"""Portail de rendez-vous MediSud.

Les patients des quatre sites y reservent, deplacent et annulent leurs
consultations. C'est l'application fil rouge du module : la meme sert en
seance 1 (deux instances derriere HAProxy), en seance 3 (image Docker),
en seance 4 (Deployment Kubernetes), puis en seances 5 et 6 (chaine de
construction et durcissement).

Trois points d'entree structurent tout le module :

    GET /          la page de prise de rendez-vous
    GET /vivant    sonde de VIVACITE      -- ne teste AUCUNE dependance
    GET /sante     sonde de DISPONIBILITE -- teste la base, 503 si injoignable

La distinction entre les deux sondes est le sujet du scenario C de la seance 1
et celui des deux sondes Kubernetes de la seance 4. Ne la supprimez pas en
"simplifiant" le code.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import secrets

from flask import Flask, jsonify, make_response, render_template, request

from base import db
from cache import cache
from paniers import paniers

logging.basicConfig(
    level=os.environ.get("NIVEAU_JOURNAL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
LOG = logging.getLogger("portail")

# Le nom de l'instance : c'est lui qui prouve la repartition de charge. En
# seance 1 il vaut portail-a / portail-b ; en seance 4, le nom du pod.
INSTANCE = os.environ.get("INSTANCE", "portail-local")
VERSION = os.environ.get("VERSION", "1.0")

SITES = ("Montpellier", "Marseille", "Toulouse", "Perpignan")
PRATICIENS = (
    "Dr Ferrand",
    "Dr Nahmani",
    "Dr Oliveira",
    "Dr Bastide",
    "Dr Kessler",
    "Dr Lavigne",
)
HEURES = ("08:30", "09:00", "09:30", "10:00", "14:00", "14:30", "15:00", "15:30")

COOKIE_PANIER = "panier_rdv"
CHAMPS_PANIER = ("patient", "site", "praticien", "date_rdv", "heure_rdv", "motif")
CHAMPS_OBLIGATOIRES = ("patient", "site", "praticien", "date_rdv", "heure_rdv")

# Le rendez-vous en cours de saisie vit dans `paniers` : un etat LOCAL A
# L'INSTANCE (voir paniers.py). C'est un choix pedagogique, pas un oubli : en
# seance 1 etape 4, le repartiteur envoie une requete sur deux a l'autre
# instance, qui ne connait pas ce panier. C'est ce qui motive les sessions
# collantes -- et la piste bonus qui consiste a deplacer cet etat dans Redis
# pour rendre l'application sans etat.

app = Flask(__name__)


# ---------------------------------------------------------------------------
# Les sondes
# ---------------------------------------------------------------------------


@app.get("/vivant")
def vivant():
    """Sonde de vivacite : repond 200 tant que le processus tourne.

    Elle ne teste RIEN d'autre, et c'est tout l'interet : branchee sur une
    livenessProbe, elle ne declenche un redemarrage que si le processus est
    reellement bloque. Si elle testait la base, une panne de base ferait
    redemarrer en boucle des instances parfaitement saines (seance 4, bonus 1).
    """
    return {"statut": "vivant", "instance": INSTANCE, "version": VERSION}, 200


@app.get("/sante")
def sante():
    """Repond 200 seulement si le service peut VRAIMENT servir."""
    # <<< SANTE_A_COMPLETER (seance 1, etape 2 : corps retire dans l'archive etudiante)
    try:
        db.execute("SELECT 1")
    except Exception as erreur:  # noqa: BLE001 -- toute panne de base compte
        LOG.warning("sonde /sante : base injoignable (%s)", erreur)
        return {
            "statut": "degrade",
            "base": "injoignable",
            "instance": INSTANCE,
        }, 503
    return {
        "statut": "ok",
        "base": "ok",
        "cache": cache.etat(),
        "instance": INSTANCE,
        "version": VERSION,
    }, 200
    # >>> SANTE_A_COMPLETER


# ---------------------------------------------------------------------------
# La page de prise de rendez-vous
# ---------------------------------------------------------------------------

@app.get("/")
def accueil():
    erreur_base = None
    total = 0
    prochains: list[dict] = []
    try:
        total = compter_rendez_vous()
        prochains = lister_rendez_vous(limite=8)
    except Exception as erreur:  # noqa: BLE001
        erreur_base = str(erreur)
        LOG.error("page d'accueil : base injoignable (%s)", erreur)

    page = render_template(
        "index.html",
        instance=INSTANCE,
        version=VERSION,
        moteur=db.moteur,
        etat_cache=cache.etat(),
        sites=SITES,
        praticiens=PRATICIENS,
        heures=HEURES,
        creneaux=creneaux_disponibles(),
        total=total,
        prochains=prochains,
        erreur_base=erreur_base,
        aujourdhui=dt.date.today().isoformat(),
    )
    return (page, 503) if erreur_base else (page, 200)


# ---------------------------------------------------------------------------
# Les rendez-vous
# ---------------------------------------------------------------------------


@app.post("/rdv")
def poster_rdv():
    """Saisie d'un rendez-vous, en une ou plusieurs etapes.

    Tant que ``confirmer`` n'est pas envoye, la saisie reste dans le panier en
    memoire de CETTE instance. Le champ ``panier_connu`` de la reponse dit si
    l'instance qui repond connaissait deja ce panier : c'est le releve de
    l'etape 4 de la seance 1.
    """
    donnees = request.form.to_dict() or (request.get_json(silent=True) or {})
    jeton_recu = paniers.jeton_valide(request.cookies.get(COOKIE_PANIER))
    jeton = jeton_recu or secrets.token_hex(8)

    panier = paniers.lire(jeton) if jeton_recu else None
    panier_connu = panier is not None
    panier = panier or {}

    for champ in CHAMPS_PANIER:
        valeur = str(donnees.get(champ, "")).strip()
        if valeur:
            panier[champ] = valeur

    # Ecrit AVANT la confirmation : si celle-ci echoue sur un champ manquant,
    # le patient ne resaisit pas tout.
    paniers.ecrire(jeton, panier)

    if donnees.get("confirmer") or str(donnees.get("etape", "")) == "fin":
        return confirmer(jeton, panier, panier_connu)

    corps = {
        "statut": "en_cours",
        "etape": str(donnees.get("etape", "")),
        "instance": INSTANCE,
        "panier_connu": panier_connu,
        "panier": panier,
        "manquants": [c for c in CHAMPS_OBLIGATOIRES if not panier.get(c)],
    }
    if not panier_connu and jeton_recu:
        corps["avertissement"] = (
            "panier inconnu de cette instance : il est en memoire de processus, "
            "et le repartiteur vous a envoye ailleurs"
        )
    reponse = make_response(jsonify(corps), 200)
    reponse.set_cookie(COOKIE_PANIER, jeton, httponly=True, samesite="Lax")
    return reponse


def confirmer(jeton: str, panier: dict[str, str], panier_connu: bool):
    """Verifie le panier et l'ecrit en base."""
    manquants = [champ for champ in CHAMPS_OBLIGATOIRES if not panier.get(champ)]
    if manquants:
        return {
            "statut": "incomplet",
            "instance": INSTANCE,
            "panier_connu": panier_connu,
            "manquants": manquants,
        }, 400

    try:
        date_rdv = dt.date.fromisoformat(panier["date_rdv"])
    except ValueError:
        return {
            "statut": "invalide",
            "instance": INSTANCE,
            "detail": "date_rdv attendue au format AAAA-MM-JJ",
        }, 400

    if date_rdv < dt.date.today():
        return {
            "statut": "invalide",
            "instance": INSTANCE,
            "detail": "un rendez-vous ne se prend pas dans le passe",
        }, 400

    if panier["site"] not in SITES:
        return {
            "statut": "invalide",
            "instance": INSTANCE,
            "detail": f"site inconnu : {panier['site']}",
        }, 400

    try:
        identifiant = db.inserer(
            "INSERT INTO rendez_vous (patient, site, praticien, date_rdv, "
            "heure_rdv, motif) VALUES (%s, %s, %s, %s, %s, %s)",
            (
                panier["patient"],
                panier["site"],
                panier["praticien"],
                date_rdv.isoformat(),
                panier["heure_rdv"],
                panier.get("motif", ""),
            ),
        )
    except Exception as erreur:  # noqa: BLE001
        LOG.error("enregistrement impossible : %s", erreur)
        return {
            "statut": "degrade",
            "base": "injoignable",
            "instance": INSTANCE,
        }, 503

    paniers.oublier(jeton)
    cache.ecrire("creneaux", "", duree=1)  # le calcul suivant sera refait
    LOG.info("rendez-vous %s enregistre par %s", identifiant, INSTANCE)
    reponse = make_response(
        jsonify(
            {
                "statut": "enregistre",
                "id": identifiant,
                "instance": INSTANCE,
                "panier_connu": panier_connu,
                "rendez_vous": {**panier, "date_rdv": date_rdv.isoformat()},
            }
        ),
        201,
    )
    reponse.set_cookie(COOKIE_PANIER, "", expires=0)
    return reponse


@app.get("/rdv")
def lister():
    try:
        return {
            "instance": INSTANCE,
            "total": compter_rendez_vous(),
            "derniers": lister_rendez_vous(limite=int(request.args.get("limite", 10))),
        }, 200
    except Exception as erreur:  # noqa: BLE001
        LOG.error("lecture impossible : %s", erreur)
        return {"statut": "degrade", "base": "injoignable", "instance": INSTANCE}, 503


@app.get("/creneaux")
def creneaux():
    return {"instance": INSTANCE, "creneaux": creneaux_disponibles()}, 200


# ---------------------------------------------------------------------------
# Le metier, en quatre fonctions
# ---------------------------------------------------------------------------


def compter_rendez_vous() -> int:
    lignes = db.execute("SELECT count(*) FROM rendez_vous", lecture=True)
    return int(lignes[0][0]) if lignes else 0


def lister_rendez_vous(limite: int = 10) -> list[dict]:
    limite = max(1, min(limite, 50))
    lignes = db.execute(
        "SELECT id, patient, site, praticien, date_rdv, heure_rdv "
        "FROM rendez_vous ORDER BY id DESC LIMIT %s",
        (limite,),
        lecture=True,
    )
    return [
        {
            "id": ligne[0],
            "patient": ligne[1],
            "site": ligne[2],
            "praticien": ligne[3],
            "date_rdv": str(ligne[4]),
            "heure_rdv": ligne[5],
        }
        for ligne in lignes or []
    ]


def creneaux_disponibles() -> list[dict]:
    """Les creneaux ouverts des sept prochains jours.

    Le calcul est volontairement un peu couteux : c'est lui qui justifie le
    cache Redis. En cas de panne du cache, on recalcule -- sans erreur.
    """
    en_cache = cache.lire("creneaux")
    if en_cache:
        try:
            return json.loads(en_cache)
        except ValueError:
            LOG.warning("cache illisible pour les creneaux, recalcul")

    aujourdhui = dt.date.today()
    jours = [aujourdhui + dt.timedelta(days=n) for n in range(1, 8)]
    jours = [jour for jour in jours if jour.weekday() < 5]

    pris: set[tuple[str, str, str]] = set()
    try:
        lignes = db.execute(
            "SELECT site, date_rdv, heure_rdv FROM rendez_vous WHERE date_rdv >= %s",
            (aujourdhui.isoformat(),),
            lecture=True,
        )
        pris = {(ligne[0], str(ligne[1]), ligne[2]) for ligne in lignes or []}
    except Exception as erreur:  # noqa: BLE001
        LOG.warning("creneaux calcules sans la base (%s)", erreur)

    resultat = [
        {"site": site, "date_rdv": jour.isoformat(), "libres": libres}
        for site in SITES
        for jour in jours
        if (
            libres := [
                heure for heure in HEURES if (site, jour.isoformat(), heure) not in pris
            ]
        )
    ]
    cache.ecrire("creneaux", json.dumps(resultat), duree=30)
    return resultat


# ---------------------------------------------------------------------------
# Amorcage
# ---------------------------------------------------------------------------


def amorcer() -> None:
    """Verifie le schema au demarrage, sans empecher l'application de demarrer.

    Si la base n'est pas encore prete -- le cas exact de la seance 3 quand
    ``depends_on`` n'attend pas la sante de PostgreSQL -- la ligne ci-dessous
    apparait dans les journaux et les premieres requetes echouent en 503.
    Elle NE reessaie PAS : rendre l'application patiente est la piste bonus 3
    de la seance 3.
    """
    try:
        db.initialiser_schema()
    except Exception as erreur:  # noqa: BLE001
        LOG.error(
            "ATTENTION base injoignable au demarrage (%s) -- "
            "l'application demarre quand meme et repondra 503 sur /sante",
            erreur,
        )


amorcer()


if __name__ == "__main__":
    # Pour une mise au point locale seulement. En seance, c'est gunicorn qui
    # sert l'application : gunicorn --bind 0.0.0.0:8000 --workers 2 portail:app
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
# test cache 1
# test cache 2
