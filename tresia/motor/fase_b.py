"""Ciclo de la fase B (SPEC §4.10), con la rotación en cuadrado latino.

Pasos de cada ciclo:
  constructor → verificacion → ataque (con las miradas expertas) → verificacion_ataque →
  agrupacion (miradas) → arbitraje → disposiciones (⛔ tarjetas) → correccion →
  verificacion_correccion → veredicto → adopcion (⛔: adoptar, última pasada u otro ciclo)
Cada «cara» de la ficha es una mirada experta que revisan los tres modelos en el mismo
paso que el atacante (la mirada adversaria); el verificador agrupa sus hallazgos y el
motor los consolida por regla (ADDENDUM-prueba3 §2, ``tresia/calculo/miradas.py``).
La última pasada vuelve a la adopción a través de ``verificacion_final`` y
``veredicto_final``: los evaluadores juzgan la versión nueva, no la anterior
(ADDENDUM-prueba3 §1.3).

Cada versión nueva pasa por la tarea «claims» del verificador antes de que nadie
la juzgue: las afirmaciones que ve el dueño son siempre las de la versión que se
adopta, con su cita literal localizada en el texto (ADDENDUM-prueba2 §2).

Los pasos con modelo preparan fichas (modo manual o automático); los deterministas
se ejecutan solos; los ⛔ esperan una decisión registrada del dueño.
"""

from __future__ import annotations

import re

import json
from dataclasses import dataclass

from tresia.calculo import citas, pendientes
from tresia.calculo.fuentes import VERIFICADA
from tresia.motor import manual
from tresia.motor.encuadre import materiales_para_papeles
from tresia.motor.ejecucion import Ejecucion
from tresia.motor.llamadas import _anotar_aviso, rotacion
from tresia.motor.supuestos import para_papeles
from tresia.motor.pasos import opciones_para_criba
from tresia.motor.verificador import (anotar_citas, aplicar_comprobacion_a_afirmaciones, comprobacion_activa,
                                      estado_de_fuentes,
                                      registrar_fuentes_de_salida, verificar_version)

PASOS_B = ["constructor", "verificacion", "ataque", "verificacion_ataque", "agrupacion", "arbitraje", "disposiciones",
           "correccion", "verificacion_correccion", "veredicto", "adopcion"]
PASOS_CON_MODELO = {"constructor", "verificacion", "ataque", "arbitraje", "correccion", "verificacion_correccion",
                    "veredicto", "ultima_pasada", "verificacion_final", "veredicto_final"}
MAX_MIRADAS = 6                 # caras revisadas como mirada experta; las demás solo orientan la fase A
REVISORES = ("R1", "R2", "R3")  # cada mirada, por los tres modelos (decisión del dueño, 11 dic 2026)
NO_APLICAR = {"keep_open", "reject"}
# Lo que se rehace en cada última pasada (ADDENDUM-prueba3 §1.3: los evaluadores juzgan la versión nueva).
PASOS_ULTIMA_PASADA = ("ultima_pasada", "verificacion_final", "veredicto_final")
PASOS_AFIRMACIONES = ("verificacion", "verificacion_correccion", "verificacion_final")
PASOS_DUENO = {"disposiciones", "adopcion"}
ACCIONES_CIERRE = ("adoptar", "ultima_pasada", "otro_ciclo")


# --- estado ---------------------------------------------------------------------------------
def estado_b(run: Ejecucion) -> dict:
    with run.cerrojo:
        if "fase_b" not in run.estado:
            run.estado["fase_b"] = {"ciclo": 1, "paso": "constructor", "versiones": []}
            run.guardar()
        return run.estado["fase_b"]


def _carpeta(ciclo: int) -> str:
    return f"faseB/ciclo_{ciclo}"


def nombre_paso(ciclo: int, paso: str) -> str:
    return f"b{ciclo}_{paso}"


def _ir_a(run: Ejecucion, paso: str) -> None:
    with run.cerrojo:
        run.estado["fase_b"]["paso"] = paso
        if run.estado["fases"].get("fase_b") == "espera_dueno":
            run.estado["fases"]["fase_b"] = "en_curso"
        run.guardar()


def version_actual(run: Ejecucion) -> dict | None:
    v = estado_b(run)["versiones"]
    return v[-1] if v else None


def _anterior(run: Ejecucion) -> dict | None:
    v = estado_b(run)["versiones"]
    return v[-2] if len(v) > 1 else None


def _registrar_version(run: Ejecucion, nombre: str, ruta: str, cambios: str, paso: str,
                       origen: dict | None = None) -> dict:
    with run.cerrojo:
        b = run.estado["fase_b"]
        entrada = {"nombre": nombre, "ruta": ruta, "cambios": cambios, "ciclo": b["ciclo"], "paso": paso,
                   "origen": origen or {}}
        b["versiones"].append(entrada)
        run.guardar()
        return entrada


# --- entradas comunes -------------------------------------------------------------------------
def decisiones_vinculantes(run: Ejecucion) -> list[str]:
    """Decisiones del dueño que obligan a los papeles (lección: son vinculantes): las
    declaradas como tales, las de la cartera, las disposiciones que eligió él (no las
    que se tomaron por defecto) y los motivos con los que pidió otra vuelta."""
    salida = [d["texto"] for d in run.decisiones() if d["tipo"] == "decision_vinculante"]
    salida += [f"Portfolio: {d['motivo'] or 'owner decision'} ({d['tipo']} {', '.join(d['ids'])})"
               for d in run.decisiones("cartera") if d["tipo"] in ("anadir", "quitar")]
    nombres: dict = {}
    for d in run.decisiones("fase_b"):
        if d["tipo"] == "disposicion" and not d.get("por_defecto"):
            ciclo = d.get("ciclo")
            if ciclo not in nombres:
                r = f"{_carpeta(ciclo)}/ataque.json"
                ataque = run.leer(r) if run.existe(r) else {}
                nombres[ciclo] = {h.get("id"): h.get("name", "") for h in
                                  ataque.get("findings", []) + ataque.get("additions", [])}
            nombre = nombres[ciclo].get(d["hallazgo"], "")
            salida.append(f"Cycle {ciclo}, finding {d['hallazgo']}" + (f" «{nombre}»" if nombre else "")
                          + f": the owner chose «{d['opcion']}»" + (f". Note: {d['nota']}" if d.get("nota") else "")
                          + ". Do not reopen it.")
        elif d["tipo"] == "cierre_ciclo" and d.get("accion") != "adoptar" and d.get("motivo"):
            salida.append(f"Owner, closing cycle {d['ciclo']}: {d['motivo']}")
    salida += [f"Owner, reopening this case after the final report: {d['motivo']}"
               for d in run.decisiones() if d["tipo"] == "derivacion" and d.get("motivo")]
    salida += [texto_de_enmienda(e) for e in enmiendas(run)]
    return salida


# --- enmiendas de la ficha (ADDENDUM-prueba3 §1.5) --------------------------------------------------
# Campos que el dueño puede corregir en las puertas de la fase B: (tipo, nombre para los papeles).
CAMPOS_ENMENDABLES = {
    "objetivo": (str, "objective"), "objeto_a_validar": (str, "object to validate"),
    "restricciones": (list, "constraints"), "hechos_conocidos": (list, "known facts"),
    "principios": (list, "owner principles"), "prohibiciones": (str, "forbidden content"),
    "cobertura_obligatoria": (list, "must cover"), "destinatarios": (str, "audience"),
    "caras": (list, "faces"), "foco_ataque": (list, "attack focus"),
}


def enmiendas(run: Ejecucion) -> list[dict]:
    ficha = run.leer("ficha.json") if run.existe("ficha.json") else {}
    return ficha.get("enmiendas", [])


def texto_de_enmienda(e: dict) -> str:
    def plano(v):
        return "; ".join(v) if isinstance(v, list) else str(v or "(empty)")
    nombre = CAMPOS_ENMENDABLES.get(e["campo"], (None, e["campo"]))[1]
    return (f"Owner amended the case sheet on {e['fecha'][:10]}: «{nombre}» now reads: {plano(e['ahora'])}. "
            f"Before: {plano(e['antes'])}. Reason: {e['motivo']}. Earlier versions followed the old wording; "
            "from now on apply and check the new one.")


def enmendar_ficha(run: Ejecucion, campo: str, valor, motivo: str) -> dict:
    """⛔ El dueño corrige un campo de la ficha en una puerta de la fase B. Queda como
    enmienda con fecha (la ficha original se guarda aparte) y todos los papeles siguientes,
    el verificador incluido, reciben la ficha enmendada y la enmienda como decisión vinculante."""
    from tresia.motor.ejecucion import _ahora
    if run.fase_actual != "fase_b" or estado_b(run)["paso"] not in PASOS_DUENO:
        raise RuntimeError("La ficha se corrige en una puerta de la fase B (tarjetas o adopción).")
    if campo not in CAMPOS_ENMENDABLES:
        raise ValueError(f"Ese campo de la ficha no se puede corregir aquí: {campo}.")
    motivo = (motivo or "").strip()
    if not motivo:
        raise ValueError("Escribe el motivo de la corrección: queda en el registro y llega a los papeles.")
    tipo = CAMPOS_ENMENDABLES[campo][0]
    if tipo is list and isinstance(valor, str):
        valor = [l.strip() for l in valor.splitlines() if l.strip()]
    elif tipo is str:
        valor = (valor or "").strip()
    with run.cerrojo:
        ficha = run.leer("ficha.json")
        if not run.existe("ficha_original.json"):
            run.escribir("ficha_original.json", ficha)
        antes = ficha.get(campo)
        if campo == "cobertura_obligatoria":
            from tresia.motor.encuadre import cobertura
            antes = cobertura(ficha)
        if antes == valor:
            raise ValueError("El valor nuevo es igual al actual.")
        enmienda = {"fecha": _ahora(), "campo": campo, "antes": antes, "ahora": valor, "motivo": motivo,
                    "ciclo": estado_b(run)["ciclo"], "paso": estado_b(run)["paso"]}
        ficha[campo] = valor
        ficha.setdefault("enmiendas", []).append(enmienda)
        if campo in ficha.get("valores_por_defecto", []):
            ficha["valores_por_defecto"].remove(campo)
        run.escribir("ficha.json", ficha)
    run.registrar_decision("fase_b", "enmienda_ficha", {"campo": campo, "antes": antes, "ahora": valor,
                                                        "motivo": motivo})
    return enmienda


def _motivo_de_derivacion(run: Ejecucion, ciclo: int) -> list[dict]:
    """En el primer ciclo de una ejecución derivada («otro ciclo de fase B»), el motivo
    del dueño es la primera instrucción del ataque y de la corrección."""
    deriva = run.estado.get("deriva_de") or {}
    b = estado_b(run)
    if deriva.get("salida") != "otro_ciclo" or not b.get("parte_de") or ciclo != _primer_ciclo_derivado(run):
        return []
    return [{"id": "OWNER", "problem": deriva["motivo"], "owner_disposition": "apply"}]


def _primer_ciclo_derivado(run: Ejecucion) -> int | None:
    b = estado_b(run)
    base = next((v for v in b["versiones"] if v["nombre"] == b.get("parte_de")), None)
    return base["ciclo"] + 1 if base else None


# --- preguntas abiertas para el dueño ------------------------------------------------------------
PREGUNTAS = "faseB/preguntas.json"


def preguntas(run: Ejecucion) -> list[dict]:
    """Todas las preguntas para el dueño: {id, texto, desde, resuelta_en, como}."""
    return run.leer(PREGUNTAS) if run.existe(PREGUNTAS) else []


def preguntas_abiertas(run: Ejecucion) -> list[dict]:
    return [p for p in preguntas(run) if not p.get("resuelta_en")]


def _actualizar_preguntas(run: Ejecucion, version: dict) -> list[dict]:
    """Une las preguntas de esta versión a las abiertas, aplica las que el constructor
    resolvió (con el cómo) y escribe la sección «Pendiente del dueño» del entregable.
    Una pregunta solo deja de estar abierta si alguien la resuelve explícitamente."""
    lista = preguntas(run)
    cambios = run.leer(version["cambios"]) if run.existe(version["cambios"]) else {}
    resueltas = {r["id"]: r.get("how", "") for r in cambios.get("resolved_questions", [])
                 if isinstance(r, dict) and r.get("id")}
    for p in lista:
        if not p.get("resuelta_en") and p["id"] in resueltas:
            p["resuelta_en"], p["como"] = version["nombre"], resueltas[p["id"]]
    abiertas = [p["texto"] for p in lista if not p.get("resuelta_en")]
    for q in cambios.get("open_questions_for_owner", []):
        # Desde el hito 11 cada pregunta llega con la respuesta que recomienda el constructor.
        texto = q if isinstance(q, str) else (q.get("question") or "") if isinstance(q, dict) else ""
        # Una pregunta que repite otra abierta con otras palabras no se añade (§3).
        if texto.strip() and not any(citas.normalizar(texto) == citas.normalizar(a) or pendientes.parecidas(texto, a)
                                     for a in abiertas):
            abiertas.append(texto)
            lista.append({"id": f"P{len(lista) + 1}", "texto": texto.strip(), "desde": version["nombre"],
                          "resuelta_en": None, "como": "",
                          "recomendacion": (q.get("recommended_answer") or "").strip() if isinstance(q, dict) else "",
                          "por_que": (q.get("why") or "").strip() if isinstance(q, dict) else ""})
    run.escribir(PREGUNTAS, lista)
    run.escribir(version["ruta"], pendientes.poner(run.leer(version["ruta"]),
                                                   [con_recomendacion(p) for p in lista if not p.get("resuelta_en")]))
    return lista


def con_recomendacion(p: dict) -> str:
    """La pregunta con la respuesta que se propone, para la sección del entregable."""
    return f"{p['texto']} → {p['recomendacion']}" if p.get("recomendacion") else p["texto"]


def _preguntas_para_constructor(run: Ejecucion) -> dict:
    abiertas = preguntas_abiertas(run)
    if not abiertas:
        return {}
    return {"open_questions": [{"id": p["id"], "question": p["texto"],
                                **({"recommended_answer": p["recomendacion"]} if p.get("recomendacion") else {})}
                               for p in abiertas]}


def registrar_decision_vinculante(run: Ejecucion, texto: str) -> None:
    run.registrar_decision(run.fase_actual, "decision_vinculante", {"texto": texto})


def _registro_fuentes_verificadas(run: Ejecucion) -> list[dict]:
    if not run.existe("fuentes.json"):
        return []
    return [{"url": e["url"], "fragment": e["fragmento"], "claims": e["afirmaciones"]}
            for e in run.leer("fuentes.json").values() if e["estado"] == VERIFICADA]


def _cartera_para_constructor(run: Ejecucion) -> list[dict]:
    grupos = run.leer("grupos.json")
    exploradores = {e: run.leer(f"faseA/{e}.json") for e in ("E1", "E2", "E3") if run.existe(f"faseA/{e}.json")}
    detalle = {o["id"]: o for o in opciones_para_criba(grupos, exploradores)}
    cribas = [run.leer(f"criba/{s}.json") for s in ("S1", "S2", "S3") if run.existe(f"criba/{s}.json")]
    salida = []
    for s in run.leer("cartera.json")["seleccion"]:
        d = detalle.get(s["id"], {})
        condiciones = []
        for c in cribas:
            for a in c["assessments"]:
                if a["id"] == s["id"]:
                    if a.get("note"):
                        condiciones.append(a["note"])
                    if a.get("rescue"):
                        condiciones.append(f"Rescue: {a['rescue']}")
        salida.append({"id": s["id"], "name": s["name"], "description": d.get("description") or s.get("description") or s.get("name"),
                       "variants": d.get("variants", []), "chain_stage": s.get("stage", ""),
                       "why_selected": s["motivo"], "conditions_from_screeners": condiciones})
    return salida


def _notas_verificador(run: Ejecucion, ciclo: int, version: str) -> dict:
    # Una versión se verificó en su propio ciclo (el primer ciclo derivado ataca la adoptada).
    ciclo = next((x["ciclo"] for x in estado_b(run)["versiones"] if x["nombre"] == version), ciclo)
    ruta = f"{_carpeta(ciclo)}/notas_verificador_{version}.json"
    notas = run.leer(ruta) if run.existe(ruta) else {}
    extra = {}
    for tarea in ("claims", "timeline", "compliance"):
        r = f"{_carpeta(ciclo)}/verificador_{tarea}_{version}.json"
        if run.existe(r):
            extra[tarea] = run.leer(r)
    # Lo que el motor comprobó en línea de las fuentes que cita esta versión.
    v = next((x for x in estado_b(run)["versiones"] if x["nombre"] == version), None)
    texto = texto_completo(run, v) if v else ""
    fuentes = [f for f in estado_de_fuentes(run) if f["url"] in texto]
    return {"deterministic_alerts": notas.get("alertas", []), "word_counts": notas.get("recuento", {}),
            "source_checks_by_engine": fuentes, **extra}


def normalizar_ataque(datos: dict) -> tuple[dict, list[str]]:
    """Cada hallazgo y cada propuesta nueva («additions») del atacante necesita un ID único
    para que su tarjeta y su disposición lleguen al constructor. Los ID repetidos se
    renumeran y las propuestas nuevas reciben el siguiente número libre, marcadas como
    ``kind: addition`` (no llevan severidad: no son defectos). Devuelve (datos, avisos)."""
    avisos, usados = [], set()

    def siguiente() -> str:
        n = 1
        while f"A{n}" in usados:
            n += 1
        return f"A{n}"

    hallazgos = []
    for h in datos.get("findings", []):
        h = dict(h)
        if not h.get("id") or h["id"] in usados:
            nuevo = siguiente()
            avisos.append(f"Hallazgo «{h.get('name', '')}» sin ID o con ID repetido ({h.get('id') or 'vacío'}): pasa a {nuevo}.")
            h["id"] = nuevo
        if not h.get("severity"):
            h["severity"] = "medium"
            avisos.append(f"Hallazgo {h['id']} sin severidad: se toma «medium» por defecto.")
        if not str(h.get("name") or "").strip():      # §3: ningún hallazgo sin título
            h["name"] = titulo_de(h.get("problem") or h.get("fix") or "", h["id"])
        usados.add(h["id"])
        hallazgos.append(h)
    adiciones = []
    for a in datos.get("additions", []):
        a = dict(a)
        if not a.get("id") or a["id"] in usados:
            a["id"] = siguiente()
        a["kind"] = "addition"
        if not str(a.get("name") or "").strip():
            a["name"] = titulo_de(a.get("description") or a.get("proposal") or "", a["id"])
        usados.add(a["id"])
        adiciones.append(a)
    return {**datos, "findings": hallazgos, "additions": adiciones}, avisos


def titulo_de(texto: str, ident: str = "", palabras: int = 8) -> str:
    """Un título corto sacado del problema cuando el modelo no dio nombre."""
    primera = re.split(r"(?<=[.;:!?])\s", " ".join(str(texto).split()), maxsplit=1)[0].rstrip(".;:")
    trozo = primera.split()
    if not trozo:
        return f"Hallazgo {ident}".strip()
    return " ".join(trozo[:palabras]) + ("…" if len(trozo) > palabras else "")


_PREFIJO_OPCION = re.compile(r"^\s*(?:\*\*)?\s*(?:option|opción|opcion)?\s*(?:[A-Z]|\d{1,2})?\s*[).:\-–—]\s+", re.IGNORECASE)


def _opcion_unificada(o) -> dict:
    """Las opciones del árbitro en un solo formato: etiqueta corta sin «Option A:» ni
    marcas, y la consecuencia aparte (prueba 3: formatos mezclados)."""
    if isinstance(o, str):
        o = {"label": o, "consequence": ""}
    etiqueta = str(o.get("label") or "").replace("**", "").strip()
    consecuencia = str(o.get("consequence") or "").strip()
    sin_prefijo = _PREFIJO_OPCION.sub("", etiqueta, count=1).strip()
    if sin_prefijo:
        etiqueta = sin_prefijo
    if not consecuencia:
        for sep in (" — ", " – ", ": ", " - "):
            if sep in etiqueta:
                etiqueta, consecuencia = (x.strip() for x in etiqueta.split(sep, 1))
                break
    etiqueta = etiqueta.rstrip(".:;")
    return {**o, "label": etiqueta[:1].upper() + etiqueta[1:] if etiqueta not in ("apply", "reject", "keep_open")
            else etiqueta, "consequence": consecuencia}


def normalizar_tarjetas(datos: dict, ataque: dict) -> dict:
    """El árbitro a veces nombra una propuesta nueva por su nombre y no por su ID, y
    mezcla formatos en las opciones: se unifican (§3)."""
    por_nombre = {" ".join(str(x.get("name", "")).split()).lower(): x["id"]
                  for x in ataque.get("findings", []) + ataque.get("additions", []) if x.get("id")}
    for t in datos.get("cards", []):
        clave = " ".join(str(t.get("finding", "")).split()).lower()
        if clave in por_nombre:
            t["finding"] = por_nombre[clave]
        t["options"] = [_opcion_unificada(o) for o in t.get("options", [])]
        etiquetas = [o["label"] for o in t["options"]]
        # El valor por defecto apunta a una opción: si el árbitro la escribió con prefijo, se corrige.
        defecto = _opcion_unificada({"label": t.get("default", "")})["label"]
        if t.get("default") not in etiquetas and defecto in etiquetas:
            t["default"] = defecto
    return datos


def _hallazgos_con_disposiciones(run: Ejecucion, ciclo: int) -> list[dict]:
    """Hallazgos y propuestas nuevas del atacante, cada uno con la disposición del dueño."""
    carpeta = _carpeta(ciclo)
    ataque = run.leer(f"{carpeta}/ataque.json") if run.existe(f"{carpeta}/ataque.json") else {"findings": []}
    disp = run.leer(f"{carpeta}/disposiciones.json") if run.existe(f"{carpeta}/disposiciones.json") else {}
    salida = []
    for h in ataque.get("findings", []) + ataque.get("additions", []):
        d = disp.get(h.get("id")) or disp.get(h.get("name"), {})    # ejecuciones antiguas: tarjeta por nombre
        salida.append({**h, "owner_disposition": d.get("opcion", "not decided"), "owner_note": d.get("nota", ""),
                       "disposition_by_default": d.get("origen") == "por_defecto"})
    # Las miradas expertas: lo que se deja abierto o se descarta no llega a nadie más.
    for m in miradas(run, ciclo):
        for e in m["elementos"]:
            d = disp.get(e["id"], {})
            if d.get("opcion") in NO_APLICAR:
                continue
            salida.append({"id": e["id"], "name": e["name"], "face": m["cara"], "severity": e["severity"],
                           "section": e["passage"][:200], "problem": e["problem"], "fix": e["fix"],
                           "raised_by_reviewers": e["votos"],
                           "owner_disposition": d.get("opcion", "not decided"), "owner_note": d.get("nota", ""),
                           "disposition_by_rule": d.get("origen") == "por_regla",
                           "disposition_by_default": d.get("origen") == "por_defecto"})
    return salida


def _decididos(run: Ejecucion, ciclo: int) -> list[dict]:
    """Lo que el constructor aplica: nada «no decidido» se aplica de forma provisional."""
    todos = _hallazgos_con_disposiciones(run, ciclo)
    sin_decidir = [h.get("id") or h.get("name", "") for h in todos if h["owner_disposition"] == "not decided"]
    if sin_decidir:
        _anotar_aviso(run, f"Ciclo {ciclo}: {len(sin_decidir)} hallazgos sin disposición del dueño no se pasan al "
                           f"constructor ({', '.join(sin_decidir)}).")
    return [h for h in todos if h["owner_disposition"] != "not decided"]


def _marcas_de_partes(ficha: dict) -> dict:
    """Si los límites se cuentan por partes, el constructor tiene que saber dónde empieza cada una."""
    marcas = sorted({m for desde, hasta in (ficha.get("partes") or {}).values() for m in (desde, hasta) if m})
    if not marcas:
        return {}
    return {"part_markers": "The engine counts words per part. Start each part with exactly this heading line: "
                            + "; ".join(f"«{m}»" for m in marcas) + ". The body is everything before it."}


def _validacion_entregable(ficha: dict, anterior: dict | None) -> dict:
    """Con qué se valida el entregable antes de aceptarlo (ADDENDUM-prueba3 §1.1): la
    versión anterior (tamaño) y los títulos de parte que el motor pide (no son repeticiones)."""
    marcas = sorted({m for desde, hasta in (ficha.get("partes") or {}).values() for m in (desde, hasta) if m})
    return {"anterior": anterior["ruta"] if anterior else None, "marcas": marcas,
            # §3: si el cuerpo se pasa del límite y no se recortó, un reintento con el recuento del motor.
            "limites": ficha.get("limites") or {}, "partes": ficha.get("partes") or {}}


# --- miradas expertas (ADDENDUM-prueba3 §2) -------------------------------------------------------
def caras_revisadas(ficha: dict) -> list[str]:
    return [c for c in (ficha.get("caras") or []) if str(c).strip()][:MAX_MIRADAS]


def _ranura_mirada(k: int, revisor: str) -> str:
    return f"M{k}{revisor}"


def _modelo_de_revisor(k: int, revisor: str, ciclo: int) -> str:
    """Cada mirada la revisan los tres modelos; quién es R1, R2 o R3 rota por cara y ciclo
    (la pantalla nunca dice el modelo)."""
    return "ABC"[(REVISORES.index(revisor) + k + ciclo) % 3]


def _ruta_mirada(ciclo: int, k: int, revisor: str) -> str:
    return f"{_carpeta(ciclo)}/mirada_{k}_{revisor}.json"


def revisiones_de_mirada(run: Ejecucion, ciclo: int, k: int) -> dict[str, dict]:
    return {r: run.leer(_ruta_mirada(ciclo, k, r)) for r in REVISORES if run.existe(_ruta_mirada(ciclo, k, r))}


def _hallazgos_para_agrupar(revisiones: dict[str, dict]) -> list[dict]:
    """Lo justo para agrupar: el texto largo no hace falta y la ficha debe caber en el servidor."""
    from tresia.calculo.miradas import hallazgos
    return [{"id": i, "severity": h.get("severity"), "passage": (h.get("passage") or "")[:200],
             "problem": h["problem"][:300], "change": h["change"][:300]} for i, h in hallazgos(revisiones).items()]


def _necesita_agrupar(revisiones: dict[str, dict]) -> bool:
    return sum(1 for d in revisiones.values() if d.get("findings")) >= 2


def miradas(run: Ejecucion, ciclo: int) -> list[dict]:
    ruta = f"{_carpeta(ciclo)}/miradas.json"
    return run.leer(ruta) if run.existe(ruta) else []


def _consolidar_miradas(run: Ejecucion, ciclo: int) -> list[dict]:
    """Aplica la regla a cada mirada, localiza los pasajes citados y deja decidido por
    regla lo que plantean dos o más revisores (queda registrado «por regla»)."""
    from tresia.calculo.miradas import consolidar
    carpeta = _carpeta(ciclo)
    texto = run.leer(version_actual(run)["ruta"])
    salida = []
    for k, cara in enumerate(caras_revisadas(run.leer("ficha.json")), 1):
        revisiones = revisiones_de_mirada(run, ciclo, k)
        ruta = f"{carpeta}/agrupacion_M{k}.json"
        agrupacion = run.leer(ruta) if run.existe(ruta) else {"groups": []}
        m = consolidar(k, cara, revisiones, agrupacion)
        for e in m["elementos"]:
            e["localizado"] = bool(e["passage"]) and citas.localizar(e["passage"], texto) is not None
        for a in m["avisos"]:
            _anotar_aviso(run, f"Mirada «{cara}» del ciclo {ciclo}: {a}")
        salida.append(m)
    run.escribir(f"{carpeta}/miradas.json", salida)
    ruta = f"{carpeta}/disposiciones.json"
    disp = run.leer(ruta) if run.existe(ruta) else {}
    por_regla = [e["id"] for m in salida for e in m["elementos"] if e["resultado"] == "por_regla"]
    for i in por_regla:
        disp.setdefault(i, {"opcion": "apply", "nota": "", "origen": "por_regla"})
    run.escribir(ruta, disp)
    if salida:
        run.registrar_decision("fase_b", "consolidacion_miradas", {
            "ciclo": ciclo, "por_regla": por_regla,
            "al_dueno": [e["id"] for m in salida for e in m["elementos"] if e["resultado"] == "dueno"]}, origen="regla")
    return salida


OPCIONES_MIRADA = [
    {"label": "apply", "consequence": "El constructor hace el cambio propuesto."},
    {"label": "keep_open", "consequence": "No se aplica en este ciclo; queda abierto en el informe."},
    {"label": "reject", "consequence": "Se descarta."},
]


def tarjetas_de_miradas(run: Ejecucion, ciclo: int) -> list[dict]:
    """Una tarjeta por elemento consolidado. Las que van «por regla» ya tienen disposición;
    el dueño puede cambiarla. Un bloqueo propone aplicar; lo demás, dejarlo abierto."""
    salida = []
    for m in miradas(run, ciclo):
        for e in m["elementos"]:
            otros = f" Otros revisores proponen: {' / '.join(e['otros_cambios'])}." if e["otros_cambios"] else ""
            salida.append({
                "finding": e["id"], "origen": "miradas", "cara": m["cara"],
                "question": f"¿Aplicamos el cambio que propone la mirada «{m['cara']}»?",
                "context": f"{e['problem']}{otros} {e['motivo']}".strip(),
                "options": OPCIONES_MIRADA,
                "default": "apply" if e["resultado"] == "por_regla" or e["gravedad"] == "blocker" else "keep_open",
                "recommendation": "apply" if e["votos"] >= 2 or e["gravedad"] == "blocker" else "",
            })
    return salida


# --- preparación de cada paso con modelo -------------------------------------------------------
def _preparar(run: Ejecucion, paso: str) -> None:
    b = estado_b(run)
    ciclo, carpeta = b["ciclo"], _carpeta(b["ciclo"])
    rot = rotacion(ciclo)
    ficha = run.leer("ficha.json")
    comunes = {"objective": ficha["objetivo"], "object_to_validate": ficha.get("objeto_a_validar", ""),
               "known_facts": ficha.get("hechos_conocidos") or [],
               "constraints": ficha.get("restricciones") or [],
               "owner_decisions": decisiones_vinculantes(run), "owner_principles": ficha.get("principios", [])}
    # Los supuestos van a quien construye y a quien ataca; ni al verificador ni a los evaluadores.
    supuestos = para_papeles(ficha)
    np = nombre_paso(ciclo, paso)
    actual = version_actual(run)

    if paso == "constructor":
        nombre = f"v{ciclo}"
        if ciclo == 1 or actual is None:
            entradas = {"mode": "build", **comunes, "portfolio": _cartera_para_constructor(run),
                        "materials": materiales_para_papeles(run)}
        else:
            entradas = {"mode": "correct", **comunes, "previous_version": run.leer(actual["ruta"]),
                        "findings_with_dispositions": _pendientes_del_ciclo_anterior(run, ciclo - 1),
                        **_preguntas_para_constructor(run)}
        entradas |= {**supuestos, "length_limits": ficha.get("limites", {}), **_marcas_de_partes(ficha),
                     "forbidden_content": ficha.get("prohibiciones"), "source_register": _registro_fuentes_verificadas(run)}
        manual.preparar_ficha(run, np, "constructor", "builder", entradas, f"{carpeta}/cambios_{nombre}.json",
                              asignado=rot["constructor"], destino_texto=f"{carpeta}/version_{nombre}.md",
                              validar_texto=_validacion_entregable(ficha, actual if entradas["mode"] == "correct" else None))

    elif paso == "verificacion":
        texto = run.leer(actual["ruta"])
        for tarea, entradas in (
            ("claims", {"text": texto}),
            ("timeline", {"text": texto}),
            ("compliance", {"text": texto, "owner_decisions": comunes["owner_decisions"]}),
        ):
            manual.preparar_ficha(run, np, tarea, "verifier", entradas,
                                  f"{carpeta}/verificador_{tarea}_{actual['nombre']}.json",
                                  tarea=tarea, asignado="verificador")

    elif paso in ("verificacion_correccion", "verificacion_final"):
        manual.preparar_ficha(run, np, "claims", "verifier", {"text": run.leer(actual["ruta"])},
                              f"{carpeta}/verificador_claims_{actual['nombre']}.json",
                              tarea="claims", asignado="verificador")

    elif paso == "ataque":
        # El motivo del dueño para otro ciclo es el primer enfoque del ataque (ADDENDUM-prueba3 §3).
        motivos = [h["problem"] for h in _motivo_de_derivacion(run, ciclo) + _motivo_del_dueno(run, ciclo - 1, "otro_ciclo")]
        entradas = {"version": run.leer(actual["ruta"]), "change_register": run.leer(actual["cambios"]),
                    "verifier_notes": _notas_verificador(run, ciclo, actual["nombre"]), **comunes,
                    **supuestos, "faces": ficha.get("caras", []),
                    "focus": [f"Owner's reason for this cycle: {m}" for m in motivos] + ficha.get("foco_ataque", [])}
        manual.preparar_ficha(run, np, "atacante", "attacker", entradas, f"{carpeta}/ataque.json",
                              asignado=rot["atacante"])
        # Las miradas expertas, en el mismo paso: cada cara por los tres modelos.
        foco = [f"Owner's reason for this cycle: {m}" for m in motivos]
        for k, cara in enumerate(caras_revisadas(ficha), 1):
            mirada = {"face": cara, "version": entradas["version"], **comunes, **supuestos,
                      **({"focus": foco} if foco else {})}
            for r in REVISORES:
                manual.preparar_ficha(run, np, _ranura_mirada(k, r), "expert-review", mirada,
                                      _ruta_mirada(ciclo, k, r), asignado=_modelo_de_revisor(k, r, ciclo))

    elif paso == "agrupacion":
        for k, cara in enumerate(caras_revisadas(ficha), 1):
            revisiones = revisiones_de_mirada(run, ciclo, k)
            if _necesita_agrupar(revisiones):
                manual.preparar_ficha(run, np, f"M{k}", "verifier",
                                      {"face": cara, "findings": _hallazgos_para_agrupar(revisiones)},
                                      f"{carpeta}/agrupacion_M{k}.json", tarea="group-reviews", asignado="verificador")

    elif paso == "arbitraje":
        ataque = run.leer(f"{carpeta}/ataque.json")
        entradas = {"findings": ataque["findings"], "additions": ataque.get("additions", []), **comunes}
        manual.preparar_ficha(run, np, "arbitro", "verifier", entradas, f"{carpeta}/tarjetas.json",
                              tarea="arbitrate", asignado="verificador")

    elif paso in ("correccion", "ultima_pasada"):
        usados, n = {v["nombre"] for v in b["versiones"]}, 1
        while f"v{ciclo}.{n}" in usados:
            n += 1
        nombre = f"v{ciclo}.{n}"
        hallazgos = (_motivo_de_derivacion(run, ciclo) + _decididos(run, ciclo) if paso == "correccion"
                     else _motivo_del_dueno(run, ciclo, "ultima_pasada") + _condiciones_del_veredicto(run, ciclo))
        if paso == "ultima_pasada":     # los evaluadores de la versión final juzgan si se cumplieron
            run.escribir(f"{carpeta}/instrucciones_{nombre}.json", hallazgos)
        entradas = {"mode": "correct", **comunes, "previous_version": run.leer(actual["ruta"]),
                    "findings_with_dispositions": hallazgos, **_preguntas_para_constructor(run), **supuestos,
                    "length_limits": ficha.get("limites", {}),
                    **_marcas_de_partes(ficha),
                    "forbidden_content": ficha.get("prohibiciones"),
                    "source_register": _registro_fuentes_verificadas(run)}
        manual.preparar_ficha(run, np, "constructor", "builder", entradas, f"{carpeta}/cambios_{nombre}.json",
                              asignado=rot["constructor"], destino_texto=f"{carpeta}/version_{nombre}.md",
                              validar_texto=_validacion_entregable(ficha, actual))

    elif paso in ("veredicto", "veredicto_final"):
        cambios = run.leer(actual["cambios"])
        hallazgos = _hallazgos_con_disposiciones(run, ciclo)
        if paso == "veredicto_final":
            # Tras la última pasada se juzga la versión nueva: con lo que se le pidió corregir.
            hallazgos += _ultimas_instrucciones(run, ciclo)
        entradas = {"version": run.leer(actual["ruta"]), "change_register": cambios, **comunes,
                    "findings_with_dispositions": hallazgos,
                    "verifier_notes": _notas_verificador(run, ciclo, actual["nombre"]),
                    "open_items": [p["texto"] for p in preguntas_abiertas(run)]}
        for i, letra in enumerate(rot["evaluadores"], 1):
            destino = (f"{carpeta}/veredicto_V{i}.json" if paso == "veredicto"
                       else f"{carpeta}/veredicto_V{i}_{actual['nombre']}.json")
            manual.preparar_ficha(run, np, f"V{i}", "cross-verdict", entradas, destino, asignado=letra)


def _ultimas_instrucciones(run: Ejecucion, ciclo: int) -> list[dict]:
    """Lo que recibió el constructor en la última pasada (motivo del dueño y condiciones)."""
    ruta = f"{_carpeta(ciclo)}/instrucciones_{version_actual(run)['nombre']}.json"
    return run.leer(ruta) if run.existe(ruta) else []


def veredictos(run: Ejecucion, ciclo: int) -> dict:
    """Los veredictos más recientes del ciclo y la versión que juzgan:
    ``{"version": nombre, "evaluadores": [(i, datos)], "de_la_actual": bool}``. Tras una
    última pasada, los de la versión nueva; si todavía no existen, los anteriores, marcados."""
    carpeta = _carpeta(ciclo)
    b = estado_b(run)
    del_ciclo = [v for v in b["versiones"] if v["ciclo"] == ciclo]
    version, evaluadores = None, []
    for v in reversed(del_ciclo):
        archivos = [(i, f"{carpeta}/veredicto_V{i}_{v['nombre']}.json") for i in (1, 2)]
        if any(run.existe(r) for _, r in archivos):
            version, evaluadores = v["nombre"], [(i, run.leer(r)) for i, r in archivos if run.existe(r)]
            break
    if version is None:
        evaluadores = [(i, run.leer(f"{carpeta}/veredicto_V{i}.json")) for i in (1, 2)
                       if run.existe(f"{carpeta}/veredicto_V{i}.json")]
        if evaluadores:
            version = (b.get("veredicto_de") or {}).get(str(ciclo)) or next(
                (v["nombre"] for v in reversed(del_ciclo) if v["paso"] != "ultima_pasada"), None)
    actual = version_actual(run)
    return {"version": version, "evaluadores": evaluadores,
            "de_la_actual": bool(actual and version == actual["nombre"])}


def _condiciones_del_veredicto(run: Ejecucion, ciclo: int) -> list[dict]:
    salida = []
    for i, v in veredictos(run, ciclo)["evaluadores"]:
        salida += [{"id": f"V{i}-{p['id']}", "severity": p.get("severity"), "problem": p["problem"], "fix": p["fix"],
                    "owner_disposition": "apply (last pass)"} for p in v.get("new_problems", [])]
        salida += [{"id": f"V{i}-{f['id']}", "problem": f"Finding {f['id']} {f['status']}: {f.get('why', '')}",
                    **({"fix": f["next_fix"]} if f.get("next_fix") else {}),
                    "owner_disposition": "apply (last pass)"} for f in v.get("finding_status", [])
                   if f["status"] != "resolved"]
    return salida


def _motivo_del_dueno(run: Ejecucion, ciclo: int, accion: str) -> list[dict]:
    """El motivo con el que el dueño pidió la vuelta, como primera instrucción (la última)."""
    motivos = [d.get("motivo", "") for d in run.decisiones("fase_b")
               if d["tipo"] == "cierre_ciclo" and d.get("ciclo") == ciclo and d.get("accion") == accion]
    return [{"id": "OWNER", "problem": motivos[-1], "owner_disposition": "apply"}] if motivos and motivos[-1] else []


def _pendientes_del_ciclo_anterior(run: Ejecucion, ciclo: int) -> list[dict]:
    return _motivo_del_dueno(run, ciclo, "otro_ciclo") + _condiciones_del_veredicto(run, ciclo)


# --- pasos deterministas ----------------------------------------------------------------------
def texto_completo(run: Ejecucion, version: dict) -> str:
    """Entregable más su registro de cambios: las fuentes de los respaldos viven en el
    registro, y perderlas entre versiones es justo lo que hay que detectar (lección 19)."""
    cambios = run.leer(version["cambios"]) if run.existe(version["cambios"]) else {}
    return run.leer(version["ruta"]) + "\n\nChange register\n" + json.dumps(cambios, ensure_ascii=False, indent=1)


def _verificar_determinista(run: Ejecucion, ciclo: int) -> dict:
    ficha = run.leer("ficha.json")
    actual, anterior = version_actual(run), _anterior(run)
    partes = {k: tuple(v) for k, v in (ficha.get("partes") or {}).items()}
    if run.existe(actual["cambios"]):     # las fuentes con fragmento viven en el registro de cambios
        registrar_fuentes_de_salida(run, run.leer(actual["cambios"]), actual["nombre"], comprobar=False)
    return verificar_version(run, ciclo, actual["nombre"], texto_completo(run, actual),
                             anterior=texto_completo(run, anterior) if anterior else None,
                             partes=partes or None, limites=ficha.get("limites") or None,
                             comprobar_fuentes=comprobacion_activa(run))


def _al_completar(run: Ejecucion, paso: str) -> None:
    """Lo que se hace al recibir todas las respuestas de un paso con modelo."""
    b = estado_b(run)
    ciclo, carpeta = b["ciclo"], _carpeta(b["ciclo"])
    if paso in ("constructor", "correccion", "ultima_pasada"):
        pend = run.estado["pendientes"][nombre_paso(ciclo, paso)]["constructor"]
        nombre = pend["destino_texto"].rsplit("version_", 1)[1].removesuffix(".md")
        origen = {"via": pend.get("via", "manual"), "intentos": pend.get("intentos", 1)}
        version = _registrar_version(run, nombre, pend["destino_texto"], pend["destino"], paso, origen)
        _actualizar_preguntas(run, version)
        _verificar_determinista(run, ciclo)
    elif paso == "ataque":
        datos, avisos = normalizar_ataque(run.leer(f"{carpeta}/ataque.json"))
        run.escribir(f"{carpeta}/ataque.json", datos)
        for a in avisos:
            _anotar_aviso(run, f"Ataque del ciclo {ciclo}: {a}")
        registrar_fuentes_de_salida(run, datos, f"ataque_ciclo_{ciclo}")
    elif paso == "agrupacion":
        _consolidar_miradas(run, ciclo)
    elif paso == "arbitraje":
        ruta = f"{carpeta}/tarjetas.json"
        tarjetas = normalizar_tarjetas(run.leer(ruta), run.leer(f"{carpeta}/ataque.json"))
        tarjetas["cards"] = [t for t in tarjetas["cards"] if t.get("origen") != "miradas"] + tarjetas_de_miradas(run, ciclo)
        run.escribir(ruta, tarjetas)
    elif paso in PASOS_AFIRMACIONES:
        actual = version_actual(run)
        r = f"{carpeta}/verificador_claims_{actual['nombre']}.json"
        if run.existe(r):   # fuentes que el verificador encontró en el texto, con su fragmento
            from tresia.calculo.afirmaciones import depurar
            datos_claims = run.leer(r)
            if "engine_cleanup" not in datos_claims:      # referencias internas y posturas repetidas (§3)
                depurar(datos_claims)
                run.escribir(r, datos_claims)
            registrar_fuentes_de_salida(run, datos_claims, f"afirmaciones:{actual['nombre']}")
            aplicar_comprobacion_a_afirmaciones(run, r)
            if faltan := anotar_citas(run, r, run.leer(actual["ruta"])):
                _anotar_aviso(run, f"Afirmaciones de {actual['nombre']}: {faltan} citas no están literalmente en el "
                                   "texto; se muestran como no localizadas.")


SIGUIENTE = {
    "constructor": "verificacion", "verificacion": "ataque", "ataque": "verificacion_ataque",
    "verificacion_ataque": "agrupacion", "agrupacion": "arbitraje", "arbitraje": "disposiciones",
    "disposiciones": "correccion",
    "correccion": "verificacion_correccion", "verificacion_correccion": "veredicto", "veredicto": "adopcion",
    "ultima_pasada": "verificacion_final", "verificacion_final": "veredicto_final", "veredicto_final": "adopcion",
}


@dataclass
class EstadoB:
    ciclo: int
    paso: str
    espera: str | None           # "respuestas" | "dueno" | None (fase B terminada)
    detalle: str = ""


def avanzar_fase_b(run: Ejecucion, recursos=None) -> EstadoB:
    """Avanza todo lo posible. Se detiene cuando faltan respuestas (modo manual o
    modelos caídos) o cuando hace falta una decisión del dueño."""
    from tresia.motor.llamadas import ejecutar_paso
    while True:
        b = estado_b(run)
        ciclo, paso = b["ciclo"], b["paso"]
        if paso == "adoptada":
            return EstadoB(ciclo, paso, None, "Versión adoptada por el dueño.")
        if paso in PASOS_CON_MODELO:
            np = nombre_paso(ciclo, paso)
            if not manual.paso_preparado(run, np):
                _preparar(run, paso)
            if recursos is not None and not manual.paso_completo(run, np):
                ejecutar_paso(run, np, recursos)
            if not manual.paso_completo(run, np):
                faltan = manual.ranuras_sin_respuesta(run, np)
                return EstadoB(ciclo, paso, "respuestas", f"Faltan respuestas: {', '.join(faltan)}.")
            _al_completar(run, paso)
            siguiente = SIGUIENTE[paso]
            if paso == "veredicto":
                with run.cerrojo:      # qué versión juzgaron los evaluadores
                    b.setdefault("veredicto_de", {})[str(ciclo)] = version_actual(run)["nombre"]
                    run.guardar()
            if paso == "veredicto" and b.get("pasada_final") and ciclo == _primer_ciclo_derivado(run):
                siguiente = "ultima_pasada"      # ciclo derivado: la pasada final va sin preguntar (addendum §1.1)
                _olvidar_ultima_pasada(run, ciclo)
            _ir_a(run, siguiente)
        elif paso == "verificacion_ataque":
            _ir_a(run, SIGUIENTE[paso])     # las fuentes del ataque ya se registraron al recibirlo
        elif paso == "agrupacion":
            # Con el verificador solo si alguna mirada tiene hallazgos de dos revisores o más.
            np = nombre_paso(ciclo, paso)
            if not manual.paso_preparado(run, np):
                _preparar(run, paso)
            if manual.paso_preparado(run, np):
                if recursos is not None and not manual.paso_completo(run, np):
                    ejecutar_paso(run, np, recursos)
                if not manual.paso_completo(run, np):
                    faltan = manual.ranuras_sin_respuesta(run, np)
                    return EstadoB(ciclo, paso, "respuestas", f"Faltan respuestas: {', '.join(faltan)}.")
            _al_completar(run, paso)
            _ir_a(run, SIGUIENTE[paso])
        elif paso == "disposiciones":
            tarjetas = run.leer(f"{_carpeta(ciclo)}/tarjetas.json")["cards"]
            disp = run.leer(f"{_carpeta(ciclo)}/disposiciones.json") if run.existe(f"{_carpeta(ciclo)}/disposiciones.json") else {}
            faltan = [t["finding"] for t in tarjetas if t["finding"] not in disp]
            if faltan:
                run.pedir_aprobacion()
                return EstadoB(ciclo, paso, "dueno", f"Decide las tarjetas: {', '.join(faltan)}.")
            _ir_a(run, SIGUIENTE[paso])
        elif paso == "adopcion":
            run.pedir_aprobacion()
            return EstadoB(ciclo, paso, "dueno", "Adoptar la versión, pedir una última pasada u otro ciclo.")
        else:
            raise RuntimeError(f"Paso desconocido de la fase B: {paso}")


# --- decisiones del dueño ⛔ ----------------------------------------------------------------------
def decidir_tarjetas(run: Ejecucion, decisiones: dict[str, dict] | None = None, usar_por_defecto: bool = False) -> dict:
    """``decisiones``: hallazgo -> {"opcion": etiqueta, "nota": ""}. Con ``usar_por_defecto``,
    las tarjetas sin respuesta toman su valor por defecto y quedan marcadas como tales."""
    ciclo = estado_b(run)["ciclo"]
    ruta = f"{_carpeta(ciclo)}/disposiciones.json"
    disp = run.leer(ruta) if run.existe(ruta) else {}
    for hallazgo, d in (decisiones or {}).items():
        disp[hallazgo] = {"opcion": d["opcion"], "nota": d.get("nota", ""), "origen": "dueno"}
        run.registrar_decision("fase_b", "disposicion", {"ciclo": ciclo, "hallazgo": hallazgo, **d})
    if usar_por_defecto:
        for t in run.leer(f"{_carpeta(ciclo)}/tarjetas.json")["cards"]:
            if t["finding"] not in disp:
                disp[t["finding"]] = {"opcion": t["default"], "nota": "", "origen": "por_defecto"}
                run.registrar_decision("fase_b", "disposicion", {"ciclo": ciclo, "hallazgo": t["finding"],
                                                                 "opcion": t["default"], "por_defecto": True})
    run.escribir(ruta, disp)
    return disp


def _olvidar_ultima_pasada(run: Ejecucion, ciclo: int) -> None:
    """Cada última pasada rehace sus tres pasos: si no, la segunda reutilizaría las
    afirmaciones y los veredictos de la primera."""
    for p in PASOS_ULTIMA_PASADA:
        run.estado["pendientes"].pop(nombre_paso(ciclo, p), None)


def decidir_cierre_ciclo(run: Ejecucion, accion: str, motivo: str = "") -> EstadoB:
    """⛔ Al final del ciclo: «adoptar», «ultima_pasada» u «otro_ciclo»."""
    if accion not in ACCIONES_CIERRE:
        raise ValueError(f"Acción no válida: {accion}. Usa {', '.join(ACCIONES_CIERRE)}.")
    motivo = (motivo or "").strip()
    if not motivo:
        raise ValueError("Escribe el motivo de la decisión: queda en el registro y en el informe.")
    b = estado_b(run)
    if b["paso"] != "adopcion":
        raise RuntimeError("El ciclo todavía no ha llegado a la adopción.")
    ciclo = b["ciclo"]
    run.registrar_decision("fase_b", "cierre_ciclo", {"ciclo": ciclo, "accion": accion, "motivo": motivo})
    with run.cerrojo:
        if accion == "adoptar":
            b["paso"] = "adoptada"
            b["version_adoptada"] = version_actual(run)["nombre"]
        elif accion == "ultima_pasada":
            b["paso"] = "ultima_pasada"
            _olvidar_ultima_pasada(run, ciclo)
        else:
            b["ciclo"] = ciclo + 1
            b["paso"] = "constructor"
        run.estado["fases"][run.fase_actual] = "en_curso"
        run.guardar()
    if accion == "adoptar":
        run.aprobar(f"Versión {b['version_adoptada']} adoptada. {motivo}".strip())
    return EstadoB(b["ciclo"], b["paso"], None if accion == "adoptar" else "respuestas")
