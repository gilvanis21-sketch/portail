"""La prise de rendez-vous : validation, enregistrement, et le panier."""


def test_enregistrement_complet(client, rendez_vous_valide):
    reponse = client.post("/rdv", data={**rendez_vous_valide, "confirmer": "1"})
    assert reponse.status_code == 201
    corps = reponse.get_json()
    assert corps["statut"] == "enregistre"
    assert corps["id"] > 0


def test_le_rendez_vous_enregistre_est_relu(client, rendez_vous_valide):
    client.post("/rdv", data={**rendez_vous_valide, "confirmer": "1"})
    corps = client.get("/rdv").get_json()
    assert corps["total"] == 1
    assert corps["derniers"][0]["patient"] == "Camille Rey"


def test_champs_obligatoires_manquants(client):
    reponse = client.post("/rdv", data={"patient": "Camille Rey", "confirmer": "1"})
    assert reponse.status_code == 400
    assert "site" in reponse.get_json()["manquants"]


def test_date_dans_le_passe_refusee(client, rendez_vous_valide):
    reponse = client.post(
        "/rdv", data={**rendez_vous_valide, "date_rdv": "2020-01-02", "confirmer": "1"}
    )
    assert reponse.status_code == 400
    assert reponse.get_json()["statut"] == "invalide"


def test_site_inconnu_refuse(client, rendez_vous_valide):
    reponse = client.post(
        "/rdv", data={**rendez_vous_valide, "site": "Bordeaux", "confirmer": "1"}
    )
    assert reponse.status_code == 400


def test_enregistrement_impossible_sans_base(base_en_panne, client, rendez_vous_valide):
    reponse = client.post("/rdv", data={**rendez_vous_valide, "confirmer": "1"})
    assert reponse.status_code == 503


def test_le_panier_se_remplit_en_plusieurs_etapes(client, rendez_vous_valide):
    """Deux requetes successives sur LA MEME instance partagent le panier."""
    premiere = client.post("/rdv", data={"etape": "1", "site": "Marseille"})
    assert premiere.status_code == 200
    assert premiere.get_json()["panier_connu"] is False

    seconde = client.post("/rdv", data={"etape": "2", "patient": "Camille Rey"})
    corps = seconde.get_json()
    assert corps["panier_connu"] is True
    assert corps["panier"]["site"] == "Marseille"
    assert corps["panier"]["patient"] == "Camille Rey"
    assert "heure_rdv" in corps["manquants"]


def test_le_panier_est_local_a_l_instance(application, client):
    """Seance 1, etape 4 : l'autre instance ne connait pas le panier.

    Vider le magasin equivaut a arriver sur l'instance d'a cote.
    """
    client.post("/rdv", data={"etape": "1", "site": "Toulouse"})
    application.paniers.vider()
    corps = client.post("/rdv", data={"etape": "2"}).get_json()
    assert corps["panier_connu"] is False
    assert "avertissement" in corps


def test_le_panier_resiste_a_une_confirmation_incomplete(client):
    """Un champ oublie ne doit pas effacer la saisie deja faite."""
    client.post("/rdv", data={"etape": "1", "site": "Perpignan"})
    reponse = client.post("/rdv", data={"praticien": "Dr Kessler", "confirmer": "1"})
    assert reponse.status_code == 400
    corps = client.post("/rdv", data={"etape": "2"}).get_json()
    assert corps["panier"]["site"] == "Perpignan"
    assert corps["panier"]["praticien"] == "Dr Kessler"


def test_un_jeton_falsifie_est_ignore(client):
    """Le cookie vient du client : il ne sert de nom de fichier qu'apres controle."""
    client.set_cookie("panier_rdv", "../../etc/passwd")
    reponse = client.post("/rdv", data={"etape": "1", "site": "Marseille"})
    assert reponse.status_code == 200
    assert reponse.get_json()["panier_connu"] is False
