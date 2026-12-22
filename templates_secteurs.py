# templates_secteurs.py
# Modeles de retroplanning par secteur d'activite, proposes comme point de depart
# dans l'ecran de generation (boutons "Je pars d'un modele").
#
# La derniere etape est toujours "Jour J" ; "jours" donne le delai des precedentes.
# Les etapes intermediaires sont entierement modifiables une fois le modele charge
# (renommer, deplacer, supprimer, en ajouter).

TEMPLATES_SECTEURS = {
    "mariage": {
        "label": "Mariage",
        "icone": "💍",
        "duree_recommandee_jours": 365,
        "description": "Sécurisez la réservation du lieu, le traiteur, les tenues et le plan de table jusqu'au jour J.",
        "jours": [365, 365, 300, 180, 90, 30, 14],
        "libelle_final": "Jour du mariage",
        "etapes": [
            "Lancement du projet",
            "Réservation du lieu",
            "Traiteur & photographe",
            "Tenues",
            "Faire-part",
            "Plan de table",
            "Essayages finaux",
            "Jour J",
        ],
    },
    "salon_professionnel": {
        "label": "Salon professionnel / stand événementiel",
        "icone": "🎪",
        "duree_recommandee_jours": 90,
        "description": "Cadrez la réservation du stand, les objets publicitaires et la logistique transport jusqu'à l'ouverture.",
        "jours": [100, 91, 43, 28, 7, 4],
        "libelle_final": "Ouverture du salon",
        "etapes": [
            "Lancement du projet",
            "Réservation du stand",
            "Design & objets publicitaires",
            "Communication invités",
            "Briefing équipe",
            "Logistique transport",
            "Jour J",
        ],
    },
    "lancement_produit": {
        "label": "Lancement de produit",
        "icone": "🚀",
        "duree_recommandee_jours": 60,
        "description": "Coordonnez supports de communication, presse, formation des équipes de vente et stock avant la sortie.",
        "jours": [60, 28, 14, 7, 7, 3],
        "libelle_final": "Lancement",
        "etapes": [
            "Lancement du projet",
            "Production des supports",
            "Communication presse",
            "Formation équipe vente",
            "Teasing réseaux sociaux",
            "Stock & logistique",
            "Jour J",
        ],
    },
    "demenagement": {
        "label": "Déménagement",
        "icone": "📦",
        "duree_recommandee_jours": 60,
        "description": "N'oubliez ni les devis déménageurs, ni les résiliations, ni les cartons, ni les démarches administratives.",
        "jours": [75, 63, 30, 21, 14],
        "libelle_final": "Déménagement",
        "etapes": [
            "Lancement du projet",
            "Devis déménageurs",
            "Résiliations & réexpédition courrier",
            "Cartons",
            "Démarches administratives",
            "Jour J",
        ],
    },
    "travaux_renovation": {
        "label": "Travaux / rénovation",
        "icone": "🔨",
        "duree_recommandee_jours": 90,
        "description": "Suivez les devis artisans, les permis, le choix des matériaux et le planning des intervenants.",
        "jours": [120, 108, 108, 80, 59],
        "libelle_final": "Fin des travaux",
        "etapes": [
            "Lancement du projet",
            "Devis artisans",
            "Permis / déclarations",
            "Choix des matériaux",
            "Planning intervenants",
            "Jour J",
        ],
    },
    "recrutement": {
        "label": "Recrutement / onboarding",
        "icone": "🧑‍💼",
        "duree_recommandee_jours": 30,
        "description": "De la diffusion de l'offre à l'onboarding : entretiens, contrat et préparation du poste de travail.",
        "jours": [50, 45, 30, 21, 7],
        "libelle_final": "Prise de poste",
        "etapes": [
            "Lancement du projet",
            "Diffusion de l'offre",
            "Entretiens",
            "Contrat",
            "Préparation poste de travail",
            "Jour J",
        ],
    },
    "association": {
        "label": "Association / événement caritatif",
        "icone": "🤝",
        "duree_recommandee_jours": 90,
        "description": "Coordonnez la recherche de sponsors, la réservation du lieu, la communication et les bénévoles.",
        "jours": [90, 80, 70, 30, 14],
        "libelle_final": "Jour J",
        "etapes": [
            "Lancement du projet",
            "Recherche de sponsors",
            "Réservation du lieu",
            "Communication",
            "Bénévoles",
            "Jour J",
        ],
    },
    "these_memoire": {
        "label": "Soutenance de thèse / mémoire",
        "icone": "🎓",
        "duree_recommandee_jours": 90,
        "description": "Cadrez le plan, la rédaction, la relecture et la mise en forme avant la soutenance.",
        "jours": [90, 80, 60, 21, 10],
        "libelle_final": "Soutenance",
        "etapes": [
            "Lancement du projet",
            "Plan",
            "Rédaction",
            "Relecture",
            "Mise en forme",
            "Jour J",
        ],
    },
    "communication": {
        "label": "Campagne de communication",
        "icone": "📣",
        "duree_recommandee_jours": 77,
        "description": "Du brief à la diffusion : recommandation, créations, validation, production et presse.",
        "jours": [77, 56, 28, 26, 14, 7],
        "libelle_final": "Lancement de la campagne",
        "etapes": [
            "Brief et cadrage",
            "Validation de la recommandation",
            "Validation des créations",
            "BAT et lancement de la production",
            "Envoi du communiqué de presse",
            "Publications programmées",
            "Jour J",
        ],
    },
    "objets_publicitaires": {
        "label": "Commande d'objets publicitaires",
        "icone": "🎁",
        "duree_recommandee_jours": 61,
        "description": "Choix des produits, validation du BAT, fabrication, livraison et marge avant l'événement.",
        "jours": [61, 54, 46, 29, 11],
        "libelle_final": "Événement",
        "etapes": [
            "Choix des objets et des quantités",
            "Validation du devis",
            "Validation du BAT",
            "Lancement de la fabrication",
            "Livraison",
            "Jour J",
        ],
    },
}


def etapes_modele(modele):
    """Etapes avec leur delai conseille en jours avant la date finale. Les delais
    sont un point de depart, repris des articles du blog, que l'utilisateur ajuste."""
    return [
        {"label": label, "jours": jours, "date": ""}
        for label, jours in zip(modele["etapes"], modele["jours"])
    ]


def get_template(slug):
    """Retourne le modele correspondant au slug, ou None si inconnu."""
    return TEMPLATES_SECTEURS.get(slug)


def list_templates():
    """Retourne la liste des modeles pour affichage (boutons de selection)."""
    return [
        {"slug": slug, **data}
        for slug, data in TEMPLATES_SECTEURS.items()
    ]
