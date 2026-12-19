"""Salidas al final del proceso (ADDENDUM-prueba2 §1.1).

Desde el informe (o desde una ejecución ya cerrada) el dueño puede:

1. **Aprobar**: cierra la ejecución (``run.aprobar`` en la fase «informe»).
2. **Otro ciclo de fase B** desde la versión adoptada: atacante → árbitro →
   disposiciones → corrección → veredicto cruzado → pasada final. El ciclo se
   numera a continuación (ciclo 2…) sin borrar los anteriores.
3. **Reabrir desde una fase** (encuadre, línea base, fase A, criba o cartera): se
   reutiliza lo anterior a esa fase y se rehace lo posterior. Desde el encuadre, la
   ficha queda como borrador por confirmar (los materiales se pueden renombrar y
   reetiquetar ahí; ADDENDUM-prueba3 §3).
4. **Reiniciar completo**: los mismos materiales y la ficha como borrador editable.

Las salidas 2–4 crean una ejecución **nueva**: la original no se toca (ni un byte).
El enlace vive solo en la derivada (``deriva_de`` en ``run.json`` y una decisión
«derivacion» con el motivo en su registro). La derivada guarda en ``anterior/``
una copia de la versión adoptada de la original, para comparar al final.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from tresia.motor import consumo
from tresia.motor.ejecucion import _CLAVES, EN_CURSO, FASES, HECHA, NO_APLICA, PENDIENTE, Ejecucion, _ahora

SALIDAS = ("otro_ciclo", "reabrir", "reiniciar")
REABRIBLES = ("encuadre", "linea_base", "fase_a", "criba", "cartera")
NOMBRE_SALIDA = {"otro_ciclo": "otro ciclo de fase B", "reabrir": "reabierta", "reiniciar": "reinicio completo"}
NOMBRE_FASE = {k: n for k, n, _ in FASES}

# Qué deja cada fase en la carpeta (archivos, carpetas y pasos con fichas).
ARCHIVOS = {
    "ingesta": ["materiales", "anonimizacion"],      # con la tabla: no sale del PC
    "encuadre": ["ficha.json", "encuadre"],
    "investigacion": ["investigacion"],
    "linea_base": ["linea_base.json"],
    "fase_a": ["faseA/E1.json", "faseA/E2.json", "faseA/E3.json"],
    "verificacion_a": ["faseA/verificacion.json"],
    "fusion": ["fusion_verificador.json", "grupos.json"],
    "criba": ["criba/S1.json", "criba/S2.json", "criba/S3.json"],
    "agregacion": ["ranking.json", "criba/eliminadas.json", "criba/opciones_nuevas.json"],
    "cartera": ["cartera.json"],
    "fase_b": ["faseB"],
    "informe": [],
}
PASOS = {"encuadre": ["encuadre_asistido"], "fase_a": ["fase_a"], "fusion": ["fusion"], "criba": ["criba"]}
METRICAS = {"fase_a": "verificacion_a", "fusion": "fusion", "agregacion": "agregacion", "cartera": "cartera"}


def _fase_de_paso(paso: str) -> str | None:
    for fase, pasos in PASOS.items():
        if paso in pasos:
            return fase
    if paso.startswith("b") and paso[1:2].isdigit():
        return "fase_b"
    return None


def _fase_de_origen_fuente(origen: str) -> str:
    if origen.startswith("faseA:"):
        return "fase_a"
    if origen.startswith("criba"):
        return "criba"
    return "fase_b"


# --- coste y tiempo acumulados -----------------------------------------------------------------------
def acumulado(run: Ejecucion) -> dict:
    """Coste conocido, tiempo de llamadas y número de llamadas de esta ejecución más
    los de las ejecuciones de las que deriva (copiados al derivar)."""
    propio = {"llamadas": 0, "segundos": 0.0, "coste_usd": 0.0}
    for r in consumo.resumen_por_fase(run):
        propio["llamadas"] += r["llamadas"]
        propio["segundos"] += r["segundos"]
        propio["coste_usd"] += r["coste_usd"]
    previo = (run.estado.get("deriva_de") or {}).get("acumulado") or {"llamadas": 0, "segundos": 0.0, "coste_usd": 0.0}
    return {"esta": {k: round(v, 4) for k, v in propio.items()},
            "anteriores": previo,
            "total": {k: round(propio[k] + previo.get(k, 0), 4) for k in propio}}


# --- derivar -------------------------------------------------------------------------------------------
def _destino(salida: str, desde: str | None) -> str:
    if salida == "otro_ciclo":
        return "fase_b"
    if salida == "reiniciar":
        return "encuadre"
    if desde not in REABRIBLES:
        raise ValueError("Elige desde qué fase reabrir: " + ", ".join(NOMBRE_FASE[f] for f in REABRIBLES) + ".")
    return desde


def _copiar(origen: Path, destino: Path, relativa: str) -> None:
    a, b = origen / relativa, destino / relativa
    if a.is_dir():
        shutil.copytree(a, b, dirs_exist_ok=True)
    elif a.exists():
        b.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(a, b)


def _guardar_anterior(run: Ejecucion, nueva: Ejecucion) -> dict | None:
    """Copia la versión adoptada de la original (y sus afirmaciones y preguntas) en ``anterior/``."""
    b = run.estado.get("fase_b", {})
    nombre = b.get("version_adoptada")
    v = next((x for x in b.get("versiones", []) if x["nombre"] == nombre), None)
    if not v:
        return None
    nueva.escribir("anterior/version.md", run.leer(v["ruta"]))
    claims = f"faseB/ciclo_{v['ciclo']}/verificador_claims_{nombre}.json"
    if run.existe(claims):
        nueva.escribir("anterior/afirmaciones.json", run.leer(claims))
    if run.existe("faseB/preguntas.json"):
        nueva.escribir("anterior/preguntas.json", run.leer("faseB/preguntas.json"))
    return {"version": nombre, "ruta": "anterior/version.md"}


def derivar(run: Ejecucion, salida: str, motivo: str, desde: str | None = None) -> Ejecucion:
    """Crea la ejecución derivada y la deja lista para ``avanzar``. La original no cambia."""
    if salida not in SALIDAS:
        raise ValueError(f"Salida no válida: {salida}.")
    motivo = (motivo or "").strip()
    if not motivo:
        raise ValueError("Escribe el motivo: queda en el registro de la nueva ejecución y se pasa al constructor.")
    if run.fase_actual != "informe":
        raise RuntimeError("Las salidas finales solo están disponibles cuando la ejecución ha llegado al informe.")
    destino = _destino(salida, desde)
    if salida == "otro_ciclo" and not run.estado.get("fase_b", {}).get("version_adoptada"):
        raise RuntimeError("No hay versión adoptada de la que partir.")
    i_destino = _CLAVES.index(destino)
    conservadas = _CLAVES[:i_destino] + (["fase_b"] if salida == "otro_ciclo" else [])

    etiqueta = NOMBRE_SALIDA[salida] + (f" desde {NOMBRE_FASE[destino].lower()}" if salida == "reabrir" else "")
    nueva = Ejecucion.crear(run.carpeta.parent, f"{run.estado['nombre']} ({etiqueta})", dict(run.estado.get("config", {})))

    # Archivos de las fases que se reutilizan (y la ficha como borrador si se reinicia).
    for fase in conservadas + (["encuadre"] if destino == "encuadre" else []):
        for relativa in ARCHIVOS[fase]:
            _copiar(run.carpeta, nueva.carpeta, relativa)
        for paso in [p for p in run.estado.get("pendientes", {}) if _fase_de_paso(p) == fase]:
            for sub in ("prompts", "respuestas"):
                _copiar(run.carpeta, nueva.carpeta, f"{sub}/{paso}")
    anterior = _guardar_anterior(run, nueva)

    # Registro: decisiones de las fases conservadas (la ficha de un reinicio vuelve a confirmarse).
    lineas = [d for d in run.decisiones() if d["fase"] in conservadas and d["tipo"] != "salto_de_fase"]
    with open(nueva.carpeta / "decisiones.jsonl", "w", encoding="utf-8", newline="\n") as f:
        for d in lineas:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")

    # Métricas y fuentes de lo que se conserva.
    if run.existe("metricas.json"):
        nueva.escribir("metricas.json", {k: v for k, v in run.leer("metricas.json").items()
                                         if METRICAS.get(k, k) in conservadas or k in conservadas})
    if run.existe("fuentes.json"):
        registro = {}
        for clave, e in run.leer("fuentes.json").items():
            citada = [c for c in e.get("citada_en", []) if _fase_de_origen_fuente(c) in conservadas]
            if citada:
                registro[clave] = {**e, "citada_en": citada}
        nueva.escribir("fuentes.json", registro)

    acum = acumulado(run)["total"]
    with nueva.cerrojo:
        e = nueva.estado
        for k in _CLAVES:
            if e["fases"].get(k) == NO_APLICA:
                continue
            e["fases"][k] = HECHA if k in conservadas and k != destino else PENDIENTE
        e["fases"][destino] = EN_CURSO
        e["fase_actual"] = destino
        e["pendientes"] = {p: v for p, v in run.estado.get("pendientes", {}).items() if _fase_de_paso(p) in conservadas}
        e["identidades"] = {k: v for k, v in run.estado.get("identidades", {}).items()
                            if _fase_de_paso(k.split(":", 1)[0]) in conservadas}
        e["asignacion"] = {k: v for k, v in run.estado.get("asignacion", {}).items()
                           if _fase_de_paso(k) in conservadas}
        if run.estado.get("verificador_servidor"):
            e["verificador_servidor"] = run.estado["verificador_servidor"]
        if salida == "otro_ciclo":
            b = json.loads(json.dumps(run.estado["fase_b"]))
            adoptada = b.pop("version_adoptada")
            assert b["versiones"][-1]["nombre"] == adoptada, "La versión adoptada es siempre la última."
            b.update(ciclo=b["ciclo"] + 1, paso="ataque", pasada_final=True, parte_de=adoptada)
            e["fase_b"] = b
        e["deriva_de"] = {"carpeta": run.carpeta.name, "nombre": run.estado["nombre"], "salida": salida,
                          "desde": destino, "motivo": motivo, "fecha": _ahora(), "anterior": anterior,
                          "acumulado": acum}
        e["avisos"] = [{"fecha": _ahora(), "texto": f"Ejecución derivada de «{run.estado['nombre']}» "
                                                    f"({etiqueta}). Motivo: {motivo}"}]
        nueva.guardar()
    nueva.registrar_decision(destino, "derivacion", {"de": run.carpeta.name, "salida": salida, "desde": destino,
                                                      "motivo": motivo})
    return nueva
