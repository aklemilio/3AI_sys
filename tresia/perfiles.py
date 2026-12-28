"""Perfiles de modelos: ``perfiles/<nombre>.toml`` más ``<nombre>.local.toml`` encima."""

from __future__ import annotations

import tomllib
from pathlib import Path

from tresia import RAIZ

CARPETA = RAIZ / "perfiles"


def _fusionar(base: dict, encima: dict) -> dict:
    salida = dict(base)
    for k, v in encima.items():
        salida[k] = _fusionar(salida[k], v) if isinstance(v, dict) and isinstance(salida.get(k), dict) else v
    return salida


def cargar(nombre: str = "pc", carpeta: Path = CARPETA) -> dict:
    with open(carpeta / f"{nombre}.toml", "rb") as f:
        perfil = tomllib.load(f)
    local = carpeta / f"{nombre}.local.toml"
    if local.exists():
        with open(local, "rb") as f:
            perfil = _fusionar(perfil, tomllib.load(f))
    perfil["nombre"] = nombre
    return perfil


def cargar_catalogo(carpeta: Path = CARPETA) -> dict:
    """El catálogo de modelos que se pueden elegir, con ``catalogo.local.toml`` encima."""
    catalogo: dict = {}
    for nombre in ("catalogo.toml", "catalogo.local.toml"):
        if (carpeta / nombre).exists():
            with open(carpeta / nombre, "rb") as f:
                catalogo = _fusionar(catalogo, tomllib.load(f))
    return catalogo


NIVELES = {"normal": "Normal", "alto": "Alto"}
# Lo único que un nivel puede cambiar: los modelos de la rotación y el respaldo del verificador.
# El verificador del servidor no cambia (allí hay un solo modelo), pero un nivel puede ponerlo
# detrás del respaldo (``usar_verificador_servidor = false``): el respaldo verifica, sin aviso, y el
# del servidor queda para las tareas que solo admiten un modelo local (anonimización) o si el
# respaldo falla (decisión del dueño, 20 dic 2026: Qwen en «Normal», el respaldo Gemini en «Alto»).
_CAMBIA_UN_NIVEL = ("modelos", "verificador_respaldo")
_OPCIONES_DE_NIVEL = ("descripcion", "usar_verificador_servidor")


def niveles_disponibles(perfil: dict | None) -> list[str]:
    """«normal» siempre; los demás, solo si el perfil los define con algún cambio."""
    definidos = (perfil or {}).get("niveles", {})
    return ["normal"] + [n for n in NIVELES if n != "normal" and definidos.get(n)]


def aplicar_nivel(perfil: dict, nivel: str = "normal") -> dict:
    """El perfil con los cambios de ``[niveles.<nivel>]`` encima. «normal» lo deja igual."""
    if nivel == "normal":
        return perfil
    if nivel not in niveles_disponibles(perfil):
        raise ValueError(f"El perfil no define el nivel «{nivel}».")
    cambios = perfil["niveles"][nivel]
    ajenos = set(cambios) - set(_CAMBIA_UN_NIVEL) - set(_OPCIONES_DE_NIVEL)
    if ajenos:
        raise ValueError(f"El nivel «{nivel}» solo puede cambiar {', '.join(_CAMBIA_UN_NIVEL)} "
                         f"(y usar_verificador_servidor); sobra: {', '.join(sorted(ajenos))}.")
    salida = dict(perfil)
    for clave in _CAMBIA_UN_NIVEL:
        if clave in cambios:
            salida[clave] = _fusionar(perfil.get(clave, {}), cambios[clave])
    if cambios.get("usar_verificador_servidor", True) is False:
        salida["verificador"] = {**perfil.get("verificador", {}), "respaldo_primero": True}
    salida["nivel"] = nivel
    return salida


def aplicar_web(perfil: dict) -> dict:
    """Los modelos de la rotación con su búsqueda web (sección ``[web]``), encima del nivel."""
    web = perfil.get("web", {}).get("modelos", {})
    return {k: _fusionar(d, web.get(k, {})) for k, d in perfil.get("modelos", {}).items()}


def identidad(definicion: dict) -> str:
    """Identidad de un modelo para comprobar que el respaldo no está en la rotación."""
    base = f"{definicion.get('proveedor', '')}:{definicion.get('modelo', '') or definicion.get('ejecutable', '')}"
    extra = definicion.get("argumentos_extra")
    return f"{base}[{' '.join(extra)}]" if extra else base
