"""Ranking explicable para la búsqueda, el reporte y la cola de postulaciones."""
import datetime as dt
import re


PESOS = {"Tecnología": 30, "Experiencia": 20, "Ubicación": 15, "Salario": 15,
         "Inglés": 10, "Horario": 5, "Antigüedad": 5}
CAMPOS = ("puntaje", "cobertura", "desglose", "coincidencias", "brechas", "tecnologias",
          "experiencia_min", "salario_min", "salario_max", "divisa", "periodo", "jornada")
NIVELES = ["A1", "A2", "B1", "B2", "C1", "C2"]
MONEDA = r"(?:\b(?:USD|EUR|ARS)\b|US\$|U\$S|€|AR\$|\$)"
IMPORTE = r"(?:\d{1,3}(?:[., ]\d{3})+|\d+)(?:[.,]\d{1,2})?[kK]?"
RANGO = re.compile(
    rf"(?<![\w.,])({MONEDA})?\s*({IMPORTE})\s*({MONEDA})?"
    rf"(?:\s*(?:[-–—]|to\b|a\b|hasta\b)\s*({MONEDA})?\s*({IMPORTE})\s*({MONEDA})?)?(?!\w)", re.I)
DIVISAS = {"US$": "USD", "U$S": "USD", "€": "EUR", "AR$": "ARS"}
ANIOS = re.compile(
    r"(?<!\w)(?<!\d[.,])(?P<minimo>\d{1,2})(?:\s*\+)?\s*"
    r"(?:(?:[-–—]|a|hasta|to|and|y)\s*(?P<maximo>\d{1,2})(?:\s*\+)?\s*)?"
    r"(?:years?|yrs?|años?|anos?)\b", re.I)
# Evitar que la antigüedad de la empresa descarte a quien cumple los requisitos.
HISTORIA_ANTES = re.compile(
    r"\b(?:hace|(?:empresa|compañía|compania|organización|organizacion|startup|company|business|firm)"
    r"\s+(?:con|de|lleva|tiene|with|has|of)|(?:tenemos|llevamos|we have))"
    r"\s+(?:(?:más de|mas de|over|more than|casi|nearly)\s+)?$", re.I)
HISTORIA_DESPUES = re.compile(
    r"\s+(?:de (?:trayectoria|historia|existencia|antigüedad)|en el mercado|"
    r"ago|in business(?=\s*(?:[.!?,;]|$))|on the market|of history)\b", re.I)


def anios_pedidos(texto):
    """Mínimos distintos que menciona el aviso, no una suma de experiencias."""
    pedidos = set()
    for m in ANIOS.finditer(texto or ""):
        minimo = int(m["minimo"])
        if minimo > 15 or (m["maximo"] and int(m["maximo"]) < minimo):
            continue
        if (HISTORIA_ANTES.search(texto, max(0, m.start() - 80), m.start())
                or HISTORIA_DESPUES.match(texto, m.end())):
            continue
        pedidos.add(minimo)
    return sorted(pedidos)


def importe(valor):
    n = re.sub(r"[., ](?=\d{3}\b|\d{3}[kK])", "", valor)
    return float(n.rstrip("kK").replace(",", ".")) * (1000 if n[-1] in "kK" else 1)


def salario(texto):
    """El signo $ solo no identifica una moneda. Nunca se convierte entre divisas."""
    from condiciones import importe_no_aplicable
    for m in RANGO.finditer(texto):
        if not any(m[i] for i in (1, 3, 4, 6)) or importe_no_aplicable(texto, m.start()):
            continue
        contexto = texto[max(0, m.start()-48):m.end()+42]
        divisas = {DIVISAS.get(d.upper(), d.upper()) for d in re.findall(MONEDA, m[0], re.I) if d != "$"}
        if not divisas:
            divisas = {d.upper() for d in re.findall(r"\b(?:USD|EUR|ARS)\b", contexto, re.I)}
        if len(divisas) != 1:
            continue
        periodo = ""
        for nombre, patron in [("hora", r"hour(?:ly)?|hora|hr|/h\b"),
                               ("mes", r"month(?:ly)?|mensual(?:es)?|mes|/mo\b"),
                               ("año", r"annual(?:ly)?|anual(?:es)?|year(?:ly)?|año|/yr\b")]:
            if re.search(rf"(?:\b|/)(?:{patron})\b", contexto, re.I):
                periodo = nombre
                break
        if not (periodo or m[5] or re.search(r"salary|compensation|pay range|salario|sueldo|remuneraci", contexto, re.I)):
            continue
        minimo, maximo = importe(m[2]), importe(m[5] or m[2])
        if m[5] and m[5].lower().endswith("k") and not m[2].lower().endswith("k") and minimo < 1000:
            minimo *= 1000
        if not 0 < minimo <= maximo:
            continue
        return dict(salario_min=f"{minimo:g}" if minimo < 1e6 else str(round(minimo)),
                    salario_max=f"{maximo:g}" if maximo < 1e6 else str(round(maximo)),
                    divisa=divisas.pop(), periodo=periodo)
    return {}


def extraer(fila, config):
    from condiciones import JORNADA
    cuerpo = fila.get("texto") or fila.get("extracto") or fila.get("notas", "")
    texto = f"{fila.get('puesto', '')} {cuerpo}"
    agente = config["agente"]
    catalogo = agente["stack"] + agente["brecha"] + config.get("ranking", {}).get("catalogo", [])
    tecnologias = sorted({nombre for nombre, patron in catalogo if re.search(patron, texto, re.I)})
    anios = anios_pedidos(cuerpo)
    turno = JORNADA.search(texto)
    return dict(tecnologias=", ".join(tecnologias), experiencia_min=str(max(anios, default="")),
                jornada=turno[0] if turno else "", **salario(cuerpo))


def puntuar(fila, config, hoy):
    from condiciones import horario
    perfil = config.get("ranking", {})
    if not fila.get("desglose"):
        fila.update(extraer(fila, config))
    puntos = dict.fromkeys(PESOS)
    stack = {nombre for nombre, _ in config["agente"]["stack"]}
    detectadas = set(filter(None, fila.get("tecnologias", "").split(", ")))
    matches = detectadas & stack
    fila["coincidencias"] = ", ".join(sorted(matches))
    fila["brechas"] = ", ".join(sorted(detectadas - stack))
    if detectadas:
        # La proporción mide afinidad. Tres coincidencias distintas completan la evidencia.
        puntos["Tecnología"] = round(21 * len(matches) / len(detectadas) + 3 * min(len(matches), 3), 1)
    pedido = fila.get("experiencia_min")
    if pedido and perfil.get("experiencia") is not None:
        puntos["Experiencia"] = max(0, 20 - 5 * max(0, int(pedido) - perfil["experiencia"]))
    if fila.get("grupo") == "internacional" and fila.get("modalidad") == "Remoto":
        puntos["Ubicación"] = 15
    elif fila.get("grupo") == "argentina":
        puntos["Ubicación"] = {"Remoto": 12, "Híbrido": 10, "Presencial": 10}.get(fila.get("modalidad"))
    moneda = fila.get("divisa") or fila.get("moneda")
    if moneda:
        puntos["Salario"] = 10 if moneda in ("USD", "EUR", "USD / EUR") else 5
        piso = perfil.get("minimos_mensuales", {}).get(moneda)
        if piso and fila.get("salario_min") and fila.get("periodo") in ("mes", "año"):
            meta = piso * (12 if fila["periodo"] == "año" else 1)
            puntos["Salario"] = 15 if float(fila["salario_min"]) >= meta else (
                10 if float(fila["salario_max"]) >= meta else 0)
    ingles = fila.get("ingles", "")
    nivel = re.search(r"\b[A-C][12]\b", ingles)
    if ingles == "No requerido":
        puntos["Inglés"] = 10
    elif nivel and perfil.get("ingles") in NIVELES:
        puntos["Inglés"] = 10 if NIVELES.index(perfil["ingles"]) >= NIVELES.index(nivel[0]) else 0
    if fila.get("jornada"):
        fila["horario_ar"] = horario(fila["jornada"], hoy, config.get("horario_ar", ["09:00", "18:00"]))
    comunes = re.search(r"([\d.]+) h en común", fila.get("horario_ar", ""))
    if comunes:
        puntos["Horario"] = round(5 * min(1, float(comunes[1]) / 8), 1)
    fecha = fila.get("fecha_publicacion", fila.get("fecha"))
    if fecha:
        try:
            dias = (hoy - dt.date.fromisoformat(fecha)).days
            if dias >= 0:
                puntos["Antigüedad"] = 5 if dias <= 3 else 4 if dias <= 7 else 2 if dias <= 30 else 0
        except ValueError:
            pass
    fila["cobertura"] = sum(PESOS[k] for k, v in puntos.items() if v is not None)
    fila["puntaje"] = round(sum(v if v is not None else PESOS[k]/2 for k, v in puntos.items()), 1)
    fila["desglose"] = " · ".join(f"{k} {v:g}/{PESOS[k]}" if v is not None else f"{k} s/d"
                                  for k, v in puntos.items())


def resumen(f):
    partes = []
    if f.get("salario_min"):
        rango = str(f["salario_min"])
        if f["salario_min"] != f["salario_max"]:
            rango += "–" + str(f["salario_max"])
        partes.append(f"{f['divisa']} {rango}" + (f"/{f['periodo']}" if f.get("periodo") else " (período sin indicar)"))
    if f.get("experiencia_min"):
        partes.append(f"{f['experiencia_min']}+ años")
    if f.get("coincidencias"):
        partes.append("Coinciden " + f["coincidencias"])
    if f.get("brechas"):
        partes.append("Revisar " + f["brechas"])
    return " · ".join(partes)


def destacados(cola):
    """Una sola entrada por empresa y título. Las variantes siguen en la cola."""
    vistas = set()
    for f in cola:
        clave = (f["empresa"].strip().casefold(), f["puesto"].strip().casefold())
        if clave in vistas or f.get("grupo") in ("revisar", "excluida") or f.get("estado") != "nueva":
            continue
        vistas.add(clave)
        yield f
        if len(vistas) == 10:
            break


def top(cola):
    lineas = ["## Top 10 del día", "",
              "La puntuación mide compatibilidad. Los criterios sin datos (s/d) suman la mitad de su peso.",
              "La cobertura indica el peso de los criterios con información.", ""]
    seleccion = list(destacados(cola))
    from condiciones import etiquetas
    for i, f in enumerate(seleccion, 1):
        lineas += [f"{i}. **{f['puntaje']}/100** · [{f['puesto']}]({f['url']}) — {f['empresa']} · "
                   f"{f['modalidad']} · cobertura {f['cobertura']}%",
                   f"    - {f['desglose']}"]
        if etiquetas(f):
            lineas.append(f"    - {etiquetas(f)}")
        if resumen(f):
            lineas.append(f"    - {resumen(f)}")
    if not seleccion:
        lineas.append("Sin pendientes elegibles.")
    return lineas + [""]
