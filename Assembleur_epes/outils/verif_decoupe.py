# -*- coding: utf-8 -*-
"""Contrôle d'un découpage : jetons valides, aucun identifiant résiduel, aller-retour sans perte."""
import json, re, sys, copy
from pathlib import Path
from lxml import etree as ET
sys.path.insert(0, str(Path(__file__).parent))
from epes_projet import Projet
modele, dossier = sys.argv[1], Path(sys.argv[2])
p = Projet(modele)
couches = json.load(open(dossier / "couches.json", encoding="utf-8"))
cles = {c["cle"] for c in couches}
pb = []
rx_id = re.compile("|".join(re.escape(i) for i in p.couches))
rx_tok = re.compile(r"\{\{lyr:([^}]+)\}\}")
fichiers = sorted(dossier.rglob("*.qml")) + sorted(dossier.rglob("*.qpt")) + sorted(dossier.glob("*.json"))
for f in fichiers:
    t = f.read_text(encoding="utf-8")
    if rx_id.search(t): pb.append("identifiant résiduel dans %s" % f.name)
    for k in set(rx_tok.findall(t)):
        if k not in cles: pb.append("jeton inconnu %s dans %s" % (k, f.name))
    if f.suffix in (".qml", ".qpt"):
        try: ET.fromstring(t.split("\n", 1)[1].encode() if t.startswith("<!DOCTYPE") else t.encode(), ET.XMLParser(huge_tree=True))
        except Exception as e: pb.append("XML invalide %s : %s" % (f.name, e))
# aller-retour des mises en page
cle_vers_id = {}
for c in couches:
    for i, cp in p.couches.items():
        pass
from epes_decoupe import Decoupe
d = Decoupe(p, "/dev/null", {}, None)
cle_vers_id = {v: k for k, v in d.cles.items()}
def canon(e): return ET.tostring(e, method="c14n")
for m in p.mises_en_page:
    code = p.code_carte(m["nom"])
    from epes_decoupe import slug
    f = dossier / "mises_en_page" / ("%s.qpt" % (code or slug(m["nom"])))
    t = rx_tok.sub(lambda x: cle_vers_id[x.group(1)], f.read_text(encoding="utf-8"))
    if canon(ET.fromstring(t.encode(), ET.XMLParser(huge_tree=True))) != canon(m["elem"]):
        pb.append("aller-retour différent : %s" % f.name)
nq = len(list(dossier.rglob("*.qml"))); nt = len(list(dossier.rglob("*.qpt")))
print("%d styles, %d mises en page, %d jetons distincts vérifiés" % (nq, nt, len(cles)))
print("PROBLÈMES :", pb or "aucun")
