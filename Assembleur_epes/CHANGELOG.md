# Assembleur EPES – historique des versions

Repris de l'ancien champ changelog de `epes_assembleur/metadata.txt`, supprimé depuis (version désormais dans `epes_assembleur/version.txt`) (du plus récent au plus ancien). Le détail de chaque
version est dans `epes_assembleur/LISEZ-MOI.md` ; les modèles de conception et les publications (données,
sur GEORAMA) ne sont pas versionnés ici.

## 0.6.18 – 02/12/2026

Intégration à PluginsInddigoDG (Boîte à outils › PluginsInddigoDG › Outils › « Assembleur EPES » ouvre la fenêtre ; menu EPES chargé par PluginsInddigoDG) ; « Publier les modèles » trouve outils/chaine.py du dépôt quand le plugin y est lancé.

## 0.6.17 – 02/12/2026

Deux emplacements GEORAMA reconnus par défaut (C:\1drv\INDDIGO\… puis C:\INDDIGO\…) pour trouver 9-PUBLICATION ; chemins.json : racine_georama peut contenir plusieurs chemins.

## 0.6.16 – 02/12/2026

Code séparable de GEORAMA (dépôt Forgejo) — fenêtre « Publier les modèles » : bouton « Emplacement du code… » pour choisir outils/chaine.py du dépôt ; chemins de GEORAMA réglés dans chemins.json / chemins.local.json à la racine du dépôt.

## 0.6.15 – 02/12/2026

Onglet Données trié par source puis par nom (données cochées toujours en tête) ; version cible de QGIS : 3.44 (tests faits en 3.28).

## 0.6.14 – 02/12/2026

Onglet Données : la source n'est plus répétée quand le nom de la donnée la contient déjà (« RTE - Lignes aériennes », « Éolien - Mâts (Géorisques) »…).

## 0.6.13 – 02/12/2026

« À la carte » : ajout au projet en cours sur la ZIP ou sur la vue de la carte QGIS (emprise enregistrée dans la mission, invisible, cartes cadrées dessus sauf AEPE), « Télécharger seulement » grisé ; « À la donnée » : « Ajouter au projet en cours » (données affichées avec le style du modèle) ou « Télécharger seulement » (sans affichage) ; onglet Données : « Source – Nom » (colonne Source du Listing) au lieu du thème.

## 0.6.12 – 02/12/2026

Téléchargements WFS plus rapides — seuls les champs gardés (Listing › champs) sont demandés au serveur, plusieurs sources en même temps (8 requêtes au plus), délai d'une requête sans réponse ramené de 180 à 45 s (première page et urbanisme : 120 s) puis nouvel essai ; durée par source dans le journal, détail par requête dans 4-DATA VECTEUR/EpesTelechargementsDetail.log.

## 0.6.11 – 01/12/2026

Entrée au choix « Fichier ZIP » ou « Vue de la carte QGIS » : téléchargement sur le rectangle affiché dans la carte (lu au lancement) + une marge (0,5 km minimum), pour « À la donnée » et « Télécharger seulement » ; la création de projet et l'ajout de cartes demandent toujours la ZIP.

## 0.6.10 – 01/12/2026

« À la carte » ajoute les cartes cochées au projet en cours (groupe du modèle, rien n'est retiré ni enregistré) au lieu de créer un nouveau projet ; « À la donnée » affiche les données cochées dans le projet en cours (groupe « Données téléchargées (EPES) », sans style), y compris celles déjà présentes dans la mission.

## 0.6.9 – 01/12/2026

Choix « À la donnée (choisir les données) » dans la liste des modèles — téléchargement des seules données cochées dans la mission, sans projet, carte ni style ; périmètre saisi appliqué à toutes les données (pas de plafond EIE).

## 0.6.8 – 01/12/2026

Champs gardés au téléchargement réglables par donnée (Listing données › colonne « champs », vide = tous) ; réseau routier : 5 champs (45 → 6,7 Mo sur la zone du modèle), végétation : 2 champs ; contrôle à la publication des champs utilisés par les modèles.

## 0.6.7 – 01/12/2026

Libellé des modèles réglable (« libelle » dans volets.json, publié avec le modèle) — le modèle Paysage éolien s'affiche « Paysage éolien – Nouvelle charte » ; noms écrits dans les projets inchangés.

## 0.6.6 – 27/11/2026

Onglet Cartes — résumé (cartes, données à télécharger / déjà présentes) placé en haut, comme dans l'onglet Données.

## 0.6.5 – 27/11/2026

Fenêtre « Créer un projet » allégée — ligne « N° de mission » retirée (N° toujours lu dans le nom du dossier, avertissement dans le journal s'il est introuvable) ; ligne « Source » sur une ligne (détails en infobulle) ; nom du projet et client sur une même ligne ; aides et résumés sur une ligne : plus de barre de défilement dès 860 px de hauteur de fenêtre.

## 0.6.4 – 27/11/2026

Dossier OUTIL SYNTHESE supprimé — les modèles publiés sont lus dans PROJET QGIS EPES\9-PUBLICATION ; l'ancien emplacement (OUTIL SYNTHESE\9-PUBLICATION) reste reconnu, y compris pour un dossier choisi avec « changer… » ; copie interne des modèles mise à jour (publication du 27/11/2026 14:24 : Paysage éolien v0.12 avec 2-3-12 et 2-3-13, noms de fichiers de style raccourcis).

## 0.6.3 – 27/11/2026

Fenêtre compacte — chaque onglet défile, le journal est réglable (poignée), la fenêtre s'adapte à la hauteur de l'écran (taille et position mémorisées) : les boutons du bas restent visibles ; boutons « Télécharger seulement » (ex « Relancer les téléchargements manquants ») et « Annuler ».

## 0.6.2 – 27/11/2026

Sources Géorisques « Éolien terrestre » (mâts, parcs, postes de livraison ; base nationale OREOL, mise à jour quotidienne) ; téléchargement des WFS sans pagination par découpage de l'emprise (Géorisques : 500 entités au plus par réponse) avec contrôle du nombre total annoncé.

## 0.6.1 – 26/11/2026

Bouton « Compléter les données sur l'emprise de l'AEPE… » (onglet Mettre à jour) — données des cartes téléchargées à nouveau sur l'emprise de l'AEPE (AEPE et cartes principales + 0,5 km) sans recréer ni fermer le projet, puis couches rechargées et calculs refaits ; N° de mission lu dans le nom du dossier de la mission (8 chiffres en tête), champ « Code mission » supprimé ; cases « Télécharger les données » et « Mode test » supprimées.

## 0.6.0 – 26/11/2026

Modèles publiés — le plugin lit les modèles dans le dossier partagé OUTIL SYNTHESE/9-PUBLICATION (une modification de modèle arrive chez tout le monde sans réinstaller le plugin), avec repli sur sa copie interne si la publication est absente, incomplète (synchronisation OneDrive) ou prévue pour une version plus récente ; source affichée sous la liste des modèles (« changer… » : autre dossier, copie interne forcée). Menu EPES › Publier les modèles…, visible des personnes de 9-PUBLICATION/editeurs.json : refait la chaîne de l'outil de synthèse dans QGIS et publie si le contrôle ne signale aucun BLOQUANT ; retour à la publication précédente.

## 0.5.24 – 26/11/2026

Choix des cartes plus lisible — les données cochées par les cartes sont placées en tête de l'onglet Données ; résumé sous la liste des cartes et en tête de l'onglet Données (nombre de données cochées, à télécharger, déjà présentes), mis à jour à chaque case cochée.

## 0.5.23 – 26/11/2026

Choix des cartes — seules les données des cartes cochées sont cochées d'office : les groupes de cartes encore sans thème ni mise en page (ex. 1-3-17 Sylviculture, 1-3-21 Topographie) ne sont plus repris avec une autre carte ; données « à cocher » du modèle limitées à celles qui servent une carte cochée (toutes si le modèle entier est choisi) ; une donnée en échec au dernier téléchargement n'est recochée que si une carte cochée en a besoin.

## 0.5.22 – 26/11/2026

Bouton « Mettre à jour depuis le modèle » (onglet Mettre à jour) — compare l'empreinte du modèle gardée dans le projet à sa création avec le modèle du plugin et propose, à cocher, les changements du modèle (styles, noms et sources de couches, thèmes, mises en page, gabarits, variables, cartes ajoutées) ; ce que le modèle n'a pas changé n'est jamais touché ; style remplacé gardé en style nommé, copie des mises en page remplacées ; empreinte du modèle enregistrée dans chaque projet créé.

## 0.5.21 – 26/11/2026

Modèles EIE éolien, EIE PV et Paysage PV v0.3 — couches nommées selon la nomenclature du Listing données (carteaux_aep, carteaux_aep_ppr, carteaux_aep_ppe, georisques_alea_cavites_souterraines, bdcarthage_troncon, bdtopage_plan_deau, bdtopo_route au lieu de dgs_carteaux_*, Cavites_souterraines, Bd_carthage_cours_d_eau, Bd_Topage_plan_d_eau et de couches sans nom).

## 0.5.20 – 26/11/2026

Choix des cartes — onglet « Cartes » à côté de « Données » (cartes des 4 modèles, celles du modèle choisi cochées d'office, ajout et retrait possibles), modèle « À la carte » (aucune carte d'office, nom du projet à saisir) ; seules les couches, thèmes et mises en page des cartes cochées sont créés ; projet mêlant plusieurs modèles : un groupe par modèle, noms en double suffixés ; données cochées d'après les cartes ; Compléter et état des données par modèle et par carte.

## 0.5.19 – 26/11/2026

WFS de la Géoplateforme (BD TOPO, urbanisme, avis du gestionnaire) téléchargés par pages explicites, 4 à la fois, en même temps que les autres sources (bâti à 20 km : environ 7 min auparavant) ; donnée écrite seulement si toutes les entités annoncées sont reçues (pages contrôlées, redemandées, coupées si besoin) ; sinon repli sur l'extracteur.

## 0.5.18 – 25/11/2026

ZIP choisie dans un dossier (sélecteur de fichier .shp, .gpkg, .geojson…) au lieu d'une couche du projet QGIS ; choix de la couche si le fichier en contient plusieurs ; contrôle polygone et entités ; dernier dossier mémorisé ; zip.shp de 4-DATA VECTEUR/Projet proposé quand le dossier de la mission est choisi en premier.

## 0.5.17 – 25/11/2026

Données propres à l'EIE téléchargées sur ZIP + 1 km au plus (cartes à 500 m + marge), quel que soit le périmètre saisi ; une donnée aussi utilisée par un autre modèle (Paysage…) garde le périmètre saisi (extraction.json › tampon_max_km).

## 0.5.16 – 25/11/2026

Trois nouveaux modèles « 03 - État initial », un par Segment / Produit / Chapitre — EIE éolien (_{code}_ei_eie_eolien.qgz) et EIE PV (_{code}_ei_eie_pv.qgz) dans 3_Etat_Initial/MP-MH, cartes à 500 m autour de la ZIP ; Paysage PV (_{code}_ei_paysage_pv.qgz) dans 3_Etat_Initial/Paysage, même fonctionnement que l'éolien avec la seule AEPE ; dérivation « tampon » (tampon de 500 m autour du bâti, calculé à la création) ; contrôle de couverture sans les gabarits GALET.

## 0.5.15 – 24/11/2026

Villes-carrefours (2-3-04) choisies selon la hiérarchie des routes qui s'y croisent (score : importance 1 = 4, 2 = 2, 3 = 1 par route numérotée ; échangeurs et nœuds proches regroupés ; un par commune ; doublons de tronc commun écartés ; 5 villes, comme le tableau de la carte), et non plus selon la population ; champs routes et score ajoutés ; boutons « Après saisie des aires d'étude » et « Statistiques par aire d'étude » fusionnés en « Recalculer avec les aires d'étude » (une partie impossible n'empêche plus les autres).

## 0.5.14 – 24/11/2026

Une seule fenêtre à deux onglets — « Créer un projet » et « Mettre à jour le projet ouvert » (état du projet et des données, téléchargement des données manquantes puis complétion, compléter le projet, mise à jour après saisie des aires d'étude, statistiques, labels des communes) ; barre EPES réduite à deux boutons ; ZVI WindPRO : champ RESULT contrôlé.

## 0.5.13 – 24/11/2026

Bouton « Compléter le projet » — ajoute au projet ouvert les couches du modèle dont la donnée est arrivée depuis la création (ex. MNT), avec style, groupe, thèmes, légendes et tableaux des mises en page, et les calculs qui en dépendent (relief, points haut et bas, courbes) ; rien n'est retiré ni écrasé.

## 0.5.12 – 24/11/2026

Modèle v0.11 (plus aucune image externe : vagues, hachures et flèche du nord intégrées) ; relief littoral : bornes et points haut / bas calculés sur les terres (communes), pas de courbes de niveau en mer ; MNT par tuiles enregistré en EPSG:4326.

## 0.5.11 – 24/11/2026

Une donnée retirée des données cochées d'office (ex. RGE ALTI 5 m) n'est plus recochée parce qu'elle avait échoué au dernier téléchargement.

## 0.5.10 – 24/11/2026

Paysage éolien — relief à partir de la BD ALTI 25 m (WMS Géoplateforme, environ 1 700 px pour un périmètre de 20 km) à la place du RGE ALTI 5 m, qui n'est plus coché d'office (il reste disponible et sera utilisé si la BD ALTI est absente).

## 0.5.9 – 24/11/2026

MNT RGE ALTI retéléchargé par tuiles de 2 000 px (3 essais par tuile) quand le téléchargement en une pièce échoue (HTTP 400 / 504 sur les grandes emprises), « pas de donnée » déclaré ; mode test : un raster est mis de côté puis remis en place si le nouveau téléchargement échoue (il était supprimé).

## 0.5.8 – 24/11/2026

MNT avec « pas de donnée » non déclaré (ex. -99999 en mer, missions littorales) : relief, points haut et bas et courbes de niveau calculés sur les seules valeurs valides (la création restait bloquée sur les courbes de niveau) ; ces valeurs sont masquées à l'affichage (réglage du projet, fichier inchangé).

## 0.5.7 – 24/11/2026

Monuments « Partiellement Classé » et « Partiellement Classé-Inscrit » comptés comme classés (2-3-06) ; BD TOPAGE (tronçons, plans d'eau) n'est plus cochée d'office pour le Paysage.

## 0.5.6 – 24/11/2026

Modèle v0.10 — étiquettes limitées aux entités situées dans les aires d'étude (toutes couches sauf départements) dès que les aires sont dessinées ; bouton « Aires d'étude » (barre EPES) qui met tout à jour après la saisie des aires et active cette limitation ; étiquettes de routes découpées sur les aires d'étude ; zones nécessitant l'avis du gestionnaire téléchargées depuis le WFS Géoplateforme ; picto Découvrir intégré au modèle.

## 0.5.5 – 24/11/2026

Modèle v0.9 — étiquettes de routes portées par la couche calculée « Étiquettes de routes » (une ligne par tronçon entre carrefours majeurs, étiquette au milieu du tronçon, doublons d'une même route à moins de 5 km masqués ; champ « afficher » modifiable à la main) ; recalculée par « Mettre à jour les calculs ».

## 0.5.4 – 24/11/2026

Modèle v0.8 — champs calculés ae, surface, densit_pop (Habiter) et ETI (étiquettes de routes) présents dans le modèle de conception lui-même, sans champ saisi à la main dans les données ; un champ réel de la donnée reste prioritaire sur le champ calculé.

## 0.5.3 – 24/11/2026

Modèle v0.7 — ouverture rapide des projets (emprise des cartes calculée sur le rectangle englobant au lieu d'un tampon : quelques secondes au lieu de plusieurs minutes) ; boutons « Mettre à jour les statistiques par aire d'étude » et « Actualiser le tableau des labels des communes » (barre d'outils EPES) ; table des statistiques créée vide si les aires d'étude ne sont pas encore dessinées.

## 0.5.2 – 24/11/2026

Modèle v0.6 — statistiques par aire d'étude calculées (ZVI, monuments historiques, sites ; tableaux 2-3-06 et 2-3-07 limités à l'AEPE), recalculées par « Mettre à jour les calculs » ; labels des communes (2-3-05) calculés automatiquement à partir des listes officielles et de l'Atlas des patrimoines ; noms de départements tirés de la donnée.

## 0.5.1 – 24/11/2026

Modèle v0.5 — Habiter : population totale limitée à l'AEPE (chefs-lieux dans les aires d'étude), pictos maison et personne intégrés au projet.

## 0.5.0 – 23/11/2026

Parcourir — carrefours (≥ 4 branches, ronds-points regroupés), étiquettes de routes automatiques entre carrefours, villes et temps d'accès à la ZIP ; tableaux par aire triés AEPE, AEPR, AEPI ; Habiter sans ligne vide et densité de l'aire entière ; légendes GR / GRP construites à partir des données ; modèle v0.4.

## 0.4.1 – 23/11/2026

Mode test corrigé (fichier verrouillé sous Windows/OneDrive) : les GeoPackage ne sont plus supprimés, la couche est remplacée à l'intérieur du fichier.

## 0.4.0 – 23/11/2026

Mode test (remplacer les données) ; WFS Géoplateforme téléchargés un par un avec délai réseau allongé et contrôle d'exhaustivité ; contrôle de couverture des cartes ; Habiter : champs calculés ae, surface, densit_pop ; modèle v0.3 sans étiquettes de cours d'eau de Largeasse.

## 0.3.0 – 23/11/2026

Modèle v0.2 (cartes calées sur l'AEPE, repli ZIP + périmètre) ; calculs à la création : bornes du relief, points haut et bas, courbes de niveau 20 m ; menu « Mettre à jour les calculs ».

## 0.2.4 – 23/11/2026

Tables PostgreSQL sans géométrie (INSEE unités urbaines : insee.uu_uu2020, insee.uu_composition_communale) téléchargées et utilisées pour les jointures à la place des tableurs.

## 0.2.3 – 23/11/2026

BD Carthage récupérée sur Postgres (sandre.bd_carthage_cours_d_eau) via extraction.json, sans modifier l'extracteur.

## 0.2.2 – 23/11/2026

Bouton « Relancer les téléchargements manquants » (échecs repérés dans le journal, fichiers vides mis de côté sur confirmation) ; biens UNESCO et monuments historiques cochés d'office ; MH en points dérivés de l'extraction.

## 0.2.1 – 23/11/2026

Journal détaillé de l'extraction, cache Atlas des patrimoines vidé à chaque lancement, contrôle des identifiants.

## 0.2.0 – 23/11/2026

Téléchargement des données intégré (extracteur EPES), données présentes jamais écrasées.

## 0.1.0 – 23/11/2026

Premier prototype, modèle Paysage éolien – état initial v0.1.
