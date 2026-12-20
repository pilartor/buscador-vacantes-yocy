"""
BUSCADOR DE VACANTES - Plan A / B / C (multi-fuente)
=====================================================
Version personalizada para: YOCELYN GUILLON
Perfil (basado en CV):
  - Administrativa / Asistente Administrativa / Backoffice
  - Atencion al cliente (presencial / telefonica) y soporte comercial
  - Soporte tecnico de Punto de Venta (POS) / incidencias / instalaciones

  Plan A = Administrativo / Backoffice / Gestion documental
  Plan B = Atencion al cliente / Recepcion administrativa / Soporte comercial
  Plan C = Soporte tecnico POS / Mesa de ayuda / Soporte a usuarios

FUENTES:
  - LinkedIn + Indeed via JobSpy (primary).
  - Computrabajo (LATAM multi-pais, HTTP).
  - Bumeran + ZonaJobs (SPA con Playwright chromium) - solo Argentina.

  MODO ARGENTINA - FILTRO GEOGRAFICO:
  Solo se envian vacantes ubicadas en CABA, Gran Buenos Aires o Provincia de
  Buenos Aires. Se descartan otras provincias. Vacantes remotas o sin ubicacion
  especificada NO se filtran.

MODOS:
  - --solo-argentina : busca SOLO en Argentina (4x/dia en GitHub Actions)
  - --solo-paises    : busca en otros paises hispanos (solo remoto, lun/vie)
  - (sin flag)       : ambos

EJECUCION (una vez y termina):
    python alerta_empleos_linkedin.py --once --solo-argentina
    python alerta_empleos_linkedin.py --once --solo-paises

MODO PROGRAMADO (local, opcional):
    python alerta_empleos_linkedin.py [--solo-argentina|--solo-paises]
"""

import sys
import json
import os
import time
import smtplib
import unicodedata
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import schedule
import pandas as pd
from jobspy import scrape_jobs
from langdetect import detect, LangDetectException
from dotenv import load_dotenv
load_dotenv()

pd.set_option('display.max_colwidth', None)
pd.set_option('display.width', None)

# ------------------------------------------------------------------
#  CONFIG EMAIL (Gmail)
# ------------------------------------------------------------------
EMAIL_APP_PASSWORD = os.getenv("EMAIL_APP_PASSWORD")
EMAIL_REMITENTE = os.getenv("EMAIL_REMITENTE")
EMAIL_DESTINATARIO = os.getenv("EMAIL_DESTINATARIO")
EMAIL_ASUNTO            = "Vacantes nuevas Yocy - Plan A/B/C"
EMAIL_ASUNTO_RECHAZADAS = "Vacantes rechazadas Yocy (casi califican)"

# ------------------------------------------------------------------
#  CONFIG GENERAL
# ------------------------------------------------------------------
CANTIDAD_POR_BUSQUEDA = 25
HORAS_ANTIGUEDAD      = 48
DEBUG                 = True

ARCHIVO_VISTOS       = "vacantes_vistas_Yocy.json"
HORARIOS_EJECUCION   = ["09:00", "12:00", "16:00", "20:00"]

# ------------------------------------------------------------------
#  MODOS DE BUSQUEDA
# ------------------------------------------------------------------
MODO_ARGENTINA = "argentina"
MODO_PAISES    = "paises"
MODO_COMPLETO  = "completo"
MODO_ACTUAL    = MODO_COMPLETO


# ------------------------------------------------------------------
#  NORMALIZACION (minusculas + sin acentos)
# ------------------------------------------------------------------

def normalizar(texto):
    """Convierte a minusculas y quita acentos para matching robusto."""
    texto = str(texto or "").lower()
    texto = unicodedata.normalize('NFKD', texto)
    return ''.join(c for c in texto if not unicodedata.combining(c))


# ------------------------------------------------------------------
#  PERFILES - PLAN (basados en CV Yocelyn Guillon)
#  Plan A = Administrativo y remoto (perfil mas fuerte: 13 anios en
#           Registro Inmobiliario, gestion documental/expedientes)
#  Plan B = Mitad administrativo, mitad tecnico o atencion
#           (POS/help desk + atencion al cliente + recepcion)
#  Plan C = No administrativo (retail/local, deposito/stock, campo)
# ------------------------------------------------------------------

PERFILES = {

    # -- PLAN A -- Administrativo y remoto
    "ADMIN_REMOTO": {
        "plan":      "A",
        "etiqueta":  "Administrativo / Backoffice (remoto)",
        "min_score": 4,
        "roles": [
            "asistente administrativa", "asistente administrativo",
            "asistente virtual", "asistente administrativa virtual",
            "asistente administrativo remoto", "administrative assistant",
            "virtual assistant",
            "auxiliar administrativa", "auxiliar administrativo",
            "administrativa", "administrativo",
            "empleado administrativo", "empleada administrativa",
            "analista administrativo", "analista administrativa",
            "secretaria administrativa", "secretaria", "secretario",
            "recepcionista administrativa",
            "back office", "backoffice", "office assistant", "clerk",
            "data entry", "carga de datos", "digitador", "digitadora",
            "gestor documental", "gestion documental", "document controller",
            "asistente de administracion", "coordinador administrativo",
            "coordinadora administrativa", "soporte administrativo",
            "administrativa de estudio juridico", "administrativa inmobiliaria",
            "asistente de estudio juridico", "asistente contable administrativo",
            "auxiliar de facturacion", "auxiliar de cobranzas",
        ],
        "contexto": [
            "remoto", "home office", "teletrabajo", "trabajo remoto",
            "gestion administrativa", "documentacion", "expedientes",
            "archivo", "control documental", "agenda", "correspondencia",
            "facturacion", "cobranzas", "cuentas a cobrar", "cuentas a pagar",
            "pagos", "proveedores",
            "excel", "word", "powerpoint", "office", "google workspace",
            "planillas", "bases de datos", "crm", "erp", "sap",
            "atencion telefonica", "atencion al cliente", "correo", "chat",
            "whatsapp", "mail",
            "inmobiliaria", "escribania", "estudio juridico", "gestoria",
            "tramites", "seguimiento", "reportes", "confidencialidad",
            "ingles", "english",
        ],
    },

    # -- PLAN B -- Mitad administrativo, mitad tecnico o atencion
    "SOPORTE_ATENCION": {
        "plan":      "B",
        "etiqueta":  "Soporte tecnico / Atencion / Recepcion",
        "min_score": 4,
        "roles": [
            "soporte tecnico", "tecnico de soporte", "tecnica de soporte",
            "help desk", "helpdesk", "mesa de ayuda", "service desk",
            "soporte nivel 1", "soporte n1", "analista de soporte",
            "soporte it", "soporte de sistemas", "soporte a usuarios",
            "soporte pos", "tecnico pos", "tecnico de punto de venta",
            "tecnico de puntos de venta", "soporte punto de venta",
            "tecnico instalador", "instalador pos",
            "atencion al cliente", "representante de atencion al cliente",
            "asesor de atencion al cliente", "asesora de atencion al cliente",
            "ejecutivo de atencion al cliente", "customer service",
            "customer support", "soporte al cliente",
            "agente de atencion al cliente", "operador de atencion al cliente",
            "recepcionista", "recepcion", "front desk",
            "asistente de sucursal", "asistente comercial",
            "coordinador de locutorio", "coordinadora de locutorio",
            "encargado de cyber", "encargada de cyber",
            "responsable de sala web", "encargado de locutorio",
        ],
        "contexto": [
            "punto de venta", "pos", "terminales", "verifone", "ingenico",
            "instalacion", "mantenimiento", "incidencias", "tickets",
            "resolucion de problemas", "soporte remoto", "soporte presencial",
            "hardware", "software", "redes", "conectividad",
            "bancos", "fintech", "pagos", "tarjetas", "comercios",
            "telecomunicaciones", "servicios",
            "atencion telefonica", "chat", "mail", "whatsapp",
            "reclamos", "consultas", "seguimiento de clientes",
            "sucursal", "caja", "crm", "office", "excel",
            "capacitacion a usuarios", "sla",
        ],
    },

    # -- PLAN C -- No administrativo (retail / deposito / campo)
    "OPERATIVO_COMERCIAL": {
        "plan":      "C",
        "etiqueta":  "Retail / Deposito / Campo (no admin)",
        "min_score": 4,
        "roles": [
            "encargada de local", "encargado de local",
            "supervisora de local", "supervisor de local",
            "responsable de local", "encargada de comercio",
            "encargado de comercio", "responsable de tienda",
            "encargada de tienda", "encargado de tienda",
            "vendedora", "vendedor", "asesor de ventas", "asesora de ventas",
            "cajera", "cajero", "cajera vendedora", "cajero vendedor",
            "administrativa de deposito", "administrativo de deposito",
            "encargado de deposito", "encargada de deposito",
            "auxiliar de deposito", "operario de deposito",
            "control de stock", "encargado de stock",
            "repositor", "repositora",
            "tecnica de instalacion", "tecnico de instalacion",
            "tecnica de campo", "tecnico de campo",
            "instalador", "instaladora",
        ],
        "contexto": [
            "caja", "cobro", "pagos", "pos", "punto de venta",
            "stock", "inventario", "reposicion", "mercaderia",
            "deposito", "almacen", "logistica", "despacho",
            "atencion al cliente", "atencion al publico", "ventas",
            "kiosco", "comercio", "retail", "local",
            "supervision", "equipo", "apertura y cierre",
            "instalacion", "mantenimiento", "campo", "visitas tecnicas",
            "equipos", "terminales",
        ],
    },
}

# ------------------------------------------------------------------
#  EXCLUSIONES - FUERA DE PERFIL
# ------------------------------------------------------------------

EXCLUSIONES_FUERTES = [
    # Hosteleria / gastronomia / turismo operativo
    "camarero", "camareo", "mozo", "moso", "garzon", "mesero", "mesonero",
    "salonero", "camarista", "mucama", "housekeeping", "bartender", "barman",
    "barista", "cocinero", "ayudante de cocina", "chef", "pastelero",
    "lavacopas", "bachero",
    # Construccion / oficios manuales pesados
    "albanil", "soldador", "mecanico automotor", "electricista industrial",
    "plomero", "pintor de obra",
    # Salud clinica especializada
    "enfermero", "enfermera", "medico clinico", "kinesiologo", "odontologo",
    "farmaceutico",
    # Transporte pesado
    "chofer de camion", "camionero",
    # IT desarrollo (no es el perfil)
    "desarrollador", "programador", "software engineer", "developer",
    "devops", "data engineer", "data scientist", "full stack", "backend",
    "frontend",
]

EXCLUSIONES_TITULO = [
    # Puestos claramente ajenos al perfil de Yocy
    "abogado", "contador senior", "arquitecto", "medico",
    "jefe de planta", "gerente de planta",
    "chofer de camion", "camionero",
]

EXCLUSIONES_TITULO_POR_PLAN = {
    "A": [
        "vendedor", "vendedora", "cajero", "cajera", "repositor", "repositora",
        "mozo", "cocinero", "operario de produccion",
        "chofer", "repartidor", "cadete", "motorizado",
        "telemarketing puro", "call center ventas",
    ],
    "B": [
        "mozo", "mesero", "camarero", "bartender", "cocinero",
        "desarrollador", "programador", "full stack", "backend", "frontend",
    ],
    "C": [
        "desarrollador", "programador", "developer",
        "ingeniero de software", "full stack", "backend", "frontend",
        "contador", "abogado", "medico",
    ],
}

# ------------------------------------------------------------------
#  PAISES
# ------------------------------------------------------------------
COUNTRY_INDEED_MAP = {
    "Argentina":   "argentina",
    "Chile":       "chile",
    "Peru":        "peru",
    "Mexico":      "mexico",
    "Colombia":    "colombia",
    "Uruguay":     "uruguay",
    "Costa Rica":  "costa rica",
    "Spain":       "spain",
    "Venezuela":   "venezuela",
    "Ecuador":     "ecuador",
    "Panama":      "panama",
    "Paraguay":    "paraguay",
    "Bolivia":     "bolivia",
}

PAISES_HISPANOS_REMOTO = [
    "Chile", "Peru", "Mexico", "Colombia", "Uruguay",
    "Costa Rica", "Spain", "Venezuela", "Ecuador", "Panama",
    "Paraguay", "Bolivia",
]

PLANES_PAISES = {
    "ADMIN_REMOTO":       [("Argentina", False)] + [(p, True) for p in PAISES_HISPANOS_REMOTO],
    "SOPORTE_ATENCION":   [("Argentina", False)] + [(p, True) for p in PAISES_HISPANOS_REMOTO],
    "OPERATIVO_COMERCIAL":[("Argentina", False)],  # retail/deposito/campo: solo Argentina
}

REMOTE_KEYWORDS = [
    "remote", "remoto", "100% remoto", "full remote", "trabajo remoto",
    "home office", "teletrabajo", "work from home", "wfh", "open to latam",
    "ubicacion: remoto", "remota",
]
HYBRID_KEYWORDS = ["hibrido", "hybrid", "presencial", "on-site", "onsite"]


# ------------------------------------------------------------------
#  PERSISTENCIA - "YA VISTOS"
# ------------------------------------------------------------------

def cargar_vistos():
    if os.path.exists(ARCHIVO_VISTOS):
        try:
            with open(ARCHIVO_VISTOS, "r", encoding="utf-8") as f:
                data = json.load(f)
                return set(data.get("urls", []))
        except (json.JSONDecodeError, IOError):
            return set()
    return set()


def guardar_vistos(vistos):
    data = {
        "ultima_actualizacion": datetime.now().isoformat(),
        "total_urls": len(vistos),
        "urls": list(vistos),
    }
    with open(ARCHIVO_VISTOS, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# ------------------------------------------------------------------
#  HELPERS DE FILTRADO
# ------------------------------------------------------------------

def build_or_query(terminos):
    return " OR ".join(f'"{t}"' for t in terminos)


def puntuar(titulo_n, desc_n, roles, contexto):
    """Score ponderado: rol en titulo 4x, rol en descripcion 2x,
    contexto en titulo 2x, contexto en descripcion 1x."""
    score = 0
    hits_rol = []
    hits_ctx = []
    for r in roles:
        if r in titulo_n:
            score += 4
            hits_rol.append(r)
        if r in desc_n:
            score += 2
            hits_rol.append(r)
    for c in contexto:
        if c in titulo_n:
            score += 2
            hits_ctx.append(c)
        if c in desc_n:
            score += 1
            hits_ctx.append(c)
    return score, list(dict.fromkeys(hits_rol)), list(dict.fromkeys(hits_ctx))


def evaluar_vacante(titulo, descripcion, perfil):
    """Devuelve (datos, motivo_rechazo) o (None, motivo) si no califica."""
    t = normalizar(titulo)
    d = normalizar(descripcion)[:5000]

    if any(x in t for x in EXCLUSIONES_TITULO):
        return None, "EXCLUIDA (titulo fuera de perfil)"
    if any(x in t for x in EXCLUSIONES_FUERTES) or any(x in d for x in EXCLUSIONES_FUERTES):
        return None, "EXCLUIDA (rubro/rol ajeno al perfil)"

    if any(x in t for x in EXCLUSIONES_TITULO_POR_PLAN.get(perfil["plan"], [])):
        return None, "EXCLUIDA (rol ajeno al plan)"

    score, hits_rol, hits_ctx = puntuar(t, d, perfil["roles"], perfil["contexto"])

    if not hits_rol:
        return None, "sin termino de rol (solo skill coincidente)"

    # Para Plan A y B se exige el rol en el TITULO, o evidencia muy fuerte en
    # la descripcion (>= 2 terminos de rol distintos y score alto).
    if perfil["plan"] in ("A", "B"):
        hits_rol_titulo = [r for r in perfil["roles"] if r in t]
        if not hits_rol_titulo:
            if len(hits_rol) < 2 or score < 14:
                return None, f"rol solo en descripcion (score {score})"

    if score < perfil["min_score"]:
        return None, f"score bajo ({score} < {perfil['min_score']})"

    return {
        "score":        score,
        "hits_rol":     hits_rol,
        "hits_ctx":     hits_ctx,
        "terminos":     ", ".join(hits_rol + hits_ctx),
        "titulo_n":     t,
    }, None


def es_espanol(texto):
    if not texto or len(str(texto).strip()) < 50:
        return False
    palabras_es = ["beneficios", "prestaciones", "vacante", "equipo",
                   "experiencia", "postularse", "desarrollo"]
    contiene_es = any(p in texto.lower() for p in palabras_es)
    try:
        es_es = detect(texto) == 'es'
    except LangDetectException:
        es_es = False
    return es_es or contiene_es


def es_remoto_real(ubicacion, descripcion, is_remote_flag):
    texto = f"{ubicacion} {str(descripcion)[:1000]}".lower()
    if any(k in texto for k in HYBRID_KEYWORDS):
        return False
    if is_remote_flag is True:
        return True
    if any(k in texto for k in REMOTE_KEYWORDS):
        return True
    return False


# ------------------------------------------------------------------
#  FILTRO GEOGRAFICO - Modo Argentina (CABA/GBA/Prov. Buenos Aires)
# ------------------------------------------------------------------

CABA_GBA_KEYS = (
    "caba", "capital federal", "ciudad autonoma de buenos aires",
    "ciudad de buenos aires", "buenos aires", "bs as", "bsas",
    "gba", "gran buenos aires", "conurbano", "amba",
    "zona norte", "zona sur", "zona oeste", "zona noroeste", "zona sudoeste",
    "provincia de buenos aires",
)

BA_CITIES = (
    "palermo", "recoleta", "belgrano", "nunez", "saavedra", "devoto",
    "villa urquiza", "caballito", "almagro", "boedo", "san telmo",
    "la boca", "barracas", "monserrat", "constitucion", "retiro",
    "puerto madero", "floresta", "villa crespo", "parque patricios",
    "villa luro", "liniers", "mataderos", "monte castro", "villa del parque",
    "coghlan", "villa ortuzar", "chacarita", "villa santa rita", "versalles",
    "avellaneda", "quilmes", "lanus", "lomas de zamora", "almirante brown",
    "berazategui", "florencio varela", "ezeiza", "esteban echeverria",
    "presidente peron", "san vicente", "la matanza", "moron", "hurlingham",
    "ituzaingo", "merlo", "moreno", "general rodriguez", "marcos paz",
    "jose c paz", "malvinas argentinas", "pilar", "escobar", "tigre",
    "san fernando", "san isidro", "vicente lopez", "san martin",
    "tres de febrero", "san miguel", "general pacheco", "el palomar",
    "caseros", "ramos mejia", "castelar", "haedo", "ciudadela",
    "villa ballester", "san andres", "olivos", "martinez", "acassuso",
    "florida", "munro", "carapachay", "boulogne", "don torcuato",
    "victoria", "rincon de milberg", "la lucila", "saenz pena",
    "la plata", "berisso", "ensenada", "mar del plata", "bahia blanca",
    "tandil", "olavarria", "junin", "pergamino", "chivilcoy", "azul",
    "lujan", "mercedes", "san nicolas", "campana", "zarate",
    "pinamar", "villa gesell", "necochea", "dolores", "ramallo",
    "san pedro", "chacabuco", "nueve de julio", "rojas", "lincoln",
)

NO_BA_CITIES = (
    "rosario", "santa fe", "cordoba", "mendoza", "bariloche", "rio negro",
    "neuquen", "salta", "jujuy", "tucuman", "santiago del estero",
    "catamarca", "la rioja", "san juan", "san luis", "misiones",
    "corrientes", "entre rios", "formosa", "chaco", "la pampa",
    "tierra del fuego", "ushuaia", "santa cruz", "chubut",
    "comodoro rivadavia", "trelew", "puerto madryn", "rawson", "esquel",
    "viedma", "general roca", "cipolletti", "posadas", "resistencia",
    "parana", "concordia", "gualeguaychu", "concepcion del uruguay",
    "santa rosa", "rio cuarto", "villa maria", "san rafael", "zapala",
    "cutral co", "caleta olivia", "rio gallegos", "el calafate",
    "perito moreno", "godoy cruz", "guaymallen", "las heras",
    "lujan de cuyo", "san martin de los andes", "villa la angostura",
    "el bolson", "san salvador de jujuy", "palpala", "cafayate", "tilcara",
    "puerto iguazu", "termas de rio hondo",
)


def es_ubicacion_buenos_aires(ubicacion):
    """True si la ubicacion es CABA, GBA o Provincia de Buenos Aires.
    Se aplica SOLO en el flujo Argentina (MODO_ARGENTINA).
    Vacantes remotas o sin ubicacion especificada NO se filtran."""
    t = normalizar(str(ubicacion))
    if not t:
        return True

    if any(k in t for k in REMOTE_KEYWORDS) and not any(k in t for k in NO_BA_CITIES):
        return True

    if any(k in t for k in CABA_GBA_KEYS):
        return True

    if any(k in t for k in NO_BA_CITIES):
        return False

    if any(k in t for k in BA_CITIES):
        return True

    return True


# ------------------------------------------------------------------
#  BUSQUEDA POR PERFIL
# ------------------------------------------------------------------

def categorias_para_modo(modo):
    """Categorias que se buscan segun el modo de ejecucion."""
    if modo == MODO_PAISES:
        # En remoto internacional mantenemos A y B.
        # Plan C (retail/deposito/campo) queda solo Argentina por ser presencial.
        return [c for c in PERFILES if PERFILES[c]["plan"] != "C"]
    return list(PERFILES.keys())


def paises_para_categoria(categoria, modo):
    """Paises a buscar para una categoria segun el modo de ejecucion."""
    if modo == MODO_ARGENTINA:
        return [("Argentina", False)]
    if modo == MODO_PAISES:
        return [(p, True) for p in PAISES_HISPANOS_REMOTO]
    return PLANES_PAISES[categoria]


def evaluar_crudo(cr, categoria, perfil):
    """Evalua un dict crudo estandarizado (JobSpy, Computrabajo, SPA...).

    Devuelve (resultado, None) si califica, o (None, motivo) si no.
    """
    titulo         = cr["titulo"]
    empresa        = cr["empresa"]
    ubicacion      = cr["ubicacion"]
    descripcion    = cr["descripcion"]
    url            = cr["url"]
    is_remote_flag = cr.get("is_remote_flag")
    pais           = cr.get("pais_busqueda", "Argentina")

    datos, motivo = evaluar_vacante(titulo, descripcion, perfil)
    if datos is None:
        return None, motivo

    if MODO_ACTUAL == MODO_ARGENTINA and not es_ubicacion_buenos_aires(ubicacion):
        return None, "ubicacion fuera de CABA/GBA/Prov. Buenos Aires"

    remoto_real = es_remoto_real(ubicacion, descripcion, is_remote_flag)
    if pais != "Argentina" and not remoto_real:
        return None, "no es remoto (se exige remoto en este pais)"

    return {
        "plan":          perfil["plan"],
        "categoria":     categoria,
        "etiqueta":      perfil["etiqueta"],
        "pais_busqueda": pais,
        "titulo":        titulo,
        "empresa":       empresa,
        "ubicacion":     ubicacion,
        "remoto":        remoto_real,
        "idioma_es":     es_espanol(descripcion),
        "score":         datos["score"],
        "terminos_match": datos["terminos"],
        "url":            url,
        "fuente":         cr.get("sitio_origen", ""),
    }, None


def _crudos_secundarios(categoria):
    """Recolecta crudos de Computrabajo y Bumeran/ZonaJobs segun el modo."""
    from fuente_computrabajo import extraer_computrabajo

    crudos = []

    if MODO_ACTUAL == MODO_ARGENTINA:
        print("   [>] Fuente secundaria: computrabajo (solo Argentina)")
        crudos.extend(extraer_computrabajo(categoria, paises=["ar"]))
    elif MODO_ACTUAL == MODO_PAISES:
        from fuente_computrabajo import PAISES_COMPUTRABAJO

        remotos = [c for c in PAISES_COMPUTRABAJO if c != "ar"]
        print(f"   [>] Fuente secundaria: computrabajo ({len(remotos)} paises, solo remoto)")
        crudos.extend(extraer_computrabajo(categoria, paises=remotos))
    else:
        print("   [>] Fuente secundaria: computrabajo (todos los paises)")
        crudos.extend(extraer_computrabajo(categoria))

    if MODO_ACTUAL != MODO_PAISES:
        from fuente_spa import extraer_spa

        print("   [>] Fuente secundaria: bumeran/zonajobs (Argentina)")
        crudos.extend(extraer_spa(categoria))

    return crudos


def buscar_perfil(categoria):
    perfil = PERFILES[categoria]
    plan   = perfil["plan"]
    print(f"\n{'='*70}")
    print(f"  PERFIL: {categoria}  ({perfil['etiqueta']})  -> Plan {plan}")
    print(f"  MODO:   {MODO_ACTUAL}")
    print(f"{'='*70}")

    terminos = perfil["roles"]
    query    = build_or_query(terminos)
    print(f"  Query OR (roles): {query[:130]}...")
    print(f"  Filtro relevancia: score >= {perfil['min_score']} + al menos 1 rol")

    resultados       = []
    rechazadas_ar    = []

    def procesar_crudo(cr, descartados):
        """Evalua un crudo; actualiza resultados/rechazadas y el contador."""
        res, motivo = evaluar_crudo(cr, categoria, perfil)

        if res is None:
            descartados += 1
            if DEBUG:
                print(f"      - {motivo} -> '{cr['titulo']}'")
            if (
                motivo and "EXCLUIDA" not in motivo
                and cr.get("pais_busqueda", "Argentina") == "Argentina"
                and es_espanol(cr["descripcion"])
            ):
                rechazadas_ar.append({
                    "plan":          plan,
                    "categoria":     categoria,
                    "pais_busqueda": cr.get("pais_busqueda", "Argentina"),
                    "titulo":        cr["titulo"],
                    "empresa":       cr["empresa"],
                    "ubicacion":     cr["ubicacion"],
                    "score":         0,
                    "coincidencias": 1,
                    "terminos_match": motivo,
                    "url":            cr["url"],
                    "fuente":         cr.get("sitio_origen", ""),
                })
            return descartados

        if DEBUG:
            print(f"      + APTO (score {res['score']}) -> '{cr['titulo']}'")

        resultados.append(res)
        return descartados

    for pais, requiere_remoto in paises_para_categoria(categoria, MODO_ACTUAL):
        print(f"\n  Buscando en {pais}{' (solo remoto)' if requiere_remoto else ''}...")

        try:
            jobs = scrape_jobs(
                site_name=["linkedin", "indeed"],
                search_term=query,
                location=pais,
                is_remote=requiere_remoto,
                results_wanted=CANTIDAD_POR_BUSQUEDA,
                hours_old=HORAS_ANTIGUEDAD,
                country_indeed=COUNTRY_INDEED_MAP.get(pais, pais.lower()),
                linkedin_fetch_description=True,
            )
        except Exception as e:
            print(f"   [!] Error: {e}")
            continue

        if jobs is None or len(jobs) == 0:
            print("   (sin resultados)")
            continue

        print(f"   [ok] {len(jobs)} encontrados (antes de filtros)")

        descartados = 0
        for _, job in jobs.iterrows():
            cr = {
                "titulo":         str(job.get('title', '') or ''),
                "empresa":        str(job.get('company', '') or ''),
                "ubicacion":      str(job.get('location', '') or ''),
                "descripcion":    str(job.get('description', '') or ''),
                "url":            str(job.get('job_url', '') or ''),
                "is_remote_flag": job.get('is_remote', None),
                "pais_busqueda":  pais,
                "sitio_origen":   str(job.get('site', '') or ''),
            }
            descartados = procesar_crudo(cr, descartados)

        if descartados:
            print(f"   --- {descartados} descartados/excluidos")

        time.sleep(2)

    # -- Fuentes secundarias (Computrabajo + Bumeran/ZonaJobs) --
    descartados = 0
    for cr in _crudos_secundarios(categoria):
        descartados = procesar_crudo(cr, descartados)
    if descartados:
        print(f"   --- {descartados} descartados/excluidos en fuentes secundarias")

    return resultados, rechazadas_ar


# ------------------------------------------------------------------
#  HTML - Vacantes que califican
# ------------------------------------------------------------------

COLORES_PLAN = {"A": "#1F4E79", "B": "#2E7D32", "C": "#A04040"}

def construir_html(df_total):
    if df_total.empty:
        return "<p>No se encontraron vacantes NUEVAS en esta corrida.</p>"

    filas_html = ""
    for _, row in df_total.iterrows():
        remoto_tag  = "Remoto" if row["remoto"] else "-"
        color_plan  = COLORES_PLAN.get(row["plan"], "#333")
        badge       = f'<span style="background:{color_plan};color:white;padding:2px 7px;border-radius:4px;font-weight:bold;">Plan {row["plan"]}</span>'
        filas_html += f"""
        <tr>
            <td style="padding:6px; border:1px solid #ddd; text-align:center;">{badge}</td>
            <td style="padding:6px; border:1px solid #ddd;">
                <a href="{row['url']}" style="color:#1a0dab;">{row['titulo']}</a>
            </td>
            <td style="padding:6px; border:1px solid #ddd;">{row['empresa']}</td>
            <td style="padding:6px; border:1px solid #ddd;">{row['ubicacion']}</td>
            <td style="padding:6px; border:1px solid #ddd; text-align:center;">{remoto_tag}</td>
            <td style="padding:6px; border:1px solid #ddd; font-size:11px; color:#555;">{row['etiqueta']}</td>
            <td style="padding:6px; border:1px solid #ddd; text-align:center; font-weight:bold;">{row['score']}</td>
            <td style="padding:6px; border:1px solid #ddd; font-size:11px;">{row['terminos_match']}</td>
            <td style="padding:6px; border:1px solid #ddd; font-size:11px; color:#555;">{row['fuente']}</td>
        </tr>"""

    cnt_a = len(df_total[df_total['plan'] == 'A'])
    cnt_b = len(df_total[df_total['plan'] == 'B'])
    cnt_c = len(df_total[df_total['plan'] == 'C'])

    html = f"""
    <html>
    <body style="font-family: Arial, sans-serif; max-width: 1100px; margin: auto;">
        <h2 style="color:#1F4E79;">Vacantes NUEVAS encontradas - {datetime.now().strftime('%d/%m/%Y %H:%M')}</h2>
        <p style="color:#555;">Perfil: Yocelyn Guillon (Administrativa / Atencion al cliente / Soporte POS)</p>
        <p>
            Total: <strong>{len(df_total)}</strong> vacantes nuevas &nbsp;|&nbsp;
            <span style="color:{COLORES_PLAN['A']}; font-weight:bold;">Plan A: {cnt_a}</span> &nbsp;|&nbsp;
            <span style="color:{COLORES_PLAN['B']}; font-weight:bold;">Plan B: {cnt_b}</span> &nbsp;|&nbsp;
            <span style="color:{COLORES_PLAN['C']}; font-weight:bold;">Plan C: {cnt_c}</span>
        </p>
        <table style="border-collapse: collapse; width: 100%; font-size: 13px;">
            <thead>
                <tr style="background-color:#1F4E79; color:white;">
                    <th style="padding:6px; border:1px solid #ddd;">Plan</th>
                    <th style="padding:6px; border:1px solid #ddd;">Titulo</th>
                    <th style="padding:6px; border:1px solid #ddd;">Empresa</th>
                    <th style="padding:6px; border:1px solid #ddd;">Ubicacion</th>
                    <th style="padding:6px; border:1px solid #ddd;">Modalidad</th>
                    <th style="padding:6px; border:1px solid #ddd;">Categoria</th>
                    <th style="padding:6px; border:1px solid #ddd;">Score</th>
                    <th style="padding:6px; border:1px solid #ddd;">Coincidencias</th>
                    <th style="padding:6px; border:1px solid #ddd;">Origen</th>
                </tr>
            </thead>
            <tbody>
                {filas_html}
            </tbody>
        </table>
        <p style="font-size:11px; color:#888; margin-top:20px;">
            Generado automaticamente por alerta_empleos_linkedin.py (Yocy - multi-fuente)
        </p>
    </body>
    </html>
    """
    return html


# ------------------------------------------------------------------
#  HTML - Rechazadas (casi califican)
# ------------------------------------------------------------------

def construir_html_rechazadas(df_rechazadas):
    if df_rechazadas.empty:
        return "<p>No hubo vacantes 'casi calificadas' NUEVAS en Argentina en esta corrida.</p>"

    filas_html = ""
    for _, row in df_rechazadas.iterrows():
        filas_html += f"""
        <tr>
            <td style="padding:6px; border:1px solid #ddd; font-weight:bold;">{row['plan']}</td>
            <td style="padding:6px; border:1px solid #ddd;">
                <a href="{row['url']}">{row['titulo']}</a>
            </td>
            <td style="padding:6px; border:1px solid #ddd;">{row['empresa']}</td>
            <td style="padding:6px; border:1px solid #ddd;">{row['ubicacion']}</td>
            <td style="padding:6px; border:1px solid #ddd; font-size:11px;">{row['categoria']}</td>
            <td style="padding:6px; text-align:center;">{row['coincidencias']}</td>
            <td style="padding:6px; border:1px solid #ddd; font-size:11px;">{row['terminos_match']}</td>
            <td style="padding:6px; border:1px solid #ddd; font-size:11px; color:#555;">{row['fuente']}</td>
        </tr>"""

    html = f"""
    <html>
    <body style="font-family: Arial, sans-serif; max-width: 1100px; margin: auto;">
        <h2 style="color:#A04040;">Vacantes rechazadas NUEVAS - Argentina (casi califican)</h2>
        <p>Total: <strong>{len(df_rechazadas)}</strong> vacantes con al menos 1 coincidencia pero por debajo del minimo.</p>
        <table style="border-collapse: collapse; width: 100%; font-size: 13px;">
            <thead>
                <tr style="background-color:#A04040; color:white;">
                    <th style="padding:6px; border:1px solid #ddd;">Plan</th>
                    <th style="padding:6px; border:1px solid #ddd;">Titulo</th>
                    <th style="padding:6px; border:1px solid #ddd;">Empresa</th>
                    <th style="padding:6px; border:1px solid #ddd;">Ubicacion</th>
                    <th style="padding:6px; border:1px solid #ddd;">Categoria</th>
                    <th style="padding:6px; border:1px solid #ddd;">Matches</th>
                    <th style="padding:6px; border:1px solid #ddd;">Motivo</th>
                    <th style="padding:6px; border:1px solid #ddd;">Origen</th>
                </tr>
            </thead>
            <tbody>
                {filas_html}
            </tbody>
        </table>
    </body>
    </html>
    """
    return html


def guardar_resultados(df_aptas, df_rechazadas):
    """Guarda un snapshot de la corrida (aptas + rechazadas) para auditar."""
    def _filas(df):
        if df.empty:
            return []
        return [r.to_dict() for _, r in df.iterrows()]

    data = {
        "ultima_actualizacion": datetime.now().isoformat(),
        "aptas": _filas(df_aptas),
        "rechazadas": _filas(df_rechazadas),
    }
    try:
        with open("resultados_ultima_corrida.json", "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2, default=str)
        print(f"  [ok] 'resultados_ultima_corrida.json' guardado "
              f"({len(data['aptas'])} aptas / {len(data['rechazadas'])} rechazadas)")
    except IOError as e:
        print(f"  [!] No se pudo guardar resultados_ultima_corrida.json: {e}")


# ------------------------------------------------------------------
#  EMAIL
# ------------------------------------------------------------------

def enviar_email(html_content, total_vacantes, asunto_base=None):
    asunto_base = asunto_base or EMAIL_ASUNTO
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"{asunto_base} ({total_vacantes})"
    msg["From"]    = EMAIL_REMITENTE
    msg["To"]      = EMAIL_DESTINATARIO
    msg.attach(MIMEText(html_content, "html"))

    try:
        with smtplib.SMTP("smtp.gmail.com", 587) as server:
            server.starttls()
            server.login(EMAIL_REMITENTE, EMAIL_APP_PASSWORD)
            server.sendmail(EMAIL_REMITENTE, EMAIL_DESTINATARIO, msg.as_string())
        print(f"\n[OK] Email '{asunto_base}' enviado a {EMAIL_DESTINATARIO}")
    except Exception as e:
        print(f"\n[!] Error enviando email '{asunto_base}': {e}")


# ------------------------------------------------------------------
#  CORRIDA PRINCIPAL
# ------------------------------------------------------------------

def ejecutar_corrida():
    print(f"\n\n{'#'*70}")
    print(f"#  INICIANDO CORRIDA - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"#  MODO: {MODO_ACTUAL}")
    print(f"{'#'*70}")

    vistos = cargar_vistos()
    print(f"  URLs ya vistas en corridas anteriores: {len(vistos)}")

    todas_filas         = []
    todas_rechazadas_ar = []

    for categoria in categorias_para_modo(MODO_ACTUAL):
        encontradas, rechazadas_ar = buscar_perfil(categoria)
        todas_filas.extend(encontradas)
        todas_rechazadas_ar.extend(rechazadas_ar)

    df_total      = pd.DataFrame(todas_filas)
    df_rechazadas = pd.DataFrame(todas_rechazadas_ar)

    nuevas_urls_para_guardar = set()

    if df_total.empty:
        print("\nNo se encontraron resultados (calificadas) en esta corrida.")
        df_nuevas = pd.DataFrame()
    else:
        df_total  = df_total[df_total["idioma_es"] != False]
        df_total  = df_total.drop_duplicates(subset=["url"])
        df_total  = df_total.drop_duplicates(subset=["titulo","empresa"], keep="first")
        df_total  = df_total.sort_values(by=["plan", "score"], ascending=[True, False])

        df_nuevas = df_total[~df_total["url"].isin(vistos)]

        print(f"\n  Total calificadas (antes de filtro 'vistos'): {len(df_total)}")
        print(f"  NUEVAS (no enviadas antes): {len(df_nuevas)}")
        for plan in ["A", "B", "C"]:
            print(f"    Plan {plan}: {len(df_nuevas[df_nuevas['plan']==plan])}")

        nuevas_urls_para_guardar.update(df_total["url"].tolist())

    guardar_resultados(df_total, df_rechazadas)

    html = construir_html(df_nuevas if not df_total.empty else pd.DataFrame())
    enviar_email(html, len(df_nuevas) if not df_total.empty else 0)

    if not df_rechazadas.empty:
        df_rechazadas          = df_rechazadas.drop_duplicates(subset=["url"])
        df_rechazadas_nuevas   = df_rechazadas[~df_rechazadas["url"].isin(vistos)]
        df_rechazadas_nuevas   = df_rechazadas_nuevas.sort_values(by="coincidencias", ascending=False)
        print(f"\n  Rechazadas Argentina NUEVAS (casi califican): {len(df_rechazadas_nuevas)}")
        nuevas_urls_para_guardar.update(df_rechazadas["url"].tolist())
    else:
        df_rechazadas_nuevas = pd.DataFrame()
        print("\n  Rechazadas Argentina NUEVAS (casi califican): 0")

    html_rechazadas = construir_html_rechazadas(df_rechazadas_nuevas)
    if not df_rechazadas_nuevas.empty:
        enviar_email(html_rechazadas, len(df_rechazadas_nuevas), asunto_base=EMAIL_ASUNTO_RECHAZADAS)

    vistos.update(nuevas_urls_para_guardar)
    guardar_vistos(vistos)
    print(f"\n  [ok] '{ARCHIVO_VISTOS}' actualizado. Total URLs guardadas: {len(vistos)}")
    print(f"\n{'#'*70}")
    print(f"#  CORRIDA FINALIZADA - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'#'*70}\n")


# ------------------------------------------------------------------
#  MODO PROGRAMADO
# ------------------------------------------------------------------

def modo_programado():
    print("Bot de vacantes (Yocy) iniciado en modo PROGRAMADO")
    print(f"Horarios de ejecucion: {', '.join(HORARIOS_EJECUCION)}")
    print(f"Modo de busqueda: {MODO_ACTUAL}")
    print("Para detener: Ctrl + C\n")

    for hora in HORARIOS_EJECUCION:
        schedule.every().day.at(hora).do(ejecutar_corrida)

    print(f"  Hora actual: {datetime.now().strftime('%H:%M:%S')}")
    print("  Esperando proximo horario programado...\n")

    while True:
        schedule.run_pending()
        time.sleep(30)


# ------------------------------------------------------------------
#  MAIN
# ------------------------------------------------------------------

def parse_args(argv):
    """Interpreta los argumentos y define el modo de busqueda global."""
    global MODO_ACTUAL
    if "--solo-argentina" in argv:
        MODO_ACTUAL = MODO_ARGENTINA
    elif "--solo-paises" in argv:
        MODO_ACTUAL = MODO_PAISES
    else:
        MODO_ACTUAL = MODO_COMPLETO
    return MODO_ACTUAL


if __name__ == "__main__":
    parse_args(sys.argv)
    if "--once" in sys.argv:
        ejecutar_corrida()
    else:
        modo_programado()
