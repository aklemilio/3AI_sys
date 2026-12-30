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
- **Panel y revisión crítica.** Cada especialidad del panel la revisan los tres modelos
  (``specialist-review``): valoran cada hallazgo y lo que echan en falta entra en la unión. Un
  atacante lee el borrador del informe buscando huecos y riesgos.
- **Ámbito.** La ficha dice si el caso es médico. Si no lo es (``general``), el motor no usa las
  bases médicas, los papeles son ``researcher-general`` y ``specialist-review-general`` y el
  informe habla de opciones y proyectos comparables. Las fichas sin ámbito son médicas.
- **Informe (§5).** Hipótesis ordenadas con sus fuentes, tratamientos o soluciones descritos,
  ensayos, a quién consultar (por qué, qué llevar, qué preguntar, en qué orden) y fuentes.
  Con un aviso fijo: es material para preparar la conversación con los profesionales.
"""

from __future__ import annotations

import re
import unicodedata

from tresia.motor import manual
from tresia.motor.ejecucion import Ejecucion
from tresia.motor import supuestos as SUP

PASO_PANEL = "exploracion_panel"
PLANTEAMIENTO = "encuadre/planteamiento.json"
PROPUESTA = "encuadre/propuesta_exploracion.json"
UNION = "investigacion/union.json"
PASO_AGRUPAR = "agrupar_hallazgos"
PASO_REVISION = "revision_panel"
PANEL_BASE = "investigacion/panel_base.json"
PASO_ATAQUE = "ataque_exploracion"
ATAQUE = "investigacion/ataque.json"
VISTA = {"plausible": "plausible", "doubtful": "dudosa", "unlikely": "poco probable"}
GRAVEDAD = {"critical": "crítica", "high": "alta", "medium": "media", "low": "baja"}
AGRUPACION = "investigacion/agrupacion.json"
LISTAS_AGRUPABLES = {"hipotesis": "hypotheses", "tratamientos": "treatments", "ensayos": "trials",
                     "especialistas": "specialists"}
RANURAS = ("I1", "I2", "I3")
RONDAS_POR_DEFECTO = 3
MAX_RONDAS = 5

AVISO = ("**Aviso.** Este informe es material para preparar la conversación con los profesionales. "
         "No es un diagnóstico ni una indicación de tratamiento: ninguna decisión clínica debe tomarse sin ellos.")
AVISO_GENERAL = ("**Aviso.** Este informe es material para decidir y para preparar la conversación con los profesionales. "
                 "No es asesoramiento financiero, legal ni fiscal: no firmes ni comprometas dinero solo por lo que dice aquí.")
AMBITOS = {"medico": "Médico o de salud", "general": "Otro: negocio, proyecto, decisión..."}
VEROSIMILITUD = {"high": "alta", "medium": "media", "low": "baja"}
_PESO = {"high": 3, "medium": 2, "low": 1}
EVIDENCIA = {"guideline": "guía clínica", "trial": "ensayo", "case-series": "serie de casos",
             "case-report": "caso aislado", "expert-opinion": "opinión de expertos", "preclinical": "preclínico",
             "official-data": "datos oficiales", "law": "norma legal", "market-data": "datos de mercado",
             "study": "estudio", "comparable-project": "proyecto comparable"}


def es_exploracion(run: Ejecucion) -> bool:
    return run.tipo_encargo == "explorar"


def ficha(run: Ejecucion) -> dict | None:
    return run.leer("ficha.json") if run.existe("ficha.json") else None


def es_general(f: dict | None) -> bool:
    """¿El caso no es médico? Las fichas anteriores al campo «ámbito» son médicas."""
    return (f or {}).get("ambito") == "general"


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
    ambito = str(campos.get("ambito") or "medico")
    if ambito not in AMBITOS:
        raise ValueError("Di si el caso es médico o de otro ámbito.")
    nueva = {"tipo": "explorar", "ambito": ambito, "pregunta": pregunta, "hechos": lista(campos.get("hechos")),
             "descartado": lista(campos.get("descartado")), "probado": lista(campos.get("probado")),
             "consultados": lista(campos.get("consultados")), "restricciones": lista(campos.get("restricciones")),
             "apuestas": lista(campos.get("apuestas")), "abierto": lista(campos.get("abierto")),
             "panel": panel, "rondas": rondas, "supuestos": SUP.de_texto(campos.get("supuestos")),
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
    return {"ambito": f.get("ambito", "medico"), "pregunta": f["pregunta"], "hechos": "\n".join(f["hechos"]), "descartado": "\n".join(f["descartado"]),
            "probado": "\n".join(f["probado"]), "consultados": "\n".join(f["consultados"]),
            "restricciones": "\n".join(f["restricciones"]),
            "apuestas": "\n".join(f.get("apuestas") or []), "abierto": "\n".join(f.get("abierto") or []),
            "supuestos": SUP.a_texto(f.get("supuestos")), "rondas": str(f["rondas"]),
            "panel": "\n".join(f"{x['especialidad']}: {x['por_que']}".rstrip(": ") for x in f["panel"])}


# --- investigación -----------------------------------------------------------------------------------
def _ruta(n: int, ranura: str) -> str:
    return f"investigacion/ronda_{n}/{ranura}.json"


def puntos_abiertos(f: dict | None) -> list[dict]:
    """Lo que la persona dejó para que lo explore el consejo, con el identificador que citan los modelos."""
    return [{"id": f"A{i}", "texto": x} for i, x in enumerate((f or {}).get("abierto") or [], start=1)]


def _caso(f: dict) -> dict:
    abiertos = [{"id": x["id"], "point": x["texto"]} for x in puntos_abiertos(f)]
    return {**({"bets": f["apuestas"]} if f.get("apuestas") else {}), **({"open_points": abiertos} if abiertos else {}),
            "question": f["pregunta"], "key_facts": f["hechos"], "ruled_out": f["descartado"], "tried": f["probado"],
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
    papel = "researcher-general" if es_general(f) else "researcher"
    for r in RANURAS:
        manual.preparar_ficha(run, paso_ronda(n), r, papel, entradas, _ruta(n, r), tarea="round",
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
    from tresia.motor import fuentes_web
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

    for modelo, n, datos in _respuestas(run) + _panel_como_ronda(run):
        for r in datos.get("references") or []:
            if isinstance(r, dict) and (k := _clave_ref(r)):
                previa = refs.setdefault(k, {"clave": k, "estado": "no comprobada", "modelos": []})
                for campo in ("title", "authors", "year", "journal", "pmid", "doi", "url"):
                    if r.get(campo) and not previa.get(campo):
                        previa[campo] = str(r[campo])
                _anadir(previa.setdefault("titulos", []), [str(r.get("title") or "")])
                if str(r.get("claim") or "").strip() and (d := fuentes_web.dato(r)) not in previa.setdefault("datos", []):
                    previa["datos"].append(d)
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
                _anadir(e.setdefault("del_panel", []), [h.get("_panel") or ""])
                for campo, origen in (("apoya", "supports"), ("en_contra", "against"), ("pruebas", "tests")):
                    _anadir(e.setdefault(campo, []), h.get(origen))
            fundir(union["hipotesis"], h["name"], h, mas_h)
        nombres_h = {h.get("id"): h["name"] for h in datos.get("hypotheses") or []}
        for t in datos.get("treatments") or []:
            def mas_t(e, t=t):
                _anadir(e.setdefault("para", []), [nombres_h.get(t.get("for"), t.get("for") or "")])
                _anadir(e.setdefault("abiertos", []), [str(t.get("open_point") or "").strip().upper()])
                _anadir(e.setdefault("evidencia", []), [t.get("evidence") or ""])
                _anadir(e.setdefault("notas", []), [t.get("note") or ""])
                e.setdefault("votos_experimental", []).append(bool(t.get("experimental")))
                e["experimental"] = 2 * sum(e["votos_experimental"]) > len(e["votos_experimental"])   # mayoría
                _anadir(e.setdefault("del_panel", []), [t.get("_panel") or ""])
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
        if k in ("verosimilitud", "votos_experimental"):
            a.setdefault(k, []).extend(v)
        elif isinstance(v, list):
            lista = a.setdefault(k, [])
            _anadir(lista, [x for x in v if isinstance(x, str)])
            lista.extend(x for x in v if not isinstance(x, str) and x not in lista)
        elif k == "experimental":
            pass
        elif k not in a or not a[k]:
            a[k] = v
    a["nombre"] = min(a["variantes"], key=lambda v: (len(_significativas(_norm(v))) < 2, len(v)))
    if a.get("votos_experimental"):
        a["experimental"] = 2 * sum(a["votos_experimental"]) > len(a["votos_experimental"])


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
    # Fuera de lo médico casi ninguna fuente tiene PMID o DOI: sin su dirección no se podría seguir la pista.
    campos = ("title", "year", "journal", "pmid", "doi") + (("url",) if es_general(ficha(run)) else ())
    return {"hypotheses": [{"name": h["nombre"], "brought_by": f"{h['fuentes']} of 3",
                            "supports": h.get("apoya", [])[:4], "against": h.get("en_contra", [])[:4],
                            "tests": h.get("pruebas", [])[:3]} for h in u["hipotesis"]],
            "treatments": [{"name": t["nombre"], "for": t.get("para", []), "evidence": t.get("evidencia", [])}
                           for t in u["tratamientos"]],
            "trials": [{"title": e["nombre"], "registry_id": e.get("registro", "")} for e in u["ensayos"]],
            "specialists": [s["nombre"] for s in u["especialistas"]],
            "references": [{k: r.get(k, "") for k in campos} for r in u["referencias"]],
            "gaps": u["huecos"]}


# --- revisión del panel y atacante (entrega 3) ---------------------------------------------------------
def _ruta_revision(ranura: str) -> str:
    return f"investigacion/panel/{ranura}.json"


def ranuras_revision(f: dict) -> list[str]:
    """«S2-3»: tercer revisor de la segunda especialidad. Nunca dice qué modelo es."""
    return [f"S{i}-{k}" for i in range(1, len(f["panel"]) + 1) for k in (1, 2, 3)]


def preparar_revision_panel(run: Ejecucion) -> None:
    """Cada especialidad del panel la revisan los tres modelos por separado, con búsqueda web.
    Los hallazgos llevan ids (H1, T1…) guardados aparte para leer las valoraciones después."""
    from tresia.motor import fuentes_web
    from tresia.motor.llamadas import asignacion_ciega
    f, u = ficha(run), unir(run)
    base = {f"H{i}": h["nombre"] for i, h in enumerate(u["hipotesis"], start=1)}
    base |= {f"T{i}": t["nombre"] for i, t in enumerate(u["tratamientos"], start=1)}
    run.escribir(PANEL_BASE, base)
    hallazgos = {
        "hypotheses": [{"id": f"H{i}", "name": h["nombre"], "brought_by": f"{h['fuentes']} of 3",
                        "supports": h.get("apoya", [])[:3], "against": h.get("en_contra", [])[:3]}
                       for i, h in enumerate(u["hipotesis"], start=1)],
        "treatments": [{"id": f"T{i}", "name": t["nombre"], "for": t.get("para", []), "evidence": t.get("evidencia", []),
                        "experimental": bool(t.get("experimental"))} for i, t in enumerate(u["tratamientos"], start=1)],
        "trials": [{"title": e["nombre"], "registry_id": e.get("registro", "")} for e in u["ensayos"]]}
    if (fallan := fuentes_web.problemas(run, u["referencias"])):
        hallazgos["sources_that_failed_the_engine_check"] = fallan
    papel = "specialist-review-general" if es_general(f) else "specialist-review"
    for i, p in enumerate(f["panel"], start=1):
        asignacion = asignacion_ciega(run, f"panel_{i}", ["1", "2", "3"])
        entradas = {"specialty": p["especialidad"], "why": p["por_que"], "case": _caso(f), "findings": hallazgos,
                    **SUP.para_papeles(f)}
        for k in ("1", "2", "3"):
            ranura = f"S{i}-{k}"
            manual.preparar_ficha(run, PASO_REVISION, ranura, papel, entradas, _ruta_revision(ranura),
                                  asignado=asignacion[k])
    with run.cerrojo:
        for r in run.estado["pendientes"][PASO_REVISION].values():
            r["web"] = True
        run.guardar()


def _revisiones(run: Ejecucion) -> list[tuple[str, dict, dict]]:
    """(modelo, especialidad de la ficha, datos) de cada revisión recibida."""
    f = ficha(run)
    if not f:
        return []
    salida = []
    for i, p in enumerate(f["panel"], start=1):
        asignacion = run.estado.get("asignacion", {}).get(f"panel_{i}", {})
        for k in ("1", "2", "3"):
            ruta = _ruta_revision(f"S{i}-{k}")
            if run.existe(ruta):
                salida.append((asignacion.get(k, k), p, run.leer(ruta)))
    return salida


def _panel_como_ronda(run: Ejecucion) -> list[tuple[str, int, dict]]:
    """Lo que el panel echa en falta entra en la unión como una ronda más (ronda 0), con su
    especialidad anotada: así también se agrupa y sus fuentes se comprueban."""
    salida = []
    for modelo, p, datos in _revisiones(run):
        faltan = datos.get("missing") or []
        salida.append((modelo, 0, {
            "hypotheses": [{"name": m["name"], "likelihood": "", "supports": [m.get("why") or ""], "refs": m.get("refs"),
                            "_panel": p["especialidad"]} for m in faltan if m.get("kind") == "hypothesis"],
            "treatments": [{"name": m["name"], "note": m.get("why") or "", "refs": m.get("refs"),
                            "_panel": p["especialidad"]} for m in faltan if m.get("kind") == "treatment"],
            "references": datos.get("references") or []}))
    return salida


def vistas_del_panel(run: Ejecucion) -> dict[str, list[dict]]:
    """Nombre del hallazgo (normalizado) → valoraciones de los especialistas."""
    if not run.existe(PANEL_BASE):
        return {}
    base, salida = run.leer(PANEL_BASE), {}
    for _, p, datos in _revisiones(run):
        for a in datos.get("assessments") or []:
            if a.get("id") in base and a.get("view") in VISTA:
                salida.setdefault(_norm(base[a["id"]]), []).append(
                    {"especialidad": p["especialidad"], "vista": a["view"], "por_que": a.get("why", ""),
                     "prueba": a.get("test", "")})
    return salida


def _vistas_de(vistas: dict, x: dict) -> list[dict]:
    salida = []
    for v in x.get("variantes", [x["nombre"]]):
        salida += vistas.get(_norm(v), [])
    return salida


def resumen_panel(run: Ejecucion) -> list[dict]:
    """Por especialidad: alarmas, lo que añade, pruebas, preguntas y qué llevar (sin repetir)."""
    por = {}
    for _, p, datos in _revisiones(run):
        e = por.setdefault(p["especialidad"], {"especialidad": p["especialidad"], "revisores": 0, "alarmas": [],
                                                "anade": [], "pruebas": [], "preguntas": [], "llevar": []})
        e["revisores"] += 1
        e["alarmas"] += [x for x in datos.get("red_flags") or [] if isinstance(x, str)]
        e["preguntas"] += [x for x in datos.get("questions") or [] if isinstance(x, str)]
        e["llevar"] += [x for x in datos.get("bring") or [] if isinstance(x, str)]
        for m in datos.get("missing") or []:
            (e["pruebas"] if m.get("kind") == "test" else e["anade"]).append(m["name"])
    return list(por.values())


def preparar_ataque(run: Ejecucion) -> None:
    """Un atacante (a ciegas, con búsqueda web) revisa el borrador del informe con el panel."""
    from tresia.motor.llamadas import asignacion_ciega
    f = ficha(run)
    letra = asignacion_ciega(run, "ataque_exploracion", ["X", "Y", "Z"])["X"]
    entradas = {
        "objective": f"Help the owner prepare the consultations about this open question: {f['pregunta']}",
        "object_to_validate": "The draft research report below (case type «Explore options»).",
        "known_facts": {"key_facts": f["hechos"], "ruled_out": f["descartado"], "tried": f["probado"],
                        "consulted": f["consultados"]},
        "version": generar_informe(run, escribir=False),
        "verifier_notes": "Sources and trial numbers are checked by the engine after this review.",
        "owner_decisions": f["restricciones"],
        **{k: v for k, v in _caso(f).items() if k in ("bets", "open_points")},
        **SUP.para_papeles(f), "faces": [p["especialidad"] for p in f["panel"]],
        "focus": ["Gaps and risks in the report, following the section «Explore options» case type."]}
    if es_general(f):
        entradas["focus"].append(
            "This is not a medical case. In the report, options are courses of action and comparable projects take the "
            "place of trials; use your web search tool with the terms of the subject, not medical ones. Check first "
            "whether the report answers the owner's question with reasons, and whether its figures and legal claims hold.")
    manual.preparar_ficha(run, PASO_ATAQUE, "X", "attacker", entradas, ATAQUE, asignado=letra)
    with run.cerrojo:
        run.estado["pendientes"][PASO_ATAQUE]["X"]["web"] = True
        run.guardar()


# --- informe (§5) --------------------------------------------------------------------------------------
def _lineas_panel(x: dict, vistas: dict) -> list[str]:
    """«Panel: plausible para Reumatología y Genética; dudosa para Hematología.» y quién lo propuso."""
    salida = []
    if x.get("del_panel") and any(x["del_panel"]):
        salida.append(f"   - Propuesto por el panel: {', '.join(p for p in x['del_panel'] if p)}.")
    por_vista: dict[str, list[str]] = {}
    for v in _vistas_de(vistas, x):
        _anadir(por_vista.setdefault(v["vista"], []), [v["especialidad"]])
    if por_vista:
        partes = [f"{VISTA[k]} para {', '.join(por_vista[k])}" for k in VISTA if k in por_vista]
        salida.append(f"   - Panel: {'; '.join(partes)}.")
        dudas = [f"{v['especialidad']}: {v['por_que']}" for v in _vistas_de(vistas, x)
                 if v["vista"] in ("doubtful", "unlikely") and v["por_que"]]
        salida += [f"     - {d}" for d in list(dict.fromkeys(dudas))[:3]]
    return salida


def _fuentes(x: dict) -> str:
    return "una sola fuente" if x["una_sola_fuente"] else f"la trajeron {x['fuentes']} de 3 investigadores"


def _citas(u: dict, claves: list[str]) -> str:
    numeros = sorted(u["numeros"][k] for k in claves if k in u["numeros"])
    return (" Fuentes: " + ", ".join(f"[{n}]" for n in numeros) + ".") if numeros else " Sin fuentes citadas."


def _vinetas(titulo: str, xs: list[str], maximo: int = 4) -> list[str]:
    """Una línea por concepto, con lo más repetido primero y un máximo: el detalle completo queda
    en los archivos de la ejecución (investigacion/)."""
    xs = _por_frecuencia([x for x in xs if x])
    if not xs:
        return []
    resto = len(xs) - maximo
    return [f"  - {titulo}: " + "; ".join(xs[:maximo]) + (f" (y {resto} más)" if resto > 0 else "")]


def _por_frecuencia(xs: list[str]) -> list[str]:
    """Junta frases parecidas (las dice más de un modelo) y las ordena de más a menos repetidas."""
    grupos: list[list[str]] = []
    for x in xs:
        g = next((g for g in grupos if _mismo(g[0], x)), None)
        (g.append(x) if g else grupos.append([x]))
    return [min(g, key=len) for g in sorted(grupos, key=lambda g: -len(g))]


ESTADO_ENSAYO = {"RECRUITING": "reclutando", "NOT_YET_RECRUITING": "todavía no recluta", "COMPLETED": "terminado",
                 "ACTIVE_NOT_RECRUITING": "activo, sin reclutar", "TERMINATED": "interrumpido", "WITHDRAWN": "retirado",
                 "SUSPENDED": "suspendido", "ENROLLING_BY_INVITATION": "por invitación", "UNKNOWN": "estado desconocido"}


def _resumen(run: Ejecucion, u: dict, vistas: dict) -> list[str]:
    """Una página para leer primero: lo principal de cada sección, con el detalle debajo."""
    from tresia.motor import busqueda
    general = es_general(ficha(run))
    lineas = ["## En resumen", ""]
    if u["hipotesis"]:
        lineas.append("**Respuestas posibles, de más a menos respaldadas:**" if general else "**Hipótesis principales:**")
        for h in u["hipotesis"][:5]:
            vista = {VISTA[v["vista"]] for v in _vistas_de(vistas, h)}
            lineas.append(f"- {h['nombre']} ({_fuentes(h)}" + (f"; panel: {', '.join(sorted(vista))}" if vista else "") + ").")
        lineas.append("")
    if u["tratamientos"]:
        lineas.append(f"**{'Opciones más citadas' if general else 'Tratamientos más citados'}:** " + "; ".join(
            t["nombre"] + ((" (sin precedentes conocidos)" if general else " (experimental)") if t.get("experimental") else "") for t in u["tratamientos"][:5]) + ".")
        lineas.append("")
    ensayos = busqueda.estados(run)["ensayos"]
    reclutan = [e for e in u["ensayos"] if ensayos.get((e.get("registro") or "").strip().upper(), {}).get("estado")
                in ("RECRUITING", "NOT_YET_RECRUITING")]
    if reclutan:
        lineas += ["**Ensayos que reclutan o van a reclutar:** " + "; ".join(
            f"{e['nombre']} ({e['registro']})" for e in reclutan[:5]) + ".", ""]
    if u["especialistas"]:
        lineas += ["**Consultas más señaladas:** " + "; ".join(s["nombre"] for s in u["especialistas"][:4]) + ".", ""]
    if run.existe(ATAQUE) and (a := run.leer(ATAQUE)).get("verdict_reason"):
        lineas += [f"**Revisión crítica:** {a['verdict_reason']}", ""]
    return lineas


def _lo_abierto(f: dict, u: dict) -> list[str]:
    """Qué alternativas trajo el consejo para cada punto que la persona dejó abierto."""
    puntos = puntos_abiertos(f)
    if not puntos:
        return []
    lineas = ["## Lo que dejaste abierto", ""]
    for p in puntos:
        opciones = [t for t in u["tratamientos"] if p["id"] in t.get("abiertos", [])]
        lineas.append(f"- **{p['texto']}** " + ("; ".join(f"{t['nombre']} ({_fuentes(t)})" for t in opciones) + "."
                                                if opciones else "Nadie trajo alternativas para este punto."))
    return lineas + [""]


def generar_informe(run: Ejecucion, escribir: bool = True) -> str:
    """El informe §5. Con ``escribir=False`` es el borrador que lee el atacante."""
    from tresia.motor import busqueda, comparar, fuentes_web
    from tresia.motor.modelos import seccion_informe
    from tresia.motor.preparacion import nota_de_informe
    f, u = ficha(run), unir(run)
    vistas, general = vistas_del_panel(run), es_general(f)
    aviso = AVISO_GENERAL if general else AVISO
    lineas = [f"# Informe: {run.estado['nombre']}", "", aviso, "",
              f"**Pregunta.** {f['pregunta']}", "",
              f"Investigación: {rondas_hechas(run)} ronda(s) de 3 investigadores. Es una unión, no una votación: "
              "lo que trae un solo investigador se conserva y se marca como «una sola fuente».", ""]
    lineas += nota_de_informe(run)
    if run.existe("anonimizacion/tabla.json"):
        lineas += ["El caso está anonimizado: los modelos solo vieron los marcadores. Puedes leer este informe con los "
                   "datos reales solo en este PC.", ""]

    lineas += _resumen(run, u, vistas) + SUP.seccion_informe(run) if escribir else []
    lineas += _lo_abierto(f, u)
    lineas += ["## 1. Respuestas posibles" if general else "## 1. Hipótesis", ""]
    if not u["hipotesis"]:
        lineas += ["Ninguna.", ""]
    for i, h in enumerate(u["hipotesis"], start=1):
        v = list(dict.fromkeys(VEROSIMILITUD.get(x, x) for x in h["verosimilitud"] if x))     # sin repetir
        lineas.append(f"{i}. **{h['nombre']}** ({_fuentes(h)}; verosimilitud: {', '.join(v) or 'sin valorar'})."
                      + _citas(u, h["refs"]))
        lineas += _vinetas("A favor", h.get("apoya", [])) + _vinetas("En contra", h.get("en_contra", []))
        lineas += _vinetas("Prueba que la confirmaría o descartaría", h.get("pruebas", []))
        lineas += _lineas_panel(h, vistas)
    lineas.append("")

    lineas += ["## 2. Opciones que puedes tomar" if general else "## 2. Tratamientos o soluciones descritos en la literatura", ""]
    if not u["tratamientos"]:
        lineas += ["Ninguna." if general else "Ninguno.", ""]
    for t in u["tratamientos"]:
        ev = ", ".join(EVIDENCIA.get(x, x) for x in t.get("evidencia", []) if x) or "sin nivel indicado"
        para = ", ".join(x for x in t.get("para", []) if x)
        lineas.append(f"- **{t['nombre']}**{(' (sin precedentes conocidos)' if general else ' (experimental)') if t.get('experimental') else ''}: "
                      f"{'para ' + para + '; ' if para else ''}evidencia: {ev}; {_fuentes(t)}." + _citas(u, t["refs"]))
        lineas += _vinetas("Nota", t.get("notas", []))
        lineas += _lineas_panel(t, vistas)
    lineas.append("")

    lineas += ["## 3. Proyectos y programas para comparar o contactar" if general else "## 3. Ensayos clínicos que podrían encajar", ""]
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

    panel_res = resumen_panel(run)
    if panel_res:
        lineas += ["## 4. Revisión del panel de especialistas", "",
                   "Cada especialidad de tu panel la revisaron tres modelos por separado. Lo que echaron en falta ya "
                   "está en las listas de arriba, marcado como propuesto por el panel.", ""]
        for e in panel_res:
            lineas.append(f"### {e['especialidad']}")
            lineas += [x.lstrip() for x in _vinetas("Señales de alarma", e["alarmas"], 3)]
            lineas += [x.lstrip() for x in _vinetas("Añade", e["anade"], 5)]
            lineas += [x.lstrip() for x in _vinetas("Pruebas que sugiere", e["pruebas"], 5)]
            lineas += [x.lstrip() for x in _vinetas("Qué preguntar", e["preguntas"], 5)]
            lineas += [x.lstrip() for x in _vinetas("Qué llevar", e["llevar"], 4)]
            lineas.append("")
    n_sec = 5 if panel_res else 4
    lineas += [f"## {n_sec}. A quién consultar", "",
               ("" if general else "No se nombran médicos ni centros concretos. ") + "El orden sugerido sale de lo que depende de otra consulta.", ""]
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
        n_sec += 1
        huecos = _por_frecuencia(u["huecos"])
        lineas += [f"## {n_sec}. Lo que sigue sin aclarar", ""] + [f"- {x}" for x in huecos[:10]]
        lineas += ([f"- (y {len(huecos) - 10} más)"] if len(huecos) > 10 else []) + [""]
    if escribir and run.existe(ATAQUE):
        a = run.leer(ATAQUE)
        n_sec += 1
        lineas += [f"## {n_sec}. Huecos y riesgos que señala la revisión crítica", "",
                   "Un modelo leyó el borrador de este informe buscando lo que falta, lo que contradice los hechos y "
                   "lo que podría ser arriesgado.", ""]
        if a.get("verdict_reason"):
            lineas += [f"**Valoración:** {a['verdict_reason']}", ""]
        orden = {"critical": 0, "high": 1, "medium": 2, "low": 3}
        for h in sorted(a.get("findings") or [], key=lambda h: orden.get(h.get("severity"), 4)):
            lineas.append(f"- **{h.get('name', '')}** (gravedad {GRAVEDAD.get(h.get('severity'), h.get('severity', ''))}"
                          + (f"; {h['section']}" if h.get("section") else "") + f"): {h.get('problem', '')}")
            if h.get("fix"):
                lineas.append(f"  - Qué hacer: {h['fix']}")
        if a.get("path_to_ready"):
            lineas.append("- Para que el informe sirva: " + "; ".join(a["path_to_ready"]) + ".")
        for ad in a.get("additions") or []:
            lineas.append(f"- **Falta: {ad.get('name', '')}.** {ad.get('description', '')}"
                          + (f" Por qué: {ad['why']}" if ad.get("why") else ""))
        lineas.append("")

    comprobacion = busqueda.estados(run)
    citadas = {k for clave in ("hipotesis", "tratamientos", "ensayos") for x in u[clave] for k in x["refs"]}
    estados_ref = {k: d.get("final", d.get("estado")) for k, d in comprobacion["referencias"].items() if k in citadas}
    cuenta = {e: sum(1 for x in estados_ref.values() if x == e) for e in busqueda.ESTADOS}
    web = fuentes_web.registro(run) if general else {}
    lineas += ["## Fuentes", "",
               "El motor abrió cada dirección y buscó en el texto el dato que se toma de ella. «Comprobada» quiere decir que una "
               "frase literal de la fuente lo apoya, no que sea cierto ni que se aplique a tu caso. «Se leyó y no se encontró» "
               "puede ser un fallo de la búsqueda en un texto largo. Lee las que sostengan una decisión." if web else
               "El motor no abrió las direcciones citadas. «Sin comprobar» no quiere decir que sean falsas, sino que "
               "tienes que abrirlas tú antes de apoyarte en ellas." if general else
               "El motor buscó cada fuente en PubMed o Europe PMC y el verificador comparó su resumen con lo que se "
               "afirma de ella. «Verificada» quiere decir que el resumen lo dice, no que el estudio sea bueno ni que "
               "sirva para tu caso. Lee el artículo antes de llevarlo a una consulta.", "",
               f"Artículos cuyo resumen lo dice: {cuenta['verificada']}. Artículos que no lo apoyan o no se encuentran: "
               f"{cuenta['no_apoya'] + cuenta['no_encontrada']}. Artículos sin resumen: {cuenta['sin_resumen']}. "
               + fuentes_web.recuento(
                   web, [r for r in u["referencias"] if r["clave"] in citadas
                         and estados_ref.get(r["clave"], "no_comprobada") == "no_comprobada"]) if web else
               f"Verificadas: {cuenta['verificada']}. Existen pero no apoyan lo que se afirma: {cuenta['no_apoya']}. "
               f"Existen sin resumen para comprobarlo: {cuenta['sin_resumen']}. "
               f"No encontradas: {cuenta['no_encontrada']}. Sin comprobar: {cuenta['no_comprobada']}.", ""]
    if web:
        lineas += comparar.fuentes_que_mirar(web, [r for r in u["referencias"] if r["clave"] in citadas], comparar.usos(u))
    for r in u["referencias"]:
        if r["clave"] not in citadas:          # listadas por un modelo, pero ningún hallazgo las usa
            continue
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
        if web and estado == busqueda.ESTADOS["no_comprobada"] and (e := fuentes_web.estado_de(web, r)):
            estado = fuentes_web.etiqueta(e)
        lineas.append(f"{r['n']}. {texto}{' (' + ids + ')' if ids else ''} — **{estado}**.")
        if web:
            lineas += comparar.detalle(fuentes_web.estado_de(web, r), "   ")
    if not citadas:
        lineas.append("Ninguna.")
    lineas.append("")
    if escribir:                 # nunca en el borrador que lee el atacante: rompería la evaluación a ciegas
        lineas += seccion_informe(run)
    lineas += [aviso, ""]
    texto = "\n".join(lineas)
    if escribir:
        run.escribir("informe.md", texto)
    return texto
