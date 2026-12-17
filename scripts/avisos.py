"""Eventos locales elegibles para el panel, sin incluir textos o enlaces del registro."""
from datetime import date

import ofertas

ABIERTOS = {"nueva", "aplicada", "respondida", "entrevista", "oferta"}


def hoy(filas, fecha=None):
    fecha = fecha or date.today().isoformat()
    pendientes, nuevas = set(), set()
    for f in filas:
        if f.get("estado") not in ABIERTOS or not f.get("url"):
            continue
        try:
            id_oferta = ofertas.id_aviso(f["url"])
        except ValueError:
            continue
        dia = f.get("seguimiento_el")
        if dia and dia <= fecha:
            try:
                ofertas.fecha_iso(dia)
            except ValueError:
                pass
            else:
                pendientes.add(f"{id_oferta}:{dia}")
        if (f.get("estado") == "nueva" and f.get("fecha") == fecha
                and f.get("grupo") in {"internacional", "argentina", "general"}):
            nuevas.add(id_oferta)
    return {"fecha": fecha, "seguimientos": sorted(pendientes), "nuevas": sorted(nuevas)}
