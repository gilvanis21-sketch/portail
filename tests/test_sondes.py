"""Les deux sondes -- le coeur du module.

La difference entre /vivant et /sante est le sujet du scenario C de la
seance 1 et des deux sondes Kubernetes de la seance 4. Ces tests sont la pour
qu'une "simplification" du code ne la fasse pas disparaitre.
"""


def test_vivant_repond_200(client):
    reponse = client.get("/vivant")
    assert reponse.status_code == 200
    assert reponse.get_json()["statut"] == "vivant"


def test_vivant_ignore_la_base(base_en_panne, client):
    """Une sonde de VIVACITE ne teste aucune dependance, par definition."""
    assert client.get("/vivant").status_code == 200


def test_sante_repond_200_quand_la_base_repond(client):
    reponse = client.get("/sante")
    assert reponse.status_code == 200
    corps = reponse.get_json()
    assert corps["statut"] == "ok"
    assert corps["base"] == "ok"


def test_sante_repond_503_quand_la_base_tombe(base_en_panne, client):
    """Le CODE doit changer : HAProxy ne lit pas le corps de la reponse."""
    reponse = client.get("/sante")
    assert reponse.status_code == 503
    assert reponse.get_json()["base"] == "injoignable"


def test_les_deux_sondes_nomment_l_instance(client):
    """C'est ce nom que les boucles de mesure cherchent avec grep."""
    for route in ("/vivant", "/sante"):
        assert client.get(route).get_json()["instance"] == "portail-test"


def test_sante_degrade_nomme_aussi_l_instance(base_en_panne, client):
    assert client.get("/sante").get_json()["instance"] == "portail-test"


def test_sante_ne_divulgue_pas_la_configuration(client):
    """Aucune URL de base, aucun mot de passe dans une reponse publique."""
    corps = client.get("/sante").get_json()
    assert not any(
        "://" in str(valeur) or "mot_de_passe" in str(cle) for cle, valeur in corps.items()
    )
