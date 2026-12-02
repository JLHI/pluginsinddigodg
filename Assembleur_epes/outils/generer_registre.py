# -*- coding: utf-8 -*-
"""
Génère le registre unique (3-REGISTRE/registre.json) à partir des fichiers actuels :

  - sources.json (Listing données › Plugin transcription, sources_listing.py) ou extracteur/sources.py :
    sources téléchargeables
  - <modèle>/extraction.json       : sources et tables PostgreSQL ajoutées par le modèle, alternatives
  - <modèle>/calculs.json          : paramètres des calculs           → recettes
  - <modèle>/derivations.json      : couches dérivées (centroïdes MH)  → recettes
  - <modèle>/couches.json          : données utilisées par le modèle mais hors extracteur
  - Listing données.xlsx (option)  : thème, libellé et producteur (onglet Feuil1)
  - 2-BIBLIOTHEQUE (option)        : calcule « utilisee_par » (id_carte qui utilisent chaque donnée)

Aucun mot de passe n'est écrit : les connexions PostgreSQL passent par le service pg_service.conf,
les identifiants d'API sont lus dans des variables QGIS dont seul le NOM figure dans le registre.

Usage :
    python generer_registre.py --extracteur <sources.json ou sources.py> --modele <dossier modèle> [--modele <autre volet> ...] --sortie <registre.json>
                               [--listing <Listing données.xlsx>] [--bibliotheque <2-BIBLIOTHEQUE>]
"""
import argparse
import datetime
import glob
import json
import os
import re
import runpy

CLES_INTERDITES = ("password", "pwd", "passwd", "secret", "token", "api_key")


# --------------------------------------------------------------------------- utilitaires
def nettoyer_connexion(conn):
    """Copie de la connexion sans aucune valeur secrète (seuls les NOMS de variables sont gardés)."""
    propre = {}
    for k, v in (conn or {}).items():
        kl = k.lower()
        if any(x in kl for x in CLES_INTERDITES) and not kl.endswith("_var"):
            continue
        propre[k] = v
    return propre


def base_fichier(source):
    """'4-DATA VECTEUR/x/clc_urbain.shp|layername=...' → ('clc_urbain', 'couche interne' ou None)."""
    if not source:
        return None, None
    chemin, _, reste = source.partition("|")
    nom = os.path.basename(chemin)
    for suffixe in (".xlsx.", ".csv."):          # tableurs lus via VRT : unite_urbaine_2020.xlsx.UU2020.vrt
        if suffixe in nom:
            nom = nom.split(suffixe)[0]
            break
    nom = os.path.splitext(nom)[0]
    m = re.search(r"layername=([^|]+)", reste)
    return nom, (m.group(1) if m else None)


def donnee_de_couche(c, alternatives=None):
    """Identifiant de la donnée du registre utilisée par une couche du modèle (clé couches.json)."""
    alternatives = alternatives or {}
    cle, origine = c["cle"], c.get("origine", "")
    if cle in alternatives:                                  # ex. tableurs UU → tables INSEE
        return base_fichier(alternatives[cle][0])[0], None
    if origine.startswith("extracteur:"):
        return origine.split(":", 1)[1], None
    if origine == "gabarit" and c.get("fournisseur") == "memory":
        return None, None                                   # couche de légende / gabarit, sans donnée
    if origine == "flux web":
        return "flux_" + cle, None
    if origine == "entrée (ZIP)":
        return "zip", None
    speciales = {"stats_aires": "stats_aires", "patrimoine_communes_patrimoine_communes": "patrimoine_communes",
                 "points_haut_bas": "points_haut_bas", "courbes_niveau_20m": "courbes_niveau_20m",
                 "noeuds_routiers": "noeuds_routiers", "etiquettes_routes": "etiquettes_routes", "adp_mh": "adp_mh_centroid",
                 "bdcarthage_troncon": "bdcarthage_troncon"}
    if cle in speciales:
        return speciales[cle], None
    return base_fichier(c.get("source_racine"))


# --------------------------------------------------------------------------- données
def donnees_extracteur(chemin_sources, extraction):
    if chemin_sources.lower().endswith(".json"):      # sources.json (Listing données, sources_listing.py)
        with open(chemin_sources, encoding="utf-8") as f:
            cfg = json.load(f)
    else:
        cfg = runpy.run_path(chemin_sources)["DEFAULT_CONFIG"]
    d = {}
    for groupe, g in cfg["groups"].items():
        for s in g["sources"]:
            d[s["nomenclature"]] = {
                "nom": s["name"], "origine": "extracteur", "groupe_extracteur": groupe,
                "type": s["type"], "connexion": nettoyer_connexion(s.get("conn")),
                "dossier": s.get("target", {}).get("folder"), "fichier": s["nomenclature"] + (".tif" if s["type"].startswith("raster") else ".gpkg"),
                "id_extracteur": s["id"], "statut": "automatisée",
            }
    for sup in extraction.get("sources_supplementaires", []):
        s = sup["source"]
        d[s["nomenclature"]] = {
            "nom": s["name"], "origine": "modèle (source ajoutée)", "groupe_extracteur": sup.get("groupe"),
            "type": s["type"], "connexion": nettoyer_connexion(s.get("conn")),
            "dossier": s.get("target", {}).get("folder"), "fichier": s["nomenclature"] + ".gpkg",
            "id_extracteur": s["id"], "statut": "automatisée",
            "note": "Source retenue pour 2-3-01 ; colonne géométrie « geom » confirmée (24/11/2026)." if s["id"] == "bdcarthage_troncon" else None,
        }
    for t in extraction.get("tables_supplementaires", []):
        d[t["nomenclature"]] = {
            "nom": t["name"], "origine": "modèle (table PostgreSQL)", "type": "table_postgis",
            "connexion": {"service": t.get("service"), "schema": t["schema"], "table": t["table"]},
            "dossier": t["dossier"], "fichier": t["nomenclature"] + ".gpkg", "statut": "automatisée",
            "contrat_champs": {"colonnes_attendues": t.get("colonnes_attendues", []), "alias": t.get("alias", {})},
        }
    for nom in extraction.get("a_cocher", []):
        if nom in d:
            d[nom]["cochee_d_office_modele_paysage"] = True
    return d


ORIGINES = {
    "consultant": ("consultant", "Saisie par le consultant (GeoPackage de travail)", "hors automatisation"),
    "windpro": ("windpro", "Export WindPRO déposé par le consultant à un emplacement fixe (7-PROJETS WINDPRO, "
                "nom convenu, ex. zvi_prediag.shp, champ RESULT) : chargé tel quel à la création ou par « Compléter »",
                "automatisée (emplacement convenu)"),
    "entrée (ZIP)": ("entree", "Couche ZIP fournie à la création du projet", "entrée de l'outil"),
    "flux web": ("flux_web", "Fond de carte en flux (WMS/XYZ)", "en ligne"),
    "manuel": ("a_fournir", "Fichier préparé à la main dans la mission", "à automatiser"),
}


def donnees_modele(couches, alternatives, d):
    """Ajoute les données utilisées par le modèle mais absentes de l'extracteur."""
    for c in couches:
        did, interne = donnee_de_couche(c, alternatives)
        if not did or did in d:
            continue
        orig, libelle, statut = ORIGINES.get(c.get("origine", ""), ("a_fournir", "", "à automatiser"))
        chemin = (c.get("source_racine") or "").partition("|")[0]
        e = {"nom": c.get("nom"), "origine": orig, "type": c.get("fournisseur"), "dossier": os.path.dirname(chemin) or None,
             "fichier": os.path.basename(chemin) or None, "statut": statut, "note": libelle or None}
        if c.get("hors_mission"):
            e["statut"] = "hors mission : à intégrer à l'extracteur"
            e["dossier"], e["fichier"] = None, None
            e["note"] = "Chargée depuis un dossier personnel dans le projet de Largeasse (contexte éolien DREAL)."
        if did == "paysage_travail":
            e["nom"] = "Couche de travail du consultant"
            e["couches_internes"] = sorted({base_fichier(x.get("source_racine"))[1] for x in couches
                                            if (x.get("source_racine") or "").startswith("4-DATA VECTEUR/Paysage/couche de travail/paysage_travail.gpkg")} - {None})
        d[did] = e
    return d


def donnees_calculees(calculs, derivations, d):
    for cle, conf, nom in (("points_haut_bas", calculs.get("points_haut_bas"), "Points haut et bas"),
                           ("courbes_niveau_20m", calculs.get("courbes"), "Courbes de niveau 20 m"),
                           ("noeuds_routiers", (calculs.get("reseau") or {}).get("noeuds"), "Nœuds routiers, distance et temps jusqu'à la ZIP"),
                           ("etiquettes_routes", (calculs.get("reseau") or {}).get("etiquettes"), "Étiquettes de routes (une ligne par tronçon entre carrefours majeurs)")):
        if conf:
            v = conf["vers"]
            d[cle] = {"nom": nom, "origine": "calculee", "recette": {"points_haut_bas": "points_haut_bas", "courbes_niveau_20m": "courbes_niveau",
                                                                     "noeuds_routiers": "reseau", "etiquettes_routes": "reseau"}[cle],
                      "dossier": os.path.dirname(v), "fichier": os.path.basename(v), "statut": "automatisée"}
    for cle, nom, rec in (("stats_aires", "Statistiques par aire d'étude (ZVI, MH, sites)", "stats_aires"),
                          ("patrimoine_communes", "Labels patrimoniaux et touristiques des communes", "patrimoine_communes")):
        if cle in calculs:
            v = calculs[cle]["vers"]
            d[cle] = {"nom": nom, "origine": "calculee", "recette": rec, "dossier": os.path.dirname(v),
                      "fichier": os.path.basename(v), "statut": "automatisée"}
    for der in derivations.get("derivations", []):
        did = base_fichier(der["vers"])[0]
        d[did] = {"nom": der.get("note"), "origine": "derivee", "recette": "derivation_" + did,
                  "dossier": os.path.dirname(der["vers"]), "fichier": os.path.basename(der["vers"]), "statut": "automatisée"}
    return d


def remplacements(extraction, d):
    for cle, chemins in extraction.get("sources_alternatives", {}).items():
        ancien = cle.rsplit("_", 1)[0] if cle.startswith("unite_urbaine_2020") else cle
        nouveau = base_fichier(chemins[0])[0]
        if nouveau in d:
            d[nouveau].setdefault("remplace", []).append("2-DATA TABLEUR/unite_urbaine_2020.xlsx (onglet %s)" % cle.split("_")[-1])
    return d


def fusion_listing(chemin_xlsx, d):
    import openpyxl
    wb = openpyxl.load_workbook(chemin_xlsx, read_only=True, data_only=True)
    ws = wb["Feuil1"]
    lignes = list(ws.iter_rows(values_only=True))
    ent = [str(c).strip() if c else "" for c in lignes[0]]
    i_nom = ent.index("Nomenclature")
    ajoutees = 0
    for r in lignes[1:]:
        if not r or i_nom >= len(r) or not r[i_nom]:
            continue
        info = {"theme": r[0], "libelle": r[1], "type": r[2], "source": r[3],
                "dossier": (str(r[i_nom - 1]).strip("\\").replace("\\", "/") if r[i_nom - 1] else None)}
        info = {k: (str(v).strip() if v is not None else None) for k, v in info.items()}
        for nom in [x.strip() for x in re.split(r"[/,]", str(r[i_nom])) if x.strip()]:
            if nom in d:
                d[nom]["listing"] = info
            else:
                d[nom] = {"nom": info["libelle"], "origine": "listing", "dossier": info["dossier"],
                          "statut": "listée, non automatisée",
                          "note": "Présente seulement dans le Listing données : vérifier si elle double une donnée existante sous un autre nom.",
                          "listing": info}
                ajoutees += 1
    return d, ajoutees


# --------------------------------------------------------------------------- recettes
def recettes(calculs, derivations):
    r = {}
    em = calculs.get("emprise", {})
    r["emprise_etude"] = {
        "nom": "Emprise d'étude", "code": "calculs.emprise_etude",
        "entrees": ["paysage_travail", "zip"], "sorties": ["variables @epes_emprise_calculs, @epes_emprise_provisoire"],
        "parametres": {"couche_aires": em.get("cle_aires"), "champ": em.get("champ"), "valeur": em.get("valeur"),
                       "repli": "ZIP + périmètre saisi (emprise provisoire, signalée)"},
        "declencheurs": ["creation", "aepe"], "portee": "toutes les cartes du volet (cadrage des mises en page)"}
    if "relief" in calculs:
        r["relief_bornes"] = {"nom": "Bornes de l'analyse thématique du relief", "code": "calculs.appliquer_bornes_relief",
                              "entrees": [calculs["relief"]["cle"], "emprise_etude"], "sorties": ["style de la couche relief"],
                              "parametres": {}, "declencheurs": ["creation", "aepe"]}
    if "points_haut_bas" in calculs:
        r["points_haut_bas"] = {"nom": "Points haut et bas", "code": "calculs.ecrire_points_haut_bas",
                                "entrees": [calculs.get("relief", {}).get("cle"), "emprise_etude"], "sorties": ["points_haut_bas"],
                                "parametres": {"vers": calculs["points_haut_bas"]["vers"]}, "declencheurs": ["creation", "aepe"],
                                "regle": "nouveau fichier daté à chaque mise à jour, l'ancien est conservé"}
    if "courbes" in calculs:
        r["courbes_niveau"] = {"nom": "Courbes de niveau", "code": "calculs.courbes_de_niveau",
                               "entrees": [calculs.get("relief", {}).get("cle")], "sorties": ["courbes_niveau_20m"],
                               "parametres": {"intervalle_m": calculs["courbes"]["intervalle"], "vers": calculs["courbes"]["vers"]},
                               "declencheurs": ["creation"]}
    if "champs_calcules" in calculs:
        r["champs_habiter"] = {"nom": "Champs calculés Habiter (ae, surface, densit_pop)", "code": "assembleur.champs_calcules",
                               "entrees": ["ign_chef_lieux", "ign_commune", "paysage_travail"],
                               "sorties": ["champs virtuels sur la couche des chefs-lieux"],
                               "parametres": {"config": calculs["champs_calcules"]}, "declencheurs": ["creation"],
                               "regle": "expressions vivantes : recalculées par QGIS quand l'AEPE change"}
    if "reseau" in calculs:
        rs = calculs["reseau"]
        r["reseau"] = {"nom": "Carrefours majeurs, étiquettes de routes, villes et temps d'accès", "code": "reseau.calcul_complet",
                       "entrees": ["bdtopo_route", "ign_chef_lieux", "ign_commune", "paysage_travail", "zip"],
                       "sorties": ["noeuds_routiers", "etiquettes_routes", "champ virtuel ETI", "controle_carrefours.gpkg", "controle_trajets_villes_zip.gpkg"],
                       "parametres": {k: v for k, v in rs.items() if k != "_note"},
                       "declencheurs": ["creation", "aepe"], "regle": rs.get("_note"),
                       "contrat_champs": {"bdtopo_route": ["cleabs", "nature", "importance", "cpx_numero", "vitesse_moyenne_vl"]}}
    if "stats_aires" in calculs:
        c = calculs["stats_aires"]
        r["stats_aires"] = {"nom": "Statistiques par aire d'étude", "code": "statistiques.calculer",
                            "entrees": [x for x in ("paysage_travail", "zvi_prediag", "adp_mh_centroid", "adp_site_classe_inscrit")],
                            "sorties": ["stats_aires"], "parametres": {k: v for k, v in c.items() if k not in ("_note", "cle")},
                            "declencheurs": ["creation", "aepe"], "regle": c.get("_note")}
    if "patrimoine_communes" in calculs:
        c = calculs["patrimoine_communes"]
        r["patrimoine_communes"] = {"nom": "Labels des communes (2-3-05)", "code": "patrimoine.calculer",
                                    "entrees": ["ign_commune", "adp_spr", "adp_bien_unesco", "adp_site_classe_inscrit",
                                                "labels_communes", "labels_communes_complements"],
                                    "sorties": ["patrimoine_communes"], "parametres": {k: v for k, v in c.items() if k not in ("_note", "cle")},
                                    "declencheurs": ["creation"], "regle": c.get("_note"),
                                    "remplace": "2-DATA TABLEUR/patrimoine_communes.xlsx (saisie manuelle)"}
    if "categories_depuis_donnees" in calculs:
        r["categories_depuis_donnees"] = {"nom": "Légende construite à partir des valeurs de la donnée (GR, GRP)",
                                          "code": "calculs.categories_depuis_donnees",
                                          "entrees": list(calculs["categories_depuis_donnees"].keys()), "sorties": ["style des couches"],
                                          "parametres": calculs["categories_depuis_donnees"], "declencheurs": ["creation"]}
    for der in derivations.get("derivations", []):
        did = base_fichier(der["vers"])[0]
        r["derivation_" + did] = {"nom": der.get("note"), "code": "assembleur._deriver (%s)" % der["type"],
                                  "entrees": [der["nomenclature_extracteur"]], "sorties": [did],
                                  "parametres": {"type": der["type"], "depuis": der["depuis"], "vers": der["vers"]},
                                  "declencheurs": ["creation"], "regle": "la sortie de l'extracteur n'est jamais modifiée"}
    return r


# --------------------------------------------------------------------------- utilisation
def utilisation(bibliotheque, d, r):
    for cj in glob.glob(os.path.join(bibliotheque, "*", "cartes", "*", "carte.json")):
        carte = json.load(open(cj, encoding="utf-8"))
        for c in carte.get("couches", []):
            if c.get("donnee") in d:
                d[c["donnee"]].setdefault("utilisee_par", []).append(carte["id_carte"])
        for rec in carte.get("recettes", []):
            if rec in r:
                r[rec].setdefault("utilisee_par", []).append(carte["id_carte"])
    for cj in glob.glob(os.path.join(bibliotheque, "*", "communs", "couches_communes.json")):
        for c in json.load(open(cj, encoding="utf-8")):
            if c.get("donnee") in d:
                d[c["donnee"]].setdefault("utilisee_par", []).append("communs")
    for x in list(d.values()) + list(r.values()):
        if "utilisee_par" in x:
            x["utilisee_par"] = sorted(set(x["utilisee_par"]))


def _fusion(a, b):
    """Fusion de deux configurations de modèles (listes concaténées sans doublon, dictionnaires fusionnés)."""
    if isinstance(a, dict) and isinstance(b, dict):
        r = dict(a)
        for k, v in b.items():
            r[k] = _fusion(r[k], v) if k in r else v
        return r
    if isinstance(a, list) and isinstance(b, list):
        return a + [x for x in b if x not in a]
    return a


def generer(args):
    # un ou plusieurs modèles (un par volet Segment / Produit / Chapitre) : configurations fusionnées
    modeles = args.modele if isinstance(args.modele, list) else [args.modele]
    extraction, calculs, derivations, couches = {}, {}, {}, []
    for m in modeles:
        lire = lambda n: json.load(open(os.path.join(m, n), encoding="utf-8")) if os.path.exists(os.path.join(m, n)) else {}
        extraction = _fusion(extraction, lire("extraction.json"))
        calculs = _fusion(calculs, lire("calculs.json"))
        derivations = _fusion(derivations, lire("derivations.json"))
        couches += lire("couches.json") or []
    alternatives = extraction.get("sources_alternatives", {})
    d = donnees_extracteur(args.extracteur, extraction)
    d = donnees_calculees(calculs, derivations, d)
    d = donnees_modele(couches, alternatives, d)
    d = remplacements(extraction, d)
    ajout_listing = 0
    if args.listing:
        d, ajout_listing = fusion_listing(args.listing, d)
    for nom, lib in (("labels_communes", "Table de référence des labels de communes (Plus beaux villages, Petites cités de caractère, Plus beaux détours, Villes d'art et d'histoire)"),
                     ("labels_communes_complements", "Ajouts manuels de labels par code INSEE (ex. communes d'un Pays d'art et d'histoire)"),
                     ("pays_art_histoire", "Liste des Pays d'art et d'histoire (noms et départements ; composition non publiée)")):
        d[nom] = {"nom": lib, "origine": "reference", "type": "csv", "dossier": "3-REGISTRE/references", "fichier": nom + ".csv",
                  "statut": "à mettre à jour chaque année" if nom != "labels_communes_complements" else "saisie manuelle"}
    r = recettes(calculs, derivations)
    if args.bibliotheque:
        utilisation(args.bibliotheque, d, r)
    for x in d.values():
        for k in [k for k, v in x.items() if v is None]:
            del x[k]
    return {
        "_lisez_moi": "Registre unique des données et des recettes de calcul. Généré par 6-CODE/outils/generer_registre.py "
                      "à partir des fichiers actuels ; à terme, c'est ce fichier qu'on modifie et dont l'extracteur et le plugin "
                      "dépendent. Aucun mot de passe : service pg_service.conf et noms de variables QGIS seulement.",
        "version": "0.1",
        "genere_le": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "genere_depuis": [os.path.basename(args.extracteur), "extraction.json", "calculs.json", "derivations.json", "couches.json"]
                         + (["Listing données.xlsx (Feuil1)"] if args.listing else []),
        "statistiques": {"donnees": len(d), "recettes": len(r), "ajoutees_depuis_listing": ajout_listing},
        "donnees": dict(sorted(d.items())),
        "recettes": r,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--extracteur", required=True)
    p.add_argument("--modele", required=True, action="append", help="dossier de composants d'un volet (répétable)")
    p.add_argument("--sortie", required=True)
    p.add_argument("--listing")
    p.add_argument("--bibliotheque")
    a = p.parse_args()
    reg = generer(a)
    texte = json.dumps(reg, ensure_ascii=False, indent=1)
    assert not re.search(r'"(password|pwd|passwd|secret|token|api_key)"\s*:', texte, re.I), "secret détecté"
    with open(a.sortie, "w", encoding="utf-8") as f:
        f.write(texte)
    print("registre : %(donnees)d données, %(recettes)d recettes (%(ajoutees_depuis_listing)d ajoutées depuis le Listing)" % reg["statistiques"])
