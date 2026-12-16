"""Señales explícitas en el aviso. No se infiere moneda a partir del país."""
import datetime as dt
import re
from zoneinfo import ZoneInfo
from ofertas import normalizar_texto

CAMPOS = ("contratacion", "moneda", "ingles", "horario_ar", "distancia_km", "motivo")
ZONAS = {"ET": "America/New_York", "CT": "America/Chicago", "MT": "America/Denver",
         "PT": "America/Los_Angeles", "ART": "America/Argentina/Buenos_Aires"}
FIJAS = {"UTC": 0, "GMT": 0, "PST": -8, "PDT": -7, "EST": -5, "EDT": -4,
         "CST": -6, "CDT": -5, "CET": 1, "CEST": 2}
HORA = r"(\d{1,2})(?::([0-5]\d))?\s*(am|pm)?"
JORNADA = re.compile(r"\b" + HORA + r"\s*(?:-|–|—|to|a)\s*" + HORA +
                     r"\s*((?:UTC|GMT)\s*[+-]\s*\d{1,2}|"
                     + "|".join([*ZONAS, *FIJAS]) + r")\b(?!:)", re.I)


def horario(texto, fecha, ventana):
    m = JORNADA.search(texto)
    if not m:
        return ""
    if m[3] and not m[6]:
        return ""
    zona = m[7].upper().replace(" ", "")
    if zona in ZONAS:
        origen = ZoneInfo(ZONAS[zona])
    else:
        offset = FIJAS[zona] if zona in FIJAS else int(zona[3:])
        if not -12 <= offset <= 14:
            return ""
        origen = dt.timezone(dt.timedelta(hours=offset))
    horas = []
    for pos in (1, 4):
        h, minutos, sufijo = int(m[pos]), int(m[pos+1] or 0), m[pos+2]
        if h > 23 or (sufijo and not 1 <= h <= 12):
            return ""
        if sufijo:
            h = h % 12 + (12 if sufijo.lower() == "pm" else 0)
        horas.append(dt.datetime.combine(fecha, dt.time(h, minutos), origen))
    inicio, fin = horas
    if fin <= inicio:
        fin += dt.timedelta(days=1)
    ar = ZoneInfo("America/Argentina/Buenos_Aires")
    inicio, fin = inicio.astimezone(ar), fin.astimezone(ar)
    if fin - inicio > dt.timedelta(hours=16):
        return ""
    comunes = 0
    for dia in {inicio.date(), fin.date()}:
        desde, hasta = [dt.datetime.combine(dia, dt.time.fromisoformat(h), ar) for h in ventana]
        comunes += max(0, (min(fin, hasta) - max(inicio, desde)).total_seconds())
    return f"{inicio:%H:%M}–{fin:%H:%M} ART · {comunes/3600:g} h en común"


def ingles(t):
    idioma = r"(?:ingles|english)"
    if re.search(r"\b(?:no english required|english (?:is )?not required|sin ingles|no (?:se )?requiere ingles)\b", t):
        return "No requerido"
    nivel = r"(?:[abc][12]|upper intermediate|intermedio alto|avanzado|fluido|fluent|advanced|intermediate|intermedio|basic|basico|native|nativo)"
    minimo = re.search(rf"\b{idioma}\b.{{0,25}}?\b(?:minimo|minimum|min) ([abc][12])\b", t)
    if minimo:
        return "Mínimo " + minimo[1].upper()
    m = re.search(rf"\b{idioma}\b(?: \w+){{0,3}}? ({nivel})\b|\b({nivel}) (?:level (?:of )?)?{idioma}\b", t)
    if m:
        valor = (m[1] or m[2]).upper()
        codigo = re.search(r"\b[abc][12]\b", t[max(0,m.start()-6):m.end()+5])
        return codigo[0].upper() if codigo else valor
    if re.search(r"\b(?:english (?:is )?required|ingles (?:obligatorio|excluyente)|must speak english)\b", t):
        return "Requerido, sin nivel"
    return "Mencionado" if re.search(rf"\b{idioma}\b", t) else ""


def importe_no_aplicable(texto, inicio):
    """Omitir beneficios y bandas explícitamente acotadas a otro mercado."""
    contexto = normalizar_texto(texto[max(0, inicio-100):inicio+48])
    if re.search(r"\b(?:us|u s|united states|canada|uk|eu) (?:based )?(?:candidates|residents|employees|only)\b"
                 r"|\b(?:based in|located in|range for) (?:the )?(?:us|u s|united states|uk|canada)\b", contexto):
        return True
    return bool(re.search(r"(?:budget|allowance|reimbursement|stipend|bonus|presupuesto|bono|reintegro)"
                          r"[^.!?;]{0,36}$", texto[max(0, inicio-55):inicio], re.I))


def condiciones(o, hoy, config):
    texto = f"{o.get('puesto', '')} {o.get('texto') or o.get('notas') or ''}"
    t = normalizar_texto(texto)
    contrato = ""
    if re.search(r"\b(?:no contractors?|not (?:an? )?(?:independent )?contractor|sin modalidad contractor)\b", t):
        contrato = "Sin contractor"
    elif re.search(r"\b(?:contractor|freelance|freelancer|contratista independiente|b2b contract)\b", t):
        contrato = "Contractor / freelance"
    elif "relacion de dependencia" in t:
        contrato = "Relación de dependencia"
    monedas = []
    for codigo, patron in [("USD", r"\bUSD\b|\bUS\$|U\$S|d[oó]lares estadounidenses"), ("EUR", r"\bEUR\b|€|\beuros?\b")]:
        for m in re.finditer(patron, texto, re.I):
            if importe_no_aplicable(texto, m.start()):
                continue
            contexto = texto[max(0, m.start()-75):m.end()+40]
            if re.search(r"salary|compensation|salario|sueldo|pago|remuneraci[oó]n|paid in|per (?:month|year|hour)|mensual|anual|/\s*(?:mo|mes|month|hour|year|h)\b", contexto, re.I):
                monedas.append(codigo)
                break
    return dict(contratacion=contrato, moneda=" / ".join(monedas), ingles=ingles(t),
                horario_ar=horario(texto, hoy, config.get("horario_ar", ["09:00", "18:00"])))


def etiquetas(fila):
    datos = [fila.get("motivo"), fila.get("contratacion"), fila.get("moneda")]
    for campo, prefijo, sufijo in [("ingles", "Inglés: ", ""), ("horario_ar", "", ""),
                                   ("distancia_km", "", " km aprox.")]:
        if fila.get(campo) not in (None, ""):
            datos.append(f"{prefijo}{fila[campo]}{sufijo}")
    return " · ".join(x for x in datos if x)
