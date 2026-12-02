# -*- coding: utf-8 -*-
"""Fenêtre « Générer un projet de mission EPES » : téléchargement des données puis génération."""
import json
import os
import re
import time
import unicodedata

from qgis.PyQt.QtCore import QSettings, Qt
from qgis.PyQt.QtWidgets import (
    QSizePolicy, QButtonGroup, QRadioButton,
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QGroupBox,
    QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit,
    QProgressBar, QPushButton, QScrollArea, QSplitter, QTabWidget, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)
from qgis.core import (
    QgsNullSymbolRenderer, QgsVectorFileWriter, QgsLayoutItemLegend,
    QgsApplication, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsExpressionContextUtils, QgsProject,
    QgsProviderRegistry, QgsRasterLayer, QgsRectangle, QgsVectorLayer, QgsWkbTypes,
)
from qgis.gui import QgsFileWidget

from .assembleur import Assembleur
from . import extraction as ex
from . import tables as tb
from . import wfs_pages as wp
from . import cartes as cm
from . import modeles_source as ms

ICI = os.path.dirname(__file__)
CLE_REGLAGES = "epes_assembleur/"
FILTRE_ZIP = ("Couches vectorielles (*.shp *.gpkg *.geojson *.json *.kml *.sqlite *.tab);;"
              "Shapefile (*.shp);;GeoPackage (*.gpkg);;Tous les fichiers (*.*)")
ZIP_PAR_DEFAUT = os.path.join("4-DATA VECTEUR", "Projet", "zip.shp")
A_LA_CARTE = "__a_la_carte__"
A_LA_DONNEE = "__a_la_donnee__"
NOTE_CREATION = "Le projet ouvert sera fermé (non enregistré) ; un projet existant n'est jamais écrasé."
NOTE_DONNEES = ("Aucun projet n'est créé ni fermé : « Ajouter au projet en cours » télécharge les données cochées et les "
                "affiche avec leur style ; « Télécharger seulement » les range dans la mission sans les afficher.")
NOTE_CARTE = "Les cartes cochées sont ajoutées au projet en cours : rien n'est retiré ni enregistré automatiquement."
GROUPE_DONNEES = "Données téléchargées (EPES)"   # 0.6.9 : téléchargement des données cochées seulement (ni projet, ni carte, ni style)
NOM_EMPRISE_VUE = "Emprise de la carte QGIS"   # 0.6.13 : « À la carte » sur la vue, à la place de la ZIP
COUCHE_EMPRISE_VUE = "emprise_carte_qgis"
ORDRE_STYLES = ("eie_eolien_ei", "eie_pv_ei", "paysage_eolien_ei", "paysage_pv_ei")   # 0.6.13 : style d'une donnée
VUE_LARGE_KM = 100.0     # 0.6.11 : au-delà (largeur ou hauteur de la vue + marge), confirmation demandée
L93 = QgsCoordinateReferenceSystem("EPSG:2154")
RX_CODE_MISSION = re.compile(r"^(\d{8})(?!\d)")    # N° de mission en tête du nom du dossier (8 chiffres)       # entrée « À la carte » de la liste des modèles


def lire_distance(txt):
    """Champ libre : accepte « 20 », « 20,5 », « 20.5 km »…"""
    m = re.search(r"\d+(?:[.,]\d+)?", txt or "")
    return float(m.group(0).replace(",", ".")) if m else None


class DialogueGeneration(QDialog):
    def __init__(self, iface, parent=None, onglet=0):
        super().__init__(parent)
        self.iface = iface
        self.setWindowTitle("EPES – Projets de mission")
        self.setMinimumWidth(680)
        self.reglages = QSettings()
        self.extraction = None
        self.en_cours = False
        self.sources = ex.sources_disponibles()
        self._construire()
        self._charger_modeles()
        self._zip_change()
        self._entree_change()
        for m in ex.identifiants_manquants():
            self.log("Info extracteur : " + m)
        self.onglets.setCurrentIndex(onglet)
        self._onglet_change(onglet)
        self._ajuster_taille()

    # ------------------------------------------------------------- interface
    def _construire(self):
        racine_lay = QVBoxLayout(self)
        self.onglets = QTabWidget()
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(4, 4, 4, 4)
        # chaque onglet défile : la fenêtre tient sur un écran d'ordinateur portable, boutons toujours visibles
        self.onglets.addTab(self._defilant(page), "Créer un projet")
        self.onglets.addTab(self._defilant(self._construire_maj()), "Mettre à jour le projet ouvert")
        self.onglets.currentChanged.connect(self._onglet_change)
        # onglets et journal séparés par une poignée (hauteur du journal réglable)
        self.separateur = QSplitter(Qt.Vertical)
        self.separateur.setChildrenCollapsible(False)
        self.separateur.addWidget(self.onglets)
        racine_lay.addWidget(self.separateur, 1)

        g1 = QGroupBox("Entrée")
        f1 = QFormLayout(g1)
        self.zip_couche = None
        self.fw_zip = QgsFileWidget()
        self.fw_zip.setStorageMode(QgsFileWidget.GetFile)
        self.fw_zip.setFilter(FILTRE_ZIP)
        self.fw_zip.setDialogTitle("Fichier de la ZIP (polygone)")
        self.fw_zip.setDefaultRoot(self.reglages.value(CLE_REGLAGES + "dossier_zip", ""))
        self.fw_zip.setToolTip("Fichier de la ZIP, en général <mission>/4-DATA VECTEUR/Projet/zip.shp")
        self.fw_zip.fileChanged.connect(self._zip_change)
        # 0.6.11 : entrée = ZIP (fichier polygone) ou emprise de la vue actuelle de la carte QGIS
        self.rb_zip = QRadioButton("Fichier ZIP")
        self.rb_vue = QRadioButton("Vue de la carte QGIS")
        self.rb_zip.setChecked(True)
        self.rb_vue.setToolTip(
            "Télécharger sur le rectangle affiché dans la carte QGIS (au moment du clic), + la marge saisie.\n"
            "Pour « À la donnée » et « Télécharger seulement » : la création de projet et l'ajout de cartes\n"
            "demandent la ZIP (affichée sur les cartes, elle sert aussi aux emprises et aux calculs).")
        self.grp_entree = QButtonGroup(self)
        self.grp_entree.addButton(self.rb_zip)
        self.grp_entree.addButton(self.rb_vue)
        he = QHBoxLayout()
        he.addWidget(self.rb_zip)
        he.addWidget(self.rb_vue)
        he.addStretch(1)
        f1.addRow("Emprise :", he)
        self.lb_zip = QLabel("ZIP (fichier polygone) :")
        f1.addRow(self.lb_zip, self.fw_zip)
        self.lb_vue = QLabel()
        self._une_ligne(self.lb_vue)
        self.lb_vue_titre = QLabel("Vue actuelle :")
        f1.addRow(self.lb_vue_titre, self.lb_vue)
        self.le_distance = QLineEdit(self.reglages.value(CLE_REGLAGES + "distance", ""))
        self.le_distance.setPlaceholderText("saisie libre, en km (ex. 20)")
        self.lb_distance = QLabel("Périmètre autour de la ZIP (km) :")
        f1.addRow(self.lb_distance, self.le_distance)
        lay.addWidget(g1)
        self.canevas = self.iface.mapCanvas() if self.iface is not None else None
        if self.canevas is None:
            self.rb_vue.setEnabled(False)
            self.rb_vue.setToolTip("Indisponible : pas de carte QGIS accessible.")
        else:
            self.canevas.extentsChanged.connect(self._afficher_vue)
            self.canevas.destinationCrsChanged.connect(self._afficher_vue)
        self.rb_vue.toggled.connect(self._entree_change)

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
        self.lb_source = QLabel()
        self._une_ligne(self.lb_source)         # une seule ligne : détails dans l'infobulle
        self.lb_source.setOpenExternalLinks(False)
        self.lb_source.linkActivated.connect(self._changer_source)
        f2.addRow("", self.lb_source)
        self.fw_racine = QgsFileWidget()
        self.fw_racine.setStorageMode(QgsFileWidget.GetDirectory)
        self.fw_racine.fileChanged.connect(self._proposer_sortie)
        self.fw_racine.fileChanged.connect(self._proposer_zip)
        self.fw_racine.fileChanged.connect(self._marquer_presentes)
        f2.addRow("Dossier de la mission :", self.fw_racine)
        # N° de mission : 8 chiffres en tête du nom du dossier de mission (ex. « 10009560 - Largeasse »), lu
        # automatiquement (0.6.4 : plus affiché ; avertissement dans le journal s'il est introuvable)
        self.fw_racine.fileChanged.connect(self._afficher_code)
        self.le_nom = QLineEdit()
        self.le_client = QLineEdit()
        hn = QHBoxLayout()                      # nom du projet et client sur une ligne (0.6.4)
        hn.addWidget(self.le_nom, 3)
        hn.addWidget(QLabel("Client :"))
        hn.addWidget(self.le_client, 2)
        f2.addRow("Nom du projet :", hn)
        self.fw_sortie = QgsFileWidget()
        self.fw_sortie.setStorageMode(QgsFileWidget.SaveFile)
        self.fw_sortie.setFilter("Projet QGIS (*.qgz)")
        f2.addRow("Projet à créer :", self.fw_sortie)
        lay.addWidget(g2)

        g3 = QGroupBox("Cartes et données")
        v3g = QVBoxLayout(g3)
        self.onglets_choix = QTabWidget()
        v3g.addWidget(self.onglets_choix)
        # onglet Cartes : cartes de tous les modèles embarqués ; celles du modèle choisi sont cochées d'office
        pc = QWidget()
        vc = QVBoxLayout(pc)
        vc.setContentsMargins(4, 4, 4, 4)
        aide = QLabel("Cartes du modèle cochées d'office ; les données suivent les cartes cochées.")
        aide.setToolTip("Cartes du projet : celles du modèle choisi sont cochées d'office ; on peut en retirer et "
                        "en ajouter d'autres modèles. « À la carte » : aucune carte cochée d'office. "
                        "Les données de l'onglet « Données » suivent les cartes cochées.")
        aide.setStyleSheet("color: #555;")
        vc.addWidget(self._une_ligne(aide))
        # résumé en haut, comme dans l'onglet Données (0.6.6)
        self.lb_cartes = QLabel("")
        self.lb_cartes.setStyleSheet("font-weight: 600;")
        vc.addWidget(self._une_ligne(self.lb_cartes))
        self.arbre_cartes = QTreeWidget()
        self.arbre_cartes.setHeaderHidden(True)
        self.arbre_cartes.setMinimumHeight(90)
        self.arbre_cartes.itemChanged.connect(self._carte_cochee)
        vc.addWidget(self.arbre_cartes)
        hc = QHBoxLayout()
        for txt, mode in (("Cartes du modèle", "modele"), ("Tout décocher", "rien")):
            b = QPushButton(txt)
            b.clicked.connect(lambda _=False, m=mode: self._cocher_cartes(m))
            hc.addWidget(b)
        hc.addStretch(1)
        vc.addLayout(hc)
        self.onglets_choix.addTab(pc, "Cartes")
        pd = QWidget()
        v3 = QVBoxLayout(pd)
        v3.setContentsMargins(4, 4, 4, 4)
        self.onglets_choix.addTab(pd, "Données")
        regle = QLabel("Les données déjà présentes dans la mission ne sont jamais écrasées.")
        regle.setToolTip("Les données déjà présentes dans le dossier de mission ne sont jamais écrasées : "
                         "elles sont conservées telles quelles et ne sont pas re-téléchargées.")
        regle.setStyleSheet("color: #555;")
        v3.addWidget(self._une_ligne(regle))
        self.lb_donnees = QLabel("")
        self.lb_donnees.setStyleSheet("font-weight: 600;")
        v3.addWidget(self._une_ligne(self.lb_donnees))
        self.lst_sources = QListWidget()
        self.lst_sources.setMinimumHeight(90)
        self.lst_sources.itemChanged.connect(self._resumer_donnees)
        v3.addWidget(self.lst_sources)
        h3 = QHBoxLayout()
        for txt, mode in (("Données des cartes", "modele"), ("Tout cocher", "tout"), ("Tout décocher", "rien")):
            b = QPushButton(txt)
            b.clicked.connect(lambda _=False, m=mode: self._cocher(m))
            h3.addWidget(b)
            if mode == "modele":
                self.bt_donnees_cartes = b
        h3.addStretch(1)
        v3.addLayout(h3)
        lay.addWidget(g3)

        note = QLabel(NOTE_CREATION)
        note.setStyleSheet("color: #555;")
        self.lb_note = note
        lay.addWidget(self._une_ligne(note))
        lay = racine_lay          # barre de progression, journal et boutons communs aux deux onglets

        self.barre = QProgressBar()
        self.barre.setRange(0, 1)
        self.barre.setValue(0)
        self.barre.setTextVisible(False)
        self.journal = QPlainTextEdit()
        self.journal.setReadOnly(True)
        self.journal.setMinimumHeight(50)
        self.separateur.addWidget(self.journal)
        self.separateur.setStretchFactor(0, 1)
        self.separateur.setStretchFactor(1, 0)
        self.separateur.setSizes([600, 90])
        lay.addWidget(self.barre)

        bb = QDialogButtonBox(QDialogButtonBox.Close)
        self.bt_annuler = QPushButton("Annuler")
        self.bt_annuler.setToolTip("Annuler le téléchargement en cours")
        self.bt_annuler.setEnabled(False)
        self.bt_annuler.clicked.connect(self._annuler)
        bb.addButton(self.bt_annuler, QDialogButtonBox.ActionRole)
        self.bt_relancer = QPushButton("Télécharger seulement")
        self.bt_relancer.setToolTip("Relancer les téléchargements manquants : télécharge seulement les données cochées "
                                    "encore absentes (ou en échec), sans créer de projet. Les données présentes ne sont "
                                    "pas écrasées.")
        self.bt_relancer.clicked.connect(lambda: self.telecharger_seulement())
        bb.addButton(self.bt_relancer, QDialogButtonBox.ActionRole)
        self.bt_go = QPushButton("Créer le projet")
        self.bt_go.setDefault(True)
        bb.addButton(self.bt_go, QDialogButtonBox.AcceptRole)
        self.bt_go.clicked.connect(self.generer)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    @staticmethod
    def _une_ligne(lb):
        """Libellé sur une seule ligne qui n'élargit pas la fenêtre : le texte est coupé si la place manque
        (texte complet dans l'infobulle, sauf infobulle déjà définie)."""
        lb.setWordWrap(False)
        lb.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        lb.setMinimumWidth(50)
        return lb

    @staticmethod
    def _defilant(page):
        zone = QScrollArea()
        zone.setWidgetResizable(True)
        zone.setFrameShape(QScrollArea.NoFrame)
        zone.setWidget(page)
        return zone

    def _ajuster_taille(self):
        """Fenêtre à la taille de l'écran disponible (barre des tâches déduite) ; position mémorisée."""
        from qgis.PyQt.QtWidgets import QApplication
        ecran = (self.screen() if hasattr(self, "screen") and self.screen() else QApplication.primaryScreen()).availableGeometry()
        g = self.reglages.value(CLE_REGLAGES + "fenetre")
        if g is not None:
            try:
                self.restoreGeometry(g)
            except Exception:
                pass
        largeur = min(max(self.width(), 760), ecran.width() - 20)
        hauteur = min(self.height() if g is not None else 900, ecran.height() - 40)
        self.resize(largeur, hauteur)
        x = min(max(self.x(), ecran.left()), ecran.right() - largeur)
        y = min(max(self.y(), ecran.top()), ecran.bottom() - hauteur - 30)
        self.move(x, max(y, ecran.top()))

    def done(self, r):  # noqa: N802 — mémorise la taille et la position
        try:
            self.reglages.setValue(CLE_REGLAGES + "fenetre", self.saveGeometry())
        except Exception:
            pass
        super().done(r)

    def closeEvent(self, ev):  # noqa: N802
        try:
            self.reglages.setValue(CLE_REGLAGES + "fenetre", self.saveGeometry())
        except Exception:
            pass
        super().closeEvent(ev)

    # ------------------------------------------------- onglet « Mettre à jour »
    def _construire_maj(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(4, 4, 4, 4)
        g = QGroupBox("Projet ouvert")
        f = QFormLayout(g)
        self.lb_projet, self.lb_modele, self.lb_racine, self.lb_zip, self.lb_aires = (QLabel() for _ in range(5))
        for w in (self.lb_projet, self.lb_modele, self.lb_racine, self.lb_zip, self.lb_aires):
            w.setWordWrap(True)
            w.setTextInteractionFlags(Qt.TextSelectableByMouse)
        f.addRow("Projet :", self.lb_projet)
        f.addRow("Modèle :", self.lb_modele)
        f.addRow("Dossier de mission :", self.lb_racine)
        f.addRow("ZIP et périmètre :", self.lb_zip)
        f.addRow("Aires d'étude :", self.lb_aires)
        bt = QPushButton("Actualiser")
        bt.clicked.connect(self._rafraichir_maj)
        f.addRow("", bt)
        v.addWidget(g)

        g = QGroupBox("Données de la mission")
        v2 = QVBoxLayout(g)
        self.lst_etat = QListWidget()
        self.lst_etat.setMinimumHeight(90)
        v2.addWidget(self.lst_etat)
        h = QHBoxLayout()
        self.bt_dl_maj = QPushButton("Télécharger les données manquantes")
        self.bt_dl_maj.setToolTip("Télécharge sur la ZIP + périmètre du projet les données du modèle encore absentes "
                                  "du dossier de mission (ou en échec au dernier téléchargement). Rien n'est écrasé.")
        self.bt_dl_maj.clicked.connect(self._telecharger_projet)
        h.addWidget(self.bt_dl_maj)
        self.ck_completer_apres = QCheckBox("puis compléter le projet")
        self.ck_completer_apres.setChecked(True)
        h.addWidget(self.ck_completer_apres)
        h.addStretch(1)
        v2.addLayout(h)
        h = QHBoxLayout()
        self.bt_aepe = QPushButton("Compléter les données sur l'emprise de l'AEPE…")
        self.bt_aepe.setToolTip(
            "Quand l'AEPE dessinée (et les cartes calées dessus) dépasse la zone téléchargée (ZIP + périmètre) : "
            "les données des cartes du projet sont téléchargées à nouveau sur l'EMPRISE DE L'AEPE (AEPE et cartes "
            "principales des mises en page, + 0,5 km), sans recréer ni fermer le projet. Une donnée qui couvre déjà "
            "cette emprise est conservée ; les autres sont remplacées dans leur fichier. Couche du consultant, ZVI et "
            "données déposées à la main jamais touchées. Ensuite : couches rechargées, calculs refaits.")
        self.bt_aepe.clicked.connect(self._completer_aepe)
        h.addWidget(self.bt_aepe)
        h.addStretch(1)
        v2.addLayout(h)
        v.addWidget(g)

        g = QGroupBox("Mettre à jour le projet")
        grille = QFormLayout(g)
        self.boutons_maj = []
        for txt, fonction, aide in (
                ("Compléter le projet", "completer_projet",
                 "Ajoute les couches dont la donnée est arrivée après la création, avec leurs calculs."),
                ("Recalculer avec les aires d'étude", "mettre_a_jour_calculs",
                 "À lancer après saisie ou modification des aires : relief, points haut / bas, villes-carrefours "
                 "et temps d'accès, étiquettes de routes, statistiques par aire (tableaux 2-3-06 et 2-3-07) ; "
                 "étiquettes limitées aux aires."),
                ("Labels des communes", "actualiser_labels_communes",
                 "Tableau de la carte 2-3-05 (listes de référence et Atlas des patrimoines).")):
            b = QPushButton(txt)
            b.setMinimumWidth(210)
            b.setToolTip(aide)
            b.clicked.connect(lambda _=False, fn=fonction: self._lancer_maj(fn))
            l = QLabel(aide)
            l.setWordWrap(True)
            l.setStyleSheet("color: #555;")
            grille.addRow(b, l)
            self.boutons_maj.append(b)
        b = QPushButton("Mettre à jour depuis le modèle…")
        b.setMinimumWidth(210)
        aide = ("Applique au projet les changements faits dans le modèle depuis la création du projet (styles, noms "
                "et sources de couches, thèmes, mises en page, variables, cartes ajoutées) : vous choisissez "
                "lesquels ; le reste du projet n'est pas touché.")
        b.setToolTip(aide)
        b.clicked.connect(self._maj_depuis_modele)
        l = QLabel(aide)
        l.setWordWrap(True)
        l.setStyleSheet("color: #555;")
        grille.addRow(b, l)
        self.boutons_maj.append(b)
        note = QLabel("Chaque mise à jour écrit de nouveaux fichiers datés (les anciens restent dans le dossier). "
                      "Enregistrez ensuite le projet.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #555;")
        grille.addRow(note)
        v.addWidget(g)
        v.addStretch(1)
        return page

    def _onglet_change(self, i):
        creer = i == 0
        self.bt_go.setVisible(creer)
        self.bt_relancer.setVisible(creer)
        if not creer:
            self._rafraichir_maj()

    def _rafraichir_maj(self):
        from .mise_a_jour import etat_projet
        self.etat_maj, err = etat_projet()
        self.lst_etat.clear()
        actif = self.etat_maj is not None
        for b in self.boutons_maj + [self.bt_dl_maj, self.bt_aepe]:
            b.setEnabled(actif and not self.en_cours)
        if not actif:
            for w in (self.lb_modele, self.lb_racine, self.lb_zip, self.lb_aires):
                w.setText("")
            self.lb_projet.setText(err or "Aucun projet de mission EPES ouvert.")
            return
        e = self.etat_maj
        self.lb_projet.setText(e["projet"])
        txt = "%s – v%s" % (e["modele"], e["version_projet"] or "?")
        if e["version_plugin"] and e["version_projet"] != e["version_plugin"]:
            txt += "   (modèle disponible : v%s – « Mettre à jour depuis le modèle »)" % e["version_plugin"]
        self.lb_modele.setText(txt)
        self.lb_racine.setText(e["racine"])
        txt = "%s + %s km" % (e["zip"].name() if e["zip"] else "ZIP introuvable", e["tampon_km"] or "?")
        complement = QgsExpressionContextUtils.projectScope(QgsProject.instance()).variable("epes_emprise_telechargement")
        if complement:
            txt += " ; données complétées sur l'emprise de l'AEPE : %s" % complement
        self.lb_zip.setText(txt)
        self.lb_aires.setText("non dessinées" if not e["aires"] else
                              "%d aire(s) ; emprise des calculs : %s%s" % (e["aires"], e["emprise"],
                                                                          " (provisoire)" if e["provisoire"] else ""))
        ordre = {"à": 0, "f": 1, "d": 2, "c": 3, "s": 4}
        for nom, statut in sorted(e["couches"], key=lambda x: (ordre.get(x[1][0], 4), x[0])):
            if statut == "dans le projet":
                continue
            it = QListWidgetItem("%s – %s" % (nom, statut))
            if "à ajouter" in statut:
                it.setForeground(Qt.darkGreen)
            self.lst_etat.addItem(it)
        n = sum(1 for _, s in e["couches"] if s == "dans le projet")
        self.lst_etat.insertItem(0, QListWidgetItem("%d couche(s) du modèle dans le projet ; %d autre(s) ci-dessous"
                                                    % (n, len(e["couches"]) - n)))

    def _lancer_maj(self, fonction):
        from . import mise_a_jour
        self.journal.clear()
        self.log("%s…" % {"completer_projet": "Complétion du projet",
                          "mettre_a_jour_calculs": "Recalcul avec les aires d'étude",
                          "mettre_a_jour_statistiques": "Statistiques par aire d'étude",
                          "actualiser_labels_communes": "Labels des communes"}.get(fonction, fonction))
        self._occupe(True)
        try:
            ok, msgs = getattr(mise_a_jour, fonction)()
        except Exception as e:
            ok, msgs = False, ["Erreur : %s" % e]
        finally:
            self._occupe(False)
        for m in msgs:
            self.log(m)
        if not ok:
            QMessageBox.warning(self, "EPES", msgs[0] if msgs else "Mise à jour impossible.")
        self._rafraichir_maj()

    def _maj_depuis_modele(self):
        from . import actualiser as ac
        from .dialogue_maj import DialogueMajModele
        self.journal.clear()
        self.log("Mise à jour depuis le modèle : comparaison du projet et du modèle…")
        analyse, err = ac.analyser()
        if err:
            self.log(err)
            return self._erreur(err)
        for m in analyse:
            n = sum(1 for p in m["propositions"] if p["applicable"])
            self.log("%s : %s" % (m["libelle"], "%d changement(s) applicable(s)" % n if n else "aucun changement à appliquer"))
        dlg = DialogueMajModele(analyse, self)
        if dlg.exec_() != QDialog.Accepted:
            self.log("Annulé : rien n'a été modifié.")
            return
        choix = dlg.choix()
        self._occupe(True)
        try:
            for m in analyse:
                ids = choix.get(m["dossier"], [])
                if not ids:
                    continue
                self.log("— %s" % m["libelle"])
                for ligne in m["actualiseur"].appliquer(ids, dlg.ck_copie.isChecked(), dlg.ck_completer.isChecked()):
                    self.log("   " + ligne)
            self.log("Mise à jour terminée. Pensez à enregistrer le projet.")
        except Exception as e:
            self.log("ERREUR : %s" % e)
            QMessageBox.critical(self, "EPES", "Erreur pendant la mise à jour :\n%s" % e)
        finally:
            self._occupe(False)
        self._rafraichir_maj()

    # -------------------------------------------- compléter les données sur l'emprise de l'AEPE (0.6.1)
    def _completer_aepe(self):
        import datetime
        import shutil
        from . import completer as cp
        from . import emprise_aepe as ea
        from . import mise_a_jour as mj
        p = QgsProject.instance()
        c = mj._contexte(p)
        if isinstance(c, str):
            return self._erreur(c)
        dc, cfg, conf, racine, couches = c
        g = ea.aepe(p, couches, cfg)
        if g is None:
            return self._erreur("AEPE introuvable : dessinez l'aire d'étude paysagère éloignée (couche des aires "
                                "d'étude, « ae » = AEPE) avant de compléter les données sur son emprise.\n\n"
                                "Cette fonction concerne les modèles qui ont une AEPE (Paysage).")
        rect = ea.emprise_cartes(p, g)
        modeles = cp.modeles_du_projet(p, ms.dossier_modeles()) or [dc]
        nomenc, a_decocher = set(), set()
        for d in modeles:
            codes, _ = cp.selection_projet(p, d)
            nomenc |= cm.nomenclatures(d, codes if codes else [x["code"] for x in cm.cartes(d)])
            try:
                with open(os.path.join(d, "extraction.json"), encoding="utf-8") as f:
                    a_decocher |= set(json.load(f).get("a_decocher", []) or [])
            except (OSError, ValueError):
                pass
        nomenc -= a_decocher           # ex. RGE ALTI 5 m du Paysage éolien (relief : BD ALTI 25 m)
        plafonds = ex.plafonds_tampon(ms.dossier_modeles())
        self.sources = ex.sources_disponibles()
        candidats = [s for s in self.sources if s["groupe"] != "Tables" and s["nomenclature"] in nomenc
                     and s["nomenclature"] not in plafonds]
        absentes, a_refaire, couvertes = [], [], []
        for s in candidats:
            cible = ex.fichier_cible(racine, s)
            if not os.path.exists(cible):
                absentes.append(s)
            elif ea.couvre(cible, s["nomenclature"], rect) or ea.deja_couverte(p, s["nomenclature"], rect):
                couvertes.append(s)
            else:
                a_refaire.append(s)
        taille = "%.1f × %.1f km" % (rect.width() / 1000.0, rect.height() / 1000.0)
        self.journal.clear()
        self.log("Compléter les données sur l'emprise de l'AEPE : AEPE et cartes principales (%s) + %s km"
                 % (taille, ea.MARGE_KM))
        for s in couvertes:
            self.log("   = %s : couvre déjà l'emprise, conservée" % s["nom"])
        if not absentes and not a_refaire:
            self.log("Toutes les données des cartes couvrent déjà l'emprise de l'AEPE : rien à télécharger.")
            QMessageBox.information(self, "EPES", "Toutes les données des cartes couvrent déjà l'emprise de l'AEPE.")
            return True

        def liste(l):
            return "\n".join("  - %s" % s["nom"] for s in l[:15]) + ("\n  … (%d de plus)" % (len(l) - 15) if len(l) > 15 else "")
        texte = ("Téléchargement sur l'EMPRISE DE L'AEPE : AEPE et cartes principales (%s), + %s km.\n\n"
                 % (taille, ea.MARGE_KM))
        if a_refaire:
            texte += ("Données présentes qui ne couvrent pas toute l'emprise, REMPLACÉES par un nouveau "
                      "téléchargement (%d) :\n%s\n\n" % (len(a_refaire), liste(a_refaire)))
        if absentes:
            texte += "Données absentes, téléchargées puis ajoutées au projet (%d) :\n%s\n\n" % (len(absentes), liste(absentes))
        texte += ("Conservées (couvrent déjà l'emprise) : %d.\nLe projet reste ouvert. La couche du consultant, la "
                  "ZVI et les données déposées à la main ne sont pas touchées. Ensuite : couches rechargées et "
                  "calculs refaits (relief, villes-carrefours, étiquettes, statistiques).\n\nContinuer ?" % len(couvertes))
        if QMessageBox.question(self, "EPES – emprise de l'AEPE", texte) != QMessageBox.Yes:
            return False
        # rasters (MNT) : la couche ouverte est détachée de son fichier (copie .ancien_<date>) le temps du
        # téléchargement ; un raster hors projet est mis de côté et remis en place si le téléchargement échoue
        date = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        self.mis_de_cote, self.detaches = {}, {}
        for s in list(a_refaire):
            cible = ex.fichier_cible(racine, s)
            if not cible.lower().endswith(".tif"):
                continue
            lyrs = ea.couches_du_fichier(p, cible)
            try:
                if not lyrs:
                    self.mis_de_cote[cible] = ex.mettre_de_cote(cible)
                    continue
                sauve = "%s.ancien_%s" % (cible, date)
                shutil.copy2(cible, sauve)
                for l in lyrs:
                    l.setDataSource(sauve, l.name(), "gdal")
                QgsApplication.processEvents()
                if ex.supprimer(cible):
                    self.detaches[cible] = (sauve, [l.id() for l in lyrs])
                    continue
                for l in lyrs:
                    l.setDataSource(cible, l.name(), "gdal")
                raise OSError("fichier verrouillé")
            except OSError as e:
                self.log("   %s : non remplacé (%s ; fermez les autres logiciels qui l'utilisent ou attendez la "
                         "fin de la synchronisation OneDrive, puis relancez)" % (s["nom"], e))
                a_refaire.remove(s)
        if not absentes and not a_refaire:
            return False
        try:
            emprise = ea.polygone_temporaire(rect)
        except Exception as e:
            return self._erreur("Emprise de téléchargement impossible à préparer : %s" % e)
        self.forcer = {s["nomenclature"] for s in a_refaire}
        self.recalculer = False
        self.mode = "aepe"
        self.zip_prov = "ogr"
        self.contexte = {"racine": racine, "rect": rect, "absentes": absentes, "a_refaire": a_refaire,
                         "debut": datetime.datetime.now().timestamp() - 2}
        self.completer_apres = False
        self.zone_libelle = "l'emprise de l'AEPE (%s + %s km)" % (taille, ea.MARGE_KM)
        return self._lancer_extraction(emprise, ea.MARGE_KM, racine, absentes + a_refaire, "Emprise AEPE")

    def _apres_aepe(self):
        """Après le téléchargement sur l'emprise de l'AEPE : rasters rebranchés, couches rechargées, dérivations,
        couches nouvelles ajoutées (Compléter), calculs refaits."""
        import shutil
        from . import emprise_aepe as ea
        from . import mise_a_jour as mj
        p = QgsProject.instance()
        c = self.contexte
        racine = c["racine"]
        for cible, (sauve, ids) in getattr(self, "detaches", {}).items():
            if not os.path.exists(cible):
                shutil.copy2(sauve, cible)
                self.log("%s : nouveau téléchargement en échec, ancien fichier remis en place" % os.path.basename(cible))
            else:
                self.log("%s : remplacé (ancien fichier gardé : %s)" % (os.path.basename(cible), os.path.basename(sauve)))
            for i in ids:
                l = p.mapLayer(i)
                if l is not None:
                    l.setDataSource(cible, l.name(), "gdal")
        self.detaches = {}
        remplacees = [ex.fichier_cible(racine, s) for s in c["a_refaire"]]
        for cible in remplacees:
            if not cible.lower().endswith(".tif"):
                ea.recharger(p, cible)
        try:
            for m in mj.refaire_derivations(p, {s["nomenclature"] for s in c["a_refaire"]}):
                self.log(m)
            arrivees = [s for s in c["absentes"] if os.path.exists(ex.fichier_cible(racine, s))]
            if arrivees:
                self.log("Ajout au projet des données arrivées (%d)…" % len(arrivees))
                ok, msgs = mj.completer_projet()
                for m in msgs:
                    self.log(m)
            self.log("Recalcul avec les aires d'étude…")
            ok, msgs = mj.mettre_a_jour_calculs()
            for m in msgs:
                self.log(m)
            ea.noter(p, c["rect"])
            recues = [s["nomenclature"] for s in c["absentes"] + c["a_refaire"]
                      if os.path.exists(ex.fichier_cible(racine, s))
                      and os.path.getmtime(ex.fichier_cible(racine, s)) >= c["debut"]]
            ea.noter_emprises(p, recues, c["rect"])
            self.log("Données complétées sur l'emprise de l'AEPE. Pensez à enregistrer le projet.")
        except Exception as e:
            self.log("ERREUR : %s" % e)
            QMessageBox.critical(self, "EPES", "Erreur après le téléchargement :\n%s" % e)
        finally:
            self.mode = None
            self._occupe(False)
            self._rafraichir_maj()

    def _telecharger_projet(self):
        e = getattr(self, "etat_maj", None)
        if not e or e["zip"] is None:
            return self._erreur("Projet de mission introuvable (ZIP absente).")
        # l'onglet « Créer » sert de moteur : on y reporte la mission du projet ouvert
        i = self.cb_modele.findData(e["dossier_modele"])
        if i >= 0:
            self.cb_modele.setCurrentIndex(i)
        self._poser_zip(e["zip"])
        self.le_distance.setText(str(e["tampon_km"] or ""))
        self.fw_racine.setFilePath(e["racine"])
        self._marquer_presentes()
        self.completer_apres = self.ck_completer_apres.isChecked()
        self.telecharger_seulement()

    def log(self, m):
        self.journal.appendPlainText(m)
        QgsApplication.processEvents()

    # ----------------------------------------------------------- modèles
    def _charger_modeles(self):
        self.cb_modele.blockSignals(True)
        self.cb_modele.clear()
        self.source_modeles = ms.etat(rafraichir=True)
        ms.appliquer_sources(self.source_modeles)     # avant les sources supplémentaires des modèles
        dm = self.source_modeles["dossier_modeles"]
        self._afficher_source()
        if os.path.isdir(dm):
            for d in sorted(os.listdir(dm)):
                chemin = os.path.join(dm, d)
                if os.path.exists(os.path.join(chemin, "couches.json")):
                    self.cb_modele.addItem(self._libelle(chemin, d), chemin)
        autre = self.reglages.value(CLE_REGLAGES + "autre_modele", "")
        if autre and os.path.exists(os.path.join(autre, "couches.json")):
            self.cb_modele.addItem(self._libelle(autre, os.path.basename(autre)) + " (dossier externe)", autre)
        self.cb_modele.addItem("À la carte (choisir les cartes)", A_LA_CARTE)
        self.cb_modele.addItem("À la donnée (choisir les données)", A_LA_DONNEE)
        self.cb_modele.blockSignals(False)
        self._charger_cartes()
        self._modele_change()

    def _modeles(self):
        """Dossiers de composants proposés (liste des modèles, sans « À la carte » ni « À la donnée »)."""
        return [self.cb_modele.itemData(i) for i in range(self.cb_modele.count())
                if self.cb_modele.itemData(i) not in (A_LA_CARTE, A_LA_DONNEE)]

    def _a_la_donnee(self):
        return self.cb_modele.currentData() == A_LA_DONNEE

    def _appliquer_mode(self):
        """« À la donnée » : téléchargement des données cochées seulement (ni projet, ni carte, ni style) ;
        sinon la fenêtre habituelle."""
        seul = self._a_la_donnee()
        carte = self.cb_modele.currentData() == A_LA_CARTE      # 0.6.10 : ajout au projet en cours
        libre = not getattr(self, "en_cours", False)
        self.onglets_choix.setTabEnabled(0, not seul)
        if seul:
            self.onglets_choix.setCurrentIndex(1)
        for w in (self.le_nom, self.le_client):
            w.setEnabled(libre and not seul)
        self.fw_sortie.setEnabled(libre and not seul and not carte)
        vue = self._entree_vue()
        self.fw_zip.setEnabled(libre and not vue)
        self.rb_zip.setEnabled(libre)
        self.rb_vue.setEnabled(libre and self.canevas is not None)
        # 0.6.13 : « À la carte » et « À la donnée » ajoutent au projet en cours, sur la ZIP ou la vue de la carte ;
        # la création d'un projet de modèle demande la ZIP ; « Télécharger seulement » n'a pas de sens « À la carte »
        self.bt_go.setText("Ajouter au projet en cours" if (carte or seul) else "Créer le projet")
        self.bt_go.setEnabled(libre and (carte or seul or not vue))
        self.bt_go.setToolTip(
            "Télécharge les données cochées absentes de la mission, puis les affiche dans le projet en cours avec leur "
            "style (style du modèle EPES qui utilise la donnée)." if seul else
            "La création d'un projet de modèle demande la ZIP : choisissez « Fichier ZIP » dans « Entrée », ou "
            "« À la carte » pour ajouter des cartes sur la vue de la carte." if vue and not carte else "")
        self.bt_go.setDefault(True)
        self.bt_donnees_cartes.setEnabled(not seul)
        self.lb_note.setText(NOTE_DONNEES if seul else NOTE_CARTE if carte else NOTE_CREATION)
        self.bt_relancer.setDefault(False)
        self.bt_relancer.setText("Télécharger seulement")
        self.bt_relancer.setEnabled(libre and not carte)
        self.bt_relancer.setToolTip(
            "« À la carte » : les cartes sont ajoutées au projet en cours avec leurs données (bouton « Ajouter au "
            "projet en cours »)." if carte else
            "Télécharge les données cochées dans le dossier de la mission, sans les afficher ni créer de projet. Les "
            "données présentes ne sont pas écrasées." if seul else
            "Relancer les téléchargements manquants : télécharge seulement les données cochées encore absentes (ou en "
            "échec), sans créer de projet. Les données présentes ne sont pas écrasées.")

    def _charger_cartes(self):
        """Onglet Cartes : un nœud par modèle, une case par carte. Sources supplémentaires de tous les modèles
        ajoutées à la liste des données (une carte d'un autre modèle peut en avoir besoin)."""
        self.arbre_cartes.blockSignals(True)
        self.arbre_cartes.clear()
        self.cfg_extraction = {}
        for d in self._modeles():
            try:
                with open(os.path.join(d, "extraction.json"), encoding="utf-8") as f:
                    e = json.load(f)
            except Exception:
                e = {}
            self.cfg_extraction[d] = e
            ex.ajouter_sources(e.get("sources_supplementaires", []))
            ex.ajouter_tables(e.get("tables_supplementaires", []))
            top = QTreeWidgetItem(["%s – %d cartes" % (cm.libelle_affiche(d), len(cm.cartes(d)))])
            top.setFlags(top.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsAutoTristate)
            top.setData(0, Qt.UserRole, (d, None))
            for c in cm.cartes(d):
                it = QTreeWidgetItem(["%s – %s" % (c["code"], c["titre"])])
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                it.setData(0, Qt.UserRole, (d, c["code"]))
                it.setCheckState(0, Qt.Unchecked)
                top.addChild(it)
            self.arbre_cartes.addTopLevelItem(top)
        self.arbre_cartes.blockSignals(False)
        self.sources = ex.sources_disponibles()

    def _items_cartes(self):
        for i in range(self.arbre_cartes.topLevelItemCount()):
            top = self.arbre_cartes.topLevelItem(i)
            for j in range(top.childCount()):
                yield top, top.child(j)

    def cartes_cochees(self):
        """{dossier du modèle: [codes cochés]} dans l'ordre des modèles et des cartes."""
        res = {}
        for top, it in self._items_cartes():
            if it.checkState(0) == Qt.Checked:
                d, code = it.data(0, Qt.UserRole)
                res.setdefault(d, []).append(code)
        return res

    def _cocher_cartes(self, mode):
        modele = self.cb_modele.currentData()
        self.arbre_cartes.blockSignals(True)
        for top, it in self._items_cartes():
            d, _ = it.data(0, Qt.UserRole)
            it.setCheckState(0, Qt.Checked if mode == "modele" and d == modele else Qt.Unchecked)
        for i in range(self.arbre_cartes.topLevelItemCount()):
            top = self.arbre_cartes.topLevelItem(i)
            top.setExpanded(top.data(0, Qt.UserRole)[0] == modele)
        self.arbre_cartes.blockSignals(False)
        self._cartes_changees()

    def _carte_cochee(self, *a):
        if not getattr(self, "_maj_cartes", False):
            self._maj_cartes = True
            try:
                self._cartes_changees()
            finally:
                self._maj_cartes = False

    def _cartes_changees(self):
        """Données cochées d'office = données des cartes cochées (tous modèles confondus)."""
        choix = self.cartes_cochees()
        self.nomenc_modele, self.nomenc_decochees = set(), set()
        for d, codes in choix.items():
            e = self.cfg_extraction.get(d, {})
            self.nomenc_modele |= cm.nomenclatures(d, codes)      # a_cocher compris, limité aux cartes retenues
            self.nomenc_decochees |= set(e.get("a_decocher", []))
        self.nomenc_modele -= self.nomenc_decochees    # données remplacées par une autre source (ex. BD ALTI)
        self.nb_cartes = (sum(len(v) for v in choix.values()), len(choix))
        self._cocher("modele")
        self._marquer_presentes()
        self._trier_donnees()
        self._resumer_donnees()

    def _trier_donnees(self):
        """Onglet Données : les données cochées (celles des cartes) en tête de liste, puis tri par source."""
        lst = self.lst_sources
        lst.blockSignals(True)
        items = [lst.takeItem(0) for _ in range(lst.count())]
        # 0.6.14 : cochées en tête, puis par source et par nom (ordre alphabétique sans tenir compte des accents)
        items.sort(key=lambda it: (0 if it.checkState() == Qt.Checked else 1, self._cle_tri(it.text())))
        for it in items:
            lst.addItem(it)
        lst.scrollToTop()
        lst.blockSignals(False)

    def _resumer_donnees(self, *a):
        """Résumé visible dans les deux onglets : données cochées, à télécharger / déjà présentes."""
        a_tel = pres = 0
        for i in range(self.lst_sources.count()):
            it = self.lst_sources.item(i)
            if it.checkState() == Qt.Checked:
                if "déjà présente" in it.text():
                    pres += 1
                else:
                    a_tel += 1
        n, m = getattr(self, "nb_cartes", (0, 0))
        # une ligne courte (0.6.4) : pas de retour à la ligne, la fenêtre n'a plus besoin de défiler
        donnees = "%d donnée(s) : %d à télécharger, %d déjà présente(s)" % (a_tel + pres, a_tel, pres)
        self.lb_cartes.setText(("%d carte(s) · " % n if n else "Aucune carte cochée · ") + donnees)
        self.lb_cartes.setToolTip(self.lb_cartes.text())
        self.lb_donnees.setText(donnees)
        self.lb_donnees.setToolTip(donnees + " — les données cochées sont placées en tête de liste")

    @staticmethod
    def _libelle(chemin, defaut):
        try:
            with open(os.path.join(chemin, "projet.json"), encoding="utf-8") as f:
                v = json.load(f).get("variables", {})
            return "%s – v%s" % (cm.libelle_affiche(chemin), v.get("epes_modele_version", "?"))
        except Exception:
            return defaut

    def _afficher_source(self):
        """Ligne courte sous la liste des modèles ; le détail (versions, raison, dossier) est dans l'infobulle."""
        e = self.source_modeles
        meta = e.get("meta") or {}
        so = e.get("sources") or {}
        details = ["Source des modèles : " + e["texte"]]
        if e["publie"]:
            m = meta.get("modeles", {})
            details.append("Modèles : " + ", ".join("%s v%s" % (cm.libelle_affiche(os.path.join(e["dossier_modeles"], v)),
                                                              m[v].get("version", "?"))
                                                   for v in sorted(m)))
            txt = "Source : publication du %s" % ms._date(meta.get("publie_le"))
        else:
            txt = "<span style='color:#b35900'>Source : copie interne du plugin</span>"
        if so:
            txt += " · %d sources" % so["nombre"]
            details.append("%d sources de téléchargement %s" % (so["nombre"], "publiées" if so["origine"] == "publiees"
                                                                  else "de la copie interne"))
        if so.get("ignorees"):
            txt += " · <span style='color:#b35900'>%d ignorée(s)</span>" % len(so["ignorees"])
            details.append("Sources ignorées : " + " ; ".join(so["ignorees"]))
        details.append("Dossier de publication : " + e["dossier_publication"])
        self.lb_source.setText("<small>%s · <a href='changer'>changer…</a></small>" % txt)
        self.lb_source.setToolTip("\n".join(details))

    def _changer_source(self, _lien=None):
        e = self.source_modeles
        bm = QMessageBox(self)
        bm.setWindowTitle("EPES – source des modèles")
        bm.setText("Les modèles sont lus dans le dossier de publication partagé :\n%s\n\n%s"
                   % (e["dossier_publication"], ("Publication utilisée : " + e["texte"]) if e["publie"] else
                      "Publication non utilisée : " + e["raison"]))
        b_choisir = bm.addButton("Choisir le dossier…", QMessageBox.ActionRole)
        b_defaut = bm.addButton("Dossier par défaut", QMessageBox.ActionRole)
        interne = ms.forcer_interne()
        b_interne = bm.addButton("Utiliser la publication" if interne else "Forcer la copie interne",
                                 QMessageBox.ActionRole)
        bm.addButton(QMessageBox.Close)
        bm.exec_()
        c = bm.clickedButton()
        if c == b_choisir:
            d = QFileDialog.getExistingDirectory(self, "Dossier de publication (9-PUBLICATION)", e["dossier_publication"])
            if not d:
                return
            if not os.path.exists(os.path.join(d, "publication.json")):
                QMessageBox.warning(self, "EPES", "Ce dossier ne contient pas de publication (publication.json absent).")
                return
            ms.definir_dossier_publication(d)
        elif c == b_defaut:
            ms.definir_dossier_publication("")
        elif c == b_interne:
            ms.definir_forcer_interne(not interne)
        else:
            return
        self._charger_modeles()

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
            if self.cb_modele.currentData() in (None, A_LA_CARTE, A_LA_DONNEE):
                raise ValueError("pas de modèle")
            with open(os.path.join(self.cb_modele.currentData(), nom), encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {} if nom.endswith(("projet.json", "derivations.json", "extraction.json")) else []

    @staticmethod
    def _cle_tri(texte):
        """Clé de tri « Source – Nom » : minuscules, sans accents, sans la mention entre parenthèses ajoutée."""
        t = texte.split("   (")[0]
        t = "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c)).lower()
        source, _, nom = t.partition(" – ")
        return (source, nom)

    @staticmethod
    def _libelle_donnee(s):
        """Onglet Données (0.6.13) : « Source – Nom de la donnée » (ex. « IGN – Routes »), sans le thème.
        0.6.14 : la source déjà écrite dans le nom n'est pas répétée (« RTE - Lignes aériennes » → « RTE – Lignes
        aériennes », « Éolien - Mâts (Géorisques) » → « Géorisques – Éolien - Mâts »)."""
        src = s.get("source") or ex.source_affichee(s)
        nom = s["nom"].strip()
        e = re.escape(src)
        nom = re.sub(r"^%s\s*[-–—:]\s*" % e, "", nom, flags=re.I)          # « RTE - … », « INPN - … »
        nom = re.sub(r"\s*\(%s\)$" % e, "", nom, flags=re.I)               # « … (Géorisques) »
        return "%s – %s" % (src, nom or s["nom"])

    def _modele_change(self, *a):
        def cle(s):
            return (s["groupe"], s["index"], s["nomenclature"], s["nom"])
        actuelles = [cle(self.lst_sources.item(i).data(Qt.UserRole)) for i in range(self.lst_sources.count())]
        if sorted(actuelles, key=str) != sorted((cle(s) for s in self.sources), key=str):  # sources changées
            self.lst_sources.clear()
            for s in sorted(self.sources, key=lambda s: self._cle_tri(self._libelle_donnee(s))):   # par source (0.6.14)
                it = QListWidgetItem(self._libelle_donnee(s))
                it.setData(Qt.UserRole, s)
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                it.setCheckState(Qt.Unchecked)
                self.lst_sources.addItem(it)
        # cartes du modèle cochées d'office (« À la carte », « À la donnée » : aucune) ; les données suivent les cartes
        self._cocher_cartes("modele")
        self._proposer_sortie()
        self._appliquer_mode()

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
            base = self._libelle_donnee(s)
            fl = it.flags()
            if present and (etat.get(s["nom"]) == "echec" or ex.fichier_douteux(cible)):
                self.douteux.add(s["nomenclature"])
                it.setText(base + "   (fichier incomplet, vide ou illisible : cocher pour le relancer)")
                it.setFlags(fl | Qt.ItemIsUserCheckable)
                it.setCheckState(Qt.Unchecked)
            elif present and self._a_la_donnee():
                it.setText(base + "   (déjà présente : pas de nouveau téléchargement)")
                it.setFlags(fl | Qt.ItemIsUserCheckable)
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
                if st in ("echec", "ignore") and not decochee and s["nomenclature"] in self.nomenc_modele:
                    it.setCheckState(Qt.Checked)        # relancée seulement si les cartes cochées en ont besoin
                elif decochee:
                    it.setCheckState(Qt.Unchecked)

    # ------------------------------------------------------- entrée : ZIP ou vue de la carte (0.6.11)
    def _entree_vue(self):
        return hasattr(self, "rb_vue") and self.rb_vue.isChecked()

    def _vue_l93(self):
        """Rectangle de la vue actuelle de la carte QGIS, en Lambert 93 (ou None)."""
        if self.canevas is None:
            return None
        rect = QgsRectangle(self.canevas.extent())
        crs = self.canevas.mapSettings().destinationCrs()
        if rect.isEmpty() or not rect.isFinite():
            return None
        if crs.isValid() and crs != L93:
            try:
                tr = QgsCoordinateTransform(crs, L93, QgsProject.instance())
                rect = tr.transformBoundingBox(rect)
            except Exception:
                return None
        return rect if rect.isFinite() and not rect.isEmpty() else None

    def _afficher_vue(self, *a):
        if not self._entree_vue():
            return
        r = self._vue_l93()
        self.lb_vue.setText(("%.1f × %.1f km (Lambert 93), lue au lancement" % (r.width() / 1000.0, r.height() / 1000.0)
                             ).replace(".", ",") if r is not None else "vue de la carte illisible")
        self.lb_vue.setToolTip("" if r is None else "Lambert 93 : X %.0f – %.0f, Y %.0f – %.0f" % (
            r.xMinimum(), r.xMaximum(), r.yMinimum(), r.yMaximum()))

    def _entree_change(self, *a):
        vue = self._entree_vue()
        for w in (self.lb_zip, self.fw_zip):
            w.setVisible(not vue)
        for w in (self.lb_vue_titre, self.lb_vue):
            w.setVisible(vue)
        self.lb_distance.setText("Marge autour de la vue (km) :" if vue else "Périmètre autour de la ZIP (km) :")
        self.le_distance.setPlaceholderText(("vide = %s km (minimum)" % ex.DISTANCE_MIN_KM).replace(".", ",") if vue
                                            else "saisie libre, en km (ex. 20)")
        self._afficher_vue()
        if hasattr(self, "bt_go"):
            self._appliquer_mode()

    def _entree_vue_couche(self, km):
        """Polygone temporaire (L93) = vue actuelle de la carte : entrée de l'extracteur à la place de la ZIP."""
        from .emprise_aepe import polygone_temporaire
        r = self._vue_l93()
        if r is None:
            return None, "La vue de la carte QGIS est illisible : zoomez sur la zone voulue puis relancez."
        larg, haut = r.width() / 1000.0 + 2 * km, r.height() / 1000.0 + 2 * km
        if max(larg, haut) > VUE_LARGE_KM and QMessageBox.question(
                self, "EPES", ("La zone à télécharger fait environ %.0f × %.0f km (vue + marge) : le téléchargement "
                               "peut être long et volumineux.\n\nContinuer ?") % (larg, haut)) != QMessageBox.Yes:
            return None, ""
        try:
            chemin = polygone_temporaire(r)
        except Exception as e:
            return None, "Emprise de la vue non écrite : %s" % e
        couche = QgsVectorLayer(chemin + "|layername=emprise_aepe", "emprise_vue", "ogr")
        if not couche.isValid():
            return None, "Emprise de la vue illisible : %s" % chemin
        # écrit dans le journal après son effacement (telecharger_seulement)
        self.msg_emprise = ("Emprise : vue de la carte QGIS, %s × %s km + marge %s km (Lambert 93 : X %.0f – %.0f, "
                            "Y %.0f – %.0f)." % (("%.1f" % (r.width() / 1000.0)).replace(".", ","),
                                                 ("%.1f" % (r.height() / 1000.0)).replace(".", ","),
                                                 ("%g" % km).replace(".", ","),
                                                 r.xMinimum(), r.xMaximum(), r.yMinimum(), r.yMaximum()))
        return couche, None

    def _enregistrer_emprise_vue(self, couche, racine):
        """Copie du rectangle de la vue dans <mission>/4-DATA VECTEUR/Projet/emprise_carte_qgis_<date>.gpkg."""
        d = os.path.join(racine, "4-DATA VECTEUR", "Projet")
        chemin = os.path.join(d, "%s_%s.gpkg" % (COUCHE_EMPRISE_VUE, time.strftime("%Y%m%d_%H%M%S")))
        try:
            os.makedirs(d, exist_ok=True)
            opts = QgsVectorFileWriter.SaveVectorOptions()
            opts.driverName, opts.layerName = "GPKG", COUCHE_EMPRISE_VUE
            res = QgsVectorFileWriter.writeAsVectorFormatV3(couche, chemin, QgsProject.instance().transformContext(), opts)
            if res[0] != QgsVectorFileWriter.NoError:
                raise RuntimeError(res[1])
        except Exception as e:
            return None, "Emprise de la vue non enregistrée dans la mission : %s" % e
        lyr = QgsVectorLayer(chemin + "|layername=" + COUCHE_EMPRISE_VUE, NOM_EMPRISE_VUE, "ogr")
        if not lyr.isValid():
            return None, "Emprise de la vue illisible : %s" % chemin
        self.msg_emprise_fichier = "Emprise de la vue enregistrée : %s" % chemin
        return lyr, None

    def _masquer_emprise_vue(self, prj, source, km, mises_en_page_avant):
        """« À la carte » sur la vue (0.6.13) : la couche tenant lieu de ZIP est renommée, sans symbole ni étiquette,
        retirée des légendes ; les mises en page ajoutées sont cadrées sur elle (variables de mise en page
        @lyr_zip et @epes_tampon_km, qui priment sur celles du projet). L'AEPE, si elle est dessinée, reste prioritaire."""
        couches = [l for l in prj.mapLayers().values() if l.source() == source]
        for l in couches:
            l.setName(NOM_EMPRISE_VUE)
            l.setRenderer(QgsNullSymbolRenderer())
            l.setLabelsEnabled(False)
            l.triggerRepaint()
        if not couches:
            return
        ids = {l.id() for l in couches}
        nouvelles = [m for m in prj.layoutManager().layouts() if m.name() not in mises_en_page_avant]
        for m in prj.layoutManager().layouts():
            for it in m.items():
                if isinstance(it, QgsLayoutItemLegend) and not it.autoUpdateModel():
                    racine_l = it.model().rootGroup()
                    for n in [n for n in racine_l.findLayers() if n.layerId() in ids]:
                        n.parent().removeChildNode(n)
                    it.updateLegend()
        for m in nouvelles:
            QgsExpressionContextUtils.setLayoutVariable(m, "lyr_zip", couches[0].id())
            QgsExpressionContextUtils.setLayoutVariable(m, "epes_tampon_km", str(km))
            m.refresh()
        sc = QgsExpressionContextUtils.projectScope(prj)
        if str(sc.variable("epes_zip_source") or "") == source:    # projet vide au départ : variables du projet aussi
            QgsExpressionContextUtils.setProjectVariable(prj, "lyr_zip", couches[0].id())
        self.log("%s : couche sans symbole, retirée des légendes ; %d mise(s) en page cadrée(s) sur la vue + %s km "
                 "(sauf AEPE dessinée)." % (NOM_EMPRISE_VUE, len(nouvelles), ("%g" % km).replace(".", ",")))

    def _index_styles(self):
        """{nom de fichier en minuscules: [(dossier du modèle, couche de couches.json)]} dans l'ordre ORDRE_STYLES."""
        modeles = sorted(self._modeles(), key=lambda d: (ORDRE_STYLES.index(os.path.basename(d))
                                                         if os.path.basename(d) in ORDRE_STYLES else 99, d))
        index = {}
        for d in modeles:
            try:
                with open(os.path.join(d, "couches.json"), encoding="utf-8") as f:
                    couches = json.load(f)
            except Exception:
                continue
            for c in couches:
                src = str(c.get("source_racine") or "")
                if not src or not c.get("style") or c.get("origine", "").startswith(("entrée", "gabarit", "flux")):
                    continue
                fichier = os.path.basename(src.split("|")[0].replace("\\", "/")).lower()
                index.setdefault(fichier, []).append((d, c))
        return index

    def _style_du_modele(self, lyr, s, cible, index):
        """Style de la donnée dans les modèles (0.6.13) : couche nommée comme la donnée en priorité, puis la première
        dans l'ordre EIE éolien, EIE PV, Paysage éolien, Paysage PV. Renvoie le libellé du modèle ou None."""
        candidats = index.get(os.path.basename(cible).lower(), [])
        if not candidats:
            return None
        n = s["nomenclature"].lower()
        candidats = sorted(candidats, key=lambda dc: 0 if n in (dc[1].get("cle", "").lower(),
                                                              dc[1].get("nom", "").lower()) else 1)
        from qgis.PyQt.QtXml import QDomDocument
        from .assembleur import RX_JETON
        ids = {l.customProperty("epes_cle"): l.id() for l in QgsProject.instance().mapLayers().values()
               if l.customProperty("epes_cle")}
        for d, c in candidats:
            try:
                with open(os.path.join(d, c["style"]), encoding="utf-8") as f:
                    texte = RX_JETON.sub(lambda m: ids.get(m.group(1), "absente_" + m.group(1)), f.read())
            except Exception:
                continue
            doc = QDomDocument()
            ok = doc.setContent(texte)
            if not (ok[0] if isinstance(ok, tuple) else ok):
                continue
            res = lyr.importNamedStyle(doc)
            if (res[0] if isinstance(res, tuple) else res):
                return "%s (%s)" % (cm.libelle_affiche(d), c.get("nom"))
        return None

    # ------------------------------------------------------- propositions
    def _poser_zip(self, couche):
        """Reporte une couche ZIP déjà chargée (projet ouvert) sans redemander la sous-couche."""
        self.rb_zip.setChecked(True)        # 0.6.11 : la mise à jour du projet ouvert part toujours de sa ZIP
        self.fw_zip.blockSignals(True)
        self.fw_zip.setFilePath(couche.source().split("|")[0])
        self.fw_zip.blockSignals(False)
        self.zip_couche = couche

    def _charger_zip(self, chemin):
        """Couche polygone lue dans le fichier choisi. Renvoie (couche, None) ou (None, message)."""
        if not chemin:
            return None, "Choisissez le fichier de la ZIP."
        if not os.path.isfile(chemin):
            return None, "Fichier de la ZIP introuvable : %s" % chemin
        polys = [d for d in QgsProviderRegistry.instance().querySublayers(chemin)
                 if d.providerKey() == "ogr" and QgsWkbTypes.geometryType(d.wkbType()) == QgsWkbTypes.PolygonGeometry]
        if not polys:
            return None, "Le fichier %s ne contient pas de couche polygone." % os.path.basename(chemin)
        d = polys[0]
        if len(polys) > 1:
            noms = [p.name() for p in polys]
            nom, ok = QInputDialog.getItem(self, "EPES", "Couche de la ZIP dans %s :" % os.path.basename(chemin),
                                           noms, 0, False)
            if not ok:
                return None, "Aucune couche choisie dans %s." % os.path.basename(chemin)
            d = polys[noms.index(nom)]
        nom = os.path.splitext(os.path.basename(chemin))[0] if len(polys) == 1 else d.name()
        couche = QgsVectorLayer(d.uri(), nom, "ogr")
        if not couche.isValid():
            return None, "La ZIP n'est pas lisible : %s" % chemin
        if couche.featureCount() == 0:
            return None, "La ZIP ne contient aucune entité : %s" % chemin
        return couche, None

    def _zip_change(self, *a):
        chemin = self.fw_zip.filePath().strip()
        self.zip_couche = None
        if not chemin or not os.path.isfile(chemin):
            return
        self.reglages.setValue(CLE_REGLAGES + "dossier_zip", os.path.dirname(chemin))
        self.fw_zip.setDefaultRoot(os.path.dirname(chemin))
        couche, msg = self._charger_zip(chemin)
        if couche is None:
            self.log("ZIP : " + msg)
            return
        self.zip_couche = couche
        self.log("ZIP : %s (%d entité(s), %s)" % (couche.source(), couche.featureCount(), couche.crs().authid()))
        d = os.path.dirname(chemin)
        for _ in range(6):  # remonter jusqu'au dossier qui contient « 4-DATA VECTEUR »
            if os.path.isdir(os.path.join(d, "4-DATA VECTEUR")):
                if os.path.normcase(os.path.abspath(self.fw_racine.filePath() or "")) != os.path.normcase(d):
                    self.fw_racine.setFilePath(d)
                break
            parent = os.path.dirname(d)
            if parent == d:
                break
            d = parent

    def code_mission(self):
        """N° de mission : 8 chiffres au début du nom du dossier de mission, sinon ""."""
        nom = os.path.basename(os.path.normpath(self.fw_racine.filePath() or ""))
        m = RX_CODE_MISSION.match(nom)
        return m.group(1) if m else ""

    def _afficher_code(self, *a):
        """Avertit dans le journal si le N° de mission (8 chiffres en tête du dossier) est introuvable."""
        racine = self.fw_racine.filePath()
        if not hasattr(self, "journal"):
            return
        if racine and not self.code_mission() and racine != getattr(self, "_code_signale", None):
            self._code_signale = racine
            self.log("Attention : N° de mission introuvable – le nom du dossier de la mission doit commencer par le "
                     "N° à 8 chiffres (ex. « 10009560 - … »).")

    def _proposer_zip(self, *a):
        """Dossier de mission choisi et ZIP vide : proposer <mission>/4-DATA VECTEUR/Projet/zip.shp s'il existe."""
        racine = self.fw_racine.filePath()
        if not racine or self.fw_zip.filePath().strip():
            return
        z = os.path.join(racine, ZIP_PAR_DEFAUT)
        if os.path.isfile(z):
            self.fw_zip.setFilePath(z)

    def _proposer_sortie(self, *a):
        racine = self.fw_racine.filePath()
        a_la_carte = self.cb_modele.currentData() == A_LA_CARTE
        if self._a_la_donnee() or a_la_carte:         # aucun projet créé : projet en cours
            self.fw_sortie.setFilePath("")
            try:
                self.fw_sortie.lineEdit().setPlaceholderText(
                    "aucun projet créé (« À la donnée »)" if not a_la_carte else "cartes ajoutées au projet en cours")
            except AttributeError:
                pass
            return
        try:
            self.fw_sortie.lineEdit().setPlaceholderText("nom du projet à saisir (…/8-PROJETS QGIS/…qgz)"
                                                         if a_la_carte else "")
        except AttributeError:
            pass
        if racine:
            self.fw_sortie.setDefaultRoot(os.path.join(racine, "8-PROJETS QGIS"))
        if a_la_carte:
            # nom saisi à chaque fois : un nom proposé pour un modèle est retiré, un nom saisi est conservé
            if self.fw_sortie.filePath() and self.fw_sortie.filePath() == getattr(self, "sortie_proposee", None):
                self.fw_sortie.setFilePath("")
            return
        if not racine:
            return
        conf = self._lire_modele("projet.json") or {}
        code = self.code_mission() or "100xxxxx"
        nom = conf.get("nom_projet", "_{code_mission}_projet.qgz").replace("{code_mission}", code)
        self.sortie_proposee = os.path.join(racine, conf.get("dossier_projet", ""), nom)
        self.fw_sortie.setFilePath(self.sortie_proposee)

    # ------------------------------------------------------------ déroulé
    def _erreur(self, m):
        QMessageBox.warning(self, "EPES", m)
        return False

    def _occupe(self, oui, telechargement=False):
        self.en_cours = oui
        for w in (self.bt_go, self.bt_relancer, self.fw_zip, self.rb_zip, self.rb_vue, self.le_distance, self.cb_modele, self.fw_racine, self.fw_sortie,
                  self.lst_sources, self.arbre_cartes):
            w.setEnabled(not oui)
        self.bt_annuler.setEnabled(oui and telechargement)
        for b in getattr(self, "boutons_maj", []) + [getattr(self, x) for x in ("bt_dl_maj", "bt_aepe") if hasattr(self, x)]:
            b.setEnabled(not oui and getattr(self, "etat_maj", None) is not None)
        self.barre.setRange(0, 0 if oui else 1)
        if oui:
            self.setCursor(Qt.BusyCursor)
        else:
            self.unsetCursor()
            self._appliquer_mode()

    def _annuler(self):
        tm = getattr(self, "tache_mnt", None)
        if tm is not None and getattr(self, "mnt_tente", False):
            self.log("Annulation du MNT par tuiles demandée…")
            tm.cancel()
            return
        tw = getattr(self, "tache_wfs", None)
        if tw is not None and self.en_cours:
            try:
                tw.cancel()
                self.log("Annulation des téléchargements WFS par pages demandée…")
            except RuntimeError:        # tâche déjà terminée et détruite
                pass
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
        zip_l = self.zip_couche
        km = lire_distance(self.le_distance.text())
        racine = self.fw_racine.filePath()
        if self._entree_vue():          # 0.6.11 : vue de la carte + marge (minimum de l'extracteur)
            if not racine or not os.path.isdir(racine):
                return self._erreur("Indiquez le dossier de la mission.")
            km = max(km or 0.0, ex.DISTANCE_MIN_KM)
            zip_l, msg = self._entree_vue_couche(km)
            if zip_l is None:
                return self._erreur(msg) if msg else False
            return zip_l, km, racine
        if zip_l is None:
            chemin = self.fw_zip.filePath().strip()
            zip_l, msg = self._charger_zip(chemin)
            if zip_l is None:
                return self._erreur(msg)
            self.zip_couche = zip_l
        if zip_l.providerType() == "memory":
            return self._erreur("La ZIP du projet ouvert est une couche temporaire : enregistrez-la dans un fichier.")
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
        remplacer = False           # mode test retiré (0.6.1) : une donnée présente n'est jamais remplacée ici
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
        self.debut_telechargement = time.time()     # fichiers écrits après : champs réduits (0.6.8)
        forcer = getattr(self, "forcer", set())
        selection = [s for s in selection if s["nomenclature"] in forcer
                     or not os.path.exists(ex.fichier_cible(racine, s))]
        if not selection:
            self._occupe(True)
            self._extraction_finie(True)
            return True
        # périmètre par donnée : celui saisi, plafonné pour les données propres à un modèle plafonné (EIE : 1 km)
        # « À la donnée » : pas de carte à servir, le périmètre saisi vaut pour toutes les données (pas de plafond EIE)
        sans_plafond, self.sans_plafond = getattr(self, "sans_plafond", False), False
        plafonds = {} if sans_plafond else ex.plafonds_tampon(ms.dossier_modeles())
        km_de = {s["nomenclature"]: min(km, plafonds.get(s["nomenclature"], km)) for s in selection}
        zone = getattr(self, "zone_libelle", None) or "la ZIP + %s km" % km
        self.zone_libelle = None
        self.log("%s – Téléchargement de %d donnée(s) sur %s…" % (titre, len(selection), zone))
        for s in selection:
            self.log("   · %s%s" % (s["nom"], "" if km_de[s["nomenclature"]] == km
                                    else "  (donnée propre à l'EIE : ZIP + %s km)" % km_de[s["nomenclature"]]))
        self.attendues = selection
        self._occupe(True, telechargement=True)
        tables = [s["def"] for s in selection if s["groupe"] == "Tables"]
        sources = [s for s in selection if s["groupe"] != "Tables"]

        for s in ex.resoudre_noms_wfs(sources, self.log):
            sources.remove(s)
            self.log("   %s : non téléchargée (nom de couche WFS à vérifier dans extraction.json)" % s["nom"])
        # WFS de la Géoplateforme (BD TOPO, urbanisme…) : téléchargés par pages, en parallèle (wfs_pages), en même
        # temps que les autres sources (extracteur) ; les autres passent toujours par l'extracteur
        wfs = [s for s in sources if ex.est_wfs_geoplateforme(s) or ex.est_wfs_decoupe(s)]
        sources = [s for s in sources if s not in wfs]
        groupes = {}
        for s in sources:
            groupes.setdefault(km_de[s["nomenclature"]], []).append(s)
        lots = [(k, lot) for k in sorted(groupes, reverse=True) for lot in ex.lots(groupes[k])]
        self.delai_reseau = ex.regler_delai_reseau()
        self.bbox_extraction = ex.emprise_extraction(zip_src, self.zip_prov, km)
        self.bbox_par_km = {k: ex.emprise_extraction(zip_src, self.zip_prov, k) for k in set(km_de.values())}
        self.km_de = km_de
        self.wfs_verifiees = {s["nomenclature"] for s in wfs}
        etat = {"ok": True, "branches": 1 + (1 if wfs else 0)}

        def branche_finie(ok):
            etat["ok"] = etat["ok"] and ok
            etat["branches"] -= 1
            if etat["branches"] == 0:
                self._extraction_finie(etat["ok"])

        chaine = {"ok": True, "i": 0, "fini": False}

        def extracteur(i=0, ok=True):
            chaine["ok"] = chaine["ok"] and ok
            chaine["i"] = i
            if i >= len(lots) or (self.extraction is not None and getattr(self.extraction, "annule", False)):
                chaine["fini"] = True
                branche_finie(chaine["ok"])
                return
            k, lot = lots[i]
            if len(lots) > 1:
                self.log("— Lot %d/%d (ZIP + %s km) : %s" % (i + 1, len(lots), k, ", ".join(s["nom"] for s in lot)))
            params = ex.parametres(zip_src, k, racine, lot, getattr(self, "forcer", set()))
            self.extraction = ex.Extraction(params, self.log, lambda r: extracteur(i + 1, r))
            self.extraction.lancer()

        if wfs:
            self.log("WFS (%s) : téléchargement par pages ou par emprises, %d sources à la fois, %d requêtes au plus en "
                     "même temps, en parallèle des autres sources ; détail par requête dans 4-DATA VECTEUR/"
                     "EpesTelechargementsDetail.log" % (", ".join(s["nom"] for s in wfs), wp.SOURCES_PARALLELE,
                                                        wp.MAX_REQUETES))
            travaux = [{"nom": s["nom"], "conn": ex.source_config(s)["conn"], "cible": ex.fichier_cible(racine, s),
                        "couche": s["nomenclature"], "km": km_de[s["nomenclature"]],
                        "bbox": self.bbox_par_km[km_de[s["nomenclature"]]]} for s in wfs]
            self.relais_wfs = ex.Relais()
            self.relais_wfs.message.connect(self.log)
            self.tache_wfs = wp.TelechargementWfs(travaux, self.relais_wfs, racine)
            fini = {}

            def fin_wfs(ok):
                if fini:
                    return
                fini["x"] = True
                res = {r["nom"]: r for r in getattr(self.tache_wfs, "resultats", [])}
                annule = any(r.get("erreur") == "annulé" for r in res.values()) or (
                    self.extraction is not None and getattr(self.extraction, "annule", False))
                repli = [s for s in wfs if s["nom"] in res and not res[s["nom"]]["ok"]] if not annule else []
                # WFS sans pagination (Géorisques) : pas de repli sur l'extracteur, qui s'arrêterait au plafond du
                # serveur (500 entités) sans le signaler ; la donnée reste à télécharger
                for s in [s for s in repli if ex.est_wfs_decoupe(s)]:
                    self.log("   %s : non téléchargée (relancer plus tard)" % s["nom"])
                repli = [s for s in repli if not ex.est_wfs_decoupe(s)]
                if repli:
                    # repli sur l'extracteur (fonctionnement de la 0.5.18), un lot par source, contrôle du nombre
                    # d'entités annoncé ensuite (_controler_exhaustivite)
                    self.log("Repli sur l'extracteur pour : %s" % ", ".join(s["nom"] for s in repli))
                    self.wfs_verifiees -= {s["nomenclature"] for s in repli}
                    lots.extend((km_de[s["nomenclature"]], [s]) for s in repli)
                    if chaine["fini"]:
                        chaine["fini"] = False
                        etat["branches"] += 1
                        extracteur(chaine["i"], True)
                branche_finie(True if repli else ok)   # avec repli : le résultat est celui de la chaîne
            self.tache_wfs.taskCompleted.connect(lambda: fin_wfs(True))
            self.tache_wfs.taskTerminated.connect(lambda: fin_wfs(False))
            QgsApplication.taskManager().addTask(self.tache_wfs)

        if tables:
            self.relais_tables = ex.Relais()
            self.relais_tables.message.connect(self.log)
            self.extraction = tb.TelechargementTables(tables, racine, self.relais_tables, lambda: extracteur(0, True),
                                                      getattr(self, "forcer", set()))
            self.extraction.lancer()
        else:
            extracteur()
        return True

    def telecharger_seulement(self, afficher=False):
        """Téléchargement sans création de projet. afficher (« À la donnée › Ajouter au projet en cours ») : données
        cochées affichées ensuite dans le projet en cours, avec le style du modèle (0.6.13)."""
        if self.cb_modele.currentData() == A_LA_CARTE:
            return self._erreur("« À la carte » : utilisez « Ajouter au projet en cours ».")
        if self._a_la_donnee() and not any(self.lst_sources.item(i).checkState() == Qt.Checked
                                           for i in range(self.lst_sources.count())):
            return self._erreur("« À la donnée » : cochez au moins une donnée dans l'onglet « Données ».")
        entree = self._verifier_entree()
        if not entree:
            return False
        zip_l, km, racine = entree
        self.mode = "donnee" if (self._a_la_donnee() and afficher) else "telechargement"
        self.journal.clear()
        if self._entree_vue():
            self.log(getattr(self, "msg_emprise", ""))
        zip_src, self.zip_prov = zip_l.source(), zip_l.providerType()
        selection = self._selection(racine)
        if not selection:
            self.log("Rien à télécharger : toutes les données cochées sont présentes.")
            if self.mode == "donnee":
                self._afficher_donnees(racine)
            return True
        if not self._preparer_remplacement(racine):
            return False
        self.contexte = {"racine": racine}
        self.sans_plafond = self._a_la_donnee()
        return self._lancer_extraction(zip_src, km, racine, selection,
                                       "À la donnée" if self.sans_plafond else "Relance")

    def generer(self):
        if self._a_la_donnee():          # « À la donnée » : pas de projet ; données affichées dans le projet en cours
            return self.telecharger_seulement(afficher=True)
        vue = self._entree_vue()
        if vue and self.cb_modele.currentData() != A_LA_CARTE:
            return self._erreur("La création d'un projet de modèle demande la ZIP (affichée sur les cartes, elle sert "
                                "aussi aux emprises et aux calculs) : choisissez « Fichier ZIP » dans « Entrée ».\n\n"
                                "La vue de la carte QGIS sert à « À la carte » et « À la donnée ».")
        entree = self._verifier_entree()
        if not entree:
            return False
        zip_l, km, racine = entree
        sortie = self.fw_sortie.filePath()
        plan = self._plan()
        if not plan:
            return self._erreur("Aucune carte cochée (onglet « Cartes »).")
        composants = plan[0]["dossier"]
        ajout = self.cb_modele.currentData() == A_LA_CARTE     # 0.6.10 : cartes ajoutées au projet en cours
        if ajout:
            sortie = None
        elif not sortie:
            return self._erreur("Indiquez le projet à créer.")
        elif not sortie.lower().endswith(".qgz"):
            sortie += ".qgz"
        if not self.code_mission() and (not ajout or not QgsProject.instance().mapLayers()):
            rep = QMessageBox.question(self, "EPES", "N° de mission introuvable : le nom du dossier de la mission "
                                       "ne commence pas par 8 chiffres (ex. « 10009560 - … »).\n\nLa variable "
                                       "@code_mission restera vide. Continuer ?")
            if rep != QMessageBox.Yes:
                return False
        if not ajout and os.path.exists(sortie):
            return self._erreur("Le projet existe déjà :\n%s\n\nIl n'est jamais écrasé. Choisissez un autre nom." % sortie)
        if not ajout and QgsProject.instance().isDirty():
            rep = QMessageBox.question(self, "EPES", "Le projet courant a des modifications non enregistrées.\n"
                                       "Il sera fermé sans enregistrement à la fin du traitement. Continuer ?")
            if rep != QMessageBox.Yes:
                return False
        if vue:     # 0.6.13 : rectangle de la vue gardé dans la mission (le projet y fait référence)
            zip_l, msg = self._enregistrer_emprise_vue(zip_l, racine)
            if zip_l is None:
                return self._erreur(msg)
        self.mode = "creation"
        self.contexte = {"zip_source": zip_l.source(), "zip_nom": zip_l.name(), "zip_prov": zip_l.providerType(),
                         "km": km, "racine": racine, "sortie": sortie, "composants": composants, "plan": plan,
                         "ajout": ajout, "vue": vue}
        self.zip_prov = zip_l.providerType()
        self.journal.clear()
        if vue:
            self.log(getattr(self, "msg_emprise", ""))
            self.log(getattr(self, "msg_emprise_fichier", ""))
        selection = self._selection(racine)
        if selection:
            if not self._preparer_remplacement(racine):
                return False
            return self._lancer_extraction(self.contexte["zip_source"], km, racine, selection, "1/2")
        self.log("1/2 – Données déjà présentes : pas de téléchargement.")
        self._occupe(True)
        self._assembler()
        return True

    def _reduire_champs(self, racine):
        """Listing données › colonne « champs » (0.6.8) : ne garder que ces champs dans les données téléchargées à
        l'instant. Les WFS de la Géoplateforme et de Géorisques sont déjà écrits ainsi ; les autres sources sont
        réduites ici. Une donnée présente avant le téléchargement n'est jamais modifiée."""
        debut = getattr(self, "debut_telechargement", None)
        if debut is None or getattr(self, "champs_reduits", None) == debut:
            return
        self.champs_reduits = debut
        for s in getattr(self, "attendues", []):
            if s.get("groupe") == "Tables":
                continue
            garder = ex.champs_a_garder(ex.source_config(s).get("conn"))
            cible = ex.fichier_cible(racine, s)
            if (not garder or not cible.lower().endswith(".gpkg") or not os.path.exists(cible)
                    or os.path.getmtime(cible) < debut - 2):
                continue
            try:
                retires, absents = ex.garder_champs(cible, s["nomenclature"], garder)
            except Exception as e:
                self.log("   %s : champs non réduits (%s)" % (s["nom"], e))
                continue
            if retires:
                self.log("   %s : %d champ(s) retiré(s) ; gardés : %s" % (s["nom"], len(retires), ", ".join(garder)))
            if absents:
                self.log("   %s : champ(s) demandé(s) absent(s) de la donnée : %s" % (s["nom"], ", ".join(absents)))

    def _extraction_finie(self, ok):
        debut = getattr(self, "debut_telechargement", None)
        self.log("Téléchargement %s%s." % ("terminé" if ok else "interrompu ou en échec (voir messages ci-dessus)",
                                           " en %s" % wp.duree(time.time() - debut) if debut else ""))
        self.extraction = None
        self.bt_annuler.setEnabled(False)
        if hasattr(self, "delai_reseau"):
            ex.retablir_delai_reseau(self.delai_reseau)
        racine = self.contexte["racine"]
        self._reduire_champs(racine)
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
            self.log("→ bouton « Télécharger seulement » pour réessayer.")
        else:
            self.log("Toutes les données demandées sont présentes.")
        self._marquer_presentes()
        if self.mode == "creation":
            self._assembler()
        elif self.mode == "aepe":
            self._apres_aepe()
        else:
            if self.mode == "donnee":
                self._afficher_donnees(racine)
            self._occupe(False)
            if getattr(self, "completer_apres", False):
                self.completer_apres = False
                self._lancer_maj("completer_projet")
            elif self.onglets.currentIndex() == 1:
                self._rafraichir_maj()

    def _afficher_donnees(self, racine):
        """« À la donnée › Ajouter au projet en cours » : charge dans le projet en cours les données cochées présentes
        dans la mission (téléchargées ou déjà là), dans le groupe « Données téléchargées (EPES) », avec le style du
        modèle qui les utilise (0.6.13 ; sans style avant). Une donnée déjà chargée dans le projet (même fichier, même
        couche) n'est pas ajoutée une seconde fois."""
        prj = QgsProject.instance()

        def cle(source):
            chemin, _, reste = source.partition("|")
            m = re.search(r"layername=([^|]+)", reste)
            return os.path.normcase(os.path.normpath(chemin)), (m.group(1).lower() if m else "")
        deja = {cle(l.source()) for l in prj.mapLayers().values()}
        racine_arbre = prj.layerTreeRoot()
        groupe = racine_arbre.findGroup(GROUPE_DONNEES)
        ajoutees, presentes, illisibles, sans_style = [], [], [], []
        index = self._index_styles()
        for i in range(self.lst_sources.count()):
            it = self.lst_sources.item(i)
            if it.checkState() != Qt.Checked:
                continue
            s = it.data(Qt.UserRole)
            cible = ex.fichier_cible(racine, s)
            if not os.path.exists(cible):
                continue
            if cible.lower().endswith(".tif"):
                lyr, k = QgsRasterLayer(cible, s["nom"], "gdal"), (os.path.normcase(os.path.normpath(cible)), "")
            else:
                lyr = QgsVectorLayer("%s|layername=%s" % (cible, s["nomenclature"]), s["nom"], "ogr")
                if not lyr.isValid():
                    lyr = QgsVectorLayer(cible, s["nom"], "ogr")
                k = cle(lyr.source())
            if k in deja or (os.path.normcase(os.path.normpath(cible)), "") in deja:
                presentes.append(s["nom"])
                continue
            if not lyr.isValid():
                illisibles.append(s["nom"])
                continue
            if groupe is None:
                groupe = racine_arbre.insertGroup(0, GROUPE_DONNEES)
            style = self._style_du_modele(lyr, s, cible, index)
            if style:
                self.log("   %s : style %s" % (s["nom"], style))
            else:
                sans_style.append(s["nom"])
            prj.addMapLayer(lyr, False)
            groupe.addLayer(lyr)
            deja.add(k)
            ajoutees.append(s["nom"])
        if ajoutees:
            self.log("Affichées dans le projet en cours (groupe « %s ») : %s" % (GROUPE_DONNEES, ", ".join(ajoutees)))
        if sans_style:
            self.log("Sans style EPES (donnée absente des modèles) : %s" % ", ".join(sans_style))
        if presentes:
            self.log("Déjà dans le projet : %s" % ", ".join(presentes))
        if illisibles:
            self.log("Non affichées (fichier illisible) : %s" % ", ".join(illisibles))
        if not (ajoutees or presentes or illisibles):
            self.log("Aucune donnée cochée n'est présente dans la mission : rien à afficher.")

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
            if s["nomenclature"] in getattr(self, "wfs_verifiees", set()):
                continue        # téléchargée par pages : nombre annoncé déjà vérifié (aucune donnée écrite sinon)
            try:
                b = getattr(self, "bbox_par_km", {}).get(getattr(self, "km_de", {}).get(s["nomenclature"]), bbox)
                attendu = ex.nombre_attendu_wfs(s, b)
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

    def _plan(self):
        """Modèles à assembler, le modèle choisi en premier (variables du projet, gabarits) : [{"dossier", "cartes"
        (None = toutes, comportement d'avant 0.5.20), "groupe", "libelle"}]."""
        choix = self.cartes_cochees()
        if not choix:
            return []
        ordre = sorted(choix, key=lambda d: (d != self.cb_modele.currentData(), self._modeles().index(d)))
        plusieurs = len(ordre) > 1
        res = []
        for d in ordre:
            toutes = [c["code"] for c in cm.cartes(d)]
            codes = choix[d]
            res.append({"dossier": d, "libelle": cm.libelle_modele(d),
                        "cartes": None if (not plusieurs and codes == toutes) else codes,
                        "groupe": cm.libelle_modele(d) if plusieurs else None, "codes": codes})
        return res

    @staticmethod
    def _decrire(plan):
        return " + ".join("%s (%s)" % (p["libelle"], "toutes les cartes" if p["cartes"] is None
                                       else "%d carte(s) : %s" % (len(p["codes"]), ", ".join(p["codes"])))
                          for p in plan)

    def _assembler(self):
        c = self.contexte
        prj = QgsProject.instance()
        try:
            zip_copie = QgsVectorLayer(c["zip_source"], c["zip_nom"], c["zip_prov"])
            if not zip_copie.isValid():
                raise RuntimeError("La source de la ZIP n'est pas lisible.")
            plan = c["plan"]
            ajout = bool(c.get("ajout"))
            vide = not prj.mapLayers()
            if ajout:
                # « À la carte » (0.6.10) : cartes ajoutées au projet en cours, rien n'est retiré ni enregistré.
                # Projet vide : premier modèle « principal » (variables, gabarits GALET) ; sinon chaque modèle va
                # dans son propre groupe, les variables existantes restent (seules les manquantes sont ajoutées).
                self.log("2/2 – Ajout au projet en cours : %s" % self._decrire(plan))
                if vide:
                    prj.setCrs(QgsCoordinateReferenceSystem("EPSG:2154"))
                else:
                    pris = {g.name() for g in prj.layerTreeRoot().children() if hasattr(g, "addLayer")}
                    for pl in plan:
                        nom, n = pl["groupe"] or pl["libelle"], 2
                        base = nom
                        while nom in pris:
                            nom, n = "%s (%d)" % (base, n), n + 1
                        pl["groupe"] = nom
                        pris.add(nom)
            else:
                self.log("2/2 – Création du projet : %s" % self._decrire(plan))
                prj.clear()
                prj.setCrs(QgsCoordinateReferenceSystem("EPSG:2154"))
                os.makedirs(os.path.dirname(c["sortie"]), exist_ok=True)
                prj.setFileName(c["sortie"])
            valeurs = {"code_mission": self.code_mission(),
                       "nom_projet_epes": self.le_nom.text().strip(),
                       "nom_client": self.le_client.text().strip()}
            sc = QgsExpressionContextUtils.projectScope(prj)
            anciens_modeles = [m for m in str(sc.variable("epes_modeles") or "").split(",") if m] if ajout else []
            anciennes_cartes = {}
            if ajout:
                for part in str(sc.variable("epes_cartes") or "").split(";"):
                    m, _, cs = part.partition(":")
                    if m.strip():
                        anciennes_cartes[m.strip()] = [x.strip() for x in cs.split(",") if x.strip()]
            mises_en_page_avant = {m.name() for m in prj.layoutManager().layouts()}
            rapports = []
            for i, pl in enumerate(plan):
                if len(plan) > 1 or ajout:
                    self.log("— %s" % pl["libelle"])
                rapports.append((pl, Assembleur(prj, pl["dossier"], c["racine"], zip_copie, c["km"], valeurs,
                                                journal=self.log, recalculer=getattr(self, "recalculer", False),
                                                cartes=pl["cartes"], groupe=pl["groupe"], suffixe=pl["libelle"],
                                                principal=(i == 0 and (not ajout or vide)),
                                                controler=(i == len(plan) - 1)).executer()))
            cartes = dict(anciennes_cartes)
            for pl in plan:
                v = os.path.basename(pl["dossier"])
                cartes[v] = list(dict.fromkeys(cartes.get(v, []) + pl["codes"]))
            QgsExpressionContextUtils.setProjectVariable(prj, "epes_cartes", "; ".join(
                "%s : %s" % (v, ",".join(cs)) for v, cs in cartes.items()))
            QgsExpressionContextUtils.setProjectVariable(prj, "epes_modeles", ",".join(dict.fromkeys(
                anciens_modeles + [os.path.basename(pl["dossier"]) for pl in plan])))
            texte = "\n\n".join(("=== %s ===\n" % pl["libelle"] if len(plan) > 1 else "") + r.texte()
                                 for pl, r in rapports)
            if c.get("vue"):
                self._masquer_emprise_vue(prj, c["zip_source"], c["km"], mises_en_page_avant)
            if ajout:
                prj.setDirty(True)
                self.log("")
                self.log(texte)
                self.log("\nCartes ajoutées au projet en cours : %s. Le projet n'est PAS enregistré "
                         "(Projet › Enregistrer)." % self._decrire(plan))
                if self.iface:
                    self.iface.mapCanvas().refresh()
                return
            ok = prj.write()
            chemin_rapport = os.path.splitext(c["sortie"])[0] + "_rapport_generation.txt"
            with open(chemin_rapport, "w", encoding="utf-8") as f:
                f.write("Projet : %s\nModèle(s) et cartes : %s\nZIP : %s\nPérimètre : %s km\n\n"
                        % (c["sortie"], self._decrire(plan), c["zip_source"], c["km"]))
                f.write(texte)
            self.log("")
            self.log(texte)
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
