"""Depuración de las afirmaciones que extrae el verificador (ADDENDUM-prueba3 §3).

En la prueba 3 salieron 79 afirmaciones, casi todas posturas (⚖️) que repetían frases
del texto con solidez «débil», y una referencia interna («Annex C») se trató como
fuente inaccesible. Aquí, antes de registrar fuentes:

- Una «fuente» sin URL web que apunta a otra parte del documento (anexo, sección,
  tabla…) es una referencia interna: pasa a razonamiento y no se comprueba en la red.
- Las posturas no llevan solidez (son valores declarados, no hechos) y las que dicen
  lo mismo se agrupan en una sola, con cuántas veces aparece.
"""

from __future__ import annotations

import re

_REFERENCIA_INTERNA = re.compile(
    r"^\s*(?:see\s+|ver\s+|véase\s+|cf\.\s*)?(?:the\s+|el\s+|la\s+)?"
    r"(annex|anexo|appendix|apéndice|apendice|section|sección|seccion|table|tabla|figure|figura|"
    r"chapter|capítulo|capitulo|part|parte|page|página|pagina|paragraph|párrafo|§)\b", re.IGNORECASE)


def es_referencia_interna(url: str) -> bool:
    """Una «URL» que no es web y nombra otra parte del documento («Annex C», «#tabla-2»)."""
    url = (url or "").strip()
    if not url or re.match(r"^https?://", url, re.IGNORECASE):
        return False
    return url.startswith("#") or bool(_REFERENCIA_INTERNA.match(url))


def _palabras(texto: str) -> set[str]:
    return {p for p in re.findall(r"\w+", (texto or "").casefold()) if len(p) > 3}


def _misma_postura(a: dict, b: dict) -> bool:
    pa, pb = _palabras(a.get("text", "")), _palabras(b.get("text", ""))
    if not pa or not pb:
        return (a.get("text") or "").strip().casefold() == (b.get("text") or "").strip().casefold()
    return len(pa & pb) / min(len(pa), len(pb)) >= 0.6


def depurar(datos: dict) -> dict:
    """Corrige ``datos["claims"]`` en su sitio y devuelve un resumen de lo cambiado."""
    claims = datos.get("claims") or []
    internas = 0
    for c in claims:
        if c.get("type") == "source" and es_referencia_interna(str(c.get("url") or "")):
            ref = str(c.pop("url")).strip()
            c.pop("fragment", None)
            c["type"] = "reasoning"
            c["premises"] = list(c.get("premises") or []) + [f"Internal reference: {ref}"]
            c["note"] = ((c.get("note") or "") + " Internal reference to another part of the document, "
                         "not a source.").strip()
            internas += 1
    salida, posturas = [], []
    for c in claims:
        if c.get("type") != "position":
            salida.append(c)
            continue
        c.pop("strength", None)            # una postura no tiene solidez
        igual = next((p for p in posturas if _misma_postura(p, c)), None)
        if igual is None:            # se queda en su sitio: el orden lo usan las marcas del texto
            c["repeats"] = 1
            posturas.append(c)
            salida.append(c)
        else:
            igual["repeats"] += 1
    datos["claims"] = salida
    datos["engine_cleanup"] = {"internal_references": internas,
                               "positions_merged": sum(p["repeats"] - 1 for p in posturas)}
    return datos["engine_cleanup"]
