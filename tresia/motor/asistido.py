"""Encuadre asistido y revisión asistida (ADDENDUM-prueba2 §1.2 y §1.3).

Las dos tareas las hace el verificador fijo, fuera de la rotación, y nunca deciden:
- **Encuadre asistido** (opcional, antes de la ficha): lee el planteamiento del dueño y
  todos los materiales, también los de contexto, y propone la ficha rellena. El dueño
  la edita y la confirma; nada avanza sin su confirmación. El contexto solo lo ve el
  verificador en esta tarea; los demás papeles siguen sin verlo.
- **Revisión asistida** (tras adoptar, antes de aprobar el informe): contraste de la
  versión adoptada con la ficha (cada «tiene que cubrir» y cada restricción → cubierto,
  parcial o falta, con cita literal que el motor comprueba), versión llana para el dueño
  (derivada; no reemplaza a la adoptada) y alerta de proporcionalidad.
"""

from __future__ import annotations

import re

from tresia.calculo import citas
from tresia.motor import manual
from tresia.motor.ejecucion import Ejecucion

PASO_ENCUADRE = "encuadre_asistido"
PLANTEAMIENTO = "encuadre/planteamiento.json"
PROPUESTA = "encuadre/propuesta.json"

PASO_REVISION = "revision"
CONTRASTE_MODELO = "revision/contraste_verificador.json"
LLANA_MODELO = "revision/version_llana_verificador.json"
REVISION = "revision/revision.json"
LLANA = "revision/version_llana.md"
PALABRAS_PAGINA = 500           # «una página»: por encima, aviso

ESTADO_LEGIBLE = {"covered": "cubierto", "partial": "parcial", "missing": "falta", "sin_evaluar": "sin evaluar"}
CLASE_LEGIBLE = {"must_cover": "tiene que cubrir", "constraint": "restricción"}


def _clave(texto: str) -> str:
    return " ".join(re.sub(r"[^\w]+", " ", (texto or "").casefold()).split())


def _mismo(a: str, b: str) -> bool:
    ka, kb = _clave(a), _clave(b)
    return bool(ka and kb) and (ka == kb or ka in kb or kb in ka)


def _quitar_pendiente(run: Ejecucion, paso: str) -> None:
    with run.cerrojo:
        run.estado["pendientes"].pop(paso, None)
        run.guardar()


# --- encuadre asistido ---------------------------------------------------------------------
def pedir_propuesta(run: Ejecucion, planteamiento: str = "") -> None:
    """El dueño pide la propuesta de ficha. Se puede pedir otra (con otro planteamiento)
    mientras la ficha no exista."""
    if run.fase_actual != "encuadre":
        raise ValueError("La propuesta de ficha se pide en el encuadre.")
    if run.existe("ficha.json"):
        raise ValueError("Ya hay ficha: cámbiala con «Cambiar las respuestas».")
    run.escribir(PLANTEAMIENTO, {"texto": planteamiento.strip()})
    if run.existe(PROPUESTA):
        (run.carpeta / PROPUESTA).unlink()
    _quitar_pendiente(run, PASO_ENCUADRE)
    run.registrar_decision("encuadre", "pedir_propuesta", {"planteamiento": planteamiento.strip()})


def propuesta_pedida(run: Ejecucion) -> bool:
    return run.existe(PLANTEAMIENTO) and not run.existe("ficha.json")


def preparar_propuesta(run: Ejecucion) -> str:
    from tresia.motor.encuadre import materiales
    etiqueta = {"contexto": "context (other roles never see it)", "objeto": "object to validate",
                "restriccion": "constraint", "evidencia": "evidence"}
    entradas = {
        "owner_statement": run.leer(PLANTEAMIENTO).get("texto") or "(none: use the materials)",
        "materials": [{"name": m["nombre"], "current_label": etiqueta[m["etiqueta"]],
                       "text": run.leer(f"materiales/{m['archivo']}")} for m in materiales(run, True)],
    }
    return manual.preparar_ficha(run, PASO_ENCUADRE, "V", "verifier", entradas, PROPUESTA,
                                 tarea="framing", asignado="verificador")


def propuesta(run: Ejecucion) -> dict | None:
    return run.leer(PROPUESTA) if run.existe(PROPUESTA) else None


def valores_de_propuesta(p: dict) -> dict:
    """La propuesta del verificador con la forma del formulario de la ficha. Los números
    (cuotas, límites de palabras, tamaño de la cartera) no se rellenan: en la prueba real
    el verificador los inventaba aunque los materiales no los daban. Se enseñan aparte
    (``numeros_de_propuesta``) y el dueño los escribe si quiere."""
    lineas = lambda xs: "\n".join(x for x in (xs or []) if x)  # noqa: E731
    valores = {
        "objetivo": p.get("objective", ""),
        "objeto_a_validar": p.get("object_to_validate", ""),
        "restricciones": lineas(p.get("constraints")),
        "hechos_conocidos": lineas(p.get("known_facts")),
        "reglas_de_la_prueba": lineas(p.get("test_rules")),
        "principios": lineas(p.get("owner_principles")),
        "etapas": lineas(p.get("chain_stages")),
        "caras": lineas(p.get("faces")),
        "cobertura_obligatoria": "; ".join(p.get("must_cover") or []),
        "prohibiciones": p.get("forbidden", ""),
        "destinatarios": p.get("audience", ""),
        # Con menos de dos criterios el formulario no se puede enviar: mejor los de por defecto.
        "criterios_criba": ("\n".join(f"{k}: {d}" for k, d in p["screening_criteria"].items())
                            if len(p.get("screening_criteria") or {}) >= 2 else ""),
    }
    return {k: v for k, v in valores.items() if v not in (None, "", [], {})}


def numeros_de_propuesta(p: dict) -> list[str]:
    """Los números que propuso el verificador, en frases, solo como referencia."""
    q, lim, salida = p.get("phase_a_quotas") or {}, p.get("length_limits") or {}, []
    if q.get("min") is not None or q.get("max") is not None:
        texto = f"cuotas de la fase A: {q.get('min', '?')}–{q.get('max', '?')} opciones"
        if q.get("min_share_not_ai") is not None:
            texto += f", al menos {round(q['min_share_not_ai'] * 100)} % sin IA"
        salida.append(texto)
    if lim.get("body") or lim.get("annex"):
        salida.append("límites de palabras: " + ", ".join(f"{n} {v}" for n, v in
                                                          (("cuerpo", lim.get("body")), ("anexo", lim.get("annex"))) if v))
    if p.get("portfolio_size"):
        salida.append(f"opciones en la cartera: {p['portfolio_size']}")
    return salida


# --- revisión asistida ---------------------------------------------------------------------
def _adoptada(run: Ejecucion) -> dict | None:
    b = run.estado.get("fase_b", {})
    return next((v for v in b.get("versiones", []) if v["nombre"] == b.get("version_adoptada")), None)


def revision_pendiente(run: Ejecucion) -> bool:
    return _adoptada(run) is not None and not run.existe(REVISION)


def restricciones(run: Ejecucion) -> list[dict]:
    """Las restricciones contra las que se contrasta: las de la ficha y los materiales
    marcados como restricción (por su nombre y texto)."""
    from tresia.motor.encuadre import materiales
    ficha = run.leer("ficha.json") if run.existe("ficha.json") else {}
    salida = [{"item": r, "text": r} for r in ficha.get("restricciones") or []]
    salida += [{"item": m["nombre"], "text": run.leer(f"materiales/{m['archivo']}").strip()}
               for m in materiales(run) if m["etiqueta"] == "restriccion"]
    return salida


def preparar_revision(run: Ejecucion) -> dict[str, str]:
    from tresia.motor.encuadre import cobertura
    ficha = run.leer("ficha.json")
    v = _adoptada(run)
    texto = run.leer(v["ruta"])
    contraste = {
        "objective": ficha.get("objetivo", ""), "object_to_validate": ficha.get("objeto_a_validar", ""),
        "owner_principles": ficha.get("principios", []), "known_facts": ficha.get("hechos_conocidos") or [],
        "must_cover": cobertura(ficha), "constraints": restricciones(run), "text": texto,
    }
    llana = {"objective": ficha.get("objetivo", ""), "text": texto}
    return {
        "contraste": manual.preparar_ficha(run, PASO_REVISION, "contraste", "verifier", contraste, CONTRASTE_MODELO,
                                           tarea="review", asignado="verificador"),
        "llana": manual.preparar_ficha(run, PASO_REVISION, "llana", "verifier", llana, LLANA_MODELO,
                                       tarea="plain-version", asignado="verificador"),
    }


def problemas_de_contraste(datos: dict, entradas: dict) -> list[str]:
    """Para el reintento del modelo (en inglés): falta algún punto o la cita no está en el texto."""
    problemas = []
    filas = datos.get("contrast", [])
    pedidos = [("must_cover", i) for i in entradas.get("must_cover", [])]
    pedidos += [("constraint", r["item"]) for r in entradas.get("constraints", [])]
    for clase, item in pedidos:
        if not any(_mismo(f.get("item", ""), item) for f in filas):
            problemas.append(f'The {clase.replace("_", " ")} item "{item}" is missing from "contrast": '
                             "add it, copying the item exactly.")
    for f in filas:
        if f.get("status") != "missing" and not citas.localizar(f.get("quote", ""), entradas.get("text", "")):
            problemas.append(f'The quote for "{f.get("item")}" is not in the text word for word: copy the sentence '
                             "exactly, without paraphrase or ellipsis, or mark the item as missing.")
    return problemas


def cerrar_revision(run: Ejecucion) -> dict:
    """Une lo que devolvió el verificador con lo que comprueba el motor y lo guarda.
    La versión adoptada no se toca: la versión llana es un archivo aparte."""
    from tresia.motor.encuadre import cobertura
    ficha = run.leer("ficha.json")
    v = _adoptada(run)
    texto = run.leer(v["ruta"])
    modelo = run.leer(CONTRASTE_MODELO) if run.existe(CONTRASTE_MODELO) else {}
    filas_modelo = modelo.get("contrast", [])
    contraste = []
    pedidos = [("must_cover", i) for i in cobertura(ficha)] + [("constraint", r["item"]) for r in restricciones(run)]
    for clase, item in pedidos:
        f = next((x for x in filas_modelo if _mismo(x.get("item", ""), item)), None)
        if f is None:
            contraste.append({"item": item, "kind": clase, "status": "sin_evaluar", "quote": "", "located": False,
                              "note": "El verificador no lo evaluó."})
            continue
        lugar = citas.localizar(f.get("quote", ""), texto) if f.get("quote") else None
        contraste.append({"item": item, "kind": clase, "status": f.get("status", "sin_evaluar"),
                          "quote": f.get("quote", ""), "located": lugar is not None,
                          "start": lugar[0] if lugar else None, "note": f.get("note", ""),
                          "proposal": f.get("proposal", "")})
    prop = modelo.get("proportionality") or {}

    llana = (run.leer(LLANA_MODELO) if run.existe(LLANA_MODELO) else {}).get("text", "").strip()
    palabras = len(llana.split())
    if llana:
        run.escribir(LLANA, f"> Versión para el dueño en lenguaje llano, derivada de la versión {v['nombre']}. "
                            "No reemplaza a la versión adoptada.\n\n" + llana + "\n")

    revision = {"version": v["nombre"], "contraste": contraste, "proporcionalidad": prop,
                "version_llana": LLANA if llana else None, "palabras_version_llana": palabras}
    run.escribir(REVISION, revision)
    avisos = []
    faltan = [c for c in contraste if c["status"] in ("missing", "partial", "sin_evaluar")]
    if faltan:
        avisos.append(f"Revisión asistida: {len(faltan)} puntos de la ficha no están cubiertos del todo en la "
                      f"versión {v['nombre']}.")
    if sin_cita := [c for c in contraste if c["status"] in ("covered", "partial") and not c["located"]]:
        avisos.append(f"Revisión asistida: {len(sin_cita)} citas del contraste no se encuentran en el texto.")
    if prop.get("oversized"):
        avisos.append("Alerta de proporcionalidad: el plan parece sobredimensionado para el objetivo. "
                      + prop.get("why", ""))
    if palabras > PALABRAS_PAGINA:
        avisos.append(f"La versión llana tiene {palabras} palabras: más de una página.")
    from tresia.motor.llamadas import _anotar_aviso
    for a in avisos:
        _anotar_aviso(run, a)
    return revision


def revision(run: Ejecucion) -> dict | None:
    return run.leer(REVISION) if run.existe(REVISION) else None
