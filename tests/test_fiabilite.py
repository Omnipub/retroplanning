# Regressions constatees le 22/12/2026 : chacune touchait un client ayant deja paye.
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from test_stripe_billing import _checkout_payload, _make_active_subscriber, app_module, client  # noqa: F401


def _commander(navigateur, **champs):  # noqa: F811
    session = SimpleNamespace(url="https://checkout.stripe.com/x")
    with patch("billing.stripe.checkout.Session.create", return_value=session) as create:
        response = navigateur.post("/checkout", data={**_checkout_payload("client@example.com"), **champs})
    token = create.call_args.kwargs["metadata"]["token"] if create.called else None
    return response, token


def _revenir_de_stripe(client, token):  # noqa: F811
    with patch("billing.stripe.checkout.Session.retrieve",
               return_value={"payment_status": "paid", "metadata": {"token": token}}):
        return client.get(f"/success?token={token}&session_id=cs_1")


def _webhook(client, type_, objet):  # noqa: F811
    with patch("billing.stripe.Webhook.construct_event",
               return_value={"type": type_, "data": {"object": objet}}):
        return client.post("/webhook/stripe", data=b"{}", headers={"Stripe-Signature": "x"})


def _souscrire(client, email, numero, plan):  # noqa: F811
    assert _webhook(client, "checkout.session.completed", {
        "id": f"cs_{numero}", "mode": "subscription", "customer_email": email,
        "customer": f"cus_{numero}", "subscription": f"sub_{numero}", "metadata": {"site": "retroplanning.eu", "type": "subscription", "plan": plan},
    }).status_code == 200


def test_commande_conservee_en_base_pas_dans_un_fichier_temporaire(app_module, client):  # noqa: F811
    _, token = _commander(client)
    with app_module.app.app_context():
        app_module.db.session.remove()
        assert app_module.get_order(token)["nom_client"] == "Client Test"
    assert not hasattr(app_module, "ORDERS_FILE")


@pytest.mark.parametrize("nom", ["Dupont / Martin", "../../etc", "Prix 5$ et 10$", "Ünï & Cö"])
def test_nom_de_client_quelconque_ne_bloque_pas_apres_paiement(client, nom):  # noqa: F811
    _, token = _commander(client, client=nom)
    assert _revenir_de_stripe(client, token).status_code == 200
    telechargement = client.get(f"/download/png/{token}")
    assert telechargement.status_code == 200
    assert telechargement.data[:4] == b"\x89PNG"


def test_couleur_invalide_remplacee(client):  # noqa: F811
    _, token = _commander(client, c_main="#12", c_alt="rouge")
    _revenir_de_stripe(client, token)
    assert client.get(f"/download/png/{token}").status_code == 200


@pytest.mark.parametrize("champs", [{"date1": ""}, {"date_event": ""}, {"email": ""}, {"cgv": ""}])
def test_saisie_incomplete_refusee_avant_paiement(client, champs):  # noqa: F811
    response, token = _commander(client, **champs)
    assert response.status_code == 400 and token is None


def test_telechargement_refuse_avant_paiement(client):  # noqa: F811
    _, token = _commander(client)
    assert client.get(f"/download/png/{token}").status_code == 403


def test_onglet_ferme_apres_paiement_email_envoye_une_seule_fois(client):  # noqa: F811
    _, token = _commander(client)
    evenement = {"id": "cs_9", "mode": "payment", "payment_status": "paid", "amount_total": 240,
                 "customer_email": "client@example.com", "metadata": {"site": "retroplanning.eu", "type": "one_time", "token": token}}
    with patch("app.send_order_confirmation_email") as email:
        assert _webhook(client, "checkout.session.completed", evenement).status_code == 200
        assert _webhook(client, "checkout.session.completed", evenement).status_code == 200
        _revenir_de_stripe(client, token)
    email.assert_called_once()
    assert client.get(f"/download/png/{token}").status_code == 200


def test_passage_starter_vers_illimite_depuis_le_portail(app_module, client):  # noqa: F811
    from billing import get_access_status, record_usage

    _souscrire(client, "a@example.com", 1, "starter_10")
    with app_module.app.app_context():
        for _ in range(10):
            record_usage("a@example.com")
    _webhook(client, "customer.subscription.updated", {
        "id": "sub_1", "status": "active",
        "items": {"data": [{"price": {"id": "price_test_unlimited"}, "current_period_end": 1800000000}]},
    })
    with app_module.app.app_context():
        assert get_access_status("a@example.com")["plan"] == "illimite"
        assert get_access_status("a@example.com")["allowed"] is True


def test_reabonnement_apres_resiliation(app_module, client):  # noqa: F811
    from billing import find_customer, get_access_status

    _souscrire(client, "b@example.com", 1, "starter_10")
    _webhook(client, "customer.subscription.deleted", {"id": "sub_1"})
    with app_module.app.app_context():
        assert get_access_status("b@example.com")["allowed"] is False
    _souscrire(client, "B@example.com", 2, "illimite")
    with app_module.app.app_context():
        assert get_access_status("b@example.com")["allowed"] is True
        assert find_customer("b@example.com").stripe_customer_id == "cus_2"


@pytest.mark.parametrize("etat", ["quota", "retard"])
def test_pas_de_second_abonnement_en_parallele(app_module, client, etat):  # noqa: F811
    from billing import record_usage

    _souscrire(client, "c@example.com", 1, "starter_10")
    with app_module.app.app_context():
        for _ in range(10):
            record_usage("c@example.com")
    if etat == "retard":
        _webhook(client, "customer.subscription.updated", {"id": "sub_1", "status": "past_due"})
    with patch("billing.stripe.checkout.Session.create") as create:
        response = client.post("/checkout/abonnement/illimite", data={"email": "c@example.com"})
    assert response.status_code == 409
    create.assert_not_called()


def test_email_avec_majuscule_reconnu(app_module, client):  # noqa: F811
    _make_active_subscriber(app_module, "Abonne@Example.com")
    response, token = _commander(client, email="abonne@example.com ")
    assert token is None and "/verifier" in response.headers["Location"]


@pytest.mark.parametrize("page", ["/mentions-legales", "/cgv", "/confidentialite", "/resilier"])
def test_pages_legales(client, page):  # noqa: F811
    body = client.get(page).get_data(as_text=True)
    assert "None" not in body and "432 764 785" in body or page in ("/confidentialite", "/resilier")
    assert page in client.get("/").get_data(as_text=True)


@pytest.mark.parametrize("page", ["/", "/tarifs", "/modeles", "/formulaire", "/blog", "/ressources", "/a-propos",
                                  "/retroplanning-evenementiel", "/mon-compte", "/cancel"])
def test_aucun_traceur_ni_police_google_sans_accord(client, page):  # noqa: F811
    body = client.get(page).get_data(as_text=True)
    assert "<script async src=\"https://www.googletagmanager.com" not in body
    assert "fonts.googleapis.com" not in body
    assert 'id="bandeau-cookies"' in body and 'href="/cgv"' in body


def test_resiliation_en_ligne(client):  # noqa: F811
    demande = {"nom": "Léa <b>", "email": "lea@example.com"}
    recap = client.post("/resilier", data=demande).get_data(as_text=True)
    assert "Notification de la résiliation" in recap
    with patch("routes_legal.send_email") as email:
        fin = client.post("/resilier", data={**demande, "etape": "notifier"})
    assert fin.status_code == 200 and email.call_count == 2
    assert "<b>" not in email.call_args_list[0].args[2]


def test_suivi_du_parcours(app_module, client):  # noqa: F811
    client.post("/suivi", data={"e": "visite", "s": "linkedin"})
    client.post("/suivi", data={"e": "visite", "s": "linkedin"})
    client.post("/suivi", data={"e": "achat"})  # reserve au serveur
    _, token = _commander(client)
    _revenir_de_stripe(client, token)
    _revenir_de_stripe(client, token)
    with app_module.app.app_context():
        stats = app_module.statistiques()
    etapes = dict(stats["etapes"])
    assert stats["sources"] == [("linkedin", 2)]
    assert etapes["Commande envoyée"] == 1 and etapes["Achat à l'acte payé"] == 1
    assert client.get("/admin/statistiques").status_code == 302


def test_identite_legale_complete(client):  # noqa: F811
    mentions = client.get("/mentions-legales").get_data(as_text=True)
    for valeur in ("SARL", "45 734,71 €", "Montpellier 432 764 785", "FR01 432 764 785", "Sylvain Lombardi"):
        assert valeur in mentions
    assert "CM2C" in client.get("/cgv").get_data(as_text=True)


def test_paiements_des_autres_sites_ignores(app_module, client):  # noqa: F811
    from models_billing import Customer, OneTimePayment
    from billing import concerne_ce_site

    tshirt = {"id": "cs_t", "mode": "payment", "payment_status": "paid", "amount_total": 2490, "customer_email": "x@example.com",
              "metadata": {"order_number": "TDM-1", "site": "T-shirt du moment"}}
    assert _webhook(client, "checkout.session.completed", tshirt).status_code == 200
    assert _webhook(client, "checkout.session.completed", {**tshirt, "id": "cs_u", "mode": "subscription", "metadata": {}}).status_code == 200
    with app_module.app.app_context():
        assert OneTimePayment.query.count() == 0 and Customer.query.count() == 0
    # Paiement commence avant la mise a jour, sans repere "site".
    assert concerne_ce_site({"metadata": {"type": "one_time", "token": "a"}})


def test_chaque_paiement_porte_le_nom_du_site(client):  # noqa: F811
    session = SimpleNamespace(url="https://checkout.stripe.com/x")
    with patch("billing.stripe.checkout.Session.create", return_value=session) as create:
        client.post("/checkout", data=_checkout_payload("client@example.com"))
    params = create.call_args.kwargs
    assert params["metadata"]["site"] == params["payment_intent_data"]["metadata"]["site"] == "retroplanning.eu"
