"""Ventana de configuración: elegir los modelos de una ejecución (PROPUESTA-SSB131 §7 bis).

Es la única pantalla que muestra nombres de modelos antes del informe, y nunca qué letra
o qué papel tiene cada uno. Las reglas las comprueba ``tresia.motor.modelos``.
"""

from __future__ import annotations

import urllib.parse

from tresia import perfiles
from tresia.motor import Ejecucion, modelos
from tresia.motor import preparacion as P
from tresia.motor.llamadas import nivel


def puede(a, run: Ejecucion) -> bool:
    return (bool(a.catalogo) and a.recursos is not None and modelos.se_puede_cambiar(run)
            and run.estado.get("config", {}).get("modo") != "manual")


def ver(m, ident: str, run: Ejecucion):
    a = m.app
    if not puede(a, run):
        a.avisar(ident, "aviso", "Los modelos solo se eligen en modo automático y antes de que empiece el consejo.")
        return m._ir(f"/e/{ident}")
    pedido = urllib.parse.parse_qs(urllib.parse.urlparse(m.path).query).get("nivel", [""])[0]
    if pedido in a.niveles:
        eleccion = modelos.por_defecto(a.perfil, a.catalogo, pedido)
    else:
        eleccion = modelos.eleccion_de(run) or modelos.por_defecto(a.perfil, a.catalogo, nivel(run))
    return _pintar(m, ident, run, eleccion, [])


def _pintar(m, ident: str, run: Ejecucion, eleccion: dict, errores: list[str]):
    a = m.app
    filas = []
    for x in a.catalogo.values():
        ok, motivo = modelos.disponible(x)
        sin_web = run.tipo_encargo == "explorar" and not x.web and not x.local
        filas.append({"m": x, "ok": ok, "motivo": motivo, "consejo": not x.local and not sin_web, "sin_web": sin_web})
    filas.sort(key=lambda x: (x["m"].local, x["m"].familia))
    return m._enviar(200, a.render("modelos.html", id=ident, nombre=run.estado["nombre"], tipo_encargo=run.tipo_encargo,
                                   filas=filas, eleccion=eleccion, errores=errores, estimacion=modelos.estimar(run),
                                   niveles=[(n, perfiles.NIVELES[n]) for n in a.niveles], mensajes=a.mensajes_de(ident)))


def guardar(m, ident: str, run: Ejecucion, f: dict, listas: dict):
    a = m.app
    if not puede(a, run):
        a.avisar(ident, "error", "Los modelos ya no se pueden cambiar: el consejo ha empezado o el modo es manual.")
        return m._ir(f"/e/{ident}")
    nv = f.get("nivel", "normal")
    eleccion = {"nivel": nv if nv in a.niveles else "normal", "consejo": listas.get("consejo", []),
                "verificador": f.get("verificador", "")}
    errores, avisos = modelos.validar(eleccion, a.catalogo, run.tipo_encargo)
    if errores:                       # se vuelve a pintar lo marcado: nada se pierde
        return _pintar(m, ident, run, eleccion, errores)
    modelos.asignar(run, eleccion, a.catalogo, "dueno")
    if run.estado.get("idea") and (c := a.ideas.carpeta(run.estado["idea"]["id"])):
        idea = P.Idea.abrir(c)
        if not a.ideas.trabajos.trabajando(c):
            idea.estado["modelos"] = eleccion
            idea.guardar()
    caros = [a.catalogo[i].nombre for i in eleccion["consejo"] if a.catalogo[i].coste == "alto"]
    if caros:
        avisos.append(f"Coste alto: {', '.join(caros)}. Harán unas {modelos.estimar(run)['por_modelo']} llamadas cada uno.")
    a.avisar(ident, "ok", "Modelos guardados. El motor ha repartido los papeles al azar.")
    for x in avisos:
        a.avisar(ident, "aviso", x)
    return m._ir(f"/e/{ident}")
