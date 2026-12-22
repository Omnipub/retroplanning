from flask import Flask, render_template, request, send_file, redirect, session, url_for, abort
from markupsafe import Markup
from datetime import datetime, timezone
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError
import hashlib
import io
import os
import uuid
import json
from zoneinfo import ZoneInfo
import re
import unicodedata
import urllib.parse
import time
from collections import deque
from xml.sax.saxutils import escape

import frise

app = Flask(__name__)

CONTACT_EMAIL = "contact@retroplanning.eu"
PRIX_HT = 2.00
PRIX_TTC = round(PRIX_HT * 1.20, 2)
SITE_URL = "https://www.retroplanning.eu"

# Numero commercial affiche aux visiteurs (hero + footer de la landing) : standard
# d'accueil dedie au site, distinct du numero legal d'Omnipub ci-dessous. A ne PAS
# utiliser dans les mentions legales / le schema LocalBusiness, qui doivent rester
# sur les coordonnees de l'entite juridique (voir ENTREPRISE).
CONTACT_PHONE_DISPLAY = "01 59 48 00 94"
CONTACT_PHONE_TEL = "+33159480094"

# Coordonnees publiques de l'editeur (page /a-propos, footer, balisage LocalBusiness).
ENTREPRISE = {
    "nom": "Omnipub",
    "adresse": "Parc Mermoz, 199 rue Hélène Boucher",
    "cp": "34170",
    "ville": "Castelnau-le-Lez",
    "region": "Occitanie",
    "pays": "FR",
    "telephone": "+33499136333",
    "telephone_affichage": "04 99 13 63 33",
    "siret": "432 764 785 00023",
    # Mentions legales : memes informations que sur tshirtdumoment.com.
    "forme_juridique": "SARL",
    "capital": "45 734,71 €",
    "rcs": "Montpellier 432 764 785",
    "tva": "FR01 432 764 785",
    "directeur_publication": "Sylvain Lombardi, gérant",
    "mediateur": "CM2C, 49 rue de Ponthieu, 75008 Paris, téléphone 01 89 47 00 14, cm2c.net",
}

# Profils reseaux sociaux officiels de la marque (footer + schema Organization/
# LocalBusiness "sameAs"). Renseigner une URL ici suffit a la propager partout ;
# laisser a None tant que le profil n'existe pas encore.
SOCIAL_LINKS = {
    "linkedin": "https://www.linkedin.com/company/137853902/",
    "instagram": "https://www.instagram.com/retroplanning/",
    "facebook": None,
    "x": None,
    "youtube": None,
}

ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")
if not ADMIN_PASSWORD:
    raise RuntimeError("La variable d'environnement ADMIN_PASSWORD doit etre definie")

app.secret_key = os.environ.get("FLASK_SECRET_KEY")
if not app.secret_key:
    raise RuntimeError("La variable d'environnement FLASK_SECRET_KEY doit etre definie")
GA_ID = "G-NW27CME5X7"

database_url = os.environ.get("DATABASE_URL", "sqlite:////tmp/retroplanning_blog.db")
if database_url.startswith("postgres://"):
    database_url = database_url.replace("postgres://", "postgresql://", 1)

app.config["SQLALCHEMY_DATABASE_URI"] = database_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
db = SQLAlchemy(app)

# --- Modeles sectoriels de retroplanning : voir retroplanning-templates/INTEGRATION.md ---
from templates_secteurs import etapes_modele, get_template, list_templates  # noqa: E402
from routes_templates import templates_bp  # noqa: E402
app.register_blueprint(templates_bp)
# --- Stripe billing (facturation) : voir retroplanning-stripe/INTEGRATION.md ---
# db est deja defini juste au-dessus : on importe les modeles ici (pour db.create_all())
# et on enregistre le blueprint des routes de facturation Stripe.
from models_billing import Customer, Subscription, UsageRecord, OneTimePayment, EmailVerification  # noqa: E402,F401
from routes_billing import billing_bp  # noqa: E402
app.register_blueprint(billing_bp)
# Acces direct au generateur pour un email d'abonne actif (bypass paiement) :
# voir routes_billing.check_access_or_redirect / billing.get_access_status / billing.record_usage
from routes_billing import check_access_or_redirect, has_running_subscription # noqa: E402
from billing import record_usage, create_one_time_checkout, get_checkout_session, get_invoice_url_for_session, _sget # noqa: E402
from routes_billing import SITE_URL as BILLING_SITE_URL # noqa: E402
# Verification qu'un email saisi est bien possede par la personne (OTP) : voir
# email_verification.py -- protege le bypass paiement abonne sur /checkout.
from orders import claim_confirmation, get_order, save_order  # noqa: E402
from suivi import compter, statistiques, suivi_bp  # noqa: E402
from routes_legal import legal_bp  # noqa: E402
app.register_blueprint(suivi_bp)
app.register_blueprint(legal_bp)
from email_verification import (  # noqa: E402
    create_and_send_code,
    verify_code,
    cookie_confirms_email,
    set_verified_email_cookie,
)
# Email de confirmation apres generation reussie (lien d'acces + instructions,
# pas seulement la facture) : voir notifications.py.
from notifications import send_order_confirmation_email  # noqa: E402

HOME_FAQS = [
    {
        "question": "Qu'est-ce qu'un rétroplanning ?",
        "answer": "Un rétroplanning est un planning construit à rebours : on part de la date finale (événement, livraison, lancement) et on remonte le temps pour fixer la date limite de chaque étape. Il fait apparaître les jalons critiques, comme la validation d'un BAT ou le lancement de la fabrication, et les marges disponibles avant l'échéance."
    },
    {
        "question": "Comment faire un rétroplanning événementiel efficace ?",
        "answer": "Partez de la date de l'événement, listez les livrables indispensables, puis remontez le temps en estimant la durée de chaque étape et une marge de sécurité. Placez en priorité les jalons qui bloquent la suite : réservation du lieu, validation des visuels, fabrication et livraison. Enfin, partagez la frise avec tous les intervenants."
    },
    {
        "question": "Quelle différence entre un rétroplanning et un diagramme de Gantt ?",
        "answer": "Le diagramme de Gantt détaille toutes les tâches, leurs durées et leurs dépendances pour piloter un projet au quotidien. Le rétroplanning se concentre sur quelques jalons clés calculés à rebours depuis la date finale : il sert à caler les échéances et à les présenter simplement à un client ou à une équipe."
    },
    {
        "question": "À qui s'adresse le générateur de rétroplanning ?",
        "answer": "Il est conçu pour les agences de communication, organisateurs d'événements, imprimeurs et chefs de projet qui doivent présenter un calendrier clair à un client. Il sert aussi aux particuliers et associations pour un mariage, un déménagement, des travaux ou un événement caritatif, grâce à dix modèles pré-remplis."
    },
    {
        "question": "Faut-il créer un compte ?",
        "answer": "Non pour un rétroplanning à l'acte : vous choisissez un modèle, saisissez vos jalons, vérifiez l'aperçu gratuit, payez 2,40 € TTC et téléchargez immédiatement vos fichiers. Seuls les abonnements Starter 10 et Illimité sont rattachés à votre adresse email, pour gérer l'accès et la résiliation en libre-service."
    },
    {
        "question": "Le générateur calcule-t-il les dates à ma place ?",
        "answer": "Oui. Indiquez la date finale : l'outil remonte le temps et propose la date limite de chaque étape à partir du délai conseillé, que vous pouvez modifier. Il évite les week-ends et les jours fériés français, et peut compter en jours ouvrés."
    },
    {
        "question": "Combien de jalons puis-je ajouter ?",
        "answer": "Le générateur accepte jusqu'à douze étapes avant la date finale. Les textes ne se chevauchent jamais, même quand les dates sont rapprochées. Pour un document présenté à un client, cinq à huit jalons décisifs restent plus lisibles qu'une longue liste de tâches."
    },
    {
        "question": "Puis-je personnaliser les couleurs et les coordonnées ?",
        "answer": "Oui. Vous ajoutez votre logo, choisissez deux couleurs pour coller à votre charte graphique et renseignez vos propres coordonnées (société, téléphone, email, site) en pied de page. Le rendu est en marque blanche : aucune mention de Rétroplanning.eu n'apparaît sur la frise exportée."
    },
    {
        "question": "Le fichier est-il modifiable après téléchargement ?",
        "answer": "Oui, avec le fichier PowerPoint : chaque texte, date et forme de la diapositive reste modifiable. Vous recevez aussi un PDF prêt à imprimer et une image PNG haute définition. Un aperçu gratuit vous permet de tout vérifier avant de payer."
    },
    {
        "question": "Vais-je recevoir une facture ?",
        "answer": "Oui. Stripe génère automatiquement une facture acquittée au moment du paiement. Vous y accédez depuis la page de confirmation et par email ; pour un abonnement, toutes les factures restent disponibles dans votre espace client « Gérer mon abonnement »."
    },
    {
        "question": "Quelles sont les formules disponibles ?",
        "answer": "Trois formules : à l'acte à 2 € HT (2,40 € TTC) le rétroplanning, abonnement Starter 10 à 9,90 € HT (11,88 € TTC) par mois pour 10 rétroplannings, et abonnement Illimité à 19,90 € HT (23,88 € TTC) par mois. Les abonnements sont sans engagement et résiliables à tout moment."
    }
]


class Article(db.Model):
    __tablename__ = "articles"

    id = db.Column(db.Integer, primary_key=True)
    titre = db.Column(db.String(220), nullable=False)
    slug = db.Column(db.String(240), nullable=False, unique=True, index=True)
    categorie = db.Column(db.String(80), nullable=False, default="Guides")
    extrait = db.Column(db.Text, nullable=False)
    resume = db.Column(db.Text, default="")
    contenu = db.Column(db.Text, nullable=False)
    points_cles = db.Column(db.Text, default="")
    image_url = db.Column(db.String(1000), default="")
    image_alt = db.Column(db.String(300), default="")
    meta_title = db.Column(db.String(70), default="")
    meta_description = db.Column(db.String(170), default="")
    faq_json = db.Column(db.Text, default="[]")
    statut = db.Column(db.String(20), nullable=False, default="brouillon")
    published_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow
    )

    @property
    def faqs(self):
        try:
            return json.loads(self.faq_json or "[]")
        except json.JSONDecodeError:
            return []

    @property
    def category_slug(self):
        return slugify(self.categorie)

    @property
    def cover_url(self):
        """Image de l'article servie depuis le domaine.

        Priorite : image_url si elle est hebergee sur retroplanning.eu, sinon la
        couverture generee static/img/blog/<slug>.png. Les images hebergees sur
        d'autres domaines sont ignorees : elles cassaient (domaine expire,
        SharePoint prive) et pointaient hors du site pour les moteurs.
        """
        url = (self.image_url or "").strip()
        if url.startswith("/") and not url.startswith("//"):
            return url
        if url.startswith(SITE_URL + "/"):
            return url[len(SITE_URL):]
        cover = os.path.join(app.static_folder, "img", "blog", (self.slug or "") + ".png")
        if self.slug and os.path.exists(cover):
            return "/static/img/blog/" + self.slug + ".png"
        return None

    @property
    def cover_alt(self):
        return self.image_alt or ("Illustration : " + (self.titre or ""))

    @property
    def is_scheduled(self):
        return bool(self.statut == "publie" and self.published_at and self.published_at > datetime.utcnow())

    @property
    def published_at_local(self):
        """Date de publication en heure de Paris, pour l'admin."""
        if not self.published_at:
            return None
        return self.published_at.replace(tzinfo=timezone.utc).astimezone(ZoneInfo("Europe/Paris"))

    @property
    def reading_minutes(self):
        return max(1, round(len((self.contenu or "").split()) / 220))


def _obfuscate_email(email):
    # Encode chaque caractere en entite HTML numerique : illisible pour un
    # grattage regex naif sur le HTML brut, mais decode normalement par les
    # navigateurs, les crawlers et les LLM (contrairement a une obfuscation
    # 100% JS, qui rend l'adresse invisible sans execution de script).
    return Markup("".join(f"&#{ord(c)};" for c in email))


def _version_statique():
    """Empreinte du CSS et du JS : leur adresse change a chaque modification, les
    navigateurs ne gardent donc jamais une ancienne mise en forme."""
    empreinte = hashlib.sha256()
    for nom in ("css/tailwind.css", "js/formulaire.js"):
        with open(os.path.join(app.static_folder, nom), "rb") as fichier:
            empreinte.update(fichier.read())
    return empreinte.hexdigest()[:10]


VERSION_STATIQUE = _version_statique()


@app.context_processor
def inject_globals():
    contact_user, _, contact_domain = CONTACT_EMAIL.partition("@")
    return {
        "ga_id": GA_ID,
        "version_statique": VERSION_STATIQUE,
        "contact_email": CONTACT_EMAIL,
        "contact_user": contact_user,
        "contact_domain": contact_domain,
        "contact_email_obfuscated": _obfuscate_email(CONTACT_EMAIL),
        "contact_phone_display": CONTACT_PHONE_DISPLAY,
        "contact_phone_tel": CONTACT_PHONE_TEL,
        "site_url": SITE_URL,
        "entreprise": ENTREPRISE,
        "social_links": SOCIAL_LINKS,
        "social_links_sameas": [url for url in SOCIAL_LINKS.values() if url],
    }


@app.template_filter("content_blocks")
def content_blocks(content):
    blocks = []
    paragraph = []

    def flush():
        nonlocal paragraph
        if paragraph:
            blocks.append(("p", " ".join(paragraph)))
            paragraph = []

    for line in (content or "").splitlines():
        line = line.strip()
        if not line:
            flush()
        elif line.startswith("### "):
            flush()
            blocks.append(("h3", line[4:]))
        elif line.startswith("## "):
            flush()
            blocks.append(("h2", line[3:]))
        elif line.startswith("- "):
            flush()
            blocks.append(("li", line[2:]))
        else:
            paragraph.append(line)

    flush()
    return blocks


def slugify(value):
    text = unicodedata.normalize("NFKD", value or "")
    text = text.encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return text or "article"


def unique_slug(title, article_id=None):
    base = slugify(title)
    candidate = base
    number = 2

    while True:
        existing = Article.query.filter_by(slug=candidate).first()
        if not existing or existing.id == article_id:
            return candidate
        candidate = f"{base}-{number}"
        number += 1


def is_admin():
    return bool(session.get("admin"))


HEX_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")


def clean_color(value, default):
    value = (value or "").strip()
    return value if HEX_COLOR.match(value) else default


def safe_filename(value):
    """Nom de fichier sans caractere interdit : un client nomme « Dupont / Martin »
    faisait echouer la generation, apres le paiement."""
    return slugify(value)[:60]


def planning_from_form(form):
    """Saisie du formulaire, nettoyee. Sert a l'apercu, a la commande et a l'admin."""
    def champ(nom, maxi=120):
        return form.get(nom, "").strip()[:maxi]

    lignes = list(zip(form.getlist("etape_label"), form.getlist("etape_date")))
    # Anciens noms de champs (label1, date1...) : page restee ouverte pendant une mise a jour.
    lignes += [(form.get(f"label{i}", ""), form.get(f"date{i}", "")) for i in range(1, 7)]
    logo = form.get("logo", "")
    return {
        "titre": champ("titre", 80),
        "nom_client": champ("client"),
        "nom_evenement": champ("evenement"),
        "libelle_final": champ("libelle_final", 80),
        "date_event": champ("date_event", 10),
        "steps_raw": [
            (label.strip()[:100], date.strip()[:10]) for label, date in lignes if label.strip() and date.strip()
        ][:frise.MAX_ETAPES],
        "etapes_sans_date": [label.strip()[:100] for label, date in lignes if label.strip() and not date.strip()],
        "footer_societe": champ("footer_societe"),
        "phone": champ("phone", 40),
        "email_pied": champ("email_pied"),
        "web": champ("web"),
        "c_main": clean_color(form.get("c_main"), "#3F8078"),
        "c_alt": clean_color(form.get("c_alt"), "#75A097"),
        "logo": logo if frise.lire_logo(logo) else "",
        "compte_a_rebours": form.get("compte_a_rebours") == "1",
    }


def planning_steps(data):
    """Etapes datees, date finale comprise et toujours en dernier."""
    def lire(valeur):
        try:
            return datetime.strptime(valeur or "", "%Y-%m-%d")
        except ValueError:
            return None

    steps = [{"label": label, "date": lire(valeur)} for label, valeur in data.get("steps_raw", [])]
    steps = sorted((step for step in steps if step["date"]), key=lambda step: step["date"])
    finale = lire(data.get("date_event"))
    if finale:
        steps.append({"label": data.get("libelle_final") or "Jour J", "date": finale})
    return steps


def planning_errors(data):
    """Ce qui empeche de produire la frise (verifie avant tout paiement)."""
    steps = planning_steps(data)
    if not data.get("date_event") or not steps:
        return "Indiquez la date finale."
    if len(steps) < 2:
        return "Ajoutez au moins une étape avec son nom et sa date."
    if data.get("etapes_sans_date"):
        return f"Il manque la date de l'étape « {data['etapes_sans_date'][0]} »."
    if steps[-2]["date"] > steps[-1]["date"]:
        return f"L'étape « {steps[-2]['label']} » est placée après la date finale."
    return None


def planning_visuel(data):
    """Donnees de commande -> description attendue par frise.py."""
    # Avant decembre 2026, l'email de la commande servait aussi de pied de page.
    email_pied = data["email_pied"] if "email_pied" in data else data.get("email")
    return {
        "titre": data.get("titre") or "RÉTROPLANNING",
        "sous_titre": " | ".join(v for v in (data.get("nom_evenement"), data.get("nom_client")) if v),
        "etapes": planning_steps(data),
        "pied": " | ".join(v for v in (data.get("footer_societe"), data.get("phone"), email_pied, data.get("web")) if v),
        "c_main": clean_color(data.get("c_main"), "#3F8078"),
        "c_alt": clean_color(data.get("c_alt"), "#75A097"),
        "logo": data.get("logo"),
        "compte_a_rebours": data.get("compte_a_rebours", True),
    }


def send_planning(data, fmt):
    produire, mimetype = frise.FORMATS[fmt]
    return send_file(
        io.BytesIO(produire(planning_visuel(data))), mimetype=mimetype, as_attachment=True,
        download_name=f"retroplanning_{safe_filename(data.get('nom_client') or data.get('nom_evenement'))}.{fmt}",
    )


@app.route("/")
def landing():
    return render_template(
        "landing.html", faqs=HOME_FAQS, contact_email=CONTACT_EMAIL, secteurs=list_templates()
    )


@app.route("/a-propos")
def a_propos():
    return render_template("a_propos.html")


RESSOURCES_FAQS = [
    {
        "question": "Où trouver un modèle de rétroplanning gratuit ?",
        "answer": "Sur cette page : un modèle Excel qui calcule automatiquement les dates limites à partir de la date finale, trois modèles PDF (mariage, lancement de produit, conférence) et le guide Rétroplanning 101. Tous se téléchargent gratuitement, sans inscription.",
    },
    {
        "question": "Comment faire un rétroplanning sur Excel ?",
        "answer": "Saisissez la date finale dans une cellule, puis listez vos étapes avec, pour chacune, le nombre de jours avant l'échéance. Une formule qui soustrait ce nombre de la date finale donne la date limite de chaque étape. Le modèle Excel à télécharger ici fait ce calcul et colore les lignes à 7 jours de l'échéance ou une fois la date dépassée.",
    },
    {
        "question": "Quelle différence entre le modèle Excel et le générateur en ligne ?",
        "answer": "Le modèle Excel sert à calculer et suivre les dates limites. Le générateur en ligne de Rétroplanning.eu calcule aussi les dates et produit une frise visuelle à vos couleurs, sans mention du site, en PowerPoint modifiable, PDF et PNG. Il propose 10 modèles par type de projet et ne demande pas de créer de compte pour un rétroplanning à l'acte.",
    },
]


@app.route("/ressources")
def ressources():
    return render_template("ressources.html", ressources_faqs=RESSOURCES_FAQS)


EVENT_FAQS = [
    {
        "question": "Combien de temps à l'avance préparer un événement professionnel ?",
        "answer": "Comptez environ 3 mois pour un salon professionnel (jusqu'à 6 mois avec un stand ou des objets fabriqués sur mesure), environ 4 mois pour une conférence ou un séminaire et 2 à 3 mois pour une soirée d'entreprise. Le rétroplanning permet de vérifier, dès le départ, si le délai disponible est suffisant.",
    },
    {
        "question": "Quelles étapes mettre dans un rétroplanning événementiel ?",
        "answer": "Les jalons qui conditionnent la suite : réservation du lieu et des prestataires, validation des supports de communication, lancement de la production (impression, objets publicitaires, signalétique), logistique et briefing des équipes, puis le jour J. Cinq à huit jalons suffisent pour une frise lisible.",
    },
    {
        "question": "Combien de temps avant un salon commander ses goodies ?",
        "answer": "Six à huit semaines avant le salon pour des produits marqués en Europe, et au moins trois mois pour des produits fabriqués sur mesure en Asie. Ce délai couvre le devis, le BAT, la fabrication, le transport et une marge de sécurité.",
    },
    {
        "question": "Quel outil utiliser pour faire un rétroplanning événementiel ?",
        "answer": "Un tableur suffit pour calculer les dates limites : notre modèle Excel gratuit le fait automatiquement. Pour un document à présenter à un client, le générateur en ligne de Rétroplanning.eu calcule les dates et produit une frise à vos couleurs, en PowerPoint, PDF et PNG, dès 2,40 € TTC et sans création de compte. Pour un projet de plusieurs dizaines de tâches, un diagramme de Gantt complète le rétroplanning.",
    },
]


@app.route("/retroplanning-evenementiel")
def retroplanning_evenementiel():
    return render_template("retroplanning_evenementiel.html", event_faqs=EVENT_FAQS)


def page_formulaire(data=None, erreur=None, modele=None, charte=None, **contexte):
    """Le meme ecran sert au public, a l'admin et a la reprise d'une saisie."""
    if data:
        etapes = [{"label": label, "date": valeur, "jours": None} for label, valeur in data.get("steps_raw", [])]
        etapes += [{"label": label, "date": "", "jours": None} for label in data.get("etapes_sans_date", [])]
    elif modele:
        etapes = etapes_modele(modele)
        data = {"libelle_final": modele["libelle_final"]}
    else:
        etapes = []
        data = {}
    data = {**(charte or {}), **data}
    while len(etapes) < 3:
        etapes.append({"label": "", "date": "", "jours": None})
    return render_template(
        "index.html", v=data, etapes=etapes, erreur=erreur, modele=modele,
        prix=f"{PRIX_TTC:.2f}".replace(".", ","), max_etapes=frise.MAX_ETAPES,
        **{"action": "/checkout", "mode": "achat", **contexte},
    )


@app.route("/formulaire")
def index():
    order = get_order(request.args.get("reprendre", ""))
    if order and not order.get("paid"):
        return page_formulaire(order)
    modele = get_template(request.args.get("modele") or "")
    from espace import abonne_actif, charte_de
    from email_verification import verified_email
    email = verified_email()
    if email and abonne_actif(email):
        # Abonne deja reconnu : pas de paiement ni de code, et sa charte est en place.
        return page_formulaire(modele=modele, charte=charte_de(email), mode="abonne",
                               action="/espace/nouveau", email_abonne=email)
    return page_formulaire(modele=modele)


_apercus = {}
APERCUS_PAR_MINUTE = 40


def trop_d_apercus(adresse):
    """Limite simple, en memoire : protege le serveur d'un robot, pas d'un client."""
    maintenant = time.time()
    if len(_apercus) > 5000:
        _apercus.clear()
    recents = _apercus.setdefault(adresse, deque())
    while recents and recents[0] < maintenant - 60:
        recents.popleft()
    if len(recents) >= APERCUS_PAR_MINUTE:
        return True
    recents.append(maintenant)
    return False


@app.route("/apercu", methods=["POST"])
def apercu():
    """Apercu gratuit et filigrane, recalcule pendant la saisie."""
    data = planning_from_form(request.form)
    data["etapes_sans_date"] = []
    erreur = planning_errors(data)
    if erreur:
        return erreur, 422
    if trop_d_apercus(request.headers.get("X-Forwarded-For", request.remote_addr or "").split(",")[0]):
        return "Aperçu en pause quelques secondes.", 429
    response = app.response_class(frise.apercu(planning_visuel(data)), mimetype="image/png")
    response.headers["Cache-Control"] = "no-store"
    return response


def start_one_time_payment(order):
    checkout_session = create_one_time_checkout(
        email=order["email"],
        success_url=BILLING_SITE_URL + f"/success?token={order['token']}",
        cancel_url=BILLING_SITE_URL + f"/cancel?token={order['token']}",
        extra_metadata={"token": order["token"]},
    )
    return redirect(checkout_session.url, code=303)


@app.route("/checkout", methods=["POST"])
def checkout():
    token = uuid.uuid4().hex
    email = request.form.get("email", "").strip().lower()
    order = {
        **planning_from_form(request.form),
        "token": token,
        "email": email,
        "paid": False,
        "access_verified": False,
        "cgv_acceptees_le": datetime.utcnow().isoformat(timespec="seconds"),
    }

    # Tout ce qui empecherait de produire le visuel est refuse AVANT le paiement.
    erreur = planning_errors(order)
    if not erreur and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        erreur = "Indiquez l'email où recevoir votre fichier."
    if not erreur and request.form.get("cgv") != "oui":
        erreur = "Acceptez les conditions de vente pour continuer."
    if erreur:
        return page_formulaire(order, erreur=erreur), 400

    save_order(token, order)
    compter("commande")

    # --- Stripe billing : un email d'abonne actif genere sans repasser par un
    # paiement -- mais seulement une fois prouve que cette personne possede bien
    # cet email (code envoye par email), sinon n'importe qui connaissant
    # l'adresse d'un abonne consommerait gratuitement ses credits.
    access_error = check_access_or_redirect(email)
    if access_error is None:
        if cookie_confirms_email(email):
            order["access_verified"] = True
            save_order(token, order)
            return redirect(url_for("success", token=token, abonne="1"))
        return redirect(url_for("verifier", token=token))

    # Abonne dont le quota mensuel est epuise : on lui explique et il choisit, au
    # lieu de l'envoyer payer 2,40 EUR sans un mot.
    if access_error["error"] == "quota_depasse":
        return render_template("quota_atteint.html", token=token)

    return start_one_time_payment(order)


@app.route("/checkout/hors-quota", methods=["POST"])
def checkout_hors_quota():
    """Achat a l'acte choisi explicitement par un abonne au quota epuise."""
    order = get_order(request.form.get("token", ""))
    if not order:
        return commande_introuvable()
    return start_one_time_payment(order)


def commande_introuvable():
    return render_template(
        "message.html", titre="Commande introuvable",
        texte="Ce lien n'est plus valable. Si vous avez payé, écrivez-nous avec l'adresse email utilisée : nous retrouvons votre commande et vous renvoyons votre rétroplanning.",
    ), 404


@app.route("/verifier", methods=["GET", "POST"])
def verifier():
    token = request.values.get("token", "")
    order = get_order(token)
    if not order or not order.get("email"):
        return commande_introuvable()

    email = order["email"].strip()

    if request.method == "GET" or request.form.get("action") == "renvoyer":
        status = create_and_send_code(email)
        return render_template("verifier.html", token=token, email=email, error=None, status=status)

    ok, reason = verify_code(email, request.form.get("code", ""))
    if not ok:
        messages = {
            "wrong_code": "Code incorrect.",
            "expired": "Ce code a expiré, demandez-en un nouveau.",
            "too_many_attempts": "Trop de tentatives avec ce code, demandez-en un nouveau.",
            "no_pending_code": "Aucun code en attente, demandez-en un nouveau.",
        }
        return render_template(
            "verifier.html", token=token, email=email,
            error=messages.get(reason, "Erreur de vérification."), status=None,
        )

    order["access_verified"] = True
    save_order(token, order)
    response = redirect(url_for("success", token=token, abonne="1"))
    set_verified_email_cookie(response, email)
    return response


def finalize_order(token, order, invoice_url=None, is_subscriber=False):
    """Suites d'une commande acquise, une seule fois quel que soit le nombre
    d'appels (rechargement de /success, webhook Stripe...)."""
    if not claim_confirmation(token):
        return
    if is_subscriber:
        record_usage(order["email"])
        from espace import creer_planning
        creer_planning(order["email"], order)
    compter("generation_abonne" if is_subscriber else "achat")
    send_order_confirmation_email(
        order.get("email"),
        download_url=SITE_URL + url_for("download", fmt="png", token=token),
        invoice_url=invoice_url,
    )


@app.route("/success")
def success():
    token = request.args.get("token", "")
    order = get_order(token)
    if not order:
        return commande_introuvable()

    is_subscriber = request.args.get("abonne") == "1"
    invoice_url = None

    if is_subscriber:
        # L'acces abonne n'est jamais accorde sur la seule foi du parametre
        # d'URL : il doit avoir ete positionne par /verifier (code confirme)
        # ou par le cookie "navigateur deja verifie" repris dans /checkout.
        if not order.get("access_verified"):
            return "Accès non autorisé.", 403
    else:
        # Paiement a l'acte : on verifie reellement aupres de Stripe que CETTE
        # session a ete payee, et qu'elle correspond bien a CETTE commande (le
        # token est dans les metadata Stripe) -- pas de confiance dans l'URL,
        # jamais de generation sans paiement confirme.
        session_obj = get_checkout_session(request.args.get("session_id", ""))
        payment_status = _sget(session_obj, "payment_status") if session_obj else None
        session_token = _sget(_sget(session_obj, "metadata") or {}, "token") if session_obj else None
        if payment_status != "paid" or session_token != token:
            return "Accès non autorisé.", 403
        order["access_verified"] = True
        invoice_url = get_invoice_url_for_session(session_obj)

    order["paid"] = True
    save_order(token, order)
    finalize_order(token, order, invoice_url=invoice_url, is_subscriber=is_subscriber)

    return render_template(
        "success.html", token=token, order=order, contact_email=CONTACT_EMAIL,
        is_subscriber=is_subscriber, invoice_url=invoice_url,
    )


@app.route("/download/<any(png, pdf, pptx):fmt>/<token>")
def download(fmt, token):
    order = get_order(token)
    if not order:
        return commande_introuvable()
    if not order.get("paid"):
        return "Acces non autorise.", 403
    # Regenere a chaque demande : rien a conserver sur le disque du serveur.
    return send_planning(order, fmt)


@app.route("/cancel")
def cancel():
    order = get_order(request.args.get("token", ""))
    reprise = url_for("index", reprendre=order["token"]) if order and not order.get("paid") else "/modeles"
    return render_template("cancel.html", reprise=reprise)


PARIS_TZ = ZoneInfo("Europe/Paris")


def published_articles():
    """Articles visibles publiquement : publies et dont la date de publication est passee.

    Un article « publie » avec une date future est programme : il reste invisible
    (blog, sitemap, llms.txt, page article) jusqu'a cette date.
    """
    return Article.query.filter(
        Article.statut == "publie",
        Article.published_at.isnot(None),
        Article.published_at <= datetime.utcnow(),
    )


def parse_paris_datetime(value):
    """Convertit une saisie datetime-local (heure de Paris) en datetime UTC naif."""
    value = (value or "").strip()
    if not value:
        return None
    try:
        local = datetime.strptime(value[:16], "%Y-%m-%dT%H:%M").replace(tzinfo=PARIS_TZ)
    except ValueError:
        return None
    return local.astimezone(timezone.utc).replace(tzinfo=None)


@app.route("/blog")
def blog_index():
    articles = published_articles().order_by(Article.published_at.desc()).all()
    return render_template("blog_index.html", articles=articles, current_category=None)


@app.route("/blog/categorie/<category_slug>")
def blog_category(category_slug):
    articles = [
        article for article in published_articles().order_by(Article.published_at.desc()).all()
        if article.category_slug == category_slug
    ]
    if not articles:
        abort(404)
    return render_template("blog_index.html", articles=articles, current_category=articles[0].categorie)


@app.route("/blog/<slug>")
def blog_article(slug):
    article = published_articles().filter(Article.slug == slug).first_or_404()
    related = published_articles().filter(
        Article.categorie == article.categorie,
        Article.id != article.id
    ).order_by(Article.published_at.desc()).limit(3).all()
    return render_template("blog_article.html", article=article, related=related)


@app.route("/admin", methods=["GET", "POST"])
def admin_login():
    error = None
    if request.method == "POST":
        if request.form.get("password", "") == ADMIN_PASSWORD:
            session["admin"] = True
            return redirect(url_for("admin_dashboard"))
        error = "Mot de passe incorrect."
    return render_template("admin_login.html", error=error)


@app.route("/admin/dashboard")
def admin_dashboard():
    if not is_admin():
        return redirect(url_for("admin_login"))
    return render_template("admin_dashboard.html")


@app.route("/admin/statistiques")
def admin_statistiques():
    if not is_admin():
        return redirect(url_for("admin_login"))
    jours = 7 if request.args.get("jours") == "7" else 30
    return render_template("admin_statistiques.html", stats=statistiques(jours), jours=jours)


@app.route("/admin/generate", methods=["GET", "POST"])
def admin_generate():
    if not is_admin():
        return redirect(url_for("admin_login"))
    if request.method == "POST":
        data = planning_from_form(request.form)
        erreur = planning_errors(data)
        if erreur:
            return page_formulaire(data, erreur=erreur, action="/admin/generate", mode="admin"), 400
        fmt = request.form.get("format", "png")
        return send_planning(data, fmt if fmt in frise.FORMATS else "png")
    return page_formulaire(action="/admin/generate", mode="admin")


@app.route("/admin/blog")
def admin_blog():
    if not is_admin():
        return redirect(url_for("admin_login"))
    articles = Article.query.order_by(Article.updated_at.desc()).all()
    return render_template("admin_blog_list.html", articles=articles)


def save_article_from_form(article):
    article.titre = request.form.get("titre", "").strip()
    article.slug = unique_slug(request.form.get("slug", "").strip() or article.titre, article.id)
    article.categorie = request.form.get("categorie", "").strip() or "Guides"
    article.extrait = request.form.get("extrait", "").strip()
    article.resume = request.form.get("resume", "").strip()
    article.contenu = request.form.get("contenu", "").strip()
    article.points_cles = request.form.get("points_cles", "").strip()
    article.image_url = request.form.get("image_url", "").strip()
    article.image_alt = request.form.get("image_alt", "").strip()
    article.meta_title = request.form.get("meta_title", "").strip() or article.titre
    article.meta_description = request.form.get("meta_description", "").strip() or article.extrait

    faqs = []
    for index in range(1, 6):
        question = request.form.get(f"faq_q{index}", "").strip()
        answer = request.form.get(f"faq_a{index}", "").strip()
        if question and answer:
            faqs.append({"question": question, "answer": answer})

    article.faq_json = json.dumps(faqs, ensure_ascii=False)
    article.statut = "publie" if request.form.get("statut") == "publie" else "brouillon"

    scheduled_at = parse_paris_datetime(request.form.get("published_at_local"))
    if article.statut == "publie":
        if scheduled_at:
            article.published_at = scheduled_at
        elif not article.published_at:
            article.published_at = datetime.utcnow()
    if article.statut == "brouillon":
        article.published_at = None


LINKEDIN_HASHTAGS = {
    "mariage": ["#Mariage", "#OrganisationMariage"],
    "production": ["#Production", "#ObjetsPublicitaires"],
    "agences": ["#AgenceDeCommunication", "#Communication"],
    "evenementiel": ["#Evenementiel", "#Evenement"],
}
LINKEDIN_POST_MAX = 3000


def _first_sentences(text, max_chars):
    """Coupe un texte apres la derniere phrase complete tenant dans max_chars."""
    text = " ".join((text or "").split())
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars]
    end = max(cut.rfind(". "), cut.rfind(" ? "), cut.rfind(" ! "))
    return cut[: end + 1] if end > 0 else cut.rsplit(" ", 1)[0] + "…"


def build_linkedin_post(article):
    """Texte de post LinkedIn genere a partir d'un article publie."""
    url = (SITE_URL + "/blog/" + article.slug
           + "?utm_source=linkedin&utm_medium=social&utm_campaign=blog")
    intro = _first_sentences(article.resume or article.extrait, 520)
    points = [p.strip() for p in (article.points_cles or "").splitlines() if p.strip()][:4]
    hashtags = ["#Rétroplanning", "#GestionDeProjet"]
    hashtags += LINKEDIN_HASHTAGS.get(article.category_slug, [])

    parts = [article.titre, "", intro]
    if points:
        parts += ["", "À retenir :"] + ["→ " + p for p in points]
    parts += ["", "👉 Le guide complet : " + url, "", " ".join(hashtags)]
    return "\n".join(parts)[:LINKEDIN_POST_MAX]


@app.route("/admin/blog/<int:article_id>/linkedin")
def admin_blog_linkedin(article_id):
    if not is_admin():
        return redirect(url_for("admin_login"))
    article = Article.query.get_or_404(article_id)
    if article.statut != "publie":
        return redirect(url_for("admin_blog"))
    linkedin_page = (SOCIAL_LINKS.get("linkedin") or "").rstrip("/")
    return render_template(
        "admin_linkedin.html",
        article=article,
        post_text=build_linkedin_post(article),
        post_max=LINKEDIN_POST_MAX,
        linkedin_admin_url=(linkedin_page + "/admin/page-posts/published/") if linkedin_page else "https://www.linkedin.com/",
    )


@app.route("/admin/blog/nouveau", methods=["GET", "POST"])
def admin_blog_new():
    if not is_admin():
        return redirect(url_for("admin_login"))

    article = Article()
    if request.method == "POST":
        save_article_from_form(article)
        if not article.titre or not article.extrait or not article.contenu:
            return render_template(
                "admin_blog_form.html",
                article=article,
                error="Titre, extrait et contenu sont obligatoires."
            )
        db.session.add(article)
        db.session.commit()
        return redirect(url_for("admin_blog"))

    return render_template("admin_blog_form.html", article=article, error=None)


@app.route("/admin/blog/<int:article_id>/modifier", methods=["GET", "POST"])
def admin_blog_edit(article_id):
    if not is_admin():
        return redirect(url_for("admin_login"))

    article = Article.query.get_or_404(article_id)
    if request.method == "POST":
        save_article_from_form(article)
        if not article.titre or not article.extrait or not article.contenu:
            return render_template(
                "admin_blog_form.html",
                article=article,
                error="Titre, extrait et contenu sont obligatoires."
            )
        db.session.commit()
        return redirect(url_for("admin_blog"))

    return render_template("admin_blog_form.html", article=article, error=None)


@app.route("/admin/blog/<int:article_id>/supprimer", methods=["POST"])
def admin_blog_delete(article_id):
    if not is_admin():
        return redirect(url_for("admin_login"))

    article = Article.query.get_or_404(article_id)
    db.session.delete(article)
    db.session.commit()
    return redirect(url_for("admin_blog"))


@app.route("/admin/logout")
def admin_logout():
    session.pop("admin", None)
    return redirect("/")


@app.route("/llms.txt")
def llms_txt():
    lines = [
        "# Rétroplanning.eu",
        "",
        "> Générateur en ligne de rétroplannings événementiels et de production. "
        "L'utilisateur renseigne des jalons clés et une date d'échéance ; l'outil "
        "calcule les dates à rebours (jours ouvrés et fériés français compris) et génère une "
        "frise à ses couleurs et avec son logo. Aperçu gratuit, export PowerPoint modifiable, PDF et PNG.",
        "",
        "Rétroplanning.eu s'adresse aux agences de communication, organisateurs "
        "d'événements, chefs de projet et particuliers qui doivent visualiser les "
        "étapes clés menant à une date de livraison ou d'événement (mariage, salon "
        "professionnel, lancement de produit, déménagement, travaux, recrutement, "
        "événement associatif, soutenance de thèse).",
        "",
        "## Fonctionnement",
        "",
        "- Choix d'un modèle pré-rempli par type de projet, ou démarrage à vide, sur /modeles.",
        "- Saisie du client, de l'événement, des étapes clés avec leurs dates, des "
        "couleurs et du pied de page sur /formulaire.",
        "- Aperçu gratuit avec filigrane, puis export immédiat en PowerPoint modifiable, PDF et PNG.",
        "",
        "## Tarifs",
        "",
        "- À l'acte : 2,40€ TTC, un rétroplanning, exports PowerPoint, PDF et PNG immédiats.",
        "- Starter 10 : 11,88€ TTC par mois, jusqu'à 10 rétroplannings par mois.",
        "- Les abonnements incluent un espace : plannings enregistrés et modifiables, charte mémorisée, lien de validation pour le client, rappels par email.",
        "- Illimité : 23,88€ TTC par mois, rétroplannings illimités.",
        "- Paiement sécurisé via Stripe, résiliation en libre-service à tout moment.",
        "",
        "## Pages principales",
        "",
        "- [Accueil](" + SITE_URL + "/) : présentation de l'outil et des tarifs.",
        "- [Rétroplanning événementiel](" + SITE_URL + "/retroplanning-evenementiel) : guide pour organiser un événement à rebours de sa date.",
        "- [Choix du modèle](" + SITE_URL + "/modeles) : modèles pré-remplis par type de projet.",
        "- [Créer un rétroplanning](" + SITE_URL + "/formulaire) : formulaire de génération.",
        "- [Tarifs](" + SITE_URL + "/tarifs) : détail des 3 formules.",
        "- [Blog](" + SITE_URL + "/blog) : guides sur la gestion de projet événementiel et de production.",
        "- [Gérer mon abonnement](" + SITE_URL + "/mon-compte) : portail client en libre-service.",
        "- [À propos](" + SITE_URL + "/a-propos) : qui édite Rétroplanning.eu.",
        "- [Ressources gratuites](" + SITE_URL + "/ressources) : guide complet et modèles à télécharger (PDF, Excel).",
        "",
    ]
    try:
        articles = (
            published_articles()
            .order_by(Article.published_at.desc())
            .all()
        )
    except Exception:
        articles = []
    if articles:
        lines += ["## Guides du blog", ""]
        for article in articles:
            summary = (article.meta_description or article.extrait or "").strip()
            lines.append(
                "- [" + article.titre + "](" + SITE_URL + "/blog/" + article.slug + ")"
                + (" : " + summary if summary else "")
            )
        lines.append("")
    lines += ["## Questions fréquentes", ""]
    for faq in HOME_FAQS:
        lines += ["### " + faq["question"], "", faq["answer"], ""]
    lines += [
        "## Éditeur",
        "",
        "Rétroplanning.eu est édité par Omnipub (" + ENTREPRISE["ville"] + ", France). "
        "Contact : " + CONTACT_EMAIL + ".",
        "",
    ]
    return app.response_class("\n".join(lines), mimetype="text/plain")


@app.route("/robots.txt")
def robots():
    lines = [
        "User-agent: *",
        "Allow: /",
        "Disallow: /admin",
        "Disallow: /checkout",
        "Disallow: /success",
        "Disallow: /download",
        "Disallow: /espace",
        "Disallow: /p/",
        "",
        "Sitemap: " + SITE_URL + "/sitemap.xml",
        "",
    ]
    return app.response_class("\n".join(lines), mimetype="text/plain")


STATIC_PAGES_LASTMOD = {
    "/": "2026-12-22",
    "/retroplanning-evenementiel": "2026-12-22",
    "/modeles": "2026-12-22",
    "/tarifs": "2026-10-20",
    "/ressources": "2026-12-22",
    "/a-propos": "2026-10-20",
    "/mentions-legales": "2026-12-22",
    "/cgv": "2026-12-22",
    "/confidentialite": "2026-12-22",
}

# IndexNow (Bing, Yandex, Seznam, Naver...) : la cle publique est servie a la
# racine pour prouver la propriete du domaine. Voir scripts/indexnow_ping.py.
INDEXNOW_KEY = os.environ.get("INDEXNOW_KEY", "94a2325a2306a8657aa0f9a7fc56d46d")


@app.route("/<key>.txt")
def indexnow_key(key):
    if key != INDEXNOW_KEY:
        abort(404)
    return app.response_class(INDEXNOW_KEY, mimetype="text/plain")


# Cache navigateur/CDN des fichiers statiques : les images et PDF changent
# rarement ; le CSS reste court car son nom n'est pas versionne.
@app.after_request
def static_cache_headers(response):
    path = request.path
    if path.startswith("/static/") and response.status_code == 200:
        if path.endswith(".css"):
            response.headers["Cache-Control"] = "public, max-age=86400"
        else:
            response.headers["Cache-Control"] = "public, max-age=604800"
    return response


_sitemap_cache = {"content": None, "ts": 0}
SITEMAP_CACHE_TTL = 600


@app.route("/sitemap.xml")
def sitemap():
    import time
    now = time.time()
    if _sitemap_cache["content"] and (now - _sitemap_cache["ts"] < SITEMAP_CACHE_TTL):
        return app.response_class(_sitemap_cache["content"], mimetype="application/xml")

    # Dates reelles de derniere modification du contenu des pages statiques :
    # a mettre a jour a la main dans STATIC_PAGES_LASTMOD lors d'une modif de contenu.
    urls = [
        (SITE_URL + path, freq, prio, STATIC_PAGES_LASTMOD.get(path))
        for path, freq, prio in (
            ("/", "weekly", "1.0"),
            ("/retroplanning-evenementiel", "monthly", "0.9"),
            ("/modeles", "monthly", "0.8"),
            ("/tarifs", "monthly", "0.7"),
            ("/blog", "weekly", "0.9"),
            ("/ressources", "monthly", "0.6"),
            ("/a-propos", "yearly", "0.4"),
            ("/mentions-legales", "yearly", "0.2"),
            ("/cgv", "yearly", "0.2"),
            ("/confidentialite", "yearly", "0.2"),
        )
    ]

    try:
        for article in published_articles().all():
            modified = article.updated_at or article.published_at
            urls.append((
                SITE_URL + "/blog/" + article.slug, "monthly", "0.8",
                modified.date().isoformat() if modified else None,
            ))
    except Exception:
        # Base de donnees indisponible ou lente : on sert quand meme les pages statiques
        pass

    entries = []
    for location, frequency, priority, last_modified in urls:
        entries.append(
            "<url>"
            + "<loc>" + escape(location) + "</loc>"
            + ("<lastmod>" + last_modified + "</lastmod>" if last_modified else "")
            + "<changefreq>" + frequency + "</changefreq>"
            + "<priority>" + priority + "</priority>"
            + "</url>"
        )

    content = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        + '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + "".join(entries)
        + "</urlset>"
    )
    _sitemap_cache["content"] = content
    _sitemap_cache["ts"] = now

    return app.response_class(content, mimetype="application/xml")


# En fin de fichier : espace.py utilise les fonctions definies ci-dessus.
from espace import espace_bp, taches_du_jour  # noqa: E402
app.register_blueprint(espace_bp)


@app.before_request
def lancer_taches_du_jour():
    if not app.config.get("TESTING"):
        taches_du_jour(app)


def creer_tables(essais=5):
    """Plusieurs processus demarrent en meme temps : si un autre cree une table au meme
    moment, on recommence au lieu d'empecher le site de demarrer."""
    for essai in range(1, essais + 1):
        try:
            db.create_all()
            return
        except (IntegrityError, OperationalError, ProgrammingError):
            db.session.remove()
            if essai == essais:
                raise
            time.sleep(0.3 * essai)


with app.app_context():
    creer_tables()


if __name__ == "__main__":
    app.run(debug=True)
