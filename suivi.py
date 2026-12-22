# suivi.py
# Mesure du parcours (visite -> modele -> formulaire -> paiement) par simples
# compteurs journaliers : aucun cookie, aucune adresse IP, aucun identifiant.
# Fonctionne donc pour tous les visiteurs, y compris ceux qui refusent Google
# Analytics. Consultation : /admin/statistiques.

import re
from datetime import date, datetime, timedelta

from flask import Blueprint, request

from app import db

suivi_bp = Blueprint("suivi", __name__)

ETAPES = [
    ("visite", "Arrivées sur le site"),
    ("modeles", "Page des modèles"),
    ("formulaire", "Formulaire ouvert"),
    ("commande", "Commande envoyée"),
    ("achat", "Achat à l'acte payé"),
    ("abonnement", "Abonnement souscrit"),
    ("generation_abonne", "Rétroplanning créé par un abonné"),
]
# Seuls ces evenements sont acceptes depuis le navigateur ; les autres (commande,
# achat...) ne sont comptes que par le serveur, donc non falsifiables.
EVENEMENTS_NAVIGATEUR = {"visite", "modeles", "formulaire"}


class CompteurJour(db.Model):
    __tablename__ = "compteurs_jour"

    jour = db.Column(db.Date, primary_key=True)
    evenement = db.Column(db.String(40), primary_key=True)
    source = db.Column(db.String(40), primary_key=True, default="")
    total = db.Column(db.Integer, nullable=False, default=0)


def compter(evenement, source=""):
    """Incremente un compteur. Ne doit jamais gener le parcours du client."""
    cle = {"jour": date.today(), "evenement": evenement, "source": source}
    try:
        for _ in range(2):
            if CompteurJour.query.filter_by(**cle).update(
                {"total": CompteurJour.total + 1}, synchronize_session=False
            ):
                db.session.commit()
                return
            try:
                db.session.add(CompteurJour(total=1, **cle))
                db.session.commit()
                return
            except Exception:  # ligne creee entre-temps par une autre requete
                db.session.rollback()
    except Exception as exc:  # noqa: BLE001
        db.session.rollback()
        print(f"[suivi] compteur {evenement} non enregistre : {exc!r}")


@suivi_bp.route("/suivi", methods=["POST"])
def recevoir():
    evenement = request.form.get("e", "")
    if evenement in EVENEMENTS_NAVIGATEUR:
        source = re.sub(r"[^a-z0-9_.-]", "", request.form.get("s", "").lower())[:40]
        compter(evenement, source if evenement == "visite" else "")
    return "", 204


def statistiques(jours=30):
    depuis = date.today() - timedelta(days=jours - 1)
    lignes = CompteurJour.query.filter(CompteurJour.jour >= depuis).all()
    totaux, sources = {}, {}
    for ligne in lignes:
        totaux[ligne.evenement] = totaux.get(ligne.evenement, 0) + ligne.total
        if ligne.evenement == "visite":
            sources[ligne.source or "direct ou inconnu"] = sources.get(ligne.source or "direct ou inconnu", 0) + ligne.total
    return {
        "etapes": [(libelle, totaux.get(cle, 0)) for cle, libelle in ETAPES],
        "sources": sorted(sources.items(), key=lambda item: -item[1])[:12],
    }
