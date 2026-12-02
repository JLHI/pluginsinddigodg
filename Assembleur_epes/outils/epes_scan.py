# -*- coding: utf-8 -*-
"""
Scanner de projets QGIS EPES : inventaire, défauts, croisement avec le catalogue.

Usage :
  python epes_scan.py PROJET.qgz [PROJET2.qgz ...] -o rapport.xlsx
         [--catalogue Carto-Catalogue_EPES_v2.xlsx --filiere EOL --segment Paysage]

Le projet n'est jamais modifié. Les mots de passe éventuels des sources sont masqués.
"""
import argparse
import datetime as dt
import re
import sys
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

sys.path.insert(0, str(Path(__file__).parent))
from epes_projet import Projet, RE_CODE, chemin_source, nom_fichier  # noqa: E402

GRAVITES = ["bloquant", "important", "à arbitrer", "à vérifier", "info"]
COULEURS = {"bloquant": "F4B6B6", "important": "FBD9B0", "à arbitrer": "FFF1A8",
            "à vérifier": "DDEBF7", "info": "EDEDED"}
POLICE = "Arial"
ENTETE = PatternFill("solid", fgColor="1F4E5A")


def masquer(ds):
    return re.sub(r"(password|user)='?[^' ]*'?", r"\1=***", ds, flags=re.I)


def lire_catalogue(chemin, filiere, segment):
    ws = openpyxl.load_workbook(chemin, data_only=True, read_only=True)["LISTE"]
    lignes = list(ws.iter_rows(values_only=True))
    entete = next(i for i, l in enumerate(lignes) if l and "Intitulé de la carte" in [str(x) for x in l])
    h = [str(x) if x else "" for x in lignes[entete]]
    col = {n: h.index(n) for n in h if n}
    res = {}
    for l in lignes[entete + 1:]:
        num, idc = l[col["N° carte (figé)"]], l[col.get("id_carte", 0)] or ""
        if not num:
            continue
        if filiere and not str(idc).startswith(filiere + "_"):
            continue
        if segment and str(l[col["Segment"]]).strip().lower() != segment.lower():
            continue
        res[str(num).strip()] = {"intitule": l[col["Intitulé de la carte"]], "id_carte": idc,
                                 "statut": l[col["statut"]] if "statut" in col else "",
                                 "chapitre": l[col["Chapitre"]]}
    return res


def feuille(wb, titre, entetes, lignes, largeurs, filtre=True):
    ws = wb.create_sheet(titre)
    ws.append(entetes)
    for c in ws[1]:
        c.font = Font(name=POLICE, bold=True, color="FFFFFF")
        c.fill = ENTETE
        c.alignment = Alignment(vertical="center", wrap_text=True)
    for l in lignes:
        ws.append(list(l))
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.font = Font(name=POLICE, size=10)
            c.alignment = Alignment(vertical="top", wrap_text=True)
    for i, w in enumerate(largeurs, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    if filtre and lignes:
        ws.auto_filter.ref = ws.dimensions
    return ws


def rapport(projets, sortie, catalogue=None, filiere=None, segment=None):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    cat = lire_catalogue(catalogue, filiere, segment) if catalogue else {}

    # --- Synthèse
    ws = wb.create_sheet("Synthèse")
    ws["A1"] = "Scan de projets QGIS EPES"
    ws["A1"].font = Font(name=POLICE, bold=True, size=14)
    ws["A2"] = "Généré le %s par epes_scan.py. Le projet scanné n'est pas modifié." % dt.date.today().strftime("%d/%m/%Y")
    ws["A3"] = ("Périmètre catalogue : filière %s, segment %s" % (filiere or "toutes", segment or "tous")) if catalogue else "Pas de croisement avec le catalogue"
    r = 5
    ws.cell(r, 1, "Projet")
    for j, g in enumerate(["Couches", "Thèmes", "Mises en page"] + GRAVITES, 2):
        ws.cell(r, j, g)
    for c in ws[r]:
        c.font = Font(name=POLICE, bold=True, color="FFFFFF")
        c.fill = ENTETE
    for p in projets:
        r += 1
        vals = [Path(p.chemin).name, len(p.couches), len(p.themes), len(p.mises_en_page)]
        vals += [sum(1 for d in p.defauts if d["gravite"] == g) for g in GRAVITES]
        for j, v in enumerate(vals, 1):
            ws.cell(r, j, v).font = Font(name=POLICE)
    r += 2
    ws.cell(r, 1, "Lecture des gravités").font = Font(name=POLICE, bold=True)
    aide = {
        "bloquant": "Empêche une carte de fonctionner ou expose un secret. À corriger avant intégration.",
        "important": "Fonctionne dans ce projet mais casse à la duplication ou à la génération. À corriger.",
        "à arbitrer": "Décision métier nécessaire (garder, supprimer, rattacher). Colonne « Décision » de l'onglet Défauts.",
        "à vérifier": "Souvent normal ; à confirmer.",
        "info": "Pour mémoire.",
    }
    for g in GRAVITES:
        r += 1
        ws.cell(r, 1, g).fill = PatternFill("solid", fgColor=COULEURS[g])
        ws.cell(r, 2, aide[g])
    r += 2
    ws.cell(r, 1, "Onglets").font = Font(name=POLICE, bold=True)
    for t, d in [("Défauts", "Liste à traiter ; renseigner la colonne Décision pour les lignes « à arbitrer »."),
                 ("Cartes", "Cartes trouvées (thème, mise en page) et croisement avec le catalogue."),
                 ("Couches", "Inventaire des couches : groupe, source, styles nommés, usages."),
                 ("Mises en page", "Pages, atlas, cartes et thèmes suivis, tables."),
                 ("Variables", "Variables de projet : valeur, usages."),
                 ("Dépendances", "Références par nom de couche et images externes.")]:
        r += 1
        ws.cell(r, 1, t)
        ws.cell(r, 2, d)
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.font = Font(name=POLICE, bold=c.font.bold, size=c.font.size, color=c.font.color)
    ws.column_dimensions["A"].width = 42
    for col in "BCDEFGHI":
        ws.column_dimensions[col].width = 13
    ws.column_dimensions["B"].width = 16

    multi = len(projets) > 1
    pref = (lambda p: [Path(p.chemin).name]) if multi else (lambda p: [])
    hp = ["Projet"] if multi else []
    wp = [28] if multi else []

    # --- Défauts
    lignes = []
    for p in projets:
        for d in sorted(p.defauts, key=lambda d: (GRAVITES.index(d["gravite"]), d["code"], d["objet"])):
            lignes.append(pref(p) + [d["gravite"], d["code"], d["objet"], d["detail"], d["action"], ""])
    ws = feuille(wb, "Défauts", hp + ["Gravité", "Code", "Objet", "Constat", "Action proposée", "Décision"],
                 lignes, wp + [12, 9, 42, 70, 50, 30])
    gcol = 2 if multi else 1
    dcol = gcol + 5
    for row in ws.iter_rows(min_row=2):
        g = row[gcol - 1].value
        row[gcol - 1].fill = PatternFill("solid", fgColor=COULEURS.get(g, "FFFFFF"))
        row[dcol - 1].fill = PatternFill("solid", fgColor="FFFFE0")
    dv = DataValidation(type="list", formula1='"garder,supprimer,corriger,rattacher à une carte,sans objet"', allow_blank=True)
    ws.add_data_validation(dv)
    if lignes:
        dv.add("%s2:%s%d" % (get_column_letter(dcol), get_column_letter(dcol), len(lignes) + 1))

    # --- Cartes
    lignes = []
    for p in projets:
        cartes = p.cartes()
        codes = sorted(set(cartes) | set(cat), key=lambda c: [int(x) if x.isdigit() else 999 for x in c.split("-")])
        for c in codes:
            info = cartes.get(c, {"themes": [], "mises_en_page": []})
            ct = cat.get(c)
            t, m = info["themes"], info["mises_en_page"]
            if t and m:
                sit = "thème + mise en page"
            elif t:
                sit = "thème seul"
            elif m:
                sit = "mise en page seule"
            else:
                sit = "À CONCEVOIR (absente du projet)"
            if cat and not ct:
                sit += " — hors catalogue"
            lignes.append(pref(p) + [c, ct["intitule"] if ct else "", ct["statut"] if ct else "",
                                     "\n".join(t), "\n".join(m), sit])
    feuille(wb, "Cartes", hp + ["N° carte", "Intitulé (catalogue)", "Statut (catalogue)", "Thème(s)",
                                "Mise(s) en page", "Situation"], lignes, wp + [10, 40, 12, 45, 45, 32])

    # --- Couches
    lignes = []
    for p in projets:
        themes_par_couche = {}
        for t in p.themes:
            for c in t["couches"]:
                if c["visible"]:
                    themes_par_couche.setdefault(c["id"], []).append(
                        (p.code_carte(t["nom"]) or t["nom"]) + ("" if c["style"] in ("défaut", "default", "", None) else " [%s]" % c["style"]))
        for i, c in sorted(p.couches.items(), key=lambda x: (p.groupes.get(x[0], ""), x[1]["nom"])):
            usages = sorted(p.utilisees.get(i, []))
            lignes.append(pref(p) + [
                c["nom"], c["epes_nom"], p.groupes.get(i, ""), c["type"], c["geometrie"], c["fournisseur"],
                c.get("categorie_source", ""), c.get("detail_source", ""),
                nom_fichier(chemin_source(c["source"])) if c["fournisseur"] in ("ogr", "gdal") else masquer(c["source"])[:120],
                ", ".join(s for s in c["styles"] if s), ", ".join(themes_par_couche.get(i, [])),
                len(usages), "\n".join(usages[:8]) + ("\n…" if len(usages) > 8 else "")])
    feuille(wb, "Couches", hp + ["Nom", "epes_nom", "Groupe", "Type", "Géométrie", "Fournisseur", "Source",
                                 "Détail source", "Fichier / URL", "Styles nommés", "Cartes (thèmes)",
                                 "Nb usages", "Usages"],
            lignes, wp + [34, 18, 40, 8, 10, 10, 14, 22, 30, 18, 30, 8, 45])

    # --- Mises en page
    lignes = []
    for p in projets:
        for m in p.mises_en_page:
            cartes = [it for it in m["items"] if it["type"] == "carte"]
            lignes.append(pref(p) + [
                m["nom"], " + ".join("%gx%g" % pg for pg in m["pages"]),
                "oui" if m["atlas"] else "", p.couches.get(m["atlas_couche"], {}).get("nom", "") if m["atlas"] else "",
                len(cartes), "\n".join(sorted({it["theme"] for it in cartes if it["theme"]})),
                sum(1 for it in m["items"] if it["type"] == "légende"),
                "\n".join(p.couches.get(t["couche"], {}).get("nom", "« %s » (absente)" % t["nom_couche"])
                          for t in m["tables"] if t["type"] == "table attributaire")])
    feuille(wb, "Mises en page", hp + ["Mise en page", "Page(s) mm", "Atlas", "Couverture atlas",
                                       "Nb cartes", "Thèmes suivis", "Nb légendes", "Tables (couche)"],
            lignes, wp + [45, 14, 7, 25, 9, 45, 10, 35])

    # --- Variables
    lignes = []
    for p in projets:
        noms = sorted(set(p.variables) | set(p.var_utilisees) | set(p.variables_autres))
        for n in noms:
            ou = "projet" if n in p.variables else ("; ".join(sorted(p.variables_autres[n]))[:80] if n in p.variables_autres else "non définie")
            lignes.append(pref(p) + ["@" + n, p.variables.get(n, ""), ou,
                                     len(p.var_utilisees.get(n, [])), "\n".join(sorted(p.var_utilisees.get(n, []))[:6])])
    feuille(wb, "Variables", hp + ["Variable", "Valeur (projet)", "Définie au niveau", "Nb usages", "Usages"],
            lignes, wp + [26, 40, 30, 9, 55])

    # --- Dépendances
    lignes = []
    for p in projets:
        for ctx, typ, cible in sorted(set(p.dependances)):
            lignes.append(pref(p) + [ctx, typ, nom_fichier(cible) if typ == "image externe" else cible])
    feuille(wb, "Dépendances", hp + ["Objet", "Type", "Cible"], lignes, wp + [55, 18, 50])

    wb.save(sortie)
    return sortie


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("projets", nargs="+")
    ap.add_argument("-o", "--sortie", default="scan_projet_qgis.xlsx")
    ap.add_argument("--catalogue")
    ap.add_argument("--filiere", help="EOL ou PV")
    ap.add_argument("--segment", help="EIE, MNB, Paysage…")
    a = ap.parse_args()
    projets = [Projet(p) for p in a.projets]
    rapport(projets, a.sortie, a.catalogue, a.filiere, a.segment)
    for p in projets:
        print("%s : %d couches, %d thèmes, %d mises en page, %d constats"
              % (Path(p.chemin).name, len(p.couches), len(p.themes), len(p.mises_en_page), len(p.defauts)))
    print("Rapport :", a.sortie)


if __name__ == "__main__":
    main()
