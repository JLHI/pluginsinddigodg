# -*- coding: utf-8 -*-
"""
Lecture et analyse d'un projet QGIS (.qgz / .qgs) sans QGIS.

Module commun au scanner (epes_scan.py) et au découpage en composants
(epes_decoupe.py). Dépendance : lxml (fournie avec QGIS sous Windows).
"""
import re
import zipfile
from collections import defaultdict
from pathlib import PurePosixPath, PureWindowsPath

from lxml import etree as ET

TYPES_ITEMS = {
    "65637": "groupe", "65638": "page", "65639": "carte", "65640": "image",
    "65641": "étiquette", "65642": "légende", "65643": "forme",
    "65644": "polygone", "65645": "polyligne", "65646": "barre d'échelle",
    "65647": "cadre", "65648": "html", "65649": "table attributaire",
    "65650": "table texte", "65651": "carte 3D", "65652": "table manuelle",
    "65653": "marqueur", "65654": "profil",
}
RE_CODE = re.compile(r"^\s*(\d+-\d+-\d+)\s*-?\s*(.*)$")
RE_VAR = re.compile(r"@([A-Za-z_][A-Za-z0-9_]*)")
RE_LITTERAL = re.compile(r"'((?:[^']|'')+)'")
PREFIXES_VAR_QGIS = (
    "atlas_", "layout_", "map_", "project_", "layer", "qgis_", "user_", "symbol_",
    "geometry_", "feature", "canvas_", "grid_", "item_", "legend_", "parent",
    "value", "row_number", "element_", "cluster_", "scale_value", "zoom_level",
    "frame_", "snapping_", "form_", "current_", "notification_", "algorithm_",
    "model_", "fullextent_", "mesh_", "plot_", "chart_", "id", "scale", "plugin",
)
EXT_IMAGES = (".svg", ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif")
DOSSIERS_POSTE = ("downloads", "téléchargements", "desktop", "bureau", "appdata",
                  "/temp/", "\\temp\\", "documents and settings")
ATTRS_REF_COUCHE = {"id", "layerid", "layerId", "vectorLayer", "coverageLayer",
                    "joinLayerId", "layer", "referencedLayer", "referencingLayer",
                    "sourceLayerId", "linkedLayer"}


def charger(chemin):
    """Retourne (racine XML, nom du .qgs, contenu du zip ou None)."""
    parser = ET.XMLParser(huge_tree=True, remove_blank_text=False)
    if str(chemin).lower().endswith(".qgz"):
        with zipfile.ZipFile(chemin) as z:
            nom = next(n for n in z.namelist() if n.lower().endswith(".qgs"))
            return ET.fromstring(z.read(nom), parser), nom
    return ET.parse(str(chemin), parser).getroot(), PurePosixPath(str(chemin)).name


def options_map(elem):
    """Lit un <Option type="Map"> (enfant direct) en dict {nom: valeur}."""
    res = {}
    if elem is None:
        return res
    for o in elem.iter("Option"):
        if o.get("name") and o.get("value") is not None:
            res[o.get("name")] = o.get("value")
    for p in elem.iter("property"):  # ancien format
        if p.get("key"):
            res[p.get("key")] = p.get("value")
    return res


def chemin_source(ds):
    """Partie fichier d'une source OGR/GDAL (avant le '|')."""
    return ds.split("|")[0].strip()


def est_absolu(p):
    return bool(re.match(r"^[A-Za-z]:[\\/]", p)) or p.startswith("/") or p.startswith("\\\\")


def classer_source(provider, ds):
    """Retourne (catégorie, détail) pour une source de données."""
    dsl = ds.lower()
    if provider == "postgres":
        if "password=" in dsl:
            return "base de données", "MOT DE PASSE EN CLAIR"
        if "service=" in dsl:
            return "base de données", "service pg"
        if "authcfg=" in dsl:
            return "base de données", "authentification QGIS"
        return "base de données", "identifiants non stockés"
    if provider in ("wms", "wfs", "arcgisfeatureserver", "arcgismapserver", "vectortile", "xyz"):
        return "flux web", ""
    if provider == "memory":
        return "temporaire", "couche en mémoire (perdue à la fermeture)"
    if provider == "virtual":
        return "couche virtuelle", ""
    p = chemin_source(ds)
    if not p:
        return "inconnue", ""
    if any(d in p.lower() for d in DOSSIERS_POSTE):
        return "fichier", "dossier personnel d'un poste"
    if est_absolu(p):
        return "fichier", "chemin absolu"
    return "fichier", "chemin relatif"


def nom_fichier(p):
    return PureWindowsPath(p).name if "\\" in p else PurePosixPath(p).name


class Projet:
    def __init__(self, chemin):
        self.chemin = str(chemin)
        self.racine, self.nom_qgs = charger(chemin)
        r = self.racine
        self.couches = {}          # id -> dict
        for ml in r.find("projectlayers") if r.find("projectlayers") is not None else []:
            self.couches[ml.findtext("id")] = self._lire_couche(ml)
        self.par_nom = defaultdict(list)
        for i, c in self.couches.items():
            self.par_nom[c["nom"]].append(i)
        self.groupes = {}          # id couche -> chemin de groupes
        self.ordre_arbre = []      # [(chemin groupe, id)]
        self._lire_arbre(r.find("layer-tree-group"), [])
        self.variables = self._lire_variables()
        self.themes = self._lire_themes()
        self.mises_en_page = [self._lire_mise_en_page(l) for l in r.iter("Layout")]
        self.dependances = []      # (contexte, type, cible)
        self.defauts = []          # dict(code, gravite, objet, detail, action)
        self._analyser()

    # ------------------------------------------------------------------ lecture
    def _lire_couche(self, ml):
        cp = options_map(ml.find("customproperties"))
        styles = []
        msm = ml.find("map-layer-style-manager")
        courant = msm.get("current") if msm is not None else ""
        if msm is not None:
            styles = [s.get("name") for s in msm.findall("map-layer-style")]
        joins = [j.get("joinLayerId") for j in ml.iter("join")]
        prov = ml.findtext("provider") or ""
        ds = ml.findtext("datasource") or ""
        return {
            "id": ml.findtext("id"), "nom": ml.findtext("layername") or "",
            "type": ml.get("type"), "geometrie": ml.get("geometry") or "",
            "fournisseur": prov, "source": ds,
            "epes_nom": cp.get("epes_nom", ""), "style_courant": courant,
            "styles": styles, "jointures": joins, "elem": ml,
        }

    def _lire_arbre(self, g, chemin):
        if g is None:
            return
        for e in g:
            if e.tag == "layer-tree-group":
                self._lire_arbre(e, chemin + [e.get("name")])
            elif e.tag == "layer-tree-layer":
                self.groupes[e.get("id")] = " › ".join(chemin)
                self.ordre_arbre.append((" › ".join(chemin), e.get("id"), e.get("checked")))

    def _lire_variables(self):
        v = self.racine.find("properties/Variables")
        if v is None:
            return {}
        noms = [x.text for x in v.findall("variableNames/value")]
        vals = [x.text for x in v.findall("variableValues/value")]
        return dict(zip(noms, vals))

    def _lire_themes(self):
        res = []
        for t in self.racine.iter("visibility-preset"):
            couches = [{"id": l.get("id"), "visible": l.get("visible") == "1",
                        "style": l.get("style")} for l in t.findall("layer")]
            legendes = {c.get("id"): [n.get("id") for n in c.findall("checked-legend-node")]
                        for c in t.findall("checked-legend-nodes")}
            res.append({"nom": t.get("name"), "couches": couches,
                        "legendes_cochees": legendes, "elem": t})
        return res

    def _lire_mise_en_page(self, l):
        pages = []
        for p in l.find("PageCollection").iter("LayoutItem") if l.find("PageCollection") is not None else []:
            w, h = (float(x) for x in p.get("size").split(",")[:2])
            pages.append((w, h))
        atlas = l.find("Atlas")
        items = []
        for it in l.findall("LayoutItem"):
            pos = it.get("position", "0,0").split(",")
            taille = it.get("size", "0,0").split(",")
            items.append({
                "type": TYPES_ITEMS.get(it.get("type"), it.get("type")),
                "id": it.get("id") or "", "uuid": it.get("uuid"),
                "x": float(pos[0]), "y": float(pos[1]),
                "l": float(taille[0]), "h": float(taille[1]),
                "theme": it.get("followPresetName") if it.get("followPreset") == "true" else "",
                "verrou": it.get("keepLayerSet") == "true",
                "couches_verrou": [x.get("layerid") for x in it.findall("LayerSet/Layer")],
                "elem": it,
            })
        tables = []
        for mf in l.findall("LayoutMultiFrame"):
            if mf.get("type") in ("65649", "65650", "65652", "65648"):
                cadres = [c for c in mf.findall("childFrame")]
                tables.append({"type": TYPES_ITEMS.get(mf.get("type")), "uuid": mf.get("uuid"),
                               "couche": mf.get("vectorLayer", ""),
                               "nom_couche": mf.get("vectorLayerName", ""), "elem": mf,
                               "nb_cadres": len(cadres)})
        return {
            "nom": l.get("name"), "pages": pages, "items": items, "tables": tables,
            "atlas": atlas is not None and atlas.get("enabled") == "1",
            "atlas_couche": atlas.get("coverageLayer", "") if atlas is not None else "",
            "elem": l,
        }

    # ---------------------------------------------------------------- analyse
    def defaut(self, code, gravite, objet, detail, action):
        self.defauts.append({"code": code, "gravite": gravite, "objet": objet,
                             "detail": detail, "action": action})

    def _contexte(self, e):
        """Objet du projet qui porte l'élément e (couche, mise en page, thème)."""
        while e is not None:
            if e.tag == "maplayer":
                return "Couche « %s »" % (e.findtext("layername") or "")
            if e.tag == "Layout":
                return "Mise en page « %s »" % e.get("name")
            if e.tag == "visibility-preset":
                return "Thème « %s »" % e.get("name")
            e = e.getparent()
        return "Projet"

    def _couche_proprio(self, e):
        while e is not None:
            if e.tag == "maplayer":
                return e.findtext("id")
            e = e.getparent()
        return None

    def _analyser(self):
        ids = set(self.couches)
        noms = {c["nom"] for c in self.couches.values()}
        utilisees = defaultdict(set)   # id -> usages
        rx_loc = re.compile(r"with_variable\(\s*'(\w+)'")
        locales = {n for e in self.racine.iter() if isinstance(e.tag, str)
                   for v in e.attrib.values() if "with_variable" in v for n in rx_loc.findall(v)}
        self.variables_autres = defaultdict(set)   # variables de couche / mise en page
        for cp in self.racine.iter("customproperties"):
            o = cp.find("Option")
            noms_v = []
            if o is not None:
                for x in o.findall("Option"):
                    if x.get("name") == "variableNames":
                        noms_v = [y.get("value") for y in x.findall("Option")] or [x.get("value")]
            for n in noms_v:
                if n:
                    self.variables_autres[n].add(self._contexte(cp))
        var_utilisees = defaultdict(set)
        id_en_dur = defaultdict(set)
        rx_ids = re.compile("|".join(re.escape(i) for i in sorted(ids, key=len, reverse=True))) if ids else None

        a_parcourir = []
        for bloc in ("projectlayers", "Layouts"):
            b = self.racine.find(bloc)
            if b is not None:
                a_parcourir.append(b)
        for e in (x for b in a_parcourir for x in b.iter()):
            if not isinstance(e.tag, str) or e.tag in ("datasource",):
                continue
            proprio = self._couche_proprio(e)
            valeurs = list(e.attrib.items())
            if e.text and e.text.strip() and e.tag not in ("id", "item"):
                valeurs.append(("#texte", e.text))
            for k, v in valeurs:
                if not v or len(v) < 2:
                    continue
                # variables @...
                if "@" in v and k not in ("source", "datasource"):
                    for m in RE_VAR.finditer(v):
                        nom = m.group(1)
                        if not nom.startswith(PREFIXES_VAR_QGIS) and nom not in locales and nom != "null":
                            var_utilisees[nom].add(self._contexte(e))
                # identifiants de couche
                if rx_ids is not None and k not in ("source",):
                    for m in rx_ids.finditer(v):
                        cible = m.group(0)
                        if cible == proprio:
                            continue
                        if v == cible:
                            if k in ATTRS_REF_COUCHE or k in ("value", "#texte"):
                                utilisees[cible].add(self._contexte(e))
                        else:
                            ctx = self._contexte(e)
                            # chemins de source et fichiers auxiliaires : ignorer
                            if k in ("name", "source", "url") or v.endswith((".shp", ".gpkg")):
                                continue
                            id_en_dur[cible].add(ctx)
                            utilisees[cible].add(ctx)
                # noms de couches cités dans une expression
                if "'" in v and ("(" in v or k in ("value", "expression")):
                    for m in RE_LITTERAL.finditer(v):
                        lit = m.group(1).replace("''", "'")
                        if lit in noms:
                            for i in self.par_nom[lit]:
                                utilisees[i].add(self._contexte(e))
                            self.dependances.append((self._contexte(e), "nom de couche", lit))
                # images externes
                if k in ("value", "file", "svgFile", "imageFile", "#texte", "shapeSVGFile", "name", "pictureFile") \
                        and v.lower().endswith(EXT_IMAGES) and not v.startswith("base64:"):
                    if est_absolu(v) or v.startswith((".", "..")):
                        self.dependances.append((self._contexte(e), "image externe", v))

        # usages structurels : thèmes, mises en page, jointures
        for t in self.themes:
            for c in t["couches"]:
                if c["visible"]:
                    utilisees[c["id"]].add("Thème « %s »" % t["nom"])
        for c in self.couches.values():
            for j in c["jointures"]:
                utilisees[j].add("Jointure de « %s »" % c["nom"])
        self.utilisees = utilisees
        self.var_utilisees = var_utilisees

        # ---- défauts : couches
        sources = defaultdict(list)
        for i, c in self.couches.items():
            sources[(c["fournisseur"], chemin_source(c["source"]).lower())].append(c["nom"])
            groupe = self.groupes.get(i, "")
            c["gabarit"] = groupe.startswith("(")
            cat, det = classer_source(c["fournisseur"], c["source"])
            c["categorie_source"], c["detail_source"] = cat, det
            if det == "MOT DE PASSE EN CLAIR":
                self.defaut("SEC-01", "bloquant", "Couche « %s »" % c["nom"],
                            "Connexion PostgreSQL avec mot de passe stocké dans le projet",
                            "Passer par un service pg_service.conf ou une authentification QGIS ; faire changer le mot de passe")
            elif det == "dossier personnel d'un poste":
                self.defaut("SRC-02", "important", "Couche « %s »" % c["nom"],
                            "Source dans un dossier personnel : %s" % nom_fichier(chemin_source(c["source"])),
                            "Intégrer la donnée à l'extracteur ou au dossier de mission")
            elif det == "chemin absolu":
                self.defaut("SRC-01", "à vérifier", "Couche « %s »" % c["nom"],
                            "Source en chemin absolu : %s" % nom_fichier(chemin_source(c["source"])),
                            "Vérifier que la donnée relève de la mission (chemin relatif) ou d'une ressource commune")
            elif cat == "temporaire" and c["gabarit"]:
                self.defaut("COU-04", "info", "Couche « %s »" % c["nom"],
                            "Couche de gabarit en mémoire (groupe %s)" % self.groupes.get(i, ""),
                            "À conserver dans la bibliothèque de gabarits (pas une donnée de mission)")
            elif cat == "temporaire":
                self.defaut("SRC-03", "important", "Couche « %s »" % c["nom"],
                            "Couche temporaire en mémoire", "Enregistrer la couche ou la produire par calcul")
            if re.search(r"\b(copier|copie|copy)\b", c["nom"], re.I):
                self.defaut("COU-01", "important", "Couche « %s »" % c["nom"],
                            "Copie d'une couche (souvent pour un atlas ou une variante de style)",
                            "Remplacer par un style nommé sur la couche d'origine")
            if not c["epes_nom"]:
                self.defaut("NOM-01", "info", "Couche « %s »" % c["nom"],
                            "Pas de clé epes_nom", "Attribuer un nom stable lors de l'intégration")
            if i in id_en_dur:
                self.defaut("EXP-01", "important", "Couche « %s »" % c["nom"],
                            "Identifiant de couche écrit en dur dans : " + " ; ".join(sorted(id_en_dur[i])),
                            "Remplacer par une variable @lyr_… (le nom de la couche)")
        for (prov, src), lst in sources.items():
            if len(lst) > 1 and src and prov not in ("wms", "xyz", "memory", "virtual"):
                self.defaut("COU-03", "à vérifier", "Source « %s »" % nom_fichier(src),
                            "Même source chargée %d fois : %s" % (len(lst), ", ".join(sorted(lst))),
                            "Normal si variantes de style voulues ; sinon fusionner")
        for nom, lst in self.par_nom.items():
            if len(lst) > 1:
                self.defaut("NOM-02", "important", "Couche « %s »" % nom,
                            "%d couches portent ce nom" % len(lst),
                            "Rendre les noms uniques (les expressions et tables les retrouvent par nom)")

        # ---- défauts : variables
        for nom, ctx in sorted(self.var_utilisees.items()):
            if nom not in self.variables and nom not in self.variables_autres:
                self.defaut("VAR-01", "à vérifier", "Variable @%s" % nom,
                            "Utilisée mais non définie dans le projet (%s)" % " ; ".join(sorted(ctx)[:3]),
                            "Définir au niveau projet, ou confirmer qu'il s'agit d'une variable globale")
        for nom in self.variables:
            if nom not in self.var_utilisees and not nom.startswith("lyr_") and not nom.startswith("epes_"):
                self.defaut("VAR-02", "info", "Variable @%s" % nom,
                            "Définie mais non utilisée", "Supprimer si inutile")

        # ---- défauts : thèmes et mises en page
        noms_themes = {t["nom"] for t in self.themes}
        for t in self.themes:
            if not RE_CODE.match(t["nom"] or ""):
                self.defaut("NOM-03", "info", "Thème « %s »" % t["nom"],
                            "Nom sans numéro de carte du catalogue", "Renommer « N° - Intitulé » ou supprimer")
            for c in t["couches"]:
                if c["id"] not in ids:
                    self.defaut("THE-01", "important", "Thème « %s »" % t["nom"],
                                "Référence une couche absente (%s)" % c["id"], "Nettoyer le thème")
        for m in self.mises_en_page:
            obj = "Mise en page « %s »" % m["nom"]
            if not RE_CODE.match(m["nom"] or "") and not m["nom"].startswith("00 -"):
                self.defaut("NOM-03", "info", obj, "Nom sans numéro de carte du catalogue",
                            "Renommer « N° - Intitulé », « 00 - … » pour un gabarit, ou supprimer")
            W = max((p[0] for p in m["pages"]), default=0)
            H = sum(p[1] for p in m["pages"]) + 10 * max(len(m["pages"]) - 1, 0)
            for it in m["items"]:
                if it["type"] == "page":
                    continue
                if it["x"] + it["l"] <= 0 or it["y"] + it["h"] <= 0 or it["x"] >= W or it["y"] >= H:
                    txt = it["elem"].get("labelText") or it["id"] or it["type"]
                    if len(txt) > 80:
                        self.defaut("MEP-08", "info", obj, "Note hors page : « %s… »" % txt[:50].replace("\n", " "),
                                    "Note d'utilisation, à conserver")
                        continue
                    self.defaut("MEP-01", "à arbitrer", obj,
                                "Élément hors page (%s « %s »)" % (it["type"], txt[:40]),
                                "Supprimer s'il s'agit d'un reste ou d'un contenu propre à une mission")
                if it["type"] == "carte":
                    if it["theme"] and it["theme"] not in noms_themes:
                        self.defaut("MEP-02", "bloquant", obj,
                                    "La carte « %s » suit un thème inexistant : %s" % (it["id"], it["theme"]),
                                    "Corriger le thème suivi")
                    pilote = "dataDefinedMapLayers" in ET.tostring(it["elem"].find("LayoutObject"), encoding=str) \
                        if it["elem"].find("LayoutObject") is not None else False
                    if not it["theme"] and not it["verrou"] and not pilote and "NE PAS UTILISER" not in it["id"].upper():
                        self.defaut("MEP-03", "important", obj,
                                    "La carte « %s » ne suit pas de thème ni de couches verrouillées : son contenu dépend du canevas" % (it["id"] or it["uuid"]),
                                    "Lui associer un thème")
                    for cid in it["couches_verrou"]:
                        if cid not in ids:
                            self.defaut("MEP-04", "important", obj,
                                        "Carte « %s » : couche verrouillée absente" % it["id"], "Nettoyer")
                if it["type"] == "légende":
                    for n in it["elem"].iter("layer-tree-layer"):
                        if n.get("id") not in ids:
                            self.defaut("MEP-05", "important", obj,
                                        "Légende : entrée « %s » sans couche" % n.get("name"), "Retirer l'entrée")
            for tb in m["tables"]:
                if tb["type"] == "table attributaire":
                    if tb["couche"] not in ids:
                        self.defaut("MEP-06", "bloquant", obj,
                                    "Table liée à une couche absente (« %s »)" % tb["nom_couche"],
                                    "Relier la table par nom (script relier_tables_mise_en_page.py)")
                    else:
                        utilisees[tb["couche"]].add(obj)
            if m["atlas"]:
                if m["atlas_couche"] not in ids:
                    self.defaut("MEP-07", "bloquant", obj, "Atlas sur une couche absente", "Corriger la couche de couverture")
                else:
                    utilisees[m["atlas_couche"]].add(obj)
        for i, c in self.couches.items():
            if not utilisees.get(i) and c["gabarit"]:
                continue
            if not utilisees.get(i) and c["fournisseur"] in ("wms", "xyz", "arcgismapserver", "vectortile"):
                self.defaut("COU-02", "info", "Couche « %s »" % c["nom"],
                            "Fond de plan disponible, utilisé par aucune carte", "Garder si utile à la saisie")
            elif not utilisees.get(i):
                self.defaut("COU-02", "à arbitrer", "Couche « %s »" % c["nom"],
                            "Utilisée par aucun thème, aucune mise en page, aucune expression",
                            "Supprimer du modèle ou rattacher à une carte")
        vus = set()
        for d in self.dependances:
            if d[1] == "image externe" and (d[0], d[2]) not in vus:
                vus.add((d[0], d[2]))
                self.defaut("IMG-01", "important", d[0], "Image externe : %s" % nom_fichier(d[2]),
                            "Intégrer l'image au projet (SVG encapsulé) ou à une bibliothèque commune")

    # --------------------------------------------------------------- synthèse
    def code_carte(self, nom):
        m = RE_CODE.match(nom or "")
        return m.group(1) if m else None

    def cartes(self):
        """Regroupe thèmes et mises en page par numéro de carte."""
        res = defaultdict(lambda: {"themes": [], "mises_en_page": []})
        for t in self.themes:
            c = self.code_carte(t["nom"])
            if c:
                res[c]["themes"].append(t["nom"])
        for m in self.mises_en_page:
            c = self.code_carte(m["nom"])
            if c:
                res[c]["mises_en_page"].append(m["nom"])
        return dict(res)
