#!/usr/bin/env python3
"""Registro de ofertas: alta, duplicados, estados, resumen y migración.

Uso (desde cualquier carpeta):
  python scripts/ofertas.py check URL [--empresa X --puesto Y]
  python scripts/ofertas.py add url=... empresa=... puesto=... [campo=valor ...]
  python scripts/ofertas.py import archivo.json
  python scripts/ofertas.py set URL estado=aplicada [campo=valor ...]
  python scripts/ofertas.py list [--estado nueva] [--ajuste alto]
  python scripts/ofertas.py validate
  python scripts/ofertas.py resumen
  python scripts/ofertas.py --db ofertas.sqlite3 migrar-csv ofertas.csv

Un duplicado es la misma URL normalizada o la misma combinación empresa + puesto + ubicación
(la misma oferta suele aparecer en un agregador y en el sitio original).
Códigos de salida: 0 ok, 1 duplicado o datos inválidos.
"""
import argparse
import collections
import csv
import hashlib
import ranking
import datetime as dt
import json
import pathlib
import re
import sys
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

CAMPOS = [
    "fecha", "fuente", "empresa", "puesto", "ubicacion", "modalidad", "url",
    "estado", "contacto", "notas", "requisitos", "ajuste", "verificacion",
    "fecha_publicacion", "proximo_paso", "seguimiento_el", "motivo_descarte", "postulada_el",
    "contratacion", "moneda", "ingles", "horario_ar", "distancia_km", "motivo",
    *ranking.CAMPOS,
    "ultima_actualizacion", "mercado", "prioridad", "grupo",
]
ESTADOS = {"nueva", "aplicada", "respondida", "entrevista", "oferta", "rechazada", "descartada"}
AJUSTES = {"", "alto", "medio", "bajo"}
VERIFICACION = {"", "verificada", "parcial", "sin_verificar"}
PARAMS_DE_RASTREO = re.compile(
    r"^(utm_.*|gh_src|gh_jid_src|ref|refid|source|src|lever-source|lever-origin|embed|widget|trk|trackingid|fbclid|gclid)$",
    re.I,
)
CSV_DEFECTO = pathlib.Path(__file__).resolve().parent.parent / "ofertas.csv"


def hoy():
    return dt.date.today().isoformat()


def normalizar_url(url):
    partes = urlsplit(url.strip())
    host = partes.netloc.lower().removeprefix("www.")
    if host == "boards.greenhouse.io":
        host = "job-boards.greenhouse.io"
    ruta = partes.path.rstrip("/")
    ruta = re.sub(r"/(apply|application)$", "", ruta, flags=re.I)
    query = sorted((k, v) for k, v in parse_qsl(partes.query) if not PARAMS_DE_RASTREO.match(k))
    return urlunsplit(("https", host, ruta, urlencode(query), ""))


def id_aviso(url):
    return hashlib.sha256(normalizar_url(url).encode()).hexdigest()[:12]


def orden_cola(fila):
    niveles = {"alto": 0, "medio": 1, "bajo": 2}
    return (-float(fila.get("puntaje") or 0), -int(fila.get("cobertura") or 0),
            str(fila.get("prioridad", "1")) or "1", niveles.get(fila.get("ajuste"), 3),
            not bool(fila.get("moneda")), fila.get("contratacion") != "Contractor / freelance", fila.get("url", ""))


def normalizar_texto(texto):
    sin_tildes = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", sin_tildes.lower()).strip()


def clave_oferta(fila):
    empresa, puesto = normalizar_texto(fila.get("empresa")), normalizar_texto(fila.get("puesto"))
    return (empresa, puesto, normalizar_texto(fila.get("ubicacion"))) if empresa and puesto else None


def leer(ruta):
    if not ruta.exists():
        return []
    with ruta.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, restval=""))


def escribir(ruta, filas):
    temporal = ruta.with_suffix(".tmp")
    with temporal.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS, extrasaction="raise")
        w.writeheader()
        for fila in filas:
            w.writerow({c: fila.get(c, "") for c in CAMPOS})
    temporal.replace(ruta)


def buscar_duplicado(filas, url=None, empresa=None, puesto=None, ubicacion=None):
    if url:
        destino = normalizar_url(url)
        for fila in filas:
            url_guardada = fila.get("url")
            if url_guardada and normalizar_url(url_guardada) == destino:
                return fila, "misma URL"
    clave = clave_oferta({"empresa": empresa, "puesto": puesto, "ubicacion": ubicacion})
    if clave:
        for fila in filas:
            if clave_oferta(fila) == clave:
                return fila, "misma empresa, puesto y ubicación"
    return None, None


def fecha_iso(valor):
    fecha = dt.date.fromisoformat(valor)
    if fecha.isoformat() != valor:
        raise ValueError("Se esperaba una fecha AAAA-MM-DD")
    return valor


def errores_de(fila):
    errores = []
    try:
        partes = urlsplit(fila.get("url", ""))
        url_valida = partes.scheme in {"http", "https"} and partes.hostname
    except ValueError:
        url_valida = False
    if not url_valida:
        errores.append("url inválida o faltante")
    if not fila.get("empresa"):
        errores.append("falta empresa")
    if not fila.get("puesto"):
        errores.append("falta puesto")
    if fila.get("estado") not in ESTADOS:
        errores.append(f"estado inválido: {fila.get('estado')!r}")
    if fila.get("ajuste", "") not in AJUSTES:
        errores.append(f"ajuste inválido: {fila.get('ajuste')!r}")
    if fila.get("verificacion", "") not in VERIFICACION:
        errores.append(f"verificacion inválida: {fila.get('verificacion')!r}")
    if fila.get("estado") == "descartada" and not fila.get("motivo_descarte"):
        errores.append("una oferta descartada necesita motivo_descarte")
    if fila.get("seguimiento_el"):
        try:
            fecha_iso(fila["seguimiento_el"])
        except ValueError:
            errores.append("seguimiento_el no es una fecha AAAA-MM-DD válida")
    return errores


def parsear_pares(pares):
    datos = {}
    for par in pares:
        if "=" not in par:
            sys.exit(f"Se esperaba campo=valor y llegó: {par}")
        campo, valor = par.split("=", 1)
        if campo not in CAMPOS:
            sys.exit(f"Campo desconocido: {campo}. Campos válidos: {', '.join(CAMPOS)}")
        datos[campo] = valor
    return datos


def agregar(filas, datos):
    """Devuelve (estado, detalle), donde estado es 'agregada', 'duplicada' o 'invalida'."""
    fila = {c: "" for c in CAMPOS}
    fila.update(datos)
    fila["fecha"] = fila["fecha"] or hoy()
    fila["estado"] = fila["estado"] or "nueva"
    fila["ultima_actualizacion"] = fila["ultima_actualizacion"] or hoy()
    errores = errores_de(fila)
    if errores:
        return "invalida", "; ".join(errores)
    existente, motivo = buscar_duplicado(filas, fila["url"], fila["empresa"], fila["puesto"], fila["ubicacion"])
    if existente:
        return "duplicada", f"{motivo}: {existente['empresa']} | {existente['puesto']} | {existente['estado']}"
    filas.append(fila)
    return "agregada", f"{fila['empresa']} | {fila['puesto']}"


def cmd_check(args, registro):
    existente, motivo = buscar_duplicado(registro.leer(), args.url, args.empresa, args.puesto, args.ubicacion)
    if existente:
        print(f"DUPLICADA ({motivo}): {existente['empresa']} | {existente['puesto']} | estado={existente['estado']}")
        return 1
    print("NUEVA: no está registrada")
    return 0


def cmd_add(args, registro):
    filas = registro.leer()
    resultado, detalle = agregar(filas, parsear_pares(args.pares))
    print(f"{resultado.upper()}: {detalle}")
    if resultado != "agregada":
        return 1
    registro.escribir(filas)
    return 0


def cmd_import(args, registro):
    filas = registro.leer()
    registros = json.loads(pathlib.Path(args.archivo).read_text(encoding="utf-8"))
    conteo = collections.Counter()
    for registro in registros:
        resultado, detalle = agregar(filas, registro)
        conteo[resultado] += 1
        if resultado != "agregada":
            print(f"{resultado.upper()}: {registro.get('url')} -> {detalle}")
    registro.escribir(filas)
    print(f"agregadas={conteo['agregada']} duplicadas={conteo['duplicada']} invalidas={conteo['invalida']} total={len(filas)}")
    return 1 if conteo["invalida"] else 0


def cmd_set(args, registro):
    filas = registro.leer()
    existente, _ = buscar_duplicado(filas, args.url)
    if not existente:
        print("No existe una oferta con esa URL")
        return 1
    candidata = {**existente, **parsear_pares(args.pares)}
    errores = errores_de(candidata)
    if errores:
        print("INVALIDA: " + "; ".join(errores))
        return 1
    if candidata["estado"] == "aplicada" and not candidata["postulada_el"]:
        candidata["postulada_el"] = hoy()
    candidata["ultima_actualizacion"] = hoy()
    existente.update(candidata)
    registro.escribir(filas, manual=True)
    print(f"ACTUALIZADA: {existente['empresa']} | {existente['puesto']} | estado={existente['estado']}")
    return 0


def cmd_list(args, registro):
    for fila in registro.leer():
        if args.estado and fila["estado"] != args.estado:
            continue
        if args.ajuste and fila["ajuste"] != args.ajuste:
            continue
        print(f"[{fila['estado']}/{fila['ajuste'] or '-'}] {fila['empresa']} | {fila['puesto']} | {fila['url']}")
    return 0


def cmd_validate(args, registro):
    filas = registro.leer()
    problemas = 0
    urls, claves = {}, {}
    for numero, fila in enumerate(filas, start=2):
        for error in errores_de(fila):
            print(f"Línea {numero}: {error}")
            problemas += 1
        url = normalizar_url(fila.get("url", ""))
        if url in urls:
            print(f"Línea {numero}: URL duplicada de la línea {urls[url]}")
            problemas += 1
        urls.setdefault(url, numero)
        clave = clave_oferta(fila)
        if clave and clave in claves:
            print(f"Línea {numero}: empresa, puesto y ubicación duplicados de la línea {claves[clave]}")
            problemas += 1
        if clave:
            claves.setdefault(clave, numero)
    print(f"{len(filas)} ofertas, {problemas} problemas")
    return 1 if problemas else 0


def cmd_resumen(args, registro):
    filas = registro.leer()
    print(f"Total: {len(filas)}")
    for estado, cantidad in collections.Counter(f["estado"] for f in filas).most_common():
        print(f"  {estado}: {cantidad}")
    return 0


def cmd_migrar_csv(args, registro):
    from registro import migrar_csv
    agregadas, duplicadas = migrar_csv(args.archivo, registro)
    print(f"Migradas: {agregadas} | ya registradas o duplicadas: {duplicadas}")
    return 0


def _sqlite(registro):
    from registro import ErrorRegistro, RegistroSQLite
    if not isinstance(registro, RegistroSQLite):
        raise ErrorRegistro("Esta consulta necesita SQLite: agregá --db RUTA antes del comando.")
    return registro


def cmd_historial(args, registro):
    eventos = _sqlite(registro).historial(args.url)
    if not eventos:
        print("No existe una oferta con esa URL.")
        return 1
    for e in eventos:
        estado = f"{e['estado_anterior']} → {e['estado']}" if e["estado_anterior"] else e["estado"]
        partes = [e["registrado_en"], e["tipo"], estado, e["seguimiento_el"], e["proximo_paso"], e["motivo_descarte"]]
        print(" | ".join(filter(None, partes)))
    return 0


def cmd_seguimientos(args, registro):
    filas = _sqlite(registro).seguimientos(args.hasta)
    if not filas:
        print(f"No hay seguimientos hasta {args.hasta}.")
    for f in filas:
        print(f"{f['seguimiento_el']} [{f['estado']}] {f['empresa']} | {f['puesto']} | {f['proximo_paso']} | {f['url']}")
    return 0


def main():
    import registro

    for flujo in (sys.stdout, sys.stderr):
        flujo.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    registro.argumentos(parser)
    sub = parser.add_subparsers(dest="comando", required=True)

    p = sub.add_parser("check")
    p.add_argument("url")
    p.add_argument("--empresa")
    p.add_argument("--puesto")
    p.add_argument("--ubicacion")
    p.set_defaults(fn=cmd_check)

    p = sub.add_parser("add")
    p.add_argument("pares", nargs="+")
    p.set_defaults(fn=cmd_add)

    p = sub.add_parser("import")
    p.add_argument("archivo")
    p.set_defaults(fn=cmd_import)

    p = sub.add_parser("set")
    p.add_argument("url")
    p.add_argument("pares", nargs="+")
    p.set_defaults(fn=cmd_set)

    p = sub.add_parser("list")
    p.add_argument("--estado")
    p.add_argument("--ajuste")
    p.set_defaults(fn=cmd_list)

    sub.add_parser("validate").set_defaults(fn=cmd_validate)
    sub.add_parser("resumen").set_defaults(fn=cmd_resumen)

    p = sub.add_parser("migrar-csv", help="copiar un CSV existente a SQLite sin modificarlo")
    p.add_argument("archivo")
    p.set_defaults(fn=cmd_migrar_csv)

    p = sub.add_parser("historial", help="ver el historial local de una oferta")
    p.add_argument("url")
    p.set_defaults(fn=cmd_historial)

    p = sub.add_parser("seguimientos", help="ver seguimientos pendientes hasta una fecha")
    p.add_argument("--hasta", type=fecha_iso, default=hoy(), metavar="AAAA-MM-DD")
    p.set_defaults(fn=cmd_seguimientos)

    args = parser.parse_args()
    return args.fn(args, registro.elegir(args))


if __name__ == "__main__":
    from registro import sin_traza
    sys.exit(sin_traza(main))
