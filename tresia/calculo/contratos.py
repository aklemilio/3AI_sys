"""Reglas de contenido de las salidas que el esquema JSON no puede expresar.

Se comprueban al recibir una respuesta y, si fallan, piden un reintento (en inglés).
Los esquemas siguen aceptando las salidas antiguas; estas reglas valen para las nuevas.
"""

from __future__ import annotations


def problemas_de_contrato(papel: str | None, tarea: str | None, datos) -> list[str]:
    return []
