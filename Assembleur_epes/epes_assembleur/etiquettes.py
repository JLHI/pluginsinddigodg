# -*- coding: utf-8 -*-
"""Étiquettes limitées aux entités situées dans les aires d'étude (règle EPES pour toutes les couches,
sauf les départements et les gabarits « Template - »).

Chaque réglage d'étiquettes reçoit la propriété « Afficher l'étiquette » :
    if(coalesce(@epes_etiquettes_aires, 0) = 1, overlay_intersects(@lyr_aires, cache:=true), true)
(combinée par AND avec une condition existante). La variable de projet @epes_etiquettes_aires vaut 1 quand
les aires d'étude sont dessinées : tant qu'elle vaut 0, toutes les étiquettes restent affichées.
Même règle que le script du modèle (6-CODE/outils/historique/maj_modele_v010.py).
"""
from qgis.core import (
    QgsExpressionContextUtils, QgsPalLayerSettings, QgsProperty, QgsRuleBasedLabeling, QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,
)

EXPR = "if(coalesce(@epes_etiquettes_aires, 0) = 1, overlay_intersects(@lyr_aires, cache:=true), true)"
MARQUE = "@epes_etiquettes_aires"
VARIABLE = "epes_etiquettes_aires"


def _regler(s):
    """Ajoute la condition au réglage s (QgsPalLayerSettings). Retourne True si modifié."""
    props = s.dataDefinedProperties()
    prop = props.property(QgsPalLayerSettings.Show)
    ancien = None
    if prop and prop.isActive():
        if MARQUE in (prop.expressionString() or ""):
            return False
        if prop.propertyType() == QgsProperty.ExpressionBasedProperty:
            ancien = prop.expressionString()
        elif prop.propertyType() == QgsProperty.FieldBasedProperty:
            ancien = '"%s"' % prop.field()
        elif prop.propertyType() == QgsProperty.StaticProperty:
            ancien = "true" if prop.staticValue() in (True, 1, "true", "1") else "false"
    expr = EXPR if not ancien or ancien == "true" else "(%s) AND (%s)" % (ancien, EXPR)
    props.setProperty(QgsPalLayerSettings.Show, QgsProperty.fromExpression(expr))
    s.setDataDefinedProperties(props)
    return True


def _regler_couche(lyr):
    lab = lyr.labeling()
    if lab is None:
        return 0
    lab = lab.clone()
    n = 0
    if isinstance(lab, QgsVectorLayerSimpleLabeling):
        s = lab.settings()
        if _regler(s):
            lab.setSettings(s)
            n += 1
    elif isinstance(lab, QgsRuleBasedLabeling):
        for r in lab.rootRule().descendants():
            s = r.settings()
            if s is not None and _regler(s):
                r.setSettings(s)
                n += 1
    if n:
        lyr.setLabeling(lab)
    return n


def appliquer_regle(projet, exclues=(), prefixes_exclus=("Template - ",)):
    """Ajoute la condition à toutes les couches concernées (styles nommés compris). Idempotent.
    Retourne le nombre de couches modifiées."""
    total = 0
    for lyr in projet.mapLayers().values():
        if not isinstance(lyr, QgsVectorLayer) or lyr.name() in exclues or lyr.name().startswith(tuple(prefixes_exclus)):
            continue
        sm = lyr.styleManager()
        courant = sm.currentStyle()
        n = _regler_couche(lyr)
        for nom in sm.styles():
            if nom == courant:
                continue
            sm.setCurrentStyle(nom)
            n += _regler_couche(lyr)
        if sm.currentStyle() != courant:
            sm.setCurrentStyle(courant)
        total += 1 if n else 0
    return total


def activer(projet, couche_aires, cfg=None):
    """Active la limitation si des aires d'étude sont dessinées (variable à 1), sinon la laisse inactive.
    Retourne (active, message)."""
    cfg = cfg or {}
    n = appliquer_regle(projet, cfg.get("couches_exclues", ()), cfg.get("prefixes_exclus", ("Template - ",)))
    actif = couche_aires is not None and couche_aires.featureCount() > 0
    QgsExpressionContextUtils.setProjectVariable(projet, VARIABLE, "1" if actif else "0")
    for lyr in projet.mapLayers().values():
        lyr.triggerRepaint()
    suffixe = " (règle ajoutée à %d couche(s))" % n if n else ""
    if actif:
        return True, "Étiquettes limitées aux entités situées dans les aires d'étude, sauf départements%s." % suffixe
    return False, ("Aires d'étude non dessinées : toutes les étiquettes restent affichées ; lancer « Recalculer avec les aires d'étude » (onglet Mettre à jour) "
                   "après la saisie%s." % suffixe)
