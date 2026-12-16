"""Distancias en línea recta entre centroides de localidades de GeoRef."""
import json
import math
import re
from ofertas import normalizar_texto

URL = "https://apis.datos.gob.ar/georef/api/localidades?max=5000&campos=nombre,provincia,centroide"


def nombre(s):
    n = normalizar_texto(s)
    if n in {"ciudad autonoma de buenos aires", "ciudad de buenos aires", "capital federal", "caba",
             "ciudad autonoma de buenos aires caba"}:
        return "caba"
    return n


def distancia(a, b):
    la, lo, lb, lp = map(math.radians, (*a, *b))
    h = math.sin((lb-la)/2)**2 + math.cos(la)*math.cos(lb)*math.sin((lp-lo)/2)**2
    return 12742 * math.asin(min(1, math.sqrt(h)))


class Zona:
    def __init__(self, cfg, filas):
        self.ciudad = nombre(cfg.get("ciudad"))
        self.provincia = nombre(cfg.get("provincia"))
        self.radio = cfg.get("radio_km")
        self.puntos = {}
        for f in sorted(filas, key=lambda r: len(r["id"]), reverse=True):
            centro = f["centroide"]
            self.puntos[nombre(f["nombre"]), nombre(f["provincia"]["nombre"])] = centro["lat"], centro["lon"]
        self.provincias = {p for _, p in self.puntos}
        self.origen = self.buscar(self.ciudad, self.provincia)
        if self.radio is not None and (not self.origen or self.radio < 0):
            raise ValueError("Para usar radio_km configurá una ciudad y provincia válidas de Argentina.")

    def buscar(self, ciudad, provincia):
        candidatos = [pt for (c, p), pt in self.puntos.items() if c == ciudad and (not provincia or p == provincia)]
        return candidatos[0] if len(candidatos) == 1 else None

    def evaluar(self, o):
        if o.get("modalidad") not in ("Híbrido", "Presencial"):
            return True
        partes = [nombre(re.sub(r"(?i)\b(h[ií]brid[oa]|hybrid|on.site|onsite|presencial)\b", "", x))
                  for x in re.split(r"[,;|]", o["ubicacion"])]
        partes = [x for x in partes if x and x != "argentina"]
        ciudad = partes[0] if partes else ""
        provincia = next((p for p in partes[1:] if p in self.provincias), "")
        if ciudad == "caba":
            provincia = "caba"
        punto = self.buscar(ciudad, provincia)
        if punto and not provincia:
            provincia = next(p for (c, p), pt in self.puntos.items() if c == ciudad and pt == punto)
        if self.radio is not None and punto:
            km = distancia(self.origen, punto)
            o["distancia_km"] = round(km, 1)
            return km <= self.radio
        if self.radio is None:
            if self.provincia and provincia and provincia != self.provincia:
                return False
            if self.ciudad and punto and ciudad != self.ciudad:
                return False
            if (not self.ciudad or punto) and (not self.provincia or provincia):
                return True
        o.update(grupo="revisar", prioridad=2, motivo="Confirmar ubicación de la oficina")
        return True


def cargar_zona(config, raiz, leer):
    cfg = config.get("zona_local") or {}
    if not (cfg.get("ciudad") or cfg.get("provincia") or cfg.get("radio_km") is not None):
        return None
    archivo = raiz / ".localidades.json"
    if archivo.exists():
        filas = json.loads(archivo.read_text(encoding="utf-8"))
    else:
        datos = leer(URL, "GeoRef", [])
        if not datos or not datos.get("localidades"):
            raise ValueError("No se pudo obtener GeoRef para aplicar el filtro local. Reintentá la búsqueda.")
        filas = datos["localidades"]
        archivo.write_text(json.dumps(filas), encoding="utf-8")
    return Zona(cfg, filas)
