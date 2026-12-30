"""Prueba de claridad (PROPUESTA-SSB131 §5, entrega 4).

Antes de aprobar la ficha de la idea, un **segundo** modelo en la nube, distinto del
entrevistador, lee solo la ficha y dice qué entendió, qué se puede leer de dos maneras y
qué tendría que suponer. Es opcional, cuesta una llamada (dos si hay que repetir el JSON) y
no bloquea nada: la persona corrige la ficha o la deja como está.

El motor descarta las dudas cuya cita no está en la ficha, y sabe si la ficha cambió desde
la prueba.
"""

from __future__ import annotations

import hashlib

from tresia import papeles
from tresia.adaptadores import Adaptador, AdaptadorError
from tresia.calculo import citas, esquemas
from tresia.calculo.limpieza_json import INSTRUCCION_REINTENTO, JSONIrrecuperable, extraer_json
from tresia.motor import preparacion as P
from tresia.motor.ejecucion import _ahora

PAPEL = "clarity-check"
MAX_DUDAS = 5


def texto_de_la_ficha(idea: P.Idea) -> str:
    return P.ficha_en_markdown(idea, P.ficha_desde_borrador(idea), con_original=False)


def huella(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()[:16]


def pedir(idea: P.Idea, modelo: str = "") -> None:
    """Deja pedida la prueba sobre la ficha guardada. ``modelo``: del catálogo; vacío = el recomendado."""
    if idea.estado["fase"] != "conversando":
        raise ValueError("La ficha ya está aprobada: vuelve a la conversación para probar su claridad.")
    ficha = P.ficha_desde_borrador(idea)
    if not ficha["problema"] or not ficha["propuesta"]:
        raise ValueError("La prueba de claridad necesita al menos el problema y la propuesta.")
    with idea.cerrojo:
        idea.estado["claridad_modelo"], idea.estado["claridad_pendiente"] = modelo, True
        idea.guardar()


def anotar_fallo(idea: P.Idea, error: str) -> None:
    with idea.cerrojo:
        idea.estado["claridad"] = {"fecha": _ahora(), "error": error}
        idea.estado["claridad_pendiente"] = False
        idea.guardar()


def _localizada(cita: str, ficha: str) -> bool:
    return bool(citas.localizar(cita, ficha)) or citas.normalizar(cita) in citas.normalizar(ficha)


def probar(idea: P.Idea, adaptador: Adaptador) -> bool:
    """Llama al segundo modelo y guarda el resultado. False si no se pudo (queda anotado por qué)."""
    if adaptador.local:
        anotar_fallo(idea, "La preparación de la idea usa solo modelos en la nube.")
        return False
    ficha = texto_de_la_ficha(idea)
    prompt = papeles.componer_ficha(PAPEL, {
        "request_type": f"{idea.tipo} ({P._TIPO_EN_INGLES[idea.tipo]})", "idea_sheet": ficha})
    n = len(list((idea.carpeta / "prompts").glob("claridad*.md"))) + 1
    idea.escribir(f"prompts/claridad{n}.md", prompt)
    enviar, errores = prompt, []
    for intento in range(1, P.MAX_REINTENTOS + 2):
        try:
            r = adaptador.llamar(enviar)
        except AdaptadorError as e:
            P._registrar_llamada(idea, f"claridad{n}", None, str(e))
            anotar_fallo(idea, f"El modelo no respondió: {e}")
            return False
        P._registrar_llamada(idea, f"claridad{n}", r.segundos)
        idea.escribir(f"respuestas/claridad{n}_intento{intento}.txt", r.texto)
        try:
            datos = extraer_json(r.texto)
            errores = esquemas.errores(papeles.esquema_de(PAPEL), datos)
        except JSONIrrecuperable as e:
            errores = [str(e)]
        if not errores:
            _guardar(idea, datos, ficha)
            return True
        detalle = "\n".join(f"- {e}" for e in errores[:10])
        enviar = (f"{prompt}\n\n---\nYour previous answer:\n{r.texto[:20000]}\n\n---\n{INSTRUCCION_REINTENTO}\n\n"
                  f"Problems found:\n{detalle}\n")
    anotar_fallo(idea, "La respuesta no tenía el formato pedido: " + "; ".join(errores[:3]))
    return False


def _guardar(idea: P.Idea, datos: dict, ficha: str) -> None:
    dudas, descartadas = [], 0
    for d in datos["doubts"]:
        cita = (d.get("quote") or "").strip()
        if cita and not _localizada(cita, ficha):
            descartadas += 1          # discute algo que la ficha no dice
            continue
        dudas.append({"cita": cita, "lecturas": d["readings"], "supondria": (d.get("would_assume") or "").strip(),
                      "propuesta": d["rewrite"].strip()})
    with idea.cerrojo:
        idea.estado["claridad"] = {"fecha": _ahora(), "huella": huella(ficha), "entendido": datos["understanding"].strip(),
                                   "dudas": dudas[:MAX_DUDAS], "descartadas": descartadas}
        idea.estado["claridad_pendiente"] = False
        idea.decidir("prueba_claridad", {"dudas": len(dudas[:MAX_DUDAS])})
        idea.guardar()


def resultado(idea: P.Idea) -> dict | None:
    """El último resultado; ``vigente`` dice si la ficha sigue siendo la que se leyó."""
    c = idea.estado.get("claridad")
    return {**c, "vigente": c.get("huella") == huella(texto_de_la_ficha(idea))} if c else None
