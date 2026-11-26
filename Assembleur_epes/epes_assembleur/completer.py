# -*- coding: utf-8 -*-
"""« Compléter le projet » : ajoute au projet de mission ouvert les couches du modèle dont la donnée est
maintenant présente dans le dossier de mission (ex. MNT téléchargé après la création), sans recréer le projet.

Pour chaque couche ajoutée : style et variantes du modèle, groupe et position dans l'arbre, jointures, champs
calculés, thèmes des cartes, légendes et tableaux des mises en page (références « absente_<clé> » laissées à la
création), puis les calculs qui en dépendent (relief, points haut et bas, courbes de niveau…).
Rien n'est retiré ni écrasé : les couches déjà présentes, les mises en page retouchées et les fichiers de la
mission sont conservés.
"""
import os

from qgis.core import (
    QgsExpressionContextUtils, QgsLayerTreeGroup, QgsLayerTreeLayer, QgsMapThemeCollection, QgsPrintLayout,
    QgsReadWriteContext, QgsVectorLayerJoinInfo,
)
from qgis.PyQt.QtXml import QDomDocument

from .assembleur import Assembleur
from . import cartes as cm


def selection_projet(projet, dossier_composants):
    """Cartes retenues pour ce modèle à la création (variable @epes_cartes, plugin 0.5.20 et suivants) et groupe
    de tête du modèle si le projet en mêle plusieurs. (None, None) pour un projet antérieur : modèle entier."""
    sc = QgsExpressionContextUtils.projectScope(projet)
    modeles = [m for m in str(sc.variable("epes_modeles") or "").split(",") if m]
    nom = os.path.basename(os.path.normpath(dossier_composants))
    codes = None
    for part in str(sc.variable("epes_cartes") or "").split(";"):
        m, _, cs = part.partition(":")
        if m.strip() == nom:
            codes = [c.strip() for c in cs.split(",") if c.strip()]
    return codes, (cm.libelle_modele(dossier_composants) if len(modeles) > 1 else None)


def modeles_du_projet(projet, dossier_modeles):
    """Dossiers de composants des modèles du projet : le premier (@epes_modele), puis les autres (@epes_modeles)."""
    sc = QgsExpressionContextUtils.projectScope(projet)
    noms = [str(sc.variable("epes_modele") or "")] + [m for m in str(sc.variable("epes_modeles") or "").split(",") if m]
    res = []
    for n in noms:
        d = os.path.join(dossier_modeles, n)
        if n and d not in res and os.path.exists(os.path.join(d, "couches.json")):
            res.append(d)
    return res


class Completeur(Assembleur):

    def __init__(self, projet, dossier_composants, racine, zip_couche, tampon_km, journal=None):
        codes, groupe = selection_projet(projet, dossier_composants)
        super().__init__(projet, dossier_composants, racine, zip_couche, tampon_km, {}, journal,
                         cartes=codes, groupe=groupe, suffixe=cm.libelle_modele(dossier_composants), principal=False)
        # projet mêlant plusieurs modèles : couches du modèle cherchées dans son groupe de tête
        racine_arbre = projet.layerTreeRoot()
        self.depart = next((g for g in racine_arbre.children() if isinstance(g, QgsLayerTreeGroup)
                            and g.name() == groupe), None) if groupe else None
        pool = ([n.layer() for n in self.depart.findLayers() if n.layer() is not None] if self.depart is not None
                else list(projet.mapLayers().values()))
        noms = {}
        for l in pool:
            noms.setdefault(l.name(), []).append(l)
        for c in self.couches:
            lyr = next((l for l in pool if l.customProperty("epes_cle") == c["cle"]), None)
            if lyr is None and len(noms.get(c["nom"], [])) == 1:
                lyr = noms[c["nom"]][0]
            if lyr is not None:
                self.objets[c["cle"]] = lyr
                self.ids[c["cle"]] = lyr.id()
        self.deja = set(self.objets)
        # le réseau routier n'est recalculé que si une couche qui en dépend est ajoutée
        eti = QgsExpressionContextUtils.projectScope(projet).variable("epes_routes_eti")
        if eti:
            self.routes_eti = eti

    # ------------------------------------------------------------------ déroulé
    def executer(self):
        toutes = self.couches
        self.couches = [c for c in toutes if c["cle"] not in self.deja and c["cle"] != "zip"
                        and not c["origine"].startswith("entrée")]
        if not self.couches:
            self.r.info("Toutes les couches du modèle sont déjà dans le projet.")
            return self.r
        self.creer_couches()
        nouvelles = [c for c in self.couches if c["cle"] in self.objets]
        if not nouvelles:
            self.r.info("Aucune couche à ajouter : les données manquantes sont toujours absentes du dossier de mission.")
            return self.r
        cles = {c["cle"] for c in nouvelles}
        # légendes construites depuis les données et champs calculés : seulement pour les couches ajoutées
        # (les couches déjà présentes, éventuellement retouchées à la main, ne sont pas modifiées)
        for k in ("categories_depuis_donnees", "champs_calcules"):
            if k in self.cfg_calculs:
                self.cfg_calculs[k] = {x: v for x, v in self.cfg_calculs[k].items() if x in cles}
        self.styles()
        self.appliquer_calculs()
        self._jointures(toutes, cles)
        self.champs_calcules()
        self._inserer_arbre({c["cle"] for c in nouvelles})
        self._completer_themes({c["cle"] for c in nouvelles})
        n = self._rebrancher_mises_en_page({c["cle"] for c in nouvelles})
        self.limiter_etiquettes()
        self.controler_champs()
        if self.calc:
            QgsExpressionContextUtils.setProjectVariable(self.p, "epes_emprise_calculs", self.calc[4])
            QgsExpressionContextUtils.setProjectVariable(self.p, "epes_emprise_provisoire", "1" if self.calc[5] else "0")
        self.r.info("Couches ajoutées (%d) : %s" % (len(nouvelles), ", ".join(c["nom"] for c in nouvelles)))
        self.r.info("Mises en page rebranchées : %d" % n)
        self.p.setDirty(True)
        return self.r

    # ------------------------------------------------------------------ étapes propres à la complétion
    def _jointures(self, toutes, nouvelles):
        """Jointures dont la couche cible ou la couche jointe vient d'être ajoutée (sans doublon)."""
        for c in toutes:
            lyr = self.objets.get(c["cle"])
            if lyr is None or not hasattr(lyr, "vectorJoins"):
                continue
            for j in c.get("jointures", []):
                if c["cle"] not in nouvelles and j["joinLayerId"] not in nouvelles:
                    continue
                cible = self.objets.get(j["joinLayerId"])
                if cible is None or any(x.joinLayerId() == cible.id() for x in lyr.vectorJoins()):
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
                if lyr.addJoin(info):
                    self.r.info("Jointure ajoutée : %s ← %s" % (lyr.name(), cible.name()))

    def _inserer_arbre(self, nouvelles):
        """Chaque couche ajoutée est placée dans son groupe du modèle (créé au besoin), à sa position parmi
        les couches et groupes déjà présents."""
        def present(noeud, groupe):
            if noeud["type"] == "groupe":
                return groupe.findGroup(noeud["nom"]) is not None
            lyr = self.objets.get(noeud["cle"])
            return lyr is not None and groupe.findLayer(lyr.id()) is not None

        def parcourir(noeuds, groupe):
            for k, n in enumerate(noeuds):
                if n["type"] == "groupe":
                    sous = [x for x in n["enfants"]]
                    if not self._contient(sous, nouvelles) and groupe.findGroup(n["nom"]) is None:
                        continue
                    g = None
                    for e in groupe.children():
                        if isinstance(e, QgsLayerTreeGroup) and e.name() == n["nom"]:
                            g = e
                            break
                    if g is None:
                        pos = sum(1 for x in noeuds[:k] if present(x, groupe))
                        g = groupe.insertGroup(pos, n["nom"])
                        g.setItemVisibilityChecked(n["coche"])
                        g.setExpanded(n["deplie"])
                    parcourir(n["enfants"], g)
                elif n["cle"] in nouvelles:
                    lyr = self.objets[n["cle"]]
                    pos = sum(1 for x in noeuds[:k] if present(x, groupe))
                    noeud = groupe.insertLayer(pos, lyr)
                    noeud.setItemVisibilityChecked(n["coche"])
                    noeud.setExpanded(n["deplie"])
        depart = self.depart
        if depart is None and self.groupe:
            depart = self.p.layerTreeRoot().addGroup(self.groupe)
            self.depart = depart
        parcourir(self.arbre, depart if depart is not None else self.p.layerTreeRoot())
        # couche du modèle hors arbre (cas improbable) : à la racine
        for cle in nouvelles:
            if self.p.layerTreeRoot().findLayer(self.objets[cle].id()) is None:
                self.p.layerTreeRoot().addLayer(self.objets[cle])

    def _contient(self, noeuds, cles):
        for n in noeuds:
            if n["type"] == "groupe":
                if self._contient(n["enfants"], cles):
                    return True
            elif n["cle"] in cles:
                return True
        return False

    def _completer_themes(self, nouvelles):
        """Ajoute aux thèmes existants les couches ajoutées, avec la visibilité et le style du modèle."""
        chemin = os.path.join(self.dc, "themes.xml")
        if not os.path.exists(chemin):
            return
        d = self.doc(chemin)
        modele = QgsMapThemeCollection(self.p)
        modele.readXml(d)
        coll = self.p.mapThemeCollection()
        ids = {self.objets[c].id() for c in nouvelles}
        n = 0
        for nom0 in modele.mapThemes():
            # thème renommé à la création si son nom était déjà pris par un autre modèle du projet
            nom = "%s [%s]" % (nom0, self.suffixe) if coll.hasMapTheme("%s [%s]" % (nom0, self.suffixe)) else nom0
            if not coll.hasMapTheme(nom):
                continue
            ajouts = [r for r in modele.mapThemeState(nom0).layerRecords() if r.layer() and r.layer().id() in ids]
            if not ajouts:
                continue
            etat = coll.mapThemeState(nom)
            for r in ajouts:
                etat.addLayerRecord(r)
            coll.update(nom, etat)
            n += 1
        if n:
            self.r.info("Thèmes complétés : %d" % n)

    def _rebrancher_mises_en_page(self, nouvelles):
        """Légendes, tableaux et expressions des mises en page : « absente_<clé> » → identifiant de la couche."""
        rempl = {"absente_" + c: self.objets[c].id() for c in nouvelles}
        gest = self.p.layoutManager()
        n = 0
        for lay in list(gest.printLayouts()):
            d = QDomDocument()
            ctx = QgsReadWriteContext()
            ctx.setPathResolver(self.p.pathResolver())
            d.appendChild(lay.writeXml(d, ctx))
            xml = d.toString()
            if not any(k in xml for k in rempl):
                continue
            for k, v in rempl.items():
                xml = xml.replace('"%s"' % k, '"%s"' % v).replace("'%s'" % k, "'%s'" % v)
            d2 = QDomDocument()
            d2.setContent(xml)
            neuve = QgsPrintLayout(self.p)
            neuve.readXml(d2.documentElement(), d2, ctx)
            gest.removeLayout(lay)
            gest.addLayout(neuve)
            n += 1
        return n


def completer_projet(projet=None, journal=None):
    """Point d'entrée du bouton. Retourne (ok, lignes du rapport)."""
    from qgis.core import QgsProject
    from .mise_a_jour import _contexte
    p = projet or QgsProject.instance()
    c = _contexte(p)
    if isinstance(c, str):
        return False, [c]
    dc, cfg, conf, racine, couches = c
    zipl = couches.get("zip") or next((l for l in p.mapLayers().values()
                                        if l.source() == QgsExpressionContextUtils.projectScope(p).variable("epes_zip_source")), None)
    if zipl is None:
        return False, ["Couche ZIP introuvable dans le projet."]
    try:
        tampon = float(str(QgsExpressionContextUtils.projectScope(p).variable("epes_tampon_km") or "20").replace(",", "."))
    except ValueError:
        tampon = 20.0
    from .modeles_source import dossier_modeles
    modeles = modeles_du_projet(p, dossier_modeles()) or [dc]
    lignes = []
    for d in modeles:       # projet mêlant plusieurs modèles (choix des cartes) : chacun est complété
        r = Completeur(p, d, racine, zipl, tampon, journal).executer()
        texte = "\n".join(x for x in r.texte().splitlines() if not x.startswith("Couches chargées :"))
        if len(modeles) > 1:
            lignes.append("— %s" % cm.libelle_modele(d))
        lignes += texte.replace("Rapport de génération EPES\n==========================", "Complétion du projet EPES\n=========================").splitlines()
    lignes.append("Pensez à enregistrer le projet.")
    return True, lignes
