# -*- coding: utf-8 -*-
"""
« Mettre à jour depuis le modèle » (plugin 0.5.22) : applique au projet de mission ouvert les changements faits dans
le modèle depuis la création du projet.

Principe : à la création, l'empreinte du modèle est gardée dans le projet (Assembleur.enregistrer_empreinte). Ici,
elle est comparée à l'empreinte du modèle utilisé par le plugin (publié, sinon copie interne) : seuls les éléments que le MODÈLE a changés sont
proposés (styles, noms et sources de couches, thèmes, mises en page, gabarits, variables, cartes ajoutées) ;
l'utilisateur choisit lesquels appliquer. Un élément que le modèle n'a pas changé n'est jamais touché, même s'il a
été retouché dans le projet.

Sécurité : le style remplacé est gardé comme style nommé de la couche (« avant mise à jour du … ») ; une mise en page
remplacée est gardée sous le nom « … (avant mise à jour du …) » (option, cochée par défaut) ; aucune couche ni
donnée n'est supprimée ; une couche ou une carte retirée du modèle reste dans le projet (signalé).

Projet créé avant la 0.5.22 (pas d'empreinte) : comparaison impossible ; les cartes du projet et les styles des
couches sont proposés, décochés, pour être réappliqués à la demande.
"""
import datetime
import json
import os

from qgis.core import (
    QgsExpressionContextUtils, QgsLayoutItemMap, QgsMapLayerStyle, QgsMapThemeCollection, QgsPrintLayout,
    QgsReadWriteContext,
)

from . import cartes as cm
from . import empreintes as em
from .completer import Completeur, selection_projet

VARIABLES_MISSION = {"code_mission", "nom_projet_epes", "nom_client", "departement_projet", "region_projet"}


def lire_empreinte(projet, dossier):
    txt, ok = projet.readEntry("epes", "/empreintes/" + os.path.basename(os.path.normpath(dossier)), "")
    try:
        return json.loads(txt) if ok and txt else None
    except ValueError:
        return None


class Actualiseur(Completeur):

    def __init__(self, projet, dossier_composants, racine, zip_couche, tampon_km, journal=None):
        super().__init__(projet, dossier_composants, racine, zip_couche, tampon_km, journal)
        self.volet = os.path.basename(os.path.normpath(dossier_composants))
        self.libelle = cm.libelle_modele(dossier_composants)
        self.avant = lire_empreinte(projet, dossier_composants)
        self.apres = em.empreinte(dossier_composants)
        codes, _ = selection_projet(projet, dossier_composants)
        self.codes_projet = set(codes) if codes is not None else set((self.avant or self.apres)["cartes"])
        self.date = datetime.datetime.now().strftime("%d/%m/%Y")

    # ---------------------------------------------------------------- propositions
    def propositions(self):
        """[{"id", "texte", "defaut", "applicable"}] : changements du modèle depuis la création du projet."""
        res = []
        if self.avant is None:
            for code in sorted(self.codes_projet & set(self.apres["cartes"])):
                c = self.apres["cartes"][code]
                res.append({"id": "carte:%s" % code, "defaut": False, "applicable": True,
                            "texte": "Réappliquer la carte %s (« %s ») : thème et mise en page" % (code, c["theme_nom"])})
            res.append({"id": "styles:tous", "defaut": False, "applicable": True,
                        "texte": "Réappliquer le style du modèle à toutes les couches du projet"})
            return res
        for d in em.differences(self.avant, self.apres):
            t, cle = d["type"], d["cle"]
            if t == "carte_modifiee" and cle in self.codes_projet:
                res.append({"id": "carte:%s" % cle, "defaut": True, "applicable": True, "texte": d["texte"]})
            elif t == "carte_ajoutee":
                res.append({"id": "nouvelle_carte:%s" % cle, "defaut": False, "applicable": True,
                            "texte": "%s : l'ajouter au projet" % d["texte"]})
            elif t == "couche_modifiee" and cle in self.deja:
                res.append({"id": "couche:%s" % cle, "defaut": True, "applicable": True, "texte": d["texte"]})
            elif t == "variable" and cle not in VARIABLES_MISSION:
                res.append({"id": "variable:%s" % cle, "defaut": True, "applicable": True, "texte": d["texte"]})
            elif t == "hors_cartes" and any(l.name().startswith("00 - ") for l in self.p.layoutManager().printLayouts()):
                res.append({"id": "hors_cartes", "defaut": True, "applicable": True, "texte": d["texte"]})
            elif t == "couche_ajoutee":
                res.append({"id": None, "defaut": False, "applicable": False,
                            "texte": d["texte"] + " — ajoutée par « Compléter » si elle sert aux cartes du projet "
                                                  "et que sa donnée est présente"})
            elif t in ("carte_retiree", "couche_retiree"):
                res.append({"id": None, "defaut": False, "applicable": False,
                            "texte": d["texte"] + " — conservée dans le projet"})
            elif t in ("arbre", "configuration"):
                res.append({"id": None, "defaut": False, "applicable": False,
                            "texte": d["texte"] + (" — à reporter à la main si besoin" if t == "arbre" else
                                                   " — pris en compte par les boutons de mise à jour")})
            elif t == "version":
                res.append({"id": None, "defaut": False, "applicable": False, "texte": d["texte"]})
        return res

    # ---------------------------------------------------------------- application
    def appliquer(self, ids, copie_mises_en_page=True, completer=True):
        ids = set(ids)
        if not ids:
            return ["Rien à appliquer."]
        lignes = []
        # 1. variables du modèle changées
        for i in sorted(x for x in ids if x.startswith("variable:")):
            k = i.split(":", 1)[1]
            QgsExpressionContextUtils.setProjectVariable(self.p, k, self.apres["variables"].get(k, ""))
            lignes.append("Variable @%s mise à jour" % k)
        # 2. cartes ajoutées : retenues dans le projet, puis couches ajoutées par Compléter
        nouvelles = sorted(x.split(":", 1)[1] for x in ids if x.startswith("nouvelle_carte:"))
        if nouvelles:
            self._ajouter_codes(nouvelles)
        if completer or nouvelles:
            r = Completeur(self.p, self.dc, self.racine, self._zip_couche(), self.tampon_km, None).executer()
            lignes += [x for x in r.texte().splitlines() if x.startswith(("Couches ajoutées", "Thèmes complétés",
                                                                           "Mises en page rebranchées"))]
            self.__init__(self.p, self.dc, self.racine, self._zip_couche(), self.tampon_km)   # identifiants à jour
        # 3. couches : nom, source, style
        couches = {c["cle"]: c for c in self.couches}
        if "styles:tous" in ids:
            ids |= {"couche:%s" % k for k in self.deja}
        restylees = set()
        for i in sorted(x for x in ids if x.startswith("couche:")):
            cle = i.split(":", 1)[1]
            lyr, c = self.objets.get(cle), couches.get(cle)
            if lyr is None or c is None:
                continue
            quoi = next((d["quoi"] for d in em.differences(self.avant, self.apres)
                         if d["type"] == "couche_modifiee" and d["cle"] == cle), None) if self.avant else None
            quoi = quoi or ["style", "variantes"]
            if "nom" in quoi:
                lyr.setName(c["nom"])
            if "source" in quoi:
                src, existe = self._chemin_mission(c)
                if existe:
                    lyr.setDataSource(src, c["nom"], c["fournisseur"])
                else:
                    lignes.append("%s : nouvelle source absente du dossier de mission (%s), source inchangée"
                                  % (c["nom"], src.split("|")[0]))
            if "style" in quoi or "variantes" in quoi:
                self._restyler(lyr, c)
                restylees.add(cle)
            lignes.append("Couche « %s » : %s" % (c["nom"], ", ".join(quoi)))
        if restylees:
            for k in ("categories_depuis_donnees", "champs_calcules"):
                if k in self.cfg_calculs:
                    self.cfg_calculs[k] = {x: v for x, v in self.cfg_calculs[k].items() if x in restylees}
            self.appliquer_calculs()        # bornes du relief, libellés, ETI, légendes construites (style remplacé)
            self.champs_calcules()
            self.limiter_etiquettes()
        # 4. cartes : thème et mises en page ; gabarits hors cartes
        cartes = {c["code"]: c for c in cm.cartes(self.dc)}
        a_faire = sorted(x.split(":", 1)[1] for x in ids if x.startswith(("carte:", "nouvelle_carte:")))
        for code in a_faire:
            c = cartes.get(code)
            if c is None:
                continue
            nouvelle = "nouvelle_carte:%s" % code in ids
            self._theme(c["theme"], nouvelle)
            for m in c["mises_en_page"]:
                lignes.append(self._mise_en_page(m, copie_mises_en_page, nouvelle))
            lignes.append("Carte %s : thème%s" % (code, " et mise(s) en page" if c["mises_en_page"] else ""))
        if "hors_cartes" in ids:
            meps = {m for c in cartes.values() for m in c["mises_en_page"]}
            for f in sorted(os.listdir(os.path.join(self.dc, "mises_en_page"))):
                if f.endswith(".qpt") and "mises_en_page/" + f not in meps:
                    lignes.append(self._mise_en_page("mises_en_page/" + f, copie_mises_en_page))
        # 5. empreinte : éléments appliqués à jour, éléments écartés laissés à leur état d'origine
        self.enregistrer_empreinte(self._fusion(ids))
        principal = str(QgsExpressionContextUtils.projectScope(self.p).variable("epes_modele") or "") == self.volet
        if principal and (self.avant is None or self.avant.get("version") != self.apres.get("version")):
            QgsExpressionContextUtils.setProjectVariable(self.p, "epes_modele_version", self.apres.get("version") or "")
        self.p.setDirty(True)
        return [x for x in lignes if x]

    # ---------------------------------------------------------------- outils
    def _zip_couche(self):
        from qgis.core import QgsVectorLayer
        return QgsVectorLayer(self.zip_src, "zip", self.zip_prov)

    def _ajouter_codes(self, codes):
        sc = QgsExpressionContextUtils.projectScope(self.p)
        parties, trouve = [], False
        for part in [x for x in str(sc.variable("epes_cartes") or "").split(";") if x.strip()]:
            m, _, cs = part.partition(":")
            if m.strip() == self.volet:
                cs = ",".join([x for x in cs.split(",") if x.strip()] + list(codes))
                trouve = True
            parties.append("%s : %s" % (m.strip(), cs.strip()))
        if not trouve:      # projet antérieur au choix des cartes : toutes les cartes de l'empreinte d'origine
            parties.append("%s : %s" % (self.volet, ",".join(sorted(self.codes_projet | set(codes)))))
        QgsExpressionContextUtils.setProjectVariable(self.p, "epes_cartes", "; ".join(parties))
        modeles = [x for x in str(sc.variable("epes_modeles") or "").split(",") if x]
        if self.volet not in modeles:
            QgsExpressionContextUtils.setProjectVariable(self.p, "epes_modeles", ",".join(modeles + [self.volet]))

    def _restyler(self, lyr, c):
        """Style du modèle ; le style courant est gardé comme style nommé « avant mise à jour du … »."""
        sm = lyr.styleManager()
        garde = "avant mise à jour du %s" % self.date
        if garde not in sm.styles():
            sm.addStyle(garde, sm.style(sm.currentStyle()))
        courant = sm.currentStyle()
        for nom_var, fich in (c.get("variantes") or {}).items():
            if nom_var in sm.styles() and nom_var != courant:
                sm.removeStyle(nom_var)
            ok, err = self._importer(lyr, fich)
            if ok and nom_var != courant:
                sm.addStyleFromLayer(nom_var)
        self._importer(lyr, c["style"])
        lyr.setName(c["nom"])
        lyr.setCustomProperty("epes_cle", c["cle"])     # le style importé remplace les propriétés de la couche
        lyr.triggerRepaint()

    def _nom_projet(self, nom, existe, nouvelle=False):
        """Nom dans le projet : celui du modèle, ou suffixé du nom du modèle (projet mêlant plusieurs modèles ;
        carte ajoutée dont le nom est déjà pris)."""
        suffixe = "%s [%s]" % (nom, self.suffixe)
        return suffixe if existe(suffixe) or (nouvelle and existe(nom)) else nom

    def _theme(self, nom, nouvelle=False):
        tmp = QgsMapThemeCollection(self.p)
        tmp.readXml(self.doc(os.path.join(self.dc, "themes.xml")))
        if not tmp.hasMapTheme(nom):
            return
        coll = self.p.mapThemeCollection()
        cible = self._nom_projet(nom, coll.hasMapTheme, nouvelle)
        if coll.hasMapTheme(cible):
            coll.update(cible, tmp.mapThemeState(nom))
        else:
            coll.insert(cible, tmp.mapThemeState(nom))

    def _mise_en_page(self, rel, copie, nouvelle=False):
        d = self.doc(os.path.join(self.dc, rel))
        if d is None:
            return "Mise en page illisible : %s" % rel
        neuve = QgsPrintLayout(self.p)
        ctx = QgsReadWriteContext()
        ctx.setPathResolver(self.p.pathResolver())
        if not neuve.readLayoutXml(d.documentElement(), d, ctx):
            return "Mise en page non chargée : %s" % rel
        gest = self.p.layoutManager()
        nom = self._nom_projet(neuve.name(), lambda n: gest.layoutByName(n) is not None, nouvelle)
        ancienne = gest.layoutByName(nom)
        if ancienne is not None:
            if copie:
                garde = "%s (avant mise à jour du %s)" % (nom, self.date)
                k = 2
                while gest.layoutByName(garde) is not None:
                    garde = "%s (avant mise à jour du %s, %d)" % (nom, self.date, k)
                    k += 1
                ancienne.setName(garde)
            else:
                gest.removeLayout(ancienne)
        neuve.setName(nom)
        coll = self.p.mapThemeCollection()
        for it in neuve.items():        # thème suffixé dans un projet mêlant plusieurs modèles
            if isinstance(it, QgsLayoutItemMap) and it.followVisibilityPreset():
                t = it.followVisibilityPresetName()
                if not coll.hasMapTheme(t) and coll.hasMapTheme("%s [%s]" % (t, self.suffixe)):
                    it.setFollowVisibilityPresetName("%s [%s]" % (t, self.suffixe))
        gest.addLayout(neuve)
        if ancienne is None:
            return "Mise en page « %s » ajoutée" % nom
        return "Mise en page « %s » remplacée%s" % (nom, " (ancienne gardée)" if copie else "")

    def _fusion(self, ids):
        """Empreinte à garder : nouvelle valeur pour les éléments appliqués, ancienne pour les autres."""
        if self.avant is None:
            return self.apres
        e = json.loads(json.dumps(self.avant))
        for i in ids:
            t, _, k = i.partition(":")
            if t in ("carte", "nouvelle_carte") and k in self.apres["cartes"]:
                e["cartes"][k] = self.apres["cartes"][k]
            elif t == "couche" and k in self.apres["couches"]:
                e["couches"][k] = self.apres["couches"][k]
            elif t == "variable":
                e["variables"][k] = self.apres["variables"].get(k)
            elif t == "hors_cartes":
                e["hors_cartes"] = self.apres["hors_cartes"]
        # éléments seulement signalés (ajouts, retraits, arbre, configuration, version) : pris comme connus
        for k in ("arbre", "configuration", "version"):
            e[k] = self.apres.get(k)
        for k in set(self.apres["couches"]) - set(e["couches"]):
            e["couches"][k] = self.apres["couches"][k]
        for k in set(e["couches"]) - set(self.apres["couches"]):
            del e["couches"][k]
        for k in set(e["cartes"]) - set(self.apres["cartes"]):
            del e["cartes"][k]
        return e


def analyser(projet=None):
    """Pour chaque modèle du projet : (dossier, libellé, propositions, empreinte connue ?). Ou message d'erreur."""
    from qgis.core import QgsProject
    from .mise_a_jour import _contexte
    from .modeles_source import dossier_modeles
    from .completer import modeles_du_projet
    p = projet or QgsProject.instance()
    c = _contexte(p)
    if isinstance(c, str):
        return None, c
    dc, cfg, conf, racine, couches = c
    sc = QgsExpressionContextUtils.projectScope(p)
    zipl = couches.get("zip") or next((l for l in p.mapLayers().values() if l.source() == sc.variable("epes_zip_source")), None)
    if zipl is None:
        return None, "Couche ZIP introuvable dans le projet."
    try:
        tampon = float(str(sc.variable("epes_tampon_km") or "20").replace(",", "."))
    except ValueError:
        tampon = 20.0
    res = []
    for d in modeles_du_projet(p, dossier_modeles()) or [dc]:
        a = Actualiseur(p, d, racine, zipl, tampon)
        res.append({"dossier": d, "libelle": a.libelle, "propositions": a.propositions(),
                    "empreinte_connue": a.avant is not None, "version_projet": (a.avant or {}).get("version"),
                    "version_modele": a.apres.get("version"), "actualiseur": a})
    return res, None
