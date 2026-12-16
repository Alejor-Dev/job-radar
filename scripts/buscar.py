#!/usr/bin/env python3
"""Busca ofertas y deja candidatas para revisar. No registra ni postula nada.

Uso:
  python scripts/buscar.py [--detalle]   (--detalle: una línea por fuente)
  python scripts/buscar.py --palabras backend --dias 7 --anos-min 2
  python scripts/buscar.py --palabras "node,nestjs" --palabras api --sin-palabras "php,wordpress"

Lee fuentes.json y los filtros de config.json, consulta las APIs públicas de cada ATS y de las bolsas de empleo, y lee
con Scrapling las páginas públicas de Remote Rocketship. Filtra por puesto, seniority, ubicación, antigüedad,
años pedidos y palabras clave, quita lo que ya está en ofertas.csv y escribe candidatos.json.
Los filtros de la línea de comandos pisan los de config.json solo para esa corrida.

Reglas: solo páginas públicas, sin iniciar sesión, sin evadir protecciones y con pausa
entre pedidos. Si un sitio bloquea el acceso, se informa y se sigue con el resto.
"""
import argparse
import datetime as dt
import html
from functools import lru_cache
import json
import logging
import ranking
import pathlib
import re
import sys
import time
from urllib.parse import quote

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from cercania import cargar_zona
from condiciones import condiciones
from portales_ar import lectores_argentinos
from mercados import clasificar, compilar_mercados
from portales import lectores_internacionales
from monitoreo import Monitor
from ofertas import orden_cola, CSV_DEFECTO, clave_oferta, normalizar_url, leer  # noqa: E402
from config import CONFIG, agregar_filtros, filtros  # noqa: E402

RAIZ = pathlib.Path(__file__).resolve().parent.parent
PAUSA = 1.0

F = CONFIG["filtros"]
PUESTO_SI = re.compile(F["puesto_si"], re.I)
PUESTO_NO = re.compile(F["puesto_no"], re.I)
LUGAR_SI = re.compile(F["lugar_si"], re.I)
LUGAR_GLOBAL = re.compile(F["lugar_global"], re.I)
LUGAR_NO = re.compile(F["lugar_no"], re.I)
MERCADOS = compilar_mercados(CONFIG.get("mercados", {}))
EXTERIOR = {e.casefold() for e in CONFIG.get("empresas_exterior", [])}
PAIS = CONFIG.get("pais", "")
ROCKETSHIP_LUGARES = "|".join(map(re.escape, F.get("rocketship_lugares", []))) or "x^"
ANOS = re.compile(r"(\d{1,2})\s*\+?\s*(?:-\s*\d{1,2}\s*)?(?:years|year|yrs|años|anos)\b", re.I)
EMAIL = re.compile(r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}", re.I)
SIN_ETIQUETAS = re.compile(r"<[^>]+>")


def limpiar(texto):
    return re.sub(r"\s+", " ", SIN_ETIQUETAS.sub(" ", html.unescape(html.unescape(texto or "")))).strip()


def obtener(url):
    """Devuelve la respuesta, o None si falla. Nunca interrumpe la búsqueda completa."""
    from scrapling.fetchers import Fetcher

    time.sleep(PAUSA)
    try:
        respuesta = Fetcher.get(url, timeout=30)
    except Exception as error:
        print(f"  ERROR {url}: {type(error).__name__}")
        return None
    return respuesta


def json_de(url, etiqueta, fallos):
    respuesta = obtener(url)
    if respuesta is None or respuesta.status != 200:
        fallos.append(f"{etiqueta} ({getattr(respuesta, 'status', 'error')})")
        return None
    try:
        return json.loads(respuesta.body)
    except ValueError:
        fallos.append(f"{etiqueta} (respuesta no JSON)")
        return None


def desde_greenhouse(slug, fallos):
    datos = json_de(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true", f"greenhouse/{slug}", fallos)
    for j in (datos or {}).get("jobs", []):
        yield dict(
            fuente="Greenhouse", empresa=j.get("company_name") or slug, puesto=j.get("title", ""),
            ubicacion=(j.get("location") or {}).get("name", ""), url=j.get("absolute_url", ""),
            fecha=(j.get("first_published") or j.get("updated_at") or "")[:10], texto=limpiar(j.get("content")),
        )


def desde_lever(slug, fallos):
    datos = json_de(f"https://api.lever.co/v0/postings/{slug}?mode=json", f"lever/{slug}", fallos)
    for j in datos or []:
        categorias = j.get("categories") or {}
        creada = j.get("createdAt")
        listas = " ".join(f"{l.get('text', '')} {l.get('content', '')}" for l in j.get("lists") or [])
        yield dict(
            fuente="Lever", empresa=slug, puesto=j.get("text", ""),
            ubicacion=" ".join(filter(None, [categorias.get("location", ""), " ".join(categorias.get("allLocations") or []), j.get("workplaceType", "")])),
            url=j.get("hostedUrl", ""),
            fecha=dt.datetime.fromtimestamp(creada / 1000, dt.timezone.utc).date().isoformat() if creada else "",
            texto=limpiar(f"{j.get('descriptionPlain', '')} {listas}"),
        )


def desde_ashby(slug, fallos):
    datos = json_de(f"https://api.ashbyhq.com/posting-api/job-board/{slug}", f"ashby/{slug}", fallos)
    for j in (datos or {}).get("jobs", []):
        secundarias = " ".join(s.get("location", "") for s in j.get("secondaryLocations") or [])
        yield dict(
            modalidad={"Remote": "Remoto", "Hybrid": "Híbrido", "OnSite": "Presencial"}.get(
                j.get("workplaceType"), "Remoto" if j.get("isRemote") else None),
            fuente="Ashby", empresa=slug, puesto=j.get("title", ""),
            ubicacion=f"{j.get('location', '')} {secundarias}".strip(), url=j.get("jobUrl", ""),
            fecha=(j.get("publishedAt") or "")[:10], texto=limpiar(j.get("descriptionPlain") or j.get("descriptionHtml")),
        )


def desde_workable(slug, fallos):
    datos = json_de(f"https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true", f"workable/{slug}", fallos)
    for j in (datos or {}).get("jobs", []):
        partes = [j.get("city"), j.get("country")]
        for l in j.get("locations") or []:
            partes += [l.get("city"), l.get("country")]
        # Workable repite el país y a veces manda null: sin "None" y sin repetidos.
        ubicacion = " ".join(dict.fromkeys(p for p in partes if p))
        yield dict(
            modalidad="Remoto" if j.get("telecommuting") is True else None,
            fuente="Workable", empresa=(datos or {}).get("name") or slug, puesto=j.get("title", ""),
            ubicacion=ubicacion,
            url=j.get("url") or j.get("shortlink") or "", fecha=(j.get("published_on") or j.get("created_at") or "")[:10],
            texto=limpiar(j.get("description")),
        )


def desde_remote_rocketship(ruta, fallos):
    """Página HTML: toma los enlaces a ofertas. El detalle se verifica después en la oferta original."""
    url = f"https://www.remoterocketship.com/{ruta}"
    respuesta = obtener(url)
    if respuesta is None or respuesta.status != 200:
        fallos.append(f"remote_rocketship/{ruta} ({getattr(respuesta, 'status', 'error')})")
        return
    vistas = set()
    for enlace in respuesta.css('a[href*="/company/"][href*="/jobs/"]'):
        href = enlace.attrib.get("href", "")
        partes = re.search(r"/company/([^/]+)/jobs/([^/?#]+)", href)
        if not partes or href in vistas:
            continue
        vistas.add(href)
        slug = re.sub(r"-\d+$", "", partes.group(2))
        lugar = re.search(rf"({ROCKETSHIP_LUGARES})-remote$", slug)
        puesto = re.sub(r"-(?:[a-z]+-){0,2}remote$", "", slug).replace("-", " ")
        if not lugar or not PUESTO_SI.search(puesto) or PUESTO_NO.search(puesto):
            continue
        detalle_url = f"https://www.remoterocketship.com{href}" if href.startswith("/") else href
        detalle = obtener(detalle_url)
        if detalle is None or detalle.status != 200:
            fallos.append(f"remote_rocketship detalle {slug}")
            continue
        apply_url = next(
            (a.attrib.get("href", "") for a in detalle.css("a[href^='http']")
             if re.search(r"appl", a.get_all_text() or "", re.I) and "remoterocketship" not in a.attrib.get("href", "")),
            "",
        )
        yield dict(
            fuente="Remote Rocketship", modalidad="Remoto", empresa=partes.group(1), puesto=puesto,
            ubicacion=lugar.group(1).replace("-", " ").title(), url=apply_url or detalle_url,
            fecha="", texto=limpiar(detalle.get_all_text(separator=" ")),
        )


def fecha_de_epoch(segundos):
    return dt.datetime.fromtimestamp(segundos, dt.timezone.utc).date().isoformat() if segundos else ""


def desde_getonbrd(consulta, fallos):
    """Bolsa tech de LATAM. En modo internacional conserva los países originales, hasta la seniority configurada."""
    expandir = quote('["company"]')
    for pagina in (1, 2):
        url = f"https://www.getonbrd.com/api/v0/search/jobs?query={quote(consulta)}&per_page=50&page={pagina}&expand={expandir}"
        datos = json_de(url, f"getonbrd/{consulta}", fallos)
        for j in (datos or {}).get("data", []):
            a = j.get("attributes", {})
            paises = a.get("countries") or []
            remoto = a.get("remote_modality") == "fully_remote"
            if (not MERCADOS and not (PAIS in paises or remoto)) or ((a.get("seniority") or {}).get("data") or {}).get("id", 0) > F["getonbrd_seniority_max"]:
                continue
            compania = ((a.get("company") or {}).get("data") or {}).get("attributes") or {}
            yield dict(
                fuente="Get on Board", empresa=compania.get("name") or "", puesto=a.get("title", ""),
                ubicacion=", ".join(paises) if MERCADOS or PAIS in paises else "Latin America",
                modalidad={"fully_remote": "Remoto", "hybrid": "Híbrido", "no_remote": "Presencial"}.get(a.get("remote_modality")),
                url=(j.get("links") or {}).get("public_url", ""), fecha=fecha_de_epoch(a.get("published_at")),
                texto=limpiar(f"{a.get('description', '')} {a.get('functions', '')}"),
            )


def desde_himalayas(consulta, fallos):
    # Mantener la búsqueda de residencia y sumar páginas sin filtro de país.
    for pais in ([PAIS, ""] if MERCADOS and PAIS else [PAIS]):
        yield from paginas_himalayas(consulta, fallos, pais)


def paginas_himalayas(consulta, fallos, pais):
    filtro = f"&country={quote(pais)}" if pais else ""
    for pagina in (1, 2, 3):
        url = f"https://himalayas.app/jobs/api/search?q={quote(consulta)}{filtro}&page={pagina}"
        datos = json_de(url, f"himalayas/{consulta}", fallos)
        for j in (datos or {}).get("jobs", []):
            lugares = j.get("locationRestrictions") or []
            yield dict(
                fuente="Himalayas", empresa=j.get("companyName", ""), puesto=j.get("title", ""),
                ubicacion=", ".join(lugares) if lugares else ("Remote" if MERCADOS else "Worldwide"), modalidad="Remoto",
                url=j.get("applicationLink") or j.get("guid") or "", fecha=fecha_de_epoch(j.get("pubDate")),
                texto=limpiar(j.get("description")),
            )


def desde_remotive(consulta, fallos):
    datos = json_de(f"https://remotive.com/api/remote-jobs?search={quote(consulta)}", f"remotive/{consulta}", fallos)
    for j in (datos or {}).get("jobs", []):
        yield dict(
            fuente="Remotive", modalidad="Remoto", empresa=j.get("company_name", "").strip(), puesto=j.get("title", ""),
            ubicacion=j.get("candidate_required_location", ""), url=j.get("url", ""),
            fecha=(j.get("publication_date") or "")[:10], texto=limpiar(j.get("description")),
        )


def desde_remoteok(etiqueta, fallos):
    """Sus condiciones piden citar a Remote OK como fuente: se guarda su enlace."""
    datos = json_de(f"https://remoteok.com/api?tag={quote(etiqueta)}", f"remoteok/{etiqueta}", fallos)
    for j in (datos or [])[1:]:
        yield dict(
            fuente="Remote OK", modalidad="Remoto", empresa=j.get("company", ""), puesto=j.get("position", ""),
            ubicacion=j.get("location") or "", url=j.get("url", ""),
            fecha=(j.get("date") or "")[:10], texto=limpiar(j.get("description")),
        )


def compilar(f):
    """Deja listos los filtros que dependen de la corrida (config.json + línea de comandos)."""
    return dict(
        dias=f["antiguedad_maxima_dias"], anos_min=f["anos_minimos"], anos_max=f["anos_maximos"],
        palabras_si=[re.compile(g, re.I) for g in f["palabras_si"] if g],
        palabras_no=re.compile(f["palabras_no"], re.I) if f["palabras_no"] else None,
    )


def motivo_de_rechazo(o, hoy, f):
    if not PUESTO_SI.search(o["puesto"]):
        return "puesto"
    if PUESTO_NO.search(o["puesto"]) or PUESTO_NO.search(o.get("nivel", "")):
        return "seniority o stack"
    if not o["url"]:
        return "sin url"
    if MERCADOS:
        datos = clasificar(o, MERCADOS, PAIS, LUGAR_SI, LUGAR_GLOBAL, LUGAR_NO)
        if not datos:
            return "ubicacion"
        o.update(datos)
        if PAIS.lower() == "argentina":
            o["grupo"] = grupo(datos)
            if o["grupo"] == "argentina" and f.get("zona") and not f["zona"].evaluar(o):
                return "fuera de zona"
            if o["grupo"] == "revisar":
                o.setdefault("motivo", "Confirmar si admite trabajar desde Argentina")
            elif o["grupo"] == "internacional":
                o["motivo"] = "Alcance mundial" if datos["mercado"] == "Global" else "Alcance regional o multinacional"
            elif o["modalidad"] == "Remoto" and o.get("empresa", "").casefold() in EXTERIOR:
                o.update(grupo="internacional", prioridad=0, motivo="Empresa del exterior · admite Argentina")
            else:
                o["motivo"] = "Ubicación en Argentina"
    elif LUGAR_NO.search(o["ubicacion"]) or not (LUGAR_GLOBAL.search(o["ubicacion"]) or LUGAR_SI.search(o["ubicacion"] + " " + o["texto"][:1500])):
        return "ubicacion"
    if o.get("meses") and o["meses"] * 30 >= f["dias"]:
        return "antigua"
    if o["fecha"]:
        try:
            if (hoy - dt.date.fromisoformat(o["fecha"])).days > f["dias"]:
                return "antigua"
        except ValueError:
            pass
    pedidos = [int(n) for n in ANOS.findall(o["texto"]) if int(n) <= 15]
    if pedidos and max(pedidos) > f["anos_max"]:
        return "pide mas anos"
    if pedidos and max(pedidos) < f["anos_min"]:
        return "pide menos anos"
    todo = f"{o['puesto']} {o['texto']}"
    if not all(g.search(todo) for g in f["palabras_si"]):
        return "sin palabras clave"
    if f["palabras_no"] and f["palabras_no"].search(todo):
        return "palabra excluida"
    return None


@lru_cache(maxsize=1)
def zona_historica():
    return cargar_zona(CONFIG, RAIZ, json_de)


def grupo_pendiente(fila):
    """También filtra el historial previo a 2.1.1, sin borrar registros."""
    if not MERCADOS or PAIS.lower() != "argentina":
        return "general"
    if fila.get("grupo"):
        if fila["grupo"] == "argentina" and CONFIG.get("zona_local"):
            zona = zona_historica()
            if zona and not zona.evaluar(fila):
                return "excluida"
        return fila["grupo"]
    datos = clasificar(fila, MERCADOS, PAIS, LUGAR_SI, LUGAR_GLOBAL, LUGAR_NO)
    if not datos:
        return "excluida"
    if grupo(datos) == "argentina":
        zona = zona_historica()
        if zona:
            copia = {**fila, **datos}
            if not zona.evaluar(copia):
                return "excluida"
            return copia.get("grupo") or "argentina"
    return grupo(datos)


def grupo(datos):
    return {"Argentina": "argentina", "Alcance sin confirmar": "revisar"}.get(datos["mercado"], "internacional")


def autocomprobacion():
    hoy = dt.date(2026, 12, 1)
    base = dict(puesto="Backend Developer", url="https://x.com/1", ubicacion="Remote - Argentina", fecha="2026-11-28",
                texto="We use Node.js and PostgreSQL. 3+ years of experience.")

    def motivo(cambios=None, **args):
        a = argparse.Namespace(palabras=None, sin_palabras=None, dias=None, anos_min=None, anos_max=None)
        vars(a).update(args)
        return motivo_de_rechazo({**base, **(cambios or {})}, hoy, compilar(filtros(a)))

    assert motivo() is None
    assert motivo(palabras=["backend"]) is None
    assert motivo(palabras=["frontend,node"]) is None
    assert motivo(palabras=["backend", "python"]) == "sin palabras clave"
    assert motivo(palabras=["post"]) is None  # cuenta como principio de palabra: postgres
    assert motivo(palabras=["sql"]) == "sin palabras clave"  # pero no en el medio
    assert motivo(sin_palabras="php, postgresql") == "palabra excluida"
    assert motivo(dias=2) == "antigua"
    assert motivo(anos_min=4) == "pide menos anos"
    assert motivo(anos_max=2) == "pide mas anos"
    assert motivo({"texto": "Node.js"}, anos_min=4) is None  # si no dice años, no se descarta
    assert motivo({"fecha": ""}, dias=1) is None
    print("buscar.py: OK")
    return 0


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--detalle", action="store_true", help="una línea por fuente mientras busca")
    parser.add_argument("--test", action="store_true", help="comprobación rápida de los filtros, sin buscar")
    agregar_filtros(parser)
    args = parser.parse_args()
    if args.test:
        return autocomprobacion()
    f = compilar(filtros(args))
    logging.disable(logging.INFO)
    fuentes = json.loads((RAIZ / "fuentes.json").read_text(encoding="utf-8"))
    lectores = {
        "greenhouse": desde_greenhouse, "lever": desde_lever, "ashby": desde_ashby,
        "workable": desde_workable, "remote_rocketship": desde_remote_rocketship,
        "getonbrd": desde_getonbrd, "himalayas": desde_himalayas,
        "remotive": desde_remotive, "remoteok": desde_remoteok,
    }
    lectores.update(lectores_argentinos(obtener, limpiar))
    f["zona"] = cargar_zona(CONFIG, RAIZ, json_de)
    lectores.update(lectores_internacionales(json_de, limpiar, RAIZ))
    monitor = Monitor(RAIZ)
    registradas = leer(CSV_DEFECTO)
    urls = {normalizar_url(o["url"]) for o in registradas if o.get("url")}
    claves = {clave_oferta(o) for o in registradas} - {None}
    hoy = dt.date.today()
    fallos, candidatas, rechazos, vistas = [], [], {}, 0
    detalle = args.detalle
    for tipo, lector in lectores.items():
        for fuente in fuentes.get(tipo, []):
            antes_vistas, antes_cand = vistas, len(candidatas)
            for oferta in monitor.consultar(tipo, fuente, lector, fallos):
                vistas += 1
                motivo = motivo_de_rechazo(oferta, hoy, f)
                if motivo is None:
                    url, clave = normalizar_url(oferta["url"]), clave_oferta(oferta)
                    if url in urls or clave in claves:
                        motivo = "ya registrada"
                    else:
                        urls.add(url)
                        if clave:
                            claves.add(clave)
                if motivo:
                    rechazos[motivo] = rechazos.get(motivo, 0) + 1
                    continue
                oferta.update(condiciones(oferta, hoy, CONFIG))
                oferta["anos_pedidos"] = sorted({int(n) for n in ANOS.findall(oferta["texto"]) if int(n) <= 15})
                oferta["emails"] = sorted({e.lower() for e in EMAIL.findall(oferta["texto"]) if not e.lower().endswith(".png")})
                ranking.puntuar(oferta, CONFIG, hoy)
                oferta["extracto"] = oferta.pop("texto")[:1800]
                candidatas.append(oferta)
                monitor.nueva(tipo, fuente, oferta)
            if detalle:
                print(f"{tipo:<17} {str(fuente)[:30]:<30} {vistas - antes_vistas:>5} ofertas | pasan {len(candidatas) - antes_cand}", flush=True)
    monitor.guardar()
    candidatas.sort(key=orden_cola)
    salida = RAIZ / "candidatos.json"
    salida.write_text(json.dumps(candidatas, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Revisadas: {vistas} | URLs únicas: {len(monitor.urls)} | candidatas: {len(candidatas)} | filtradas: {rechazos}")
    if fallos:
        print(f"Incidencias de fuentes ({len(fallos)}): " + ", ".join(fallos))
    if not vistas and fallos:
        return 1
    for c in candidatas:
        print(f"- {c['empresa']} | {c['puesto']} | {c['ubicacion'][:60]} | {c['fecha']} | años={c['anos_pedidos']} | {c['url']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
