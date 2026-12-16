"""La ubicación describe el aviso, no la sede ni el permiso para trabajar."""
import re
from ofertas import normalizar_texto


def compilar_mercados(mercados):
    return {
        pais: re.compile(r"\b(?:" + "|".join(re.escape(normalizar_texto(a))
                                           for a in [pais, *alias] if normalizar_texto(a)) + r")\b")
        for pais, alias in mercados.items()
    }


def modalidad(lugar):
    if re.search(r"\b(hybrid|hibrido|hibrida)\b", lugar):
        return "Híbrido"
    if re.search(r"\b(on site|onsite|presencial|not remote|no remoto)\b", lugar):
        return "Presencial"
    if re.search(r"\b(remote|remoto|remota)\b", lugar):
        return "Remoto"
    return "Sin confirmar"


def clasificar(oferta, mercados, residencia, region, globales, excluir):
    if normalizar_texto(residencia) == "argentina":
        return desde_argentina(oferta, mercados, excluir)
    original = oferta["ubicacion"] or ""
    lugar = normalizar_texto(original)
    modo = oferta.get("modalidad") or modalidad(lugar)
    destino = [pais for pais, patron in mercados.items() if patron.search(lugar)]
    texto = oferta["texto"]
    # Una exclusión explícita prevalece sobre una mención genérica a LATAM.
    if excluir.search(original) or excluir.search(texto):
        return None
    if re.search(r"\b(?:must (?:already )?(?:reside|live|be based) in|residencia obligatoria en) "
                 r"(?:the )?(?:usa?|united states|canada|europe|uk|eu|spain|germany)\b",
                 normalizar_texto(texto)):
        return None
    local = normalizar_texto(residencia)
    if destino:
        mercado = ", ".join(destino)
    elif globales.search(original):
        mercado = "Global"
    elif region.search(original):
        mercado = "Regional"
    elif lugar in ("", "remote", "remoto", "remota") and re.search(
            r"\b(?:remote (?:in|from)|based in|remoto desde) (?:latam|latin america|argentina)\b",
            texto, re.I):
        mercado = "Regional"
    elif lugar in ("", "remote", "remoto", "remota") and modo == "Remoto":
        mercado = "Alcance sin confirmar"
    else:
        return None
    if modo == "Remoto" and len(destino) > 1 and any(normalizar_texto(p) == local for p in destino):
        prioridad = 0
    elif destino and all(normalizar_texto(p) == local for p in destino):
        prioridad = 2
    elif mercado in ("Global", "Regional") and modo == "Remoto":
        prioridad = 0
    else:
        prioridad = 1
    return dict(mercado=mercado, modalidad=modo, prioridad=prioridad)


# El país indicado por una bolsa suele ser el lugar de trabajo, no la sede.
REGION_AR = r"(?:latam|latin america|latinoamerica|america latina|south america|sudamerica|americas)"
ALCANCE = rf"(?:{REGION_AR}|argentina|worldwide|anywhere in the world)"
RESTRICCION = re.compile(
    r"\b(?:excluding|except|excludes|not available in|excepto|excluye) (?:argentina|latam)\b"
    r"|\b(?:us|u s|usa|united states|canada|emea|europe|eu|uk|apac|brazil|mexico|india|spain) only\b"
    r"|\b(?:must (?:already )?(?:reside|live|be based|be located|be authorized to work) in|"
    r"residencia obligatoria en|debes residir en|remote only in|remote within|only open to candidates in) "
    r"(?:the )?(?:us|u s|usa|united states|canada|europe|uk|eu|spain|germany|brazil|mexico|india|"
    r"chile|colombia|uruguay|peru|brasil|espana|alemania|canada|north america)\b"
)


def desde_argentina(oferta, mercados, excluir):
    ub = oferta.get("ubicacion") or ""
    lugar = normalizar_texto(ub)
    titulo = normalizar_texto(oferta.get("puesto"))
    texto = normalizar_texto(oferta.get("texto") or oferta.get("notas"))
    if excluir.search(ub) or excluir.search(oferta.get("texto") or oferta.get("notas") or ""):
        return None
    restricciones = re.sub(r"\b(?:no relocation (?:is )?required|relocation (?:is )?not required)\b", "", texto)
    if re.search(r"\b(?:relocation (?:is )?required|must (?:be willing to )?relocate|"
                 r"relocalizacion obligatoria|requiere reubicacion|must have (?:a )?us work permit|"
                 r"(?:only|solo) (?:candidates|residentes) (?:based in|en) (?:the )?(?:usa|us|mexico|canada|chile|spain|espana)|"
                 r"(?:us|eu) (?:residents|citizens) only)\b", restricciones):
        return None
    if RESTRICCION.search(f"{lugar} {titulo} {texto}"):
        return None

    explicita = modalidad(f"{lugar} {titulo}")
    modo = oferta.get("modalidad")
    if modo not in ("Híbrido", "Presencial") and explicita != "Sin confirmar":
        modo = explicita
    if re.search(r"\b(?:this (?:role|position) is (?:a )?(?:hybrid|on site|onsite)|"
                 r"not a remote (?:position|role)|modalidad (?:hibrida|presencial))\b", texto):
        modo = "Híbrido" if re.search(r"\b(?:hybrid|hibrida)\b", texto) else "Presencial"
    if not modo or modo == "Sin confirmar":
        modo = "Sin confirmar"
        if re.search(r"\b(li remote|fully remote|100 remote|100 remoto|remote from|remote in|remoto desde|remote position|work from anywhere)\b", texto):
            modo = "Remoto"
        elif re.search(r"\b(li hybrid|trabajo hibrido|esquema hibrido)\b", texto):
            modo = "Híbrido"
        elif re.search(r"\b(li onsite|trabajo presencial)\b", texto):
            modo = "Presencial"
    local = bool(re.search(r"\b(argentina|buenos aires|caba|amba|mar del plata|neuquen|tucuman|mendoza|rosario|la plata|bariloche)\b", lugar))
    if re.search(r"\bcordoba\b", lugar) and not re.search(r"\b(spain|espana|mexico|colombia)\b", lugar):
        local = True
    if "Argentina" in mercados and mercados["Argentina"].search(lugar):
        local = True
    exterior = any(p != "Argentina" and patron.search(lugar) for p, patron in mercados.items())
    global_ = bool(re.search(r"\b(worldwide|anywhere|global)\b", lugar) or
                   re.search(r"\b(?:work from anywhere in the world|remote worldwide|remote anywhere)\b", texto))
    regional = bool(re.search(rf"\b{REGION_AR}\b", f"{lugar} {titulo}"))
    alcance = re.search(rf"\b(?:remote (?:in|from|across|within)|remoto (?:en|desde)|work from|"
                         rf"open to candidates (?:in|from)|hiring (?:in|across)) (?:the )?({ALCANCE})\b",
                         f"{titulo} {texto}")
    if modo == "Remoto" and (global_ or regional or (local and exterior) or alcance):
        if global_ or (alcance and alcance[1] in ("worldwide", "anywhere in the world")):
            mercado = "Global"
        elif local and not (exterior or regional) and (not alcance or alcance[1] == "argentina"):
            mercado = "Argentina"
        else:
            mercado = "Regional"
        return dict(mercado=mercado, modalidad=modo, prioridad=int(mercado == "Argentina"))
    if local:
        return dict(mercado="Argentina", modalidad=modo, prioridad=1)
    if modo == "Remoto" and lugar in ("", "remote", "remoto", "remota", "fully remote", "100 remote"):
        return dict(mercado="Alcance sin confirmar", modalidad=modo, prioridad=2)
    return None
