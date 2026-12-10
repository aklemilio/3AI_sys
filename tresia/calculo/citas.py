"""Citas literales de las afirmaciones (ADDENDUM-prueba2 §2, «Afirmaciones y trazabilidad»).

El verificador copia la frase del texto en la que se hace cada afirmación («quote»).
El motor comprueba que la cita esté de verdad en el texto y guarda dónde: una
paráfrasis no permite rastrear nada.

La comparación tolera lo que no cambia el contenido: mayúsculas, espacios y saltos
de línea, marcas de Markdown (``*``, ``_``, ``#``, ``>``, ``|``, viñetas), comillas y
guiones tipográficos. No tolera palabras cambiadas, añadidas, quitadas ni puntos
suspensivos.
"""

from __future__ import annotations

import re
import unicodedata

MIN_CARACTERES = 12      # una cita más corta no localiza nada
_EQUIVALENTES = {"“": '"', "”": '"', "„": '"', "«": '"', "»": '"', "‘": "'", "’": "'", "‚": "'",
                 "–": "-", "—": "-", "‑": "-", "−": "-", " ": " ", "…": "..."}
_MARCAS = set("*_`#>|")
_VINETA = re.compile(r"^[ \t]*(?:[-+*]|\d+[.)])[ \t]+", re.MULTILINE)


def _normalizar_con_mapa(texto: str) -> tuple[str, list[int]]:
    """Texto normalizado y, para cada carácter suyo, su posición en el original."""
    texto = _VINETA.sub(lambda m: " " * len(m.group(0)), texto)   # mismas posiciones, sin viñetas
    salida, mapa = [], []
    espacio = True
    for i, ch in enumerate(texto):
        for c in unicodedata.normalize("NFKC", _EQUIVALENTES.get(ch, ch)).lower():
            if c in _MARCAS or c.isspace():
                if not espacio:
                    salida.append(" ")
                    mapa.append(i)
                    espacio = True
                continue
            salida.append(c)
            mapa.append(i)
            espacio = False
    if salida and salida[-1] == " ":
        salida.pop()
        mapa.pop()
    return "".join(salida), mapa


def normalizar(texto: str) -> str:
    return _normalizar_con_mapa(texto)[0]


def localizar(cita: str, texto: str) -> tuple[int, int] | None:
    """(inicio, fin) de la cita en ``texto`` original, o None si no está literalmente."""
    aguja = normalizar(cita or "").strip(" .;:,")
    if len(aguja) < MIN_CARACTERES:
        return None
    pajar, mapa = _normalizar_con_mapa(texto)
    pos = pajar.find(aguja)
    if pos < 0:
        return None
    return mapa[pos], mapa[pos + len(aguja) - 1] + 1


def citas_ausentes(afirmaciones: list[dict], texto: str) -> list[str]:
    """Problemas de cita, en inglés para el reintento del modelo."""
    problemas = []
    for i, c in enumerate(afirmaciones, 1):
        cita = (c.get("quote") or "").strip()
        if not cita:
            problemas.append(f"Claim {i} has no quote: copy the sentence of the text where it is made.")
        elif localizar(cita, texto) is None:
            problemas.append(f"Claim {i}: the quote is not in the text word for word: «{cita[:160]}». "
                             "Copy it exactly, with no paraphrase and no ellipsis.")
    return problemas


def anotar(afirmaciones: list[dict], texto: str) -> int:
    """Añade a cada afirmación ``engine_quote`` = {"located", "start", "end"}. Devuelve
    cuántas citas no se localizaron."""
    faltan = 0
    for c in afirmaciones:
        tramo = localizar(c.get("quote") or "", texto)
        if tramo is None:
            c["engine_quote"] = {"located": False}
            faltan += 1
        else:
            c["engine_quote"] = {"located": True, "start": tramo[0], "end": tramo[1]}
    return faltan
