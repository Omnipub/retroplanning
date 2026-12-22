# billing.py
# Logique Stripe : creation des sessions de paiement/abonnement, verification de quota,
# traitement des webhooks. A appeler depuis les routes Flask (voir routes_billing.py).
#
# Variables d'environnement requises (a definir sur Render, jamais en dur dans le code) :
#   STRIPE_SECRET_KEY            -> cle secrete Stripe (sk_live_... ou sk_test_...)
#   STRIPE_WEBHOOK_SECRET        -> secret de signature du endpoint webhook (whsec_...)
#   STRIPE_PRICE_ID_STARTER10    -> Price ID Stripe du plan "9,90EUR HT / 10 plannings"
#   STRIPE_PRICE_ID_UNLIMITED    -> Price ID Stripe du plan "19,90EUR HT / illimite"
#   STRIPE_PRICE_ID_ONE_TIME     -> Price ID Stripe du paiement a l'acte (2EUR TTC)
#   SITE_URL                     -> deja existant dans app.py (https://www.retroplanning.eu)
#
# NOTE D'INTEGRATION : `db` est importe depuis `app` (pas de module db.py separe dans ce projet).

import os
from datetime import datetime, timezone

import stripe
from app import db
from models_billing import Customer, Subscription, UsageRecord, OneTimePayment

stripe.api_key = os.environ.get("STRIPE_SECRET_KEY")

PRICE_ONE_TIME = os.environ.get("STRIPE_PRICE_ID_ONE_TIME")
PRICE_STARTER10 = os.environ.get("STRIPE_PRICE_ID_STARTER10")
PRICE_UNLIMITED = os.environ.get("STRIPE_PRICE_ID_UNLIMITED")

PLAN_QUOTAS = {
    "starter_10": 10,
    "illimite": None,  # None = pas de limite
}


def normalize_email(email):
    return (email or "").strip().lower()


def find_customer(email):
    """Client par email, sans tenir compte des majuscules (les telephones en
    ajoutent une en debut de champ)."""
    return Customer.query.filter(db.func.lower(Customer.email) == normalize_email(email)).first()


def has_running_subscription(email):
    customer = find_customer(email)
    return bool(customer) and any(sub.is_running() for sub in customer.subscriptions)


def plan_from_subscription(sub_obj):
    """Formule deduite du tarif Stripe en cours, ou None s'il est inconnu (ancien
    tarif archive) : dans ce cas on garde la formule deja enregistree."""
    items = _sget(_sget(sub_obj, "items") or {}, "data") or []
    price_id = _sget(_sget(items[0], "price") or {}, "id") if items else None
    if not price_id:
        return None
    return {PRICE_STARTER10: "starter_10", PRICE_UNLIMITED: "illimite"}.get(price_id)


def _sget(obj, key, default=None):
    """Recupere une valeur sur un objet retourne par le SDK Stripe (StripeObject) ou un
    dict classique. Les versions recentes du SDK Stripe (>=9) ne supportent plus .get()
    comme un dict standard sur StripeObject (leve AttributeError), d'ou ce petit
    utilitaire de compatibilite a utiliser partout a la place de obj.get(cle, defaut)."""
    try:
        return obj[key]
    except (KeyError, TypeError):
        return default


# Omnipub encaisse plusieurs sites sur le meme compte Stripe, et Stripe envoie
# chaque evenement a tous les webhooks du compte. Ce repere, pose sur chaque
# paiement, permet a chaque site de ne traiter que les siens (tshirtdumoment
# ecrit de meme metadata.site avec son propre nom).
SITE_STRIPE = "retroplanning.eu"


def concerne_ce_site(session_obj):
    metadata = _sget(session_obj, "metadata") or {}
    site = _sget(metadata, "site")
    if site:
        return site == SITE_STRIPE
    # Paiements crees juste avant l'ajout du repere : reconnus a leur "type".
    return _sget(metadata, "type") in ("one_time", "subscription")


# ---------------------------------------------------------------------------
# Creation des sessions Stripe Checkout
# ---------------------------------------------------------------------------

def _with_session_id(success_url):
    """Ajoute le placeholder {CHECKOUT_SESSION_ID} de Stripe a l'URL de succes, en
    utilisant '&' si success_url contient deja une query string (ex: ?token=...)
    pour ne jamais produire une URL avec deux '?' (ce qui corromprait le parsing
    des query params cote Flask, ex: request.args.get('token'))."""
    separator = "&" if "?" in success_url else "?"
    return success_url + separator + "session_id={CHECKOUT_SESSION_ID}"


def create_one_time_checkout(email, success_url, cancel_url, extra_metadata=None):
    """Paiement a l'acte, 2EUR TTC. Pas de compte necessaire au sens strict :
    Stripe cree/retrouve un Customer via l'email, mais aucun mot de passe n'est demande.

    extra_metadata (optionnel) : fusionne dans les metadata de la session, par
    exemple le token de commande locale -- permet a /success de verifier que la
    session Stripe payee correspond bien a CETTE commande, et pas de reutiliser
    un session_id d'un paiement legitime pour debloquer d'autres commandes."""
    metadata = {"site": SITE_STRIPE, "type": "one_time"}
    if extra_metadata:
        metadata.update(extra_metadata)
    session = stripe.checkout.Session.create(
        mode="payment",
        customer_email=email,
        line_items=[{"price": PRICE_ONE_TIME, "quantity": 1}],
        invoice_creation={"enabled": True},  # genere automatiquement une facture PDF
        success_url=_with_session_id(success_url),
        cancel_url=cancel_url,
        metadata=metadata,
        payment_intent_data={"description": f"{SITE_STRIPE} — rétroplanning à l'acte", "metadata": {"site": SITE_STRIPE}},
    )
    return session


def create_subscription_checkout(email, plan, success_url, cancel_url):
    """Abonnement mensuel resiliable. plan = 'starter_10' ou 'illimite'."""
    price_id = PRICE_STARTER10 if plan == "starter_10" else PRICE_UNLIMITED
    if not price_id:
        raise ValueError(f"Price ID Stripe manquant pour le plan '{plan}'")

    session = stripe.checkout.Session.create(
        mode="subscription",
        customer_email=email,
        line_items=[{"price": price_id, "quantity": 1}],
        success_url=_with_session_id(success_url),
        cancel_url=cancel_url,
        metadata={"site": SITE_STRIPE, "type": "subscription", "plan": plan},
        subscription_data={"description": f"{SITE_STRIPE} — abonnement", "metadata": {"site": SITE_STRIPE, "plan": plan}},
    )
    return session


def get_checkout_session(session_id):
    """Recupere une session Stripe Checkout par son ID (transmis par Stripe dans le
    redirect de succes). Retourne None si l'ID est vide ou si l'appel Stripe echoue,
    pour ne jamais bloquer l'affichage de la page de succes sur un souci reseau/API."""
    if not session_id:
        return None
    try:
        return stripe.checkout.Session.retrieve(session_id)
    except stripe.error.StripeError:
        return None


def get_invoice_url_for_session(session_obj):
    """A partir d'une session Checkout deja recuperee (mode='payment'), retourne
    l'URL de la facture Stripe generee automatiquement (invoice_creation active dans
    create_one_time_checkout), ou None si indisponible. C'est la seule source de
    verite pour le montant facture : on n'a plus de generation de facture "maison"."""
    if not session_obj:
        return None
    invoice_id = _sget(session_obj, "invoice")
    if not invoice_id:
        return None
    try:
        invoice = stripe.Invoice.retrieve(invoice_id)
    except stripe.error.StripeError:
        return None
    return _sget(invoice, "hosted_invoice_url")


def create_customer_portal_session(stripe_customer_id, return_url):
    """Lien vers le portail Stripe (facturation, resiliation en libre-service, sans compte
    a creer sur le site : gere entierement par Stripe)."""
    session = stripe.billing_portal.Session.create(
        customer=stripe_customer_id,
        return_url=return_url,
    )
    return session


# ---------------------------------------------------------------------------
# Verification de quota (palier "starter_10")
# ---------------------------------------------------------------------------

def current_period_key(now=None):
    now = now or datetime.now(timezone.utc)
    return now.strftime("%Y-%m")


def get_access_status(email):
    """
    Retourne un dict decrivant les droits d'un email pour generer un retroplanning :
      {"allowed": bool, "reason": str, "plan": str|None, "remaining": int|None}

    Logique :
      - Pas de client / pas d'abonnement actif -> paiement a l'acte requis (gere ailleurs)
      - Abonnement 'illimite' actif -> toujours autorise
      - Abonnement 'starter_10' actif -> autorise si compteur du mois < 10
    """
    customer = find_customer(email)
    if not customer or not customer.subscription or not customer.subscription.is_active():
        return {"allowed": False, "reason": "no_active_subscription", "plan": None, "remaining": None}

    sub = customer.subscription
    if sub.plan == "illimite":
        return {"allowed": True, "reason": "unlimited_plan", "plan": "illimite", "remaining": None}

    if sub.plan == "starter_10":
        period = current_period_key()
        usage = UsageRecord.query.filter_by(customer_id=customer.id, period=period).first()
        used = usage.count if usage else 0
        remaining = max(0, 10 - used)
        return {
            "allowed": remaining > 0,
            "reason": "quota_ok" if remaining > 0 else "quota_exceeded",
            "plan": "starter_10",
            "remaining": remaining,
        }

    return {"allowed": False, "reason": "unknown_plan", "plan": sub.plan, "remaining": None}


def record_usage(email):
    """A appeler juste apres une generation reussie de retroplanning, uniquement pour
    les comptes en abonnement (le paiement a l'acte n'a pas besoin de compteur)."""
    customer = find_customer(email)
    if not customer or not customer.subscription:
        return
    period = current_period_key()
    usage = UsageRecord.query.filter_by(customer_id=customer.id, period=period).first()
    if not usage:
        usage = UsageRecord(customer_id=customer.id, period=period, count=0)
        db.session.add(usage)
    usage.count += 1
    db.session.commit()


# ---------------------------------------------------------------------------
# Traitement des webhooks Stripe
# ---------------------------------------------------------------------------

def handle_webhook_event(payload, sig_header):
    """A appeler depuis la route /webhook/stripe. Verifie la signature puis dispatch
    l'evenement vers le bon handler. Leve stripe.error.SignatureVerificationError si
    la signature est invalide (la route doit repondre 400 dans ce cas)."""
    webhook_secret = os.environ.get("STRIPE_WEBHOOK_SECRET")
    event = stripe.Webhook.construct_event(payload, sig_header, webhook_secret)

    handlers = {
        "checkout.session.completed": on_checkout_completed,
        "customer.subscription.updated": on_subscription_updated,
        "customer.subscription.deleted": on_subscription_deleted,
        "invoice.paid": on_invoice_paid,
    }
    handler = handlers.get(event["type"])
    if handler:
        handler(event["data"]["object"])

    return event


def get_or_create_customer(email, stripe_customer_id):
    customer = find_customer(email)
    if not customer:
        customer = Customer(email=normalize_email(email), stripe_customer_id=stripe_customer_id)
        db.session.add(customer)
        db.session.commit()
    elif stripe_customer_id and customer.stripe_customer_id != stripe_customer_id:
        # Reabonnement : Stripe a cree un nouveau client. Le portail doit ouvrir
        # celui de l'abonnement en cours, sinon impossible de le resilier.
        customer.stripe_customer_id = stripe_customer_id
        db.session.commit()
    return customer


def on_checkout_completed(session_obj):
    if not concerne_ce_site(session_obj):
        return
    email = _sget(session_obj, "customer_email") or _sget(_sget(session_obj, "customer_details", {}) or {}, "email")
    stripe_customer_id = _sget(session_obj, "customer")
    mode = _sget(session_obj, "mode")

    if mode == "payment":
        # Stripe peut renvoyer plusieurs fois le meme evenement.
        if OneTimePayment.query.filter_by(stripe_checkout_session_id=session_obj["id"]).first():
            return
        # Paiement a l'acte : on trace le paiement, la facture est generee automatiquement
        # par Stripe (invoice_creation active dans create_one_time_checkout).
        invoice_url = None
        invoice_id = _sget(session_obj, "invoice")
        if invoice_id:
            invoice = stripe.Invoice.retrieve(invoice_id)
            invoice_url = _sget(invoice, "hosted_invoice_url")

        payment = OneTimePayment(
            email=email,
            stripe_checkout_session_id=session_obj["id"],
            stripe_payment_intent_id=_sget(session_obj, "payment_intent"),
            amount_ttc=(_sget(session_obj, "amount_total") or 0) / 100,
            invoice_url=invoice_url,
        )
        db.session.add(payment)
        db.session.commit()

        # Le client peut fermer l'onglet avant de revenir sur le site : la commande
        # est validee ici aussi, et il recoit son lien de telechargement par email.
        token = _sget(_sget(session_obj, "metadata") or {}, "token")
        if token and _sget(session_obj, "payment_status") == "paid":
            from app import finalize_order
            from orders import get_order, save_order

            order = get_order(token)
            if order:
                order["paid"] = True
                save_order(token, order)
                finalize_order(token, order, invoice_url=invoice_url)

    elif mode == "subscription":
        plan = _sget(_sget(session_obj, "metadata") or {}, "plan", "starter_10")
        customer = get_or_create_customer(email, stripe_customer_id)
        stripe_subscription_id = _sget(session_obj, "subscription")

        sub = Subscription.query.filter_by(stripe_subscription_id=stripe_subscription_id).first()
        nouveau = False
        if not sub:
            sub = Subscription(
                customer_id=customer.id,
                stripe_subscription_id=stripe_subscription_id,
                plan=plan,
                status="active",
            )
            db.session.add(sub)
            nouveau = True
        else:
            sub.plan = plan
            sub.status = "active"
        db.session.commit()
        if nouveau:
            from suivi import compter
            compter("abonnement")


def on_subscription_updated(sub_obj):
    sub = Subscription.query.filter_by(stripe_subscription_id=sub_obj["id"]).first()
    if not sub:
        return
    sub.status = _sget(sub_obj, "status", sub.status)
    sub.cancel_at_period_end = _sget(sub_obj, "cancel_at_period_end", False)
    # Changement de formule depuis le portail Stripe (Starter 10 <-> Illimite).
    sub.plan = plan_from_subscription(sub_obj) or sub.plan
    items = _sget(_sget(sub_obj, "items") or {}, "data") or []
    period_end = _sget(sub_obj, "current_period_end") or (
        _sget(items[0], "current_period_end") if items else None
    )
    if period_end:
        sub.current_period_end = datetime.fromtimestamp(period_end, tz=timezone.utc)
    db.session.commit()


def on_subscription_deleted(sub_obj):
    sub = Subscription.query.filter_by(stripe_subscription_id=sub_obj["id"]).first()
    if sub:
        sub.status = "canceled"
        db.session.commit()


def on_invoice_paid(invoice_obj):
    # Utile si vous voulez tracer chaque facture d'abonnement recurrente (historique complet).
    # Optionnel pour le MVP : Stripe envoie deja la facture par email automatiquement.
    pass
