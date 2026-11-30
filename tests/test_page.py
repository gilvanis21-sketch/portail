"""La page de prise de rendez-vous et les listes."""


def test_la_page_repond(client):
    reponse = client.get("/")
    assert reponse.status_code == 200
    assert "Portail de rendez-vous" in reponse.get_data(as_text=True)


def test_la_page_affiche_l_instance(client):
    """Sans ce nom, aucune demonstration de repartition n'est possible."""
    assert "portail-test" in client.get("/").get_data(as_text=True)


def test_la_page_signale_le_mode_degrade(base_en_panne, client):
    reponse = client.get("/")
    assert reponse.status_code == 503
    assert "Service dégradé" in reponse.get_data(as_text=True)


def test_les_creneaux_sont_calcules(client):
    corps = client.get("/creneaux").get_json()
    assert corps["instance"] == "portail-test"
    assert len(corps["creneaux"]) > 0
    assert corps["creneaux"][0]["libres"]
