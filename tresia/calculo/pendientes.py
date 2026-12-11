"""Sección «Pendiente del dueño» del entregable (ADDENDUM-prueba2 §2, «Preguntas y decisiones»).

En la prueba 2 el constructor borró esa sección para ahorrar palabras y las seis
preguntas abiertas no llegaron al dueño. Ahora la escribe el motor, al final del
entregable, con las preguntas que siguen abiertas; el constructor solo puede
proponer preguntas nuevas o resolver las existentes diciendo cómo. La sección no
cuenta en los límites de palabras.

ADDENDUM-prueba3 §3: el título va en el idioma del entregable, y cualquier sección
con ese título en cualquiera de los idiomas conocidos se considera del motor (si el
constructor escribe una, se sustituye).
"""

from __future__ import annotations

import re

TITULO = "Pendiente del dueño"
TITULOS = {
    "es": "Pendiente del dueño",
    "en": "Pending owner decisions",
    "fr": "En attente du propriétaire",
    "pt": "Pendente do proprietário",
    "it": "In attesa del proprietario",
    "de": "Offen für den Eigentümer",
}
_PALABRAS_FRECUENTES = {
    "es": "el la los las de del que y en un una para por con se es no su al lo como más",
    "en": "the of and to in is that for it on with as are be this by or from an not",
    "fr": "le la les des de du et en un une pour que qui est dans sur par pas au avec",
    "pt": "o a os as de do da dos das e em um uma para que com não por se ao mais",
    "it": "il lo la gli le di del della e in un una per che con non si al è sono",
    "de": "der die das und zu den nicht mit von ist des sich auf für im dem ein eine",
}
_FRECUENTES = {k: set(v.split()) for k, v in _PALABRAS_FRECUENTES.items()}
_TITULOS_RE = "|".join([r"Pendiente del due(?:ñ|n)o", r"Pending (?:owner|for the owner)\w*(?: decisions?)?",
                        r"Open (?:questions|items) for the owner", *map(re.escape, list(TITULOS.values())[2:])])
_ENCABEZADO = re.compile(rf"^(#{{1,6}})[ \t]+\**[ \t]*(?:{_TITULOS_RE})\b.*$", re.MULTILINE | re.IGNORECASE)
_CUALQUIER_ENCABEZADO = re.compile(r"^(#{1,6})[ \t]+\S", re.MULTILINE)


def idioma(texto: str) -> str:
    """El idioma del texto por sus palabras más frecuentes (español si no está claro)."""
    palabras = re.findall(r"\w+", (texto or "").casefold())[:3000]
    if not palabras:
        return "es"
    cuentas = {k: sum(p in f for p in palabras) for k, f in _FRECUENTES.items()}
    mejor = max(cuentas, key=cuentas.get)
    return mejor if cuentas[mejor] > cuentas["es"] else "es"


def titulo(texto: str) -> str:
    return TITULOS[idioma(quitar(texto))]


def quitar(texto: str) -> str:
    """El texto sin la sección «Pendiente del dueño» (y sin sus subsecciones)."""
    while m := _ENCABEZADO.search(texto):
        nivel = len(m.group(1))
        fin = len(texto)
        for s in _CUALQUIER_ENCABEZADO.finditer(texto, m.end()):
            if len(s.group(1)) <= nivel:
                fin = s.start()
                break
        texto = texto[: m.start()].rstrip() + ("\n\n" + texto[fin:].lstrip() if fin < len(texto) else "\n")
    return texto


SIN_PREGUNTAS = {"es": "Ninguna pregunta abierta.", "en": "No open questions.", "fr": "Aucune question ouverte.",
                 "pt": "Nenhuma pergunta em aberto.", "it": "Nessuna domanda aperta.", "de": "Keine offenen Fragen."}


def poner(texto: str, preguntas: list[str]) -> str:
    """El entregable con la sección escrita por el motor al final (sustituye la que hubiera)."""
    cuerpo = quitar(texto)
    lengua = idioma(cuerpo)
    lineas = [f"- {p}" for p in preguntas] or [SIN_PREGUNTAS[lengua]]
    return cuerpo.rstrip() + f"\n\n## {TITULOS[lengua]}\n\n" + "\n".join(lineas) + "\n"


# --- preguntas repetidas -----------------------------------------------------------------------
def _palabras(texto: str) -> set[str]:
    return {p for p in re.findall(r"\w+", (texto or "").casefold()) if len(p) > 3}


def parecidas(a: str, b: str, umbral: float = 0.6) -> bool:
    """Dos preguntas plantean lo mismo: comparten al menos el 60 % de las palabras con
    contenido de la más corta (la prueba 3 repitió la misma pregunta con otra redacción)."""
    pa, pb = _palabras(a), _palabras(b)
    if not pa or not pb:
        return (a or "").strip().casefold() == (b or "").strip().casefold()
    return len(pa & pb) / min(len(pa), len(pb)) >= umbral
