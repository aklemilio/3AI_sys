"""Tipo de encargo «Explorar opciones» (PROPUESTA-H14 §1, §4 y §5).

Para preguntas abiertas que piden investigar, por ejemplo un problema médico sin resolver
desde hace años. El objetivo es encontrar propuestas y soluciones, no comparar modelos.

Fases: ingesta (con anonimización si hay personas reales) → encuadre → investigación en
rondas → informe.

- **Encuadre.** Ficha propia: la pregunta, los hechos clave, lo descartado, lo probado y su
  resultado, a quién se consultó, las restricciones y el **panel de especialidades**. Un
  investigador puede proponerla (tarea ``panel``); el dueño la corrige y la confirma (⛔).
- **Investigación.** Tres investigadores (A, B y C, a ciegas) por ronda. Desde la segunda
  ronda cada uno ve la unión de lo que encontraron todos y sigue esas pistas.
- **Búsqueda.** Los investigadores buscan en internet (cada uno con su herramienta) y, entre
  ronda y ronda, el motor lanza en PubMed, Europe PMC y ClinicalTrials.gov las búsquedas que
  el dueño aprobó (``busqueda.py``).
- **Unión, no votación.** Lo que trae un solo modelo no se descarta: sale como «una sola
  fuente». El verificador junta lo que es lo mismo escrito de otra forma (``group-findings``).
  Cada referencia se busca por su identificador y el verificador compara su resumen con lo
  que se afirma de ella (``source-check``).
- **Informe (§5).** Hipótesis ordenadas con sus fuentes, tratamientos o soluciones descritos,
  ensayos, a quién consultar (por qué, qué llevar, qué preguntar, en qué orden) y fuentes.
  Con un aviso fijo: es material para preparar la conversación con los profesionales.
"""

from __future__ import annotations

import re
import unicodedata

from tresia.motor import manual
from tresia.motor.ejecucion import Ejecucion

PASO_PANEL = "exploracion_panel"
PLANTEAMIENTO = "encuadre/planteamiento.json"
PROPUESTA = "encuadre/propuesta_exploracion.json"
UNION = "investigacion/union.json"
PASO_AGRUPAR = "agrupar_hallazgos"
AGRUPACION = "investigacion/agrupacion.json"
LISTAS_AGRUPABLES = {"hipotesis": "hypotheses", "tratamientos": "treatments", "ensayos": "trials",
                     "especialistas": "specialists"}
RANURAS = ("I1", "I2", "I3")
RONDAS_POR_DEFECTO = 3
MAX_RONDAS = 5

AVISO = ("**Aviso.** Este informe es material para preparar la conversación con los profesionales. "
         "No es un diagnóstico ni una indicación de tratamiento: ninguna decisión clínica debe tomarse sin ellos.")
VEROSIMILITUD = {"high": "alta", "medium": "media", "low": "baja"}
_PESO = {"high": 3, "medium": 2, "low": 1}
EVIDENCIA = {"guideline": "guía clínica", "trial": "ensayo", "case-series": "serie de casos",
             "case-report": "caso aislado", "expert-opinion": "opinión de expertos", "preclinical": "preclínico"}


def es_exploracion(run: Ejecucion) -> bool:
    return run.tipo_encargo == "explorar"


def ficha(run: Ejecucion) -> dict | None:
    return run.leer("ficha.json") if run.existe("ficha.json") else None


def paso_ronda(n: int) -> str:
    return f"ronda_{n}"


# --- encuadre ----------------------------------------------------------------------------------------
def pedir_propuesta(run: Ejecucion, planteamiento: str = "") -> None:
    if run.fase_actual != "encuadre" or run.existe("ficha.json"):
        raise ValueError("La propuesta de ficha se pide en el encuadre, antes de crear la ficha.")
    run.escribir(PLANTEAMIENTO, {"texto": planteamiento.strip()})
    if run.existe(PROPUESTA):
        (run.carpeta / PROPUESTA).unlink()
    with run.cerrojo:
        run.estado["pendientes"].pop(PASO_PANEL, None)
        run.guardar()
    run.registrar_decision("encuadre", "pedir_propuesta", {"planteamiento": planteamiento.strip()})


def propuesta_pedida(run: Ejecucion) -> bool:
    return run.existe(PLANTEAMIENTO) and not run.existe("ficha.json")


def propuesta(run: Ejecucion) -> dict | None:
    return run.leer(PROPUESTA) if run.existe(PROPUESTA) else None


def _materiales(run: Ejecucion) -> list[dict]:
    """Lo que leen los investigadores: todo menos el contexto (que solo ve el dueño)."""
    from tresia.motor.encuadre import materiales_para_papeles
    return materiales_para_papeles(run)


def preparar_propuesta(run: Ejecucion) -> str:
    entradas = {"owner_statement": run.leer(PLANTEAMIENTO).get("texto") or "(none: use the materials)",
                "materials": _materiales(run)}
    return manual.preparar_ficha(run, PASO_PANEL, "P", "researcher", entradas, PROPUESTA, tarea="panel", asignado="A")


def valores_de_propuesta(p: dict) -> dict:
    """La propuesta con la forma del formulario de la ficha."""
    lineas = lambda xs: "\n".join(x for x in (xs or []) if x)  # noqa: E731
    return {"pregunta": p.get("question", ""), "hechos": lineas(p.get("key_facts")),
            "descartado": lineas(p.get("ruled_out")), "probado": lineas(p.get("tried")),
            "consultados": lineas(p.get("consulted")), "restricciones": lineas(p.get("constraints")),
            "panel": "\n".join(f"{x['specialty']}: {x.get('why', '')}".rstrip(": ") for x in p.get("panel") or [])}


def _panel(texto_o_lista) -> list[dict]:
    if isinstance(texto_o_lista, list):
        return [x for x in texto_o_lista if x.get("especialidad")]
    salida = []
    for linea in [l.strip() for l in (texto_o_lista or "").splitlines() if l.strip()]:
        especialidad, _, por_que = linea.partition(":")
        salida.append({"especialidad": especialidad.strip(), "por_que": por_que.strip()})
    return salida


def crear_ficha(run: Ejecucion, campos: dict) -> dict:
    """Ficha de «Explorar opciones». ``campos``: textos del formulario (listas, una por línea)."""
    from tresia.motor.encuadre import materiales
    pregunta = str(campos.get("pregunta") or "").strip()
    if not pregunta:
        raise ValueError("Falta la pregunta: di qué quieres averiguar.")
    lista = lambda v: v if isinstance(v, list) else [l.strip() for l in str(v or "").splitlines() if l.strip()]  # noqa: E731
    panel = _panel(campos.get("panel"))
    if not panel:
        raise ValueError("El panel necesita al menos una especialidad («Especialidad: por qué», una por línea).")
    try:
        rondas = int(campos.get("rondas") or RONDAS_POR_DEFECTO)
    except (TypeError, ValueError) as e:
        raise ValueError("El número de rondas tiene que ser un número.") from e
    if not 1 <= rondas <= MAX_RONDAS:
        raise ValueError(f"Las rondas van de 1 a {MAX_RONDAS}.")
    nueva = {"tipo": "explorar", "pregunta": pregunta, "hechos": lista(campos.get("hechos")),
             "descartado": lista(campos.get("descartado")), "probado": lista(campos.get("probado")),
             "consultados": lista(campos.get("consultados")), "restricciones": lista(campos.get("restricciones")),
             "panel": panel, "rondas": rondas,
             "materiales": [{"nombre": m["nombre"], "etiqueta": m["etiqueta"]} for m in materiales(run, True)],
             "partio_de_propuesta": bool(propuesta(run))}
    run.escribir("ficha.json", nueva)
    run.pedir_aprobacion()
    run.registrar_decision("encuadre", "ficha_exploracion", {"rondas": rondas, "panel": len(panel)})
    return nueva


def cambiar_ficha(run: Ejecucion) -> None:
    """Vuelve al formulario con la ficha actual (antes de confirmarla)."""
    if run.fase_actual != "encuadre" or not run.existe("ficha.json"):
        raise ValueError("No hay ficha que cambiar.")
    actual = run.leer("ficha.json")
    run.escribir("encuadre/ficha_anterior.json", actual)
    (run.carpeta / "ficha.json").unlink()


def valores_de_ficha(f: dict) -> dict:
    return {"pregunta": f["pregunta"], "hechos": "\n".join(f["hechos"]), "descartado": "\n".join(f["descartado"]),
            "probado": "\n".join(f["probado"]), "consultados": "\n".join(f["consultados"]),
            "restricciones": "\n".join(f["restricciones"]), "rondas": str(f["rondas"]),
            "panel": "\n".join(f"{x['especialidad']}: {x['por_que']}".rstrip(": ") for x in f["panel"])}


# --- investigación -----------------------------------------------------------------------------------
def _ruta(n: int, ranura: str) -> str:
    return f"investigacion/ronda_{n}/{ranura}.json"


def _caso(f: dict) -> dict:
    return {"question": f["pregunta"], "key_facts": f["hechos"], "ruled_out": f["descartado"], "tried": f["probado"],
            "consulted": f["consultados"], "constraints": f["restricciones"],
            "panel": [{"specialty": x["especialidad"], "why": x["por_que"]} for x in f["panel"]]}


def preparar_ronda(run: Ejecucion, n: int) -> None:
    from tresia.motor.llamadas import asignacion_ciega
    f = ficha(run)
    asignacion = asignacion_ciega(run, paso_ronda(n), list(RANURAS))
    entradas = {"round": f"{n} of {f['rondas']}", "case": _caso(f), "materials": _materiales(run)}
    if n > 1:
        entradas["previous_findings"] = resumen_para_ronda(run)
        from tresia.motor import busqueda
        if resultados := busqueda.resultados_para_ronda(run, n - 1):
            entradas["engine_search_results"] = resultados
    for r in RANURAS:
        manual.preparar_ficha(run, paso_ronda(n), r, "researcher", entradas, _ruta(n, r), tarea="round",
                              asignado=asignacion[r])
    with run.cerrojo:          # los investigadores buscan en internet (PROPUESTA-H14 §4)
        for r in RANURAS:
            run.estado["pendientes"][paso_ronda(n)][r]["web"] = True
        run.guardar()


def rondas_hechas(run: Ejecucion) -> int:
    f = ficha(run) or {"rondas": 0}
    return sum(1 for n in range(1, f["rondas"] + 1) if all(run.existe(_ruta(n, r)) for r in RANURAS))


def _respuestas(run: Ejecucion) -> list[tuple[str, int, dict]]:
    """(modelo, ronda, datos) de todas las respuestas recibidas. El modelo es la letra de la
    asignación ciega: el mismo modelo en otra ronda no cuenta como otra fuente."""
    salida, f = [], ficha(run) or {"rondas": 0}
    for n in range(1, f["rondas"] + 1):
        asignacion = run.estado.get("asignacion", {}).get(paso_ronda(n), {})
        for r in RANURAS:
            if run.existe(_ruta(n, r)):
                salida.append((asignacion.get(r, r), n, run.leer(_ruta(n, r))))
    return salida


# --- unión ---------------------------------------------------------------------------------------------
def _norm(texto: str) -> str:
    t = unicodedata.normalize("NFKD", (texto or "").casefold())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w]+", " ", t).split())


_VACIAS = {"de", "del", "la", "el", "los", "las", "y", "o", "en", "por", "con", "of", "the", "and", "or", "in",
           "syndrome", "sindrome", "disease", "enfermedad", "type", "tipo"}


def _nucleo(texto: str) -> str:
    """El nombre sin matices: lo que va antes de un paréntesis, coma, dos puntos, barra o raya
    («Enfermedad de Still del adulto (AOSD), forma policíclica» → «enfermedad de still del adulto»)."""
    return _norm(re.split(r"\s*(?:[(,:;/]|\s[-–—]\s)", texto or "", maxsplit=1)[0])


def _significativas(texto: str) -> set[str]:
    return set(texto.split()) - _VACIAS


def _contenido(a: str, b: str) -> bool:
    """Una frase dentro de la otra, siempre que la corta diga algo: dos palabras con sentido o
    una larga («schnitzler», «colchicina»)."""
    corta, larga = sorted((a, b), key=len)
    sentido = _significativas(corta)
    return bool(corta) and (len(sentido) >= 2 or any(len(s) >= 6 for s in sentido)) and f" {corta} " in f" {larga} "


def _mismo(a: str, b: str, especialidad: bool = False) -> bool:
    """¿Es la misma hipótesis, tratamiento o especialidad, escrita de otra forma?"""
    na, nb = _norm(a), _norm(b)
    if not na or not nb:
        return False
    if na == nb or _contenido(na, nb) or _contenido(_nucleo(a), nb) or _contenido(_nucleo(b), na):
        return True
    if especialidad:            # «Reumatología con unidad de…» = «Reumatología especializada en…»
        return na.split()[0] == nb.split()[0] and len(na.split()[0]) >= 6
    pa, pb = _significativas(na), _significativas(nb)
    return bool(pa and pb) and len(pa & pb) / len(pa | pb) >= 0.6


def _anadir(lista: list[str], nuevos) -> None:
    for x in nuevos or []:
        if x and isinstance(x, str) and _norm(x) not in {_norm(y) for y in lista}:
            lista.append(x)


def _clave_ref(r: dict) -> str:
    if r.get("pmid"):
        return f"pmid:{str(r['pmid']).strip()}"
    if r.get("doi"):
        return f"doi:{str(r['doi']).strip().lower()}"
    return f"titulo:{_norm(r.get('title') or '')}" if r.get("title") else ""


def unir(run: Ejecucion) -> dict:
    """Une lo que trajeron todos los investigadores en todas las rondas. Cada elemento lleva
    sus modelos (letras de la asignación ciega, nunca se muestran) y cuántos lo trajeron."""
    refs: dict[str, dict] = {}
    union = {"hipotesis": [], "tratamientos": [], "ensayos": [], "especialistas": [], "busquedas": [], "huecos": []}

    def refs_de(datos: dict, ids) -> list[str]:
        """Las referencias de un elemento, como claves comunes a todos los modelos."""
        locales = {r.get("id"): r for r in datos.get("references") or [] if isinstance(r, dict)}
        salida = []
        for i in ids or []:
            r = locales.get(i)
            if r and (k := _clave_ref(r)):
                salida.append(k)
        return salida

    for modelo, n, datos in _respuestas(run):
        for r in datos.get("references") or []:
            if isinstance(r, dict) and (k := _clave_ref(r)):
                previa = refs.setdefault(k, {"clave": k, "estado": "no comprobada", "modelos": []})
                for campo in ("title", "authors", "year", "journal", "pmid", "doi", "url"):
                    if r.get(campo) and not previa.get(campo):
                        previa[campo] = str(r[campo])
                _anadir(previa.setdefault("titulos", []), [str(r.get("title") or "")])
                if modelo not in previa["modelos"]:
                    previa["modelos"].append(modelo)

        def fundir(lista: list[dict], nombre: str, item: dict, extra, especialidad: bool = False) -> None:
            existente = next((x for x in lista if any(_mismo(v, nombre, especialidad) for v in x["variantes"])), None)
            if existente is None:
                existente = {"nombre": nombre, "variantes": [], "modelos": [], "rondas": [], "refs": []}
                lista.append(existente)
            _anadir(existente["variantes"], [nombre])
            # Se muestra el nombre más corto que todavía dice algo: el núcleo común.
            existente["nombre"] = min(existente["variantes"],
                                      key=lambda v: (len(_significativas(_norm(v))) < 2, len(v)))
            if modelo not in existente["modelos"]:
                existente["modelos"].append(modelo)
            if n not in existente["rondas"]:
                existente["rondas"].append(n)
            _anadir(existente["refs"], refs_de(datos, item.get("refs")))
            extra(existente)

        for h in datos.get("hypotheses") or []:
            def mas_h(e, h=h):
                e.setdefault("verosimilitud", []).append(h.get("likelihood") or "")
                for campo, origen in (("apoya", "supports"), ("en_contra", "against"), ("pruebas", "tests")):
                    _anadir(e.setdefault(campo, []), h.get(origen))
            fundir(union["hipotesis"], h["name"], h, mas_h)
        nombres_h = {h.get("id"): h["name"] for h in datos.get("hypotheses") or []}
        for t in datos.get("treatments") or []:
            def mas_t(e, t=t):
                _anadir(e.setdefault("para", []), [nombres_h.get(t.get("for"), t.get("for") or "")])
                _anadir(e.setdefault("evidencia", []), [t.get("evidence") or ""])
                _anadir(e.setdefault("notas", []), [t.get("note") or ""])
                e["experimental"] = bool(e.get("experimental") or t.get("experimental"))
            fundir(union["tratamientos"], t["name"], t, mas_t)
        for e_ in datos.get("trials") or []:
            def mas_e(e, x=e_):
                if x.get("registry_id") and not e.get("registro"):
                    e["registro"] = x["registry_id"]
                _anadir(e.setdefault("por_que", []), [x.get("why") or ""])
            fundir(union["ensayos"], e_["title"], e_, mas_e)
        for s in datos.get("specialists") or []:
            def mas_s(e, s=s):
                _anadir(e.setdefault("por_que", []), [s.get("why") or ""])
                _anadir(e.setdefault("llevar", []), s.get("bring"))
                _anadir(e.setdefault("preguntar", []), s.get("ask"))
                _anadir(e.setdefault("despues_de", []), [s.get("after") or ""])
            fundir(union["especialistas"], s["specialty"], s, mas_s, especialidad=True)
        _anadir(union["busquedas"], datos.get("searches"))
        _anadir(union["huecos"], datos.get("gaps"))

    if run.existe(AGRUPACION):
        _aplicar_agrupacion(union, run.leer(AGRUPACION))
    for clave in ("hipotesis", "tratamientos", "ensayos", "especialistas"):
        for x in union[clave]:
            x["fuentes"] = len(x["modelos"])
            x["una_sola_fuente"] = x["fuentes"] == 1
    union["hipotesis"].sort(key=lambda h: (-h["fuentes"], -max([_PESO.get(v, 0) for v in h["verosimilitud"]] or [0])))
    for clave in ("tratamientos", "ensayos", "especialistas"):
        union[clave].sort(key=lambda x: -x["fuentes"])
    numeradas = {}
    for i, r in enumerate(sorted(refs.values(), key=lambda r: -len(r["modelos"])), start=1):
        r["n"] = i
        numeradas[r["clave"]] = i
    union["referencias"] = sorted(refs.values(), key=lambda r: r["n"])
    union["numeros"] = numeradas
    run.escribir(UNION, union)
    return union


def _fundir_dos(a: dict, b: dict) -> None:
    """Junta ``b`` en ``a``: listas sin repetir, el nombre más corto que dice algo."""
    for k, v in b.items():
        if k == "verosimilitud":
            a.setdefault(k, []).extend(v)
        elif isinstance(v, list):
            lista = a.setdefault(k, [])
            _anadir(lista, [x for x in v if isinstance(x, str)])
            lista.extend(x for x in v if not isinstance(x, str) and x not in lista)
        elif k == "experimental":
            a[k] = bool(a.get(k) or v)
        elif k not in a or not a[k]:
            a[k] = v
    a["nombre"] = min(a["variantes"], key=lambda v: (len(_significativas(_norm(v))) < 2, len(v)))


def _aplicar_agrupacion(union: dict, agrupacion: dict) -> None:
    """Grupos del verificador, guardados por nombre: siguen valiendo cuando la unión se rehace."""
    for clave in LISTAS_AGRUPABLES:
        for grupo in agrupacion.get(clave, []):
            nombres = {_norm(n) for n in grupo}
            miembros = [x for x in union[clave] if nombres & {_norm(v) for v in x["variantes"]}]
            for otro in miembros[1:]:
                _fundir_dos(miembros[0], otro)
                union[clave].remove(otro)


def preparar_agrupacion(run: Ejecucion) -> str:
    """Ficha del verificador: las listas numeradas de la unión, para juntar lo que sea lo mismo."""
    u = unir(run)
    entradas = {LISTAS_AGRUPABLES[k]: [f"{i}. {x['nombre']}" for i, x in enumerate(u[k], start=1)]
                for k in LISTAS_AGRUPABLES}
    manual.preparar_ficha(run, PASO_AGRUPAR, "V", "verifier", entradas, "investigacion/agrupacion_respuesta.json",
                          tarea="group-findings", asignado="verificador")
    return "V"


def cerrar_agrupacion(run: Ejecucion) -> dict:
    """Pasa los números del verificador a nombres y rehace la unión con ellos. Números fuera de
    rango o repetidos se ignoran: el verificador agrupa, no inventa elementos."""
    u = run.leer(UNION)
    ruta = "investigacion/agrupacion_respuesta.json"
    respuesta = run.leer(ruta) if run.existe(ruta) else {}
    agrupacion = {}
    for clave, ingles in LISTAS_AGRUPABLES.items():
        usados, grupos = set(), []
        for g in respuesta.get(ingles) or []:
            validos = [i for i in dict.fromkeys(g) if isinstance(i, int) and 1 <= i <= len(u[clave]) and i not in usados]
            if len(validos) >= 2:
                usados.update(validos)
                grupos.append([v for i in validos for v in u[clave][i - 1]["variantes"]])
        agrupacion[clave] = grupos
    run.escribir(AGRUPACION, agrupacion)
    run.registrar_decision("investigacion", "agrupacion_hallazgos",
                           {k: len(v) for k, v in agrupacion.items()})
    return unir(run)


def resumen_para_ronda(run: Ejecucion) -> dict:
    """Lo que ven los investigadores en la ronda siguiente: la unión, sin decir quién trajo qué."""
    u = unir(run)
    return {"hypotheses": [{"name": h["nombre"], "brought_by": f"{h['fuentes']} of 3",
                            "supports": h.get("apoya", [])[:4], "against": h.get("en_contra", [])[:4],
                            "tests": h.get("pruebas", [])[:3]} for h in u["hipotesis"]],
            "treatments": [{"name": t["nombre"], "for": t.get("para", []), "evidence": t.get("evidencia", [])}
                           for t in u["tratamientos"]],
            "trials": [{"title": e["nombre"], "registry_id": e.get("registro", "")} for e in u["ensayos"]],
            "specialists": [s["nombre"] for s in u["especialistas"]],
            "references": [{k: r.get(k, "") for k in ("title", "year", "journal", "pmid", "doi")} for r in u["referencias"]],
            "gaps": u["huecos"]}


# --- informe (§5) --------------------------------------------------------------------------------------
def _fuentes(x: dict) -> str:
    return "una sola fuente" if x["una_sola_fuente"] else f"la trajeron {x['fuentes']} de 3 investigadores"


def _citas(u: dict, claves: list[str]) -> str:
    numeros = sorted(u["numeros"][k] for k in claves if k in u["numeros"])
    return (" Fuentes: " + ", ".join(f"[{n}]" for n in numeros) + ".") if numeros else " Sin fuentes citadas."


def _vinetas(titulo: str, xs: list[str]) -> list[str]:
    xs = [x for x in xs if x]
    return [f"  - {titulo}: " + "; ".join(xs)] if xs else []


ESTADO_ENSAYO = {"RECRUITING": "reclutando", "NOT_YET_RECRUITING": "todavía no recluta", "COMPLETED": "terminado",
                 "ACTIVE_NOT_RECRUITING": "activo, sin reclutar", "TERMINATED": "interrumpido", "WITHDRAWN": "retirado",
                 "SUSPENDED": "suspendido", "ENROLLING_BY_INVITATION": "por invitación", "UNKNOWN": "estado desconocido"}


def generar_informe(run: Ejecucion) -> str:
    from tresia.motor import busqueda
    f, u = ficha(run), unir(run)
    lineas = [f"# Informe: {run.estado['nombre']}", "", AVISO, "",
              f"**Pregunta.** {f['pregunta']}", "",
              f"Investigación: {rondas_hechas(run)} ronda(s) de 3 investigadores. Es una unión, no una votación: "
              "lo que trae un solo investigador se conserva y se marca como «una sola fuente».", ""]
    if run.existe("anonimizacion/tabla.json"):
        lineas += ["El caso está anonimizado: los modelos solo vieron los marcadores. Puedes leer este informe con los "
                   "datos reales solo en este PC.", ""]

    lineas += ["## 1. Hipótesis", ""]
    if not u["hipotesis"]:
        lineas += ["Ninguna.", ""]
    for i, h in enumerate(u["hipotesis"], start=1):
        v = list(dict.fromkeys(VEROSIMILITUD.get(x, x) for x in h["verosimilitud"] if x))     # sin repetir
        lineas.append(f"{i}. **{h['nombre']}** ({_fuentes(h)}; verosimilitud: {', '.join(v) or 'sin valorar'})."
                      + _citas(u, h["refs"]))
        lineas += _vinetas("A favor", h.get("apoya", [])) + _vinetas("En contra", h.get("en_contra", []))
        lineas += _vinetas("Prueba que la confirmaría o descartaría", h.get("pruebas", []))
    lineas.append("")

    lineas += ["## 2. Tratamientos o soluciones descritos en la literatura", ""]
    if not u["tratamientos"]:
        lineas += ["Ninguno.", ""]
    for t in u["tratamientos"]:
        ev = ", ".join(EVIDENCIA.get(x, x) for x in t.get("evidencia", []) if x) or "sin nivel indicado"
        para = ", ".join(x for x in t.get("para", []) if x)
        lineas.append(f"- **{t['nombre']}**{' (experimental)' if t.get('experimental') else ''}: "
                      f"{'para ' + para + '; ' if para else ''}evidencia: {ev}; {_fuentes(t)}." + _citas(u, t["refs"]))
        lineas += _vinetas("Nota", t.get("notas", []))
    lineas.append("")

    lineas += ["## 3. Ensayos clínicos que podrían encajar", ""]
    if not u["ensayos"]:
        lineas += ["Ninguno encontrado.", ""]
    for e in u["ensayos"]:
        reg = (e.get("registro") or "").strip().upper()
        c = busqueda.estados(run)["ensayos"].get(reg)
        comprobado = ("" if not reg else " (número no comprobado)" if c is None else
                      " (no existe en ClinicalTrials.gov)" if not c["existe"] else
                      f" (en ClinicalTrials.gov: {ESTADO_ENSAYO.get(c['estado'], c['estado'].lower())}"
                      + (f"; países: {', '.join(c['paises'][:6])}" if c.get("paises") else "") + ")")
        lineas.append(f"- **{e['nombre']}**{' — ' + e['registro'] if e.get('registro') else ''}{comprobado} ({_fuentes(e)})."
                      + _citas(u, e["refs"]))
        lineas += _vinetas("Por qué", e.get("por_que", []))
    lineas.append("")

    lineas += ["## 4. A quién consultar", "",
               "No se nombran médicos ni centros concretos. El orden sugerido sale de lo que depende de otra consulta.", ""]
    panel = {_norm(p["especialidad"]): p for p in f["panel"]}
    for s in u["especialistas"]:
        en_panel = any(_mismo(v, p["especialidad"], True) for p in f["panel"] for v in s["variantes"])
        lineas.append(f"### {s['nombre']}" + (" (en tu panel)" if en_panel else ""))
        lineas += [x.lstrip() for x in _vinetas("Por qué", s.get("por_que", []))]
        lineas += [x.lstrip() for x in _vinetas("Qué llevar", s.get("llevar", []))]
        lineas += [x.lstrip() for x in _vinetas("Qué preguntar", s.get("preguntar", []))]
        lineas += [x.lstrip() for x in _vinetas("Después de", s.get("despues_de", []))]
        lineas.append("")
    sin_tratar = [p for k, p in panel.items()
                  if not any(_mismo(v, p["especialidad"], True) for s in u["especialistas"] for v in s["variantes"])]
    if sin_tratar:
        lineas += ["Del panel de la ficha, ningún investigador propuso consultar: "
                   + ", ".join(p["especialidad"] for p in sin_tratar) + ".", ""]

    if u["huecos"]:
        lineas += ["## 5. Lo que sigue sin aclarar", ""] + [f"- {x}" for x in u["huecos"]] + [""]

    from tresia.motor import busqueda
    comprobacion = busqueda.estados(run)
    estados_ref = {k: d.get("final", d.get("estado")) for k, d in comprobacion["referencias"].items()}
    cuenta = {e: sum(1 for x in estados_ref.values() if x == e) for e in busqueda.ESTADOS}
    lineas += ["## Fuentes", "",
               "El motor buscó cada fuente en PubMed o Europe PMC y el verificador comparó su resumen con lo que se "
               "afirma de ella. «Verificada» quiere decir que el resumen lo dice, no que el estudio sea bueno ni que "
               "sirva para tu caso. Lee el artículo antes de llevarlo a una consulta.", "",
               f"Verificadas: {cuenta['verificada']}. Existen pero no apoyan lo que se afirma: {cuenta['no_apoya']}. "
               f"Existen sin resumen para comprobarlo: {cuenta['sin_resumen']}. "
               f"No encontradas: {cuenta['no_encontrada']}. Sin comprobar: {cuenta['no_comprobada']}.", ""]
    for r in u["referencias"]:
        d = comprobacion["referencias"].get(r["clave"], {})
        if d.get("estado") == "existe" and d.get("hallado"):        # los datos reales, no los que recordó el modelo
            h = d["hallado"]
            r = {**r, "title": h.get("title") or r.get("title", ""), "journal": h.get("journal") or r.get("journal", ""),
                 "year": h.get("year") or r.get("year", ""), "pmid": h.get("pmid") or r.get("pmid", ""),
                 "doi": h.get("doi") or r.get("doi", "")}
        partes = [r.get("authors", ""), r.get("title", ""), r.get("journal", ""), r.get("year", "")]
        texto = ". ".join(p for p in partes if p) or r["clave"]
        ids = ", ".join(x for x in (f"PMID {r['pmid']}" if r.get("pmid") else "", f"DOI {r['doi']}" if r.get("doi") else "",
                                    r.get("url", "")) if x)
        estado = busqueda.ESTADOS[estados_ref.get(r["clave"], "no_comprobada")]
        lineas.append(f"{r['n']}. {texto}{' (' + ids + ')' if ids else ''} — **{estado}**.")
    if not u["referencias"]:
        lineas.append("Ninguna.")
    lineas += ["", AVISO, ""]
    texto = "\n".join(lineas)
    run.escribir("informe.md", texto)
    return texto
