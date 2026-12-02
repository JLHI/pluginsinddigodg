# -*- coding: utf-8 -*-
"""
Composants embarqués dans le plugin : pour chaque volet de 6-CODE/config_transitoire/volets.json,
découpage du modèle de conception (epes_decoupe.py) + fichiers de configuration du volet (extraction, calculs,
dérivations, données initiales) + références du registre → <plugin>/modeles/<volet>/.

Le plugin (jusqu'à la 0.6) lit ces composants ; il ne lit pas encore 2-BIBLIOTHEQUE.

Usage (depuis n'importe quel dossier) :
    python empaqueter_plugin.py <dossier epes_assembleur à compléter>
Un dossier modeles/<volet> existant est remplacé seulement si le découpage a réussi.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import epes_chemins as CH      # noqa: E402  (02/12/2026 : code et GEORAMA séparables, voir chemins.json)
RACINE = CH.RACINE             # PROJET QGIS EPES sur GEORAMA
PROJET = RACINE        # 27/11/2026 : plus de dossier OUTIL SYNTHESE
CONFIG = os.path.join(CH.CODE, "config_transitoire")
SOURCES = os.path.join(CH.CODE, "epes_assembleur", "extracteur", "sources.py")


def main(plugin):
    volets = json.load(open(os.path.join(CONFIG, "volets.json"), encoding="utf-8"))
    for v in volets:
        v["modele_conception"] = re.sub(r"^OUTIL SYNTHESE[/\\]", "", v["modele_conception"].replace("\\", "/"))
    for v in volets:
        travail = tempfile.mkdtemp(prefix="epes_plugin_")
        comp = os.path.join(travail, v["volet"])
        args = [sys.executable, os.path.join(ICI, "epes_decoupe.py"), CH.depuis_racine(v["modele_conception"]),
                "-o", comp, "--sources", SOURCES, "--dossier-modele", v["dossier_modele"]]
        if v.get("nom_projet"):
            args += ["--nom-projet", v["nom_projet"]]
        for f in v.get("fichiers_initiaux", []):
            args += ["--fichier-initial", "%s=%s" % (f["modele"], f["cible"])]
        if subprocess.run(args, cwd=ICI).returncode:
            sys.exit("échec du découpage de %s : modeles/%s inchangé" % (v["volet"], v["volet"]))
        cfg = os.path.join(CONFIG, v["volet"])
        for f in ("extraction.json", "calculs.json", "derivations.json"):
            if os.path.exists(os.path.join(cfg, f)):
                shutil.copy2(os.path.join(cfg, f), os.path.join(comp, f))
        if os.path.isdir(os.path.join(cfg, "donnees")):
            shutil.copytree(os.path.join(cfg, "donnees"), os.path.join(comp, "donnees"), dirs_exist_ok=True)
        refs = os.path.join(CH.dossier("registre"), "references")
        if os.path.isdir(refs):
            shutil.copytree(refs, os.path.join(comp, "references"), dirs_exist_ok=True)
        cible = os.path.join(plugin, "modeles", v["volet"])
        if os.path.exists(cible):
            shutil.rmtree(cible)
        shutil.move(comp, cible)
        shutil.rmtree(travail, ignore_errors=True)
        print("modeles/%s : composants à jour" % v["volet"])


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
