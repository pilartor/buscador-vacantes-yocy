"""
fuente_computrabajo.py
======================
Conector Computrabajo (bolsa de empleo LATAM multi-pais) para el buscador
de vacantes del perfil de Yocelyn Guillon (Administrativa / Atencion al
cliente / Soporte tecnico POS).

Computrabajo sirve HTML estatico, por lo que se consume con urllib puro.

Devuelve una lista de dicts "crudos" con el contrato:
    titulo, empresa, ubicacion, descripcion, url, is_remote_flag,
    sitio_origen, pais_busqueda
"""
import re
import html as ihtml
import time
import urllib.request

TIMEOUT_SEG = 25
PAUSA_ENTRE_BUSQUEDAS = 1.5
MAX_POR_BUSQUEDA = 8

UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Accept-Language": "es-AR,es;q=0.9,en;q=0.8",
    "Accept": "text/html,application/xhtml+xml,*/*",
}

PAIS_POR_CC = {
    "ar": "Argentina", "cl": "Chile", "mx": "Mexico", "co": "Colombia",
    "pe": "Peru", "uy": "Uruguay", "ec": "Ecuador", "bo": "Bolivia",
    "pa": "Panama", "ve": "Venezuela", "gt": "Guatemala",
    "do": "Dominican Republic", "hn": "Honduras", "sv": "El Salvador",
    "cr": "Costa Rica", "ni": "Nicaragua", "es": "Spain", "py": "Paraguay",
}

PAISES_COMPUTRABAJO = [
    "ar", "cl", "mx", "co", "pe", "uy", "ec", "bo",
    "cr", "es", "ve", "pa", "py",
]

PAIS_HISPANO = {
    "Chile", "Peru", "Mexico", "Colombia", "Uruguay", "Costa Rica",
    "Venezuela", "Ecuador", "Panama", "Paraguay", "Bolivia", "Spain",
}

# Terminos de busqueda por categoria (se slugifican para la URL).
TERMINOS_POR_CATEGORIA = {
    "ADMIN_REMOTO": [
        "asistente administrativa", "asistente virtual", "data entry",
        "auxiliar administrativo", "back office",
    ],
    "SOPORTE_ATENCION": [
        "soporte tecnico", "atencion al cliente", "recepcionista",
        "mesa de ayuda", "tecnico punto de venta",
    ],
    "OPERATIVO_COMERCIAL": [
        "encargada de local", "cajera", "vendedora",
        "control de stock", "deposito",
    ],
}


def _get(url):
    """GET simple con timeout y retorno de texto (o None)."""
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SEG) as r:
            return r.read().decode("utf-8", "ignore")
    except Exception as e:
        print(f"   [!] [computrabajo] GET {url} -> {e}")
        return None


def _a_limpio(texto):
    """Texto plano sin HTML, sin acentos, minusculas -> slug."""
    texto = ihtml.unescape(re.sub(r"<[^>]+>", " ", str(texto or "")))
    texto = texto.lower()
    texto = texto.replace("\u00e1", "a").replace("\u00e9", "e").replace("\u00ed", "i")
    texto = texto.replace("\u00f3", "o").replace("\u00fa", "u").replace("\u00f1", "n")
    texto = re.sub(r"[^a-z0-9]+", "-", texto).strip("-")
    return texto


def _extraer_listado(cc, termino):
    """Trae la lista de ofertas de un (pais, termino) como list[dict]."""
    slug = _a_limpio(termino)
    url = f"https://{cc}.computrabajo.com/trabajo-de-{slug}"
    html = _get(url)
    if not html:
        return []

    articulos = re.split(r'<article class="box_offer', html)[1:]
    ofertas = []

    for bloque in articulos:
        m_id = re.search(r"data-id=['\"]([^'\"]+)", bloque)
        oid = m_id.group(1) if m_id else ""

        m_link = re.search(r'href="(/ofertas-de-trabajo/[^"]+)"[^>]*>\s*([^<]+)', bloque)
        if not m_link:
            continue
        path = re.split(r"[#?]", m_link.group(1))[0]
        titulo = ihtml.unescape(m_link.group(2)).strip()
        url_oferta = f"https://{cc}.computrabajo.com{path}"
        if not (url_oferta.startswith("http") and url_oferta):
            continue

        m_emp = re.search(r'href="[^"]*\/[^"]*"[^>]*>\s*([^<]{2,60})\s*<', bloque)
        empresa = m_emp.group(1).strip() if m_emp else ""
        m_emp2 = re.search(r'href="https://[^"]+/[^"]*"[^>]*>\s*([^<]{2,60})\s*<', bloque)
        if m_emp2:
            empresa = ihtml.unescape(m_emp2.group(1)).strip()

        m_ubi = re.search(r'<p class="fs16 fc_base mt5">\s*<span[^>]*>\s*([^<]+)', bloque)
        ubicacion = ihtml.unescape(m_ubi.group(1)).strip() if m_ubi else ""

        texto_bloque = re.sub(r"<[^>]+>", " ", bloque).lower()
        modalidad = "presencial"
        if "remoto" in texto_bloque:
            modalidad = "remoto" if "presencial y remoto" not in texto_bloque and "hibrido" not in texto_bloque else "hibrido"
        if "h\u00edbrido" in texto_bloque or "hibrido" in texto_bloque or "mixto" in texto_bloque:
            modalidad = "hibrido"

        ofertas.append({
            "id": oid,
            "titulo": titulo,
            "empresa": empresa,
            "ubicacion": ubicacion,
            "modalidad": modalidad,
            "url": url_oferta,
        })

    return ofertas


_NAV_TOKENS = (
    "buscar postulaciones", "avisos favoritos", "crear cv", "ingresar",
    "men\u00fa", "login", "buscar empresas", "recruiters", "salarios",
    "consejos para encontrar", "crear alerta", "mi ubicaci\u00f3n",
)


def _es_texto_descripcion(texto):
    """True si el parrafo parece contenido real de la oferta (no menu)."""
    if len(texto) < 100:
        return False
    bajo = texto.lower()
    return not any(t in bajo for t in _NAV_TOKENS)


def _extraer_descripcion(url_oferta):
    """Devuelve la descripcion de texto de una oferta (o '' si falla)."""
    html = _get(url_oferta)
    if not html:
        return ""

    parrafos = re.findall(r"<p[^>]*>(.*?)</p>", html, re.S)
    piezas = []
    for p in parrafos:
        texto = ihtml.unescape(re.sub(r"<[^>]+>", " ", p))
        texto = re.sub(r"\s+", " ", texto).strip()
        if _es_texto_descripcion(texto):
            piezas.append(texto)

    if not piezas:
        m = re.search(r'<div[^>]*class="[^"]*(descripcion|description|descriptionJob)[^"]*"[^>]*>(.*?)</div>', html, re.S)
        if m:
            texto = ihtml.unescape(re.sub(r"<[^>]+>", " ", m.group(2)))
            texto = re.sub(r"\s+", " ", texto).strip()
            if _es_texto_descripcion(texto):
                piezas.append(texto)

    return " ".join(piezas)


def extraer_computrabajo(categoria, paises=None):
    """
    Recorre (pais, termino) de la categoria y devuelve crudos.
    - paises: lista de cc (ej ["ar"]). None = todos los PAISES_COMPUTRABAJO.
    """
    terminos = TERMINOS_POR_CATEGORIA.get(categoria, [])
    if not terminos:
        return []

    paises = paises or PAISES_COMPUTRABAJO
    crudos = []
    vistos_ids = set()

    for cc in paises:
        if cc not in PAIS_POR_CC:
            continue
        pais_nombre = PAIS_POR_CC[cc]
        for termino in terminos:
            ofertas = _extraer_listado(cc, termino)
            print(f"   [>] [computrabajo:{cc}] '{termino}' -> {len(ofertas)} ofertas")
            procesadas = 0

            for of in ofertas:
                if not of["id"] or of["id"] in vistos_ids:
                    continue
                if procesadas >= MAX_POR_BUSQUEDA:
                    break

                vistos_ids.add(of["id"])
                procesadas += 1

                descripcion = _extraer_descripcion(of["url"])
                if len(descripcion) < 80:
                    continue

                crudos.append({
                    "titulo":          of["titulo"],
                    "empresa":         of["empresa"],
                    "ubicacion":       f"{of['ubicacion']} ({pais_nombre})",
                    "descripcion":     descripcion,
                    "url":             of["url"],
                    "is_remote_flag":  of["modalidad"] == "remoto",
                    "sitio_origen":    f"computrabajo:{cc}",
                    "pais_busqueda":   pais_nombre,
                })
                time.sleep(PAUSA_ENTRE_BUSQUEDAS)

        time.sleep(PAUSA_ENTRE_BUSQUEDAS)

    return crudos


if __name__ == "__main__":
    import sys
    categoria = sys.argv[1] if len(sys.argv) > 1 else "ADMINISTRATIVO"
    print(f"Probando computrabajo para '{categoria}'...")
    res = extraer_computrabajo(categoria, paises=["ar"])
    print(f"Total: {len(res)}")
