#!/usr/bin/env python3
"""Ciclo diario: busca ofertas, las registra en CSV o SQLite y prepara postulaciones.

Uso (desde cualquier carpeta):
  python scripts/diario.py
  python scripts/diario.py --enviar --max 8
  python scripts/diario.py --palabras backend --dias 7 --anos-min 2   (filtros: ver buscar.py)
  python scripts/diario.py --test

Sin --enviar solo deja borradores .eml en postulaciones/<fecha>/ y un reporte.
Solo en modo clásico, con --enviar manda por Gmail los mails de ofertas con ajuste alto o medio, hasta --max,
y marca la oferta como aplicada. Necesita EMAIL_USER y EMAIL_APP_PASSWORD en .env.

Reglas: registra ANTES de enviar, respeta duplicados, no toca LinkedIn/Indeed/Computrabajo,
y no manda nada a direcciones que no sean de contacto humano.
"""
import argparse
import datetime as dt
import json
import os
import pathlib
import re
import smtplib
import ssl
import subprocess
import sys
import tempfile
from email.message import EmailMessage
from urllib.parse import urlsplit

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from buscar import grupo_pendiente
from condiciones import CAMPOS, etiquetas
import monitoreo
import ranking
import registro
import ofertas  # noqa: E402
from config import CONFIG, agregar_filtros, argumentos_de_filtro, cargar_env  # noqa: E402

RAIZ = pathlib.Path(__file__).resolve().parent.parent
POSTULACIONES = RAIZ / "postulaciones"
CV = {k: RAIZ / v for k, v in CONFIG["cv"].items()}
PERFIL = CONFIG["perfil"]
AJUSTE = CONFIG["ajuste"]
STACK = re.compile(rf"\b({AJUSTE['stack']})\b", re.I)
ES = re.compile(r"\b(de|la|el|los|las|que|para|con|buscamos|experiencia|conocimientos|requisitos|postul|sueldo)\b", re.I)
EN = re.compile(r"\b(the|and|you|we|with|experience|requirements|looking|apply|team|role)\b", re.I)
MAIL_NO = re.compile(r"^(no-?reply|donotreply|do-not-reply|privacy|legal|abuse|postmaster|webmaster|unsubscribe|news)@", re.I)
# Los agregadores publican su propio mail de soporte en el aviso: mandarles el CV no sirve.
AGREGADORES = ("remoterocketship.com", "remoteok.com", "himalayas.app", "remotive.com", "getonbrd.com",
               "greenhouse.io", "lever.co", "ashbyhq.com", "workable.com", "manatal.com", "careers-page.com",
               "jobicy.com", "arbeitnow.com", "smartrecruiters.com", "recruitee.com")


def ajuste_de(extracto, puesto=""):
    encontrados = {m.lower() for m in STACK.findall(f"{puesto} {extracto}")}
    if len(encontrados) >= AJUSTE["alto_desde"]:
        return "alto"
    if len(encontrados) >= AJUSTE["medio_desde"]:
        return "medio"
    return "bajo"


def idioma_de(texto):
    return "es" if len(ES.findall(texto)) > len(EN.findall(texto)) else "en"


def mails_utiles(lista, url=""):
    host = re.sub(r"^www\.", "", urlsplit(url or "").netloc.lower())
    utiles = []
    for mail in lista:
        dominio = mail.split("@", 1)[1].lower()
        if MAIL_NO.match(mail) or any(dominio == a or dominio.endswith("." + a) for a in AGREGADORES):
            continue
        if host and (dominio == host or dominio.endswith("." + host)):
            continue
        utiles.append(mail)
    return utiles


def construir_mail(destino, oferta):
    idioma = idioma_de(f"{oferta['puesto']} {oferta['extracto']}")
    datos = {**PERFIL, "puesto": oferta["puesto"], "empresa": oferta["empresa"]}
    asunto = CONFIG["mail"][f"asunto_{idioma}"].format(**datos)
    cuerpo = CONFIG["mail"][f"cuerpo_{idioma}"].format(**datos)
    mail = EmailMessage()
    mail["From"] = PERFIL["email"]
    mail["To"] = destino
    mail["Subject"] = asunto
    mail.set_content(cuerpo)
    cv = CV[idioma]
    if cv.exists():
        mail.add_attachment(cv.read_bytes(), maintype="application", subtype="pdf", filename=cv.name)
    return mail


def guardar_borrador(carpeta, oferta, destino):
    mail = construir_mail(destino, oferta)
    nombre = re.sub(r"[^A-Za-z0-9]+", "_", f"{oferta['empresa']}_{oferta['puesto']}")[:60].strip("_")
    ruta = carpeta / f"{nombre or 'postulacion'}-{ofertas.id_aviso(oferta.get('url', ''))}.eml"
    ruta.write_bytes(bytes(mail))
    return ruta, mail


def enviar(mail, usuario, clave):
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context(), timeout=30) as s:
        s.login(usuario, clave)
        s.send_message(mail)


def buscar(detalle=False, extra=(), almacen=None):
    comando = [sys.executable, str(RAIZ / "scripts" / "buscar.py")] + (["--detalle"] if detalle else []) + list(extra)
    if almacen is not None:
        comando += [almacen.argumento, str(almacen.ruta)]
    if detalle:
        salida = subprocess.run(comando, text=True, encoding="utf-8")
    else:
        salida = subprocess.run(comando, capture_output=True, text=True, encoding="utf-8")
        for linea in salida.stdout.splitlines():
            if linea.startswith(("Revisadas", "Incidencias")):
                print(linea)
        if salida.returncode != 0:
            print(salida.stderr[-1500:])
    salida.check_returncode()
    ruta = RAIZ / "candidatos.json"
    return ofertas.json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else []


def main():
    for flujo in (sys.stdout, sys.stderr):
        flujo.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--enviar", action="store_true", help="manda los mails además de dejar borradores")
    parser.add_argument("--max", type=int, default=8, help="máximo de mails por corrida (por defecto 8)")
    parser.add_argument("--test", action="store_true", help="comprobación rápida sin buscar ni enviar")
    parser.add_argument("--detalle", action="store_true", help="muestra en vivo cada fuente que consulta la búsqueda")
    parser.add_argument("--sin-buscar", action="store_true", help="no busca; solo rearma el reporte y la cola desde el registro")
    agregar_filtros(parser)
    registro.argumentos(parser)
    args = parser.parse_args()
    if args.test:
        return autocomprobacion()

    almacen = registro.elegir(args)
    cargar_env()
    hoy = dt.date.today().isoformat()
    carpeta = POSTULACIONES / hoy
    try:
        candidatos = [] if args.sin_buscar else buscar(args.detalle, argumentos_de_filtro(args), almacen)
    except subprocess.CalledProcessError as error:
        print(f"La búsqueda falló (código {error.returncode}).", file=sys.stderr)
        return error.returncode
    print(f"Candidatas de buscar.py: {len(candidatos)}")

    filas = almacen.leer()
    nuevas = []
    for c in candidatos:
        ajuste = "" if c.get("solo_resumen") else ajuste_de(c.get("extracto", ""), c.get("puesto", ""))
        datos = {
            "fuente": c.get("fuente", ""), "empresa": c.get("empresa", ""), "puesto": c.get("puesto", ""),
            "ubicacion": c.get("ubicacion", ""), "modalidad": c.get("modalidad", "Sin confirmar"), "url": c.get("url", ""),
            **{k: c.get(k, "") for k in (*CAMPOS, *ranking.CAMPOS)},
            "grupo": c.get("grupo", ""),
            "mercado": c.get("mercado", ""), "prioridad": str(c.get("prioridad", "")),
            "ajuste": ajuste, "verificacion": "sin_verificar", "fecha_publicacion": c.get("fecha", ""),
            "notas": c.get("extracto", "")[:1500],
            "proximo_paso": "Revisar y postular" if mails_utiles(c.get("emails") or [], c.get("url", "")) else "Aplicar en el link",
        }
        resultado, detalle = ofertas.agregar(filas, datos)
        if resultado == "agregada":
            nuevas.append((c, datos))
        elif resultado == "invalida":
            print(f"INVALIDA: {detalle}")
    almacen.escribir(filas)
    if nuevas:
        carpeta.mkdir(parents=True, exist_ok=True)
        archivo = carpeta / "textos.json"
        textos = json.loads(archivo.read_text(encoding="utf-8")) if archivo.exists() else {}
        textos.update({c.get("url", ""): c.get("extracto", "") for c, _ in nuevas if c.get("url")})
        archivo.write_text(json.dumps(textos, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Registradas nuevas: {len(nuevas)}")

    usuario, clave = os.environ.get("EMAIL_USER", ""), os.environ.get("EMAIL_APP_PASSWORD", "")
    puede_enviar = bool(args.enviar and usuario and clave)
    if args.enviar and CONFIG.get("mercados"):
        puede_enviar = False
        print("Modo internacional: solo borradores. Revisá residencia y permiso de trabajo.")
    elif args.enviar and not puede_enviar:
        print("Falta EMAIL_USER o EMAIL_APP_PASSWORD en .env: quedan como borradores.")

    enviadas, borradores = [], []
    for c, datos in nuevas:
        if datos["grupo"] == "revisar":
            continue
        destinos = mails_utiles(c.get("emails") or [], c.get("url", ""))
        if not destinos:
            continue
        carpeta.mkdir(parents=True, exist_ok=True)
        ruta, mail = guardar_borrador(carpeta, c, destinos[0])
        borradores.append((datos, destinos[0], ruta))
        fila, _ = ofertas.buscar_duplicado(filas, datos["url"])
        if fila:
            fila.update(contacto=destinos[0], proximo_paso=f"Borrador listo: {ruta.relative_to(RAIZ)}")
        if puede_enviar and not datos["mercado"] and datos["ajuste"] in {"alto", "medio"} and len(enviadas) < args.max:
            try:
                enviar(mail, usuario, clave)
            except Exception as error:
                print(f"ERROR al enviar a {destinos[0]}: {type(error).__name__}: {error}")
                continue
            enviadas.append((datos, destinos[0]))
            if fila:
                fila.update(estado="aplicada", contacto=destinos[0], postulada_el=hoy,
                            proximo_paso="Seguimiento a los 5-7 días hábiles", ultima_actualizacion=hoy)

    grupos = {"internacional": [], "argentina": [], "revisar": [], "general": []}
    for fila in filas:
        if fila["estado"] == "nueva":
            categoria = grupo_pendiente(fila)
            if categoria in grupos:
                fila["grupo"] = categoria
                ranking.puntuar(fila, CONFIG, dt.date.fromisoformat(hoy))
                grupos[categoria].append(fila)
    for grupo in grupos.values():
        grupo.sort(key=ofertas.orden_cola)
    almacen.escribir(filas)
    cola = sorted(grupos["internacional"] + grupos["argentina"] + grupos["general"], key=ofertas.orden_cola)
    con_mail = [f for f in cola if "@" in f.get("contacto", "")]
    sin_mail = [f for f in cola if "@" not in f.get("contacto", "")]
    aplicadas_hoy = [f for f in filas if f["estado"] == "aplicada" and f.get("postulada_el") == hoy]
    detalle = lambda f: f"- {f.get('fuente', '')} | {f['empresa']} | {f['puesto']} ({f['ajuste'] or 'sin evaluar'}) | {f['ubicacion'][:60]} | {f.get('modalidad', '')} | {f.get('mercado', '')}"

    reporte = [f"# Diario {hoy}", "",
               f"Cola pendiente: {len(cola)} ofertas (alto={sum(f['ajuste'] == 'alto' for f in cola)}).", ""]
    if CONFIG.get("mercados"):
        reporte += ["Verificá residencia, autorización laboral y modalidad antes de aplicar.", ""]
    reporte.extend(ranking.top(cola))
    reporte.append(f"## Enviadas hoy ({len(aplicadas_hoy)})")
    reporte += [f"{detalle(f)} → {f['contacto']}" for f in aplicadas_hoy] or ["- ninguna"]
    for clave, titulo in (("internacional", "Remoto internacional desde Argentina"),
                          ("argentina", "Argentina · remoto, híbrido y presencial"),
                          ("revisar", "Por confirmar · alcance o ubicación"),
                          ("general", "Otras pendientes")):
        if not grupos[clave]:
            continue
        reporte += ["", f"## {titulo} ({len(grupos[clave])})"]
        for fila in grupos[clave]:
            contacto = f" | {fila['contacto']} | {fila.get('proximo_paso', '')}" if fila.get("contacto") else ""
            reporte.append(f"{detalle(fila)} | {fila['url']}{contacto}")
            if clave != "revisar":
                reporte.append(f"  - {fila['puntaje']}/100 · {fila['desglose']}")
                if ranking.resumen(fila):
                    reporte.append(f"  - {ranking.resumen(fila)}")
            if etiquetas(fila):
                reporte.append(f"  - {etiquetas(fila)}")
    if not args.sin_buscar:
        reporte.extend(monitoreo.resumen(RAIZ))
    POSTULACIONES.mkdir(exist_ok=True)
    salida = POSTULACIONES / f"diario-{hoy}.md"
    salida.write_text("\n".join(reporte) + "\n", encoding="utf-8")
    print(f"Enviadas: {len(aplicadas_hoy)} | con email: {len(con_mail)} | sin email: {len(sin_mail)}")
    print(f"Reporte: {salida}")
    return 0


def autocomprobacion():
    assert ajuste_de("React TypeScript Node.js NestJS PostgreSQL Docker") == "alto"
    assert ajuste_de("Buscamos vendedor con auto propio") == "bajo"
    assert idioma_de("Buscamos desarrollador con experiencia en Node") == "es"
    assert idioma_de("We are looking for a developer to join the team") == "en"
    assert mails_utiles(["no-reply@x.com", "jobs@acme.com"]) == ["jobs@acme.com"]
    assert mails_utiles(["support@remoterocketship.com"], "https://www.remoterocketship.com/company/x/jobs/y") == []
    assert mails_utiles(["rh@acme.com"], "https://www.remoterocketship.com/company/x") == ["rh@acme.com"]
    oferta = {"empresa": "Acme", "puesto": "Backend Developer", "extracto": "We are looking for Node"}
    with tempfile.TemporaryDirectory() as tmp:
        ruta, mail = guardar_borrador(pathlib.Path(tmp), oferta, "jobs@acme.com")
        assert ruta.exists() and mail["Subject"].startswith("Application:")
        if CV["en"].exists():
            assert any(p.get_filename() and p.get_filename().endswith(".pdf") for p in mail.iter_attachments())
    print("ok")
    return 0


if __name__ == "__main__":
    sys.exit(registro.sin_traza(main))
