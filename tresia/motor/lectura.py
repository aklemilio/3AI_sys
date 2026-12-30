"""Segunda lectura: otra IA abre las fuentes que el motor no pudo leer o que parecen fallar.

La lee un modelo distinto de los que la citaron y copia la frase que apoya el dato. Si el motor tiene el
texto y encuentra ahí la frase, el dato queda comprobado. Si no, vale menos, porque nadie confirma que la
frase exista, y la etiqueta lo dice. Es opcional: si un modelo falla, sus fuentes quedan sin verificar y el consejo sigue.
"""

from __future__ import annotations

import re

from tresia.calculo.fuentes import normalizar
from tresia.motor import comparar, manual
from tresia.motor import fuentes_web as W
from tresia.motor.ejecucion import Ejecucion

PAPEL = "source-reader"
POR_LOTE, TOPE = 6, 60            # fuentes por llamada y por paso
A_LA_VEZ = 4                      # cada lectura es un programa en el PC de quien lo usa
SIN_LEER = "sin_leer"
_VEREDICTO = {"supports": comparar.SI, "partial": comparar.EN_PARTE, "not-supported": comparar.NO}


def lectores(recursos) -> list[str]:
    """Los modelos que pueden abrir una página concreta y copiar una frase de ella."""
    web = getattr(recursos, "modelos_web", None) or {}
    return [letra for letra, a in web.items() if getattr(a, "lee_paginas", True)]


def _candidatas(run: Ejecucion, referencias: list[dict]) -> list[tuple[str, dict]]:
    hechas, juntas = W.registro(run), {}
    for r in referencias:
        u = W.direccion(r)
        e = W.estado_de(hechas, r)
        if e.get("estado") not in W.REVISABLES:
            continue
        vistos = {d["dato"] for d in hechas[u].get("otra_ia") or []} | {
            d["dato"] for d in e.get("comparacion") or [] if d["resultado"] in (comparar.SI, comparar.EN_PARTE)}
        x = juntas.setdefault(u, {"title": r.get("title", ""), "datos": [], "modelos": set(), "usos": 0})
        x["datos"] += [d for d in comparar.datos_de(r) if d["dato"] not in vistos and d not in x["datos"]]
        x["modelos"] |= set(r.get("modelos") or [])
        x["usos"] += len(r.get("usos") or [])
    return sorted(((u, x) for u, x in juntas.items() if x["datos"]), key=lambda c: -c[1]["usos"])


def _mapa(paso: str) -> str:
    return f"investigacion/lectura/{paso}.json"


def _cerrada(paso: str) -> str:
    return f"investigacion/lectura/{paso}.cerrada.json"


def preparar(run: Ejecucion, paso: str, referencias: list[dict], letras: list[str]) -> dict:
    """Reparte las fuentes entre modelos que no las citaron. Las que citaron todos no se pueden repartir."""
    if run.existe(_mapa(paso)):
        return run.leer(_mapa(paso))
    reparto: dict[str, list] = {x: [] for x in letras}
    for u, x in _candidatas(run, referencias)[:TOPE]:
        if (libres := [x_ for x_ in letras if x_ not in x["modelos"]]):
            reparto[min(libres, key=lambda y: len(reparto[y]))].append((u, x))
    mapa = {}
    for letra, suyas in reparto.items():
        for i in range(0, len(suyas), POR_LOTE):
            ranura = f"L{len(mapa) + 1}"
            mapa[ranura] = {str(n): {"url": u, "datos": x["datos"][:comparar.DATOS_POR_FUENTE]}
                            for n, (u, x) in enumerate(suyas[i:i + POR_LOTE], start=1)}
            entradas = {"sources": [{"source": str(n), "title": x["title"], "url": u,
                                     "claims": [d["dato"] for d in x["datos"][:comparar.DATOS_POR_FUENTE]]}
                                    for n, (u, x) in enumerate(suyas[i:i + POR_LOTE], start=1)]}
            manual.preparar_ficha(run, paso, ranura, PAPEL, entradas, f"investigacion/lectura/{paso}/{ranura}.json", asignado=letra)
            with run.cerrojo:
                run.estado["pendientes"][paso][ranura]["web"] = True
                run.guardar()
    run.escribir(_mapa(paso), mapa)
    return mapa


def _juzgar(datos: list[dict], juicios: list[dict]) -> list[dict]:
    salida = []
    for i, d in enumerate(datos):
        j = next((j for j in juicios if normalizar(str(j.get("claim") or "")) == normalizar(d["dato"])), None)
        if j is None and len(juicios) == len(datos):
            j = juicios[i]
        j = j or {}
        frase = str(j.get("quote") or "").strip()
        r = _VEREDICTO.get(j.get("verdict"), SIN_LEER) if j.get("opened") else SIN_LEER
        if r in (comparar.SI, comparar.EN_PARTE) and len(normalizar(frase)) < comparar.MINIMO_FRASE:
            r = SIN_LEER                          # dijo que sí, pero sin copiar la frase
        salida.append({"dato": d["dato"], **({"general": True} if d.get("general") else {}), "resultado": r,
                       "frase": frase if r in (comparar.SI, comparar.EN_PARTE) else "", "por_que": str(j.get("why") or ""),
                       "leida_en": str(j.get("read_at") or "") if r != SIN_LEER else "",
                       **({"ausencia": True} if j.get("absence") else {})})
    return salida


def _comprobar_frases(run: Ejecucion, e: dict) -> None:
    """Si la frase que copió la otra IA está en el texto que guardó el motor, el dato queda comprobado."""
    if not e.get("texto"):
        return
    crudo = run.leer(e["texto"])
    texto = normalizar(re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", crudo)) + " | " + normalizar(crudo)
    for d in e["otra_ia"]:
        # Que algo no esté en una lista no se demuestra con una frase: se queda como «otra IA».
        if d["resultado"] not in (comparar.SI, comparar.EN_PARTE) or d.get("ausencia") or normalizar(d["frase"]) not in texto:
            continue
        previos = e.get("comparacion") or []
        if any(p["dato"] == d["dato"] and p["resultado"] in (comparar.SI, comparar.EN_PARTE) for p in previos):
            continue
        nuevo = {k: d[k] for k in ("dato", "general", "resultado", "frase", "por_que") if k in d} | {"revisada": True}
        e["abierta"] = e.get("abierta") or (e["estado"] if e["estado"] == W.OTRA else W.LOCALIZADA)
        e["comparacion"] = [p for p in previos if p["dato"] != d["dato"]] + [nuevo]
        e["estado"] = comparar.estado(e["abierta"], e["comparacion"])


def leer(run: Ejecucion, paso: str, referencias: list[dict], recursos) -> None:
    """Pide la segunda lectura de lo que quedó sin leer o con problemas y la guarda. Nunca detiene el consejo."""
    from tresia.motor.llamadas import _anotar_aviso, ejecutar_paso
    letras = lectores(recursos)
    if run.existe(_cerrada(paso)) or not letras or not W.permitido(run):
        return
    mapa = preparar(run, paso, referencias, letras)
    if mapa:
        ejecutar_paso(run, paso, recursos, A_LA_VEZ)
    hechas, faltan = W.registro(run), 0
    for ranura, fuentes in mapa.items():
        ruta = f"investigacion/lectura/{paso}/{ranura}.json"
        if not run.existe(ruta):
            faltan += len(fuentes)
            continue
        juicios = run.leer(ruta).get("checks") or []
        for n, m in fuentes.items():
            if (e := hechas.get(m["url"])):
                previos = e.get("otra_ia") or []
                nuevos = _juzgar(m["datos"], [j for j in juicios if str(j.get("source")) == n])
                e["otra_ia"] = previos + [d for d in nuevos if d["dato"] not in {p["dato"] for p in previos}]
                _comprobar_frases(run, e)
    run.escribir(W.REGISTRO, hechas)
    run.escribir(_cerrada(paso), {"fuentes": sum(len(x) for x in mapa.values()) - faltan})
    if faltan:
        _anotar_aviso(run, f"La segunda lectura no se pudo hacer en {faltan} fuentes: se quedan como estaban y el consejo sigue.")
    with run.cerrojo:                             # es opcional: no queda nada pendiente para el modo manual
        for ranura in list(run.estado["pendientes"].get(paso, {})):
            if not run.existe(f"investigacion/lectura/{paso}/{ranura}.json"):
                run.estado["pendientes"][paso].pop(ranura)
        run.guardar()


def leer_ahora(run: Ejecucion, referencias: list[dict], recursos) -> None:
    """Fuera del flujo (informe ya hecho)."""
    k = 1
    while run.existe(_cerrada(f"leer_fuentes_anexo_{k}")):
        k += 1
    leer(run, f"leer_fuentes_anexo_{k}", referencias, recursos)
