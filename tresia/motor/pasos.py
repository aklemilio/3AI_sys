"""Pasos del flujo que ya están implementados (hito 1): fusión, criba,
agregación y cartera. Cada paso lee y escribe en la carpeta de la ejecución."""

from __future__ import annotations

from dataclasses import asdict

from tresia.calculo.agregacion import CRITERIOS_POR_DEFECTO, PRIORITARIOS_POR_DEFECTO, agregar
from tresia.calculo.cartera import cartera_por_regla
from tresia.calculo.fusion import comprobar_fusion, indexar_exploradores, normalizar_grupos
from tresia.motor import manual
from tresia.motor.ejecucion import Ejecucion

EXPLORADORES = ["E1", "E2", "E3"]
CRIBADORES = ["S1", "S2", "S3"]


def _ficha(run: Ejecucion) -> dict:
    return run.leer("ficha.json") if run.existe("ficha.json") else {}


def _exploradores(run: Ejecucion) -> dict[str, dict]:
    return {e: run.leer(f"faseA/{e}.json") for e in EXPLORADORES if run.existe(f"faseA/{e}.json")}


def _cribas(run: Ejecucion) -> dict[str, dict]:
    return {s: run.leer(f"criba/{s}.json") for s in CRIBADORES if run.existe(f"criba/{s}.json")}


# --- fusión --------------------------------------------------------------------
def registrar_fusion(run: Ejecucion, grupos) -> dict:
    """Guarda los grupos (del verificador o hechos a mano), los comprueba y
    escribe las métricas. Devuelve el informe; si no es válido, no se avanza."""
    G = normalizar_grupos(grupos)
    run.escribir("grupos.json", G)
    informe = comprobar_fusion(G, _exploradores(run))
    datos = asdict(informe) | {"valido": informe.valido, "errores": informe.errores(), "avisos": informe.avisos()}
    run.actualizar_metricas("fusion", datos)
    return datos


# --- criba ciega ---------------------------------------------------------------
ESTADO_PARA_PAPELES = {"verificada": "verified (fragment found on the page)",
                       "no_coincide": "NOT verified (fragment not found on the page)",
                       "inaccesible": "NOT verified (page inaccessible)", "sin_fragmento": "NOT verifiable (no fragment)"}


def opciones_para_criba(grupos: dict, exploradores: dict[str, dict], registro: dict | None = None) -> list[dict]:
    """Lista ciega para los cribadores: sin explorador ni ids de la fase A. Con
    ``registro``, cada opción lleva lo que el motor comprobó de sus fuentes."""
    from tresia.calculo import fuentes as F
    opciones = indexar_exploradores(exploradores)
    salida = []
    for gid, g in normalizar_grupos(grupos).items():
        miembros = [opciones[m] for m in g["members"] if m in opciones]
        if not miembros:
            continue
        principal = miembros[0]
        opcion = {
            "id": gid,
            "name": g["name"],
            "description": principal.get("description", ""),
            "variants": [m["name"] for m in miembros[1:]],
            "depends_on_ai": any(m.get("depends_on_ai") for m in miembros),
            "main_risk": principal.get("what_would_make_it_fail", ""),
        }
        if registro:
            comprobadas = []
            for f in F.fuentes_de(miembros):
                e = registro.get(F.clave(f["url"], f["fragmento"]))
                if e and e["estado"] in ESTADO_PARA_PAPELES:
                    comprobadas.append({"claim": f["afirmacion"][:200], "url": f["url"],
                                        "engine_check": ESTADO_PARA_PAPELES[e["estado"]]})
            if comprobadas:
                opcion["sources_checked_by_engine"] = comprobadas
        salida.append(opcion)
    return salida


def preparar_criba(run: Ejecucion) -> dict[str, str]:
    ficha = _ficha(run)
    criterios = ficha.get("criterios_criba") or {c: "" for c in CRITERIOS_POR_DEFECTO}
    entradas = {
        "objective": ficha.get("objetivo", ""),
        "priority_groups": ficha.get("destinatarios", ""),
        "known_facts": ficha.get("hechos_conocidos") or [],
        "criteria": criterios,
        "options": opciones_para_criba(run.leer("grupos.json"), _exploradores(run),
                                       run.leer("fuentes.json") if run.existe("fuentes.json") else None),
    }
    from tresia.motor.llamadas import asignacion_ciega
    asignacion = asignacion_ciega(run, "criba", CRIBADORES)
    return {s: manual.preparar_ficha(run, "criba", s, "screener", entradas, f"criba/{s}.json",
                                     asignado=asignacion[s]) for s in CRIBADORES}


# --- agregación ----------------------------------------------------------------
def agregar_criba(run: Ejecucion) -> dict:
    ficha = _ficha(run)
    criterios = list((ficha.get("criterios_criba") or {c: "" for c in CRITERIOS_POR_DEFECTO}).keys())
    prioritarios = ficha.get("criterios_prioritarios") or PRIORITARIOS_POR_DEFECTO
    r = agregar(run.leer("grupos.json"), _exploradores(run), _cribas(run), criterios, prioritarios)
    run.escribir("ranking.json", r.ranking)
    if r.eliminadas:
        run.escribir("criba/eliminadas.json", r.eliminadas)
    nuevas = [dict(o, propuesta_por=s) for s, c in _cribas(run).items() for o in c.get("new_options", [])]
    run.escribir("criba/opciones_nuevas.json", nuevas)
    metricas = {
        "opciones_evaluadas": len(r.ranking) + len(r.eliminadas),
        "eliminadas": len(r.eliminadas),
        "votos_fatales": r.votos_fatales,
        "con_desacuerdo": sum(bool(f["dis"]) for f in r.ranking),
        "opciones_nuevas_propuestas": len(nuevas),
        "evaluaciones_incompletas": r.incompletas,
    }
    run.actualizar_metricas("agregacion", metricas)
    return metricas


# --- cobertura comprobada (ADDENDUM-prueba3 §1.6) ---------------------------------
PASO_COBERTURA = "cobertura"
COBERTURA_MODELO = "cartera/cobertura_verificador.json"
ESTADO_COBERTURA = {"yes": "sí", "partial": "parcial", "no": "no"}


def etiquetas_por_comprobar(run: Ejecucion) -> list[dict]:
    """Las opciones del ranking que algún explorador etiquetó con un «tiene que cubrir»
    de la ficha, con su descripción, para que el verificador confirme cada etiqueta."""
    from tresia.calculo.fusion import indexar_exploradores, normalizar_grupos
    from tresia.calculo.cartera import etiquetada
    from tresia.motor.encuadre import cobertura
    items = cobertura(_ficha(run))
    if not items or not run.existe("ranking.json"):
        return []
    grupos = normalizar_grupos(run.leer("grupos.json"))
    opciones = indexar_exploradores(_exploradores(run))
    salida = []
    for fila in run.leer("ranking.json"):
        suyos = [i for i in items if etiquetada(fila, i)]
        if not suyos:
            continue
        miembros = grupos.get(fila["id"], {}).get("members", [])
        descripcion = " / ".join(dict.fromkeys(opciones[m].get("description", "") for m in miembros if m in opciones))
        salida.append({"id": fila["id"], "name": fila["name"], "description": descripcion[:1200], "covers": suyos})
    return salida


def preparar_cobertura(run: Ejecucion) -> dict[str, str]:
    from tresia.motor.encuadre import cobertura
    ficha = _ficha(run)
    entradas = {"objective": ficha.get("objetivo", ""), "must_cover": cobertura(ficha),
                "options": etiquetas_por_comprobar(run)}
    return {"verificador": manual.preparar_ficha(run, PASO_COBERTURA, "verificador", "verifier", entradas,
                                                  COBERTURA_MODELO, tarea="coverage-check", asignado="verificador")}


def comprobaciones_de_cobertura(run: Ejecucion) -> dict | None:
    """``{clave: estado}`` de lo que confirmó el verificador; ``None`` si no hubo comprobación
    (casos anteriores al hito 11 o sin «tiene que cubrir»): entonces cuentan las etiquetas."""
    from tresia.calculo.cartera import clave_comprobacion
    if not run.existe(COBERTURA_MODELO):
        return None
    return {clave_comprobacion(c["option"], c["item"]): c["status"]
            for c in run.leer(COBERTURA_MODELO).get("checks", [])}


def detalle_de_cobertura(run: Ejecucion) -> list[dict]:
    """Cada etiqueta con lo que dijo el verificador y por qué, para la pantalla y el informe."""
    if not run.existe(COBERTURA_MODELO):
        return []
    return [{"opcion": c["option"], "item": c["item"], "estado": ESTADO_COBERTURA.get(c["status"], c["status"]),
             "por_que": c.get("why", "")} for c in run.leer(COBERTURA_MODELO).get("checks", [])]


# --- cartera -------------------------------------------------------------------
def proponer_cartera(run: Ejecucion, n: int | None = None, combinaciones: list[dict] | None = None) -> dict:
    """Aplica la regla y deja la cartera esperando al dueño (⛔)."""
    ficha = _ficha(run)
    n = n or ficha.get("cartera_n", 10)
    etapas = ficha.get("etapas", [])
    prioritarios = ficha.get("criterios_prioritarios") or PRIORITARIOS_POR_DEFECTO
    decisiones = run.decisiones("cartera")
    anadir = [i for d in decisiones if d["tipo"] == "anadir" for i in d["ids"]]
    quitar = [i for d in decisiones if d["tipo"] == "quitar" for i in d["ids"]]
    from tresia.calculo.cartera import combinaciones_de_cribadores
    from tresia.motor.encuadre import cobertura
    nuevas = run.leer("criba/opciones_nuevas.json") if run.existe("criba/opciones_nuevas.json") else []
    de_cribadores, estado_nuevas = combinaciones_de_cribadores(nuevas)
    cartera = cartera_por_regla(run.leer("ranking.json"), n, etapas, prioritarios,
                                (combinaciones or []) + de_cribadores, anadir, quitar,
                                cobertura(ficha), comprobaciones_de_cobertura(run))
    cartera["nuevas_de_cribadores"] = estado_nuevas
    # El motivo del dueño acompaña a cada opción que añadió o quitó, completo (addendum §2).
    motivos = {(d["tipo"], i): d.get("motivo", "") for d in decisiones if d["tipo"] in ("anadir", "quitar")
               for i in d["ids"]}
    for lista, tipo in ((cartera["seleccion"], "anadir"), (cartera["archivo"], "quitar")):
        for x in lista:
            if x["origen"] == "dueno" and motivos.get((tipo, x["id"])):
                x["motivo"] = f"{x['motivo']}: {motivos[(tipo, x['id'])]}"
    run.escribir("cartera.json", cartera)
    sel = cartera["seleccion"]
    ranking = {f["id"]: f for f in run.leer("ranking.json")}
    run.actualizar_metricas("cartera", {
        "seleccionadas": len(sel),
        "por_origen": {o: sum(s["origen"] == o for s in sel) for o in dict.fromkeys(s["origen"] for s in sel)},
        "nuevas_frente_a_linea_base": sum(ranking.get(s["id"], {}).get("new", False) for s in sel),
        "archivadas": len(cartera["archivo"]),
        "tiene_que_cubrir_sin_opcion": [c["item"] for c in cartera["cobertura"] if not c["por"]],
    })
    return cartera


def decidir_cartera(run: Ejecucion, anadir: list[str] = (), quitar: list[str] = (), motivo: str = "") -> dict:
    """Decisión del dueño sobre la cartera: prevalece y queda marcada."""
    if anadir:
        run.registrar_decision("cartera", "anadir", {"ids": list(anadir), "motivo": motivo})
    if quitar:
        run.registrar_decision("cartera", "quitar", {"ids": list(quitar), "motivo": motivo})
    return proponer_cartera(run)
