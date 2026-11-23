# EPES – Création de projet de mission (prototype 0.2.0)

Génère le projet QGIS d'une mission à partir des **composants** d'un modèle
(styles `.qml`, mises en page `.qpt`, composition des cartes). Modèle fourni :
**Paysage éolien – état initial v0.1** (cartes 2-3-01 à 2-3-11).

## Installation

Extensions › Installer/Gérer les extensions › **Installer depuis un ZIP** › choisir
`epes_assembleur_0.2.0.zip`. Le menu **EPES** et un bouton apparaissent.

## Utilisation

1. Ouvrir QGIS et ajouter la couche de la **ZIP** de la mission (fichier .shp ou .gpkg).
2. Menu **EPES › Créer un projet de mission…**
3. Renseigner :
   - **ZIP** : la couche ajoutée ;
   - **Périmètre autour de la ZIP (km)** : saisie libre (« 20 », « 20,5 »…) ;
   - **Dossier de la mission** : dossier qui contient `4-DATA VECTEUR`, `7-PROJETS WINDPRO`…
     (proposé automatiquement à partir de l'emplacement de la ZIP) ;
   - code mission, nom du projet, client (variables des cartouches) ;
   - **Projet à créer** : proposé dans `8-PROJETS QGIS/3_Etat_Initial/Paysage/_<code>_ei_paysage.qgz`.
4. **Données** : la liste reprend les sources de l'extracteur EPES (intégré au plugin). Les données
   utilisées par le modèle sont cochées d'office ; on peut en ajouter. Les données déjà présentes
   dans la mission sont signalées « déjà présente, conservée » : **elles ne sont jamais écrasées
   ni re-téléchargées**.
5. **Créer le projet** : (1) téléchargement en tâche de fond (annulable), puis (2) création du projet.
   Un rapport `<projet>_rapport_generation.txt` est écrit à côté du projet.

## Ce que fait la génération

- télécharge les données manquantes sur la ZIP + périmètre (extracteur intégré, même règles que
  l'extracteur EPES : identifiants dans les variables globales QGIS pour Atlasanté et DATAtourisme) ;
- crée la couche de travail du consultant (`paysage_travail.gpkg`) **si elle n'existe pas** ;
- charge chaque couche du modèle dont la donnée existe dans la mission, applique son style
  et ses variantes (« atlas »), recrée les jointures ;
- recrée les groupes, les thèmes et les mises en page (tables, légendes, atlas rebranchés) ;
- renseigne les variables : code mission, nom, client, périmètre, et calcule
  **départements et régions** touchés par la ZIP + périmètre.

## Règles de sécurité

- Un projet existant n'est **jamais écrasé** ; une donnée déjà présente n'est **jamais écrasée**
  ni re-téléchargée ; aucune donnée de la mission n'est modifiée ni supprimée.
- Si un téléchargement a échoué en laissant un fichier incomplet, supprimez ce fichier à la main
  avant de relancer : le plugin le considère comme présent.
- Une donnée absente n'est pas inventée : la couche n'est pas chargée et figure dans le rapport.
- Le projet courant est fermé sans enregistrement (confirmation demandée s'il a été modifié).

## Limites connues (v0.2)

- Les fonds web (Géoplateforme, OSM…) exigent un accès réseau au moment de la génération.
- Le contexte éolien DREAL (sources hors mission dans le modèle) n'est pas chargé : à intégrer à l'extracteur.
- Cartes 2-3-12 et 2-3-13 : pas encore dans le modèle.
- Pas encore de bouton « Mettre à jour depuis le modèle ».
