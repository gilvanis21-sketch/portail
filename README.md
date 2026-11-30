# Portail de rendez-vous — MédiSud

> Application fil rouge du module *DevOps, conteneurisation et chaîne de
> déploiement* (B4). La même application traverse les six séances : deux
> instances derrière HAProxy (S1), base sauvegardée et répliquée (S2), image
> Docker (S3), déploiement Kubernetes (S4), pipeline GitHub Actions (S5),
> durcissement (S6).

Ce `README` est volontairement écrit selon les six rubriques exigées à la
séance 6 : il sert de modèle.

---

## 1. À quoi sert ce service

Les patients des quatre sites de MédiSud (Montpellier, Marseille, Toulouse,
Perpignan) y réservent leurs consultations. Criticité **élevée** au catalogue :
RTO 1 h, RPO 15 min. Quand il tombe, les quatre standards téléphoniques
saturent.

| Composant | Technologie | Port |
|---|---|---|
| `portail` | Python 3.12 / Flask, servi par gunicorn | 8000 |
| `base` | PostgreSQL 15 sur les VM du labo (Debian 12), 16 en conteneur | 5432 |
| `cache` | Redis 7 (facultatif) | 6379 |

### Les points d'entrée

| Route | Rôle |
|---|---|
| `GET /` | la page de prise de rendez-vous |
| `GET /vivant` | **sonde de vivacité** — 200 tant que le processus tourne, **aucune dépendance testée** |
| `GET /sante` | **sonde de disponibilité** — teste la base, **503** si elle est injoignable |
| `POST /rdv` | saisie d'un rendez-vous, en une ou plusieurs étapes |
| `GET /rdv` | les derniers rendez-vous et leur nombre total |
| `GET /creneaux` | les créneaux libres des sept prochains jours (mis en cache) |

Chaque réponse porte le nom de l'instance, lu dans `INSTANCE` : c'est lui qui
permet de **prouver** une répartition de charge.

```bash
curl -s http://localhost:8000/sante
# {"base":"ok","cache":"absent","instance":"portail-a","statut":"ok","version":"1.0"}
```

---

## 2. Lancer en local

**Sans rien installer d'autre** (base SQLite locale, aucun service externe) :

```bash
outils/demo_locale.sh                       # http://localhost:8000
```

À la main, c'est la ligne exacte que systemd et le `Dockerfile` utilisent :

```bash
python3 -m venv venv && ./venv/bin/pip install -r requirements.txt
INSTANCE=portail-a ./venv/bin/gunicorn --bind 0.0.0.0:8000 --workers 2 portail:app
```

Les tests, sans base ni cache :

```bash
./venv/bin/pip install -r requirements-dev.txt
./venv/bin/pytest -q
./venv/bin/ruff check .
```

> `--bind 0.0.0.0:8000` n'est pas négociable. Avec `127.0.0.1`, ni le
> répartiteur ni `docker -p` ne joindront l'application.

---

## 3. Déployer

| Cible | Procédure | Qui a le droit |
|---|---|---|
| VM (séances 1–2) | `portail.tar.gz` dans `/opt/portail`, puis `systemctl enable --now portail` | exploitation |
| Compose (séance 3) | `docker compose up -d --build` | développeur, sur son poste |
| minikube (séance 4) | `docker build -t portail:1.0 .` puis `minikube image load portail:1.0` puis `kubectl apply -f k8s/` | développeur, sur son poste |
| Registre (séances 5–6) | un `push` sur `main` déclenche la construction, l'analyse et la publication sur `ghcr.io` | tout mainteneur pouvant fusionner sur `main` |

La base de données s'initialise seule au démarrage (table créée si absente).
Le jeu de données de référence — **12 000 rendez-vous** — se charge avec :

```bash
psql -h 10.10.12.51 -U portail -d portail -f sql/01_schema.sql
psql -h 10.10.12.51 -U portail -d portail -f sql/02_jeu_de_donnees.sql
psql -h 10.10.12.51 -U portail -d portail -f sql/03_verification.sql   # doit dire 12000
```

---

## 4. Configuration

Tout passe par des variables d'environnement. Modèle : `.env.exemple`
(le `.env` réel est dans `.gitignore`, et **aucune valeur réelle n'entre dans
le dépôt ni dans l'image**).

| Variable | Défaut | Rôle |
|---|---|---|
| `INSTANCE` | `portail-local` | nom renvoyé par chaque réponse |
| `DATABASE_URL` | *(vide)* | PostgreSQL. **Absente → SQLite local, mode démonstration** |
| `REDIS_URL` | *(vide)* | cache des créneaux. Facultatif |
| `BASE_DELAI` | `2` | secondes max d'attente de la base (plancher libpq : 2 s) |
| `CACHE_DELAI` | `0.5` | secondes max d'attente du cache |
| `VERSION` | `1.0` | version affichée |
| `SQLITE_CHEMIN` | `<répertoire temporaire>/portail.db` | fichier SQLite du mode démonstration |

**Où sont les secrets, et comment les remplacer**

| Contexte | Mécanisme |
|---|---|
| Poste | `.env`, hors dépôt |
| Compose | `secrets:` lu depuis `mdp_base.txt`, hors dépôt (`POSTGRES_PASSWORD_FILE`) |
| Kubernetes | `kubectl create secret generic portail-base --from-literal=...` — **créé par commande, jamais versionné** |
| Pipeline | secret de dépôt, référencé par `${{ secrets.NOM }}` |

Pour remplacer un mot de passe : le changer dans PostgreSQL, puis dans le
support correspondant ci-dessus, puis redémarrer le service. Un secret qui a
figuré dans le dépôt ou dans l'historique git est **compromis** : il se révoque,
il ne se nettoie pas.

---

## 5. Comment l'arrêter

La rubrique que l'on cherche à trois heures du matin.

```bash
# VM
sudo systemctl stop portail                     # une instance
sudo systemctl stop haproxy                     # fermer le service aux patients

# Compose
docker compose stop portail                     # l'application seule
docker compose down                             # tout, volumes CONSERVES
docker compose down -v                          # tout, VOLUMES DETRUITS -- donnees perdues

# Kubernetes
kubectl scale deployment/portail --replicas=0   # fermer sans supprimer
kubectl delete -f k8s/                          # supprimer les objets

# Sortir une seule instance de la rotation, sans l'arrêter (HAProxy)
echo "disable server portail_pool/app-a" | sudo socat stdio /run/haproxy/admin.sock
```

Mise hors service propre : couper le répartiteur **d'abord** (plus aucun
patient n'entre), puis les instances, puis la base — et dans l'autre sens pour
rouvrir.

---

## 6. Nos arbitrages

Ce que le code ne dit pas, et qui se perd en six mois.

1. **`/vivant` ne teste rien, et c'est voulu.** Branchée sur une
   `livenessProbe`, une sonde qui testerait la base ferait redémarrer en boucle
   des instances parfaitement saines le jour d'une panne de base — en
   aggravant l'incident au lieu de le corriger.
2. **`/sante` teste la base et renvoie 503, pas 200 avec un corps « dégradé ».**
   HAProxy et Kubernetes lisent le **code**, jamais le corps. Une sonde qui
   renvoie 200 en toute circonstance ne détecte rien.
3. **Le cache n'entre pas dans `/sante`.** Redis absent ou injoignable ne
   dégrade que la rapidité du calcul des créneaux. Le faire entrer dans la sonde
   reviendrait à retirer des instances saines de la rotation pour une panne sans
   conséquence pour le patient.
4. **Le panier de saisie est en mémoire de processus** (`PANIERS` dans
   `portail.py`), pas dans Redis. C'est un choix pédagogique assumé : il rend
   visible, à la séance 1, ce qu'une application à état coûte derrière un
   répartiteur. La réponse de `POST /rdv` porte `panier_connu` pour le montrer.
   Le rendre sans état est la piste bonus.
5. **`BASE_DELAI` borne l'attente de la base**, pour que la sonde réponde au
   lieu de rester suspendue. Mesuré : base **refusée** → 503 en ~3 ms ; base
   **filtrée** (`iptables DROP`) → 503 en ~2 s, car libpq impose un plancher de
   2 s à `connect_timeout`. Avec le `timeout connect 2s` d'HAProxy, l'instance
   sort de la rotation dans les deux cas — par 503 dans le premier, par
   expiration de la sonde dans le second.
6. **L'application ne réessaie pas de joindre la base au démarrage.** Elle
   journalise l'échec et répond 503. C'est l'attente côté orchestrateur
   (`condition: service_healthy`, `readinessProbe`) qui règle l'ordre de
   démarrage — pas une boucle dans le code.
7. **Versions figées dans `requirements.txt`.** Deux constructions de la même
   image installent les mêmes paquets ; sans cela, « quel code tourne en
   production ? » n'a pas de réponse.
8. **Mode démonstration sans `DATABASE_URL`.** Il permet de lancer
   `docker run portail:1.0` ou un pod minikube sans base. Dès que
   `DATABASE_URL` est définie, le comportement redevient strict : une base
   injoignable **doit** se voir.

---

## Arborescence

```
portail.py            l'application : routes, sondes, validation
base.py               accès aux données (PostgreSQL strict | SQLite démo)
cache.py              Redis, facultatif et jamais bloquant
templates/ static/    la page de prise de rendez-vous
tests/                la suite pytest, exécutée par le pipeline
sql/                  schéma, jeu de 12 000 rendez-vous, requêtes de vérification
outils/               démonstration locale, fabrication de l'archive étudiante
_formateur/           fichiers de référence (Dockerfile, Compose, k8s, CI, HAProxy)
```

`_formateur/` contient ce que les binômes doivent **écrire eux-mêmes** : il est
exclu de l'archive distribuée (`outils/faire_archive.sh`).
