# -*- coding: utf-8 -*-
"""
Téléchargement de tables PostgreSQL sans géométrie (ex. INSEE unités urbaines) vers un GeoPackage
de la mission. Même connexion que l'extracteur (service pg_service.conf, aucun mot de passe stocké).

Les colonnes attendues par le modèle (jointures, styles, expressions) sont contrôlées : une colonne
dont le nom diffère seulement par la casse, les accents ou la ponctuation est renommée au nom attendu ;
sinon le fichier n'est PAS écrit et le journal liste les colonnes disponibles.
"""
import datetime
import os
import re
import unicodedata

from qgis.core import (
    QgsDataSourceUri, QgsFeature, QgsFields, QgsField, QgsProject, QgsTask, QgsVectorFileWriter,
    QgsVectorLayer,
)

GROUPE = "Tables"
DOSSIER_JOURNAL = "2-DATA TABLEUR"


def normaliser(nom):
    t = unicodedata.normalize("NFKD", str(nom)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "", t)


def charger_table(t):
    """Couche PostgreSQL sans géométrie ; repli ROW_NUMBER si la table n'a pas de clé primaire."""
    uri = QgsDataSourceUri()
    uri.setParam("service", t.get("service", "referentiels"))
    uri.setDataSource(t["schema"], t["table"], "", "", t.get("cle", ""))
    lyr = QgsVectorLayer(uri.uri(False), t["id"], "postgres")
    if lyr.isValid():
        return lyr
    uri2 = QgsDataSourceUri()
    uri2.setParam("service", t.get("service", "referentiels"))
    sous = '(SELECT *, ROW_NUMBER() OVER () AS _pk FROM "%s"."%s")' % (t["schema"], t["table"])
    uri2.setDataSource("", sous, "", "", "_pk")
    lyr = QgsVectorLayer(uri2.uri(False), t["id"], "postgres")
    if lyr.isValid():
        return lyr
    err = lyr.dataProvider().error().message() if lyr.dataProvider() else ""
    raise IOError("table %s.%s illisible (service %s) %s" % (t["schema"], t["table"], t.get("service"), err))


def correspondance(champs, attendues, alias):
    """{nom source: nom attendu} ; lève une erreur si une colonne attendue est introuvable."""
    par_norme = {normaliser(c): c for c in champs}
    renommer, manquantes = {}, []
    for att in attendues:
        if att in champs:
            continue
        candidats = [att] + list(alias.get(att, []))
        trouve = next((par_norme[normaliser(c)] for c in candidats if normaliser(c) in par_norme), None)
        if trouve:
            renommer[trouve] = att
        else:
            manquantes.append(att)
    if manquantes:
        raise ValueError("colonne(s) attendue(s) introuvable(s) : %s ; colonnes disponibles : %s"
                         % (", ".join(manquantes), ", ".join(champs)))
    return renommer


def telecharger(t, racine, message, forcer=False):
    """Télécharge une table ; retourne (chemin, nb lignes). Ne remplace un fichier existant qu'en mode test."""
    cible = os.path.join(racine, t["dossier"], t["nomenclature"] + ".gpkg")
    if os.path.exists(cible) and not forcer:
        message("   = %s : déjà présent, conservé" % t["name"])
        return cible, None
    src = charger_table(t)
    champs = [f.name() for f in src.fields() if f.name() != "_pk"]
    renommer = correspondance(champs, t.get("colonnes_attendues", []), t.get("alias", {}))
    for a, b in renommer.items():
        message("   %s : colonne « %s » renommée « %s » (nom attendu par le modèle)" % (t["name"], a, b))
    fields = QgsFields()
    for f in src.fields():
        if f.name() == "_pk":
            continue
        nf = QgsField(f)
        nf.setName(renommer.get(f.name(), f.name()))
        fields.append(nf)
    mem = QgsVectorLayer("None", t["nomenclature"], "memory")
    mem.dataProvider().addAttributes(fields.toList())
    mem.updateFields()
    idx = [src.fields().indexOf(n) for n in champs]
    feats = []
    for f in src.getFeatures():
        g = QgsFeature(mem.fields())
        g.setAttributes([f.attribute(i) for i in idx])
        feats.append(g)
    mem.dataProvider().addFeatures(feats)
    os.makedirs(os.path.dirname(cible), exist_ok=True)
    opts = QgsVectorFileWriter.SaveVectorOptions()
    opts.driverName = "GPKG"
    opts.layerName = t["nomenclature"]
    if os.path.exists(cible):
        opts.actionOnExistingFile = QgsVectorFileWriter.CreateOrOverwriteLayer
    res = QgsVectorFileWriter.writeAsVectorFormatV3(mem, cible, QgsProject.instance().transformContext(), opts)
    if res[0] != QgsVectorFileWriter.NoError:
        raise IOError("écriture impossible : %s" % res[1])
    return cible, len(feats)


def journaliser(racine, resultats):
    """Ajoute un bloc au journal, au format de l'extracteur (relu pour repérer les échecs)."""
    d = os.path.join(racine, DOSSIER_JOURNAL)
    os.makedirs(d, exist_ok=True)
    lignes = ["=== EpesDataExtractor — %s ===" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
              "Tables PostgreSQL (plugin EPES) :"]
    for nom, n, err in resultats:
        lignes.append("  ✗ %s — ERREUR : %s" % (nom, err) if err else "  ✓ %s : %s ligne(s)" % (nom, n if n is not None else "déjà présent"))
    with open(os.path.join(d, "EpesDataExtractorLogs.log"), "a", encoding="utf-8") as f:
        f.write("\n".join(lignes) + "\n\n")


class TelechargementTables:
    """Tâche de fond ; `fin()` appelé dans le fil principal."""

    def __init__(self, tables, racine, relais, fin, forcer=()):
        self.tables, self.racine, self.relais, self.fin = tables, racine, relais, fin
        self.forcer = set(forcer)
        self.tache = QgsTask.fromFunction("EPES – tables PostgreSQL", self._executer, on_finished=self._fini)

    def _executer(self, tache):
        res = []
        for t in self.tables:
            if tache.isCanceled():
                break
            self.relais.message.emit("┌── %s (%s.%s)" % (t["name"], t["schema"], t["table"]))
            try:
                chemin, n = telecharger(t, self.racine, self.relais.message.emit, t["nomenclature"] in self.forcer)
                self.relais.message.emit("└─ ✓ %s%s" % (os.path.basename(chemin), "" if n is None else " : %d ligne(s)" % n))
                res.append((t["name"], n, None))
            except Exception as e:
                self.relais.message.emit("└─ ✗ ERREUR : %s" % e)
                res.append((t["name"], None, str(e)))
        journaliser(self.racine, res)
        return res

    def _fini(self, exception, resultat=None):
        if exception:
            self.relais.message.emit("ERREUR tables : %s" % exception)
        self.fin()

    def lancer(self):
        from qgis.core import QgsApplication
        QgsApplication.taskManager().addTask(self.tache)

    def annuler(self):
        self.tache.cancel()
