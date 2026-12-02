import os, sys, re
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from qgis.core import *
from qgis.PyQt.QtXml import QDomDocument
app = QgsApplication([], False); app.initQgis()
qpt = open(sys.argv[1], encoding="utf-8").read()
i = qpt.find('labelText="Vendée"'); a = qpt.find("<text-style", i); b = qpt.find("</text-style>", a) + len("</text-style>")
d = QDomDocument(); d.setContent(qpt[a:b])
fmt = QgsTextFormat(); fmt.readXml(d.documentElement(), QgsReadWriteContext())
print("format", fmt.font().family(), fmt.size(), fmt.color().name(), fmt.opacity(), fmt.font().italic(), fmt.font().bold())
s = QgsPalLayerSettings()
s.fieldName = "nom_dep"; s.isExpression = False; s.enabled = True
s.setFormat(fmt)
s.placement = Qgis.LabelPlacement.Horizontal if hasattr(Qgis, "LabelPlacement") else QgsPalLayerSettings.Horizontal
s.centroidWhole = False; s.centroidInside = True
s.priority = 5
s.dataDefinedProperties().setProperty(QgsPalLayerSettings.Show, QgsProperty.fromExpression("@atlas_featureid IS NULL"))
lab = QgsVectorLayerSimpleLabeling(s)
doc = QDomDocument(); el = lab.save(doc, QgsReadWriteContext()); doc.appendChild(el)
open(sys.argv[2], "w", encoding="utf-8").write(doc.toString(2))
print("ok", len(doc.toString()))
os._exit(0)
