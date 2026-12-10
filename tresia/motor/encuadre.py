"""Ingesta, encuadre y línea base (SPEC §4.1–4.3 y §6).

- Cada material lleva una etiqueta: contexto, objeto, restricción o evidencia.
  El contexto nunca llega a los papeles (lección 1).
- El encuadre son las 11 preguntas universales con valores por defecto; producen
  ``ficha.json``, que el dueño confirma (⛔).
- La línea base (opciones obvias) se escribe antes de la fase A y no se entrega a
  los papeles: sirve para medir la novedad.
"""

from __future__ import annotations

import re
from pathlib import Path

from tresia.motor.ejecucion import Ejecucion

ETIQUETAS = ("contexto", "objeto", "restriccion", "evidencia")

# Vacías por defecto: no se heredan las del caso libanés (ADDENDUM-prueba2 §1.2).
ETAPAS_POR_DEFECTO: list[str] = []
CRITERIOS_POR_DEFECTO = {
    "impact": "effect on the objective",
    "feasibility": "doable now with the means described",
    "evidence": "strength of precedent or reasoning",
    "safety": "low risk to the people involved",
    "inclusion": "reaches the priority groups",
}

# (clave en la ficha, pregunta para el dueño, valor por defecto)
PREGUNTAS: list[tuple[str, str, object]] = [
    ("materiales", "¿Qué es cada material: contexto, objeto a validar, restricción o evidencia?", "Se toma de la ingesta."),
    ("decision", "¿Qué decisión tomarás con el resultado: abrir opciones, validar o ambas?", "ambas"),
    ("fijo_y_cuestionable", "¿Qué es fijo y qué se puede cuestionar, incluida la premisa?",
     "Fijo: el objetivo. Todo lo demás, incluida la premisa, se puede cuestionar."),
    ("prohibiciones", "¿Qué no se puede tocar, usar ni revelar?", "Datos personales y nombres de particulares."),
    ("destinatarios", "¿Para quién es, a quién afecta y quién podría quedar fuera?", ""),
    ("exposicion", "¿Qué relación tienes con el objeto y cuánto quieres exponerte?", "Uso interno; no se publica nada sin aprobación."),
    ("criterios_prueba", "¿Cómo sabremos que está bien y qué cuenta como prueba?",
     "Fuentes con fragmento verificado, razonamientos con premisas explícitas y conocimiento del dueño marcado como tal."),
    ("criticos", "¿Qué es crítico y detiene el proceso, y cuánto inviertes?", ""),
    ("cobertura_obligatoria", "¿Qué tiene que cubrir sí o sí?", "Toda la cadena, hasta el uso real."),
    ("caras", "¿Qué caras tiene el problema, qué manda en cada una y cuál obliga?", []),
    ("sin_intervencion", "¿Cómo evoluciona el problema si no hacemos nada y qué valor queda entonces?",
     "Lo explora la fase A con la técnica T7."),
]

# Campos de configuración de la ficha que no son preguntas (SPEC §6), con sus valores por defecto.
CONFIGURACION_POR_DEFECTO = {
    "objetivo": "",
    # Qué se valida exactamente (obligatorio) y lo que el dueño ya sabe: va como hecho,
    # para que no vuelva como «premisa por confirmar» (ADDENDUM-prueba2 §1.2 y §2).
    "objeto_a_validar": "",
    "hechos_conocidos": [],
    # Lo que limita las soluciones (llega a los papeles) y las reglas de cómo se hace esta
    # prueba, que no son límites del entregable y no llegan al constructor.
    "restricciones": [],
    "reglas_de_la_prueba": [],
    "fuentes_aceptadas": ["source", "reasoning", "owner", "position"],
    "principios": ["Proportionality: protect what can really be protected; give an honest warning about the rest."],
    "criterios_criba": CRITERIOS_POR_DEFECTO,
    "criterios_prioritarios": ["impact", "inclusion"],
    "etapas": ETAPAS_POR_DEFECTO,
    "cuotas_fase_a": {"opciones_min": 15, "opciones_max": 25, "min_sin_ia": 1 / 3, "una_por_etapa": True},
    "limites": {},       # p. ej. {"cuerpo": 1600, "anexo": 800}
    "partes": {},        # p. ej. {"cuerpo": [null, "# Annex"], "anexo": ["# Annex", null]}
    "cartera_n": 10,
    "foco_ataque": [],
    "ciclos_max": 3,
}


def cobertura(ficha: dict) -> list[str]:
    """Los «tiene que cubrir» de la ficha como lista: uno por línea o separados por «;»."""
    valor = ficha.get("cobertura_obligatoria") or []
    partes = valor if isinstance(valor, list) else re.split(r"[;\n]+", str(valor))
    return [p.strip().rstrip(".").strip() for p in partes if p.strip().rstrip(".").strip()]


# --- ingesta -----------------------------------------------------------------------------
def _nombre_archivo(nombre: str) -> str:
    base = re.sub(r"[^\w.-]+", "_", nombre, flags=re.UNICODE).strip("_") or "material"
    return base if "." in base else base + ".md"


def ingestar(run: Ejecucion, nombre: str, etiqueta: str, texto: str | None = None,
             ruta: str | Path | None = None, descripcion: str = "", solo_fase_b: bool = False) -> dict:
    """Guarda un material en ``materiales/`` con su etiqueta. ``solo_fase_b``: los
    exploradores de la fase A no lo ven (por ejemplo, el documento a validar, para
    que no sesgue la apertura de opciones)."""
    if etiqueta not in ETIQUETAS:
        raise ValueError(f"Etiqueta no válida: {etiqueta!r}. Usa una de {', '.join(ETIQUETAS)}.")
    if texto is None:
        if ruta is None:
            raise ValueError("Hace falta el texto o la ruta del material.")
        texto = Path(ruta).read_text(encoding="utf-8")
    with run.cerrojo:
        indice = run.leer("materiales/indice.json") if run.existe("materiales/indice.json") else []
        archivo = _nombre_archivo(nombre)
        if any(m["archivo"] == archivo for m in indice):
            archivo = f"{len(indice) + 1:02d}_{archivo}"
        run.escribir(f"materiales/{archivo}", texto)
        entrada = {"nombre": nombre, "archivo": archivo, "etiqueta": etiqueta, "descripcion": descripcion,
                   "palabras": len(texto.split()), "solo_fase_b": bool(solo_fase_b) and etiqueta != "contexto"}
        indice.append(entrada)
        run.escribir("materiales/indice.json", indice)
    return entrada


def materiales(run: Ejecucion, incluir_contexto: bool = False) -> list[dict]:
    if not run.existe("materiales/indice.json"):
        return []
    return [m for m in run.leer("materiales/indice.json") if incluir_contexto or m["etiqueta"] != "contexto"]


def materiales_para_papeles(run: Ejecucion, para_fase_a: bool = False) -> list[dict]:
    """Lo que sí reciben los papeles: objeto, restricciones y evidencia. Nunca el
    contexto; en la fase A, tampoco los materiales marcados «solo para la fase B»."""
    return [{"name": m["nombre"], "kind": {"objeto": "object to validate", "restriccion": "constraint",
                                            "evidencia": "evidence"}[m["etiqueta"]],
             "text": run.leer(f"materiales/{m['archivo']}")}
            for m in materiales(run) if not (para_fase_a and m.get("solo_fase_b"))]


def reetiquetar(run: Ejecucion, nombre: str, etiqueta: str) -> dict:
    """El dueño cambia la etiqueta de un material antes de crear la ficha (por ejemplo,
    un límite que estaba como contexto y no llegaba a los papeles)."""
    if etiqueta not in ETIQUETAS:
        raise ValueError(f"Etiqueta no válida: {etiqueta!r}.")
    if run.existe("ficha.json"):
        raise ValueError("La ficha ya existe: las etiquetas se cambian antes de crearla.")
    with run.cerrojo:
        indice = run.leer("materiales/indice.json")
        m = next((x for x in indice if x["nombre"] == nombre), None)
        if m is None:
            raise ValueError(f"No hay ningún material «{nombre}».")
        antes, m["etiqueta"] = m["etiqueta"], etiqueta
        if etiqueta == "contexto":
            m["solo_fase_b"] = False
        run.escribir("materiales/indice.json", indice)
    run.registrar_decision("encuadre", "reetiquetar", {"material": nombre, "antes": antes, "ahora": etiqueta})
    return m


def cerrar_ingesta(run: Ejecucion) -> None:
    if not any(m["etiqueta"] == "objeto" for m in materiales(run)):
        raise ValueError("Falta al menos un material marcado como «objeto».")
    run.registrar_decision("ingesta", "ingesta_cerrada", {"materiales": len(materiales(run, True))})


# --- encuadre ----------------------------------------------------------------------------
def preguntas() -> list[dict]:
    return [{"clave": k, "pregunta": p, "por_defecto": d} for k, p, d in PREGUNTAS]


def responder_encuadre(run: Ejecucion, respuestas: dict, configuracion: dict | None = None) -> dict:
    """Construye ``ficha.json`` con las respuestas del dueño y los valores por defecto,
    marca qué campos usan el valor por defecto y deja la fase esperando su confirmación."""
    if not (respuestas.get("objetivo") or (configuracion or {}).get("objetivo")):
        raise ValueError("Falta el objetivo.")
    if not str((configuracion or {}).get("objeto_a_validar") or "").strip():
        raise ValueError("Falta el objeto a validar: di qué hay que validar exactamente.")
    configuracion = dict(configuracion or {})
    criterios = configuracion.get("criterios_criba")
    if criterios:
        # Los criterios prioritarios (desempate de la cartera) tienen que existir entre los criterios.
        prioritarios = [c for c in configuracion.get("criterios_prioritarios", CONFIGURACION_POR_DEFECTO["criterios_prioritarios"])
                        if c in criterios]
        configuracion["criterios_prioritarios"] = prioritarios or list(criterios)[:2]
    ficha: dict = {}
    por_defecto: list[str] = []
    for clave, _, defecto in PREGUNTAS:
        if respuestas.get(clave) not in (None, "", []):
            ficha[clave] = respuestas[clave]
        else:
            ficha[clave] = defecto
            por_defecto.append(clave)
    ficha["materiales"] = [{"nombre": m["nombre"], "etiqueta": m["etiqueta"]} for m in materiales(run, True)]
    config = {**CONFIGURACION_POR_DEFECTO, **(configuracion or {})}
    config["objetivo"] = respuestas.get("objetivo") or config["objetivo"]
    for clave, valor in CONFIGURACION_POR_DEFECTO.items():
        ficha[clave] = config[clave]
        if clave not in configuracion and clave != "objetivo":
            por_defecto.append(clave)
    ficha["valores_por_defecto"] = por_defecto
    run.escribir("ficha.json", ficha)
    run.pedir_aprobacion()
    return ficha


# --- línea base ---------------------------------------------------------------------------
def registrar_linea_base(run: Ejecucion, opciones: list[str], origen: str = "dueno") -> list[dict]:
    """Opciones obvias escritas antes de la fase A (por el dueño o el verificador)."""
    lista = [{"id": f"L{i:02d}", "name": o.strip()} for i, o in enumerate(opciones, 1) if o.strip()]
    if not lista:
        raise ValueError("La línea base necesita al menos una opción.")
    run.escribir("linea_base.json", {"origen": origen, "opciones": lista})
    run.registrar_decision("linea_base", "linea_base", {"opciones": len(lista)}, origen=origen)
    return lista
