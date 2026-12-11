"""Consolidación de las miradas expertas (ADDENDUM-prueba3 §2). Determinista.

Cada mirada (una «cara» de la ficha) la revisan varios modelos por separado. El
verificador agrupa sus hallazgos («plantean lo mismo») y marca las contradicciones;
aquí se aplica la regla:

- 2 o más revisores plantean lo mismo, sin bloqueo ni contradicción → se aplica por regla;
- un solo revisor → decide el dueño;
- se contradicen → decide el dueño;
- un bloqueo de cualquiera → siempre al dueño.
"""

from __future__ import annotations

ORDEN_GRAVEDAD = {"blocker": 0, "major": 1, "minor": 2}
GRAVEDAD_COMUN = {"blocker": "critical", "major": "high", "minor": "low"}
GRAVEDAD_LEGIBLE = {"blocker": "bloqueo", "major": "importante", "minor": "menor"}
MINIMO_COINCIDENCIA = 2


def hallazgos(revisiones: dict[str, dict]) -> dict[str, dict]:
    """``{ranura: salida}`` -> ``{«R1-F2»: hallazgo con su revisor}``. Los ID repetidos
    dentro de una revisión se numeran de nuevo."""
    salida = {}
    for ranura, datos in revisiones.items():
        vistos = set()
        for i, h in enumerate(datos.get("findings", []), 1):
            propio = h.get("id") or f"F{i}"
            if propio in vistos:
                propio = f"F{i}x"
            vistos.add(propio)
            salida[f"{ranura}-{propio}"] = {**h, "id": f"{ranura}-{propio}", "revisor": ranura}
    return salida


def reparar_grupos(grupos: list[dict], ids: list[str]) -> tuple[list[dict], list[str]]:
    """Cada hallazgo en un solo grupo: se quitan los desconocidos y los repetidos, y los
    que faltan forman un grupo propio. Devuelve (grupos, avisos)."""
    validos, vistos, avisos, salida = set(ids), set(), [], []
    for g in grupos:
        miembros = []
        for m in g.get("members", []):
            if m not in validos:
                avisos.append(f"Se quitó la referencia desconocida {m}.")
            elif m in vistos:
                avisos.append(f"{m} estaba en más de un grupo; se deja en el primero.")
            else:
                vistos.add(m)
                miembros.append(m)
        if miembros:
            salida.append({**g, "members": miembros})
    for m in ids:
        if m not in vistos:
            avisos.append(f"{m} no estaba en ningún grupo; queda solo.")
            salida.append({"members": [m]})
    return salida, avisos


def consolidar(indice: int, cara: str, revisiones: dict[str, dict], agrupacion: dict) -> dict:
    """Aplica la regla a una mirada. Devuelve ``{"cara", "elementos", "avisos", "revisiones"}``;
    cada elemento lleva ``id`` (M<k>-<n>), ``resultado`` («por_regla» o «dueno») y ``motivo``."""
    todos = hallazgos(revisiones)
    grupos, avisos = reparar_grupos(agrupacion.get("groups", []), list(todos))
    grupo_de = {m: n for n, g in enumerate(grupos, 1) for m in g["members"]}
    choques: dict[int, set[int]] = {}
    for c in agrupacion.get("contradictions", []):
        ns = {grupo_de[m] for m in c.get("members", []) if m in grupo_de}
        for n in ns:
            choques.setdefault(n, set()).update(ns - {n})

    elementos = []
    for n, g in enumerate(grupos, 1):
        miembros = sorted((todos[m] for m in g["members"]),
                          key=lambda h: ORDEN_GRAVEDAD.get(h.get("severity"), 3))
        principal = miembros[0]
        revisores = sorted({h["revisor"] for h in miembros})
        gravedad = principal.get("severity", "minor")
        contra = sorted(f"M{indice}-{x}" for x in choques.get(n, ()))
        if gravedad == "blocker":
            resultado, motivo = "dueno", "Un revisor lo marca como bloqueo: decide el dueño."
        elif contra:
            resultado, motivo = "dueno", f"Se contradice con {', '.join(contra)}: decide el dueño."
        elif len(revisores) >= MINIMO_COINCIDENCIA:
            resultado, motivo = "por_regla", f"Lo plantean {len(revisores)} revisores: se aplica por regla."
        else:
            resultado, motivo = "dueno", "Solo lo plantea un revisor: decide el dueño."
        elementos.append({
            "id": f"M{indice}-{n}", "face": cara, "kind": "expert", "members": [h["id"] for h in miembros],
            "revisores": revisores, "votos": len(revisores), "gravedad": gravedad,
            "severity": GRAVEDAD_COMUN.get(gravedad, "low"),
            "name": (g.get("summary") or principal["change"])[:80],
            "passage": principal.get("passage") or "", "problem": principal["problem"], "fix": principal["change"],
            "otros_cambios": [h["change"] for h in miembros[1:] if h["change"] != principal["change"]],
            "contradice": contra, "resultado": resultado, "motivo": motivo,
        })
    elementos.sort(key=lambda e: (e["resultado"] != "dueno", ORDEN_GRAVEDAD.get(e["gravedad"], 3), -e["votos"]))
    return {"indice": indice, "cara": cara, "elementos": elementos, "avisos": avisos,
            "revisiones": {r: {k: v for k, v in d.items() if k != "findings"} for r, d in revisiones.items()}}
