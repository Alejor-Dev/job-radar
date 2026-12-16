"""Listados públicos de Argentina. No se siguen enlaces de postulación."""
import datetime as dt
from email.utils import parsedate_to_datetime
import re
from xml.etree import ElementTree
from mercados import modalidad
from ofertas import normalizar_texto


def lectores_argentinos(obtener, limpiar):
    def pagina(url):
        r = obtener(url)
        if r is None or r.status != 200:
            raise ValueError("listado no disponible")
        return r

    def empleosit(nombre, fallos):
        try:
            rss = ElementTree.fromstring(pagina("https://www.empleosit.com.ar/rss/").body)
        except ElementTree.ParseError as exc:
            raise ValueError("RSS inválido") from exc
        if rss.find("channel") is None:
            raise ValueError("sin canal RSS")
        for item in rss.findall("channel/item"):
            partes = (item.findtext("description") or "").strip().splitlines()
            url = item.findtext("link") or ""
            if len(partes) < 2 or not url.startswith("https://www.empleosit.com.ar/display-job/"):
                fallos.append("Empleos IT: formato desconocido")
                continue
            fecha = item.findtext("pubDate")
            yield dict(fuente="Empleos IT", empresa=limpiar(partes[1]), puesto=limpiar(item.findtext("title")),
                       ubicacion=limpiar(partes[0]), url=url, texto=limpiar(" ".join(partes[2:])),
                       fecha=parsedate_to_datetime(fecha).date().isoformat() if fecha else "")

    def desdeaca(ruta, fallos):
        if not re.fullmatch("[a-z0-9-]+", ruta):
            raise ValueError("ruta inválida")
        listado = pagina("https://desdeaca.com/trabajos/" + ruta)
        for aviso in listado.css('a.job[href^="/trabajo/"]'):
            datos = [s.strip() for s in aviso.css(".sub::text").getall() if s.strip()]
            if not datos:
                continue
            lugar = (aviso.css(".pill::text").get() or "").replace("·", " ").strip()
            meses = re.fullmatch(r"Publicado hace (\d+) mes(?:es)?", datos[-1])
            dias = re.fullmatch(r"Publicado hace (\d+) días?", datos[-1])
            edad = int(dias[1]) if dias else {"Publicado hoy": 0, "Publicado ayer": 1}.get(datos[-1])
            nivel = re.match(r"(Senior|Staff|Lead)\b", datos[1], re.I) if len(datos) > 1 else None
            yield dict(fuente="Desde Acá", nivel=nivel[1] if nivel else "",
                       meses=int(meses[1]) if meses else None, empresa=datos[0], puesto=aviso.css("b::text").get(),
                       ubicacion=" ".join(lugar.split()), modalidad="Remoto", url="https://desdeaca.com" + aviso.attrib["href"],
                       texto=" ".join(datos[1:]), solo_resumen=True,
                       fecha=(dt.date.today() - dt.timedelta(days=edad)).isoformat() if edad is not None else "")

    def hiringroom(slug, fallos):
        if not re.fullmatch("[a-z0-9-]+", slug):
            raise ValueError("empresa inválida")
        base = f"https://{slug}.hiringroom.com"
        listado = pagina(base + "/jobs")
        for aviso in listado.css('a[href^="/jobs/get_vacancy/"]'):
            ruta = aviso.attrib["href"]
            if not re.fullmatch(r"/jobs/get_vacancy/[a-f0-9]+", ruta):
                continue
            tags = " ".join(aviso.css(".tag-vacancy::text").getall()).split()
            lugar = aviso.css("p.card-text span")
            yield dict(fuente="HiringRoom", empresa=slug, puesto=(aviso.css(".name__vacancy::text").get() or "").strip(),
                       ubicacion=lugar[0].get_all_text().strip() if lugar else "", url=base + ruta,
                       modalidad=modalidad(normalizar_texto(" ".join(tags))), fecha="", solo_resumen=True,
                       nivel=" ".join(tags), texto=" ".join(dict.fromkeys(tags)))

    return dict(empleosit=empleosit, desdeaca=desdeaca, hiringroom=hiringroom)
