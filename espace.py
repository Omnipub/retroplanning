# espace.py
# Espace abonne : plannings enregistres et modifiables, charte memorisee, lien de
# validation pour le client, rappels avant echeance.

import json
import secrets
import threading
from datetime import date, datetime, timedelta
from html import escape
from zoneinfo import ZoneInfo

from flask import Blueprint, abort, current_app, redirect, render_template, request, url_for

import frise
from app import SITE_URL, db, page_formulaire, planning_errors, planning_from_form, planning_steps, planning_visuel, send_planning
from billing import find_customer, get_access_status, record_usage
from email_client import send_email
from email_verification import (
    VERIFIED_EMAIL_COOKIE, create_and_send_code, set_verified_email_cookie, verified_email, verify_code,
)

espace_bp = Blueprint("espace", __name__)

CHAMPS_CHARTE = ("footer_societe", "phone", "email_pied", "web", "c_main", "c_alt", "logo")
CHOIX_RAPPEL = (0, 1, 3, 7, 14)
CONSERVATION_APRES_RESILIATION = timedelta(days=365)


# --- Tables ----------------------------------------------------------------

class PlanningEnregistre(db.Model):
    __tablename__ = "plannings_abonnes"

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(32), unique=True, nullable=False, default=lambda: secrets.token_hex(12))
    email = db.Column(db.String(255), nullable=False, index=True)
    data = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    partage = db.Column(db.String(64), unique=True, nullable=True)
    valide_le = db.Column(db.DateTime, nullable=True)
    valide_par = db.Column(db.String(120), nullable=True)
    rappel_jours = db.Column(db.Integer, nullable=False, default=0)

    @property
    def contenu(self):
        return json.loads(self.data)

    @property
    def etapes(self):
        return planning_steps(self.contenu)

    @property
    def prochaine(self):
        return next((e for e in self.etapes if e["date"].date() >= date.today()), None)


class Charte(db.Model):
    __tablename__ = "chartes_abonnes"

    email = db.Column(db.String(255), primary_key=True)
    data = db.Column(db.Text, nullable=False)


class RappelEnvoye(db.Model):
    __tablename__ = "rappels_envoyes"

    planning_id = db.Column(db.Integer, primary_key=True)
    etape = db.Column(db.String(120), primary_key=True)  # date + nom : une date deplacee relance un rappel


class TacheJour(db.Model):
    __tablename__ = "taches_jour"

    jour = db.Column(db.Date, primary_key=True)


# --- Acces -----------------------------------------------------------------

def abonne_actif(email):
    customer = find_customer(email) if email else None
    return bool(customer and customer.subscription and customer.subscription.is_active())


def charte_de(email):
    charte = db.session.get(Charte, email) if email else None
    return json.loads(charte.data) if charte else {}


def enregistrer_charte(email, data):
    charte = db.session.get(Charte, email) or Charte(email=email)
    charte.data = json.dumps({c: data.get(c, "") for c in CHAMPS_CHARTE}, ensure_ascii=False)
    db.session.add(charte)


def creer_planning(email, data):
    data = {c: v for c, v in data.items() if c not in ("token", "paid", "access_verified", "cgv_acceptees_le")}
    planning = PlanningEnregistre(email=email, data=json.dumps(data, ensure_ascii=False))
    db.session.add(planning)
    db.session.commit()
    return planning


def mon_planning(reference, modification=True):
    """Planning de la personne connectee. Sans abonnement actif, elle garde l'acces
    en lecture a ce qu'elle a cree."""
    email = verified_email()
    planning = PlanningEnregistre.query.filter_by(reference=reference, email=email).first() if email else None
    if not planning:
        abort(404)
    if modification and not abonne_actif(email):
        abort(403)
    return planning


# --- Connexion par code ----------------------------------------------------

@espace_bp.route("/espace", methods=["GET", "POST"])
def accueil():
    if request.method == "GET":
        email = verified_email()
        if not email:
            return render_template("espace_connexion.html", email="", attente=False, message=None)
        plannings = PlanningEnregistre.query.filter_by(email=email).order_by(PlanningEnregistre.updated_at.desc()).all()
        return render_template("espace.html", email=email, plannings=plannings, acces=get_access_status(email), actif=abonne_actif(email))

    email = request.form.get("email", "").strip().lower()
    code = request.form.get("code", "").strip()
    connu = find_customer(email) if email else None
    if not connu:
        return render_template("espace_connexion.html", email=email, attente=False,
                               message="Aucun abonnement trouvé pour cet email."), 404
    if not code:
        etat = create_and_send_code(email)
        message = "L'envoi du code a échoué. Réessayez dans quelques instants." if etat == "error" else None
        return render_template("espace_connexion.html", email=email, attente=True, message=message)
    ok, _ = verify_code(email, code)
    if not ok:
        return render_template("espace_connexion.html", email=email, attente=True,
                               message="Code incorrect ou expiré. Vous pouvez en demander un nouveau."), 401
    response = redirect(url_for("espace.accueil"), code=303)
    set_verified_email_cookie(response, email)
    return response


@espace_bp.route("/espace/deconnexion", methods=["POST"])
def deconnexion():
    response = redirect("/", code=303)
    response.delete_cookie(VERIFIED_EMAIL_COOKIE)
    return response


# --- Plannings -------------------------------------------------------------

@espace_bp.route("/espace/nouveau", methods=["POST"])
def nouveau():
    email = verified_email()
    if not abonne_actif(email):
        return redirect(url_for("espace.accueil"), code=303)
    data = planning_from_form(request.form)
    erreur = planning_errors(data)
    if not erreur and not get_access_status(email)["allowed"]:
        erreur = "Vous avez utilisé vos 10 rétroplannings du mois. Passez à l'Illimité depuis votre espace client, ou modifiez un planning existant."
    if erreur:
        return page_formulaire(data, erreur=erreur, mode="abonne", action="/espace/nouveau", email_abonne=email), 400
    if request.form.get("charte") == "1":
        enregistrer_charte(email, data)
    planning = creer_planning(email, data)
    record_usage(email)
    from suivi import compter
    compter("generation_abonne")
    return redirect(url_for("espace.planning", reference=planning.reference), code=303)


@espace_bp.route("/espace/planning/<reference>", methods=["GET", "POST"])
def planning(reference):
    planning = mon_planning(reference, modification=request.method == "POST")
    contexte = {"mode": "abonne", "action": url_for("espace.planning", reference=reference),
                "planning": planning, "email_abonne": planning.email, "actif": abonne_actif(planning.email),
                "choix_rappel": CHOIX_RAPPEL}
    if request.method == "GET":
        return page_formulaire(planning.contenu, enregistre=request.args.get("ok") == "1", **contexte)

    data = planning_from_form(request.form)
    erreur = planning_errors(data)
    if erreur:
        return page_formulaire(data, erreur=erreur, **contexte), 400
    ancien = planning_visuel(planning.contenu)
    planning.data = json.dumps(data, ensure_ascii=False)
    planning.updated_at = datetime.utcnow()
    if planning_visuel(data) != ancien:  # le client avait valide une autre version
        planning.valide_le = planning.valide_par = None
    if request.form.get("charte") == "1":
        enregistrer_charte(planning.email, data)
    db.session.commit()
    return redirect(url_for("espace.planning", reference=reference, ok="1"), code=303)


@espace_bp.route("/espace/planning/<reference>/copie")
def copie(reference):
    planning = mon_planning(reference)
    return page_formulaire(planning.contenu, mode="abonne", action="/espace/nouveau", email_abonne=planning.email, copie=True)


@espace_bp.route("/espace/planning/<reference>/<any(png, pdf, pptx):fmt>")
def telecharger(reference, fmt):
    return send_planning(mon_planning(reference, modification=False).contenu, fmt)


@espace_bp.route("/espace/planning/<reference>/supprimer", methods=["POST"])
def supprimer(reference):
    planning = mon_planning(reference, modification=False)
    RappelEnvoye.query.filter_by(planning_id=planning.id).delete()
    db.session.delete(planning)
    db.session.commit()
    return redirect(url_for("espace.accueil"), code=303)


@espace_bp.route("/espace/planning/<reference>/partage", methods=["POST"])
def partage(reference):
    planning = mon_planning(reference)
    planning.partage = secrets.token_urlsafe(24) if request.form.get("action") == "activer" else None
    planning.valide_le = planning.valide_par = None
    db.session.commit()
    return redirect(url_for("espace.planning", reference=reference) + "#suivi", code=303)


@espace_bp.route("/espace/planning/<reference>/rappels", methods=["POST"])
def rappels(reference):
    planning = mon_planning(reference)
    jours = request.form.get("jours", type=int)
    planning.rappel_jours = jours if jours in CHOIX_RAPPEL else 0
    db.session.commit()
    return redirect(url_for("espace.planning", reference=reference) + "#suivi", code=303)


# --- Page vue par le client de l'abonne ------------------------------------

def planning_partage(lien):
    planning = PlanningEnregistre.query.filter_by(partage=lien).first()
    if not planning:
        abort(404)
    return planning


@espace_bp.route("/p/<lien>", methods=["GET", "POST"])
def page_client(lien):
    planning = planning_partage(lien)
    version = str(int(planning.updated_at.timestamp()))
    erreur = None
    if request.method == "POST" and not planning.valide_le:
        nom = request.form.get("nom", "").strip()[:120]
        if request.form.get("version") != version:
            erreur = "Ce planning vient d'être modifié. Vérifiez la nouvelle version avant de la valider."
        elif not nom:
            erreur = "Indiquez votre nom pour valider."
        else:
            planning.valide_le, planning.valide_par = datetime.utcnow(), nom
            db.session.commit()
            try:
                send_email(
                    planning.email, "Votre rétroplanning a été validé",
                    f"<p><strong>{escape(nom)}</strong> a validé le rétroplanning « {escape(planning.contenu['nom_evenement'])} ».</p>"
                    f"<p><a href=\"{SITE_URL}{url_for('espace.planning', reference=planning.reference)}\">Ouvrir le planning</a></p>",
                )
            except Exception as exc:  # noqa: BLE001 -- la validation reste acquise
                print(f"[espace] email de validation non envoye : {exc!r}")
            return redirect(url_for("espace.page_client", lien=lien), code=303)
    return render_template("page_client.html", planning=planning, data=planning.contenu, version=version, lien=lien, erreur=erreur)


@espace_bp.route("/p/<lien>/frise.png")
def image_client(lien):
    response = current_app.response_class(frise.ecran(planning_visuel(planning_partage(lien).contenu)), mimetype="image/png")
    response.headers["Cache-Control"] = "private, max-age=300"
    return response


# --- Taches du jour --------------------------------------------------------

def envoyer_rappels(aujourd_hui):
    """Un seul email par planning et par jour, pour toutes les etapes qui approchent."""
    envoyes = 0
    for planning in PlanningEnregistre.query.filter(PlanningEnregistre.rappel_jours > 0).all():
        if not abonne_actif(planning.email):
            continue
        deja = {r.etape for r in RappelEnvoye.query.filter_by(planning_id=planning.id)}
        a_venir = {}
        for etape in planning.etapes:
            jours = (etape["date"].date() - aujourd_hui).days
            cle = f"{etape['date']:%Y-%m-%d} {etape['label']}"[:120]
            if 0 <= jours <= planning.rappel_jours and cle not in deja:
                a_venir[cle] = (etape, jours)
        if not a_venir:
            continue
        lignes = "".join(
            f"<li><strong>{escape(e['label'])}</strong> : {e['date']:%d/%m/%Y} ({'aujourd’hui' if j == 0 else 'demain' if j == 1 else f'dans {j} jours'})</li>"
            for e, j in a_venir.values()
        )
        nom = planning.contenu["nom_evenement"]
        try:
            send_email(
                planning.email, f"Échéances à venir : {nom}",
                f"<p>Prochaines étapes de « {escape(nom)} » :</p><ul>{lignes}</ul>"
                f"<p><a href=\"{SITE_URL}{url_for('espace.planning', reference=planning.reference)}#suivi\">Ouvrir le planning ou arrêter ces rappels</a></p>",
            )
        except Exception as exc:  # noqa: BLE001 -- sera retente demain
            print(f"[rappels] envoi impossible : {exc!r}")
            continue
        db.session.add_all(RappelEnvoye(planning_id=planning.id, etape=cle) for cle in a_venir)
        db.session.commit()
        envoyes += 1
    return envoyes


def purger_plannings(maintenant):
    """Efface les plannings un an apres la fin du dernier abonnement."""
    for (email,) in db.session.query(PlanningEnregistre.email).distinct().all():
        customer = find_customer(email)
        abonnements = customer.subscriptions if customer else []
        if any(s.is_running() for s in abonnements):
            continue
        fins = [s.updated_at or s.created_at for s in abonnements]
        if fins and max(fins) < maintenant - CONSERVATION_APRES_RESILIATION:
            for planning in PlanningEnregistre.query.filter_by(email=email):
                RappelEnvoye.query.filter_by(planning_id=planning.id).delete()
                db.session.delete(planning)
            Charte.query.filter_by(email=email).delete()
            db.session.commit()


_dernier_jour = None


def taches_du_jour(app):
    """Lancees par la premiere visite apres 7 h (heure de Paris) : pas de tache
    planifiee a configurer chez l'hebergeur. La table garantit un seul passage par
    jour, meme avec plusieurs processus."""
    global _dernier_jour
    maintenant = datetime.now(ZoneInfo("Europe/Paris"))
    if maintenant.hour < 7 or _dernier_jour == maintenant.date():
        return
    _dernier_jour = maintenant.date()

    def executer():
        with app.app_context(), app.test_request_context():
            try:
                db.session.add(TacheJour(jour=maintenant.date()))
                db.session.commit()
            except Exception:  # noqa: BLE001 -- deja faites aujourd'hui
                db.session.rollback()
                return
            envoyer_rappels(maintenant.date())
            purger_plannings(datetime.utcnow())

    threading.Thread(target=executer, daemon=True).start()
