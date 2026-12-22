# Campagne janvier 2027 — jeudi 14 janvier, 7 h

---

**Titre**
Faire un rétroplanning sur Excel : les formules pas à pas

**Slug**
retroplanning-excel-formules

**Catégorie**
Guides

**Meta title** (70 caractères max)
Rétroplanning Excel : les formules pour calculer vos dates limites

**Meta description** (170 caractères max)
Construire un rétroplanning dans Excel ou Google Sheets : formules de dates à rebours, jours ouvrés, jours restants et alertes en couleur. Modèle gratuit à télécharger.

**Extrait**
Un rétroplanning dans Excel tient en quatre colonnes et trois formules. Voici comment calculer les dates limites à rebours, en jours calendaires ou ouvrés, et faire passer les lignes en orange puis en rouge à l'approche des échéances.

**Résumé** (encadré « En résumé »)
Dans Excel, un rétroplanning se construit avec la date finale dans une cellule fixe et, pour chaque étape, un délai en jours avant l'échéance. La date limite se calcule en soustrayant ce délai de la date finale, ou avec SERIE.JOUR.OUVRE pour compter en jours ouvrés. Une colonne « jours restants » et une mise en forme conditionnelle signalent les échéances proches. Le modèle gratuit de Rétroplanning.eu contient déjà le calcul en jours calendaires et les alertes.

**Contenu**

```
## La structure du tableau

Un rétroplanning dans Excel ou Google Sheets n'a besoin que de quatre colonnes :

- A : l'étape (réservation, BAT, fabrication, livraison…)
- B : le délai avant l'échéance, en jours
- C : la date limite, calculée
- D : les jours restants, calculés

La date finale se place dans une cellule à part, par exemple en B1, avec le libellé « Date finale » en A1. Le tableau commence à la ligne 3.

## Formule 1 : la date limite en jours calendaires

Dans C3, la formule soustrait le délai de la date finale :

=$B$1-B3

Le signe $ fige la référence à la date finale : en recopiant la formule vers le bas, chaque ligne utilise la même date finale et son propre délai. Pensez à mettre la colonne C au format date.

## Formule 2 : la date limite en jours ouvrés

Pour ne compter que les jours ouvrés, du lundi au vendredi, utilisez SERIE.JOUR.OUVRE (WORKDAY dans la version anglaise) avec un nombre de jours négatif, qui fait remonter le temps :

=SERIE.JOUR.OUVRE($B$1;-B3)

Pour exclure aussi les jours fériés, listez-les dans une plage, par exemple F3:F15, et ajoutez-la en troisième argument :

=SERIE.JOUR.OUVRE($B$1;-B3;$F$3:$F$15)

C'est utile dès qu'un fournisseur annonce ses délais en jours ouvrés, ce qui est le cas de la plupart des imprimeurs et fabricants.

## Formule 3 : les jours restants

Dans D3, la différence entre la date limite et la date du jour :

=C3-AUJOURDHUI()

Mettez la colonne D au format nombre. Un résultat négatif signifie que la date limite est dépassée. Pour compter en jours ouvrés, utilisez NB.JOURS.OUVRES(AUJOURDHUI();C3).

## Les alertes en couleur

Sélectionnez les lignes du tableau, puis Accueil > Mise en forme conditionnelle > Nouvelle règle > « Utiliser une formule ». Créez deux règles :

- Orange, échéance dans les 7 jours : =ET($C3-AUJOURDHUI()<=7;$C3>=AUJOURDHUI())
- Rouge, échéance dépassée : =$C3<AUJOURDHUI()

Ajoutez une colonne « Fait » si vous voulez exclure des alertes les étapes terminées, et ajoutez la condition $E3<>"x" à chaque règle.

## Exemple : un salon le mardi 13 avril 2027

Avec 13/04/2027 en B1 et ces délais en jours calendaires :

- Réservation du stand, 91 jours : 12/01/2027
- Validation du BAT, 43 jours : 01/03/2027
- Lancement de la fabrication, 41 jours : 03/03/2027
- Envoi des invitations, 28 jours : 16/03/2027
- Livraison du matériel, 7 jours : 06/04/2027

Changez la date finale en B1 : toutes les dates limites se recalculent.

## Les limites d'Excel pour un rétroplanning

Le tableur est parfait pour calculer et suivre les dates. Il l'est moins pour les présenter : une frise lisible demande du temps de mise en forme, et un tableau de chiffres convainc rarement un client en réunion. Notre article « Rétroplanning Excel, générateur gratuit ou outil de présentation » compare les options. Pour un document à présenter, le générateur de Rétroplanning.eu transforme vos dates en frise haute définition à vos couleurs.

## Télécharger le modèle

Le modèle Excel gratuit de la page Ressources contient déjà la structure, le calcul des dates limites en jours calendaires, les jours restants et les alertes en couleur, avec un exemple de salon professionnel. Pour passer en jours ouvrés, remplacez la formule de la colonne des dates limites par SERIE.JOUR.OUVRE comme indiqué plus haut. Il fonctionne dans Excel, LibreOffice et Google Sheets (Fichier > Importer).
```

**Points clés** (un par ligne)
```
Quatre colonnes suffisent : étape, délai, date limite, jours restants.
La date limite se calcule avec =$B$1-B3, en figeant la date finale.
SERIE.JOUR.OUVRE avec un délai négatif compte à rebours en jours ouvrés.
Une mise en forme conditionnelle signale les échéances proches ou dépassées.
Le modèle gratuit de Rétroplanning.eu contient déjà le calcul en jours calendaires et les alertes.
```

**FAQ**
```
Q1 : Comment faire un rétroplanning sur Excel ?
R1 : Placez la date finale dans une cellule fixe, listez les étapes avec leur délai en jours avant l'échéance, puis calculez chaque date limite avec une formule du type =$B$1-B3. Ajoutez une colonne de jours restants et une mise en forme conditionnelle pour repérer les échéances proches.

Q2 : Quelle formule Excel pour compter à rebours en jours ouvrés ?
R2 : SERIE.JOUR.OUVRE (WORKDAY en anglais) avec un nombre de jours négatif : =SERIE.JOUR.OUVRE(date_finale;-délai). Un troisième argument facultatif permet d'exclure une liste de jours fériés.

Q3 : Le modèle Excel de rétroplanning fonctionne-t-il dans Google Sheets ?
R3 : Oui. Importez le fichier dans Google Sheets (Fichier > Importer) : les formules de dates et la mise en forme conditionnelle sont conservées. Il fonctionne aussi dans LibreOffice.
```

Liens internes : modèle → /ressources ; article Excel vs générateur → /blog/retroplanning-excel-generateur-gratuit-ou-outil-de-presentation.
