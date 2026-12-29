"""Búsqueda estructurada del motor y comprobación de fuentes (PROPUESTA-H14 §4).

- **Búsquedas del motor.** Tras cada ronda (menos la última), las búsquedas que proponen los
  investigadores pasan un filtro de datos privados y el dueño ve la lista: quita, añade y la
  aprueba. El motor las lanza en PubMed, Europe PMC y ClinicalTrials.gov (solo ensayos que
  reclutan o van a reclutar) y la ronda siguiente recibe los resultados como fuente común.
- **Comprobación de cada referencia.** El motor busca el identificador (PMID, DOI o título) y,
  si existe, su resumen. El verificador compara el resumen con lo que se afirma de la fuente,
  con cita literal que el motor comprueba. Lo que no se puede comprobar queda «no comprobada».
  Los ensayos citados se buscan por su número de registro.

Nunca se envía un dato del caso a estos servicios: solo términos médicos que ya pasaron el
filtro y que el dueño aprobó, y los identificadores de las referencias.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request

from tresia.motor import manual
from tresia.motor.ejecucion import Ejecucion

MAX_CONSULTAS = 12
POR_CONSULTA = 5
TIEMPO = 20
POR_LOTE = 4                     # referencias por llamada al verificador (contexto de 8192)
CABECERAS = {"User-Agent": "tresia/0.1 (local research tool)", "Accept": "application/json"}
PUBMED = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
EUROPEPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
ENSAYOS = "https://clinicaltrials.gov/api/v2/studies"

PASO_FUENTES = "comprobar_fuentes"
REFERENCIAS = "investigacion/referencias.json"
ESTADOS = {"verificada": "verificada", "no_apoya": "existe, pero no apoya lo que se afirma",
           "sin_resumen": "existe; sin resumen para comprobar lo que se afirma",
           "no_encontrada": "no encontrada (el identificador no existe o no coincide)",
           "no_comprobada": "no comprobada"}


def _obtener(url: str) -> dict:
    """GET que devuelve JSON. Las pruebas lo sustituyen: nunca salen a la red."""
    from tresia.adaptadores.http import contexto_tls
    peticion = urllib.request.Request(url, headers=CABECERAS)
    with urllib.request.urlopen(peticion, timeout=TIEMPO, context=contexto_tls()) as r:
        return json.loads(r.read().decode("utf-8"))


def _q(texto: str) -> str:
    return urllib.parse.quote(texto, safe="")


# --- búsquedas propuestas -------------------------------------------------------------------------
def paso_busquedas(n: int) -> str:
    return f"busquedas_{n}"


def _ruta(n: int) -> str:
    return f"investigacion/busquedas/ronda_{n}.json"


def _privada(run: Ejecucion, consulta: str) -> bool:
    """¿Lleva un dato del caso? Marcadores de la anonimización o un dato real de su tabla."""
    from tresia.motor import anonimizacion
    if re.search(r"\[[^\]]{2,40}\]", consulta):
        return True
    return anonimizacion.filtrar(run, consulta)[1] > 0


def proponer(run: Ejecucion, n: int) -> dict:
    """La lista de búsquedas de la ronda ``n`` para que el dueño la revise."""
    from tresia.motor.exploracion import _respuestas
    vistas, consultas, descartadas = set(), [], []
    for _, ronda, datos in _respuestas(run):
        if ronda != n:
            continue
        for c in datos.get("searches") or []:
            c = " ".join(str(c).split())[:200]
            if not c or c.casefold() in vistas:
                continue
            vistas.add(c.casefold())
            (descartadas if _privada(run, c) else consultas).append(c)
    registro = {"ronda": n, "propuestas": consultas[:MAX_CONSULTAS], "descartadas_por_privacidad": len(descartadas),
                "aprobadas": None}
    run.escribir(_ruta(n), registro)
    return registro


def registro(run: Ejecucion, n: int) -> dict | None:
    return run.leer(_ruta(n)) if run.existe(_ruta(n)) else None


def aprobar(run: Ejecucion, n: int, elegidas: list[str], nuevas: list[str] | None = None) -> dict:
    """El dueño aprueba las búsquedas (puede quitar y añadir). Lo añadido también pasa el filtro."""
    r = registro(run, n)
    if r is None or r.get("aprobadas") is not None:
        raise ValueError("No hay búsquedas pendientes de aprobar.")
    lista = [c for c in r["propuestas"] if c in elegidas]
    for c in nuevas or []:
        c = " ".join(c.split())[:200]
        if not c:
            continue
        if _privada(run, c):
            raise ValueError(f"«{c}» lleva datos del caso: escríbela solo con términos médicos.")
        if c.casefold() not in {x.casefold() for x in lista}:
            lista.append(c)
    r["aprobadas"] = lista[:MAX_CONSULTAS]
    run.escribir(_ruta(n), r)
    run.registrar_decision("investigacion", "busquedas_aprobadas",
                           {"ronda": n, "aprobadas": len(r["aprobadas"]), "propuestas": len(r["propuestas"])})
    return r


# --- los tres servicios ---------------------------------------------------------------------------
def _pubmed(consulta: str) -> list[dict]:
    ids = _obtener(f"{PUBMED}/esearch.fcgi?db=pubmed&retmode=json&tool=tresia&retmax={POR_CONSULTA}&term={_q(consulta)}")
    ids = ids.get("esearchresult", {}).get("idlist", [])
    return list(resumenes_pubmed(ids).values())


def resumenes_pubmed(ids: list[str]) -> dict[str, dict]:
    if not ids:
        return {}
    datos = _obtener(f"{PUBMED}/esummary.fcgi?db=pubmed&retmode=json&tool=tresia&id={','.join(ids)}").get("result", {})
    salida = {}
    for i in ids:
        d = datos.get(str(i))
        if not d or d.get("error"):
            continue
        doi = next((a["value"] for a in d.get("articleids", []) if a.get("idtype") == "doi"), "")
        salida[str(i)] = {"pmid": str(i), "title": d.get("title", ""), "journal": d.get("fulljournalname", ""),
                          "year": (d.get("pubdate") or "")[:4], "doi": doi}
    return salida


def _articulo_epmc(r: dict) -> dict:
    return {"pmid": r.get("pmid", ""), "doi": r.get("doi", ""), "title": r.get("title", ""),
            "journal": (r.get("journalInfo") or {}).get("journal", {}).get("title", "") or r.get("journalTitle", ""),
            "year": r.get("pubYear", ""), "abstract": re.sub(r"<[^>]+>", "", r.get("abstractText", "") or ""),
            "open_access": r.get("isOpenAccess") == "Y", "pmcid": r.get("pmcid", "")}


def europepmc(consulta: str, cuantos: int = POR_CONSULTA) -> list[dict]:
    try:
        datos = _obtener(f"{EUROPEPMC}?format=json&resultType=core&pageSize={cuantos}&query={_q(consulta)}")
    except urllib.error.HTTPError:
        # Europe PMC rechaza algunas consultas booleanas complejas: se reintenta con las palabras solas.
        sencilla = " ".join(w for w in re.findall(r"[\w-]+", consulta) if w not in ("AND", "OR", "NOT"))
        if not sencilla or sencilla == consulta:
            raise
        datos = _obtener(f"{EUROPEPMC}?format=json&resultType=core&pageSize={cuantos}&query={_q(sencilla)}")
    return [_articulo_epmc(r) for r in datos.get("resultList", {}).get("result", [])]


def _estudio(s: dict) -> dict:
    p = s.get("protocolSection", {})
    ident, estado = p.get("identificationModule", {}), p.get("statusModule", {})
    paises = sorted({l.get("country") for l in p.get("contactsLocationsModule", {}).get("locations", []) if l.get("country")})
    return {"nct": ident.get("nctId", ""), "title": ident.get("briefTitle", ""), "status": estado.get("overallStatus", ""),
            "conditions": p.get("conditionsModule", {}).get("conditions", [])[:5], "countries": paises[:10]}


def _ensayos(consulta: str) -> list[dict]:
    datos = _obtener(f"{ENSAYOS}?pageSize={POR_CONSULTA}&filter.overallStatus=RECRUITING,NOT_YET_RECRUITING"
                     f"&query.term={_q(consulta)}")
    return [_estudio(s) for s in datos.get("studies", [])]


def ensayo(nct: str) -> dict | None:
    try:
        return _estudio(_obtener(f"{ENSAYOS}/{_q(nct)}"))
    except Exception:
        return None


def lanzar(run: Ejecucion, n: int) -> dict:
    """Ejecuta las búsquedas aprobadas de la ronda ``n``. Un servicio caído no para nada: queda anotado."""
    r = registro(run, n)
    resultados = {"pubmed": [], "europepmc": [], "ensayos": []}
    errores = []
    for c in r.get("aprobadas") or []:
        for nombre, funcion in (("pubmed", _pubmed), ("europepmc", europepmc), ("ensayos", _ensayos)):
            try:
                for x in funcion(c):
                    x["consulta"] = c
                    resultados[nombre].append(x)
            except Exception as e:  # red caída, formato cambiado...
                errores.append(f"{nombre} «{c}»: {type(e).__name__}")
    r["resultados"], r["errores"] = resultados, errores
    run.escribir(_ruta(n), r)
    if errores:
        from tresia.motor.llamadas import _anotar_aviso
        _anotar_aviso(run, f"Búsquedas del motor (ronda {n}): {len(errores)} fallaron ({'; '.join(errores[:3])}). "
                           "La investigación sigue con lo que sí llegó.")
    return r


def lanzadas(run: Ejecucion, n: int) -> bool:
    r = registro(run, n)
    return bool(r and "resultados" in r)


def resultados_para_ronda(run: Ejecucion, n: int) -> dict | None:
    """Lo que recibe la ronda siguiente: artículos sin repetir (con su resumen recortado) y ensayos."""
    r = registro(run, n)
    if not r or not r.get("resultados"):
        return None
    articulos, vistos = [], set()
    for x in r["resultados"]["europepmc"] + r["resultados"]["pubmed"]:
        clave = x.get("pmid") or x.get("doi") or x.get("title", "").casefold()
        if not clave or clave in vistos:
            continue
        vistos.add(clave)
        articulos.append({k: x.get(k, "") for k in ("title", "journal", "year", "pmid", "doi")}
                         | ({"abstract": x["abstract"][:600]} if x.get("abstract") else {}))
    ensayos, vistos = [], set()
    for e in r["resultados"]["ensayos"]:
        if e["nct"] and e["nct"] not in vistos:
            vistos.add(e["nct"])
            ensayos.append(e)
    return {"searches": r["aprobadas"], "articles": articulos[:25], "trials": ensayos[:15]}


# --- comprobación de referencias -------------------------------------------------------------------
def _norm(t: str) -> set[str]:
    return {p for p in re.findall(r"\w+", (t or "").casefold()) if len(p) > 3}


def _mismo_titulo(a: str, b: str) -> bool:
    pa, pb = _norm(a), _norm(b)
    return bool(pa and pb) and len(pa & pb) / min(len(pa), len(pb)) >= 0.6


def _buscar_referencia(r: dict) -> tuple[str, dict | None]:
    """(estado provisional, artículo encontrado con su resumen si lo hay). Si varios modelos citaron
    el mismo identificador con títulos distintos, basta con que uno coincida."""
    titulos = [t for t in (r.get("titulos") or [r.get("title", "")]) if t]

    def coincide(hallado_titulo: str) -> bool:
        return not titulos or any(_mismo_titulo(t, hallado_titulo) for t in titulos)
    try:
        if r.get("pmid") and str(r["pmid"]).strip().isdigit():
            pmid = str(r["pmid"]).strip()
            hallado = resumenes_pubmed([pmid]).get(pmid)
            if not hallado or not coincide(hallado["title"]):
                return "no_encontrada", hallado
            epmc = europepmc(f"EXT_ID:{pmid} AND SRC:MED", 1)
            return "existe", (epmc[0] if epmc else hallado)
        if r.get("doi"):
            epmc = europepmc(f'DOI:"{r["doi"].strip()}"', 1)
            if not epmc or not coincide(epmc[0]["title"]):
                return "no_encontrada", None
            return "existe", epmc[0]
        if titulos:
            titulo = re.sub(r'["]', "", titulos[0])[:250]
            epmc = [a for a in europepmc(f'TITLE:"{titulo}"', 3) if coincide(a["title"])]
            return ("existe", epmc[0]) if epmc else ("no_comprobada", None)
    except Exception:
        return "no_comprobada", None
    return "no_comprobada", None


def _afirmaciones(union: dict, clave: str) -> list[str]:
    """Lo que la investigación dice que apoya esta fuente."""
    # En los casos no médicos cada referencia trae el dato concreto que se toma de ella.
    salida = [d["dato"] for r in union["referencias"] if r["clave"] == clave for d in r.get("datos") or []]
    if salida:
        return salida[:4]
    for h in union["hipotesis"]:
        if clave in h["refs"]:
            salida.append(f"Supports the hypothesis: {h['nombre']}")
    for t in union["tratamientos"]:
        if clave in t["refs"]:
            para = ", ".join(x for x in t.get("para", []) if x)
            salida.append(f"Describes the treatment {t['nombre']}" + (f" for {para}" if para else ""))
    for e in union["ensayos"]:
        if clave in e["refs"]:
            salida.append(f"Describes the trial: {e['nombre']}")
    return salida[:4]


def _buscar_general(r: dict) -> tuple[str, dict | None]:
    """Casos no médicos: estas bases son médicas, así que no estar en ellas no dice nada de la fuente.
    Solo se busca por identificador (un título común podría coincidir con otro artículo)."""
    if not (r.get("pmid") or r.get("doi")):
        return "no_comprobada", None
    estado, hallado = _buscar_referencia(r)
    return ("existe", hallado) if estado == "existe" else ("no_comprobada", None)


def comprobar_existencia(run: Ejecucion, union: dict) -> dict:
    """Busca cada referencia y cada ensayo citado. Deja preparado lo que el verificador compara."""
    from tresia.motor.exploracion import es_general, ficha
    buscar = _buscar_general if es_general(ficha(run)) else _buscar_referencia
    comprobadas = {}
    for r in union["referencias"]:
        estado, hallado = buscar(r)
        comprobadas[r["clave"]] = {"estado": estado, "hallado": hallado, "afirmaciones": _afirmaciones(union, r["clave"])}
    ensayos = {}
    for e in union["ensayos"]:
        nct = (e.get("registro") or "").strip().upper()
        if re.fullmatch(r"NCT\d{8}", nct):
            hallado = ensayo(nct)
            ensayos[nct] = {"existe": bool(hallado), "estado": (hallado or {}).get("status", ""),
                            "titulo": (hallado or {}).get("title", ""), "paises": (hallado or {}).get("countries", [])}
    datos = {"referencias": comprobadas, "ensayos": ensayos}
    run.escribir(REFERENCIAS, datos)
    return datos


def _por_comparar(run: Ejecucion) -> list[tuple[str, dict]]:
    datos = run.leer(REFERENCIAS)
    return [(clave, d) for clave, d in datos["referencias"].items()
            if d["estado"] == "existe" and (d["hallado"] or {}).get("abstract") and d["afirmaciones"]]


def hay_que_comparar(run: Ejecucion) -> bool:
    return bool(_por_comparar(run))


def preparar_comprobacion(run: Ejecucion) -> list[str]:
    """Lotes para el verificador: cada referencia con resumen y lo que se afirma de ella."""
    numero = run.leer("investigacion/union.json")["numeros"]
    pendientes = _por_comparar(run)
    ranuras = []
    for i in range(0, len(pendientes), POR_LOTE):
        lote = pendientes[i:i + POR_LOTE]
        ranura = f"F{i // POR_LOTE + 1}"
        entradas = {"sources": [{"source": str(numero[clave]), "title": d["hallado"].get("title", ""),
                                 "abstract": d["hallado"]["abstract"][:2500], "claims": d["afirmaciones"]}
                                for clave, d in lote]}
        manual.preparar_ficha(run, PASO_FUENTES, ranura, "verifier", entradas, f"investigacion/fuentes/{ranura}.json",
                              tarea="source-check", asignado="verificador")
        ranuras.append(ranura)
    return ranuras


def cerrar_comprobacion(run: Ejecucion) -> dict:
    """Estado final de cada referencia con lo que dijo el verificador (citas comprobadas)."""
    datos = run.leer(REFERENCIAS)
    union = run.leer("investigacion/union.json")
    por_numero = {str(n): clave for clave, n in union["numeros"].items()}
    juicios: dict[str, list[dict]] = {}
    for r in run.estado["pendientes"].get(PASO_FUENTES, {}):
        ruta = f"investigacion/fuentes/{r}.json"
        if run.existe(ruta):
            for j in run.leer(ruta).get("checks", []):
                if (clave := por_numero.get(str(j.get("source")))):
                    juicios.setdefault(clave, []).append(j)
    for clave, d in datos["referencias"].items():
        resumen = (d.get("hallado") or {}).get("abstract", "")
        plano = " ".join(resumen.split())
        validos = [j for j in juicios.get(clave, [])
                   if j.get("verdict") in ("supports", "partial") and j.get("quote")
                   and " ".join(str(j["quote"]).split()) in plano]
        if d["estado"] == "existe":
            if not resumen or not d["afirmaciones"]:
                d["final"] = "sin_resumen"
            elif validos:
                d["final"] = "verificada"
            elif juicios.get(clave):
                d["final"] = "no_apoya"
            else:
                d["final"] = "sin_resumen"
            d["juicios"] = juicios.get(clave, [])
        else:
            d["final"] = d["estado"]
    datos["cerrada"] = True
    run.escribir(REFERENCIAS, datos)
    return datos


def comprobacion_cerrada(run: Ejecucion) -> bool:
    return bool(run.existe(REFERENCIAS) and run.leer(REFERENCIAS).get("cerrada"))


def estados(run: Ejecucion) -> dict:
    return run.leer(REFERENCIAS) if run.existe(REFERENCIAS) else {"referencias": {}, "ensayos": {}}
