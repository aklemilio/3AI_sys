"""Estado de una ejecución en disco (SPEC §4 y §10).

Una carpeta por ejecución con ``run.json`` (estado y configuración) y los
artefactos de cada fase en JSON o Markdown. Todo se reescribe en el momento,
así que la ejecución se puede cerrar y reanudar en cualquier punto.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import unicodedata
import uuid
from datetime import datetime, timezone
from pathlib import Path

# (clave, nombre legible, necesita aprobación del dueño para cerrarse)
FASES: list[tuple[str, str, bool]] = [
    ("ingesta", "Ingesta de materiales", False),
    ("encuadre", "Encuadre y ficha del caso", True),
    ("investigacion", "Investigación en rondas", False),
    ("linea_base", "Línea base", False),
    ("fase_a", "Fase A: abrir opciones", False),
    ("verificacion_a", "Verificación de la fase A", False),
    ("fusion", "Fusión de opciones", False),
    ("criba", "Criba ciega", False),
    ("agregacion", "Agregación", False),
    ("cartera", "Cartera por regla", True),
    ("fase_b", "Fase B: validar", True),
    ("informe", "Informe y entregable final", True),
]
_CLAVES = [f[0] for f in FASES]
_NECESITA_DUENO = {f[0] for f in FASES if f[2]}

PENDIENTE, EN_CURSO, ESPERA_DUENO, HECHA = "pendiente", "en_curso", "espera_dueno", "hecha"
NO_APLICA = "no_aplica"

# Tipo de encargo (PROPUESTA-H14 §1): qué fases tiene cada uno. Las demás quedan «no aplica».
TIPOS_ENCARGO = {"mejorar": "Mejorar un documento", "explorar": "Explorar opciones"}
FASES_POR_TIPO = {
    "mejorar": [k for k in _CLAVES if k != "investigacion"],
    "explorar": ["ingesta", "encuadre", "investigacion", "informe"],
}


def tipo_encargo(config: dict | None) -> str:
    tipo = (config or {}).get("tipo_encargo", "mejorar")
    return tipo if tipo in FASES_POR_TIPO else "mejorar"


def estados_iniciales(tipo: str) -> dict[str, str]:
    aplica = FASES_POR_TIPO[tipo]
    return {k: (PENDIENTE if k in aplica else NO_APLICA) for k in _CLAVES}


class PuertaCerrada(RuntimeError):
    """Se intentó avanzar sin la aprobación del dueño."""


def _ahora() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _slug(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-zA-Z0-9]+", "-", t).strip("-").lower()[:50] or "ejecucion"


def _escribir_atomico(ruta: Path, contenido: str) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_name(f"{ruta.name}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_text(contenido, encoding="utf-8", newline="\n")
    # En Windows no se puede reemplazar un archivo que otro hilo o proceso está leyendo
    # (la interfaz lee run.json mientras el motor lo escribe): se reintenta un momento.
    for intento in range(50):
        try:
            os.replace(tmp, ruta)
            return
        except PermissionError:
            if intento == 49:
                tmp.unlink(missing_ok=True)
                raise
            time.sleep(0.02 * (1 + intento // 10))


def _leer_con_paciencia(ruta: Path) -> str:
    """Windows niega la lectura en el instante en que otro hilo reemplaza el archivo: se reintenta un momento."""
    for intento in range(20):
        try:
            return ruta.read_text(encoding="utf-8")
        except PermissionError:
            if intento == 19:
                raise
            time.sleep(0.02)


class Ejecucion:
    def __init__(self, carpeta: Path):
        self.carpeta = Path(carpeta)
        self.estado = json.loads(_leer_con_paciencia(self.carpeta / "run.json"))
        # Ejecuciones creadas antes de que existiera una fase: la fase nueva no aplica o está pendiente.
        aplica = FASES_POR_TIPO[tipo_encargo(self.estado.get("config"))]
        for k in _CLAVES:
            self.estado["fases"].setdefault(k, PENDIENTE if k in aplica else NO_APLICA)
        # Las ranuras en paralelo (fase A, criba) comparten el estado: todo cambio va con cerrojo.
        self.cerrojo = threading.RLock()

    # --- creación y persistencia -------------------------------------------------
    @classmethod
    def crear(cls, base: Path, nombre: str, config: dict | None = None) -> "Ejecucion":
        base = Path(base)
        fecha = datetime.now().strftime("%Y%m%d-%H%M%S")
        carpeta = base / f"{fecha}_{_slug(nombre)}"
        carpeta.mkdir(parents=True, exist_ok=False)
        for sub in ("materiales", "faseA", "criba", "faseB", "prompts", "respuestas"):
            (carpeta / sub).mkdir()
        estado = {
            "nombre": nombre,
            "creada": _ahora(),
            "actualizada": _ahora(),
            "fase_actual": _CLAVES[0],
            "fases": estados_iniciales(tipo_encargo(config)),
            "config": config or {},
            "identidades": {},   # ranura ("E1", "S2"...) -> modelo; la interfaz no lo muestra
            "pendientes": {},    # paso -> {ranura: estado} del modo manual
        }
        estado["fases"][_CLAVES[0]] = EN_CURSO
        _escribir_atomico(carpeta / "run.json", json.dumps(estado, ensure_ascii=False, indent=1))
        (carpeta / "decisiones.jsonl").touch()
        return cls(carpeta)

    @classmethod
    def abrir(cls, carpeta: Path) -> "Ejecucion":
        return cls(carpeta)

    def guardar(self) -> None:
        with self.cerrojo:
            self.estado["actualizada"] = _ahora()
            _escribir_atomico(self.carpeta / "run.json", json.dumps(self.estado, ensure_ascii=False, indent=1))

    # --- artefactos -------------------------------------------------------------
    def escribir(self, relativa: str, datos) -> Path:
        ruta = self.carpeta / relativa
        if isinstance(datos, str):
            _escribir_atomico(ruta, datos)
        else:
            _escribir_atomico(ruta, json.dumps(datos, ensure_ascii=False, indent=1))
        return ruta

    def leer(self, relativa: str):
        ruta = self.carpeta / relativa
        texto = ruta.read_text(encoding="utf-8")
        return json.loads(texto) if ruta.suffix == ".json" else texto

    def existe(self, relativa: str) -> bool:
        return (self.carpeta / relativa).exists()

    def actualizar_metricas(self, fase: str, metricas: dict) -> None:
        with self.cerrojo:
            todas = self.leer("metricas.json") if self.existe("metricas.json") else {}
            todas[fase] = metricas
            self.escribir("metricas.json", todas)

    # --- decisiones del dueño ---------------------------------------------------
    def registrar_decision(self, fase: str, tipo: str, contenido: dict, origen: str = "dueno") -> dict:
        entrada = {"fecha": _ahora(), "fase": fase, "tipo": tipo, "origen": origen, **contenido}
        with self.cerrojo, open(self.carpeta / "decisiones.jsonl", "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(entrada, ensure_ascii=False) + "\n")
        return entrada

    def decisiones(self, fase: str | None = None) -> list[dict]:
        lineas = (self.carpeta / "decisiones.jsonl").read_text(encoding="utf-8").splitlines()
        todas = [json.loads(l) for l in lineas if l.strip()]
        return [d for d in todas if fase is None or d["fase"] == fase]

    # --- fases ------------------------------------------------------------------
    @property
    def tipo_encargo(self) -> str:
        return tipo_encargo(self.estado.get("config"))

    def fijar_tipo_encargo(self, tipo: str, motivo: str = "") -> None:
        """Solo durante la ingesta: cambia qué fases tiene la ejecución."""
        if tipo not in FASES_POR_TIPO:
            raise ValueError(f"Tipo de encargo desconocido: {tipo!r}")
        if self.fase_actual != "ingesta":
            raise ValueError("El tipo de encargo se elige durante la ingesta.")
        with self.cerrojo:
            self.estado.setdefault("config", {})["tipo_encargo"] = tipo
            self.estado["fases"] = {**estados_iniciales(tipo), "ingesta": self.estado["fases"]["ingesta"]}
            self.guardar()
        self.registrar_decision("ingesta", "tipo_encargo", {"encargo": tipo, "motivo": motivo})

    @property
    def fase_actual(self) -> str:
        return self.estado["fase_actual"]

    def espera_dueno(self) -> bool:
        return self.estado["fases"][self.fase_actual] == ESPERA_DUENO

    def pedir_aprobacion(self) -> None:
        self.estado["fases"][self.fase_actual] = ESPERA_DUENO
        self.guardar()

    def aprobar(self, comentario: str = "") -> None:
        """El dueño aprueba la fase actual (⛔ en la SPEC)."""
        self.registrar_decision(self.fase_actual, "aprobacion", {"comentario": comentario})
        self.estado["fases"][self.fase_actual] = HECHA
        self.guardar()

    def avanzar(self) -> str:
        """Cierra la fase actual y pasa a la siguiente. Las fases con ⛔ no se
        cierran sin una aprobación registrada del dueño."""
        fase = self.fase_actual
        if fase in _NECESITA_DUENO and not any(d["tipo"] == "aprobacion" for d in self.decisiones(fase)):
            self.estado["fases"][fase] = ESPERA_DUENO
            self.guardar()
            raise PuertaCerrada(f"La fase «{dict((k, n) for k, n, _ in FASES)[fase]}» necesita la aprobación del dueño.")
        self.estado["fases"][fase] = HECHA
        aplica = FASES_POR_TIPO[self.tipo_encargo]
        siguientes = [k for k in _CLAVES[_CLAVES.index(fase) + 1:] if k in aplica]
        if siguientes:
            self.estado["fase_actual"] = siguientes[0]
            self.estado["fases"][siguientes[0]] = EN_CURSO
        self.guardar()
        return self.fase_actual

    def ir_a(self, fase: str) -> None:
        """Salta a una fase (para reanudar o probar con datos ya existentes).
        Las fases saltadas quedan marcadas como hechas y se registra el salto."""
        if fase not in _CLAVES:
            raise ValueError(f"Fase desconocida: {fase}")
        destino = _CLAVES.index(fase)
        for k in _CLAVES[:destino]:
            if self.estado["fases"][k] not in (HECHA, NO_APLICA):
                self.estado["fases"][k] = HECHA
        self.estado["fase_actual"] = fase
        self.estado["fases"][fase] = EN_CURSO
        self.registrar_decision(fase, "salto_de_fase", {"destino": fase}, origen="motor")
        self.guardar()
