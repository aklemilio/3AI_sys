"""Reglas de contenido de las salidas que el esquema JSON no puede expresar.

Se comprueban al recibir una respuesta y, si fallan, piden un reintento (en inglés).
Los esquemas siguen aceptando las salidas antiguas; estas reglas valen para las nuevas.

«Nada sale sin propuesta» (decisión del dueño, 11 dic 2026): un veredicto negativo
trae el camino para llegar a «listo», un hallazgo sin resolver trae la corrección que
falta, y el atacante revisa primero la eficacia frente al objetivo (ADDENDUM-prueba3 §1.4).
"""

from __future__ import annotations

EJES = ("effectiveness", "compliance")


def _camino(datos: dict) -> list[str]:
    if datos.get("verdict") in (None, "ready"):
        return []
    camino = [p for p in datos.get("path_to_ready") or [] if isinstance(p, str) and p.strip()]
    if camino:
        return []
    return [f'The verdict is "{datos["verdict"]}" but "path_to_ready" is empty: list, in order, the concrete steps '
            "that would make the version ready. A negative verdict without a way forward is not accepted."]


def atacante(datos: dict) -> list[str]:
    problemas = []
    revision = datos.get("effectiveness_review")
    hallazgos = datos.get("findings") or []
    if not isinstance(revision, dict) or not revision.get("result_needed"):
        problemas.append('"effectiveness_review" is missing: first say what result the objective needs and whether '
                         "each part of the version feeds it, then list the findings.")
    sin_eje = [h.get("id", "?") for h in hallazgos if h.get("axis") not in EJES]
    if sin_eje:
        problemas.append(f'Findings {", ".join(sin_eje[:8])} have no "axis": use "effectiveness" or "compliance".')
    if isinstance(revision, dict):
        flojas = [p.get("part", "?") for p in revision.get("parts") or [] if p.get("feeds_result") in ("no", "partly")]
        decide = revision.get("can_decide_at_exit")
        eficacia = [h for h in hallazgos if h.get("axis") == "effectiveness"]
        if (flojas or decide in ("no", "partly")) and not eficacia:
            motivo = (f'parts {", ".join(flojas[:5])} do not fully feed the result' if flojas
                      else f'"can_decide_at_exit" is "{decide}"')
            problemas.append(f"Your effectiveness review says {motivo}, but there is no effectiveness finding: "
                             "add one with its fix for each.")
    criticos_sin_salida = [h.get("id", "?") for h in hallazgos
                           if h.get("severity") == "critical" and not (h.get("alternative") or "").strip()]
    if criticos_sin_salida:
        problemas.append(f'Critical findings {", ".join(criticos_sin_salida[:5])} have no "alternative": give another '
                         "way out in case the owner rejects the fix.")
    return problemas + _camino(datos)


def evaluador(datos: dict) -> list[str]:
    sin_correccion = [f.get("id", "?") for f in datos.get("finding_status") or []
                      if f.get("status") in ("partial", "not_resolved") and not (f.get("next_fix") or "").strip()]
    problemas = []
    if sin_correccion:
        problemas.append(f'Findings {", ".join(sin_correccion[:8])} are not resolved but have no "next_fix": give the '
                         "concrete change still needed for each.")
    return problemas + _camino(datos)


MAX_ETAPAS = 7
MAX_RESTRICCIONES = 8


def propuesta_de_ficha(datos: dict) -> list[str]:
    """ADDENDUM-prueba3 §3: etapas de uso real (4–7) y solo restricciones duras."""
    problemas = []
    if len(datos.get("chain_stages") or []) > MAX_ETAPAS:
        problemas.append(f'"chain_stages" has {len(datos["chain_stages"])} items: give four to seven phases of the '
                         "real use of the deliverable, not one per section of the object.")
    if len(datos.get("constraints") or []) > MAX_RESTRICCIONES:
        problemas.append(f'"constraints" has {len(datos["constraints"])} items: keep only hard limits (law, money, '
                         'equipment, data, deadlines) and move good practices and preferences to "owner_principles".')
    return problemas


def problemas_de_contrato(papel: str | None, tarea: str | None, datos) -> list[str]:
    if not isinstance(datos, dict):
        return []
    if papel == "attacker":
        return atacante(datos)
    if papel == "cross-verdict":
        return evaluador(datos)
    if papel == "verifier" and tarea == "framing":
        return propuesta_de_ficha(datos)
    return []
