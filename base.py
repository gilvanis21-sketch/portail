"""Acces a la base de donnees du Portail MediSud.

Deux moteurs, et une regle unique qui decide lequel :

  * ``DATABASE_URL`` definie  -> PostgreSQL, en mode STRICT. Si la base est
    injoignable, les requetes echouent et ``/sante`` renvoie 503. C'est ce que
    les seances 1 a 3 mettent en scene (panne silencieuse, attente de la base).
  * ``DATABASE_URL`` absente  -> SQLite local, en mode DEMONSTRATION. L'image
    tourne alors seule, sans aucune dependance : c'est ce qui permet de lancer
    ``docker run portail:1.0`` ou de deployer dans minikube sans base.

Chaque appel ouvre sa propre connexion. C'est volontairement simple : aucune
connexion morte ne survit a un basculement de base (seance 2, etape 4), et le
delai d'attente est borne, donc la sonde repond toujours vite.
"""

from __future__ import annotations

import logging
import os
import tempfile
from contextlib import closing

LOG = logging.getLogger("portail.base")

# Le schema, dans les deux dialectes. La version PostgreSQL de reference est
# dans sql/01_schema.sql -- les deux doivent rester d'accord.
DDL_POSTGRESQL = (
    """
    CREATE TABLE IF NOT EXISTS rendez_vous (
        id         SERIAL PRIMARY KEY,
        patient    TEXT NOT NULL,
        site       TEXT NOT NULL,
        praticien  TEXT NOT NULL,
        date_rdv   DATE NOT NULL,
        heure_rdv  TEXT NOT NULL,
        motif      TEXT,
        cree_le    TIMESTAMP NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS rendez_vous_date_idx ON rendez_vous (date_rdv)",
)

DDL_SQLITE = (
    """
    CREATE TABLE IF NOT EXISTS rendez_vous (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        patient    TEXT NOT NULL,
        site       TEXT NOT NULL,
        praticien  TEXT NOT NULL,
        date_rdv   TEXT NOT NULL,
        heure_rdv  TEXT NOT NULL,
        motif      TEXT,
        cree_le    TEXT NOT NULL DEFAULT (datetime('now'))
    )
    """,
    "CREATE INDEX IF NOT EXISTS rendez_vous_date_idx ON rendez_vous (date_rdv)",
)


class Base:
    """La couche d'acces aux donnees. Un seul objet, ``db``, en bas du module."""

    def __init__(self) -> None:
        self.url = os.environ.get("DATABASE_URL", "").strip()
        # Le mot de passe se lit dans un FICHIER, jamais dans une variable
        # d'environnement ni dans l'image : c'est le secret de Compose
        # (``secrets:``) et le ``POSTGRES_PASSWORD_FILE`` de la base, cote
        # application. Un ``docker inspect`` ou un ``env`` ne le revelent pas.
        self.mot_de_passe_fichier = os.environ.get(
            "DATABASE_MOT_DE_PASSE_FICHIER", "/run/secrets/mdp_base"
        ).strip()
        # Par defaut dans le repertoire temporaire : dans l'image, /app
        # appartient a root (WORKDIR) et l'application tourne en utilisateur non
        # privilegie -- elle n'y ecrirait pas. Le repertoire temporaire, lui, est
        # inscriptible partout : conteneur, pod, VM et poste.
        self.chemin_sqlite = (
            os.environ.get("SQLITE_CHEMIN")
            or os.path.join(tempfile.gettempdir(), "portail.db")
        ).strip()
        # Borne le temps qu'une sonde peut passer a attendre la base. Sans elle,
        # un paquet filtre (iptables DROP, seance 1 scenario C) fait attendre la
        # sonde plusieurs dizaines de secondes au lieu de repondre 503.
        #
        # Attention : libpq impose un PLANCHER de 2 s a connect_timeout. Une
        # valeur plus basse ne s'applique donc qu'au statement_timeout, et une
        # base filtree fait repondre /sante en ~2 s quoi qu'on mette ici.
        self.delai = float(os.environ.get("BASE_DELAI", "2"))

    @property
    def moteur(self) -> str:
        return "postgresql" if self.url else "sqlite"

    @property
    def strict(self) -> bool:
        """Vrai quand une vraie base est configuree : les pannes doivent se voir."""
        return self.moteur == "postgresql"

    # -- connexion ---------------------------------------------------------

    def _lire_mot_de_passe(self) -> str | None:
        """Le mot de passe du fichier de secret, s'il existe et si l'URL n'en a pas."""
        if not self.mot_de_passe_fichier or "@" not in self.url.rsplit("/", 1)[0]:
            return None
        if ":" in self.url.split("//", 1)[-1].split("@", 1)[0]:
            return None  # l'URL porte deja un mot de passe : on n'y touche pas
        try:
            with open(self.mot_de_passe_fichier, encoding="utf-8") as fichier:
                return fichier.read().strip() or None
        except OSError:
            return None

    def _connexion(self):
        if self.moteur == "postgresql":
            import psycopg  # importe ici : inutile en mode demonstration

            parametres = {
                "connect_timeout": max(1, int(self.delai)),
                "options": f"-c statement_timeout={int(self.delai * 1000)}",
            }
            mot_de_passe = self._lire_mot_de_passe()
            if mot_de_passe:
                parametres["password"] = mot_de_passe
            return psycopg.connect(self.url, **parametres)

        import sqlite3

        connexion = sqlite3.connect(self.chemin_sqlite, timeout=self.delai)
        connexion.execute("PRAGMA journal_mode=WAL")
        return connexion

    def _adapter(self, sql: str) -> str:
        """Les requetes sont ecrites en ``%s`` (psycopg) ; SQLite veut ``?``."""
        return sql if self.moteur == "postgresql" else sql.replace("%s", "?")

    # -- requetes ----------------------------------------------------------

    def execute(self, sql: str, parametres: tuple = (), lecture: bool = False):
        """Execute une requete. Leve une exception si la base ne repond pas.

        C'est volontaire : la sonde de ``/sante`` a besoin de voir l'echec.
        """
        with closing(self._connexion()) as connexion:
            curseur = connexion.cursor()
            curseur.execute(self._adapter(sql), parametres)
            lignes = curseur.fetchall() if lecture else None
            connexion.commit()
        return lignes

    def inserer(self, sql: str, parametres: tuple = ()) -> int:
        """Insere une ligne et renvoie son identifiant."""
        with closing(self._connexion()) as connexion:
            curseur = connexion.cursor()
            if self.moteur == "postgresql":
                curseur.execute(sql + " RETURNING id", parametres)
                identifiant = curseur.fetchone()[0]
            else:
                curseur.execute(self._adapter(sql), parametres)
                identifiant = curseur.lastrowid
            connexion.commit()
        return int(identifiant)

    # -- amorcage ----------------------------------------------------------

    def initialiser_schema(self) -> None:
        """Cree la table si elle n'existe pas. Idempotent."""
        instructions = DDL_POSTGRESQL if self.moteur == "postgresql" else DDL_SQLITE
        with closing(self._connexion()) as connexion:
            curseur = connexion.cursor()
            for instruction in instructions:
                curseur.execute(instruction)
            connexion.commit()
        LOG.info("schema verifie (moteur %s)", self.moteur)


db = Base()
