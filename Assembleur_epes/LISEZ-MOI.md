# Outil EPES – code (plugin QGIS et chaîne de publication)

Ce dossier est la racine du **dépôt du code** (Forgejo). Les fichiers partagés de l'outil (saisies, modèles de
conception, publication…) restent sur **GEORAMA**, dans `PROJET QGIS EPES` : ils ne sont pas versionnés ici.

## Contenu du dépôt

| Dossier / fichier | Rôle |
| --- | --- |
| `epes_assembleur/` | Code de l'outil, chargé par PluginsInddigoDG (sans `modeles/`, copie interne reconstruite à chaque paquet) ; version dans `version.txt` (surtout pas de `metadata.txt` : il casserait l'installation de PluginsInddigoDG), historique dans `CHANGELOG.md` et son `LISEZ-MOI.md` |
| `epes_assembleur/extracteur/` | Extracteur EPES (base : Epes_Data_Extractor de PluginsInddigoDG) ; `sources.py` = copie interne des sources (même contenu que le Listing) |
| `outils/` | Chaîne de publication et outils de maintenance (Python 3, `openpyxl`, `lxml`, sans QGIS) ; `outils/historique/` : scripts déjà appliqués, pour mémoire |
| `config_transitoire/` | `volets.json` (modèles déclarés) et configuration de chaque volet (`extraction.json`, `calculs.json`, `derivations.json`, GeoPackage vide du consultant) |
| `chemins.json` | Emplacement de `PROJET QGIS EPES` sur GEORAMA et noms de ses sous-dossiers (versionné) |
| `chemins.local.json` | Valeurs propres à un poste (non versionné, voir `.gitignore`) |

## Chemins (`chemins.json`, `chemins.local.json`)

La chaîne cherche `PROJET QGIS EPES` dans cet ordre : variable d'environnement `EPES_RACINE`,
`chemins.local.json`, dossier parent du code (quand ce dossier est encore `PROJET QGIS EPES/6-CODE`),
`chemins.json`. Pour un poste où le SharePoint est synchronisé ailleurs que dans `C:\1drv`, créer
`chemins.local.json` à côté de `chemins.json` :

```json
{"racine_georama": "C:/Users/<identifiant>/Inddigo/GEOMATIQUE - GEORAMA/02-DEVELOPPEMENT/PROJET QGIS EPES"}
```

`racine_georama` peut être une liste : le premier chemin qui existe est retenu. Par défaut, `chemins.json`
contient `C:/1drv/INDDIGO/…/PROJET QGIS EPES` puis `C:/INDDIGO/…/PROJET QGIS EPES` (SharePoint synchronisé
à la racine de C:). `EPES_RACINE` accepte aussi plusieurs chemins séparés par « ; ».

Contrôle (ne modifie rien) : `python outils/chaine.py --chemins`.

Dans QGIS (éditeurs) : menu EPES › Publier les modèles… › **Emplacement du code…** → choisir `outils/chaine.py`
du dépôt (mémorisé sur le poste, plugin 0.6.16 et suivants).

## Répartition dépôt / GEORAMA

| Dans le dépôt (Forgejo) | Reste sur GEORAMA (`PROJET QGIS EPES`) |
| --- | --- |
| `epes_assembleur/`, `outils/`, `config_transitoire/`, `chemins.json`, `.gitignore`, ce fichier | `0-SAISIE` (Excel renseignés par les experts), `4-MODELES DE CONCEPTION` (projets QGIS + données, ~830 Mo), `2-BIBLIOTHEQUE` et `3-REGISTRE` (produits par la chaîne ; `3-REGISTRE/references` est une saisie), `9-PUBLICATION` (lu par le plugin sur tous les postes), `7-DISTRIBUTION` (paquets à installer), `8-DOCUMENTATION` (note méthodo, journal des modèles), `RAPPORT_CONTROLE.md`, `LISEZ-MOI.md` racine, `_sauvegardes`, `Old` |

Jamais dans le dépôt : identifiants ou mots de passe (PostgreSQL passe par `pg_service.conf`, service
`referentiels` ; clés d'API par des variables QGIS), données, paquets `.zip`, `Old` (contient un fichier avec un
identifiant en clair).

## Commandes

| Commande | Effet |
| --- | --- |
| `python outils/chaine.py --chemins` | Affiche les chemins retenus |
| `python outils/chaine.py --sans-decoupage` | Catalogue, sources, registre, contrôle (sans découper les modèles) |
| `python outils/chaine.py` | Chaîne complète : découpage des modèles → `2-BIBLIOTHEQUE`, registre, contrôle |
| `python outils/chaine.py --publier` | Chaîne complète puis publication dans `9-PUBLICATION` si aucun BLOQUANT |
| `python outils/chaine.py --restaurer` | Remet la publication précédente |

Paquet du plugin : code de `epes_assembleur/` (sans `__pycache__`) + modèles publiés de `9-PUBLICATION/modeles`
dans `epes_assembleur/modeles/`, zippé sous `epes_assembleur_<version>.zip` et déposé dans `7-DISTRIBUTION`.

| Script de `outils/` | Rôle |
| --- | --- |
| `chaine.py` | Enchaîne toutes les étapes ; `epes_chemins.py` : chemins (voir ci-dessus) |
| `exporter_catalogue.py` | Carto-catalogue + fichiers de refonte (`0-SAISIE`) → `3-REGISTRE/catalogue_export.json` |
| `sources_listing.py` | Listing données › Plugin transcription → `3-REGISTRE/sources.json` (contrôlé) |
| `epes_decoupe.py`, `verif_decoupe.py` | Projet QGIS de conception → composants ; contrôle sans perte |
| `migrer_vers_bibliotheque.py`, `pictos.py` | Composants → `2-BIBLIOTHEQUE/<volet>/` ; images encapsulées |
| `generer_registre.py` | → `3-REGISTRE/registre.json` (sans aucun secret) |
| `controler_referentiels.py` | Contrôle croisé → `RAPPORT_CONTROLE.md` |
| `empaqueter_plugin.py` | Composants de chaque volet → `modeles/<volet>` d'un plugin |
| `epes_projet.py`, `epes_scan.py` | Inventaire d'un projet QGIS et défauts codés (rapport Excel) |
