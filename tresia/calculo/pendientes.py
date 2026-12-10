"""Sección «Pendiente del dueño» del entregable (ADDENDUM-prueba2 §2, «Preguntas y decisiones»).

En la prueba 2 el constructor borró esa sección para ahorrar palabras y las seis
preguntas abiertas no llegaron al dueño. Ahora la escribe el motor, al final del
entregable, con las preguntas que siguen abiertas; el constructor solo puede
proponer preguntas nuevas o resolver las existentes diciendo cómo. La sección no
cuenta en los límites de palabras.
"""

from __future__ import annotations

import re

TITULO = "Pendiente del dueño"
_ENCABEZADO = re.compile(r"^(#{1,6})[ \t]+\**[ \t]*Pendiente del due(?:ñ|n)o\b.*$", re.MULTILINE | re.IGNORECASE)
_CUALQUIER_ENCABEZADO = re.compile(r"^(#{1,6})[ \t]+\S", re.MULTILINE)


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


def poner(texto: str, preguntas: list[str]) -> str:
    """El entregable con la sección escrita por el motor al final (sustituye la que hubiera)."""
    lineas = [f"- {p}" for p in preguntas] or ["Ninguna pregunta abierta."]
    return quitar(texto).rstrip() + f"\n\n## {TITULO}\n\n" + "\n".join(lineas) + "\n"
