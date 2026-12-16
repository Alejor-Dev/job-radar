"""Lectores de portales internacionales. Las páginas se consultan en orden."""
import datetime as dt
import json
import re
import time
from urllib.parse import quote


def modalidad(j):
    if j.get("hybrid"):
        return "Híbrido"
    return "Remoto" if j.get("remote") else "Sin confirmar"


def filas(datos, campo):
    if datos is None:
        return []
    if not isinstance(datos, dict) or not isinstance(datos.get(campo), list):
        raise ValueError(f"falta la lista {campo}")
    return datos[campo]


def lectores_internacionales(leer, limpiar, raiz):
    def arbeitnow(paginas, fallos):
        for pagina in range(1, min(int(paginas), 10) + 1):
            url = f"https://www.arbeitnow.com/api/job-board-api?page={pagina}"
            datos = leer(url, f"arbeitnow/{pagina}", fallos)
            for j in filas(datos, "data"):
                fecha = dt.datetime.fromtimestamp(int(j["created_at"]), dt.timezone.utc).date()
                yield dict(fuente="Arbeitnow", empresa=j["company_name"], puesto=j["title"],
                           ubicacion=j.get("location") or "", modalidad=modalidad(j),
                           url=j["url"], fecha=fecha.isoformat(), texto=limpiar(j.get("description")))
            if not datos or not (datos.get("links") or {}).get("next"):
                break

    def jobicy(consulta, fallos):
        if consulta != "global":
            raise ValueError("Jobicy admite una sola consulta global")
        # Una sincronización por hora, incluso si se repite la búsqueda manual.
        archivo = raiz / ".jobicy.json"
        if archivo.exists() and time.time() - archivo.stat().st_mtime < 3600:
            datos = json.loads(archivo.read_text(encoding="utf-8"))
        else:
            datos = leer("https://jobicy.com/api/jobs", "jobicy", fallos)
            if datos is not None:
                filas(datos, "jobs")
                tmp = archivo.with_suffix(".tmp")
                tmp.write_text(json.dumps(datos), encoding="utf-8")
                tmp.replace(archivo)
        for j in filas(datos, "jobs"):
            yield dict(fuente="Jobicy", empresa=j["companyName"], puesto=limpiar(j["jobTitle"]),
                       ubicacion=j.get("jobGeo") or "", modalidad="Remoto", url=j["url"],
                       fecha=(j.get("pubDate") or "")[:10], texto=limpiar(j.get("jobDescription")))

    def recruitee(slug, fallos):
        if not re.fullmatch(r"[a-zA-Z0-9-]+", slug):
            raise ValueError("subdominio inválido")
        datos = leer(f"https://{slug}.recruitee.com/api/offers/", f"recruitee/{slug}", fallos)
        for j in filas(datos, "offers"):
            sitios = [", ".join(filter(None, (s.get("city"), s.get("country"))))
                      for s in j.get("locations") or []]
            yield dict(fuente="Recruitee", empresa=slug, puesto=j["title"],
                       ubicacion="; ".join(dict.fromkeys(filter(None, sitios))) or j.get("location") or "",
                       modalidad=modalidad(j), url=j["careers_url"], fecha=(j.get("published_at") or "")[:10],
                       texto=limpiar(j.get("description")) + " " + limpiar(j.get("requirements")))

    def smartrecruiters(slug, fallos):
        empresa = quote(slug, safe="")
        base = f"https://api.smartrecruiters.com/v1/companies/{empresa}/postings?limit=100"
        for offset in range(0, 500, 100):
            url = base + (f"&offset={offset}" if offset else "")
            datos = leer(url, f"smartrecruiters/{slug}/{offset}", fallos)
            avisos = filas(datos, "content")
            for j in avisos:
                sitio = j.get("location") or {}
                yield dict(fuente="SmartRecruiters", empresa=(j.get("company") or {}).get("name") or slug,
                           puesto=j["name"], ubicacion=sitio.get("fullLocation") or sitio.get("city") or "",
                           modalidad=modalidad(sitio), fecha=(j.get("releasedDate") or "")[:10],
                           url=f"https://jobs.smartrecruiters.com/{empresa}/{j['id']}",
                           texto="", solo_resumen=True)
            if not avisos or offset + len(avisos) >= datos["totalFound"]:
                break

    return dict(arbeitnow=arbeitnow, jobicy=jobicy, recruitee=recruitee, smartrecruiters=smartrecruiters)
