"""Reglages communs aux tests.

Les tests tournent SANS PostgreSQL et SANS Redis : c'est ce qui leur permet de
s'executer sur une machine vierge, comme celle du pipeline de la seance 5. En
l'absence de ``DATABASE_URL``, l'application utilise un SQLite local -- ici un
fichier temporaire, jete a la fin de la session.
"""

import os
import pathlib
import sys
import tempfile

import pytest

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

# AVANT le premier import de l'application : elle lit sa configuration au
# chargement du module.
os.environ.pop("DATABASE_URL", None)
os.environ.pop("REDIS_URL", None)
os.environ["INSTANCE"] = "portail-test"
TEMPORAIRE = pathlib.Path(tempfile.mkdtemp(prefix="portail-tests-"))
os.environ["SQLITE_CHEMIN"] = str(TEMPORAIRE / "portail.db")
os.environ["PANIER_RACINE"] = str(TEMPORAIRE / "paniers")


@pytest.fixture
def application():
    import portail

    portail.app.config.update(TESTING=True)
    portail.db.execute("DELETE FROM rendez_vous")
    portail.paniers.vider()
    return portail


@pytest.fixture
def client(application):
    return application.app.test_client()


@pytest.fixture
def base_en_panne(application, monkeypatch):
    """Simule une base injoignable, comme le DROP iptables de la seance 1."""

    def tomber(*_args, **_kwargs):
        raise RuntimeError("connexion a la base refusee (simulee)")

    monkeypatch.setattr(application.db, "execute", tomber)
    monkeypatch.setattr(application.db, "inserer", tomber)
    return application


@pytest.fixture
def rendez_vous_valide():
    import datetime as dt

    return {
        "patient": "Camille Rey",
        "site": "Montpellier",
        "praticien": "Dr Ferrand",
        "date_rdv": (dt.date.today() + dt.timedelta(days=3)).isoformat(),
        "heure_rdv": "09:00",
        "motif": "Consultation de suivi",
    }
