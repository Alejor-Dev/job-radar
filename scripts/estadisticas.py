"""Métricas de filas guardadas; el alcance de un aviso no dice dónde queda la empresa."""
from collections import Counter
from html import escape
from math import sqrt
from pathlib import Path

MAPA = Path(__file__).with_name("mapa-mundo.svg")
CENTROS = {
    "Argentina": (-64, -35), "Uruguay": (-56, -33), "Brasil": (-52, -12),
    "Chile": (-71, -36), "Colombia": (-74, 4), "México": (-102, 23),
    "Estados Unidos": (-99, 39), "Canadá": (-106, 58),
    "España": (-3.5, 40), "Portugal": (-8, 39.5), "Francia": (2, 46),
    "Alemania": (10, 51), "Países Bajos": (5, 52), "Irlanda": (-8, 53),
    "Reino Unido": (-3, 55), "Italia": (12, 42), "Suiza": (8, 47),
    "Austria": (14, 47.5), "Luxemburgo": (6, 49.7), "Suecia": (16, 61),
    "Noruega": (10, 62), "Dinamarca": (10, 56), "Finlandia": (26, 64),
    "Emiratos Árabes Unidos": (54, 24), "Arabia Saudita": (45, 24), "Qatar": (51, 25.3),
    "Singapur": (103.8, 1.3), "Japón": (138, 37), "Corea del Sur": (128, 36),
    "Australia": (135, -26), "Nueva Zelanda": (173, -42),
}


def agrupar(filas):
    """Un aviso cuenta una sola vez en cada mercado explícito; no repartir regiones entre países."""
    por_mercado = Counter()
    for f in filas:
        mercados = {m.strip() for m in (f.get("mercado") or "").split(",") if m.strip()}
        por_mercado.update(mercados or {"Sin clasificar"})
    return {
        "total": len(filas),
        "mercados": por_mercado,
        "estados": Counter(f.get("estado") or "Sin clasificar" for f in filas),
        "fuentes": Counter(f.get("fuente") or "Sin clasificar" for f in filas),
        "modalidades": Counter(f.get("modalidad") or "Sin confirmar" for f in filas),
    }


def grafico(nombre, conteos, limite=None):
    filas = sorted(conteos.items(), key=lambda par: (-par[1], par[0].casefold()))
    maximo = max(conteos.values(), default=1)
    ocultas = max(0, len(filas) - limite) if limite else 0
    partes = []
    for etiqueta, valor in filas[:limite]:
        etiqueta = escape(etiqueta)
        partes.append(f'<li><span>{etiqueta}</span><meter min="0" max="{maximo}" value="{valor}" '
                      f'aria-label="{etiqueta}: {valor} ofertas"></meter><strong>{valor}</strong></li>')
    nota = f'<p class="nota">Y {ocultas} más.</p>' if ocultas else ""
    return f'<section class="registro barras"><h2>{escape(nombre)}</h2><ol>{"".join(partes)}</ol>{nota}</section>'


def mapa(mercados):
    puntos = []
    for nombre, cantidad in sorted(mercados.items(), key=lambda par: (-par[1], par[0])):
        if nombre not in CENTROS:
            continue
        lng, lat = CENTROS[nombre]
        x, y, r = (lng+180)*2.5, (90-lat)*2.5, min(14, 3 + sqrt(cantidad)*2)
        titulo = f"{escape(nombre)}: {cantidad}"
        puntos.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}"><title>{titulo}</title></circle>')
    return f"""<svg class="mapa" viewBox="0 0 900 450" role="img" aria-labelledby="titulo-mapa">
<title id="titulo-mapa">Marcadores de países mencionados en los avisos. Los conteos también aparecen en la lista de mercados.</title>
<image href="/mapa-mundo.svg" width="900" height="450" aria-hidden="true"/>
<g>{"".join(puntos)}</g></svg>"""


def contenido(filas):
    datos = agrupar(filas)
    intro = f"""<section class="intro"><p class="etiqueta">INTERNATIONAL / ANÁLISIS GEOGRÁFICO</p>
<h1>Estadísticas del radar</h1><p>{datos["total"]} ofertas guardadas en el registro local.</p></section>"""
    if not filas:
        return intro + '<p class="registro vacio">Todavía no hay ofertas guardadas para calcular estadísticas.</p>'
    return f"""{intro}<section class="registro mapa-caja">
<h2>Mercados mencionados</h2><p class="nota">El tamaño del marcador representa la cantidad de avisos que mencionan el país.
No indica la sede de la empresa ni confirma la elegibilidad. Si un aviso admite varios destinos, puede aparecer en más de uno.</p>
{mapa(datos["mercados"])}
<p class="nota">Los alcances regionales y globales quedan en la lista, sin asignarse a un país. Cartografía: Natural Earth.</p>
</section><div class="estadisticas">
{grafico("Mercados", datos["mercados"])}{grafico("Estados", datos["estados"])}
{grafico("Modalidades", datos["modalidades"])}{grafico("Fuentes", datos["fuentes"], 12)}
</div>"""
