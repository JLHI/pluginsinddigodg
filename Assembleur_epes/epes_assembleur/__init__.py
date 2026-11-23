# -*- coding: utf-8 -*-
def classFactory(iface):  # noqa: N802 (convention QGIS)
    from .plugin import EpesAssembleur
    return EpesAssembleur(iface)
