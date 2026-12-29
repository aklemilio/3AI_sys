"""¿Existe cada ley o página citada y es la que dice ser? (PROPUESTA-SSB135, entrega 1).

Sin modelos: el motor abre cada dirección una vez, compara el título citado con lo que hay y,
en las normas del BOE, pregunta al servicio oficial si siguen vigentes. Esto **no** dice si la
fuente apoya el dato: una fuente «localizada» todavía hay que leerla.

Las direcciones las escribe un modelo, así que no son de fiar: solo http(s) en los puertos
habituales, nunca una dirección de la red local (se comprueba la IP a la que se conecta, también
en cada redirección) y con límites de tamaño y de tiempo. Si un sitio rechaza programas no se
insiste: la fuente queda para que la abra el dueño.
"""

from __future__ import annotations

import http.client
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

from tresia.calculo.fuentes import AGENTE, normalizar, texto_de_html
from tresia.motor.ejecucion import Ejecucion, _ahora

REGISTRO = "investigacion/web.json"
ANEXO = "fuentes.md"
TIEMPO, TIEMPO_TOTAL, TAMANO, PAUSA, HILOS = 10, 20, 4 * 1024 * 1024, 0.4, 8
TOPE = 75                        # segundos para abrir todas; las que no dé tiempo quedan «ábrela tú»
CONTROL = "example.com"          # sitio público conocido, reservado para ejemplos y pruebas
SILENCIOS = 2                    # veces que un sitio puede no responder antes de dejar de insistir
MINIMO_TEXTO = 200               # menos que esto es una página vacía o que se dibuja con programas
PARECIDO = 0.6                   # parte de las palabras del título citado que deben estar en la página
BOE_API = "https://www.boe.es/datosabiertos/api/legislacion-consolidada/id/{}/metadatos"
BOE_TEXTO = "https://www.boe.es/diario_boe/txt.php?id={}"

LOCALIZADA, OTRA, DEROGADA, ROTA = "localizada", "otra_pagina", "derogada", "rota"
ABRELA, SIN_DIRECCION, NO_PUBLICA = "abrela_tu", "sin_direccion", "no_publica"
ESTADOS = {
    LOCALIZADA: "localizada; falta comprobar que diga el dato", OTRA: "se abre, pero no se reconoce el título citado",
    DEROGADA: "norma derogada o sin vigencia, según el BOE", ROTA: "la dirección no existe",
    ABRELA: "ábrela tú", SIN_DIRECCION: "sin dirección", NO_PUBLICA: "dirección no válida; no se abrió"}
FALLAN = (DEROGADA, ROTA, OTRA, NO_PUBLICA)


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
    limite, trozos, total = time.monotonic() + TIEMPO_TOTAL, [], 0
    peticion = urllib.request.Request(limpiar(url), headers={"User-Agent": AGENTE, "Accept": acepta})
    with abridor.open(peticion, timeout=TIEMPO) as r:
        while total < TAMANO and (t := r.read1(65536)):
            trozos.append(t)
            total += len(t)
            if trozos[0].lstrip().startswith(b"%PDF"):        # todavía no se leen: basta con saber que está
                break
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


def _r(estado: str, motivo: str = "") -> dict:
    return {"estado": estado, "motivo": motivo, "fecha": _ahora()}


def _boe(ident: str, titulos: list[str]) -> dict | None:
    """Lo que dice el servicio oficial del BOE, o None si no tiene esa norma (solo tiene las consolidadas)."""
    try:
        _, datos, _ = pedir(BOE_API.format(ident), "application/json")
        d = json.loads(datos.decode("utf-8"))["data"][0]
    except (OSError, ValueError, KeyError, IndexError, TypeError, http.client.HTTPException):
        return None
    oficial, numero = str(d.get("titulo") or ""), str(d.get("numero_oficial") or "")
    citados = {n for t in titulos for n in re.findall(r"\b\d{1,4}/\d{4}\b", t)}
    if not (numero in citados if numero and citados else _coincide(titulos, oficial)):
        return _r(OTRA, f"En el BOE, esa dirección es: {oficial}")
    if "S" in (d.get("estatus_derogacion"), d.get("estatus_anulacion"), d.get("vigencia_agotada")):
        return _r(DEROGADA, oficial)
    return _r(LOCALIZADA, "Vigente según el BOE.")


def comprobar_una(url: str, titulos: list[str]) -> dict:
    try:
        limpia = limpiar(url)
        equipo = urllib.parse.urlsplit(limpia).hostname or ""
        if (equipo == "boe.es" or equipo.endswith(".boe.es")) and (m := re.search(r"BOE-A-\d{4}-\d+", url)):
            if (r := _boe(m[0], titulos)):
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
        return _r(ABRELA, "Es un PDF y el motor todavía no los lee.")
    try:
        contenido = datos.decode(juego, errors="replace")
    except LookupError:
        contenido = datos.decode("utf-8", errors="replace")
    texto = normalizar(texto_de_html(contenido))
    if len(texto) < MINIMO_TEXTO:
        return _r(ABRELA, "La página no trae texto que el motor pueda leer.")
    if not _coincide(titulos, texto):
        return _r(OTRA, "La página abre, pero no se encuentra el título citado.")
    return _r(LOCALIZADA)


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
    for r in referencias:
        if (u := direccion(r)):
            pendientes.setdefault(u, []).extend(_titulos(r))
    pendientes = {u: t for u, t in pendientes.items()
                  if u not in hechas or (repetir and hechas[u]["estado"] != LOCALIZADA)}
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
            r = comprobar_una(u, pendientes[u])
            silencios = silencios + 1 if r["motivo"] == NO_RESPONDE else 0
            salida.append((u, r))
        return salida
    with ThreadPoolExecutor(min(HILOS, len(por_sitio))) as pool:
        for lista in pool.map(sitio, por_sitio.values()):
            hechas.update(lista)
    run.escribir(REGISTRO, hechas)
    return hechas


def estado_de(hechas: dict[str, dict], r: dict) -> dict:
    """Estado de una referencia; ``{}`` si tiene dirección y no se ha intentado abrir."""
    u = direccion(r)
    return hechas.get(u, {}) if u else {"estado": SIN_DIRECCION, "motivo": ""}


def etiqueta(e: dict) -> str:
    return ESTADOS[e["estado"]] + (f" ({e['motivo'].rstrip('.')})" if e.get("motivo") else "")


def recuento(hechas: dict[str, dict], referencias: list[dict]) -> str:
    estados = [estado_de(hechas, r).get("estado") for r in referencias]
    malas = [f"[{r['n']}]" for r, e in zip(referencias, estados) if e in FALLAN]
    return (f"Localizadas: {estados.count(LOCALIZADA)}. Con problemas: {len(malas)}"
            + (f" ({', '.join(malas)})" if malas else "") + f". Tienes que abrirlas tú: {estados.count(ABRELA)}. "
            f"Sin dirección: {estados.count(SIN_DIRECCION)}.")


def problemas(run: Ejecucion, referencias: list[dict]) -> list[dict]:
    """Para los papeles: fuentes que fallan, con el problema en claro."""
    en = {DEROGADA: "the official gazette marks this law as repealed or no longer in force", ROTA: "the address does not exist",
          OTRA: "the page opens but the cited title is not on it"}
    hechas = registro(run)
    return [{"title": r.get("title", ""), "url": direccion(r), "problem": en[e["estado"]]}
            for r in referencias if (e := estado_de(hechas, r)).get("estado") in en]


# --- anexo para un informe ya hecho ---------------------------------------------------------------
def _citadas(run: Ejecucion) -> list[dict]:
    """Fuentes del informe y del resumen, juntas por dirección, con dónde se citan y para qué."""
    from tresia.motor import exploracion as X
    from tresia.motor import sintesis
    u, juntas = run.leer(X.UNION), {}

    def anotar(r: dict, donde: str, usos: list[str]) -> None:
        clave = direccion(r) or X._clave_ref(r)
        x = juntas.setdefault(clave, {**r, "titulos": [], "donde": [], "usos": []})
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


def generar_anexo(run: Ejecucion) -> str:
    """Comprueba las fuentes de un informe hecho y lo cuenta aparte. El informe no se toca."""
    if not permitido(run):
        raise ValueError("Las direcciones solo se abren en casos no médicos que no sean «solo local».")
    if (problema := problema_de_red()):
        raise ValueError(problema)
    citadas = _citadas(run)
    hechas = comprobar(run, citadas, repetir=run.existe(ANEXO))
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
        if usos and r["usos"]:
            mas = len(r["usos"]) - 2
            salida.append("  - Se usa para: " + "; ".join(x.rstrip(".") for x in r["usos"][:2]) + (f" (y {mas} más)" if mas > 0 else "") + ".")
        return salida

    def seccion(titulo: str, explica: str, estados, usos: bool = True) -> list[str]:
        filas = [l for s in estados for r, e in grupos[s] for l in linea(r, e, usos)]
        return [f"## {titulo}", "", explica, "", *filas, ""] if filas else []
    fallan = sum(len(grupos[s]) for s in FALLAN)
    lineas = [f"# Comprobación de las fuentes: {run.estado['nombre']}", "",
              f"Hecha el {_ahora()[:10]}. El motor abrió cada dirección citada. Comprueba que la fuente existe y es la que "
              "dice ser, **no que diga lo que el informe le atribuye**. El informe y el resumen no han cambiado.", "",
              "| Resultado | Fuentes |", "|---|---|",
              f"| Localizadas | {len(grupos[LOCALIZADA])} |", f"| Con problemas | {fallan} |",
              f"| Tienes que abrirlas tú | {len(grupos[ABRELA])} |", f"| Sin dirección | {len(grupos[SIN_DIRECCION])} |", ""]
    lineas += seccion("Con problemas", "No te apoyes en ellas sin buscar antes la fuente correcta.", (DEROGADA, ROTA, NO_PUBLICA))
    lineas += seccion("No se reconoce el título", "La página abre, pero puede ser otra, una portada o un título traducido.", (OTRA,))
    lineas += seccion("Ábrelas tú", "El motor no pudo leerlas. No quiere decir que sean falsas. Si alguna no te carga, puede que el sitio "
                       "limite el acceso desde algunos países.", (ABRELA,))
    lineas += seccion("Sin dirección", "El modelo no dio enlace. Búscalas por el título antes de usarlas.", (SIN_DIRECCION,))
    lineas += seccion("Localizadas", "Existen y el título coincide. Falta leer si dicen el dato.", (LOCALIZADA,), usos=False)
    texto = "\n".join(lineas)
    run.escribir(ANEXO, texto)
    run.registrar_decision(run.fase_actual, "fuentes_abiertas", {"localizadas": len(grupos[LOCALIZADA]), "con_problemas": fallan,
                           "abrelas_tu": len(grupos[ABRELA]), "sin_direccion": len(grupos[SIN_DIRECCION])})
    return texto
