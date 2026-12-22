# routes_legal.py
# Pages legales et demande de resiliation en ligne.

import os
import re
from html import escape

from flask import Blueprint, render_template, request

from email_client import send_email

legal_bp = Blueprint("legal", __name__)

LEGAL_LAST_UPDATE = "22 décembre 2026"

OVH = {
    "nom": "OVH SAS",
    "adresse": "2 rue Kellermann, 59100 Roubaix, France",
    "telephone": "1007",
    "site": "https://www.ovhcloud.com",
}
RENDER = {
    "nom": "Render Services, Inc.",
    "adresse": "525 Brannan Street, Suite 300, San Francisco, CA 94107, États-Unis",
    "telephone": None,
    "site": "https://render.com",
}


# Render definit la variable RENDER sur ses serveurs : la mention reste juste pendant le
# demenagement, quel que soit le serveur qui repond.
def hebergeur():
    return RENDER if os.environ.get("RENDER") else OVH


@legal_bp.app_context_processor
def inject_legal():
    return {"hebergeur": hebergeur(), "legal_last_update": LEGAL_LAST_UPDATE}


@legal_bp.route("/mentions-legales")
def mentions_legales():
    return render_template("mentions_legales.html")


@legal_bp.route("/cgv")
def cgv():
    return render_template("cgv.html")


@legal_bp.route("/confidentialite")
def confidentialite():
    return render_template("confidentialite.html")


@legal_bp.route("/resilier", methods=["GET", "POST"])
def resilier():
    """Resiliation sans connexion : saisie, recapitulatif, puis notification.

    La demande est transmise a l'editeur, qui resilie dans Stripe : la resiliation
    n'est pas automatique car rien ne prouve ici que l'email appartient au
    demandeur. Pour une resiliation immediate, l'abonne passe par /mon-compte."""
    from app import CONTACT_EMAIL

    if request.method == "GET":
        return render_template("resilier.html", etape="saisie", demande={}, erreur=None)

    demande = {
        champ: request.form.get(champ, "").strip()[:200]
        for champ in ("nom", "email", "reference", "date_souhaitee")
    }
    demande["email"] = demande["email"].lower()
    if not demande["nom"] or not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", demande["email"]):
        return render_template(
            "resilier.html", etape="saisie", demande=demande,
            erreur="Indiquez votre nom et l'email de votre abonnement.",
        ), 400

    if request.form.get("etape") != "notifier":
        return render_template("resilier.html", etape="recapitulatif", demande=demande, erreur=None)

    lignes = "".join(
        f"<li>{libelle} : {escape(demande[champ]) or 'non précisé'}</li>"
        for champ, libelle in (
            ("nom", "Nom"), ("email", "Email de l'abonnement"),
            ("reference", "Référence"), ("date_souhaitee", "Date souhaitée"),
        )
    )
    try:
        send_email(
            CONTACT_EMAIL, "Demande de résiliation d'abonnement",
            "<p>À traiter dans Stripe (résiliation en fin de période), puis confirmer la date de fin au client :</p>"
            f"<ul>{lignes}</ul>",
        )
        send_email(
            demande["email"], "Votre demande de résiliation est enregistrée",
            "<p>Nous avons bien reçu votre demande de résiliation :</p>"
            f"<ul>{lignes}</ul>"
            "<p>L'abonnement prend fin au terme de la période mensuelle déjà payée, sans frais ni pénalité. "
            "Nous vous confirmons la date exacte par email. Si vous n'êtes pas à l'origine de cette demande, "
            "répondez simplement à ce message.</p>",
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[resiliation] envoi impossible : {exc!r}")
        return render_template(
            "resilier.html", etape="recapitulatif", demande=demande,
            erreur="L'envoi a échoué. Réessayez, ou écrivez-nous directement par email.",
        ), 502
    return render_template("resilier.html", etape="confirmee", demande=demande, erreur=None)
