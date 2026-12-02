# -*- coding: utf-8 -*-
"""
Découpe un projet QGIS modèle en composants réutilisables.

Usage :
  python epes_decoupe.py MODELE.qgz -o DOSSIER_COMPOSANTS [--sources sources.py]
         [--tampon-km 10]

Produit dans DOSSIER_COMPOSANTS :
  styles/<cle>.qml              style principal de chaque couche
  styles/<cle>@<variante>.qml   styles nommés (ex. « atlas »)
                                (27/11/2026 : nom de fichier raccourci au-delà de 40 caractères, ex.
                                zvi_prediag__zones_d_influence_v_1a2b3c4d.qml, et variante à 20 caractères :
                                chemins Windows limités à 260 caractères ; la clé de couche ne change pas)
  mises_en_page/<n°>.qpt        une mise en page par carte (gabarits : 00_….qpt)
  couches.json                  catalogue des couches du modèle (clé, source, origine, styles)
  arbre.json                    arborescence des groupes et ordre des couches
  cartes.json                   composition des cartes (thème, couches, variantes, mise en page)
  projet.json                   variables, SCR, entrée (ZIP + périmètre)

Les identifiants de couche sont remplacés partout par le jeton {{lyr:<cle>}} :
l'assemblage les remplace par les identifiants des couches du projet généré.
Le modèle n'est jamais modifié.
"""
import argparse
import ast
import copy
import hashlib
import datetime as dt
import json
import posixpath
import re
import sys
import unicodedata
from pathlib import Path

from lxml import etree as ET

sys.path.insert(0, str(Path(__file__).parent))
from epes_projet import Projet, RE_CODE, chemin_source, nom_fichier  # noqa: E402

DOCTYPE_QML = "<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>"
VARIABLES_MISSION = ["code_mission", "nom_projet_epes", "nom_client", "departement_projet", "region_projet",
                     "epes_routes_eti", "epes_etiquettes_aires"]
HORS_STYLE = {"id", "datasource", "keywordList", "layername", "srs", "resourceMetadata", "provider",
              "vectorjoins", "layerDependencies", "dataDependencies", "extent", "wgs84extent",
              "map-layer-style-manager", "auxiliaryLayer", "metadataUrls", "noData"}


LONGUEUR_NOM_STYLE = 40      # caractères, sans extension (chemins Windows ≤ 260 caractères)
LONGUEUR_VARIANTE = 20


def court(txt, n):
    """txt s'il ne dépasse pas n caractères, sinon début + empreinte (8 caractères) : unique et stable."""
    if len(txt) <= n:
        return txt
    return "%s_%s" % (txt[:n - 9].rstrip("_"), hashlib.md5(txt.encode("utf-8")).hexdigest()[:8])


def nom_style(cle):
    """Nom du fichier de style d'une couche (sans extension) : la clé, raccourcie si elle est longue."""
    return court(cle, LONGUEUR_NOM_STYLE)


def slug(txt):
    t = unicodedata.normalize("NFKD", txt).encode("ascii", "ignore").decode()
    t = re.sub(r"[^A-Za-z0-9]+", "_", t).strip("_").lower()
    return t or "sans_nom"


def lire_nomenclature(chemin):
    """Nomenclatures de l'extracteur (sources.py) -> {nomenclature: (groupe, nom)}."""
    if not chemin:
        return {}
    if str(chemin).lower().endswith(".json"):        # sources.json publié (sources_listing.py)
        conf = json.loads(Path(chemin).read_text(encoding="utf-8"))
        return {s["nomenclature"].lower(): (g, s.get("name", ""))
                for g, d in conf["groups"].items() for s in d.get("sources", []) if s.get("nomenclature")}
    arbre = ast.parse(Path(chemin).read_text(encoding="utf-8"))
    for n in arbre.body:
        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "DEFAULT_CONFIG":
            conf = ast.literal_eval(n.value)
            return {s["nomenclature"].lower(): (g, s.get("name", ""))
                    for g, d in conf["groups"].items() for s in d.get("sources", []) if s.get("nomenclature")}
    return {}


def origine(c, nomenc, gabarit):
    prov, ds = c["fournisseur"], c["source"]
    if gabarit:
        return "gabarit"
    if c.get("epes_nom") == "zip":
        return "entrée (ZIP)"
    if prov in ("wms", "xyz", "wfs", "arcgismapserver", "arcgisfeatureserver", "vectortile"):
        return "flux web"
    if prov == "memory":
        return "temporaire"
    f = Path(nom_fichier(chemin_source(ds))).stem.lower()
    if f in nomenc:
        return "extracteur:%s" % f
    if "paysage_travail" in f:
        return "consultant"
    if "windpro" in ds.lower() or f.startswith("zvi"):
        return "windpro"
    return "manuel"


class Decoupe:
    def __init__(self, projet, sortie, nomenc, tampon_km, dossier_modele="8-PROJETS QGIS/3_Etat_Initial/Paysage",
                 fichiers_initiaux=None, nom_projet="_{code_mission}_ei_paysage.qgz"):
        self.nom_projet = nom_projet
        self.dossier_modele = dossier_modele.replace("\\", "/").strip("/")
        self.fichiers_initiaux = fichiers_initiaux or []
        self.p = projet
        self.out = Path(sortie)
        self.nomenc = nomenc
        self.tampon_km = tampon_km
        self.cles = self._attribuer_cles()
        ids = sorted(self.cles, key=len, reverse=True)
        self.rx = re.compile("|".join(re.escape(i) for i in ids))
        self.alertes = []

    def _attribuer_cles(self):
        cles, prises = {}, set()
        compte = {}
        for c in self.p.couches.values():
            if c["epes_nom"]:
                compte[c["epes_nom"]] = compte.get(c["epes_nom"], 0) + 1
        for i, c in self.p.couches.items():
            base = c["epes_nom"] or slug(c["nom"])
            if c["epes_nom"] and compte[c["epes_nom"]] > 1:
                # plusieurs couches pour une même donnée : la clé distingue la couche
                base = "%s__%s" % (c["epes_nom"], slug(c["nom"]))
            cle, n = base, 2
            while cle in prises:
                cle, n = "%s_%d" % (base, n), n + 1
            prises.add(cle)
            cles[i] = cle
        return cles

    def jeton(self, txt):
        return self.rx.sub(lambda m: "{{lyr:%s}}" % self.cles[m.group(0)], txt)

    def jetonner(self, elem):
        """Remplace les identifiants de couche dans tout le sous-arbre (attributs et textes)."""
        for e in elem.iter():
            if not isinstance(e.tag, str):
                continue
            for k, v in e.attrib.items():
                if v and self.rx.search(v):
                    e.set(k, self.jeton(v))
            if e.text and self.rx.search(e.text):
                e.text = self.jeton(e.text)
        return elem

    def ecrire_xml(self, chemin, elem, doctype=None):
        chemin.parent.mkdir(parents=True, exist_ok=True)
        xml = ET.tostring(elem, encoding="unicode", pretty_print=False)
        with open(chemin, "w", encoding="utf-8", newline="\n") as f:
            if doctype:
                f.write(doctype + "\n")
            f.write(xml)

    # ------------------------------------------------------------------ styles
    def style_qml(self, ml):
        q = ET.Element("qgis", {k: v for k, v in ml.attrib.items() if k not in ("type", "geometry", "wkbType")})
        q.set("version", self.p.racine.get("version", ""))
        q.set("styleCategories", "AllStyleCategories")
        for ch in ml:
            if isinstance(ch.tag, str) and ch.tag not in HORS_STYLE:
                q.append(copy.deepcopy(ch))
        return self.jetonner(q)

    def styles(self):
        res = {}
        for i, c in self.p.couches.items():
            cle, ml = self.cles[i], c["elem"]
            fich = "styles/%s.qml" % nom_style(cle)
            self.ecrire_xml(self.out / fich, self.style_qml(ml), DOCTYPE_QML)
            variantes = {}
            msm = ml.find("map-layer-style-manager")
            courant = msm.get("current") if msm is not None else ""
            if msm is not None:
                for s in msm.findall("map-layer-style"):
                    nom, q = s.get("name"), s.find("qgis")
                    if nom == courant or q is None:
                        continue
                    f2 = "styles/%s@%s.qml" % (nom_style(cle), court(slug(nom), LONGUEUR_VARIANTE))
                    self.ecrire_xml(self.out / f2, self.jetonner(copy.deepcopy(q)), DOCTYPE_QML)
                    variantes[nom] = f2
            res[i] = (fich, courant or "défaut", variantes)
        return res

    # --------------------------------------------------------- mises en page
    def mises_en_page(self):
        res = {}
        for m in self.p.mises_en_page:
            code = self.p.code_carte(m["nom"])
            nom_f = code if code else slug(m["nom"])
            fich = "mises_en_page/%s.qpt" % nom_f
            lay = self.jetonner(copy.deepcopy(m["elem"]))
            self.ecrire_xml(self.out / fich, lay)
            res[m["nom"]] = fich
        return res

    # ------------------------------------------------------------- écriture
    def executer(self):
        p = self.p
        styles = self.styles()
        mep = self.mises_en_page()

        couches = []
        for i, c in p.couches.items():
            grp = p.groupes.get(i, "")
            gab = grp.startswith("(")
            fich, courant, var = styles[i]
            joints = []
            for j in c["elem"].iter("join"):
                d = dict(j.attrib)
                d["joinLayerId"] = self.cles.get(d.get("joinLayerId"), "?")
                sub = j.find("joinFieldsSubset")
                d["champs"] = [f.get("name") for f in sub.findall("field")] if sub is not None else None
                joints.append(d)
            src_racine, hors = self._source_racine(c)
            couches.append({
                "cle": self.cles[i], "nom": c["nom"], "groupe": grp, "type": c["type"],
                "geometrie": c["geometrie"], "fournisseur": c["fournisseur"],
                "source_modele": self._source_sans_secret(c["source"]),
                "source_racine": src_racine, "hors_mission": hors,
                "origine": origine(c, self.nomenc, gab),
                "style": fich, "style_courant": courant, "variantes": var,
                "jointures": joints, "epes_nom_defini": bool(c["epes_nom"]),
            })

        arbre = self._arbre(p.racine.find("layer-tree-group"))

        presets = p.racine.find("visibility-presets")
        if presets is not None:
            q = ET.Element("qgis")
            q.append(self.jetonner(copy.deepcopy(presets)))
            self.ecrire_xml(self.out / "themes.xml", q)

        cartes = []
        for t in p.themes:
            code = p.code_carte(t["nom"])
            m_assoc = [m["nom"] for m in p.mises_en_page
                       if any(it["theme"] == t["nom"] for it in m["items"])]
            cartes.append({
                "code": code, "theme": t["nom"],
                "mises_en_page": [mep[n] for n in m_assoc],
                "couches": [{"cle": self.cles.get(c["id"], "?"), "visible": c["visible"],
                             "style": c["style"],
                             "legende_cochee": t["legendes_cochees"].get(c["id"])}
                            for c in t["couches"]],
            })
        utilisees = {f for c in cartes for f in c["mises_en_page"]}
        sans_theme = [{"mise_en_page": n, "fichier": f} for n, f in mep.items() if f not in utilisees]

        projet = {
            "modele": Path(p.chemin).name,
            "version_qgis": p.racine.get("version"),
            "scr": p.racine.findtext("projectCrs/spatialrefsys/authid"),
            "decoupe_le": dt.date.today().isoformat(),
            "entree": {
                "description": "Entrée unique de l'outil : la ZIP et un périmètre autour (tampon). "
                               "L'extraction et le cadrage des cartes en dépendent.",
                "couche": "zip",
                "tampon_km": self.tampon_km,
                "parametres_extracteur": {"INPUT_POLYGON": "zip", "BUFFER_DISTANCE": self.tampon_km},
            },
            "variables": {k: ("" if k in VARIABLES_MISSION and k != "code_mission" else v)
                          for k, v in p.variables.items()},
            "variables_mission": VARIABLES_MISSION,
            "dossier_projet": self.dossier_modele,
            "nom_projet": self.nom_projet,
            "fichiers_initiaux": self.fichiers_initiaux,
            "mises_en_page_sans_theme": sans_theme,
        }
        for nom, obj in (("couches.json", couches), ("arbre.json", arbre),
                         ("cartes.json", cartes), ("projet.json", projet)):
            with open(self.out / nom, "w", encoding="utf-8") as f:
                json.dump(obj, f, ensure_ascii=False, indent=2)
        return couches, cartes, mep

    def _source_racine(self, c):
        """Source exprimée relativement à la racine de la mission (dossier contenant 4-DATA VECTEUR…)."""
        if c["fournisseur"] not in ("ogr", "gdal", "delimitedtext", "spatialite"):
            return None, False
        ds = c["source"]
        fich, _, suite = ds.partition("|")
        fich = fich.replace("\\", "/")
        if re.match(r"^[A-Za-z]:/", fich) or fich.startswith("/"):
            return ds, True
        norm = posixpath.normpath(posixpath.join(self.dossier_modele, fich))
        hors = norm.startswith("..")
        return norm + (("|" + suite) if suite else ""), hors

    def _arbre(self, g):
        res = []
        if g is None:
            return res
        for e in g:
            if e.tag == "layer-tree-group":
                res.append({"type": "groupe", "nom": e.get("name"), "coche": e.get("checked") == "Qt::Checked",
                            "deplie": e.get("expanded") == "1", "enfants": self._arbre(e)})
            elif e.tag == "layer-tree-layer":
                res.append({"type": "couche", "cle": self.cles.get(e.get("id"), "?"),
                            "coche": e.get("checked") == "Qt::Checked", "deplie": e.get("expanded") == "1"})
        return res

    @staticmethod
    def _source_sans_secret(ds):
        return re.sub(r"(password|user)='?[^' ]*'?", r"\1=***", ds, flags=re.I)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("modele")
    ap.add_argument("-o", "--sortie", required=True)
    ap.add_argument("--sources", help="sources.py de l'extracteur (pour qualifier l'origine des données)")
    ap.add_argument("--tampon-km", type=float, default=None,
                    help="Périmètre autour de la ZIP (km). Non renseigné = saisi librement dans le plugin.")
    ap.add_argument("--nom-projet", default="_{code_mission}_ei_paysage.qgz",
                    help="nom du projet généré ({code_mission} remplacé par le code de la mission)")
    ap.add_argument("--dossier-modele", default="8-PROJETS QGIS/3_Etat_Initial/Paysage",
                    help="Emplacement du modèle dans l'arborescence d'une mission (sert à exprimer les sources)")
    ap.add_argument("--fichier-initial", action="append", default=[], metavar="MODELE=CIBLE",
                    help="Fichier copié dans la mission s'il n'existe pas (ex. donnees/x_vide.gpkg=4-DATA VECTEUR/x.gpkg)")
    a = ap.parse_args()
    p = Projet(a.modele)
    fi = [{"modele": x.split("=", 1)[0], "cible": x.split("=", 1)[1]} for x in a.fichier_initial]
    d = Decoupe(p, a.sortie, lire_nomenclature(a.sources), a.tampon_km, a.dossier_modele, fi, a.nom_projet)
    couches, cartes, mep = d.executer()
    print("%d couches, %d styles nommés, %d cartes, %d mises en page -> %s"
          % (len(couches), sum(len(c["variantes"]) for c in couches), len(cartes), len(mep), a.sortie))


if __name__ == "__main__":
    main()
