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
