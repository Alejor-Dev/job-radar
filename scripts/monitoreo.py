"""Métricas de la última búsqueda y rachas por fuente, sin datos de postulantes."""
from collections import Counter
import datetime as dt
import json
from ofertas import normalizar_url


class Monitor:
    def __init__(self, raiz):
        self.ruta = raiz / "estado-fuentes.json"
        self.previas = {}
        if self.ruta.exists():
            try:
                self.previas = json.loads(self.ruta.read_text(encoding="utf-8"))["fuentes"]
            except (ValueError, KeyError, TypeError):
                print("Se reconstruirá el estado de fuentes.")
        self.fuentes = {}
        self.urls = set()
        self.portales = {}
        self.mercados = Counter()

    def consultar(self, tipo, fuente, lector, fallos):
        clave = f"{tipo}/{fuente}"
        inicio = len(fallos)
        datos = self.fuentes[clave] = dict(revisadas=0, nuevas=0)
        portal = self.portales.setdefault(tipo, dict(revisadas=0, nuevas=0))
        try:
            for aviso in lector(fuente, fallos):
                for campo in ("puesto", "empresa", "ubicacion", "url", "texto", "fecha"):
                    aviso[campo] = str(aviso.get(campo) or "")
                if aviso["url"]:
                    self.urls.add(normalizar_url(aviso["url"]))
                portal["revisadas"] += 1
                datos["revisadas"] += 1
                yield aviso
        except (ValueError, TypeError, KeyError, AttributeError, IndexError, OverflowError, OSError) as error:
            fallos.append(f"{clave} ({type(error).__name__})")
        previa = self.previas.get(clave, {})
        errores = fallos[inicio:]
        if errores:
            estado = "parcial" if datos["revisadas"] else "error"
        else:
            estado = "ok" if datos["revisadas"] else "vacía"
        datos.update(estado=estado, errores=errores[:3],
                     fallos_seguidos=previa.get("fallos_seguidos", 0) + 1 if errores else 0,
                     vacias_seguidas=previa.get("vacias_seguidas", 0) + 1 if estado == "vacía" else 0,
                     recuperada=bool(previa.get("fallos_seguidos") and estado == "ok"))

    def nueva(self, tipo, fuente, oferta):
        self.fuentes[f"{tipo}/{fuente}"]["nuevas"] += 1
        self.portales[tipo]["nuevas"] += 1
        self.mercados.update(set((oferta.get("mercado") or "Sin clasificar").split(", ")))

    def guardar(self):
        datos = dict(fecha=dt.datetime.now(dt.timezone.utc).isoformat(), urls_unicas=len(self.urls),
                     portales=self.portales, mercados=dict(self.mercados.most_common()), fuentes=self.fuentes)
        tmp = self.ruta.with_suffix(".tmp")
        tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.ruta)


def resumen(raiz):
    datos = json.loads((raiz / "estado-fuentes.json").read_text(encoding="utf-8"))
    lineas = ["", "## Cobertura de la búsqueda", "",
              f"URLs únicas antes de filtrar: {datos['urls_unicas']}", "",
              "| Portal | Revisadas | Nuevas |", "|---|---:|---:|"]
    for tipo, p in datos["portales"].items():
        lineas.append(f"| {tipo} | {p['revisadas']} | {p['nuevas']} |")
    lineas += ["", "### Nuevas por país o región", "",
               "Una vacante con varios destinos cuenta una vez en cada uno.", ""]
    lineas.extend(f"- {m}: {n}" for m, n in datos["mercados"].items())
    lineas += ["", "### Estado de fuentes", ""]
    for clave, f in datos["fuentes"].items():
        if f["fallos_seguidos"]:
            lineas.append(f"- {clave}: {f['estado']} en {f['fallos_seguidos']} corrida(s) seguidas. {f['errores'][0]}")
        elif f["vacias_seguidas"]:
            lineas.append(f"- {clave}: sin avisos en {f['vacias_seguidas']} corrida(s) seguidas.")
        elif f["recuperada"]:
            lineas.append(f"- {clave}: recuperada.")
    return lineas
