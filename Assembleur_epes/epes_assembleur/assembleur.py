# -*- coding: utf-8 -*-
"""
Assemblage d'un projet QGIS de mission à partir des composants d'un modèle EPES.

Indépendant de l'interface : utilisable depuis le plugin ou la console Python.
Ne modifie jamais les données ni les composants ; ne supprime rien dans la mission.
"""
import json
import os
import re
import shutil

from qgis.PyQt.QtXml import QDomDocument
from qgis.PyQt.QtCore import QVariant
from qgis.core import (
    QgsFields,
    QgsField,
    QgsFeature, QgsVectorFileWriter, QgsWkbTypes,
    Qgis, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsExpressionContextUtils,
    QgsFeatureRequest, QgsGeometry, QgsLayerTreeGroup, QgsLayoutItemMap, QgsMapThemeCollection, QgsPrintLayout,
    QgsProject,
    QgsRasterLayer, QgsReadWriteContext, QgsVectorLayer, QgsVectorLayerJoinInfo,
)

from . import calculs as ca
from . import reseau as rs
from . import patrimoine as pa
from . import statistiques as st

RX_JETON = re.compile(r"\{\{lyr:([^}]+)\}\}")
FOURNISSEURS_RASTER_WEB = ("wms", "xyz", "arcgismapserver", "wcs")


def lire_json(dossier, nom):
    with open(os.path.join(dossier, nom), encoding="utf-8") as f:
        return json.load(f)


class Rapport:
    def __init__(self, journal=None):
        self.lignes = []
        self.chargees, self.absentes, self.invalides, self.alertes = [], [], [], []
        self.journal = journal or (lambda m: None)

    def info(self, m):
        self.lignes.append(m)
        self.journal(m)

    def texte(self):
        out = ["Rapport de génération EPES", "=" * 26, ""] + self.lignes + [""]
        out.append("Couches chargées : %d" % len(self.chargees))
        if self.absentes:
            out += ["", "Couches NON chargées (donnée absente) : %d" % len(self.absentes)]
            libelles = {"extracteur": "À extraire (extracteur EPES)", "consultant": "Saisie du consultant",
                        "windpro": "Export WindPRO", "manuel": "Donnée à fournir ou à calculer (hors extracteur)"}
            par_origine = {}
            for nom, det, ori in self.absentes:
                par_origine.setdefault(ori.split(":")[0], []).append((nom, det))
            for ori, lst in sorted(par_origine.items()):
                out.append("  %s :" % libelles.get(ori, ori))
                out += ["    - %s : %s" % x for x in lst]
        if self.invalides:
            out += ["", "Couches NON chargées (source invalide) : %d" % len(self.invalides)]
            out += ["  - %s : %s" % a for a in self.invalides]
        if self.alertes:
            out += ["", "Points à vérifier :"] + ["  - " + a for a in self.alertes]
        return "\n".join(out)


class Assembleur:
    """
    dossier_composants : dossier produit par epes_decoupe.py
    racine             : racine de la mission (dossier qui contient 4-DATA VECTEUR, 7-PROJETS WINDPRO…)
    zip_couche         : couche polygone de la ZIP (entrée de l'outil)
    tampon_km          : périmètre autour de la ZIP, saisi librement
    cartes             : codes des cartes à créer (None : toutes les cartes du modèle) — choix des cartes, 0.5.20
    groupe             : groupe de tête qui reçoit l'arbre du modèle (projet mêlant plusieurs modèles)
    suffixe            : ajouté aux thèmes et mises en page dont le nom existe déjà dans le projet (ex. « EIE PV »)
    principal          : premier modèle du projet : variables du projet, gabarits hors cartes (GALET)
    controler          : contrôle de couverture des cartes (fait une fois, après le dernier modèle)
    """

    def __init__(self, projet, dossier_composants, racine, zip_couche, tampon_km,
                 valeurs_mission=None, journal=None, recalculer=False, cartes=None, groupe=None, suffixe=None,
                 principal=True, controler=True):
        self.recalculer = recalculer      # mode test : refaire les couches calculées existantes
        self.p = projet
        self.dc = dossier_composants
        self.racine = racine
        self.zip_src = zip_couche.source()
        self.zip_prov = zip_couche.providerType()
        self.zip_crs = zip_couche.crs()
        self.zip_geom = self._union(zip_couche)
        self.tampon_km = tampon_km
        self.valeurs = valeurs_mission or {}
        self.r = Rapport(journal)
        self.couches = lire_json(self.dc, "couches.json")
        self.arbre = lire_json(self.dc, "arbre.json")
        self.conf = lire_json(self.dc, "projet.json")
        chemin_c = os.path.join(self.dc, "calculs.json")
        self.cfg_calculs = {}
        if os.path.exists(chemin_c):
            with open(chemin_c, encoding="utf-8") as f:
                self.cfg_calculs = json.load(f)
        self.cles_calculees = {self.cfg_calculs[k]["cle"]: k for k in ("points_haut_bas", "courbes", "stats_aires")
                               if k in self.cfg_calculs}
        if "noeuds" in self.cfg_calculs.get("reseau", {}):
            self.cles_calculees[self.cfg_calculs["reseau"]["noeuds"]["cle"]] = "noeuds"
        if "etiquettes" in self.cfg_calculs.get("reseau", {}):
            self.cles_calculees[self.cfg_calculs["reseau"]["etiquettes"]["cle"]] = "etiquettes"
        self.res_reseau = None
        self.routes_eti = None
        self.calc = None
        chemin_e = os.path.join(self.dc, "extraction.json")
        self.alternatives = {}
        self.champs_attendus = {}
        if os.path.exists(chemin_e):
            with open(chemin_e, encoding="utf-8") as f:
                _e = json.load(f)
                self.alternatives = _e.get("sources_alternatives", {})
                self.champs_attendus = _e.get("champs_attendus", {})
        chemin_d = os.path.join(self.dc, "derivations.json")
        self.derivations = {}
        if os.path.exists(chemin_d):
            with open(chemin_d, encoding="utf-8") as f:
                self.derivations = {d["cle"]: d for d in json.load(f).get("derivations", [])}
        self.ids = {}       # cle -> id de la couche créée
        self.objets = {}    # cle -> couche
        # choix des cartes : couches, arbre, thèmes et mises en page limités aux cartes retenues
        self.groupe, self.suffixe, self.principal, self.controler = groupe, suffixe, principal, controler
        self.renommes = {}  # thème du modèle -> nom donné dans le projet (nom déjà pris)
        self.selection = None
        if cartes is not None:
            from . import cartes as cm
            self.selection = cm.plan(self.dc, cartes)
            self.couches = [c for c in self.couches if c["cle"] in self.selection["couches"]]
            self.arbre = cm.arbre_elague(self.arbre, self.selection["groupes_exclus"], self.selection["couches"])
            self.meps_cartes = {m for c in cm.cartes(self.dc) for m in c["mises_en_page"]}

    # ------------------------------------------------------------------ outils
    @staticmethod
    def _union(couche):
        geoms = [f.geometry() for f in couche.getFeatures() if f.hasGeometry()]
        return QgsGeometry.unaryUnion(geoms) if geoms else QgsGeometry()

    def jetons(self, texte):
        # une couche absente reçoit un identifiant inexistant : QGIS ignore la référence
        return RX_JETON.sub(lambda m: self.ids.get(m.group(1), "absente_" + m.group(1)), texte)

    def doc(self, chemin):
        with open(chemin, encoding="utf-8") as f:
            t = self.jetons(f.read())
        d = QDomDocument()
        ok = d.setContent(t)
        if isinstance(ok, tuple):
            ok = ok[0]
        return d if ok else None

    # ------------------------------------------------------------ étapes
    def executer(self):
        self.fichiers_initiaux()
        self.creer_couches()
        self.styles()
        self.appliquer_calculs()
        self.jointures()
        self.champs_calcules()
        self.construire_arbre()
        self.themes()
        self.variables()
        self.limiter_etiquettes()
        self.controler_champs()
        self.mises_en_page()
        if self.controler:
            self.controle_couverture()
        self.enregistrer_empreinte()
        return self.r

    def enregistrer_empreinte(self, empreinte=None):
        """Empreinte du modèle au moment de la création, gardée dans le projet : « Mettre à jour depuis le modèle »
        y retrouve ce que le modèle a changé depuis (le reste du projet n'est jamais touché)."""
        from . import empreintes as em
        e = empreinte if empreinte is not None else em.empreinte(self.dc)
        self.p.writeEntry("epes", "/empreintes/" + os.path.basename(os.path.normpath(self.dc)), json.dumps(e))

    def fichiers_initiaux(self):
        for f in self.conf.get("fichiers_initiaux", []):
            src = os.path.join(self.dc, f["modele"])
            dst = os.path.join(self.racine, f["cible"])
            if os.path.exists(dst):
                self.r.info("Fichier de travail déjà présent, conservé : %s" % f["cible"])
            elif os.path.exists(src):
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst)
                self.r.info("Fichier de travail créé : %s" % f["cible"])
            else:
                self.r.alertes.append("Modèle de fichier introuvable : %s" % f["modele"])

    def _deriver(self, d):
        """Crée le fichier dérivé (ex. centroïdes) s'il n'existe pas. Ne modifie jamais la source."""
        vers = os.path.normpath(os.path.join(self.racine, d["vers"]))
        if os.path.exists(vers) and not self.recalculer:
            return vers
        fich, sep, suite = d["depuis"].partition("|")
        src_path = os.path.normpath(os.path.join(self.racine, fich))
        if not os.path.exists(src_path):
            return None
        src = QgsVectorLayer(src_path + (sep + suite if sep else ""), "source", "ogr")
        if not src.isValid():
            return None
        if d["type"] == "centroides":
            pts = QgsVectorLayer("Point?crs=%s" % src.crs().authid(), "derive", "memory")
            pts.dataProvider().addAttributes(src.fields())
            pts.updateFields()
            feats = []
            for f in src.getFeatures():
                if not f.hasGeometry():
                    continue
                g = QgsFeature(pts.fields())
                g.setAttributes(f.attributes())
                g.setGeometry(f.geometry().centroid())
                feats.append(g)
        elif d["type"] == "tampon":
            # tampon de d["distance_m"] autour des entités, fusionné (une entité) ; limité aux entités situées à
            # moins de ZIP + périmètre + distance (au-delà, le tampon ne peut pas toucher l'emprise d'étude)
            dist = float(d.get("distance_m", 500))
            z = QgsGeometry(self.zip_geom)
            if self.zip_crs != src.crs():
                z.transform(QgsCoordinateTransform(self.zip_crs, src.crs(), self.p))
            rect = z.boundingBox()
            rect.grow(self.tampon_km * 1000.0 + dist)
            parts = [f.geometry().buffer(dist, 8) for f in src.getFeatures(QgsFeatureRequest().setFilterRect(rect))
                     if f.hasGeometry()]
            pts = QgsVectorLayer("MultiPolygon?crs=%s&field=distance_m:double" % src.crs().authid(), "derive", "memory")
            feats = []
            if parts:
                g = QgsGeometry.unaryUnion(parts)
                g.convertToMultiType()
                f = QgsFeature(pts.fields())
                f.setAttributes([dist])
                f.setGeometry(g)
                feats.append(f)
        else:
            self.r.alertes.append("Dérivation inconnue : %s" % d["type"])
            return None
        pts.dataProvider().addFeatures(feats)
        opts = QgsVectorFileWriter.SaveVectorOptions()
        opts.driverName = "GPKG"
        opts.layerName = os.path.splitext(os.path.basename(vers))[0]
        if os.path.exists(vers):
            opts.actionOnExistingFile = QgsVectorFileWriter.CreateOrOverwriteLayer
        os.makedirs(os.path.dirname(vers), exist_ok=True)
        res = QgsVectorFileWriter.writeAsVectorFormatV3(pts, vers, self.p.transformContext(), opts)
        if res[0] != QgsVectorFileWriter.NoError:
            self.r.alertes.append("Dérivation %s impossible : %s" % (d["vers"], res[1]))
            return None
        self.r.info("Couche dérivée créée : %s (%d entités, %s)" % (d["vers"], len(feats), d.get("note", d["type"])))
        return vers

    def _chemin_mission(self, c):
        src = c.get("source_racine")
        if not src:
            return c["source_modele"], True
        fich, sep, suite = src.partition("|")
        chemin = os.path.normpath(os.path.join(self.racine, fich))
        return chemin + (sep + suite if sep else ""), os.path.exists(chemin)

    def _ajouter(self, c, src, prov):
        nom = c["nom"]
        lyr = QgsRasterLayer(src, nom, prov) if c["type"] == "raster" else QgsVectorLayer(src, nom, prov)
        if not lyr.isValid() and "|layername=" in src and c["type"] != "raster":
            # le fichier existe mais la couche interne porte un autre nom (ex. nom donné par l'extracteur)
            autre = QgsVectorLayer(src.split("|")[0], nom, prov)
            if autre.isValid():
                lyr = autre
                self.r.alertes.append("%s : couche interne attendue absente, première couche du fichier utilisée" % nom)
        if not lyr.isValid():
            self.r.invalides.append((nom, src.split("|")[0]))
            return None
        self.p.addMapLayer(lyr, False)
        self.ids[c["cle"]] = lyr.id()
        self.objets[c["cle"]] = lyr
        self.r.chargees.append(nom)
        return lyr

    def creer_couches(self):
        differees = []
        for c in self.couches:
            cle, nom, prov = c["cle"], c["nom"], c["fournisseur"]
            if c["origine"].startswith("entrée"):
                src, prov, existe = self.zip_src, self.zip_prov, True
            elif c.get("hors_mission"):
                self.r.absentes.append((nom, "source hors du dossier de mission (à intégrer)", c["origine"]))
                continue
            else:
                src, existe = self._chemin_mission(c)
                pc = self.cfg_calculs.get("patrimoine_communes", {})
                if pc and cle == pc.get("cle"):
                    vers = self._patrimoine(pc)
                    if vers:
                        self._ajouter(c, vers + "|layername=patrimoine_communes", "ogr")
                        continue
                for alt in self.alternatives.get(cle, []):   # source à privilégier (ex. table Postgres)
                    chemin_alt = os.path.normpath(os.path.join(self.racine, alt.split("|")[0]))
                    if os.path.exists(chemin_alt):
                        src, existe = chemin_alt + (("|" + alt.split("|", 1)[1]) if "|" in alt else ""), True
                        break
                if not existe and cle in self.cles_calculees:
                    differees.append(c)        # calculée après le chargement du relief et des aires
                    continue
                if not existe and cle in self.derivations:
                    derive = self._deriver(self.derivations[cle])
                    if derive:
                        src, existe = derive, True
                if not existe:
                    self.r.absentes.append((nom, src.split("|")[0].replace(self.racine, "…"), c["origine"]))
                    continue
            self._ajouter(c, src, prov)
        if differees:
            self.calculer(differees)
        self.r.info("Couches chargées : %d / %d" % (len(self.objets), len(self.couches)))

    def _patrimoine(self, pc):
        """Table des labels des communes (référence internet + Atlas des patrimoines). None si impossible."""
        vers = os.path.normpath(os.path.join(self.racine, pc["vers"]))
        if os.path.exists(vers) and not self.recalculer:
            self.r.info("Labels des communes : fichier existant conservé (%s)" % pc["vers"])
            return vers
        m = lambda x: os.path.normpath(os.path.join(self.racine, x.split("|")[0])) + (("|" + x.split("|", 1)[1]) if "|" in x else "")
        try:
            n, nl = pa.calculer(m(pc["communes"]), {k: m(v) for k, v in pc.get("atlas", {}).items()},
                                os.path.join(self.dc, pc["reference"]),
                                os.path.join(self.dc, pc["complements"]) if pc.get("complements") else None,
                                vers, pc.get("seuil_m2", 1000), self.p, self.r.info)
        except Exception as e:
            self.r.alertes.append("Labels des communes non calculés : %s" % e)
            return None
        self.r.info("Labels des communes calculés : %d communes, dont %d avec au moins un label (%s)" % (n, nl, pc["vers"]))
        return vers

    def _stats(self, cfg, vers):
        e = self.cfg_calculs.get("emprise", {})
        aires = self.objets.get(e.get("cle_aires", ""))
        if aires is None:
            return None
        A = st.aires_l93(aires, e.get("champ", "ae"), self.p)
        if not A:
            return None
        L = st.calculer(A, zvi=self.objets.get((cfg.get("zvi") or {}).get("cle", "")),
                        mh=self.objets.get((cfg.get("mh") or {}).get("cle", "")),
                        sites=self.objets.get((cfg.get("sites") or {}).get("cle", "")), cfg=cfg, projet=self.p)
        st.ecrire(L, vers, "AEPE", self.p)
        return st.resume(L)

    # ------------------------------------------------------------ calculs
    def _emprise(self):
        e = self.cfg_calculs.get("emprise", {})
        aires = self.objets.get(e.get("cle_aires", ""))
        return ca.emprise_etude(self.p, aires, self.zip_geom, self.zip_crs, self.tampon_km,
                                e.get("champ", "ae"), e.get("valeur", "AEPE"))

    def _extremes(self):
        if self.calc is not None:
            return self.calc
        rel = self.objets.get(self.cfg_calculs.get("relief", {}).get("cle", ""))
        if rel is None:
            self.calc = False
            return False
        geom, lib, prov = self._emprise()
        if geom is None:
            self.calc = False
            return False
        try:
            terre = self.objets.get(self.cfg_calculs.get("relief", {}).get("masque_terre", ""))
            vmin, vmax, pmin, pmax = ca.extremes_raster(rel.source(), ca.sur_terre(geom, terre, self.p))
            self.calc = (vmin, vmax, pmin, pmax, lib, prov)
            self.r.info("Relief sur %s%s : %d à %d m" % (lib, " (provisoire)" if prov else "", round(vmin), round(vmax)))
            if prov:
                self.r.alertes.append("Calculs du relief sur une emprise PROVISOIRE (%s) : l'AEPE n'est pas "
                                      "encore dessinée. Après saisie : EPES › Mettre à jour le projet ouvert › Recalculer avec les aires d'étude." % lib)
        except Exception as e:
            self.r.alertes.append("Calcul du relief impossible : %s" % e)
            self.calc = False
        return self.calc

    def calculer(self, differees):
        rel = self.objets.get(self.cfg_calculs.get("relief", {}).get("cle", ""))
        for c in differees:
            quoi = self.cles_calculees[c["cle"]]
            cfg = self.cfg_calculs["reseau"][quoi] if quoi in ("noeuds", "etiquettes") else self.cfg_calculs[quoi]
            vers = os.path.normpath(os.path.join(self.racine, cfg["vers"]))
            if quoi == "etiquettes":
                if os.path.exists(vers) and not self.recalculer:
                    self.r.alertes.append("%s : fichier calculé existant conservé (%s)" % (c["nom"], cfg["vers"]))
                elif not self.calcul_reseau(dest_etiquettes=vers):
                    self.r.absentes.append((c["nom"], "calcul impossible (routes absentes)", "calcul"))
                    continue
                self._ajouter(c, vers, "ogr")
                continue
            if quoi == "noeuds":
                if os.path.exists(vers) and not self.recalculer:
                    self.r.alertes.append("%s : fichier calculé existant conservé (%s)" % (c["nom"], cfg["vers"]))
                elif not self.calcul_reseau(vers):
                    self.r.absentes.append((c["nom"], "calcul impossible (routes, chefs-lieux ou communes absents)", "calcul"))
                    continue
                self._ajouter(c, vers, "ogr")
                continue
            if quoi == "stats_aires":
                try:
                    if os.path.exists(vers) and not self.recalculer:
                        self.r.alertes.append("%s : fichier calculé existant conservé (%s)" % (c["nom"], cfg["vers"]))
                    else:
                        res = self._stats(cfg, vers)
                        if res is None:
                            # table vide mais présente : les tableaux des mises en page y sont branchés et
                            # le bouton « Mettre à jour les statistiques » la remplira une fois les aires dessinées
                            st.ecrire([], vers, "AEPE", self.p)
                            self.r.alertes.append("%s : aires d'étude non dessinées, table vide créée ; à calculer après "
                                                  "saisie (EPES › Mettre à jour les statistiques par aire d'étude)" % c["nom"])
                        else:
                            self.r.info("Statistiques par aire d'étude calculées : %s" % res)
                    self._ajouter(c, vers, "ogr")
                except Exception as e:
                    self.r.alertes.append("%s : calcul en échec (%s)" % (c["nom"], e))
                continue
            if rel is None and not os.path.exists(vers):
                self.r.absentes.append((c["nom"], "calcul impossible : relief (MNT) absent", "calcul"))
                continue
            try:
                if os.path.exists(vers) and not self.recalculer:
                    self.r.alertes.append("%s : fichier calculé existant conservé (%s)" % (c["nom"], cfg["vers"]))
                elif quoi == "courbes":
                    n = ca.courbes_de_niveau(rel.source(), vers, cfg.get("intervalle", 20), self.p)
                    self.r.info("Courbes de niveau calculées : %d (équidistance %s m)" % (n, cfg.get("intervalle", 20)))
                elif quoi == "points_haut_bas":
                    x = self._extremes()
                    if not x:
                        self.r.absentes.append((c["nom"], "calcul impossible (emprise ou relief)", "calcul"))
                        continue
                    ca.ecrire_points_haut_bas(vers, x[0], x[1], x[2], x[3], self.p)
                    self.r.info("Points haut et bas calculés sur %s" % x[4])
                self._ajouter(c, vers, "ogr")
            except Exception as e:
                self.r.alertes.append("%s : calcul en échec (%s)" % (c["nom"], e))

    def calcul_reseau(self, dest_noeuds=None, dest_etiquettes=None):
        """Carrefours, tronçons à étiqueter et villes / trajets (carte Parcourir)."""
        cfg = self.cfg_calculs.get("reseau")
        if not cfg:
            return False
        routes = self.objets.get(cfg.get("routes", ""))
        if routes is None:
            return False
        geom, lib, prov = self._emprise()
        z = QgsGeometry(self.zip_geom)
        z.transform(QgsCoordinateTransform(self.zip_crs, QgsCoordinateReferenceSystem("EPSG:2154"), self.p))
        n = cfg.get("noeuds", {})
        if self.res_reseau is None:            # un seul calcul du réseau pour toutes les sorties
            try:
                self.res_reseau = rs.calcul_complet(routes, self.objets.get(n.get("chefs_lieux", "")),
                                                    self.objets.get(n.get("communes", "")), geom, z, self.racine, cfg,
                                                    self.p, self.r.info)
            except Exception as e:
                self.r.alertes.append("Analyse du réseau routier en échec : %s" % e)
                self.res_reseau = False
        if not self.res_reseau:
            return False
        eti, villes, troncons = self.res_reseau
        self.routes_eti = "|" + "|".join(eti) + "|"
        try:
            if dest_noeuds:
                rs.ecrire_noeuds(dest_noeuds, villes, self.p)
                self.r.info("Villes-carrefours et temps d'accès à la ZIP calculés sur %s%s" % (lib, " (provisoire)" if prov else ""))
                if not villes:
                    self.r.alertes.append("Aucun carrefour entre routes numérotées dans l'emprise d'étude (villes-carrefours vides).")
            if dest_etiquettes:
                rs.ecrire_etiquettes(dest_etiquettes, troncons, self.p)
        except Exception as e:
            self.r.alertes.append("Écriture des résultats du réseau routier en échec : %s" % e)
            return False
        return True

    def appliquer_calculs(self):
        """Après les styles : bornes du relief et libellés des points haut et bas."""
        rel = self.objets.get(self.cfg_calculs.get("relief", {}).get("cle", ""))
        if rel is not None:
            # MNT sans « pas de donnée » déclaré (ex. -99999 en mer) : masqué à l'affichage, fichier inchangé
            n = sum(1 for l in self.objets.values() if isinstance(l, QgsRasterLayer) and l.source() == rel.source()
                    and ca.masquer_nodata_couche(l))
            if n:
                self.r.info("MNT : valeurs « pas de donnée » non déclarées (mer…) masquées à l'affichage (%d couche(s))" % n)
        x = self._extremes() if rel is not None else False
        if x and ca.appliquer_bornes_relief(rel, x[0], x[1]):
            self.r.info("Analyse thématique du relief recalée : %d à %d m" % (round(x[0]), round(x[1])))
        phb = self.objets.get(self.cfg_calculs.get("points_haut_bas", {}).get("cle", ""))
        if phb is not None:
            ca.etiqueter_points_haut_bas(phb)
        # étiquettes de routes : champ virtuel ETI (1 = segment porteur de l'étiquette du tronçon)
        cfg = self.cfg_calculs.get("reseau", {})
        if cfg and self.routes_eti is None:
            self.calcul_reseau(None)
        if self.routes_eti is not None:
            for cle in cfg.get("couches_etiquettes", []):
                lyr = self.objets.get(cle)
                if lyr is not None:
                    self._champ_virtuel(lyr, "ETI", "if(strpos(@epes_routes_eti, '|' || \"cleabs\" || '|') > 0, 1, 0)",
                                        QVariant.Int)
        # catégories construites à partir des données (ex. liste des GR / GRP dans la légende)
        for cle, c in self.cfg_calculs.get("categories_depuis_donnees", {}).items():
            lyr = self.objets.get(cle)
            if lyr is not None:
                n = ca.categories_depuis_donnees(lyr, c.get("champ"))
                if n:
                    self.r.info("%s : %d élément(s) listés en légende" % (lyr.name(), n))

    def _importer(self, lyr, fichier):
        d = self.doc(os.path.join(self.dc, fichier))
        if d is None:
            return False, "XML illisible"
        res = lyr.importNamedStyle(d)
        return (res[0], res[1]) if isinstance(res, tuple) else (bool(res), "")

    def styles(self):
        for c in self.couches:
            lyr = self.objets.get(c["cle"])
            if lyr is None:
                continue
            sm = lyr.styleManager()
            for nom_var, fich in c.get("variantes", {}).items():
                ok, err = self._importer(lyr, fich)
                if ok:
                    sm.addStyleFromLayer(nom_var)
                else:
                    self.r.alertes.append("Variante « %s » de %s : %s" % (nom_var, c["nom"], err))
            ok, err = self._importer(lyr, c["style"])
            if not ok:
                self.r.alertes.append("Style de %s : %s" % (c["nom"], err))
            courant = sm.currentStyle()
            voulu = c.get("style_courant") or courant
            if courant != voulu and voulu not in sm.styles():
                sm.renameStyle(courant, voulu)
            lyr.setName(c["nom"])
            lyr.setCustomProperty("epes_cle", c["cle"])
            lyr.triggerRepaint()

    def jointures(self):
        for c in self.couches:
            lyr = self.objets.get(c["cle"])
            if lyr is None or not c.get("jointures"):
                continue
            for j in c["jointures"]:
                cible = self.objets.get(j["joinLayerId"])
                if cible is None:
                    self.r.alertes.append("Jointure de %s non créée : couche jointe absente" % c["nom"])
                    continue
                info = QgsVectorLayerJoinInfo()
                info.setJoinLayer(cible)
                info.setJoinFieldName(j["joinFieldName"])
                info.setTargetFieldName(j["targetFieldName"])
                info.setUsingMemoryCache(j.get("memoryCache") == "1")
                if j.get("hasCustomPrefix") == "1":
                    info.setPrefix(j.get("customPrefix", ""))
                if j.get("champs") is not None:
                    info.setJoinFieldNamesSubset(j["champs"])
                if not lyr.addJoin(info):
                    self.r.alertes.append("Jointure de %s sur %s refusée" % (c["nom"], cible.name()))

    def controler_champs(self):
        """Champs dont dépend le style (ex. « zonage » des zones nécessitant l'avis du gestionnaire)."""
        for cle, champs in self.champs_attendus.items():
            lyr = self.objets.get(cle)
            if lyr is None or not hasattr(lyr, "fields"):
                continue
            manquants = [c for c in champs if lyr.fields().lookupField(c) < 0]
            if manquants:
                self.r.alertes.append("%s : champ(s) %s absent(s) de la donnée, le style ne s'appliquera pas ; "
                                      "champs disponibles : %s" % (lyr.name(), ", ".join(manquants),
                                                                   ", ".join(lyr.fields().names())))

    def limiter_etiquettes(self):
        """Étiquettes limitées aux aires d'étude (règle EPES, sauf départements) si elles sont dessinées."""
        from . import etiquettes as et
        cfg = self.cfg_calculs.get("etiquettes_aires")
        if cfg is None:
            return
        aires = self.objets.get(self.cfg_calculs.get("emprise", {}).get("cle_aires", ""))
        actif, msg = et.activer(self.p, aires, cfg)
        (self.r.info if actif else self.r.alertes.append)(msg)

    def champs_calcules(self):
        """Champs virtuels déclarés dans calculs.json (ex. ae, densit_pop pour Habiter).
        Ajoutés seulement si la donnée ne contient pas déjà le champ ; aucun fichier modifié."""
        types = {"texte": QVariant.String, "reel": QVariant.Double, "entier": QVariant.Int}
        for cle, champs in self.cfg_calculs.get("champs_calcules", {}).items():
            lyr = self.objets.get(cle)
            if lyr is None:
                continue
            for ch in champs:
                if self._champ_virtuel(lyr, ch["nom"], self.jetons(ch["expression"]), types.get(ch.get("type"), QVariant.String)):
                    self.r.info("Champ calculé « %s » ajouté à %s" % (ch["nom"], lyr.name()))

    @staticmethod
    def _champ_virtuel(lyr, nom, expression, qtype):
        """Champ virtuel `nom`. Un champ réel de la donnée (ex. saisi à la main) est toujours conservé ;
        un champ virtuel apporté par le style du modèle reçoit l'expression de référence (calculs.json).
        Retourne True si le champ virtuel est en place."""
        idx = lyr.fields().lookupField(nom)
        if idx >= 0 and lyr.fields().fieldOrigin(idx) != QgsFields.OriginExpression:
            return False
        if idx >= 0:
            lyr.updateExpressionField(idx, expression)
        else:
            lyr.addExpressionField(expression, QgsField(nom, qtype))
        return True

    def construire_arbre(self):
        racine = self.p.layerTreeRoot()

        def ajouter(groupe, noeuds):
            for n in noeuds:
                if n["type"] == "groupe":
                    g = groupe.addGroup(n["nom"])
                    ajouter(g, n["enfants"])
                    g.setItemVisibilityChecked(n["coche"])
                    g.setExpanded(n["deplie"])
                else:
                    lyr = self.objets.get(n["cle"])
                    if lyr is None:
                        continue
                    noeud = groupe.addLayer(lyr)
                    noeud.setItemVisibilityChecked(n["coche"])
                    noeud.setExpanded(n["deplie"])

        parent = racine.addGroup(self.groupe) if self.groupe else racine
        ajouter(parent, self.arbre)
        # les groupes vides (toutes les données absentes) sont retirés
        def nettoyer(g):
            for e in list(g.children()):
                if isinstance(e, QgsLayerTreeGroup):
                    nettoyer(e)
                    if not e.children():
                        g.removeChildNode(e)
        nettoyer(parent)
        if self.groupe and not parent.children():
            racine.removeChildNode(parent)

    def themes(self):
        chemin = os.path.join(self.dc, "themes.xml")
        if not os.path.exists(chemin):
            return
        d = self.doc(chemin)
        coll = self.p.mapThemeCollection()
        if self.selection is None and not coll.mapThemes():
            coll.readXml(d)
            self.r.info("Thèmes créés : %d" % len(coll.mapThemes()))
            return
        # cartes choisies ou projet mêlant plusieurs modèles : thèmes retenus ajoutés un à un, renommés si besoin
        tmp = QgsMapThemeCollection(self.p)
        tmp.readXml(d)
        n = 0
        for nom in tmp.mapThemes():
            if self.selection is not None and nom not in self.selection["themes"]:
                continue
            nouveau = nom
            if coll.hasMapTheme(nom):
                nouveau = "%s [%s]" % (nom, self.suffixe or "2")
                self.renommes[nom] = nouveau
            coll.insert(nouveau, tmp.mapThemeState(nom))
            n += 1
        self.r.info("Thèmes créés : %d%s" % (n, " (dont %d renommés : nom déjà pris)" % len(self.renommes)
                                             if self.renommes else ""))

    def _departements(self):
        """Départements et régions touchés par la ZIP (si la couche départements est chargée)."""
        dep = self.objets.get("ign_departement")
        if dep is None or self.zip_geom.isEmpty():
            return None, None
        g = QgsGeometry(self.zip_geom)
        l93 = QgsCoordinateReferenceSystem("EPSG:2154")
        g.transform(QgsCoordinateTransform(self.zip_crs, l93, self.p))
        g = g.buffer(self.tampon_km * 1000.0, 24)          # ZIP + périmètre
        g.transform(QgsCoordinateTransform(l93, dep.crs(), self.p))
        champs = dep.fields().names()
        cd = next((x for x in ("insee_dep", "INSEE_DEP", "code_insee") if x in champs), None)
        cr = next((x for x in ("insee_reg", "INSEE_REG") if x in champs), None)
        if not cd:
            return None, None
        deps, regs = set(), set()
        for f in dep.getFeatures(QgsFeatureRequest().setFilterRect(g.boundingBox())):
            if f.geometry().intersects(g):
                deps.add(str(f[cd]))
                if cr:
                    regs.add(str(f[cr]))
        return ",".join(sorted(deps)), (",".join(sorted(regs)) if regs else None)

    def variables(self):
        vars_ = dict(self.conf.get("variables", {}))
        vars_.update({k: v for k, v in self.valeurs.items() if v})
        deps, regs = self._departements()
        if deps:
            vars_["departement_projet"] = deps
            self.r.info("Départements touchés par la ZIP + %s km : %s" % (self.tampon_km, deps))
        if regs:
            vars_["region_projet"] = regs
            self.r.info("Régions correspondantes : %s" % regs)
        vars_["epes_tampon_km"] = str(self.tampon_km)
        if self.routes_eti is not None:
            vars_["epes_routes_eti"] = self.routes_eti
        if self.calc:
            vars_["epes_emprise_calculs"] = self.calc[4]
            vars_["epes_emprise_provisoire"] = "1" if self.calc[5] else "0"
        vars_["epes_zip_source"] = self.zip_src
        existantes = QgsExpressionContextUtils.projectScope(self.p)
        for k, v in vars_.items():
            if not self.principal:
                # modèle ajouté : les variables du premier modèle restent ; une variable encore vide ou pointant
                # vers une couche absente (« absente_… ») est complétée
                ancien = existantes.variable(k)
                if ancien not in (None, "") and "absente_" not in str(ancien):
                    continue
                if "absente_" in str(v) and ancien not in (None, ""):
                    continue
            QgsExpressionContextUtils.setProjectVariable(self.p, k, v)
        if not self.principal:
            return
        for k in self.conf.get("variables_mission", []):
            if not vars_.get(k) and not k.startswith("epes_"):      # variables epes_ : calculées par le plugin
                self.r.alertes.append("Variable @%s à renseigner (Projet > Propriétés > Variables)" % k)

    def controle_couverture(self):
        """Signale si les cartes (calées sur l'AEPE ou sur la ZIP) débordent de la zone téléchargée (ZIP + périmètre)."""
        import math
        from qgis.core import QgsLayoutItemMap, QgsRectangle
        if self.zip_geom.isEmpty():
            return
        g = QgsGeometry(self.zip_geom)
        g.transform(QgsCoordinateTransform(self.zip_crs, QgsCoordinateReferenceSystem("EPSG:2154"), self.p))
        bbox = g.buffer(self.tampon_km * 1000.0, 64).boundingBox()
        union = None
        for lay in self.p.layoutManager().printLayouts():
            if lay.name().startswith("00 - "):          # gabarits GALET : emprise fixe, hors cartes
                continue
            for it in lay.items():
                if isinstance(it, QgsLayoutItemMap) and it.id() == "ENCART CARTO PRINCIPAL" and not it.atlasDriven():
                    it.refreshDataDefinedProperty()
                    e = QgsRectangle(it.extent())
                    if union is None:
                        union = e
                    else:
                        union.combineExtentWith(e)
        if union is None or bbox.contains(union):
            return
        d = max(bbox.xMinimum() - union.xMinimum(), union.xMaximum() - bbox.xMaximum(),
                bbox.yMinimum() - union.yMinimum(), union.yMaximum() - bbox.yMaximum(), 0)
        conseil = math.ceil(self.tampon_km + d / 1000.0)
        self.r.alertes.append("Les cartes (emprise des cartes, au format du cadre) dépassent la zone téléchargée "
                              "(ZIP + %s km) de %.1f km : les données seront coupées en bord de carte. "
                              "Périmètre conseillé : %d km." % (self.tampon_km, d / 1000.0, conseil))

    def mises_en_page(self):
        dossier = os.path.join(self.dc, "mises_en_page")
        n = 0
        for f in sorted(os.listdir(dossier)):
            if not f.endswith(".qpt"):
                continue
            rel = "mises_en_page/" + f
            if self.selection is not None and rel not in self.selection["mises_en_page"]:
                continue
            if not self.principal and rel not in getattr(self, "meps_cartes", {rel}):
                continue        # gabarits hors cartes (GALET) : déjà apportés par le premier modèle
            d = self.doc(os.path.join(dossier, f))
            if d is None:
                self.r.alertes.append("Mise en page illisible : %s" % f)
                continue
            mep = QgsPrintLayout(self.p)
            ctx = QgsReadWriteContext()
            ctx.setPathResolver(self.p.pathResolver())
            ok = mep.readLayoutXml(d.documentElement(), d, ctx)
            if not ok:
                self.r.alertes.append("Mise en page non chargée : %s" % f)
                continue
            if self.p.layoutManager().layoutByName(mep.name()) is not None:
                mep.setName("%s [%s]" % (mep.name(), self.suffixe or "2"))
            for it in mep.items():      # cartes qui suivent un thème renommé
                if isinstance(it, QgsLayoutItemMap) and it.followVisibilityPresetName() in self.renommes:
                    it.setFollowVisibilityPresetName(self.renommes[it.followVisibilityPresetName()])
            if not self.p.layoutManager().addLayout(mep):
                self.r.alertes.append("Mise en page non ajoutée (nom en double) : %s" % mep.name())
                continue
            n += 1
        self.r.info("Mises en page créées : %d" % n)
