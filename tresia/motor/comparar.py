"""¿Dice la fuente lo que se le atribuye? (PROPUESTA-SSB135, entrega 2).

El motor busca en el texto descargado los pasajes más cercanos a cada dato y el verificador dice si
lo apoyan, en parte o no, copiando la frase. **Nada sale «comprobado» sin una frase que el motor
encuentre, literal, en los pasajes enviados.** Los pasajes son texto de internet: datos, no órdenes.
"""

from __future__ import annotations

import math
import re
from collections import Counter

from tresia.calculo.fuentes import normalizar
from tresia.motor import fuentes_web as W
from tresia.motor import manual
from tresia.motor.ejecucion import Ejecucion

TOPE = 400                       # fuentes por paso: en la práctica, todas; solo evita un caso desbocado
TOPE_MANUAL = 24                 # sin modelos hay que pegar cada lote a mano: solo las más usadas
POR_LOTE = 4                     # fuentes por llamada (contexto de 8192 del verificador)
DATOS_POR_FUENTE = 3
TROZO, PASO_TROZO = 700, 500
MAX_PASAJES = 2400               # caracteres por fuente
MINIMO_FRASE = 20
MAX_FRASE = 400                  # lo que se muestra; la frase entera queda en el registro
SI, EN_PARTE, NO, SIN = "si", "en_parte", "no", "sin_comparar"
_VEREDICTO = {"supports": SI, "partial": EN_PARTE, "not-supported": NO}


# --- qué dato sostiene cada fuente ----------------------------------------------------------------
def usos(union: dict) -> dict[str, list[str]]:
    salida: dict[str, list[str]] = {}
    for lista in ("hipotesis", "tratamientos", "ensayos"):
        for x in union[lista]:
            for k in x["refs"]:
                salida.setdefault(k, []).append(x["nombre"])
    return salida


def datos_de(r: dict) -> list[dict]:
    """Datos concretos de una referencia; si el modelo no los anotó, las afirmaciones que la citan (``general``)."""
    datos = list(r.get("datos") or [])
    if not datos and str(r.get("claim") or "").strip():
        datos = [W.dato(r)]
    datos.sort(key=lambda d: not d.get("cita"))
    return datos or [{"dato": u, "cita": "", "general": True} for u in r.get("usos") or []]


# --- pasajes --------------------------------------------------------------------------------------
def _claves(texto: str) -> set[str]:
    return set(re.findall(r"\d+(?:[.,]\d+)*|[^\W\d]{4,}", normalizar(texto)))


def pasajes(texto: str, datos: list[dict]) -> list[str]:
    """Los trozos del texto donde está cada cita o, si no está, los que más se parecen al dato."""
    texto = re.sub(r"\s+", " ", re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", texto)).strip()
    if len(texto) <= MAX_PASAJES:
        return [texto] if texto else []
    trozos = [texto[i:i + TROZO] for i in range(0, max(1, len(texto) - TROZO + PASO_TROZO), PASO_TROZO)]
    planos = [normalizar(t) for t in trozos]
    palabras = [_claves(t) for t in trozos]
    veces = Counter(p for ps in palabras for p in ps)
    elegidos: list[int] = []
    por_dato = []
    for d in datos:
        cita = normalizar(d.get("cita") or "")
        literal = next((i for i, p in enumerate(planos) if len(cita) >= MINIMO_FRASE and cita[:120] in p), None)
        buscadas = _claves(f"{d['dato']} {d.get('cita') or ''} {d.get('articulo') or ''}")
        puntos = [sum(math.log(1 + len(trozos) / veces[p]) * (2 if p[0].isdigit() else 1) for p in buscadas & ps) for ps in palabras]
        orden = [i for i in sorted(range(len(trozos)), key=lambda i: -puntos[i]) if puntos[i] > 0][:3]
        por_dato.append([literal, literal + 1, *orden] if literal is not None else orden)
    maximo = MAX_PASAJES // TROZO
    for vuelta in range(5):                       # por turnos: ningún dato se queda sin su mejor pasaje
        for orden in por_dato:
            if vuelta < len(orden) and orden[vuelta] < len(trozos) and orden[vuelta] not in elegidos and len(elegidos) < maximo:
                elegidos.append(orden[vuelta])
    salida, previo = [], None
    for i in sorted(elegidos):                    # los trozos seguidos se unen, sin repetir lo que comparten
        if previo is not None and i == previo + 1:
            salida[-1] += trozos[i][TROZO - PASO_TROZO:]
        else:
            salida.append(trozos[i])
        previo = i
    return salida


# --- el paso del verificador ----------------------------------------------------------------------
def _mapa(paso: str) -> str:
    return f"investigacion/comparar/{paso}.json"


def comparadas(run: Ejecucion) -> int:
    return sum(e.get("veces", 1) for e in W.registro(run).values() if "comparacion" in e)


def _candidatas(run: Ejecucion, referencias: list[dict]) -> list[tuple[str, dict]]:
    """Fuentes con texto y sin comparar, las más usadas primero. Las que tienen PMID se comparan con su resumen."""
    hechas, juntas = W.registro(run), {}
    for r in referencias:
        u = W.direccion(r)
        e = hechas.get(u, {})
        if r.get("pmid") or not e.get("texto") or e["estado"] not in (*W.LEIDAS, W.OTRA):
            continue
        # La misma página puede sostener otro dato: se compara solo lo que falte. Las conclusiones generales, una vez.
        vistos = {d["dato"] for d in e.get("comparacion") or []}
        faltan = [d for d in datos_de(r) if d["dato"] not in vistos and not (d.get("general") and "comparacion" in e)]
        x = juntas.setdefault(u, {"title": r.get("title", ""), "datos": [], "usos": 0})
        x["usos"] += len(r.get("usos") or [])
        x["datos"] += [d for d in faltan if d not in x["datos"]]
    con = [(u, x) for u, x in juntas.items() if x["datos"]]
    return sorted(con, key=lambda c: (bool(c[1]["datos"][0].get("general")), -c[1]["usos"]))


def preparar(run: Ejecucion, paso: str, referencias: list[dict], tope: int = TOPE) -> bool:
    """Deja listas las fichas. ``False`` si no hay nada que comparar."""
    if run.existe(_mapa(paso)):
        return bool(run.leer(_mapa(paso)))
    mapa, hechas = {}, W.registro(run)
    for u, x in _candidatas(run, referencias):
        if len(mapa) >= tope:
            break
        # Una fuente con muchos datos va en varias partes: los pasajes se buscan para pocos datos a la vez.
        for i in range(0, len(x["datos"]), DATOS_POR_FUENTE):
            datos = x["datos"][i:i + DATOS_POR_FUENTE]
            if (trozos := pasajes(run.leer(hechas[u]["texto"]), datos)):
                mapa[str(len(mapa) + 1)] = {"url": u, "titulo": x["title"], "datos": datos, "pasajes": trozos}
    lotes = list(mapa.items())
    for i in range(0, len(lotes), POR_LOTE):
        entradas = {"sources": [{"source": n, "title": m["titulo"], "passages": m["pasajes"], "claims": [d["dato"] for d in m["datos"]]}
                                for n, m in lotes[i:i + POR_LOTE]]}
        ranura = f"F{i // POR_LOTE + 1}"
        manual.preparar_ficha(run, paso, ranura, "verifier", entradas, f"investigacion/comparar/{paso}/{ranura}.json",
                              tarea="source-check", asignado="verificador")
    run.escribir(_mapa(paso), mapa)
    return bool(mapa)


def _juzgar(m: dict, juicios: list[dict]) -> list[dict]:
    """Cada dato con su resultado. Una frase que no está en los pasajes no vale."""
    texto = " | ".join(normalizar(p) for p in m["pasajes"])
    salida = []
    for i, d in enumerate(m["datos"]):
        j = next((j for j in juicios if normalizar(str(j.get("claim") or "")) == normalizar(d["dato"])), None)
        if j is None and len(juicios) == len(m["datos"]):
            j = juicios[i]
        estado, frase = _VEREDICTO.get((j or {}).get("verdict"), SIN), str((j or {}).get("quote") or "").strip()
        if estado in (SI, EN_PARTE) and not (len(normalizar(frase)) >= MINIMO_FRASE and normalizar(frase) in texto):
            estado = SIN                          # dijo que sí, pero sin una frase que se pueda localizar
        salida.append({"dato": d["dato"], **({"general": True} if d.get("general") else {}), "resultado": estado,
                       "frase": frase if estado in (SI, EN_PARTE) else "", "por_que": str((j or {}).get("why") or "")})
    return salida


def estado(previo: str, datos: list[dict]) -> str:
    r = {d["resultado"] for d in datos}
    if r == {SI}:
        return W.COMPROBADA
    if r & {SI, EN_PARTE}:
        return W.EN_PARTE
    # Que una página no diga una conclusión entera del consejo no es un fallo de la fuente.
    concretos = {d["resultado"] for d in datos if not d.get("general")}
    return W.NO_LO_DICE if previo == W.LOCALIZADA and concretos == {NO} else previo


def cerrar(run: Ejecucion, paso: str) -> None:
    """Pasa las respuestas del verificador al registro de fuentes. Un lote sin respuesta queda sin comparar."""
    mapa, hechas = run.leer(_mapa(paso)), W.registro(run)
    juicios: dict[str, list[dict]] = {}
    respondidas: set[str] = set()
    for i, ranura in enumerate(run.estado["pendientes"].get(paso, {})):
        ruta = f"investigacion/comparar/{paso}/{ranura}.json"
        if run.existe(ruta):
            respondidas |= set(list(mapa)[i * POR_LOTE:(i + 1) * POR_LOTE])
            for j in run.leer(ruta).get("checks") or []:
                juicios.setdefault(str(j.get("source")), []).append(j)
    for n in respondidas:
        m = mapa[n]
        e = hechas.get(m["url"])
        if not e:
            continue
        previos = e.get("comparacion") or []
        nuevos = [d for d in _juzgar(m, juicios.get(n, [])) if d["dato"] not in {p["dato"] for p in previos}]
        e["abierta"] = e.get("abierta") or (e["estado"] if e["estado"] == W.OTRA else W.LOCALIZADA)
        e["veces"] = e.get("veces", 1 if previos else 0) + 1
        e["comparacion"] = previos + nuevos
        e["estado"] = estado(e["abierta"], e["comparacion"])
    run.escribir(W.REGISTRO, hechas)
    run.escribir(f"investigacion/comparar/{paso}.cerrado.json", {"fuentes": len(respondidas)})


def sin_respuesta(run: Ejecucion) -> set[str]:
    """Fuentes que se mandaron comparar y siguen sin resultado porque el verificador no respondió."""
    hechas = W.registro(run)
    mapas = [f for f in (run.carpeta / "investigacion/comparar").glob("*.json") if not f.name.endswith(".cerrado.json")]
    return {m["url"] for f in mapas for m in run.leer(f"investigacion/comparar/{f.name}").values()
            if (e := hechas.get(m["url"], {})).get("texto") and "comparacion" not in e}


def cerrado(run: Ejecucion, paso: str) -> bool:
    return run.existe(f"investigacion/comparar/{paso}.cerrado.json")


def comparar_ahora(run: Ejecucion, referencias: list[dict], recursos) -> int:
    """Compara fuera del flujo (informe ya hecho). Devuelve cuántas fuentes se compararon."""
    from tresia.motor.llamadas import ejecutar_paso
    antes, k = comparadas(run), 1
    while cerrado(run, f"comparar_fuentes_anexo_{k}"):       # una que se quedó a medias se retoma donde iba
        k += 1
    paso = f"comparar_fuentes_anexo_{k}"
    if preparar(run, paso, referencias):
        ejecutar_paso(run, paso, recursos)
    cerrar(run, paso)
    with run.cerrojo:                             # la ejecución está terminada: no se dejan tareas pendientes en ella
        run.estado["pendientes"].pop(paso, None)
        run.guardar()
    return comparadas(run) - antes


# --- cómo se cuenta -------------------------------------------------------------------------------
_TEXTO = {SI: "La fuente lo dice", EN_PARTE: "La fuente lo dice solo en parte", NO: "No se encontró en lo que se leyó de la fuente",
          SIN: "Sin confirmar: el verificador no dio una frase que se pueda localizar"}


_OTRA = {SI: "Otra IA leyó la página y dice que lo dice", EN_PARTE: "Otra IA leyó la página y dice que lo dice solo en parte",
         NO: "Otra IA leyó la página y no encontró el dato"}


def detalle(e: dict, sangria: str = "  ") -> list[str]:
    """Líneas con cada dato, el resultado y la frase literal. Que una fuente no diga una conclusión entera no se cuenta."""
    salida = []
    if e.get("estado") in W.DE_OTRA_IA:
        for d in e.get("otra_ia") or []:
            if d["resultado"] not in _OTRA or (d.get("general") and d["resultado"] == NO):
                continue
            frase = " ".join(d["frase"].split())
            frase = f" «{frase if len(frase) <= MAX_FRASE else frase[:MAX_FRASE].rsplit(' ', 1)[0] + '…'}»" if frase else ""
            salida.append(f"{sangria}- Dato: {d['dato'].rstrip('.')}. **{_OTRA[d['resultado']]}{':' if frase else '.'}**{frase}")
            if d.get("leida_en") and d["leida_en"].startswith(("https://", "http://")):
                salida.append(f"{sangria}  - Leída en: {d['leida_en']}")
            if d["resultado"] in (EN_PARTE, NO) and d.get("por_que"):
                salida.append(f"{sangria}  - Según la otra IA: {' '.join(d['por_que'].split())}")
        return salida
    for d in e.get("comparacion") or [] if e.get("estado") not in (W.CONFIRMADA, W.DESMENTIDA) else []:
        if d.get("general") and d["resultado"] in (NO, SIN):
            continue
        frase = " ".join(d["frase"].split())
        frase = f" «{frase if len(frase) <= MAX_FRASE else frase[:MAX_FRASE].rsplit(' ', 1)[0] + '…'}»" if frase else ""
        salida.append(f"{sangria}- {'Se usa para' if d.get('general') else 'Dato'}: {d['dato'].rstrip('.')}. **{_TEXTO[d['resultado']]}"
                      f"{':' if frase else '.'}**{frase}")
        if d["resultado"] in (EN_PARTE, NO) and d.get("por_que"):
            salida.append(f"{sangria}  - Según {'la otra IA' if d.get('revisada') else 'el verificador'}: {' '.join(d['por_que'].split())}")
    return salida


def _que_buscar(r: dict, usos_: list[str]) -> str:
    d = datos_de({**r, "usos": usos_})
    return f" {'Se usa para' if d[0].get('general') else 'Dato que hay que buscar'}: {d[0]['dato'].rstrip('.')}." if d else ""


def fuentes_que_mirar(hechas: dict, referencias: list[dict], usos_: dict[str, list[str]]) -> list[str]:
    """Delante de la lista completa: las que fallan y las que nadie pudo leer."""
    con = [(r, W.estado_de(hechas, r)) for r in referencias]
    salida = []
    if (malas := [(r, e) for s in W.FALLAN for r, e in con if e.get("estado") == s]):
        salida += ["### Con problemas", ""] + [
            f"- **[{r['n']}]** {r.get('title', '')}: {W.etiqueta(e)}.{_que_buscar(r, usos_.get(r['clave'], []))}" for r, e in malas] + [""]
    if (tuyas := [r for r, e in con if e.get("estado") == W.ABRELA]):
        salida += ["### Sin verificar", "", "No se pudieron leer. No quiere decir que sean falsas.", ""] + [
            f"- **[{r['n']}]** {r.get('title', '')}: {W.direccion(r)}{_que_buscar(r, usos_.get(r['clave'], []))}" for r in tuyas] + [""]
    return salida + ["### Todas las fuentes", ""] if salida else []
