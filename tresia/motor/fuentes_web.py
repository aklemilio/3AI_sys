"""¿Existe cada ley o página citada y es la que dice ser? (PROPUESTA-SSB135).

Sin modelos: el motor abre cada dirección una vez, compara el título citado con lo que hay y,
en las normas del BOE, pregunta al servicio oficial si siguen vigentes. Esto **no** dice si la
fuente apoya el dato: el texto leído se guarda y ``comparar`` lo contrasta con lo que se afirma.

Las direcciones las escribe un modelo, así que no son de fiar: solo http(s) en los puertos
habituales, nunca una dirección de la red local (se comprueba la IP a la que se conecta, también
en cada redirección) y con límites de tamaño y de tiempo. Si un sitio rechaza programas no se
insiste: la lee otra IA (``lectura``) y, si tampoco puede, queda sin verificar.
"""

from __future__ import annotations

import html
import http.client
import hashlib
import ipaddress
import json
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from xml.etree import ElementTree

from tresia.calculo import pdf
from tresia.calculo.fuentes import AGENTE, normalizar, texto_de_html
from tresia.motor.ejecucion import Ejecucion, _ahora

REGISTRO = "investigacion/web.json"
ANEXO = "fuentes.md"
TIEMPO, TIEMPO_TOTAL, TAMANO, PAUSA, HILOS = 10, 20, 4 * 1024 * 1024, 0.4, 8
TAMANO_PDF, TIEMPO_PDF = 15 * 1024 * 1024, 40
TOPE = 300                       # segundos para abrir todas; las que no dé tiempo quedan sin leer
CONTROL = "example.com"          # sitio público conocido, reservado para ejemplos y pruebas
SILENCIOS = 2                    # veces que un sitio puede no responder antes de dejar de insistir
MINIMO_TEXTO = 200               # menos que esto es una página vacía o que se dibuja con programas
MINIMO_OTRA = 1000               # sin el título citado y con menos que esto, es un aviso o una portada, no otra página
PARECIDO = 0.6                   # parte de las palabras del título citado que deben estar en la página
BOE_API = "https://www.boe.es/datosabiertos/api/legislacion-consolidada/id/{}/{}"
MAX_ARTICULOS = 6
BOE_TEXTO = "https://www.boe.es/diario_boe/txt.php?id={}"

LOCALIZADA, OTRA, DEROGADA, ROTA = "localizada", "otra_pagina", "derogada", "rota"
COMPROBADA, EN_PARTE, NO_LO_DICE = "comprobada", "en_parte", "no_lo_dice"
OTRA_IA, OTRA_IA_PARTE, OTRA_IA_NO = "otra_ia", "otra_ia_parte", "otra_ia_no"      # la leyó otro modelo, no el motor
CONFIRMADA, DESMENTIDA = "confirmada", "desmentida"          # las abrió el dueño
ABRELA, SIN_DIRECCION, NO_PUBLICA = "abrela_tu", "sin_direccion", "no_publica"
ESTADOS = {
    COMPROBADA: "comprobada: una frase de la fuente apoya el dato", EN_PARTE: "apoya el dato solo en parte",
    NO_LO_DICE: "se leyó y no se encontró el dato",
    CONFIRMADA: "comprobada por ti: la abriste y lo dice", DESMENTIDA: "la abriste tú y no lo dice",
    LOCALIZADA: "localizada; sin confirmar que diga el dato", OTRA: "se abre, pero no se reconoce el título citado",
    DEROGADA: "norma derogada o sin vigencia, según el BOE", ROTA: "la dirección no existe",
    OTRA_IA: "confirmada por otra IA que leyó la página; el motor no pudo comprobar la frase",
    OTRA_IA_PARTE: "otra IA leyó la página: apoya el dato solo en parte", OTRA_IA_NO: "otra IA leyó la página y no encontró el dato",
    ABRELA: "sin verificar: no se pudo leer", SIN_DIRECCION: "sin dirección", NO_PUBLICA: "dirección no válida; no se abrió"}
FALLAN = (DESMENTIDA, DEROGADA, ROTA, NO_LO_DICE, OTRA_IA_NO, OTRA, NO_PUBLICA)
REVISABLES = (ABRELA, ROTA, NO_LO_DICE, OTRA)      # puede ser un fallo de la lectura: las revisa otra IA y se pueden marcar
VERSION_REPASO = 2               # 2: otra IA revisa también las «con problemas»
DE_OTRA_IA = (OTRA_IA, OTRA_IA_PARTE, OTRA_IA_NO)
REPASO = "investigacion/repaso.json"       # la comprobación automática se hizo entera
LEIDAS = (LOCALIZADA, COMPROBADA, EN_PARTE, NO_LO_DICE)


NO_RESPONDE = "El sitio no respondió."


class NoPublica(ValueError):
    """La dirección no es una página pública: no se abre."""


# --- descarga segura ------------------------------------------------------------------------------
def _es_publica(ip: str) -> bool:
    d = ipaddress.ip_address(ip.split("%")[0])
    d = getattr(d, "ipv4_mapped", None) or d
    return d.is_global and not d.is_multicast


def _conectar(destino, timeout=TIEMPO, source_address=None):
    """Conecta con la misma IP que se ha comprobado: resolver el nombre dos veces permitiría cambiarla."""
    equipo, puerto = destino
    ips = list(dict.fromkeys(x[4][0] for x in socket.getaddrinfo(equipo, puerto, type=socket.SOCK_STREAM)))
    if not ips or not all(_es_publica(ip) for ip in ips):
        raise NoPublica("la dirección lleva a una red privada")
    error = None
    for ip in ips[:2]:
        try:
            return socket.create_connection((ip, puerto), timeout, source_address)
        except OSError as e:
            error = e
    raise error


def problema_de_red() -> str:
    """Por qué no se pueden abrir direcciones ahora, o «». Hay redes (algunas VPN, filtros, empresas) que dan una
    dirección interna a cualquier sitio público: ahí no se distingue lo público de lo local y no se abre nada."""
    try:
        ips = [x[4][0] for x in socket.getaddrinfo(CONTROL, 443, type=socket.SOCK_STREAM)]
    except OSError:
        return "No hay conexión a internet. No se abrió ninguna fuente."
    if not all(_es_publica(ip) for ip in ips):
        return ("Tu conexión pasa por una VPN, un filtro o una red de empresa que cambia las direcciones de los sitios, y el "
                "motor no puede abrirlos de forma segura. No se abrió ninguna fuente. Apágalo o cambia de red y vuelve a probar.")
    return ""


class _Http(http.client.HTTPConnection):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._create_connection = _conectar


class _Https(http.client.HTTPSConnection):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._create_connection = _conectar


class _ManejadorHttp(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_Http, req)


class _ManejadorHttps(urllib.request.HTTPSHandler):
    def https_open(self, req):
        from tresia.adaptadores.http import contexto_tls
        return self.do_open(_Https, req, context=contexto_tls())


class _Redirecciones(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, limpiar(newurl))


def limpiar(url: str) -> str:
    """Dirección lista para pedir (sin fragmento y con los acentos codificados) o ``NoPublica``."""
    try:
        p = urllib.parse.urlsplit(url.strip())
        puerto, equipo = p.port, (p.hostname or "").encode("idna").decode("ascii")
    except (ValueError, UnicodeError):
        raise NoPublica("la dirección está mal escrita") from None
    if p.scheme not in ("http", "https") or not equipo or p.username or p.password or puerto not in (None, 80, 443):
        raise NoPublica("no es una página web normal")
    try:
        if not _es_publica(equipo):
            raise NoPublica("la dirección lleva a una red privada")
    except ValueError as e:                # un nombre, no una IP: se comprueba al conectar
        if isinstance(e, NoPublica):
            raise
    seguro = "%/:=&?~+!$,;'@()*[]"
    return urllib.parse.urlunsplit((p.scheme, equipo + (f":{puerto}" if puerto else ""),
                                    urllib.parse.quote(p.path, safe=seguro), urllib.parse.quote(p.query, safe=seguro), ""))


def pedir(url: str, acepta: str = "text/html,text/plain,*/*") -> tuple[str, bytes, str]:
    """(tipo, contenido, juego de caracteres). Las pruebas lo sustituyen: nunca salen a la red."""
    abridor = urllib.request.OpenerDirector()
    for m in (_ManejadorHttp(), _ManejadorHttps(), _Redirecciones(), urllib.request.HTTPDefaultErrorHandler(),
              urllib.request.HTTPErrorProcessor()):
        abridor.add_handler(m)
    limite, maximo, trozos, total = time.monotonic() + TIEMPO_TOTAL, TAMANO, [], 0
    peticion = urllib.request.Request(limpiar(url), headers={"User-Agent": AGENTE, "Accept": acepta})
    with abridor.open(peticion, timeout=TIEMPO) as r:
        while total < maximo and (t := r.read1(65536)):
            trozos.append(t)
            total += len(t)
            if len(trozos) == 1 and t.lstrip().startswith(b"%PDF"):
                limite, maximo = limite - TIEMPO_TOTAL + TIEMPO_PDF, TAMANO_PDF
            if time.monotonic() > limite:
                raise TimeoutError("tarda demasiado")
        return r.headers.get_content_type(), b"".join(trozos), r.headers.get_content_charset() or "utf-8"


# --- una fuente -----------------------------------------------------------------------------------
def _palabras(t: str) -> set[str]:
    return set(re.findall(r"\w{4,}", normalizar(t)))


def _coincide(titulos: list[str], texto: str) -> bool:
    """¿Está en el texto alguno de los títulos citados? Sin título no hay nada que comparar."""
    hay = _palabras(texto)
    citados = [p for t in titulos if (p := _palabras(t))]
    return any(len(p & hay) / len(p) >= PARECIDO for p in citados)


def _r(estado: str, motivo: str = "", texto: str = "") -> dict:
    """``_texto``: lo leído; ``comprobar`` lo guarda en su archivo y no en el registro."""
    return {"estado": estado, "motivo": motivo, "fecha": _ahora(), **({"_texto": texto} if texto else {})}


def dato(r: dict) -> dict:
    """El dato concreto que una referencia sostiene, según el modelo que la citó."""
    return {"dato": " ".join(str(r["claim"]).split()), "cita": " ".join(str(r.get("quote") or "").split()),
            "articulo": str(r.get("article") or "").strip()}


def _articulos(textos: list[str]) -> list[str]:
    """Números de artículo que se citan: «art. 17», «artículo 9 bis», «arts. 3 y 5»."""
    salida = []
    for t in textos:
        for m in re.finditer(r"\bart(?:iculos?|s?\.|s)?\s*(\d+(?: (?:bis|ter|quater))?(?:(?:, | y | a )\d+)*)", normalizar(t)):
            salida += re.findall(r"\d+(?: (?:bis|ter|quater))?", m[1])
    return list(dict.fromkeys(salida))[:MAX_ARTICULOS]


def _boe_texto(ident: str, url: str, articulos: list[str]) -> tuple[str, str]:
    """(texto, qué se leyó): los artículos citados en su última redacción; sin artículos, la norma entera."""
    try:
        datos = json.loads(pedir(BOE_API.format(ident, "texto/indice"), "application/json")[1].decode("utf-8"))["data"]
        bloques = [b for x in datos for b in x.get("bloque") or []]
        ancla = urllib.parse.urlsplit(url).fragment
        ids = [b["id"] for b in bloques if b["id"] == ancla
               or any(re.match(rf"articulo {a}(?! ?(?:bis|ter|quater))\b", normalizar(b.get("titulo") or "")) for a in articulos)]
        partes = []
        for i in ids[:MAX_ARTICULOS]:
            time.sleep(PAUSA / 2)
            raiz = ElementTree.fromstring(pedir(BOE_API.format(ident, f"texto/bloque/{urllib.parse.quote(i)}"), "application/xml")[1])
            versiones = sorted(raiz.iter("version"), key=lambda v: v.get("fecha_vigencia") or v.get("fecha_publicacion") or "")
            hoy = _ahora()[:10].replace("-", "")
            vigentes = [v for v in versiones if (v.get("fecha_vigencia") or "") <= hoy] or versiones
            if vigentes:
                partes.append("\n".join("".join(p.itertext()) for p in vigentes[-1].iter("p")))
        if partes:
            return "\n".join(partes), ", ".join((b.get("titulo") or b["id"]).lower() for b in bloques if b["id"] in ids[:MAX_ARTICULOS])
        return html.unescape(texto_de_html(pedir(f"https://www.boe.es/buscar/act.php?id={ident}")[1].decode("utf-8", errors="replace"))), ""
    except (OSError, ValueError, KeyError, TypeError, ElementTree.ParseError, http.client.HTTPException):
        return "", ""


def _boe(ident: str, titulos: list[str], url: str = "", datos: list[dict] | None = None) -> dict | None:
    """Lo que dice el servicio oficial del BOE, o None si no tiene esa norma (solo tiene las consolidadas)."""
    try:
        _, crudo, _ = pedir(BOE_API.format(ident, "metadatos"), "application/json")
        d = json.loads(crudo.decode("utf-8"))["data"][0]
    except (OSError, ValueError, KeyError, IndexError, TypeError, http.client.HTTPException):
        return None
    oficial, numero = str(d.get("titulo") or ""), str(d.get("numero_oficial") or "")
    citados = {n for t in titulos for n in re.findall(r"\b\d{1,4}/\d{4}\b", t)}
    if not (numero in citados if numero and citados else _coincide(titulos, oficial)):
        return _r(OTRA, f"En el BOE, esa dirección es: {oficial}")
    if "S" in (d.get("estatus_derogacion"), d.get("estatus_anulacion"), d.get("vigencia_agotada")):
        return _r(DEROGADA, oficial)
    # El dato dice el artículo; si no, puede estar en el título («Ley 38/1999, art. 17»).
    articulos = _articulos([f"art. {x['articulo']}" if x["articulo"][:1].isdigit() else x["articulo"] for x in datos or [] if x.get("articulo")]
                           + [x["dato"] for x in datos or []] + titulos)
    texto, leido = _boe_texto(ident, url, articulos)
    return _r(LOCALIZADA, "Vigente según el BOE." + (f" De la norma se leyó solo: {leido}." if leido else ""), texto)


def _ilegible(texto: str) -> bool:
    """¿Es un archivo leído como si fuera una página (Word, EPUB, un comprimido)?"""
    return texto.startswith("PK\x03\x04") or sum(ord(x) < 32 and x not in "\n\t\r\f" for x in texto) > len(texto) / 100


def _no_reconocida(leido: str) -> dict:
    """La página abrió sin el título citado: puede ser otra, o no haberse podido leer."""
    if _ilegible(leido):
        return _r(ABRELA, "Es un archivo que el motor no sabe leer.")
    if len(normalizar(leido)) < MINIMO_OTRA:
        return _r(ABRELA, "La página solo trajo un aviso o una portada.")
    return _r(OTRA, "La página abre, pero no se encuentra el título citado.", leido)


def comprobar_una(url: str, titulos: list[str], datos_: list[dict] | None = None) -> dict:
    try:
        limpia = limpiar(url)
        equipo = urllib.parse.urlsplit(limpia).hostname or ""
        if (equipo == "boe.es" or equipo.endswith(".boe.es")) and (m := re.search(r"BOE-A-\d{4}-\d+", url)):
            if (r := _boe(m[0], titulos, url, datos_)):
                return r
            if ".pdf" in limpia.lower():          # la misma disposición, en la página con texto
                limpia = BOE_TEXTO.format(m[0])
        tipo, datos, juego = pedir(limpia)
    except NoPublica as e:
        return _r(NO_PUBLICA, str(e).capitalize() + ".")
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            return _r(ROTA, f"El sitio responde que no existe (error {e.code}).")
        return _r(ABRELA, "El sitio no admite programas." if e.code in (401, 403, 405, 406, 429, 451)
                  else f"El sitio dio un error ({e.code}).")
    except (OSError, ValueError, http.client.HTTPException) as e:
        if isinstance(getattr(e, "reason", None), NoPublica):
            return _r(NO_PUBLICA, str(e.reason).capitalize() + ".")
        return _r(ABRELA, NO_RESPONDE)
    if datos[:1024].lstrip().startswith(b"%PDF") or tipo == "application/pdf":
        if len(datos) >= TAMANO_PDF:
            return _r(ABRELA, "Es un PDF demasiado grande.")
        try:
            leido = "\n".join(pdf.paginas(datos))
        except ValueError as e:
            return _r(ABRELA, str(e).capitalize() + ".")
        if len(normalizar(leido)) < MINIMO_TEXTO:
            return _r(ABRELA, "Es un PDF sin texto, seguramente escaneado.")
        return _r(LOCALIZADA, "", leido) if _coincide(titulos, leido) else _r(
            OTRA, "El PDF abre, pero no se encuentra el título citado.", leido)
    try:
        contenido = datos.decode(juego, errors="replace")
    except LookupError:
        contenido = datos.decode("utf-8", errors="replace")
    leido = html.unescape(texto_de_html(contenido))
    texto = normalizar(leido)
    if len(texto) < MINIMO_TEXTO:
        return _r(ABRELA, "La página no trae texto que el motor pueda leer.")
    if not _coincide(titulos, texto):
        return _no_reconocida(leido)
    return _r(LOCALIZADA, "", leido)


# --- todas las de una ejecución -------------------------------------------------------------------
def direccion(r: dict) -> str:
    """La dirección de una referencia; con un DOI o un PMID también se sabe."""
    if r.get("url"):
        return str(r["url"]).strip()
    if r.get("doi"):
        return f"https://doi.org/{str(r['doi']).strip()}"
    return f"https://pubmed.ncbi.nlm.nih.gov/{str(r['pmid']).strip()}/" if r.get("pmid") else ""


def _titulos(r: dict) -> list[str]:
    return [t for t in (r.get("titulos") or [r.get("title", "")]) if t]


def registro(run: Ejecucion) -> dict[str, dict]:
    return run.leer(REGISTRO) if run.existe(REGISTRO) else {}


def permitido(run: Ejecucion) -> bool:
    from tresia.motor.exploracion import es_general, ficha
    from tresia.motor.llamadas import solo_local
    f = ficha(run)
    return bool(es_general(f) and f.get("comprobar_fuentes", True) and not solo_local(run))


def comprobar(run: Ejecucion, referencias: list[dict], repetir: bool = False) -> dict[str, dict]:
    """Abre las direcciones que aún no se han abierto. ``repetir``: también las que no se localizaron."""
    hechas = registro(run)
    if not permitido(run):
        return hechas
    from tresia.motor.busqueda import _privada
    pendientes: dict[str, list[str]] = {}
    datos: dict[str, list[dict]] = defaultdict(list)
    for r in referencias:
        if (u := direccion(r)):
            pendientes.setdefault(u, []).extend(_titulos(r))
            datos[u] += r.get("datos") or ([dato(r)] if r.get("claim") else [])
    pendientes = {u: t for u, t in pendientes.items()
                  if u not in hechas or (repetir and hechas[u]["estado"] not in LEIDAS and "comparacion" not in hechas[u])
                  or (hechas[u]["estado"] in (LOCALIZADA, OTRA) and "texto" not in hechas[u])}      # abiertas sin guardar el texto
    if not pendientes:
        return hechas
    if (problema := problema_de_red()):          # no es culpa de las fuentes: no se anota nada de ellas
        from tresia.motor.llamadas import _anotar_aviso
        if not any(a["texto"] == problema for a in run.estado.get("avisos", [])):
            _anotar_aviso(run, problema)
        return hechas
    por_sitio = defaultdict(list)
    for u in pendientes:
        por_sitio[re.sub(r"^\w+://(www\.)?", "", u).split("/")[0].lower()].append(u)

    limite = time.monotonic() + TOPE

    def sitio(urls: list[str]) -> list[tuple[str, dict]]:
        salida, silencios = [], 0
        for i, u in enumerate(urls):
            if silencios >= SILENCIOS or time.monotonic() > limite:
                salida.append((u, _r(ABRELA, NO_RESPONDE if silencios >= SILENCIOS else "No dio tiempo a abrirla.")))
                continue
            if i:
                time.sleep(PAUSA)
            if _privada(run, urllib.parse.unquote(u)):
                salida.append((u, _r(NO_PUBLICA, "Lleva datos del caso.")))
                continue
            r = comprobar_una(u, pendientes[u], datos[u])
            silencios = silencios + 1 if r["motivo"] == NO_RESPONDE else 0
            salida.append((u, r))
        return salida
    with ThreadPoolExecutor(min(HILOS, len(por_sitio))) as pool:
        for lista in pool.map(sitio, por_sitio.values()):
            for u, r in lista:
                leido = r.pop("_texto", "")
                if r["estado"] in (LOCALIZADA, OTRA):
                    r["texto"] = f"investigacion/textos/{hashlib.sha1(u.encode('utf-8')).hexdigest()[:16]}.txt" if leido else ""
                    if leido:
                        run.escribir(r["texto"], leido)
                for clave in ("marcas", "otra_ia"):      # lo que ya comprobó el dueño u otra IA no se pierde al reintentar
                    if (previo := hechas.get(u, {}).get(clave)):
                        r[clave] = previo
                hechas[u] = r
    run.escribir(REGISTRO, hechas)
    return hechas


def _corregir_ilegibles(run: Ejecucion) -> None:
    """Las que versiones anteriores dieron por «otra página» sin haber podido leerlas."""
    hechas = registro(run)
    for u, e in hechas.items():
        if OTRA in (e["estado"], e.get("abierta")) and e["estado"] != COMPROBADA and e.get("texto"):
            if (r := _no_reconocida(run.leer(e["texto"])))["estado"] == ABRELA:
                hechas[u] = {**r, **{k: e[k] for k in ("marcas", "otra_ia") if e.get(k)}}
    run.escribir(REGISTRO, hechas)


def estado_de(hechas: dict[str, dict], r: dict) -> dict:
    """Estado de una referencia, contando las marcas de quien la abrió."""
    e = sin_marcas(hechas, r)
    if not e or not direccion(r):
        return e
    marcas = [e.get("marcas", {}).get(d) for d in datos_propios(r) or [""]]
    if any(m and not m["dice"] for m in marcas):
        return {**e, "estado": DESMENTIDA, "motivo": ""}
    return {**e, "estado": CONFIRMADA, "motivo": ""} if all(marcas) else e


def sin_marcas(hechas: dict[str, dict], r: dict) -> dict:
    """Estado de una referencia; ``{}`` si tiene dirección y no se ha intentado abrir. Dos referencias
    pueden citar la misma página para datos distintos: cada una responde solo del suyo."""
    from tresia.motor import comparar
    u = direccion(r)
    if not u:
        return {"estado": SIN_DIRECCION, "motivo": ""}
    if not (e := hechas.get(u)):
        return {}
    suyos = datos_propios(r)
    if suyos and "comparacion" in e:
        base = e.get("abierta") or (OTRA if e["estado"] == OTRA else LOCALIZADA)
        juzgados = [d for d in e["comparacion"] if d["dato"] in suyos]
        e = {**e, "comparacion": juzgados, "estado": comparar.estado(base, juzgados) if juzgados else base}
    if e.get("abierta") == OTRA and e["estado"] != OTRA:
        e = {**e, "motivo": ""}                   # el título no coincidía, pero la página dice el dato
    if e["estado"] in REVISABLES and (leidos := [d for d in e.get("otra_ia") or [] if not suyos or d["dato"] in suyos]):
        e = {**e, "otra_ia": leidos, **_segun_otra_ia(leidos, e)}
    return e


def _segun_otra_ia(leidos: list[dict], e: dict) -> dict:
    """El estado que da la segunda lectura. Si no confirma el dato, la fuente se queda como estaba."""
    r = {d["resultado"] for d in leidos}
    if r == {"si"}:
        return {"estado": OTRA_IA, "motivo": ""}
    if r & {"si", "en_parte"}:
        return {"estado": OTRA_IA_PARTE, "motivo": ""}
    no = {d["resultado"] for d in leidos if not d.get("general")} == {"no"}
    if no and e["estado"] in (ABRELA, ROTA):
        return {"estado": OTRA_IA_NO, "motivo": ""}
    dice = "Otra IA también la leyó y no encontró el dato." if no else "Otra IA tampoco pudo confirmarla."
    return {"motivo": f"{e.get('motivo', '')} {dice}".strip()}


def datos_propios(r: dict) -> list[str]:
    return [d["dato"] for d in r.get("datos") or ([dato(r)] if str(r.get("claim") or "").strip() else [])]


def etiqueta(e: dict) -> str:
    return ESTADOS[e["estado"]] + (f" ({e['motivo'].rstrip('.')})" if e.get("motivo") else "")


def recuento(hechas: dict[str, dict], referencias: list[dict]) -> str:
    estados = [estado_de(hechas, r).get("estado") for r in referencias]
    malas = [f"[{r['n']}]" for r, e in zip(referencias, estados) if e in FALLAN]
    tuyas = f"Comprobadas por ti: {estados.count(CONFIRMADA)}. " if CONFIRMADA in estados else ""
    otra = f"Confirmadas por otra IA: {estados.count(OTRA_IA)}. " if OTRA_IA in estados else ""
    return (f"Comprobadas con una frase de la fuente: {estados.count(COMPROBADA)}. {tuyas}{otra}Lo dicen en parte: {estados.count(EN_PARTE) + estados.count(OTRA_IA_PARTE)}. "
            f"Localizadas, sin confirmar el dato: {estados.count(LOCALIZADA)}. Con problemas: {len(malas)}"
            + (f" ({', '.join(malas)})" if malas else "") + f". Sin verificar, no se pudieron leer: {estados.count(ABRELA)}. "
            f"Sin dirección: {estados.count(SIN_DIRECCION)}.")


def problemas(run: Ejecucion, referencias: list[dict]) -> list[dict]:
    """Para los papeles: fuentes que fallan, con el problema en claro."""
    en = {DEROGADA: "the official gazette marks this law as repealed or no longer in force", ROTA: "the address does not exist",
          OTRA: "the page opens but the cited title is not on it",
          DESMENTIDA: "the owner opened the source and it does not say the claim",
          OTRA_IA_NO: "another model read the page and did not find the claim",
          NO_LO_DICE: "the engine read the source and found no passage that backs the claim"}
    hechas = registro(run)
    return [{"title": r.get("title", ""), "url": direccion(r), "problem": en[e["estado"]],
             **({"claim": next(d["dato"] for d in e["comparacion"] if d["resultado"] == "no")} if e["estado"] == NO_LO_DICE else {})}
            for r in referencias if (e := estado_de(hechas, r)).get("estado") in en]


# --- anexo para un informe ya hecho ---------------------------------------------------------------
def _citadas(run: Ejecucion) -> list[dict]:
    """Fuentes del informe y del resumen, juntas por dirección, con dónde se citan y para qué."""
    from tresia.motor import exploracion as X
    from tresia.motor import sintesis
    u, juntas = run.leer(X.UNION), {}

    def anotar(r: dict, donde: str, usos: list[str]) -> None:
        clave = direccion(r) or X._clave_ref(r)
        x = juntas.setdefault(clave, {**r, "titulos": [], "donde": [], "usos": [], "datos": [], "modelos": [], "claim": ""})
        X._anadir(x["modelos"], r.get("modelos"))
        x["datos"] += [d for d in r.get("datos") or ([dato(r)] if r.get("claim") else []) if d not in x["datos"]]
        X._anadir(x["titulos"], _titulos(r))
        X._anadir(x["donde"], [donde])
        X._anadir(x["usos"], usos)
    usos = defaultdict(list)
    for lista in ("hipotesis", "tratamientos", "ensayos"):
        for h in u[lista]:
            for k in h["refs"]:
                usos[k].append(h["nombre"])
    for r in u["referencias"]:
        if r["clave"] in usos:
            anotar(r, f"informe [{r['n']}]", usos[r["clave"]])
    for n, r, para in sintesis.referencias(run):
        anotar(r, f"resumen [{n}]", para)
    return list(juntas.values())


def generar_anexo(run: Ejecucion, recursos=None) -> str:
    """Comprueba de una vez las fuentes de un informe hecho antes de que esto fuera automático: el motor las
    abre, el verificador compara cada dato y otra IA lee las que falten. Si no está aprobado, el informe se rehace."""
    from tresia.motor import comparar, lectura
    if not permitido(run):
        raise ValueError("Las direcciones solo se abren en casos no médicos que no sean «solo local».")
    if (problema := problema_de_red()):
        raise ValueError(problema)
    citadas = _citadas(run)
    _corregir_ilegibles(run)
    comprobar(run, citadas, repetir=run.existe(ANEXO))
    if recursos is not None:
        comparar.comparar_ahora(run, citadas, recursos)
        lectura.leer_ahora(run, citadas, recursos)
        _anotar_repaso(run)
    _rehacer_informe(run)
    texto, cuenta = _escribir_anexo(run, _citadas(run))
    run.registrar_decision(run.fase_actual, "fuentes_abiertas", cuenta)
    return texto


def terminar(run: Ejecucion) -> None:
    """Al acabar el consejo: la página de las fuentes, sin que nadie la pida."""
    if permitido(run) and registro(run):
        _escribir_anexo(run, _citadas(run))
        _anotar_repaso(run)


def _anotar_repaso(run: Ejecucion) -> None:
    """Solo cuenta como hecha si se intentó abrir todo y el verificador respondió: si no, se podrá completar."""
    from tresia.motor import comparar
    hechas = registro(run)
    if all(estado_de(hechas, r) for r in _citadas(run)) and not comparar.sin_respuesta(run):
        run.escribir(REPASO, {"fecha": _ahora(), "version": VERSION_REPASO})


def al_dia(run: Ejecucion) -> bool:
    return run.existe(REPASO) and run.leer(REPASO).get("version", 1) >= VERSION_REPASO


def _rehacer_informe(run: Ejecucion) -> bool:
    """El informe y el resumen con el estado actual de las fuentes. Uno aprobado no cambia."""
    from tresia.motor import exploracion, sintesis
    from tresia.motor.ejecucion import HECHA
    if run.estado["fases"]["informe"] == HECHA or any(d["tipo"] == "aprobacion" for d in run.decisiones("informe")):
        return False
    exploracion.generar_informe(run)
    if run.existe(sintesis.RESUMEN):
        sintesis.generar_resumen(run)
    return True


def _escribir_anexo(run: Ejecucion, citadas: list[dict]) -> tuple[str, dict]:
    from tresia.motor import comparar
    hechas = registro(run)
    grupos = defaultdict(list)
    for r in citadas:
        e = estado_de(hechas, r)
        grupos[e.get("estado", ABRELA)].append((r, e))

    def linea(r: dict, e: dict, usos: bool = True) -> list[str]:
        texto = ". ".join(str(r[c]).rstrip(". ") for c in ("authors", "title", "journal", "year") if r.get(c))
        donde = ", ".join(r["donde"])
        enlace = f" {direccion(r)}" if direccion(r) and e.get("estado") != NO_PUBLICA else ""
        salida = [f"- **{donde[0].upper() + donde[1:]}.** {texto}.{enlace}"]
        if e.get("motivo"):
            salida.append(f"  - {e['motivo']}")
        salida += comparar.detalle(e)
        if usos and r["usos"] and not comparar.detalle(e):
            mas = len(r["usos"]) - 2
            salida.append("  - Se usa para: " + "; ".join(x.rstrip(".") for x in r["usos"][:2]) + (f" (y {mas} más)" if mas > 0 else "") + ".")
        return salida

    def seccion(titulo: str, explica: str, estados, usos: bool = True) -> list[str]:
        filas = [l for s in estados for r, e in grupos[s] for l in linea(r, e, usos)]
        return [f"## {titulo}", "", explica, "", *filas, ""] if filas else []
    fallan = sum(len(grupos[s]) for s in FALLAN)
    lineas = [f"# Comprobación de las fuentes: {run.estado['nombre']}", "",
              f"Hecha el {_ahora()[:10]}. El motor abrió cada dirección citada. "
              + ("«Comprobada» quiere decir que una frase literal de la fuente apoya el dato, **no que sea cierto ni que se aplique "
                 "a tu caso**." if any("comparacion" in e for e in hechas.values()) else
                 "Comprueba que la fuente existe y es la que dice ser, **no que diga lo que el informe le atribuye**.")
              + " Las que no pudo leer o parecían fallar las revisó otra IA, distinta de la que las citó. Si el motor encuentra la frase "
              "que copió, la fuente queda «comprobada»; si no puede buscarla, «confirmada por otra IA», que vale menos.", "",
              "| Resultado | Fuentes |", "|---|---|",
              *([f"| Comprobadas con una frase de la fuente | {len(grupos[COMPROBADA])} |",
                 f"| Lo dicen solo en parte | {len(grupos[EN_PARTE])} |"] if any("comparacion" in e for e in hechas.values()) else []),
              *([f"| Confirmadas por otra IA | {len(grupos[OTRA_IA])} |"] if grupos[OTRA_IA] else []),
              *([f"| Otra IA: lo dicen en parte | {len(grupos[OTRA_IA_PARTE])} |"] if grupos[OTRA_IA_PARTE] else []),
              *([f"| Comprobadas por ti | {len(grupos[CONFIRMADA])} |"] if grupos[CONFIRMADA] else []),
              f"| Localizadas, sin confirmar el dato | {len(grupos[LOCALIZADA])} |", f"| Con problemas | {fallan} |",
              f"| Sin verificar, no se pudieron leer | {len(grupos[ABRELA])} |", f"| Sin dirección | {len(grupos[SIN_DIRECCION])} |", ""]
    lineas += seccion("Con problemas", "No te apoyes en ellas sin buscar antes la fuente correcta.", (DESMENTIDA, DEROGADA, ROTA, NO_PUBLICA))
    lineas += seccion("No se encontró el dato", "Se leyeron las partes más cercanas y ninguna lo dice. En un texto largo puede ser un "
                      "fallo de la búsqueda: compruébalo.", (NO_LO_DICE, OTRA_IA_NO))
    lineas += seccion("No se reconoce el título", "La página abre, pero puede ser otra, una portada o un título traducido.", (OTRA,))
    lineas += seccion("Sin verificar", "Ni el motor ni otra IA pudieron leerlas. No quiere decir que sean falsas. Si alguna no te carga, puede que el sitio "
                       "limite el acceso desde algunos países.", (ABRELA,))
    lineas += seccion("Sin dirección", "El modelo no dio enlace. Búscalas por el título antes de usarlas.", (SIN_DIRECCION,))
    lineas += seccion("Comprobadas por ti", "Las abriste y dicen el dato.", (CONFIRMADA,))
    lineas += seccion("Confirmadas por otra IA", "El motor no pudo leerlas o no encontró el dato. Las abrió una IA distinta de la que las citó y copió la "
                       "frase, que el motor no puede comprobar.", (OTRA_IA, OTRA_IA_PARTE))
    lineas += seccion("Lo dicen solo en parte", "Dicen algo parecido, más débil o para otro caso.", (EN_PARTE,))
    lineas += seccion("Comprobadas", "Una frase de la fuente apoya el dato.", (COMPROBADA,))
    lineas += seccion("Localizadas", "Existen y el título coincide. Falta confirmar que digan el dato.", (LOCALIZADA,), usos=False)
    texto = "\n".join(lineas)
    run.escribir(ANEXO, texto)
    return texto, ({"comprobadas": len(grupos[COMPROBADA]), "en_parte": len(grupos[EN_PARTE]), "localizadas": len(grupos[LOCALIZADA]), "con_problemas": fallan,
                           "otra_ia": len(grupos[OTRA_IA]), "sin_verificar": len(grupos[ABRELA]), "sin_direccion": len(grupos[SIN_DIRECCION])})


# --- lo que abre el dueño -------------------------------------------------------------------------
def para_abrir(run: Ejecucion) -> list[dict]:
    """Lo que nadie pudo confirmar (sin leer o con problemas) y sostiene una propuesta del resumen (o el informe, si no hay resumen),
    con la marca del dueño si ya lo abrió. El resto está en el anexo."""
    from tresia.motor import sintesis
    hechas, salida = registro(run), {}
    con_resumen = run.existe(sintesis.RESUMEN)
    for r in _citadas(run):
        e = sin_marcas(hechas, r)
        if e.get("estado") not in (*REVISABLES, OTRA_IA_PARTE, OTRA_IA_NO) or (con_resumen and not any(x.startswith("resumen") for x in r["donde"])):
            continue
        otra = {d["dato"]: d["resultado"] for d in e.get("otra_ia") or []}
        hallados = {d["dato"] for d in e.get("comparacion") or [] if d["resultado"] in ("si", "en_parte")}
        for d in datos_propios(r) or [""]:
            leido = {otra.get(d)} if d else set(otra.values())
            if leido & {"si", "en_parte"} or d in hallados:
                continue
            x = salida.setdefault((direccion(r), d), {
                "url": direccion(r), "titulo": r.get("title") or direccion(r), "donde": [], "dato": d, "usos": [],
                "motivo": e.get("motivo") or ESTADOS[e["estado"]].capitalize() + ".", "marca": e.get("marcas", {}).get(d)})
            x["donde"] += [y for y in r["donde"] if y not in x["donde"]]
            x["usos"] += [y for y in r["usos"] if y not in x["usos"]]
    return [{**x, "donde": ", ".join(x["donde"]), "usos": x["usos"][:2]} for x in salida.values()]


def marcar(run: Ejecucion, url: str, dato_: str, dice: bool | None) -> None:
    """El dueño abrió la fuente: lo dice, no lo dice, o quita su marca (``None``). Un informe aprobado no cambia."""
    if not any(x["url"] == url and x["dato"] == dato_ for x in para_abrir(run)):
        raise ValueError("Esa fuente no está en la lista de las que nadie pudo confirmar.")
    hechas = registro(run)
    marcas = hechas[url].setdefault("marcas", {})
    marcas.pop(dato_, None)
    if dice is not None:
        marcas[dato_] = {"dice": dice, "fecha": _ahora()}
    run.escribir(REGISTRO, hechas)
    run.registrar_decision(run.fase_actual, "fuente_revisada", {
        "direccion": url, "dato": dato_, "resultado": {True: "lo dice", False: "no lo dice", None: "marca quitada"}[dice]})
    if run.existe(ANEXO):
        _escribir_anexo(run, _citadas(run))
    _rehacer_informe(run)
