"""Calcule etiquettes_routes.gpkg pour la mission du modèle et produit l'élément <maplayer> de la couche
« Étiquettes de routes » (style tiré des étiquettes de « Routes principales »)."""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from qgis.core import *
from qgis.PyQt.QtXml import QDomDocument
app = QgsApplication([], False); app.initQgis()
QgsNetworkAccessManager.instance().setTimeout(1000)
sys.path.insert(0, sys.argv[1])
from epes_assembleur import reseau as rs
modele, sortie_xml = sys.argv[2], sys.argv[3]
p = QgsProject.instance(); p.read(modele)
racine = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(p.absoluteFilePath()))))
rp = [l for l in p.mapLayers().values() if l.name() == "Routes principales"][0]
res = rs.reseau_retenu(rp, None); carr = rs.carrefours(res, 4)
tr = rs.troncons_etiquetes(res, carr, 1000, 5000)
dest = os.path.join(racine, "4-DATA VECTEUR/Milieu_humain/etiquettes_routes.gpkg")
rs.ecrire_etiquettes(dest, tr, p)
print("tronçons", len(tr), "affichés", sum(t["afficher"] for t in tr), "->", dest)
lyr = QgsVectorLayer(dest, "Étiquettes de routes", "ogr")
assert lyr.isValid()
lyr.setRenderer(QgsSingleSymbolRenderer(QgsLineSymbol.createSimple({"line_style": "no", "line_width": "0"})))
base = rp.labeling().clone()
racine_r = QgsRuleBasedLabeling.Rule(None)
parent = QgsRuleBasedLabeling.Rule(None, 0, 0, '"afficher" = 1', "Étiquettes affichées")
racine_r.appendChild(parent)
for r in base.rootRule().descendants():
    s = r.settings()
    if not s or "importance" not in r.filterExpression():
        continue
    s.fieldName = '"numero"'; s.isExpression = True
    ls = s.lineSettings(); ls.setMergeLines(False); ls.setLineAnchorPercent(0.5)
    ls.setAnchorType(QgsLabelLineSettings.AnchorType.HintOnly); s.setLineSettings(ls)
    s.labelPerPart = False
    parent.appendChild(QgsRuleBasedLabeling.Rule(s, 0, 0, r.filterExpression().replace("=1", "= 1").replace("=2", "= 2").replace("=3", "= 3"), r.description()))
    print("règle", r.description(), r.filterExpression())
lyr.setLabeling(QgsRuleBasedLabeling(racine_r)); lyr.setLabelsEnabled(True)
lyr.setCustomProperty("epes_nom", "etiquettes_routes")
lyr.setAbstract("Calculée par le plugin EPES (recette reseau › etiquettes) : une ligne par tronçon de route numérotée entre deux carrefours majeurs ; champ « afficher » modifiable à la main.")
p.addMapLayer(lyr, False)
d = QDomDocument(); e = d.createElement("maplayer"); d.appendChild(e)
ctx = QgsReadWriteContext(); ctx.setPathResolver(p.pathResolver())
lyr.writeLayerXml(e, d, ctx)
open(sortie_xml, "w", encoding="utf-8").write(d.toString())
print("id", lyr.id(), "source", e.firstChildElement("datasource").text())
os._exit(0)
