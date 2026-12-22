# routes_billing.py
# Routes Flask a enregistrer dans app.py (via app.register_blueprint).
# Contient la logique de facturation Stripe (paiement a l'acte, abonnements, webhook).

from flask import Blueprint, request, redirect, jsonify, render_template, url_for
import os

import stripe
from billing import (
    create_subscription_checkout,
    create_customer_portal_session,
    get_access_status,
    get_checkout_session,
    find_customer,
    handle_webhook_event,
    has_running_subscription,
    normalize_email,
    _sget,
)
from email_verification import (
    cookie_confirms_email,
    create_and_send_code,
    make_pending_subscription_token,
    read_pending_subscription_token,
    set_verified_email_cookie,
    verify_code,
)

billing_bp = Blueprint("billing", __name__)

SITE_URL = os.environ.get("SITE_URL", "https://www.retroplanning.eu")

PLAN_LABELS = {"starter_10": "Starter 10", "illimite": "Illimité"}


# ---------------------------------------------------------------------------
# Page de choix d'offre
# ---------------------------------------------------------------------------

@billing_bp.route("/tarifs")
def tarifs():
    """Page presentant les 3 offres : 2EUR a l'acte / 9,90EUR (10 plannings) / 19,90EUR (illimite)."""
    return render_template("tarifs.html")


# ---------------------------------------------------------------------------
# Lancement des paiements
# ---------------------------------------------------------------------------

def _start_subscription_checkout(email, plan):
    checkout_session = create_subscription_checkout(
        email=email,
        plan=plan,
        success_url=SITE_URL + "/paiement/succes",
        cancel_url=SITE_URL + "/tarifs",
    )
    return redirect(checkout_session.url, code=303)


@billing_bp.route("/checkout/abonnement/<plan>", methods=["POST"])
def checkout_abonnement(plan):
    if plan not in ("starter_10", "illimite"):
        return jsonify({"error": "Plan inconnu"}), 400

    email = normalize_email(request.form.get("email"))
    if not email:
        return jsonify({"error": "Email requis"}), 400

    status = get_access_status(email)
    if has_running_subscription(email):
        # Deja un abonnement actif pour cet email : ne jamais creer une deuxieme
        # session Stripe (mode subscription cree systematiquement un nouveau
        # Customer + une nouvelle souscription independante -- ce serait un second
        # abonnement distinct, donc un double prelevement mensuel). On renvoie vers
        # la gestion de compte existante (le portail Stripe gere le changement de
        # plan sur l'abonnement en cours).
        return render_template(
            "abonnement_existant.html", email=email, plan_actuel=status["plan"] or find_customer(email).subscription.plan
        ), 409

    # Avant d'envoyer la personne payer sur Stripe : prouver qu'elle possede bien
    # cet email (code a usage unique), sinon n'importe qui pourrait initier un
    # abonnement -- et donc les emails de facturation Stripe qui suivent -- au nom
    # d'une adresse qui n'est pas la sienne. Si ce navigateur a deja prouve
    # posseder cet email il y a moins de 30 jours (cookie pose par /verifier,
    # /verifier-abonnement ou /mon-compte), on ne redemande pas de code.
    if cookie_confirms_email(email):
        return _start_subscription_checkout(email, plan)

    token = make_pending_subscription_token(email, plan)
    return redirect(url_for("billing.verifier_abonnement", token=token), code=303)


@billing_bp.route("/verifier-abonnement", methods=["GET", "POST"])
def verifier_abonnement():
    """Etape de verification par code (OTP) intercalee entre le choix d'un
    abonnement (/checkout/abonnement/<plan>) et le paiement Stripe. Le jeton
    signe transporte l'email et le plan choisis sans les exposer en clair."""
    token = request.values.get("token", "")
    pending = read_pending_subscription_token(token)
    if not pending:
        return redirect(url_for("billing.tarifs"))

    email = pending["email"]
    plan = pending["plan"]
    plan_label = PLAN_LABELS.get(plan, plan)

    if request.method == "GET" or request.form.get("action") == "renvoyer":
        status = create_and_send_code(email)
        return render_template(
            "verifier_abonnement.html", token=token, email=email,
            plan=plan, plan_label=plan_label, error=None, status=status,
        )

    ok, reason = verify_code(email, request.form.get("code", ""))
    if not ok:
        messages = {
            "wrong_code": "Code incorrect.",
            "expired": "Ce code a expiré, demandez-en un nouveau.",
            "too_many_attempts": "Trop de tentatives avec ce code, demandez-en un nouveau.",
            "no_pending_code": "Aucun code en attente, demandez-en un nouveau.",
        }
        return render_template(
            "verifier_abonnement.html", token=token, email=email,
            plan=plan, plan_label=plan_label,
            error=messages.get(reason, "Erreur de vérification."), status=None,
        ), 401

    # Recheck a la volee : si un abonnement actif a ete active entre-temps pour cet
    # email (deux onglets, code demande deux fois...), ne jamais creer une seconde
    # souscription Stripe -- meme logique qu'a l'entree du flux.
    status = get_access_status(email)
    if has_running_subscription(email):
        return render_template(
            "abonnement_existant.html", email=email, plan_actuel=status["plan"] or find_customer(email).subscription.plan
        ), 409

    response = _start_subscription_checkout(email, plan)
    set_verified_email_cookie(response, email)
    return response


@billing_bp.route("/paiement/succes")
def paiement_succes():
    # Stripe redirige ici apres paiement reussi. Le webhook (asynchrone) est la source
    # de verite pour l'activation reelle -- cette page ne fait qu'afficher un message
    # de confirmation immediat a l'utilisateur.
    session_obj = get_checkout_session(request.args.get("session_id", ""))
    is_subscription = bool(session_obj) and _sget(session_obj, "mode") == "subscription"
    email = None
    if session_obj:
        email = _sget(session_obj, "customer_email") or _sget(
            _sget(session_obj, "customer_details") or {}, "email"
        )
    return render_template("paiement_succes.html", is_subscription=is_subscription, email=email)


# ---------------------------------------------------------------------------
# Portail client (gestion abonnement / resiliation en libre-service)
# ---------------------------------------------------------------------------

@billing_bp.route("/mon-compte", methods=["GET", "POST"])
def mon_compte():
    """GET : page permanente (lien accessible depuis le footer et /tarifs) avec un
    formulaire email. POST : accorde l'acces au portail client Stripe (factures,
    moyen de paiement, resiliation) -- mais seulement une fois prouve que la
    personne possede bien cet email (code envoye par email), sinon n'importe qui
    connaissant l'adresse d'un abonne accederait a son portail de facturation."""
    if request.method == "GET":
        return render_template("mon_compte.html", error=None)

    email = normalize_email(request.form.get("email"))
    customer = find_customer(email) if email else None
    if not customer:
        return render_template(
            "mon_compte.html",
            error="Aucun compte abonné trouvé pour cet email.",
        ), 404

    if cookie_confirms_email(email):
        portal_session = create_customer_portal_session(
            stripe_customer_id=customer.stripe_customer_id,
            return_url=SITE_URL + "/",
        )
        return redirect(portal_session.url, code=303)

    code = request.form.get("code", "").strip()
    if request.form.get("action") == "renvoyer" or not code:
        status = create_and_send_code(email)
        return render_template("mon_compte.html", error=None, email=email, awaiting_code=True, status=status)

    ok, reason = verify_code(email, code)
    if not ok:
        messages = {
            "wrong_code": "Code incorrect.",
            "expired": "Ce code a expiré, demandez-en un nouveau.",
            "too_many_attempts": "Trop de tentatives avec ce code, demandez-en un nouveau.",
            "no_pending_code": "Aucun code en attente, demandez-en un nouveau.",
        }
        return render_template(
            "mon_compte.html", email=email, awaiting_code=True,
            error=messages.get(reason, "Erreur de vérification."),
        ), 401

    portal_session = create_customer_portal_session(
        stripe_customer_id=customer.stripe_customer_id,
        return_url=SITE_URL + "/",
    )
    response = redirect(portal_session.url, code=303)
    set_verified_email_cookie(response, email)
    return response


# ---------------------------------------------------------------------------
# Verification de quota avant generation (a appeler dans la route de generation existante)
# ---------------------------------------------------------------------------

def check_access_or_redirect(email):
    """A appeler en debut de la route de generation du retroplanning, pour les emails
    associes a un abonnement. Retourne None si acces autorise, sinon un dict d'erreur
    a renvoyer au front (redirection vers /tarifs avec message adapte)."""
    status = get_access_status(email)
    if status["allowed"]:
        return None
    if status["reason"] == "quota_exceeded":
        return {
            "error": "quota_depasse",
            "message": "Vous avez atteint vos 10 plannings ce mois-ci. "
                       "Passez a l'offre illimitee ou attendez le mois prochain.",
        }
    return {
        "error": "no_subscription",
        "message": "Aucun abonnement actif. Paiement a l'acte (2EUR) ou abonnement requis.",
    }


# ---------------------------------------------------------------------------
# Webhook Stripe
# ---------------------------------------------------------------------------

@billing_bp.route("/webhook/stripe", methods=["POST"])
def stripe_webhook():
    payload = request.data
    sig_header = request.headers.get("Stripe-Signature")

    try:
        handle_webhook_event(payload, sig_header)
    except stripe.error.SignatureVerificationError:
        return "Signature invalide", 400
    except Exception as exc:  # noqa: BLE001 -- on log largement pour diagnostiquer en prod
        import traceback
        print(f"[webhook stripe] erreur de traitement : {exc.__class__.__name__}: {exc}")
        traceback.print_exc()
        return "Erreur de traitement", 500

    return "", 200
