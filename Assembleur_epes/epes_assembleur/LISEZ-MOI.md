# EPES – Création de projet de mission (prototype 0.6.18)

Génère le projet QGIS d'une mission à partir des **composants** d'un modèle
(styles `.qml`, mises en page `.qpt`, composition des cartes). Modèle fourni :
**Paysage éolien – état initial v0.6** (cartes 2-3-01 à 2-3-11).

## Modèles disponibles (un par Segment / Produit / Chapitre)

| Modèle (liste « Modèle » de la fenêtre) | Segment / Produit / Chapitre | Projet généré | Emprise des cartes |
| --- | --- | --- | --- |
| `paysage_eolien_ei` | Paysage / Éolien / 03 - État initial (nouvelle charte) | `8-PROJETS QGIS/3_Etat_Initial/Paysage/_<code>_ei_paysage.qgz` | AEPE + marge |
| `paysage_pv_ei` | Paysage / PV / 03 - État initial | `8-PROJETS QGIS/3_Etat_Initial/Paysage/_<code>_ei_paysage_pv.qgz` | AEPE + marge (seule aire d'étude du PV) |
| `eie_eolien_ei` | EIE / Éolien / 03 - État initial | `8-PROJETS QGIS/3_Etat_Initial/MP-MH/_<code>_ei_eie_eolien.qgz` | ZIP + 500 m |
| `eie_pv_ei` | EIE / PV / 03 - État initial | `8-PROJETS QGIS/3_Etat_Initial/MP-MH/_<code>_ei_eie_pv.qgz` | ZIP + 500 m |

Le périmètre de téléchargement est celui saisi dans la fenêtre, **sauf pour les données propres à l'EIE** :
elles sont téléchargées sur ZIP + 1 km au plus (cartes à 500 m + marge ; `extraction.json › tampon_max_km` des
modèles EIE). Une donnée aussi utilisée par un autre modèle embarqué (routes, bâti, végétation, communes…) garde le
périmètre saisi. Le journal indique « donnée propre à l'EIE : ZIP + 1 km » pour chaque donnée concernée et les
téléchargements partent par lots d'un même périmètre. Paysage PV : même fonctionnement que l'éolien
(couche de travail du consultant `paysage_travail.gpkg`, aires d'étude, étiquettes limitées aux aires, bouton
« Recalculer avec les aires d'étude »), avec la seule AEPE. EIE : le tampon de 500 m autour du bâti (carte 1-3-29)
est calculé à la création à partir de `bdtopo_bati` (dérivation « tampon », fichier
`4-DATA VECTEUR/Milieu_humain/bdtopo_bati_tampon_500m.gpkg`, créé seulement s'il n'existe pas).


## 0.6.18 – Intégration à PluginsInddigoDG (02/12/2026)

- Dans PluginsInddigoDG (dossier `Assembleur_epes`) : boîte à outils de traitements › PluginsInddigoDG ›
  **Outils › « Assembleur EPES »** ouvre cette fenêtre (aucun calcul dans la boîte à outils) ; le menu
  Extensions › EPES et la barre d'outils EPES sont chargés par PluginsInddigoDG. Une seule fenêtre, non modale.
  Lanceur : `lanceurs/assembleur_epes.py` de PluginsInddigoDG.
- « Publier les modèles » : sans choix mémorisé, la chaîne est cherchée d'abord à côté du plugin
  (`<dépôt>/outils/chaine.py`), puis dans `PROJET QGIS EPES/6-CODE/outils`.
- Plugin `epes_assembleur` installé séparément : à désinstaller quand PluginsInddigoDG le contient (sinon deux
  menus EPES ; la boîte à outils ouvre alors la fenêtre du plugin séparé).

## 0.6.17 – Deux emplacements GEORAMA (02/12/2026)

- Le plugin cherche la publication dans `C:\1drv\INDDIGO\GEOMATIQUE - GEORAMA\02-DEVELOPPEMENT\PROJET QGIS EPES\9-PUBLICATION`
  puis dans `C:\INDDIGO\GEOMATIQUE - GEORAMA\…\9-PUBLICATION` (SharePoint synchronisé à la racine de C:), après
  le dossier choisi avec « changer… ».
- `chemins.json` / `chemins.local.json` : `racine_georama` accepte une liste de chemins ; le premier qui existe
  est retenu (`EPES_RACINE` : chemins séparés par « ; »).

## 0.6.16 – Code séparable de GEORAMA (dépôt Forgejo) (02/12/2026)

- Le code (plugin, outils, configuration des volets) peut être rangé dans un dépôt (Forgejo) hors de
  `PROJET QGIS EPES` ; les fichiers partagés restent sur GEORAMA.
- **`chemins.json`** (racine du dépôt, versionné) : `racine_georama` (dossier PROJET QGIS EPES) et noms des
  sous-dossiers. **`chemins.local.json`** (même endroit, non versionné) : valeurs propres à un poste, par exemple
  quand le SharePoint est synchronisé ailleurs que dans `C:\1drv`. Ordre de recherche : variable `EPES_RACINE`,
  `chemins.local.json`, dossier parent du code (organisation actuelle), `chemins.json`.
  Contrôle : `python outils/chaine.py --chemins`.
- Fenêtre « Publier les modèles » : bouton **« Emplacement du code… »** pour choisir `outils/chaine.py` du dépôt
  (mémorisé sur le poste) ; sans choix, la chaîne est cherchée comme avant dans `PROJET QGIS EPES/6-CODE/outils`.
- Les postes des consultants ne sont pas concernés : le plugin lit toujours les modèles dans `9-PUBLICATION`.

## 0.6.15 – Données triées par source ; QGIS 3.44 (02/12/2026)

- Onglet Données : liste triée par source puis par nom (ordre alphabétique sans tenir compte des accents) ; les
  données cochées restent en tête, triées de la même façon.
- **Version de QGIS** : le plugin est destiné à fonctionner en **QGIS 3.44** (version cible des postes). Les
  développements et tests ont été faits en QGIS 3.28 : compatibilité 3.44 à vérifier. `qgisMinimumVersion` = 3.28.

## 0.6.14 – Source non répétée dans l'onglet Données (02/12/2026)

- « Source – Nom » : quand le nom de la donnée commence par la source (« RTE - Lignes aériennes », « INPN - ZNIEFF de
  type 1 », « ONF - Forêts Publiques ») ou se termine par elle entre parenthèses (« Éolien - Mâts (Géorisques) »,
  « … (Atlasanté) », « … (INSEE) »), elle n'est affichée qu'une fois. Affichage seulement : noms du Listing inchangés.

## 0.6.13 – Ergonomie « À la carte », « À la donnée », onglet Données (02/12/2026)

- **À la carte** : « Ajouter au projet en cours » fonctionne avec le fichier ZIP **ou la vue de la carte QGIS**.
  « Télécharger seulement » est grisé (sans objet pour des cartes).
  Avec la vue : le rectangle (vue + marge) est enregistré dans la mission
  (`4-DATA VECTEUR/Projet/emprise_carte_qgis_<date>.gpkg`) et tient lieu de ZIP : couche « Emprise de la carte QGIS »
  sans symbole ni étiquette, retirée des légendes ; les mises en page ajoutées sont cadrées dessus (variables de mise
  en page `@lyr_zip`, `@epes_tampon_km`), sauf si une AEPE est dessinée (prioritaire, comme d'habitude).
- **À la donnée** : deux boutons. « Ajouter au projet en cours » télécharge les données cochées absentes puis les
  affiche dans le groupe « Données téléchargées (EPES) » **avec le style du modèle** qui les utilise (couche nommée
  comme la donnée en priorité, puis ordre EIE éolien, EIE PV, Paysage éolien, Paysage PV ; donnée absente des modèles :
  style QGIS par défaut). « Télécharger seulement » range les données dans la mission sans les afficher.
- **Onglet Données** : chaque donnée est présentée « Source – Nom de la donnée » (ex. « IGN – Routes »), sans le thème.
  Source = nouvelle colonne « Source » du Listing données (onglet Plugin transcription), à défaut déduite de la
  nomenclature ou du serveur.
- Création d'un projet de modèle : la ZIP reste obligatoire.

## 0.6.12 – Téléchargements WFS plus rapides et tracés (02/12/2026)

Constat : le 01/12 (mission test, 20 km), la végétation a pris plus de 7 min et les zones « avis du gestionnaire »
3 min pour 8 entités, alors que depuis le même poste (navigateur) les mêmes pages arrivent en 2 s environ : le serveur
n'est pas le facteur limitant. Hypothèse : requêtes restées sans réponse jusqu'au délai de 180 s, puis relancées.

- **Champs demandés au serveur** : seuls les champs de la colonne « champs » du Listing (et la géométrie) sont demandés
  (PROPERTYNAME). Routes : page de 5 000 en 0,5 à 0,7 s au lieu de 1,7 s, volume divisé par 6.
- **Délai d'inactivité** d'une requête : 45 s au lieu de 180 s, puis nouvel essai (3 essais, puis page coupée en deux).
  Première page (le serveur compte toutes les entités) et documents d'urbanisme : 120 s.
- **Sources en même temps** : 3 sources WFS téléchargées en parallèle, 8 requêtes au plus en même temps au total
  (au lieu d'une source après l'autre).
- **Trace** : durée de chaque source dans le journal (requêtes, volume, durée médiane et maximale, nouveaux essais) ;
  détail de chaque requête dans `4-DATA VECTEUR/EpesTelechargementsDetail.log` ; durée totale du téléchargement.

## 0.6.11 – Entrée : ZIP ou vue de la carte QGIS (01/12/2026)

- Groupe **Entrée** : choix « Fichier ZIP » (comme avant) ou « **Vue de la carte QGIS** ». Avec la vue, l'emprise est le
  rectangle affiché dans la carte au moment du lancement (taille rappelée sous le choix, en km, Lambert 93), agrandi de la
  **marge** saisie (vide = 0,5 km, minimum de l'extracteur). Le journal note l'emprise utilisée (coordonnées L93).
- Utilisable pour **« À la donnée »** et **« Télécharger seulement »**. La création de projet et l'ajout de cartes
  (« À la carte ») demandent toujours la ZIP : elle est affichée sur les cartes et sert aux emprises et aux calculs.
- Vue + marge de plus de 100 km de côté : confirmation demandée (téléchargement long et volumineux).
- L'onglet « Mettre à jour le projet ouvert » repart toujours de la ZIP du projet (choix remis sur « Fichier ZIP »).

## 0.6.10 – « À la carte » et « À la donnée » dans le projet en cours (01/12/2026)

- **À la carte** : le bouton devient « Ajouter au projet en cours ». Les cartes cochées (couches, styles, thèmes, mises
  en page) sont ajoutées au projet ouvert, chaque modèle dans son groupe (ex. « EIE éolien », « EIE éolien (2) » si le
  nom est pris). Rien n'est retiré ni enregistré (Projet › Enregistrer) ; les variables existantes restent, seules les
  manquantes sont ajoutées ; `@epes_modeles` et `@epes_cartes` sont complétées (Compléter, Mettre à jour). Projet vide :
  projet construit comme à la création (variables, gabarits GALET), sans être enregistré. Pour un nouveau projet
  « À la carte » : Projet › Nouveau dans QGIS, puis « Ajouter au projet en cours ». Les couches communes à plusieurs
  modèles (fonds, communes…) sont ajoutées une seconde fois dans le groupe du modèle ajouté.
- **À la donnée** : après le téléchargement, les données cochées présentes dans la mission sont affichées dans le projet
  en cours, sans style, dans le groupe « Données téléchargées (EPES) » ; une donnée déjà présente dans la mission reste
  cochable (affichée sans nouveau téléchargement) ; une donnée déjà chargée dans le projet n'est pas ajoutée deux fois.

## 0.6.9 – « À la donnée » (01/12/2026)

Liste « Modèle » › **À la donnée (choisir les données)** : seules les données cochées dans l'onglet « Données » sont
téléchargées dans le dossier de la mission, sur la ZIP + le périmètre saisi ; aucun projet n'est créé ni fermé, aucune
carte ni style. L'onglet Cartes, le nom du projet, le client et « Créer le projet » sont désactivés ; le bouton devient
« Télécharger les données ». Le périmètre saisi vaut pour toutes les données (le plafond de 1 km des données propres à
l'EIE ne s'applique pas). Règles habituelles : une donnée présente n'est jamais écrasée ; champs gardés selon le Listing.

## 0.6.8 – champs gardés au téléchargement (01/12/2026)

Listing données › onglet « Plugin transcription » › colonne `champs` : champs à garder, séparés par « | » (vide =
tous). La géométrie et l'identifiant interne (fid) sont toujours gardés. WFS de la Géoplateforme et de Géorisques :
seuls ces champs sont écrits ; autres sources : la couche est réduite dès la fin du téléchargement. Une donnée déjà
présente dans la mission n'est jamais modifiée (la réduction ne vaut que pour les nouveaux téléchargements).
Réglé au 01/12/2026 : `bdtopo_route` = cleabs | nature | importance | cpx_numero | vitesse_moyenne_vl (étiquettes,
symbologie, réseau routier ; 45 → 6,7 Mo sur la zone du modèle), `bdtopo_vegetation` = cleabs | nature (`nature` :
symbologie de la carte EIE « Végétation »). À la publication, la chaîne bloque si un champ utilisé par un modèle
(symbologie, règles, étiquettes, expressions, jointures, calculs) n'est pas dans la liste.

## 0.6.7 – libellé des modèles (01/12/2026)

Le libellé affiché dans la liste « Modèle », l'arbre des cartes et l'infobulle « Source » peut être fixé par modèle
(`libelle` dans `6-CODE/config_transitoire/volets.json`, publié dans `projet.json`). Le modèle Paysage éolien de la
nouvelle charte s'affiche « Paysage éolien – Nouvelle charte ». Sans libellé, il est déduit de l'identifiant comme
avant. Les noms écrits dans les projets (groupe de tête et suffixe des thèmes d'un projet à plusieurs modèles) ne
changent pas.

## 0.6.6 – résumé de l'onglet Cartes en haut (27/11/2026)

Le résumé (cartes cochées, données à télécharger et déjà présentes) est en tête de l'onglet Cartes, comme dans
l'onglet Données.

## 0.6.5 – fenêtre allégée (27/11/2026)

Onglet « Créer un projet » : la ligne « N° de mission » est retirée (le N° reste lu dans le nom du dossier de la
mission ; s'il est introuvable, un avertissement s'affiche dans le journal et une confirmation est demandée à la
création). La ligne « Source » tient sur une ligne (versions des modèles et dossier de publication dans l'infobulle).
Nom du projet et client sur une même ligne ; aides et résumés sur une ligne (texte complet en infobulle). L'onglet
ne défile plus dès 860 px de hauteur de fenêtre.

## 0.6.4 – dossier OUTIL SYNTHESE supprimé (27/11/2026)

Les dossiers de l'outil (0-SAISIE, 2-BIBLIOTHEQUE, 3-REGISTRE, 4-MODELES DE CONCEPTION, 6-CODE,
7-DISTRIBUTION, 8-DOCUMENTATION, 9-PUBLICATION) sont à la racine de `PROJET QGIS EPES`. Le plugin lit les modèles
publiés dans `PROJET QGIS EPES\9-PUBLICATION`. Ordre de recherche : dossier choisi avec « changer… » (et sa
variante avec / sans `OUTIL SYNTHESE`), puis `C:\1drv\…\PROJET QGIS EPES\9-PUBLICATION`, puis l'ancien
`…\OUTIL SYNTHESE\9-PUBLICATION` ; premier dossier qui contient `publication.json`. Sinon : copie interne
(mise à jour avec la publication du 27/11/2026, 14:24).

## Modèles et sources publiés (0.6.0)

Le plugin lit les modèles et les sources de téléchargement **dans le dossier partagé**
`C:\1drv\INDDIGO\GEOMATIQUE - GEORAMA\02-DEVELOPPEMENT\PROJET QGIS EPES\9-PUBLICATION`
(OneDrive) : une carte ajoutée, un style corrigé ou une nouvelle source arrivent chez tout le monde **sans
réinstaller le plugin**, à la prochaine ouverture de la fenêtre EPES (après synchronisation OneDrive).

- La ligne « Source : … » sous la liste des modèles indique ce qui est utilisé : « modèles publiés le … par … »
  et le nombre de sources de téléchargement publiées, ou, en orange, « copie interne du plugin » et la raison.
- La **copie interne** du plugin (modèles et `extracteur/sources.py` embarqués) n'est utilisée que si la
  publication est absente, incomplète (synchronisation OneDrive en cours : nombre et tailles des fichiers, md5 des
  sources vérifiés) ou prévue pour une version plus récente du plugin.
- « changer… » : choisir un autre dossier de publication (chemin OneDrive différent), revenir au dossier par
  défaut, ou forcer la copie interne (dépannage).
- Une source d'un type que le plugin ne sait pas traiter (nouveau connecteur) est ignorée et signalée.

### Publier les modèles (personnes désignées)

Menu **EPES › Publier les modèles…**, visible seulement des personnes listées dans
`9-PUBLICATION/editeurs.json` (identifiant Windows, ex. `rpellicier`). Ce n'est pas un contrôle d'accès : les
droits d'écriture du dossier restent ceux de OneDrive / SharePoint.

1. Modifier ce qui doit l'être : carto-catalogue, fichier de refonte ou `Listing données.xlsx` (onglet
   « Plugin transcription » pour les sources) dans `0-SAISIE`, modèle de conception dans
   `4-MODELES DE CONCEPTION`.
2. EPES › Publier les modèles… › **Publier les modèles** : la chaîne de l'outil de synthèse est exécutée dans
   QGIS (export du catalogue, sources du Listing, découpage des modèles, bibliothèque, registre, contrôle) ; si
   le contrôle ne signale **aucun BLOQUANT**, les modèles et les sources sont publiés. Sinon rien ne change
   (bouton « Rapport de contrôle »).
3. **Revenir à la publication précédente** remet la publication antérieure (les 5 dernières sont gardées dans
   `9-PUBLICATION/_precedentes`).

Hors QGIS : `LANCER_PUBLICATION.bat` (racine de PROJET QGIS EPES) ou `python chaine.py --publier`.
Modules Python nécessaires : `openpyxl` et `lxml` ; s'ils manquent dans le Python de QGIS, la fenêtre le
signale (installation depuis l'OSGeo4W Shell : `python -m pip install openpyxl`).

## Installation

Extensions › Installer/Gérer les extensions › **Installer depuis un ZIP** › choisir
`epes_assembleur_<version>.zip` (dossier `7-DISTRIBUTION`). Le menu **EPES** et un bouton apparaissent.

## Utilisation

**Une seule fenêtre, deux onglets** (barre EPES : bouton *Créer un projet de mission* et bouton
*Mettre à jour le projet ouvert*, aussi dans le menu EPES) :
- **Créer un projet** : entrée (ZIP, périmètre), mission, données à télécharger, création ;
- **Mettre à jour le projet ouvert** : projet, modèle (et version du plugin si plus récente), dossier de mission,
  ZIP, aires d'étude ; **état des données** (couches à ajouter, à calculer, absentes du dossier) ;
  **Télécharger les données manquantes** (puis compléter le projet, case cochée par défaut) ;
  **Compléter les données sur l'emprise de l'AEPE…** (voir ci-dessous) ; boutons
  **Compléter le projet**, **Recalculer avec les aires d'étude**, **Labels des communes**. Les messages s'affichent dans le journal de la fenêtre.

ZVI WindPRO : déposer l'export dans `7-PROJETS WINDPRO/zvi_prediag.shp` (champ `RESULT`, classes > 0
affichées) ; si elle arrive après la création, **Compléter le projet** l'ajoute.

1. Ouvrir QGIS (inutile d'ajouter la ZIP au projet).
2. Menu **EPES › Créer un projet de mission…**
3. Renseigner :
   - **ZIP (fichier polygone)** : choisir le fichier dans l'explorateur (.shp, .gpkg, .geojson…),
     en général `<mission>/4-DATA VECTEUR/Projet/zip.shp` ; si le fichier contient plusieurs couches
     polygone (GeoPackage), l'outil demande laquelle. Le dernier dossier utilisé est mémorisé ;
   - **Périmètre autour de la ZIP (km)** : saisie libre (« 20 », « 20,5 »…) ;
   - **Dossier de la mission** : dossier qui contient `4-DATA VECTEUR`, `7-PROJETS WINDPRO`…
     (proposé automatiquement à partir de l'emplacement de la ZIP ; inversement, si le dossier de la
     mission est choisi en premier, `4-DATA VECTEUR/Projet/zip.shp` est proposé quand il existe) ;
   - **N° de mission** : lu automatiquement dans le nom du dossier de la mission (8 chiffres en tête,
     ex. `10009560 - Largeasse` → `10009560`) ; il donne le nom du projet et la variable `@code_mission`.
     S'il est introuvable, la fenêtre le signale et la création demande confirmation ;
   - nom du projet, client (variables des cartouches) ;
   - **Projet à créer** : proposé d'après le modèle (ex. `8-PROJETS QGIS/3_Etat_Initial/Paysage/_<code>_ei_paysage.qgz`) ;
     **« À la carte »** : aucun nom proposé, à saisir à chaque fois.
   - **Cartes** (onglet, à côté de « Données ») : les cartes des modèles embarqués, par modèle. Celles du modèle
     choisi sont cochées d'office ; on peut en décocher et en ajouter d'autres modèles. Le modèle
     **« À la carte (choisir les cartes) »** ne coche rien d'office. Les données cochées de l'onglet « Données »
     suivent les cartes cochées (on peut toujours en ajouter ou en retirer à la main ensuite).
4. **Données** : la liste reprend les sources de l'extracteur EPES (intégré au plugin). Les données
   utilisées par le modèle sont cochées d'office ; on peut en ajouter. Les données déjà présentes
   dans la mission sont signalées « déjà présente, conservée » : **elles ne sont jamais écrasées
   ni re-téléchargées**.
5. **Créer le projet** : (1) téléchargement en tâche de fond (annulable), puis (2) création du projet.
   Un rapport `<projet>_rapport_generation.txt` est écrit à côté du projet.

### Compléter les données sur l'emprise de l'AEPE (0.6.1)

Cas d'usage : données téléchargées sur ZIP + 20 km ; le consultant dessine ensuite l'AEPE, plus grande d'un
kilomètre par endroits : les cartes (calées sur l'AEPE + marge) débordent de la zone téléchargée.
Onglet « Mettre à jour le projet ouvert » › **Compléter les données sur l'emprise de l'AEPE…** :

- **Emprise de téléchargement = emprise de l'AEPE** : rectangle englobant l'AEPE et les cartes principales des
  mises en page du projet (calées sur l'AEPE + marge, au format du cadre ; hors gabarits GALET et atlas),
  + 0,5 km (minimum de l'extracteur). Elle n'est plus calculée à partir de la ZIP + périmètre.
- **Données concernées** : celles des cartes du projet que le plugin télécharge (hors tables sans géométrie,
  données propres à l'EIE plafonnées autour de la ZIP et données « à décocher » du modèle, ex. RGE ALTI 5 m du
  Paysage éolien) :
  - absente : téléchargée puis ajoutée au projet (Compléter) ;
  - présente mais ne couvrant pas toute l'emprise : **téléchargée à nouveau et remplacée**, sans fermer le
    projet (couche remplacée à l'intérieur du GeoPackage ; raster ouvert détaché le temps du téléchargement,
    ancien fichier gardé en `.ancien_<date>` et remis en place si le téléchargement échoue) ;
  - présente et couvrant déjà l'emprise (ou déjà téléchargée sur une emprise d'AEPE qui la contient) : conservée.
- Ensuite, automatiquement : couches rechargées, couches dérivées refaites (MH en points…), **Recalculer avec
  les aires d'étude** (relief, points haut / bas, villes-carrefours, étiquettes de routes, statistiques).
- Jamais touchées : couche de travail du consultant, ZVI WindPRO, données déposées à la main.
- La liste des données est montrée avant le lancement (confirmation). Enregistrer le projet à la fin.
  L'onglet indique ensuite « données complétées sur l'emprise de l'AEPE ».
- L'AEPE doit être dessinée (couche des aires d'étude, `ae` = AEPE) : modèles Paysage.

Le **mode test** (remplacer à la création les données déjà présentes) et la case « Télécharger les données »
de l'onglet Créer sont supprimés en 0.6.1 : le téléchargement se fait toujours, une donnée présente n'est
jamais écrasée à la création.

### Relief du Paysage éolien : BD ALTI 25 m

Depuis la 0.5.10, le relief (2-3-01 : analyse thématique, points haut et bas, courbes de niveau) utilise
la **BD ALTI 25 m** (`3-DATA RASTER/ign_bdalti_25m.tif`, WMS Géoplateforme `ELEVATION.ELEVATIONGRIDCOVERAGE`,
environ 1 700 × 1 700 px pour ZIP + 20 km). Le RGE ALTI 5 m n'est plus coché d'office (`a_decocher`) mais
reste disponible : il est utilisé si la BD ALTI est absente, et servira à d'autres thématiques sur de plus
petites emprises. Si le service ne connaît pas le nom de couche BD ALTI, le plugin bascule sur la couche RGE
ALTI rééchantillonnée à 25 m et l'indique dans le journal.

### MNT RGE ALTI 5 m sur les grandes emprises

Le service IGN refuse les très grandes images (HTTP 400) et dépasse souvent son délai sur les demi-emprises
(HTTP 504). Si le MNT manque après le téléchargement, le plugin le retélécharge **par tuiles de 2 000 px**
(3 essais par tuile), les assemble et déclare la valeur « pas de donnée » (-99999, mer) dans le fichier
`3-DATA RASTER/ign_rgealti_5m.tif`. Le bouton « Annuler le téléchargement » l'interrompt.

### WFS de la Géoplateforme : téléchargement par pages (0.5.19)

Les flux WFS de la Géoplateforme (BD TOPO : bâti, routes, végétation, itinéraires ; documents d'urbanisme :
prescriptions, zonages ; zones nécessitant l'avis du gestionnaire) ne passent plus par l'extracteur mais par
le module `wfs_pages.py`, **en même temps** que les autres sources :

- nombre d'entités annoncé par le serveur sur l'emprise (rectangle de l'extracteur, EPSG:2154) ;
- pages explicites de 5 000 entités (1 000 pour l'urbanisme, dont les pages de 5 000 dépassent le délai du
  serveur), **4 pages à la fois** ;
- une page doit contenir exactement le nombre d'entités attendu, sinon elle est redemandée (3 essais, sans
  cache), puis coupée en deux ; identifiants dédoublonnés ; si l'ordre des pages s'avère instable, nouvel
  essai trié sur l'identifiant (`cleabs`, `gid`) ;
- la donnée n'est écrite (GeoPackage, même nom et mêmes champs que l'extracteur, géométries 2D) **que si
  toutes les entités annoncées sont reçues** ; sinon : erreur au journal et **repli automatique sur
  l'extracteur** pour cette donnée (fonctionnement de la 0.5.18, avec le contrôle du nombre d'entités).

Mesures du 25/11/2026 sur la mission test (ZIP + 20 km) : avec l'extracteur, bâti 213 885 entités en environ
7 min et urbanisme incomplet (prescriptions ponctuelles 2 584 / 3 247, linéaires 3 616 alors que le serveur en
annonce 33 475) ; par pages, 4 pages arrivent en environ 2 s (9 à 33 s l'une après l'autre). Estimation pour
le bâti : environ 1 min (téléchargement et écriture), à confirmer en conditions réelles.

### Éolien terrestre : Géorisques (0.6.2)

Trois sources nationales (groupe Paysage, `4-DATA VECTEUR/Milieu_humain`), issues de la base « Éolien terrestre »
de Géorisques (outil national OREOL renseigné par les DREAL, mise à jour quotidienne) :

| Donnée | Couche du service | Contenu |
| --- | --- | --- |
| `georisques_eolien_mat` | `ms:eolienne_wfs` (points) | un point par éolienne : nom du parc (`nom_usuel`), `statut_parc` (Autorisé, En instruction), `etat_parc` (En exploitation, En attente de construction, En construction, En démantèlement), hauteurs, puissance, diamètre du rotor, constructeur, balisage… |
| `georisques_eolien_parc` | `ms:parc_wfs` (polygones) | parcs : exploitant, dates (dépôt, autorisation, mise en service…), statut, état |
| `georisques_eolien_poste` | `ms:poste_livraison_wfs` (points) | postes de livraison |

Limites : les éoliennes refusées, retirées, abandonnées ou démantelées n'y figurent pas ; tous les champs sont en
texte (comme le service). Le service renvoie au plus 500 entités par requête et ne pagine pas : le plugin compte
les entités de l'emprise, la découpe en quatre tant qu'une partie dépasse 500, et n'écrit la donnée que si le total
annoncé est reçu (aucun repli sur l'extracteur, qui s'arrêterait à 500). Pas encore utilisées par les cartes des
modèles (contexte éolien à reprendre dans le modèle Paysage éolien).

### Relancer les téléchargements ratés

Le bouton **Télécharger seulement** (anciennement « Relancer les téléchargements manquants ») télécharge seulement les données cochées encore
absentes, **sans créer de projet**. La liste signale :
- « échec au dernier téléchargement » / « rien reçu au dernier téléchargement » (lu dans le journal de
  l'extracteur) : ces sources sont cochées d'office ;
- « fichier vide ou illisible » : non coché par défaut ; si on le coche, le plugin demande confirmation,
  **renomme** l'ancien fichier en `.ancien_<date>` (jamais supprimé) puis le télécharge à nouveau.

Les nouvelles données sont prises en compte à la prochaine création de projet (l'ajout dans un
projet déjà créé viendra avec la fonction de mise à jour).

## Mettre à jour depuis le modèle (0.5.22)

- À la création, le plugin garde dans le projet l'**empreinte du modèle** (module `empreintes.py` : pour chaque couche
  son nom, sa source, son style, ses styles nommés et jointures ; pour chaque carte son thème, ses mises en page et
  ses couches affichées ; gabarits, variables, arbre).
- Onglet « Mettre à jour le projet ouvert » › **Mettre à jour depuis le modèle…** : cette empreinte est comparée au
  modèle du plugin installé. La fenêtre liste, par modèle, **ce que le modèle a changé** depuis la création ; on coche
  ce qu'on applique (cochés d'office : styles, noms et sources des couches présentes, thèmes et mises en page des
  cartes du projet, gabarits, variables du modèle ; décochées : cartes ajoutées au modèle). Pour information
  seulement : couches ajoutées (ajoutées avec l'option « couches nouvelles », comme « Compléter »), couches et cartes
  retirées du modèle (conservées), arbre et configuration.
- Un élément que le modèle n'a pas changé **n'est jamais touché**, même s'il a été retouché dans le projet. Pour un
  élément appliqué : le style remplacé reste disponible comme style nommé de la couche (« avant mise à jour du … ») ;
  la mise en page remplacée est gardée sous le nom « … (avant mise à jour du …) » (option cochée par défaut) ; les
  calculs dépendant du style (bornes du relief, libellés, étiquettes limitées aux aires) sont refaits.
- L'empreinte du projet est ensuite mise à jour pour les éléments appliqués (les éléments décochés restent proposés
  la fois suivante). Variables propres à la mission (code, nom, client, départements) jamais modifiées.
- Projet créé avant la 0.5.22 (pas d'empreinte) : les changements ne sont pas connus ; les cartes du projet et les
  styles de toutes les couches sont proposés, décochés, pour être réappliqués au choix.

## Choix des cartes (0.5.20)

- Pour chaque modèle retenu, seules sont créées les mises en page et les thèmes des cartes cochées, et les couches
  utiles : couches hors des groupes de cartes (projet, administratif, fonds, gabarits), couches affichées par les
  cartes cochées (thème, groupe de la carte), couches citées par leurs mises en page, puis, de proche en proche,
  par les styles et les jointures (module `cartes.py`). Les calculs ne sont faits que si leur couche est créée
  (ex. réseau routier seulement avec 2-3-04). Une couche affichée par une carte cochée mais rangée dans le groupe
  d'une carte non cochée garde sa place et le nom de ce groupe (thèmes inchangés).
- Données cochées d'office (0.5.23) : celles des couches créées pour les cartes cochées. Un groupe de carte encore
  sans thème ni mise en page (« couches seulement », ex. 1-3-17 Sylviculture) est reconnu au code en tête de son nom
  et n'est repris que si toutes les cartes du modèle sont cochées. Données « à cocher » du modèle
  (`extraction.json › a_cocher`) : toutes avec le modèle entier, sinon seulement celles qui servent une couche
  créée (même fichier, source de remplacement, fichier cité par le calcul de la couche). Une donnée en échec au
  dernier téléchargement n'est recochée que si une carte cochée en a besoin.
- Affichage (0.5.24) : les données cochées par les cartes sont placées en tête de l'onglet Données ; un résumé
  (données cochées, à télécharger, déjà présentes) s'affiche sous la liste des cartes et en tête de l'onglet Données.
- Un seul modèle avec toutes ses cartes : génération identique aux versions précédentes.
- Plusieurs modèles : un groupe de tête par modèle (« Paysage éolien », « EIE éolien »…), qui garde ses propres
  couches et styles (une donnée commune peut donc apparaître une fois par modèle). Un thème ou une mise en page
  dont le nom existe déjà (ex. 1-3-01 en EIE éolien et en EIE PV) reçoit le nom du modèle entre crochets
  (« … [EIE PV] ») ; la carte de la mise en page suit le thème renommé. Les variables du projet et les gabarits
  GALET viennent du premier modèle (le modèle choisi, sinon le premier modèle coché) ; une variable qui lui
  manque est complétée par les suivants.
- Le projet garde le choix dans les variables `@epes_modeles` et `@epes_cartes` : « Compléter le projet » et
  l'état des données (onglet « Mettre à jour ») traitent chaque modèle du projet, limité à ses cartes. Le
  dossier de mission est retrouvé en remontant depuis le projet jusqu'au dossier qui contient `4-DATA VECTEUR`.

## Ce que fait la génération

- télécharge les données manquantes sur la ZIP + périmètre (extracteur intégré, même règles que
  l'extracteur EPES : identifiants dans les variables globales QGIS pour Atlasanté et DATAtourisme) ;
- produit les couches dérivées prévues par le modèle (`derivations.json`), par ex. les monuments
  historiques en points à partir de l'emprise extraite, **sans toucher au fichier extrait** ;
- crée la couche de travail du consultant (`paysage_travail.gpkg`) **si elle n'existe pas** ;
- charge chaque couche du modèle dont la donnée existe dans la mission, applique son style
  et ses variantes (« atlas »), recrée les jointures ;
- recrée les groupes, les thèmes et les mises en page (tables, légendes, atlas rebranchés) ;
- renseigne les variables : code mission, nom, client, périmètre, et calcule
  **départements et régions** touchés par la ZIP + périmètre.

## Emprise des cartes et calculs

- **Emprise des cartes** : la carte principale de chaque mise en page est calée sur l'**AEPE**
  (+ marge `@epes_marge_carte_m`, 500 m par défaut). Tant que l'AEPE n'est pas dessinée, elle est
  calée sur la **ZIP + périmètre** ; elle bascule seule sur l'AEPE dès qu'elle existe. L'atlas 2-3-11
  reste piloté par l'atlas. Depuis le modèle v0.7, l'emprise est calculée sur le rectangle englobant
  (résultat identique, sans tampon géométrique) : le projet s'ouvre en quelques secondes au lieu de
  plusieurs minutes.
- **Calculs à la création** (`calculs.json`) : bornes de l'analyse thématique du relief et points haut
  et bas sur l'AEPE (à défaut ZIP + périmètre, signalé « provisoire »), courbes de niveau tous les 20 m
  à partir du MNT. Un fichier calculé déjà présent est conservé.
- **Recalculer avec les aires d'étude** (onglet *Mettre à jour le projet ouvert*) : à lancer quand les aires
  sont dessinées (ou modifiées). Recale le relief, recalcule les points haut et bas dans un **nouveau fichier
  daté** (l'ancien reste), met à jour les libellés de légende, les villes-carrefours et temps d'accès, les
  étiquettes de routes et les statistiques par aire. Une partie impossible (couche absente) est signalée et
  n'empêche pas les autres. Enregistrer ensuite le projet.
- **Étiquettes limitées aux aires d'étude** (règle EPES, modèle v0.10) : toutes les couches, sauf les
  départements, n'étiquettent que les entités qui touchent les aires d'étude (propriété « Afficher
  l'étiquette » + variable `@epes_etiquettes_aires`). Si les aires ne sont pas dessinées à la création, toutes
  les étiquettes restent affichées (signalé dans le rapport) : lancer **Recalculer avec les aires d'étude** (onglet *Mettre à jour*) après la saisie.
- **Onglet « Mettre à jour le projet ouvert »** (fenêtre du plugin) :
  - **Compléter le projet** : après un téléchargement ou un dépôt de données fait **après** la
    création (ex. MNT, Atlas des patrimoines, CLC), ajoute au projet ouvert les couches du modèle dont la
    donnée est maintenant présente : style, groupe et position dans l'arbre, jointures, thèmes des cartes,
    légendes et tableaux des mises en page, puis les calculs qui en dépendent (relief, points haut et bas,
    courbes de niveau…). Les couches déjà présentes et les mises en page retouchées ne sont pas modifiées ;
    plus besoin de recréer le projet. Le rapport liste les couches ajoutées et celles qui manquent encore.
  - **Recalculer avec les aires d'étude** (fusion, en 0.5.15, des anciens boutons « Après saisie des aires
    d'étude » et « Statistiques par aire d'étude ») : relief, points haut et bas, villes-carrefours et temps
    d'accès, étiquettes de routes (découpées sur les aires), statistiques par aire (nouveau fichier daté,
    tableaux 2-3-06 et 2-3-07 rafraîchis) et limitation des étiquettes aux aires d'étude ;
  - **Labels des communes** : recalcule la table de la
    carte 2-3-05 (nouveau fichier daté) après une mise à jour des listes de référence du plugin, un ajout
    dans `labels_communes_complements.csv` ou un nouveau téléchargement de l'Atlas des patrimoines.
  Pour ces mises à jour, l'ancien fichier reste dans le dossier, la couche garde son identifiant et son style.

- **Couverture** : si les cartes calées sur l'AEPE dépassent la zone téléchargée (ZIP + périmètre),
  le rapport l'indique avec le périmètre conseillé.
- **Champs calculés** (`calculs.json` › `champs_calcules`) : pour Habiter, `ae` (aire d'étude la plus
  proche contenant le chef-lieu), `surface` (km²) et `densit_pop` (population / surface de la commune)
  sont ajoutés en champs virtuels à la couche des chefs-lieux s'ils n'existent pas dans la donnée.
  Depuis le modèle v0.8, ces champs (et `ETI` des routes) sont aussi présents dans le modèle de
  conception ; un champ réel de la donnée (saisi à la main) reste toujours prioritaire.

### Parcourir (2-3-04) : réseau routier

Réseau retenu : `importance <= 3` et nature hors Sentier, Piste cyclable, Chemin, Escalier.
- **Carrefours majeurs** : nœuds d'au moins 4 branches, ronds-points regroupés en un point
  (fichier de contrôle `4-DATA VECTEUR/Milieu_humain/controle_carrefours.gpkg`).
- **Étiquettes de routes** (depuis le modèle v0.9) : couche calculée « Étiquettes de routes »
  (`4-DATA VECTEUR/Milieu_humain/etiquettes_routes.gpkg`) : une ligne par tronçon de route numérotée entre
  deux carrefours majeurs (au moins 1 km), étiquette placée au milieu du tronçon. **Doublons** : pour une même
  route, un tronçon dont le milieu est à moins de 5 km (`ecart_min_m`) du milieu d'un tronçon plus long est
  masqué (`afficher` = 0, motif indiqué). Pour montrer ou masquer une étiquette à la main : modifier le
  champ `afficher` (1 / 0). « Recalculer avec les aires d'étude » écrit un nouveau fichier daté : les modifications
  manuelles restent dans l'ancien fichier. Les routes elles-mêmes ne portent plus d'étiquettes ; le champ
  calculé `ETI` reste disponible (projets antérieurs à la 0.5.5).
- **Villes-carrefours et temps d'accès** (depuis la 0.5.15) : carrefours entre au moins deux routes
  numérotées, classés selon la **hiérarchie des routes** qui s'y croisent : score = somme, par route numérotée
  distincte, de 4 (importance 1), 2 (importance 2) ou 1 (importance 3) ; deux routes rouges (4) passent donc
  devant trois jaunes (3). Ronds-points et nœuds à moins de 400 m regroupés (échangeurs à bretelles) ;
  numéros de bretelle ramenés à la route (D948E721 → D948). Le carrefour le plus important de chaque commune
  de l'AEPE (à défaut ZIP + périmètre), puis les 5 premiers (tableau de la carte prévu pour 5 lignes) (à égalité de score : la commune la plus
  peuplée) ; un même croisement à moins de 5 km d'un carrefour déjà retenu (routes en tronc commun) est écarté.
  Paramètres dans `calculs.json` › `reseau.noeuds` (`n_villes`, `poids_importance`, `rayon_regroupement_m`,
  `ecart_min_m`). Champs `routes` (ex. « D948 × D753 ») et `score` dans `noeuds_routiers.gpkg`. Trajet le plus rapide jusqu'au
  premier contact avec le contour de la ZIP, sur toutes les routes carrossables, vitesses moyennes
  BD TOPO (50 km/h à défaut), sens de circulation non pris en compte. Contrôle :
  `controle_trajets_villes_zip.gpkg`. Recalculé par « Recalculer avec les aires d'étude ».
- **GR / GRP** : la légende liste les itinéraires présents dans la donnée téléchargée.

### Statistiques par aire d'étude (2-3-06, 2-3-07)

Table `4-DATA VECTEUR/Paysage/stats_aires.gpkg` (une ligne par aire et par indicateur) : part de ZVI par aire,
nombre de monuments historiques par type et part classée, nombre de sites classés / inscrits. Aires entières
(l'AEPE contient l'AEPR et l'AEPI). Calculée à la création si les aires d'étude existent (sinon table vide,
signalée dans le rapport), puis par le bouton **Recalculer avec les aires d'étude** (nouveau fichier daté). Monument « classé » = protection « Classé », « Classé-Inscrit », « Partiellement Classé » ou
« Partiellement Classé-Inscrit » (décision du 24/11/2026, paramètre `valeurs_classe`).

### Labels des communes (2-3-05)

Table `2-DATA TABLEUR/patrimoine_communes.gpkg`, même structure que l'ancien tableur : Plus beaux villages,
Plus beaux détours, Petites cités de caractère (homologuées), Villes d'art et d'histoire d'après les listes
officielles (`references/labels_communes.csv`, relevées le 24/11/2026), rapprochées des communes par
département et nom ; SPR, UNESCO, sites classés/inscrits d'après l'Atlas des patrimoines téléchargé.
Un fichier déjà présent est conservé à la création ; le bouton **Labels des communes** le recalcule (nouveau
fichier daté).

## Sources propres au modèle

`modeles/<modèle>/extraction.json` complète l'extracteur EPES sans modifier son code :
- `a_cocher` : sources cochées d'office ;
- `sources_supplementaires` : sources ajoutées, au format de `sources.py` (ex. BD Carthage,
  `sandre.bd_carthage_cours_d_eau` via le service PostgreSQL `referentiels`) ;
- `tables_supplementaires` : tables PostgreSQL **sans géométrie** (ex. INSEE `insee.uu_uu2020`,
  `insee.uu_composition_communale`), enregistrées en GeoPackage dans `2-DATA TABLEUR`. Les colonnes
  attendues par le modèle (jointures, styles) sont contrôlées : un nom qui ne diffère que par la casse,
  les accents ou la ponctuation est renommé au nom attendu ; sinon le fichier n'est pas écrit et le
  journal liste les colonnes disponibles ;
- `sources_alternatives` : fichier à privilégier pour une couche du modèle (ex. les tables INSEE
  à la place des tableurs `unite_urbaine_2020.xlsx`).
- WFS Géoplateforme **Zones nécessitant l'avis du gestionnaire (terrestre)** (`https://data.geopf.fr/wfs`,
  couche `zones_necessitant_avis_gestionnaire_terrestre`), cochée d'office, enregistrée dans
  `4-DATA VECTEUR/Paysage/Données réglementaires/zones_necessitant_avis_gestionnaire_terrestre.gpkg` et
  utilisée à la place de l'ancien shapefile. Nom de couche écrit `*:nom` : l'espace de noms est lu dans le
  GetCapabilities au premier téléchargement puis mémorisé ;
- `champs_attendus` : champs dont dépend un style (ex. `zonage`), contrôlés à la création (alerte sinon).

## Règles de sécurité

- Un projet existant n'est **jamais écrasé** ; une donnée déjà présente n'est **jamais écrasée**
  ni re-téléchargée ; aucune donnée de la mission n'est modifiée ni supprimée.
- Un fichier vide ou illisible n'est remplacé qu'après confirmation, et l'ancien est conservé (renommé).
- Une donnée absente n'est pas inventée : la couche n'est pas chargée et figure dans le rapport.
- Le projet courant est fermé sans enregistrement (confirmation demandée s'il a été modifié).

## Limites connues

- Projet mêlant plusieurs modèles : « Recalculer avec les aires d'étude » et « Labels des communes » ne portent
  que sur le premier modèle du projet (variable `@epes_modele`).

- Relief sur le littoral : bornes de l'analyse thématique et points haut / bas calculés sur l'emprise
  d'étude limitée aux communes (terres, `calculs.json` › `relief.masque_terre`) ; courbes de niveau à partir de
  20 m (aucune en mer ni au niveau 0).
- MNT : une valeur inférieure à -500 m est considérée comme « pas de donnée » (le RGE ALTI code la mer
  -99999 sans toujours le déclarer). Elle est ignorée dans les calculs et masquée à l'affichage.

- Les fonds web (Géoplateforme, OSM…) exigent un accès réseau au moment de la génération.
- Le contexte éolien DREAL (sources hors mission dans le modèle) n'est pas chargé : à intégrer à l'extracteur.
- Cartes 2-3-12 et 2-3-13 : pas encore dans le modèle.
- Habiter (2-3-03) : les densités départementales (« Vendée : 104 hab/km2 »…) sont des valeurs générales
  saisies à la main à chaque mission.
- Labels des communes (2-3-05) : les Pays d'art et d'histoire ne sont pas automatisés (composition des Pays
  non publiée) ; ajouter les communes concernées dans `references/labels_communes_complements.csv`. Les
  listes officielles (`references/labels_communes.csv`) sont à actualiser chaque année.
- Pas encore de bouton « Mettre à jour depuis le modèle ».
