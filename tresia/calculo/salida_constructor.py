"""Validación del entregable del constructor antes de aceptarlo (ADDENDUM-prueba3 §1.1).

En la prueba 3, la última pasada llegó con el envoltorio de una llamada de herramienta
(``<invoke name="Write">``) y ~1.200 líneas de llamadas repetidas: 84 KB frente a 16 KB.
Nunca se adopta un texto así tal cual:

1. ``limpiar``: si el texto trae llamadas de herramienta y una de ellas escribe el
   documento (``Write`` con ``content``), se queda solo ese contenido. Si no, se quitan
   los bloques de llamadas.
2. ``problemas``: lo que sigue mal después de limpiar (marcas de llamadas, el título
   principal repetido, una línea repetida decenas de veces, un tamaño desproporcionado
   frente a la versión anterior). Con problemas, el motor pide un reintento y después
   pasa al modo manual.
"""

from __future__ import annotations

import html
import re
from collections import Counter

# Marcas de llamadas de herramienta que algunos modelos escriben como texto.
_MARCA = re.compile(r"</?(?:antml:)?(?:invoke|parameter|function_calls|function_results|tool_use|tool_result)\b",
                    re.IGNORECASE)
_LLAMADA = re.compile(r"<(?:antml:)?invoke\b[^>]*>.*?</(?:antml:)?invoke>", re.IGNORECASE | re.DOTALL)
_ESCRITURA = re.compile(
    r"<(?:antml:)?invoke\s+name=\"(?:Write|write|create_file|write_file)\"[^>]*>.*?"
    r"<(?:antml:)?parameter\s+name=\"(?:content|file_text|text)\"[^>]*>(.*?)</(?:antml:)?parameter>",
    re.IGNORECASE | re.DOTALL)
_ENVOLTORIO = re.compile(r"</?(?:antml:)?function_calls>|</?(?:antml:)?function_results>", re.IGNORECASE)
_TITULO = re.compile(r"^\s{0,3}#\s+(.*\S)\s*$", re.MULTILINE)

MAX_CRECIMIENTO = 2.0        # el doble de la versión anterior ya no es una corrección
MIN_CARACTERES_COMPARAR = 3000
MAX_REPETICIONES_LINEA = 15  # una misma línea larga repetida tantas veces es un bucle
MIN_LARGO_LINEA_REPETIDA = 25


def tiene_llamadas(texto: str) -> bool:
    return bool(_MARCA.search(texto or ""))


def sin_llamadas(texto: str) -> str:
    """El texto sin los bloques de llamadas de herramienta (para buscar el JSON fuera de ellos)."""
    if not tiene_llamadas(texto):
        return texto
    return _ENVOLTORIO.sub("", _LLAMADA.sub("", texto))


def limpiar(texto: str) -> tuple[str, list[str]]:
    """Devuelve (texto limpio, avisos en español). Sin llamadas, el texto no cambia."""
    if not tiene_llamadas(texto):
        return texto, []
    escrituras = [m.group(1) for m in _ESCRITURA.finditer(texto)]
    if escrituras:
        # El último borrador escrito es el más reciente; se toma tal cual (sin entidades HTML).
        limpio = html.unescape(escrituras[-1]).strip()
        return limpio, [f"El constructor envolvió el entregable en una llamada de herramienta y añadió "
                        f"{len(_LLAMADA.findall(texto))} llamadas; se tomó solo el documento escrito."]
    limpio = _ENVOLTORIO.sub("", _LLAMADA.sub("", texto))
    limpio = re.sub(r"\n{3,}", "\n\n", limpio).strip()
    return limpio, ["El constructor añadió llamadas de herramienta al entregable; se quitaron."]


def problemas(texto: str, anterior: str | None = None, marcas_permitidas: list[str] | None = None) -> list[str]:
    """Problemas del entregable, en inglés (van al reintento del modelo).
    ``marcas_permitidas``: títulos de nivel 1 que el motor pide (p. ej. «# Annex»)."""
    salida = []
    if tiene_llamadas(texto):
        salida.append("The deliverable contains tool-call markup (<invoke>, <parameter>…). Do not call tools or "
                      "write files: answer with the document itself as plain Markdown.")
    permitidos = {re.sub(r"^#+\s*", "", m).strip().lower() for m in (marcas_permitidas or [])}
    titulos = [t.strip() for t in _TITULO.findall(texto)]
    principales = [t for t in titulos if t.strip("* ").lower() not in permitidos]
    # En texto plano (sin «#») el título principal es la primera línea.
    primera = next((l.strip() for l in texto.splitlines() if l.strip()), "")
    if primera and not primera.startswith("#") and len(primera) >= 10:
        principales += [l.strip() for l in texto.splitlines() if l.strip() == primera]
    cuenta = Counter(principales)
    if repetidos := [t for t, n in cuenta.items() if n > 1]:
        salida.append(f"The main title «{repetidos[0]}» appears {cuenta[repetidos[0]]} times: "
                      "the document is duplicated. Send it once.")
    lineas = Counter(l.strip() for l in texto.splitlines() if len(l.strip()) >= MIN_LARGO_LINEA_REPETIDA)
    if lineas and (comun := lineas.most_common(1)[0])[1] > MAX_REPETICIONES_LINEA:
        salida.append(f"One line is repeated {comun[1]} times («{comun[0][:80]}»): remove the loop and send the "
                      "document once.")
    if anterior and len(anterior) >= MIN_CARACTERES_COMPARAR and len(texto) > MAX_CRECIMIENTO * len(anterior):
        salida.append(f"The deliverable is {len(texto) / len(anterior):.1f} times the size of the previous version "
                      f"({len(texto)} vs {len(anterior)} characters). A correction applies minimal edits: send only "
                      "the corrected document, without drafts, logs or commands.")
    return salida
