# Rétroplanning.eu

Générateur de rétroplannings : dates calculées à rebours, aperçu gratuit, export PowerPoint, PDF et PNG.

- `app.py` : pages, formulaire, commande, téléchargement, blog, admin
- `frise.py` : mise en page et exports de la frise
- `static/js/formulaire.js` : calcul des dates et aperçu en direct
- `billing.py`, `routes_billing.py` : Stripe (achat à l'acte, abonnements)
- `espace.py` : espace abonné, validation client, rappels
- `orders.py` : commandes en base ; `suivi.py` : compteurs anonymes ; `routes_legal.py` : pages légales

Tests : `pytest tests/`. Après une modification des classes Tailwind : `npm run build:css`.
