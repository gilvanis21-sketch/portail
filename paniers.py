"""Les paniers de saisie du Portail -- un etat LOCAL A L'INSTANCE.

Portee, et c'est tout l'enjeu de l'etape 4 de la seance 1 :

  * partage entre les workers gunicorn d'UNE instance -- ils lisent le meme
    repertoire. Sans cela, ``--workers 2`` perdrait deja le panier une fois sur
    deux, et les sessions collantes d'HAProxy ne repareraient rien ;
  * invisible aux AUTRES instances -- chaque machine, chaque conteneur et
    chaque pod a son propre systeme de fichiers.

C'est exactement la portee d'une session gardee en memoire d'application. La
deplacer dans Redis rendrait l'application sans etat : c'est la piste bonus.
"""

from __future__ import annotations

import json
import logging
import os
import pathlib
import re
import tempfile
import time

LOG = logging.getLogger("portail.paniers")

# Un jeton vient d'un cookie, donc du client : il ne sert de nom de fichier
# qu'apres verification. secrets.token_hex(8) produit 16 caracteres hexa.
JETON = re.compile(r"\A[0-9a-f]{16}\Z")


class MagasinPaniers:
    def __init__(self) -> None:
        racine = os.environ.get("PANIER_RACINE") or os.path.join(
            tempfile.gettempdir(), "portail-paniers"
        )
        instance = os.environ.get("INSTANCE", "portail-local")
        self.repertoire = pathlib.Path(racine) / re.sub(r"[^A-Za-z0-9_.-]", "_", instance)
        self.duree = int(os.environ.get("PANIER_DUREE", "1800"))
        self.repertoire.mkdir(parents=True, exist_ok=True)

    def jeton_valide(self, jeton: str | None) -> str | None:
        return jeton if jeton and JETON.match(jeton) else None

    def _fichier(self, jeton: str) -> pathlib.Path:
        return self.repertoire / f"{jeton}.json"

    def lire(self, jeton: str) -> dict[str, str] | None:
        fichier = self._fichier(jeton)
        try:
            if time.time() - fichier.stat().st_mtime > self.duree:
                fichier.unlink(missing_ok=True)
                return None
            return json.loads(fichier.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def ecrire(self, jeton: str, panier: dict[str, str]) -> None:
        try:
            self._fichier(jeton).write_text(json.dumps(panier), encoding="utf-8")
        except OSError as erreur:
            LOG.warning("panier %s non conserve : %s", jeton, erreur)

    def oublier(self, jeton: str) -> None:
        self._fichier(jeton).unlink(missing_ok=True)

    def vider(self) -> None:
        """Equivaut a redemarrer l'instance : tous les paniers en cours sont perdus."""
        for fichier in self.repertoire.glob("*.json"):
            fichier.unlink(missing_ok=True)


paniers = MagasinPaniers()
