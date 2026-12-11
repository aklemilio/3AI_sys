"""Cartera por regla (SPEC §4.9, lección 16).

1. Las N primeras del ranking.
2. Si en el corte hay empate en las tres claves con la N-ésima, entran todas las empatadas.
3. La mejor de cada etapa de la cadena que falte, y la mejor de cada «tiene que cubrir»
   de la ficha que falte (según lo que etiquetaron los exploradores).
4. Las opciones nuevas que dos cribadores proponen por separado entran como combinaciones
   (la coincidencia la señala el verificador; aquí llega ya emparejada).
5. El resto se archiva con su motivo y puede volver.
6. El dueño puede añadir o quitar; su decisión prevalece y queda marcada.
"""

from __future__ import annotations

import re

from tresia.calculo.agregacion import PRIORITARIOS_POR_DEFECTO, clave_orden


def _clave(texto: str) -> str:
    return " ".join(re.sub(r"[^\w]+", " ", texto.casefold()).split())


def etiquetada(fila: dict, item: str) -> bool:
    """Un explorador etiquetó la opción con ese «tiene que cubrir» (se tolera mayúsculas,
    puntuación y que copie solo parte del texto)."""
    k = _clave(item)
    return any(c and (c == k or c in k or k in c) for c in map(_clave, fila.get("covers", [])))


def comprobacion(verificadas: dict | None, opcion: str, item: str) -> str | None:
    """Lo que dijo el verificador de esa etiqueta: «yes», «partial», «no» o None (sin comprobar)."""
    return (verificadas or {}).get(f"{opcion}|{_clave(item)}")


def clave_comprobacion(opcion: str, item: str) -> str:
    return f"{opcion}|{_clave(item)}"


def cubre(fila: dict, item: str, verificadas: dict | None = None) -> bool:
    """La opción cubre el «tiene que cubrir» si un explorador la etiquetó con él y, cuando
    hay comprobación del verificador (ADDENDUM-prueba3 §1.6), si este lo confirmó («yes»).
    Una etiqueta «parcial», «no» o sin comprobar no cuenta como cobertura."""
    if not etiquetada(fila, item):
        return False
    return verificadas is None or comprobacion(verificadas, fila["id"], item) == "yes"

def _palabras(texto: str) -> set[str]:
    return {p for p in _clave(texto).split() if len(p) > 3}


def _parecidas(a: dict, b: dict) -> bool:
    """Dos opciones nuevas plantean lo mismo: la mitad de las palabras del nombre en común,
    o la mitad de las de la descripción si además se apoyan en las mismas opciones."""
    na, nb = _palabras(a.get("name", "")), _palabras(b.get("name", ""))
    if na and nb and len(na & nb) / min(len(na), len(nb)) >= 0.5:
        return True
    da, db = _palabras(a.get("description", "")), _palabras(b.get("description", ""))
    comun = set(a.get("builds_on") or []) & set(b.get("builds_on") or [])
    return bool(comun) and bool(da and db) and len(da & db) / min(len(da), len(db)) >= 0.5


def combinaciones_de_cribadores(nuevas: list[dict]) -> tuple[list[dict], list[dict]]:
    """Las opciones nuevas de los cribadores (``propuesta_por``: S1, S2…). Entra como
    combinación la que dos cribadores proponen por separado. Devuelve (combinaciones,
    estado de cada opción nueva con ``entra`` y ``motivo``) para que el dueño vea por qué."""
    combinaciones, estado, usadas = [], [], set()
    for i, a in enumerate(nuevas):
        if i in usadas:
            continue
        pareja = next((j for j in range(i + 1, len(nuevas)) if j not in usadas
                       and nuevas[j].get("propuesta_por") != a.get("propuesta_por") and _parecidas(a, nuevas[j])), None)
        if pareja is None:
            continue
        usadas |= {i, pareja}
        cid = f"N{len(combinaciones) + 1}"
        combinaciones.append({"id": cid, "name": a["name"], "stage": a.get("stage", ""),
                              "propuesta_por": [a.get("propuesta_por"), nuevas[pareja].get("propuesta_por")],
                              "description": a.get("description", ""), "builds_on": a.get("builds_on", [])})
    por_indice = {}
    for c in combinaciones:
        for i, o in enumerate(nuevas):
            if i in usadas and o.get("propuesta_por") in c["propuesta_por"] and i not in por_indice and \
                    (o["name"] == c["name"] or _parecidas(o, c)):
                por_indice[i] = c["id"]
    for i, o in enumerate(nuevas):
        if i in por_indice:
            estado.append({**o, "entra": True, "como": por_indice[i],
                           "motivo": "Entra como combinación: otro cribador propuso lo mismo por separado."})
        else:
            estado.append({**o, "entra": False,
                           "motivo": "No entra sola: solo la propuso un cribador y la regla pide que la propongan "
                                     "dos por separado. Puedes añadir una de las opciones en que se apoya."})
    return combinaciones, estado


MOTIVOS = {
    "corte": "Entre las {n} primeras",
    "empate": "Empatada en el corte en las tres claves",
    "etapa": "Mejor opción de la etapa «{etapa}», que faltaba",
    "cobertura": "Mejor opción para «{item}», que la ficha pide cubrir y faltaba",
    "combinacion": "Opción nueva propuesta por separado por dos cribadores",
    "dueno": "Añadida por decisión del dueño",
}


def cartera_por_regla(
    ranking: list[dict],
    n: int,
    etapas: list[str],
    prioritarios: list[str] | None = None,
    combinaciones: list[dict] | None = None,
    anadir_dueno: list[str] | None = None,
    quitar_dueno: list[str] | None = None,
    cobertura: list[str] | None = None,
    verificadas: dict | None = None,
) -> dict:
    """Devuelve ``{"seleccion": [...], "archivo": [...], "cobertura": [...]}``. Cada elemento lleva
    ``id``, ``name``, ``origen`` (corte, empate, etapa, cobertura, combinacion, dueno) y ``motivo``.
    ``cobertura``: cada «tiene que cubrir» con las opciones elegidas que lo cubren (vacío: falta).
    ``verificadas``: lo que confirmó el verificador de cada etiqueta (``clave_comprobacion``);
    con ellas solo cuenta lo confirmado y se ven aparte las parciales y las descartadas."""
    prioritarios = prioritarios or PRIORITARIOS_POR_DEFECTO
    por_id = {f["id"]: f for f in ranking}
    seleccion: list[dict] = []

    def meter(fila, origen, **fmt):
        seleccion.append({"id": fila["id"], "name": fila["name"], "stage": fila.get("stage", ""),
                          "origen": origen, "motivo": MOTIVOS[origen].format(n=n, **fmt)})

    for fila in ranking[:n]:
        meter(fila, "corte")
    if len(ranking) > n and n > 0:
        clave_corte = clave_orden(ranking[n - 1], prioritarios)
        for fila in ranking[n:]:
            if clave_orden(fila, prioritarios) == clave_corte:
                meter(fila, "empate")
            else:
                break

    elegidas = {s["id"] for s in seleccion}
    for etapa in etapas:
        if any(por_id[i].get("stage") == etapa for i in elegidas):
            continue
        mejor = next((f for f in ranking if f.get("stage") == etapa), None)
        if mejor:
            meter(mejor, "etapa", etapa=etapa)
            elegidas.add(mejor["id"])

    for item in cobertura or []:
        if any(cubre(por_id[i], item, verificadas) for i in elegidas if i in por_id):
            continue
        mejor = next((f for f in ranking if cubre(f, item, verificadas)), None)
        if mejor:
            meter(mejor, "cobertura", item=item)
            elegidas.add(mejor["id"])

    for comb in combinaciones or []:
        seleccion.append({"id": comb["id"], "name": comb["name"], "stage": comb.get("stage", ""),
                          "origen": "combinacion", "motivo": MOTIVOS["combinacion"],
                          "propuesta_por": comb.get("propuesta_por", []),
                          **({"description": comb["description"]} if comb.get("description") else {})})

    # Decisiones del dueño: prevalecen sobre la regla y quedan marcadas.
    quitar = set(quitar_dueno or [])
    archivo = []
    if quitar:
        for s in [s for s in seleccion if s["id"] in quitar]:
            seleccion.remove(s)
            archivo.append({**s, "origen": "dueno", "motivo": "Quitada por decisión del dueño"})
    for gid in anadir_dueno or []:
        if gid in por_id and gid not in {s["id"] for s in seleccion}:
            meter(por_id[gid], "dueno")

    dentro = {s["id"] for s in seleccion} | {a["id"] for a in archivo}
    for pos, fila in enumerate(ranking, 1):
        if fila["id"] not in dentro:
            archivo.append({"id": fila["id"], "name": fila["name"], "stage": fila.get("stage", ""),
                            "origen": "regla", "motivo": f"Fuera del corte (puesto {pos}); puede volver"})
    # Se comprueba al final, después de las decisiones del dueño: si quita la única opción
    # que cubría algo, el hueco se ve.
    elegidas_filas = [por_id[s["id"]] for s in seleccion if s["id"] in por_id]
    estado = []
    for item in cobertura or []:
        fila = {"item": item, "por": [f["id"] for f in elegidas_filas if cubre(f, item, verificadas)]}
        if verificadas is not None:
            etiquetadas = [f for f in elegidas_filas if etiquetada(f, item)]
            fila["parcial"] = [f["id"] for f in etiquetadas if comprobacion(verificadas, f["id"], item) == "partial"]
            fila["descartadas"] = [f["id"] for f in etiquetadas if comprobacion(verificadas, f["id"], item) == "no"]
            fila["sin_comprobar"] = [f["id"] for f in etiquetadas if comprobacion(verificadas, f["id"], item) is None]
        estado.append(fila)
    return {"seleccion": seleccion, "archivo": archivo, "cobertura": estado}
