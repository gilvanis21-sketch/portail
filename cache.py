"""Le cache Redis du Portail -- facultatif, et jamais bloquant.

Arbitrage assume, et c'est une question d'examen : le cache sert a accelerer le
calcul des creneaux disponibles. Son absence degrade la rapidite, pas le
service. Il n'entre donc PAS dans la sonde ``/sante`` : une panne du cache ne
doit pas sortir l'instance de la rotation du repartiteur.

Consequence pratique : aucune methode de ce module ne leve d'exception.
"""

from __future__ import annotations

import logging
import os

LOG = logging.getLogger("portail.cache")


class Cache:
    def __init__(self) -> None:
        self.url = os.environ.get("REDIS_URL", "").strip()
        self.delai = float(os.environ.get("CACHE_DELAI", "0.5"))
        self._client = None

    @property
    def configure(self) -> bool:
        return bool(self.url)

    def _obtenir_client(self):
        if self._client is None:
            import redis  # importe ici : inutile si REDIS_URL est absent

            self._client = redis.Redis.from_url(
                self.url,
                socket_timeout=self.delai,
                socket_connect_timeout=self.delai,
                decode_responses=True,
            )
        return self._client

    def lire(self, cle: str) -> str | None:
        if not self.configure:
            return None
        try:
            return self._obtenir_client().get(cle)
        except Exception as erreur:  # noqa: BLE001 -- un cache ne casse rien
            LOG.warning("cache injoignable en lecture (%s) : %s", cle, erreur)
            return None

    def ecrire(self, cle: str, valeur: str, duree: int = 30) -> bool:
        if not self.configure:
            return False
        try:
            self._obtenir_client().set(cle, valeur, ex=duree)
            return True
        except Exception as erreur:  # noqa: BLE001
            LOG.warning("cache injoignable en ecriture (%s) : %s", cle, erreur)
            return False

    def etat(self) -> str:
        """``absent`` | ``ok`` | ``injoignable`` -- pour l'affichage seulement."""
        if not self.configure:
            return "absent"
        try:
            self._obtenir_client().ping()
            return "ok"
        except Exception:  # noqa: BLE001
            return "injoignable"


cache = Cache()
