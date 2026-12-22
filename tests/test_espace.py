from datetime import date, datetime, timedelta
from unittest.mock import patch

import pytest

from test_fiabilite import _webhook
from test_stripe_billing import _make_active_subscriber, app_module, client  # noqa: F401

EMAIL = "abonne@example.com"
SAISIE = {"evenement": "Salon 2027", "client": "Mairie", "date_event": "2027-03-16", "libelle_final": "Ouverture",
          "etape_label": ["BAT", "Livraison"], "etape_date": ["2027-02-01", "2027-03-08"], "c_main": "#112233", "footer_societe": "Mon agence"}


def _connecter(app_module, navigateur, email=EMAIL):  # noqa: F811
    from email_verification import _serializer
    with app_module.app.app_context():
        navigateur.set_cookie("verified_email", _serializer().dumps(email))


@pytest.fixture()
def abonne(app_module, client):  # noqa: F811
    _make_active_subscriber(app_module, EMAIL)
    _connecter(app_module, client)
    return client


def _creer(navigateur, **champs):
    return navigateur.post("/espace/nouveau", data={**SAISIE, **champs}).headers["Location"]


def test_connexion_par_code(app_module, client):  # noqa: F811
    import email_verification
    _make_active_subscriber(app_module, EMAIL)
    assert client.post("/espace", data={"email": "inconnu@example.com"}).status_code == 404
    with patch.object(email_verification, "send_verification_email") as envoi:
        client.post("/espace", data={"email": EMAIL})
    assert client.post("/espace", data={"email": EMAIL, "code": "000000x"}).status_code == 401
    response = client.post("/espace", data={"email": EMAIL, "code": envoi.call_args[0][1]})
    assert response.status_code == 303 and "verified_email" in response.headers["Set-Cookie"]


def test_creer_modifier_dupliquer_telecharger(app_module, abonne):  # noqa: F811
    from billing import get_access_status
    url = _creer(abonne)
    page = abonne.get(url).get_data(as_text=True)
    assert 'value="Salon 2027"' in page and "name=\"cgv\"" not in page
    assert abonne.post(url, data={**SAISIE, "evenement": "Salon modifié"}).status_code == 303
    assert "Salon modifié" in abonne.get("/espace").get_data(as_text=True)
    assert abonne.get(url + "/pptx").data.startswith(b"PK")
    assert 'action="/espace/nouveau"' in abonne.get(url + "/copie").get_data(as_text=True)
    with app_module.app.app_context():
        assert get_access_status(EMAIL)["remaining"] == 9  # modifier ne consomme rien


def test_quota_applique_dans_l_espace(app_module, abonne):  # noqa: F811
    from billing import record_usage
    url = _creer(abonne)
    with app_module.app.app_context():
        for _ in range(9):
            record_usage(EMAIL)
    assert abonne.post("/espace/nouveau", data=SAISIE).status_code == 400
    assert abonne.post(url, data=SAISIE).status_code == 303


def test_charte_memorisee(abonne):
    _creer(abonne, charte="1")
    page = abonne.get("/formulaire?modele=mariage").get_data(as_text=True)
    assert 'value="#112233"' in page and 'value="Mon agence"' in page and 'value="Jour du mariage"' in page


def test_un_abonne_ne_voit_pas_les_plannings_d_un_autre(app_module, abonne):  # noqa: F811
    url = _creer(abonne)
    _make_active_subscriber(app_module, "autre@example.com")
    _connecter(app_module, abonne, "autre@example.com")
    for chemin in (url, url + "/pdf", url + "/copie"):
        assert abonne.get(chemin).status_code == 404
    for action in ("", "/supprimer", "/partage", "/rappels"):
        assert abonne.post(url + action, data=SAISIE).status_code == 404
    assert "Salon 2027" not in abonne.get("/espace").get_data(as_text=True)


def test_sans_connexion_rien_n_est_accessible(app_module, abonne):  # noqa: F811
    url = _creer(abonne)
    visiteur = app_module.app.test_client()
    assert visiteur.get(url).status_code == 404 and visiteur.get(url + "/png").status_code == 404
    assert visiteur.post("/espace/nouveau", data=SAISIE).headers["Location"] == "/espace"
    assert "Salon 2027" not in visiteur.get("/espace").get_data(as_text=True)


def test_validation_par_le_client(app_module, abonne):  # noqa: F811
    from espace import PlanningEnregistre
    url = _creer(abonne)
    abonne.post(url + "/partage", data={"action": "activer"})
    with app_module.app.app_context():
        lien = "/p/" + PlanningEnregistre.query.one().partage
    visiteur = app_module.app.test_client()
    page = visiteur.get(lien).get_data(as_text=True)
    assert "Livraison" in page and "Rétroplanning.eu" not in page and EMAIL not in page
    assert visiteur.get(lien + "/frise.png").data.startswith(b"\x89PNG")
    version = page.split('name="version" value="')[1].split('"')[0]
    assert "vient d&#39;être modifié" in visiteur.post(lien, data={"nom": "Léa", "version": "1"}).get_data(as_text=True)
    with patch("espace.send_email") as envoi:
        visiteur.post(lien, data={"nom": "Léa <i>", "version": version})
        visiteur.post(lien, data={"nom": "Autre", "version": version})
    envoi.assert_called_once()
    assert envoi.call_args.args[0] == EMAIL and "<i>" not in envoi.call_args.args[2]
    assert "validé par Léa" in visiteur.get(lien).get_data(as_text=True)
    abonne.post(url, data=SAISIE)  # rien ne change : validation conservee
    assert "validé par Léa" in visiteur.get(lien).get_data(as_text=True)
    abonne.post(url, data={**SAISIE, "date_event": "2027-03-20"})
    assert "Valider ce planning" in visiteur.get(lien).get_data(as_text=True)
    abonne.post(url + "/partage", data={"action": "desactiver"})
    assert visiteur.get(lien).status_code == 404


def test_rappels_une_seule_fois_par_etape(app_module, abonne):  # noqa: F811
    from espace import envoyer_rappels
    url = _creer(abonne)
    contexte = app_module.app.test_request_context
    with contexte(), patch("espace.send_email") as envoi:
        assert envoyer_rappels(date(2027, 3, 5)) == 0  # rappels desactives par defaut
    abonne.post(url + "/rappels", data={"jours": "3"})
    with contexte(), patch("espace.send_email") as envoi:
        assert envoyer_rappels(date(2027, 3, 4)) == 0
        assert envoyer_rappels(date(2027, 3, 5)) == 1
        assert envoyer_rappels(date(2027, 3, 6)) == 0
        assert "Livraison" in envoi.call_args.args[2] and "Ouverture" not in envoi.call_args.args[2]
        envoi.side_effect = RuntimeError("panne")
        assert envoyer_rappels(date(2027, 3, 14)) == 0
        envoi.side_effect = None
        assert envoyer_rappels(date(2027, 3, 15)) == 1  # retente le lendemain


def test_fin_d_abonnement_lecture_seule_puis_effacement(app_module, abonne):  # noqa: F811
    from billing import find_customer
    from espace import PlanningEnregistre, purger_plannings
    url = _creer(abonne)
    with app_module.app.app_context():
        numero = find_customer(EMAIL).subscription.stripe_subscription_id
    _webhook(abonne, "customer.subscription.deleted", {"id": numero})
    assert abonne.get(url + "/pdf").status_code == 200
    assert abonne.get(url).status_code == 200
    assert abonne.post(url, data=SAISIE).status_code == 403
    with app_module.app.app_context():
        purger_plannings(datetime.utcnow())
        assert PlanningEnregistre.query.count() == 1
        purger_plannings(datetime.utcnow() + timedelta(days=400))
        assert PlanningEnregistre.query.count() == 0


def test_commande_d_abonne_non_connecte_retrouvee_dans_l_espace(app_module, client):  # noqa: F811
    from test_stripe_billing import _checkout_payload
    _make_active_subscriber(app_module, EMAIL)
    lien = client.post("/checkout", data=_checkout_payload(EMAIL)).headers["Location"]
    token = lien.split("token=")[1]
    with app_module.app.app_context():
        order = app_module.get_order(token)
        app_module.save_order(token, {**order, "access_verified": True})
    client.get(f"/success?token={token}&abonne=1")
    client.get(f"/success?token={token}&abonne=1")
    _connecter(app_module, client)
    assert client.get("/espace").get_data(as_text=True).count("Evenement Test") == 1


def test_lien_client_hors_de_portee_des_gestionnaires_de_mots_de_passe(abonne):
    url = _creer(abonne)
    abonne.post(url + "/partage", data={"action": "activer"})
    page = abonne.get(url).get_data(as_text=True)
    assert '<a id="lien-client" href="https://www.retroplanning.eu/p/' in page
    assert '<input id="lien-client"' not in page


@pytest.mark.parametrize("page", ["/", "/tarifs", "/modeles", "/formulaire"])
def test_un_abonne_retrouve_son_espace_en_haut_de_page(client, page):
    html = client.get(page).get_data(as_text=True)
    assert 'href="/espace"' in html[html.index("<body"):html.index("</header>")]
