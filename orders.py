# orders.py
# Stockage des commandes de retroplanning en base de donnees.
#
# Avant : un fichier /tmp/orders.json, efface a chaque redemarrage du serveur --
# un client pouvait payer sur Stripe puis revenir sur "Commande introuvable", et
# les liens de telechargement envoyes par email mouraient au deploiement suivant.
# Ici, la commande survit aux redemarrages et le visuel est regenere a la demande.

import json
from datetime import datetime, timedelta

from app import db

UNPAID_RETENTION_DAYS = 30
PAID_RETENTION_DAYS = 365


class Order(db.Model):
    __tablename__ = "commandes_retroplanning"

    token = db.Column(db.String(64), primary_key=True)
    data = db.Column(db.Text, nullable=False)
    # Passe a True une seule fois (voir claim_confirmation) : sert de verrou pour
    # n'envoyer qu'un email et ne decompter qu'un credit par commande.
    confirmed = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)


def save_order(token, data):
    order = db.session.get(Order, token)
    if order is None:
        purge_old_orders()
        order = Order(token=token)
        db.session.add(order)
    order.data = json.dumps(data, ensure_ascii=False)
    db.session.commit()


def get_order(token):
    order = db.session.get(Order, token) if token else None
    return json.loads(order.data) if order else None


def claim_confirmation(token):
    """True pour le premier appelant seulement. Le webhook Stripe et le retour du
    client sur /success arrivent presque en meme temps : l'UPDATE conditionnel
    garantit qu'un seul des deux envoie l'email et decompte le credit."""
    updated = Order.query.filter_by(token=token, confirmed=False).update(
        {"confirmed": True}, synchronize_session=False
    )
    db.session.commit()
    return updated == 1


def purge_old_orders(now=None):
    now = now or datetime.utcnow()
    Order.query.filter(
        db.or_(
            db.and_(Order.confirmed.is_(False), Order.created_at < now - timedelta(days=UNPAID_RETENTION_DAYS)),
            Order.created_at < now - timedelta(days=PAID_RETENTION_DAYS),
        )
    ).delete(synchronize_session=False)
