# -*- coding: utf-8 -*-
"""Fenêtre « Générer un projet de mission EPES » : téléchargement des données puis génération."""
import json
import os
import re

from qgis.PyQt.QtCore import QSettings, Qt
from qgis.PyQt.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit,
    QProgressBar, QPushButton, QToolButton, QVBoxLayout,
)
from qgis.core import (
    QgsApplication, QgsCoordinateReferenceSystem, QgsMapLayerProxyModel, QgsProject,
    QgsVectorLayer,
)
from qgis.gui import QgsFileWidget, QgsMapLayerComboBox

from .assembleur import Assembleur
from . import extraction as ex
from . import tables as tb

ICI = os.path.dirname(__file__)
DOSSIER_MODELES = os.path.join(ICI, "modeles")
CLE_REGLAGES = "epes_assembleur/"


def lire_distance(txt):
    """Champ libre : accepte « 20 », « 20,5 », « 20.5 km »…"""
    m = re.search(r"\d+(?:[.,]\d+)?", txt or "")
    return float(m.group(0).replace(",", ".")) if m else None


class DialogueGeneration(QDialog):
    def __init__(self, iface, parent=None):
        super().__init__(parent)
        self.iface = iface
        self.setWindowTitle("EPES – Créer un projet de mission")
        self.setMinimumWidth(680)
        self.reglages = QSettings()
        self.extraction = None
        self.en_cours = False
        self.sources = ex.sources_disponibles()
        self._construire()
        self._charger_modeles()
        self._zip_change()
        for m in ex.identifiants_manquants():
            self.log("Info extracteur : " + m)

    # ------------------------------------------------------------- interface
    def _construire(self):
        lay = QVBoxLayout(self)

        g1 = QGroupBox("Entrée")
        f1 = QFormLayout(g1)
        self.cb_zip = QgsMapLayerComboBox()
        self.cb_zip.setFilters(QgsMapLayerProxyModel.PolygonLayer)
        self.cb_zip.layerChanged.connect(self._zip_change)
        f1.addRow("ZIP (couche polygone) :", self.cb_zip)
        self.le_distance = QLineEdit(self.reglages.value(CLE_REGLAGES + "distance", ""))
        self.le_distance.setPlaceholderText("saisie libre, en km (ex. 20)")
        f1.addRow("Périmètre autour de la ZIP (km) :", self.le_distance)
        lay.addWidget(g1)

        g2 = QGroupBox("Mission")
        f2 = QFormLayout(g2)
        h = QHBoxLayout()
        self.cb_modele = QComboBox()
        self.cb_modele.currentIndexChanged.connect(self._modele_change)
        self.bt_modele = QToolButton()
        self.bt_modele.setText("…")
        self.bt_modele.setToolTip("Utiliser un autre dossier de composants")
        self.bt_modele.clicked.connect(self._autre_modele)
        h.addWidget(self.cb_modele, 1)
        h.addWidget(self.bt_modele)
        f2.addRow("Modèle :", h)
        self.fw_racine = QgsFileWidget()
        self.fw_racine.setStorageMode(QgsFileWidget.GetDirectory)
        self.fw_racine.fileChanged.connect(self._proposer_sortie)
        self.fw_racine.fileChanged.connect(self._marquer_presentes)
        f2.addRow("Dossier de la mission :", self.fw_racine)
        self.le_code = QLineEdit()
        self.le_code.setPlaceholderText("ex. 10014563")
        self.le_code.textChanged.connect(self._proposer_sortie)
        f2.addRow("Code mission :", self.le_code)
        self.le_nom = QLineEdit()
        f2.addRow("Nom du projet :", self.le_nom)
        self.le_client = QLineEdit()
        f2.addRow("Client :", self.le_client)
        self.fw_sortie = QgsFileWidget()
        self.fw_sortie.setStorageMode(QgsFileWidget.SaveFile)
        self.fw_sortie.setFilter("Projet QGIS (*.qgz)")
        f2.addRow("Projet à créer :", self.fw_sortie)
        lay.addWidget(g2)

        g3 = QGroupBox("Données")
        v3 = QVBoxLayout(g3)
        self.ck_extraction = QCheckBox("Télécharger les données sur la ZIP + périmètre (extracteur EPES intégré)")
        self.ck_extraction.setChecked(True)
        self.ck_extraction.toggled.connect(self.lst_sources_actif)
        v3.addWidget(self.ck_extraction)
        regle = QLabel("Les données déjà présentes dans le dossier de mission ne sont jamais écrasées : "
                       "elles sont conservées telles quelles et ne sont pas re-téléchargées.")
        regle.setWordWrap(True)
        regle.setStyleSheet("color: #555;")
        v3.addWidget(regle)
        self.ck_remplacer = QCheckBox("Mode test : remplacer les données téléchargées et calculées déjà présentes")
        self.ck_remplacer.setToolTip("Les fichiers cochés déjà présents sont supprimés puis téléchargés à nouveau, "
                                     "et les couches calculées sont refaites. La couche de travail du consultant "
                                     "n'est jamais touchée. Confirmation demandée.")
        self.ck_remplacer.setStyleSheet("color: #a04000;")
        self.ck_remplacer.toggled.connect(self._marquer_presentes)
        v3.addWidget(self.ck_remplacer)
        self.lst_sources = QListWidget()
        self.lst_sources.setMinimumHeight(150)
        v3.addWidget(self.lst_sources)
        h3 = QHBoxLayout()
        for txt, mode in (("Données du modèle", "modele"), ("Tout cocher", "tout"), ("Tout décocher", "rien")):
            b = QPushButton(txt)
            b.clicked.connect(lambda _=False, m=mode: self._cocher(m))
            h3.addWidget(b)
        h3.addStretch(1)
        v3.addLayout(h3)
        lay.addWidget(g3)

        note = QLabel("Le projet courant sera fermé (il n'est pas enregistré automatiquement). "
                      "Un projet existant n'est jamais écrasé.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #555;")
        lay.addWidget(note)

        self.barre = QProgressBar()
        self.barre.setRange(0, 1)
        self.barre.setValue(0)
        self.barre.setTextVisible(False)
        lay.addWidget(self.barre)
        self.journal = QPlainTextEdit()
        self.journal.setReadOnly(True)
        self.journal.setMinimumHeight(150)
        lay.addWidget(self.journal)

        bb = QDialogButtonBox(QDialogButtonBox.Close)
        self.bt_annuler = QPushButton("Annuler le téléchargement")
        self.bt_annuler.setEnabled(False)
        self.bt_annuler.clicked.connect(self._annuler)
        bb.addButton(self.bt_annuler, QDialogButtonBox.ActionRole)
        self.bt_relancer = QPushButton("Relancer les téléchargements manquants")
        self.bt_relancer.setToolTip("Télécharge seulement les données cochées encore absentes (ou en échec), "
                                    "sans créer de projet. Les données présentes ne sont pas écrasées.")
        self.bt_relancer.clicked.connect(self.telecharger_seulement)
        bb.addButton(self.bt_relancer, QDialogButtonBox.ActionRole)
        self.bt_go = QPushButton("Créer le projet")
        self.bt_go.setDefault(True)
        bb.addButton(self.bt_go, QDialogButtonBox.AcceptRole)
        self.bt_go.clicked.connect(self.generer)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def lst_sources_actif(self, on):
        self.lst_sources.setEnabled(on)

    def log(self, m):
        self.journal.appendPlainText(m)
        QgsApplication.processEvents()

    # ----------------------------------------------------------- modèles
    def _charger_modeles(self):
        self.cb_modele.blockSignals(True)
        self.cb_modele.clear()
        if os.path.isdir(DOSSIER_MODELES):
            for d in sorted(os.listdir(DOSSIER_MODELES)):
                chemin = os.path.join(DOSSIER_MODELES, d)
                if os.path.exists(os.path.join(chemin, "couches.json")):
                    self.cb_modele.addItem(self._libelle(chemin, d), chemin)
        autre = self.reglages.value(CLE_REGLAGES + "autre_modele", "")
        if autre and os.path.exists(os.path.join(autre, "couches.json")):
            self.cb_modele.addItem(self._libelle(autre, os.path.basename(autre)) + " (dossier externe)", autre)
        self.cb_modele.blockSignals(False)
        self._modele_change()

    @staticmethod
    def _libelle(chemin, defaut):
        try:
            with open(os.path.join(chemin, "projet.json"), encoding="utf-8") as f:
                v = json.load(f).get("variables", {})
            return "%s – v%s" % (v.get("epes_modele", defaut), v.get("epes_modele_version", "?"))
        except Exception:
            return defaut

    def _autre_modele(self):
        d = QFileDialog.getExistingDirectory(self, "Dossier de composants (couches.json, styles, mises_en_page…)")
        if d and os.path.exists(os.path.join(d, "couches.json")):
            self.reglages.setValue(CLE_REGLAGES + "autre_modele", d)
            self._charger_modeles()
            self.cb_modele.setCurrentIndex(self.cb_modele.count() - 1)
        elif d:
            QMessageBox.warning(self, "EPES", "Ce dossier ne contient pas de composants (couches.json absent).")

    def _lire_modele(self, nom):
        try:
            with open(os.path.join(self.cb_modele.currentData(), nom), encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {} if nom.endswith(("projet.json", "derivations.json", "extraction.json")) else []

    def _modele_change(self, *a):
        deriv = self._lire_modele("derivations.json")
        deriv = deriv.get("derivations", []) if isinstance(deriv, dict) else []
        self.nomenc_modele = ex.nomenclatures_du_modele(self._lire_modele("couches.json"), deriv)
        extra = self._lire_modele("extraction.json")
        if isinstance(extra, dict):
            self.nomenc_modele |= set(extra.get("a_cocher", []))
            self.nomenc_decochees = set(extra.get("a_decocher", []))
            self.nomenc_modele -= self.nomenc_decochees   # données du modèle remplacées par une autre source
            ex.ajouter_sources(extra.get("sources_supplementaires", []))
            ex.ajouter_tables(extra.get("tables_supplementaires", []))
            self.sources = ex.sources_disponibles()
        self.lst_sources.clear()
        for s in self.sources:
            it = QListWidgetItem("%s – %s" % (s["groupe"], s["nom"]))
            it.setData(Qt.UserRole, s)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if s["nomenclature"] in self.nomenc_modele else Qt.Unchecked)
            self.lst_sources.addItem(it)
        self._marquer_presentes()
        self._proposer_sortie()

    def _cocher(self, mode):
        for i in range(self.lst_sources.count()):
            it = self.lst_sources.item(i)
            s = it.data(Qt.UserRole)
            on = mode == "tout" or (mode == "modele" and s["nomenclature"] in self.nomenc_modele)
            it.setCheckState(Qt.Checked if on else Qt.Unchecked)

    def _marquer_presentes(self, *a):
        racine = self.fw_racine.filePath()
        etat = ex.etat_dernier_lancement(racine) if racine and os.path.isdir(racine) else {}
        self.douteux = set()
        for i in range(self.lst_sources.count()):
            it = self.lst_sources.item(i)
            s = it.data(Qt.UserRole)
            cible = ex.fichier_cible(racine, s) if racine else ""
            present = bool(racine) and os.path.exists(cible)
            base = "%s – %s" % (s["groupe"], s["nom"])
            fl = it.flags()
            remplacer = getattr(self, "ck_remplacer", None) is not None and self.ck_remplacer.isChecked()
            if present and remplacer:
                it.setText(base + "   (présente : remplacée si cochée — mode test)")
                it.setFlags(fl | Qt.ItemIsUserCheckable)
                it.setCheckState(Qt.Checked if s["nomenclature"] in self.nomenc_modele else Qt.Unchecked)
            elif present and (etat.get(s["nom"]) == "echec" or ex.fichier_douteux(cible)):
                self.douteux.add(s["nomenclature"])
                it.setText(base + "   (fichier incomplet, vide ou illisible : cocher pour le relancer)")
                it.setFlags(fl | Qt.ItemIsUserCheckable)
                it.setCheckState(Qt.Unchecked)
            elif present:
                it.setText(base + "   (déjà présente, conservée)")
                it.setFlags(fl & ~Qt.ItemIsUserCheckable)
            else:
                st = etat.get(s["nom"])
                decochee = s["nomenclature"] in getattr(self, "nomenc_decochees", set())
                suffixe = {"echec": "   (échec au dernier téléchargement)",
                           "ignore": "   (rien reçu au dernier téléchargement)"}.get(st, "")
                if decochee:
                    suffixe += "   (plus cochée d'office pour ce modèle)"
                it.setText(base + suffixe)
                it.setFlags(fl | Qt.ItemIsUserCheckable)
                if st in ("echec", "ignore") and not decochee:
                    it.setCheckState(Qt.Checked)
                elif decochee:
                    it.setCheckState(Qt.Unchecked)

    # ------------------------------------------------------- propositions
    def _zip_change(self, *a):
        lyr = self.cb_zip.currentLayer()
        if lyr is None:
            return
        d = os.path.dirname(lyr.source().split("|")[0])
        for _ in range(6):  # remonter jusqu'au dossier qui contient « 4-DATA VECTEUR »
            if os.path.isdir(os.path.join(d, "4-DATA VECTEUR")):
                self.fw_racine.setFilePath(d)
                m = re.search(r"(\d{8})", os.path.basename(d))
                if m and not self.le_code.text():
                    self.le_code.setText(m.group(1))
                break
            parent = os.path.dirname(d)
            if parent == d:
                break
            d = parent

    def _proposer_sortie(self, *a):
        racine = self.fw_racine.filePath()
        if not racine:
            return
        conf = self._lire_modele("projet.json") or {}
        code = self.le_code.text().strip() or "100xxxxx"
        nom = conf.get("nom_projet", "_{code_mission}_projet.qgz").replace("{code_mission}", code)
        self.fw_sortie.setFilePath(os.path.join(racine, conf.get("dossier_projet", ""), nom))

    # ------------------------------------------------------------ déroulé
    def _erreur(self, m):
        QMessageBox.warning(self, "EPES", m)
        return False

    def _occupe(self, oui, telechargement=False):
        self.en_cours = oui
        for w in (self.bt_go, self.bt_relancer, self.cb_zip, self.le_distance, self.cb_modele, self.fw_racine, self.fw_sortie,
                  self.lst_sources, self.ck_extraction):
            w.setEnabled(not oui)
        self.bt_annuler.setEnabled(oui and telechargement)
        self.barre.setRange(0, 0 if oui else 1)
        if oui:
            self.setCursor(Qt.BusyCursor)
        else:
            self.unsetCursor()

    def _annuler(self):
        tm = getattr(self, "tache_mnt", None)
        if tm is not None and getattr(self, "mnt_tente", False):
            self.log("Annulation du MNT par tuiles demandée…")
            tm.cancel()
            return
        if self.extraction:
            self.log("Annulation demandée…")
            self.extraction.annule = True
            self.extraction.annuler()

    def reject(self):
        if self.en_cours:
            QMessageBox.information(self, "EPES", "Traitement en cours : annulez le téléchargement ou attendez la fin.")
            return
        super().reject()

    def _verifier_entree(self):
        zip_l = self.cb_zip.currentLayer()
        km = lire_distance(self.le_distance.text())
        racine = self.fw_racine.filePath()
        if zip_l is None:
            return self._erreur("Choisissez la couche de la ZIP (ajoutez-la d'abord au projet).")
        if zip_l.providerType() == "memory":
            return self._erreur("La ZIP est une couche temporaire : enregistrez-la dans un fichier.")
        if km is None or km <= 0:
            return self._erreur("Indiquez le périmètre autour de la ZIP, en km.")
        if not racine or not os.path.isdir(racine):
            return self._erreur("Indiquez le dossier de la mission.")
        self.reglages.setValue(CLE_REGLAGES + "distance", self.le_distance.text())
        return zip_l, km, racine

    def _selection(self, racine):
        """Sources à télécharger. Règle : une donnée présente n'est jamais écrasée.
        Exception explicite : un fichier vide ou illisible coché est mis de côté (renommé), après confirmation."""
        selection, conservees, a_remplacer = [], [], []
        self.a_supprimer = []
        self.forcer, self.recalculer = set(), False
        remplacer = self.ck_remplacer.isChecked()
        for i in range(self.lst_sources.count()):
            it = self.lst_sources.item(i)
            s = it.data(Qt.UserRole)
            coche = it.checkState() == Qt.Checked
            if os.path.exists(ex.fichier_cible(racine, s)):
                if coche and remplacer:
                    self.a_supprimer.append(s)
                    selection.append(s)
                elif coche and s["nomenclature"] in getattr(self, "douteux", set()):
                    a_remplacer.append(s)
                elif coche or s["nomenclature"] in self.nomenc_modele:
                    conservees.append(s)
                continue
            if coche:
                selection.append(s)
        if a_remplacer:
            noms = "\n".join("  - %s" % s["nom"] for s in a_remplacer)
            rep = QMessageBox.question(self, "EPES", "Ces fichiers sont incomplets, vides ou illisibles :\n%s\n\n"
                                       "Les mettre de côté (renommés en .ancien_…, non supprimés) "
                                       "et les télécharger à nouveau ?" % noms)
            if rep == QMessageBox.Yes:
                for s in a_remplacer:
                    try:
                        dest = ex.mettre_de_cote(ex.fichier_cible(racine, s))
                    except OSError as e:
                        self.log("Impossible de mettre de côté %s (fichier ouvert dans le projet ?) : %s"
                                 % (s["nom"], e))
                        conservees.append(s)
                        continue
                    self.log("Mis de côté : %s" % os.path.basename(dest))
                    selection.append(s)
            else:
                conservees += a_remplacer
        if conservees:
            self.log("Données déjà présentes, conservées sans re-téléchargement : %d" % len(conservees))
            for s in conservees:
                self.log("   = %s" % s["nom"])
        return selection

    def _preparer_remplacement(self, racine):
        """Mode test : confirmation et fermeture du projet. Les GeoPackage ne sont pas supprimés
        (Windows et OneDrive peuvent les verrouiller) : la couche est remplacée à l'intérieur du
        fichier. Seuls les rasters (.tif) sont supprimés avant d'être téléchargés à nouveau."""
        self.forcer, self.recalculer = set(), False
        if not self.a_supprimer:
            return True
        noms = "\n".join("  - %s" % s["nom"] for s in self.a_supprimer)
        rep = QMessageBox.question(self, "EPES – mode test",
                                   "Ces données vont être REMPLACÉES par un nouveau téléchargement :\n%s\n\n"
                                   "Les couches calculées (points haut et bas, courbes, MH en points) seront "
                                   "refaites à la création du projet.\n"
                                   "Le projet ouvert sera fermé sans enregistrement. "
                                   "La couche de travail du consultant n'est pas touchée.\n\nContinuer ?" % noms)
        if rep != QMessageBox.Yes:
            return False
        QgsProject.instance().clear()          # libère au mieux les fichiers ouverts
        for _ in range(5):
            QgsApplication.processEvents()
        self.recalculer = True
        self.mis_de_cote = {}
        for s in self.a_supprimer:
            cible = ex.fichier_cible(racine, s)
            if cible.lower().endswith(".tif"):
                try:
                    self.mis_de_cote[cible] = ex.mettre_de_cote(cible)
                    self.log("Mis de côté (mode test, remis en place si le nouveau téléchargement échoue) : %s"
                             % os.path.basename(cible))
                except OSError:
                    self.log("Verrouillé, non remplacé : %s (fermez QGIS ou attendez la fin de la "
                             "synchronisation OneDrive, puis relancez)" % os.path.basename(cible))
                    self.attendues = [x for x in getattr(self, "attendues", []) if x is not s]
                    continue
            self.forcer.add(s["nomenclature"])
            self.log("À remplacer (mode test) : %s" % os.path.basename(cible))
        return True

    def _lancer_extraction(self, zip_src, km, racine, selection, titre):
        if km < ex.DISTANCE_MIN_KM:
            self._erreur("L'extracteur demande un périmètre d'au moins %s km." % ex.DISTANCE_MIN_KM)
            return False
        forcer = getattr(self, "forcer", set())
        selection = [s for s in selection if s["nomenclature"] in forcer
                     or not os.path.exists(ex.fichier_cible(racine, s))]
        if not selection:
            self._occupe(True)
            self._extraction_finie(True)
            return True
        self.log("%s – Téléchargement de %d donnée(s) sur la ZIP + %s km…" % (titre, len(selection), km))
        for s in selection:
            self.log("   · %s" % s["nom"])
        self.attendues = selection
        self._occupe(True, telechargement=True)
        tables = [s["def"] for s in selection if s["groupe"] == "Tables"]
        sources = [s for s in selection if s["groupe"] != "Tables"]

        for s in ex.resoudre_noms_wfs(sources, self.log):
            sources.remove(s)
            self.log("   %s : non téléchargée (nom de couche WFS à vérifier dans extraction.json)" % s["nom"])
        lots = ex.lots(sources)
        self.delai_reseau = ex.regler_delai_reseau()
        self.bbox_extraction = ex.emprise_extraction(zip_src, self.zip_prov, km)
        etat = {"ok": True}

        def extracteur(i=0, ok=True):
            etat["ok"] = etat["ok"] and ok
            if i >= len(lots) or (self.extraction is not None and getattr(self.extraction, "annule", False)):
                self._extraction_finie(etat["ok"])
                return
            if len(lots) > 1:
                self.log("— Lot %d/%d : %s" % (i + 1, len(lots), ", ".join(s["nom"] for s in lots[i])))
            params = ex.parametres(zip_src, km, racine, lots[i], getattr(self, "forcer", set()))
            self.extraction = ex.Extraction(params, self.log, lambda r: extracteur(i + 1, r))
            self.extraction.lancer()

        if tables:
            self.relais_tables = ex.Relais()
            self.relais_tables.message.connect(self.log)
            self.extraction = tb.TelechargementTables(tables, racine, self.relais_tables, lambda: extracteur(0, True),
                                                      getattr(self, "forcer", set()))
            self.extraction.lancer()
        else:
            extracteur()
        return True

    def telecharger_seulement(self):
        entree = self._verifier_entree()
        if not entree:
            return False
        zip_l, km, racine = entree
        self.mode = "telechargement"
        self.journal.clear()
        zip_src, self.zip_prov = zip_l.source(), zip_l.providerType()
        selection = self._selection(racine)
        if not selection:
            self.log("Rien à télécharger : toutes les données cochées sont présentes.")
            return True
        if not self._preparer_remplacement(racine):
            return False
        self.contexte = {"racine": racine}
        return self._lancer_extraction(zip_src, km, racine, selection, "Relance")

    def generer(self):
        entree = self._verifier_entree()
        if not entree:
            return False
        zip_l, km, racine = entree
        sortie = self.fw_sortie.filePath()
        composants = self.cb_modele.currentData()
        if not composants:
            return self._erreur("Aucun modèle disponible.")
        if not sortie:
            return self._erreur("Indiquez le projet à créer.")
        if not sortie.lower().endswith(".qgz"):
            sortie += ".qgz"
        if os.path.exists(sortie):
            return self._erreur("Le projet existe déjà :\n%s\n\nIl n'est jamais écrasé. Choisissez un autre nom." % sortie)
        if QgsProject.instance().isDirty():
            rep = QMessageBox.question(self, "EPES", "Le projet courant a des modifications non enregistrées.\n"
                                       "Il sera fermé sans enregistrement à la fin du traitement. Continuer ?")
            if rep != QMessageBox.Yes:
                return False
        self.mode = "creation"
        self.contexte = {"zip_source": zip_l.source(), "zip_nom": zip_l.name(), "zip_prov": zip_l.providerType(),
                         "km": km, "racine": racine, "sortie": sortie, "composants": composants}
        self.zip_prov = zip_l.providerType()
        self.journal.clear()
        selection = self._selection(racine) if self.ck_extraction.isChecked() else []
        if selection:
            if not self._preparer_remplacement(racine):
                return False
            return self._lancer_extraction(self.contexte["zip_source"], km, racine, selection, "1/2")
        if self.ck_extraction.isChecked():
            self.log("1/2 – Données déjà présentes : pas de téléchargement.")
        self._occupe(True)
        self._assembler()
        return True

    def _extraction_finie(self, ok):
        self.log("Téléchargement %s." % ("terminé" if ok else "interrompu ou en échec (voir messages ci-dessus)"))
        self.extraction = None
        self.bt_annuler.setEnabled(False)
        if hasattr(self, "delai_reseau"):
            ex.retablir_delai_reseau(self.delai_reseau)
        racine = self.contexte["racine"]
        mnt = [s for s in getattr(self, "attendues", []) if ex.est_mnt_ign(s)
               and not os.path.exists(ex.fichier_cible(racine, s))]
        if mnt and not getattr(self, "mnt_tente", False) and getattr(self, "bbox_extraction", None) is not None:
            self.mnt_tente = True
            self.bt_annuler.setEnabled(True)
            self.relais_mnt = ex.Relais()
            self.relais_mnt.message.connect(self.log)
            self.tache_mnt = ex.TelechargementMnt(mnt[0], self.bbox_extraction, ex.fichier_cible(racine, mnt[0]),
                                                  self.relais_mnt)

            def fin_mnt(*a):
                t = self.tache_mnt
                self.log("MNT par tuiles : %s" % ("téléchargé" if os.path.exists(ex.fichier_cible(racine, mnt[0]))
                                                  else "échec (%s)" % (t.erreur or "annulé")))
                self._extraction_finie(ok)
            self.tache_mnt.taskCompleted.connect(fin_mnt)
            self.tache_mnt.taskTerminated.connect(fin_mnt)
            QgsApplication.taskManager().addTask(self.tache_mnt)
            return
        self.mnt_tente = False
        for cible, ancien in list(getattr(self, "mis_de_cote", {}).items()):
            if not os.path.exists(cible) and os.path.exists(ancien):
                os.rename(ancien, cible)
                self.log("Nouveau téléchargement en échec : ancien fichier remis en place (%s)" % os.path.basename(cible))
        self.mis_de_cote = {}
        self._controler_exhaustivite(racine)
        manquantes = [s["nom"] for s in getattr(self, "attendues", [])
                      if not os.path.exists(ex.fichier_cible(racine, s))]
        if manquantes:
            self.log("Toujours manquantes (%d) : %s" % (len(manquantes), ", ".join(manquantes)))
            self.log("→ bouton « Relancer les téléchargements manquants » pour réessayer.")
        else:
            self.log("Toutes les données demandées sont présentes.")
        self._marquer_presentes()
        if self.mode == "creation":
            self._assembler()
        else:
            self._occupe(False)

    def _controler_exhaustivite(self, racine):
        """Compare le nombre d'entités téléchargées au nombre annoncé par le serveur (WFS Géoplateforme)."""
        bbox = getattr(self, "bbox_extraction", None)
        if bbox is None:
            return
        lignes = []
        for s in getattr(self, "attendues", []):
            cible = ex.fichier_cible(racine, s)
            if not (ex.est_wfs_geoplateforme(s) and os.path.exists(cible)):
                continue
            try:
                attendu = ex.nombre_attendu_wfs(s, bbox)
            except Exception as e:
                self.log("Contrôle de %s impossible : %s" % (s["nom"], e))
                continue
            recu = ex.compter(cible)
            if recu < 0.99 * attendu:
                self.log("✗ %s INCOMPLET : %d entités reçues sur %d annoncées par le serveur" % (s["nom"], recu, attendu))
                lignes.append("  ✗ %s — ERREUR : téléchargement incomplet (%d / %d)" % (s["nom"], recu, attendu))
            else:
                self.log("✓ %s complet : %d / %d" % (s["nom"], recu, attendu))
                lignes.append("  ✓ %s : %d entité(s)" % (s["nom"], recu))
        if lignes:
            ex.journaliser_controle(racine, lignes)

    def _assembler(self):
        c = self.contexte
        prj = QgsProject.instance()
        try:
            zip_copie = QgsVectorLayer(c["zip_source"], c["zip_nom"], c["zip_prov"])
            if not zip_copie.isValid():
                raise RuntimeError("La source de la ZIP n'est pas lisible.")
            self.log("2/2 – Création du projet à partir de : %s" % self.cb_modele.currentText())
            prj.clear()
            prj.setCrs(QgsCoordinateReferenceSystem("EPSG:2154"))
            os.makedirs(os.path.dirname(c["sortie"]), exist_ok=True)
            prj.setFileName(c["sortie"])
            valeurs = {"code_mission": self.le_code.text().strip(),
                       "nom_projet_epes": self.le_nom.text().strip(),
                       "nom_client": self.le_client.text().strip()}
            rapport = Assembleur(prj, c["composants"], c["racine"], zip_copie, c["km"], valeurs,
                                 journal=self.log, recalculer=getattr(self, "recalculer", False)).executer()
            ok = prj.write()
            chemin_rapport = os.path.splitext(c["sortie"])[0] + "_rapport_generation.txt"
            with open(chemin_rapport, "w", encoding="utf-8") as f:
                f.write("Projet : %s\nModèle : %s\nZIP : %s\nPérimètre : %s km\n\n"
                        % (c["sortie"], self.cb_modele.currentText(), c["zip_source"], c["km"]))
                f.write(rapport.texte())
            self.log("")
            self.log(rapport.texte())
            self.log("\nProjet %s : %s" % ("enregistré" if ok else "NON ENREGISTRÉ", c["sortie"]))
            self.log("Rapport : %s" % chemin_rapport)
            if self.iface:
                zl = [l for l in prj.mapLayers().values() if l.source() == c["zip_source"]]
                if zl:
                    self.iface.mapCanvas().setExtent(zl[0].extent().buffered(c["km"] * 1000.0))
                    self.iface.mapCanvas().refresh()
        except Exception as e:
            self.log("ERREUR : %s" % e)
            QMessageBox.critical(self, "EPES", "Erreur pendant la création du projet :\n%s" % e)
        finally:
            self._occupe(False)
