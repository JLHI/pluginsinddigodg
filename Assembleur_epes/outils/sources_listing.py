# -*- coding: utf-8 -*-
"""
Sources de téléchargement de l'extracteur depuis le Listing données (plugin 0.6.0, décision du 26/11/2026).

Référence : onglet « Plugin transcription » de « Listing données.xlsx » (une ligne par source).
Sortie : sources.json au format de l'extracteur ({"groups": {groupe: {"sources": [...]}}}), publié avec les modèles
dans 9-PUBLICATION ; le plugin le lit à la place de sa copie interne (extracteur/sources.py).

Colonnes :
  Groupe (Communs, Paysage, EIE, MNB) · ID (unique) · Nom · Type · Nomenclature (unique : nom du fichier produit)
  · Dossier cible (ex. 4-DATA VECTEUR/Patrimoine)
  toutes les autres colonnes non vides vont dans la connexion (conn) de la source, avec ces conversions :
  - skip_native, skip_geojson, decoupage : Oui / Non (decoupage = Oui : WFS sans pagination, téléchargé par
    découpage de l'emprise, plafond max_par_requete, ex. Géorisques ; plugin 0.6.2 et suivants) ;
  - category_filter : valeurs séparées par « | » ;
  - champs : champs à garder au téléchargement, séparés par « | » (vide = tous ; géométrie et identifiant interne
    toujours gardés ; plugin 0.6.8) ; la chaîne vérifie que les champs utilisés par les modèles y figurent ;
  - nombres entiers (srid, out_sr, page_size, resolution…) : écrits comme des nombres ;
  - le reste : texte tel quel (ex. version « 1.1.0 »).
Une colonne nouvelle (paramètre d'un connecteur existant) est reprise telle quelle et signalée.

Contrôles (BLOQUANT : la publication est refusée) : groupe ou type inconnu, ID ou nomenclature vide ou en double,
dossier cible vide, valeur secrète (mot de passe, jeton, clé en clair). Les connexions passent par le service
PostgreSQL « referentiels » (pg_service.conf), par des variables QGIS (credentials_var, api_key_var : NOMS de
variables) ou par l'authentification QGIS : aucun identifiant n'est écrit dans le Listing.

Usage :
    python sources_listing.py <Listing données.xlsx> <sortie sources.json> [--comparer <extracteur/sources.py>]
Code de sortie 1 si un BLOQUANT est trouvé (la sortie n'est alors pas écrite).
"""
import argparse
import json
import os
import re
import runpy
import sys

import openpyxl

ONGLET = "Plugin transcription"
GROUPES = ("Communs", "Paysage", "EIE", "MNB")
# types traités par le plugin (extracteur/connectors.py › fetch_source)
TYPES = ("manual", "raster", "postgis", "wfs", "api_geojson", "api_datatourisme", "itineraires_merged",
         "api_overpass", "api_csv_point", "api_arcgis", "api_adp_dynamic", "raster_ign", "raster_slope")
FIXES = {"Groupe": "groupe", "ID": "id", "Nom": "name", "Type": "type", "Nomenclature": "nomenclature",
         "Dossier cible": "dossier"}
OPTIONNELLES = {"Source": "source"}   # 0.6.13 : producteur affiché dans l'onglet Données (« Source – Nom »)
CONN_CONNUES = {"service", "schema", "table", "geom_column", "srid", "key_column", "base_url", "url", "wms_url",
                "login_url", "typename", "layer", "version", "srsname", "geom_field", "resolution", "bbox_param",
                "layer_geometry", "api_key_var", "credentials_var", "ods_where_geo_field", "category_filter",
                "skip_native", "skip_geojson", "where", "out_sr", "page_size", "decoupage", "max_par_requete",
                "champs"}
BOOLEENS = {"skip_native", "skip_geojson", "decoupage"}
LISTES = {"category_filter", "champs"}
TEXTES = {"version", "typename", "layer", "where", "table", "schema", "service"}   # jamais convertis en nombre
OUI, NON = {"oui", "vrai", "true", "1", "x", "yes"}, {"non", "faux", "false", "0", "no", ""}
RX_SECRET = re.compile(r"(password|passwd|pwd|secret|token|apikey|api_key)\s*[=:]\s*[^&\s|]+", re.I)
COLONNES_INTERDITES = re.compile(r"^(password|passwd|pwd|secret|token|user|login|api_key)$", re.I)


def _texte(v):
    return "" if v is None else str(v).strip()


def _valeur(cle, v):
    if cle in BOOLEENS:
        t = _texte(v).lower()
        if isinstance(v, bool):
            return v
        if t in OUI:
            return True
        if t in NON:
            return False
        raise ValueError("%s : « %s » (attendu Oui / Non)" % (cle, v))
    if cle in LISTES:
        if isinstance(v, (list, tuple)):
            return list(v)
        return [x.strip() for x in str(v).split("|") if x.strip()]
    if cle in TEXTES:
        if isinstance(v, float) and v.is_integer():
            return str(int(v))
        return _texte(v)
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return int(v) if float(v).is_integer() else v
    t = _texte(v)
    return int(t) if re.fullmatch(r"-?\d+", t) and cle in {"srid", "out_sr", "page_size", "resolution", "max_par_requete"} else t


def lire(chemin):
    """(config, alertes) ; alertes = [(niveau, ligne, message)]."""
    wb = openpyxl.load_workbook(chemin, read_only=True, data_only=True)
    if ONGLET not in wb.sheetnames:
        return None, [("BLOQUANT", None, "onglet « %s » absent du Listing données" % ONGLET)]
    lignes = list(wb[ONGLET].iter_rows(values_only=True))
    entetes = [_texte(h) for h in lignes[0]]
    alertes = []
    manq = [c for c in FIXES if c not in entetes]
    if manq:
        return None, [("BLOQUANT", 1, "colonne(s) absente(s) : %s" % ", ".join(manq))]
    for h in entetes:
        if h and COLONNES_INTERDITES.match(h):
            alertes.append(("BLOQUANT", 1, "colonne « %s » interdite : aucun identifiant dans le Listing "
                                           "(utiliser credentials_var / api_key_var : noms de variables QGIS)" % h))
        elif h and h not in FIXES and h not in OPTIONNELLES and h not in CONN_CONNUES:
            alertes.append(("INFO", 1, "colonne « %s » non standard : reprise telle quelle dans la connexion" % h))
    conf = {"groups": {g: {"sources": []} for g in GROUPES}}
    ids, nomencs = {}, {}
    for n, r in enumerate(lignes[1:], start=2):
        d = {h: v for h, v in zip(entetes, r) if h}
        if not any(_texte(v) for v in d.values()):
            continue
        f = {FIXES[k]: _texte(d.get(k)) for k in FIXES}
        err = []
        if f["groupe"] not in GROUPES:
            err.append("groupe « %s » inconnu (%s)" % (f["groupe"], ", ".join(GROUPES)))
        if f["type"] not in TYPES:
            err.append("type « %s » non traité par le plugin" % f["type"])
        for k, lib in (("id", "ID"), ("nomenclature", "Nomenclature"), ("dossier", "Dossier cible"), ("name", "Nom")):
            if not f[k]:
                err.append("%s vide" % lib)
        if f["id"] in ids:
            err.append("ID « %s » déjà utilisé ligne %d" % (f["id"], ids[f["id"]]))
        if f["nomenclature"] and f["nomenclature"].lower() in nomencs:
            err.append("nomenclature « %s » déjà utilisée ligne %d" % (f["nomenclature"], nomencs[f["nomenclature"].lower()]))
        conn = {}
        for h, v in d.items():
            if h in FIXES or h in OPTIONNELLES or COLONNES_INTERDITES.match(h) or v is None or _texte(v) == "":
                continue
            try:
                conn[h] = _valeur(h, v)
            except ValueError as e:
                err.append(str(e))
            if isinstance(v, str) and RX_SECRET.search(v):
                err.append("colonne %s : valeur secrète en clair (mot de passe, jeton ou clé)" % h)
        for e in err:
            alertes.append(("BLOQUANT", n, "%s : %s" % (f["id"] or "?", e)))
        if err:
            continue
        ids[f["id"]] = n
        nomencs[f["nomenclature"].lower()] = n
        dossier = f["dossier"].replace("\\", "/").strip("/")
        src = {"id": f["id"], "name": f["name"], "type": f["type"], "nomenclature": f["nomenclature"],
               "conn": conn, "target": {"folder": dossier}}
        for h, cle in OPTIONNELLES.items():
            if _texte(d.get(h)):
                src[cle] = _texte(d.get(h))
        conf["groups"][f["groupe"]]["sources"].append(src)
    conf["groups"] = {g: v for g, v in conf["groups"].items() if v["sources"]}
    return conf, alertes


def comparer(conf, chemin_py):
    """Différences avec une configuration Python (copie interne du plugin) : [texte]."""
    ref = runpy.run_path(chemin_py)["DEFAULT_CONFIG"]

    def index(c):
        return {s["id"]: (g, s) for g, v in c["groups"].items() for s in v["sources"]}
    a, b = index(ref), index(conf)
    res = ["ajoutée : %s (%s)" % (k, b[k][1]["name"]) for k in sorted(set(b) - set(a))]
    res += ["retirée : %s (%s)" % (k, a[k][1]["name"]) for k in sorted(set(a) - set(b))]
    for k in sorted(set(a) & set(b)):
        (ga, sa), (gb, sb) = a[k], b[k]
        champs = [c for c in ("name", "source", "type", "nomenclature", "target") if sa.get(c) != sb.get(c)]
        champs += ["conn.%s" % c for c in sorted(set(sa["conn"]) | set(sb["conn"])) if sa["conn"].get(c) != sb["conn"].get(c)]
        if ga != gb:
            champs.insert(0, "groupe")
        if champs:
            res.append("modifiée : %s (%s)" % (k, ", ".join(champs)))
    return res


def nombre(conf):
    return sum(len(v["sources"]) for v in conf["groups"].values())


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("listing")
    p.add_argument("sortie")
    p.add_argument("--comparer", help="extracteur/sources.py de référence (copie interne du plugin)")
    a = p.parse_args()
    conf, alertes = lire(a.listing)
    for niv, n, m in alertes:
        print("%-8s %s%s" % (niv, ("ligne %d : " % n) if n else "", m))
    if conf is None or any(x[0] == "BLOQUANT" for x in alertes):
        sys.exit("sources non écrites : corriger l'onglet « %s » du Listing données" % ONGLET)
    os.makedirs(os.path.dirname(os.path.abspath(a.sortie)), exist_ok=True)
    with open(a.sortie, "w", encoding="utf-8") as f:
        json.dump({"_lisez_moi": "Généré par sources_listing.py depuis l'onglet « %s » du Listing données : "
                                 "ne pas modifier ici." % ONGLET, "groups": conf["groups"]},
                  f, ensure_ascii=False, indent=1)
    print("%d source(s) écrites dans %s" % (nombre(conf), a.sortie))
    if a.comparer:
        diffs = comparer(conf, a.comparer)
        print("écarts avec la copie interne du plugin (%s) : %s" % (os.path.basename(a.comparer), len(diffs) or "aucun"))
        for d in diffs:
            print("   " + d)


if __name__ == "__main__":
    main()
