#!/usr/bin/env python3
"""Panel local de solo lectura de Job Radar."""
import argparse
from collections import Counter
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import avisos
import estadisticas
import ofertas
import registro

GRUPOS = {
    "internacional": "Remoto internacional",
    "argentina": "Argentina",
    "revisar": "Por confirmar",
    "general": "General",
}
ESTADOS = ("nueva", "aplicada", "respondida", "entrevista", "oferta", "rechazada", "descartada")
EN_PROCESO = {"aplicada", "respondida", "entrevista", "oferta"}
POR_PAGINA = 25
ESTILO = Path(__file__).with_name("panel.css")
SCRIPT_AVISOS = Path(__file__).with_name("avisos.js")
HOST = "127.0.0.1"


def e(valor):
    return escape(str(valor or ""), quote=True)


def vinculo(url):
    try:
        p = urlsplit(url)
        if p.scheme in {"https", "http"} and p.hostname and not p.username and not p.password:
            return e(url)
    except ValueError:
        pass
    return ""


def pagina(titulo, cuerpo, *, activa="ofertas"):
    return f"""<!doctype html>
<html lang="es-AR"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(titulo)} · Job Radar</title><link rel="stylesheet" href="/panel.css">
<script src="/avisos.js" defer></script>
</head><body>
<header class="barra"><div class="marco">
<a class="marca" href="/">JOB<span>RADAR</span></a>
<nav aria-label="Secciones"><a href="/" {'aria-current="page"' if activa == 'ofertas' else ''}>Ofertas</a><a href="/estadisticas" {'aria-current="page"' if activa == 'estadisticas' else ''}>Estadísticas</a></nav>
<span class="local"><span aria-hidden="true"></span> Local · solo lectura</span>
</div></header>
<main class="marco">
<section class="aviso-local" aria-label="Avisos del navegador">
<button class="boton secundario" type="button" id="activar-avisos" aria-pressed="false">Activar avisos</button>
<span id="estado-avisos" role="status">Los avisos quedan en este navegador.</span>
</section>
{cuerpo}
</main>
<footer class="marco">INTERNATIONAL <span>•</span> Tus registros se leen en este equipo.</footer>
</body></html>"""


def tarjetas(filas):
    estados = Counter(f.get("estado") for f in filas)
    resumen = (
        ("REGISTRO", len(filas), "Ofertas guardadas"),
        ("ALCANCE", sum(f.get("grupo") == "internacional" for f in filas), "Remotas internacionales"),
        ("SEGUIMIENTO", sum(estados[s] for s in EN_PROCESO), "En proceso"),
        ("POR CONFIRMAR", sum(f.get("grupo") == "revisar" for f in filas), "Ubicación por revisar"),
    )
    return '<section class="metricas" aria-label="Resumen del registro">' + "".join(
        f'<article><small>{e(etiqueta)}</small><strong>{n}</strong><span>{e(texto)}</span></article>'
        for etiqueta, n, texto in resumen) + "</section>"


def opciones(valores, elegido):
    return "".join(f'<option value="{e(v)}"{" selected" if v == elegido else ""}>{e(l)}</option>'
                   for v, l in valores)


def filtradas(filas, q, estado, grupo):
    buscado = ofertas.normalizar_texto(q)
    return [f for f in filas if (not estado or f.get("estado") == estado)
            and (not grupo or f.get("grupo") == grupo)
            and buscado in ofertas.normalizar_texto(f"{f.get('puesto', '')} {f.get('empresa', '')} {f.get('ubicacion', '')}")]


def orden_seguro(fila):
    try:
        return ofertas.orden_cola(fila)
    except (TypeError, ValueError):
        return ofertas.orden_cola({**fila, "puntaje": "", "cobertura": ""})


def id_fila(f):
    try:
        return ofertas.id_aviso(f["url"]) if f.get("url") else ""
    except ValueError:
        return ""


def fila_tabla(f):
    identificador = id_fila(f)
    destino = "/oferta?" + urlencode({"id": identificador})
    puesto = e(f.get("puesto"))
    if identificador:
        puesto = f'<a class="puesto" href="{e(destino)}">{puesto}</a>'
    puntaje = f.get("puntaje", "")
    encaje = e(puntaje) if puntaje not in ("", None) else "—"
    alcance = e(GRUPOS.get(f.get("grupo"), "Sin clasificar"))
    estado = e(f.get("estado") or "Sin estado")
    lugar = e(f.get("ubicacion") or "Sin ubicación")
    modalidad = e(f.get("modalidad") or "Por confirmar")
    return f"""<tr>
<td>{puesto}<br><span>{e(f.get("empresa"))}</span>
  <div class="oferta-movil">
    <div>{lugar} · {modalidad}</div>
    <div>{alcance}</div><div class="resumen-movil"><span class="estado">{estado}</span><span>Encaje: {encaje}{"/100" if encaje != "—" else ""}</span></div>
  </div>
</td>
<td>{lugar}<br><span>{modalidad}</span></td>
<td>{alcance}</td>
<td><span class="estado">{estado}</span></td>
<td>{encaje}</td>
</tr>"""



def portada(filas, query):
    q = query.get("q", [""])[0][:100]
    estado = query.get("estado", [""])[0]
    grupo = query.get("grupo", [""])[0]
    estado = estado if estado in ESTADOS else ""
    grupo = grupo if grupo in GRUPOS else ""
    filas_filtradas = sorted(filtradas(filas, q, estado, grupo), key=orden_seguro)
    paginas = max(1, (len(filas_filtradas) + POR_PAGINA - 1) // POR_PAGINA)
    try:
        actual = min(paginas, max(1, int(query.get("pagina", ["1"])[0])))
    except ValueError:
        actual = 1
    muestra = filas_filtradas[(actual-1)*POR_PAGINA:actual*POR_PAGINA]

    def enlace(n, etiqueta):
        if 1 <= n <= paginas:
            url = "/?" + urlencode({"q": q, "estado": estado, "grupo": grupo, "pagina": n})
            return f'<a class="boton secundario" href="{e(url)}">{etiqueta}</a>'
        return ""

    suma = len(filas_filtradas)
    resultados = f"{suma} {'resultado' if suma == 1 else 'resultados'}"
    cuerpo = f"""<section class="intro"><p class="etiqueta">INTERNATIONAL / PANEL DE BÚSQUEDA</p>
<h1>Radar de oportunidades</h1>
<p>Revisá el encaje y el avance de cada oferta. El puntaje es orientativo, no una garantía.</p></section>
{tarjetas(filas)}
<section class="registro" aria-labelledby="titulo-ofertas">
<div class="encabezado"><h2 id="titulo-ofertas">Ofertas guardadas</h2><span>{resultados}</span></div>
<form action="/" method="get" class="filtros">
<label>Buscar<input type="search" name="q" maxlength="100" value="{e(q)}" placeholder="Puesto, empresa o ciudad"></label>
<label>Estado<select name="estado">{opciones([("", "Todos los estados"), *((s, s.title()) for s in ESTADOS)], estado)}</select></label>
<label>Alcance<select name="grupo">{opciones([("", "Todos los alcances"), *GRUPOS.items()], grupo)}</select></label>
<button class="boton" type="submit">Filtrar</button><a class="limpiar" href="/">Limpiar</a>
</form>"""
    if muestra:
        cuerpo += """<div class="tabla"><table><thead><tr><th scope="col">Puesto</th><th scope="col">Ubicación</th>
<th scope="col">Alcance</th><th scope="col">Estado</th><th scope="col">Encaje / 100</th></tr></thead><tbody>"""
        cuerpo += "".join(fila_tabla(f) for f in muestra)
        cuerpo += f"""</tbody></table></div><nav class="paginacion" aria-label="Páginas de ofertas">
{enlace(actual - 1, "‹ Anterior")}<span>Página {actual} de {paginas}</span>{enlace(actual + 1, "Siguiente ›")}</nav>"""
    else:
        cuerpo += '<p class="vacio">No hay ofertas con estos filtros. Probá limpiar los filtros o ejecutar la búsqueda local.</p>'
    return pagina("Ofertas", cuerpo + "</section>")


def separador(fecha):
    return f" · {e(fecha)}" if fecha else ""


def ficha(f, eventos=None):
    titulo, empresa = e(f.get("puesto")), e(f.get("empresa"))
    url = vinculo(f.get("url", ""))
    original = f'<a class="boton" href="{url}" rel="noreferrer noopener">Abrir aviso original ↗</a>' if url else ""
    campos = (("Estado", f.get("estado")), ("Ubicación", f.get("ubicacion")),
              ("Modalidad", f.get("modalidad")), ("Alcance", GRUPOS.get(f.get("grupo"))),
              ("Encaje / 100", f.get("puntaje")), ("Cobertura del puntaje", f.get("cobertura")),
              ("Coincidencias", f.get("coincidencias")), ("Brechas", f.get("brechas")),
              ("Próximo paso", f.get("proximo_paso")), ("Seguimiento para", f.get("seguimiento_el")))
    detalle = "".join(f'<div><dt>{e(etiqueta)}</dt><dd>{e(valor) if valor not in ("",None) else "—"}</dd></div>'
                      for etiqueta, valor in campos)
    historial = ""
    if eventos:
        items = "".join(
            f'<li><time>{e(ev["registrado_en"])}</time><strong>{e(ev["estado_anterior"] + " → " if ev["estado_anterior"] else "")}{e(ev["estado"])}</strong>'
            f'<span>{e(ev["tipo"].replace("_", " "))}{separador(ev["seguimiento_el"])}</span></li>'
            for ev in reversed(eventos))
        historial = f'<section class="registro historial"><h2>Historial de esta oferta</h2><ol>{items}</ol></section>'
    return pagina("Detalle", f"""<section class="intro"><a href="/">‹ Todas las ofertas</a>
<p class="etiqueta">{empresa}</p><h1>{titulo}</h1><p>{e(f.get("desglose") or "")}</p>{original}</section>
<section class="registro detalle"><h2>Datos de la oferta</h2><dl>{detalle}</dl></section>{historial}""")


def crear_servidor(almacen, puerto=8765):
    if isinstance(almacen, registro.RegistroSQLite):
        almacen = registro.RegistroSQLite(almacen.ruta, solo_lectura=True)
        almacen.leer()  # Validar antes de abrir el puerto, sin inicializar ni migrar.
    class Panel(BaseHTTPRequestHandler):
        def log_message(self, formato, *args):
            pass  # No registrar búsquedas ni identificadores.

        def _enviar(self, codigo, texto, tipo="text/html; charset=utf-8"):
            cuerpo = texto.encode("utf-8") if isinstance(texto, str) else texto
            self.send_response(codigo)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(cuerpo)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; img-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(cuerpo)

        def do_GET(self):
            host = f"{HOST}:{self.server.server_port}"
            if self.headers.get_all("Host") != [host]:
                return self._enviar(400, "El panel solo responde a su dirección local.", "text/plain; charset=utf-8")
            try:
                partes = urlsplit(self.path)
                if partes.netloc or partes.scheme or len(self.path) > 4096:
                    raise ValueError
                q = parse_qs(partes.query, max_num_fields=12)
            except ValueError:
                return self._enviar(400, "Consulta inválida.", "text/plain; charset=utf-8")

            if partes.path == "/panel.css":
                return self._enviar(200, ESTILO.read_bytes(), "text/css; charset=utf-8")
            if partes.path == "/avisos.js":
                return self._enviar(200, SCRIPT_AVISOS.read_bytes(), "text/javascript; charset=utf-8")
            if partes.path == "/mapa-mundo.svg":
                return self._enviar(200, estadisticas.MAPA.read_bytes(), "image/svg+xml")
            try:
                if partes.path == "/api/avisos":
                    return self._enviar(200, json.dumps(avisos.hoy(almacen.leer())), "application/json; charset=utf-8")
                if partes.path == "/estadisticas":
                    return self._enviar(200, pagina("Estadísticas", estadisticas.contenido(almacen.leer()), activa="estadisticas"))
                if partes.path == "/":
                    return self._enviar(200, portada(almacen.leer(), q))
                if partes.path == "/oferta":
                    identificador = q.get("id", [""])[0]
                    for f in almacen.leer():
                        if identificador and id_fila(f) == identificador:
                            eventos = almacen.historial(f["url"]) if isinstance(almacen, registro.RegistroSQLite) else None
                            return self._enviar(200, ficha(f, eventos))
            except (OSError, registro.ErrorRegistro):
                return self._enviar(500, pagina("Registro no disponible", "<h1>No pude leer el registro local.</h1>"))
            return self._enviar(404, pagina("No encontrado", '<h1>No encontrado</h1><a href="/">Volver al panel</a>'))

        do_HEAD = do_GET

        def do_POST(self):
            return self._enviar(405, "El panel es de solo lectura.", "text/plain; charset=utf-8")

    return ThreadingHTTPServer((HOST, puerto), Panel)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    registro.argumentos(parser)
    parser.add_argument("--puerto", type=int, default=8765, help="puerto en 127.0.0.1 (por defecto, 8765)")
    args = parser.parse_args()
    if not 0 <= args.puerto <= 65535:
        parser.error("el puerto debe estar entre 0 y 65535")
    almacen = registro.elegir(args)
    with crear_servidor(almacen, args.puerto) as servidor:
        print(f"Panel local: http://{HOST}:{servidor.server_port}/  (Ctrl+C para cerrar)", flush=True)
        try:
            servidor.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(registro.sin_traza(main))
