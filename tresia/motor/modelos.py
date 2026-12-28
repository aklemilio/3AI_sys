"""Elección de los modelos de una ejecución (PROPUESTA-SSB131 §7 bis).

El dueño elige el conjunto de modelos por papel (los tres del consejo y el verificador);
el motor comprueba las reglas y reparte las letras A, B y C al azar, para que la
evaluación siga siendo a ciegas. La elección queda en ``run.json`` (``config.modelos``)
con los identificadores del catálogo, nunca con direcciones ni claves.

Una regla incumplida siempre viene con una propuesta de arreglo.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Callable, Iterable

from tresia import adaptadores, perfiles
from tresia.motor.ejecucion import Ejecucion, _ahora

LETRAS = ("A", "B", "C")


@dataclass(frozen=True)
class Modelo:
    id: str
    nombre: str
    familia: str
    conexion: str            # de qué modelo del perfil toma ejecutable, clave y búsqueda web
    definicion: dict
    coste: str = ""
    velocidad: str = ""
    web: bool = False        # ¿puede buscar en la web en «Explorar opciones»?

    @property
    def local(self) -> bool:
        return bool(self.definicion.get("local", self.definicion.get("tipo") == "ollama"))

    @property
    def identidad(self) -> str:
        return perfiles.identidad(self.definicion)


def configurable(perfil: dict | None) -> bool:
    """¿El perfil tiene todo lo necesario para elegir? Tres modelos completos y un verificador."""
    m = (perfil or {}).get("modelos", {})
    return all(m.get(x, {}).get("tipo") for x in LETRAS) and bool((perfil or {}).get("verificador", {}).get("tipo"))


def _conexion(perfil: dict, nombre: str) -> dict | None:
    if nombre in LETRAS:
        return perfil["modelos"].get(nombre)
    return perfil.get({"verificador": "verificador", "respaldo": "verificador_respaldo"}.get(nombre, ""))


def catalogo_de(perfil: dict, catalogo: dict | None = None) -> dict[str, Modelo]:
    """Los modelos del catálogo con su definición completa, más los modelos por defecto de
    cada nivel que el catálogo no traiga (así los valores del perfil siempre se pueden marcar)."""
    catalogo = perfiles.cargar_catalogo() if catalogo is None else catalogo
    con_web = perfil.get("web", {}).get("modelos", {})
    salida: dict[str, Modelo] = {}
    for id_, e in catalogo.get("modelos", {}).items():
        base = _conexion(perfil, e.get("conexion", ""))
        if not base:
            continue
        salida[id_] = Modelo(id_, e.get("nombre", id_), e.get("familia", ""), e["conexion"],
                             perfiles._fusionar(base, e.get("cambios", {})), e.get("coste", ""),
                             e.get("velocidad", ""), e["conexion"] in con_web)
    for nivel in perfiles.niveles_disponibles(perfil):
        p = perfiles.aplicar_nivel(perfil, nivel)
        propios = [(x, p["modelos"][x]) for x in LETRAS] + [("verificador", p["verificador"]),
                                                            ("respaldo", p.get("verificador_respaldo"))]
        for conexion, d in propios:
            if not d or _buscar(salida, d):
                continue
            id_ = f"perfil-{nivel}-{conexion.lower()}"
            extra = d.get("argumentos_extra", [])
            en_args = next((b for a, b in zip(extra, extra[1:]) if a in ("-m", "--model")), "")
            nombre = d.get("modelo") or en_args or d.get("proveedor") or conexion
            salida[id_] = Modelo(id_, f"{nombre} (del perfil, nivel {perfiles.NIVELES[nivel]})",
                                 str(d.get("proveedor", "")).capitalize(), conexion, d, web=conexion in con_web)
    return salida


def _buscar(modelos: dict[str, Modelo], definicion: dict) -> str | None:
    ident = perfiles.identidad(definicion)
    return next((m.id for m in modelos.values() if m.identidad == ident
                 and m.local == (definicion.get("tipo") == "ollama")), None)


def por_defecto(perfil: dict, modelos: dict[str, Modelo], nivel: str = "normal") -> dict:
    """La elección que hace el perfil para un nivel: la que aparece marcada."""
    p = perfiles.aplicar_nivel(perfil, nivel)
    consejo = [_buscar(modelos, p["modelos"][x]) for x in LETRAS]
    servidor, respaldo = _buscar(modelos, p["verificador"]), p.get("verificador_respaldo")
    usa_servidor = not p["verificador"].get("respaldo_primero") and disponible(modelos[servidor])[0]
    verificador = servidor if usa_servidor or not respaldo else _buscar(modelos, respaldo)
    return {"nivel": nivel, "consejo": consejo, "verificador": verificador}


def disponible(m: Modelo) -> tuple[bool, str]:
    """¿Está instalado o configurado? Sin llamar a la red: el servidor propio se comprueba al
    usarlo y, si no responde, entra el respaldo."""
    if m.local:
        d = m.definicion
        ok = d.get("habilitado", False) and d.get("url_base") and d.get("modelo")
        return (True, "") if ok else (False, "El servidor propio no está configurado en esta instalación.")
    return adaptadores.crear(m.definicion).disponible()


# --- reglas ----------------------------------------------------------------------------------------
def validar(eleccion: dict, modelos: dict[str, Modelo], tipo_encargo: str,
            esta: Callable[[Modelo], tuple[bool, str]] | None = None) -> tuple[list[str], list[str]]:
    """(errores, avisos). Un error impide guardar y trae su propuesta; un aviso, no."""
    errores, avisos = [], []
    esta = esta or disponible
    explorar = tipo_encargo == "explorar"
    ids = list(dict.fromkeys(eleccion.get("consejo") or []))
    verificador = eleccion.get("verificador") or ""
    for id_ in [*ids, *([verificador] if verificador else [])]:
        if id_ not in modelos:
            return [f"El modelo «{id_}» ya no está en el catálogo. Vuelve a los del nivel y elige de nuevo."], []

    def alternativa(excluir: Iterable[str], consejo: bool = True) -> str:
        usados = {modelos[i].identidad for i in excluir if i in modelos}
        familias = {modelos[i].familia for i in excluir if i in modelos}
        libres = [m for m in modelos.values() if m.identidad not in usados and esta(m)[0]
                  and not (consejo and (m.local or (explorar and not m.web)))]
        libres.sort(key=lambda m: (m.familia in familias, m.coste == "alto"))
        return f" Propuesta: «{libres[0].nombre}»." if libres else ""

    if len(ids) != 3:
        sobran = len(ids) > 3
        errores.append(f"El consejo lleva tres modelos distintos y has marcado {len(ids)}."
                       + (" Quita los que sobran." if sobran else alternativa([*ids, verificador])))
    elif len({modelos[i].identidad for i in ids}) < 3:
        errores.append("Dos de los modelos del consejo son en realidad el mismo." + alternativa([*ids, verificador]))
    for i in ids:
        m = modelos[i]
        if m.local:
            errores.append(f"«{m.nombre}» solo sirve de verificador: su contexto es demasiado corto para el consejo."
                           + alternativa([*ids, verificador]))
        elif explorar and not m.web:
            errores.append(f"«{m.nombre}» no puede buscar en la web y «Explorar opciones» lo necesita."
                           + alternativa([*ids, verificador]))
    if not verificador:
        errores.append("Falta el verificador." + alternativa(ids, consejo=False))
    elif modelos[verificador].identidad in {modelos[i].identidad for i in ids}:
        errores.append(f"«{modelos[verificador].nombre}» está en el consejo y no puede verificar su propio trabajo."
                       + alternativa([*ids, verificador], consejo=False).replace("Propuesta:", "Propuesta de verificador:"))
    for i in dict.fromkeys([*ids, *([verificador] if verificador else [])]):
        ok, motivo = esta(modelos[i])
        if not ok:
            errores.append(f"«{modelos[i].nombre}» no está disponible aquí: {motivo}"
                           + alternativa([*ids, verificador], consejo=i in ids))
    familias = [modelos[i].familia for i in ids]
    if not errores and len(set(familias)) < 3:
        repetida = next(f for f in familias if familias.count(f) > 1)
        avisos.append(f"Hay {familias.count(repetida)} modelos de la familia {repetida}. Se puede, pero tienden a coincidir: "
                      "el valor de las tres IA está en que sean de familias distintas.")
    return errores, avisos


# --- guardar y resolver ------------------------------------------------------------------------------
def se_puede_cambiar(run: Ejecucion) -> bool:
    """Hasta que trabaje el primer modelo del consejo. Después, cambiarlos mezclaría resultados."""
    return (run.fase_actual in ("ingesta", "encuadre")
            and not any(v in LETRAS for v in run.estado.get("identidades", {}).values()))


def asignar(run: Ejecucion, eleccion: dict, modelos: dict[str, Modelo], origen: str = "nivel") -> None:
    """Guarda la elección y reparte las letras al azar. ``origen``: «nivel» (los de siempre) o «dueno»."""
    if not se_puede_cambiar(run):
        raise ValueError("Los modelos se eligen antes de que empiece a trabajar el consejo.")
    ids = list(eleccion["consejo"])
    random.SystemRandom().shuffle(ids)
    v = modelos[eleccion["verificador"]]
    # Los nombres, en orden alfabético: no dicen qué letra es cada uno.
    nombres = sorted(modelos[i].nombre for i in ids)
    with run.cerrojo:
        config = run.estado.setdefault("config", {})
        config["nivel"] = eleccion.get("nivel", "normal")
        config["modelos"] = {"origen": origen, "fecha": _ahora(), "consejo": dict(zip(LETRAS, ids)), "verificador": v.id,
                             "verificador_identidad": v.identidad, "verificador_local": v.local,
                             "nombres": {"consejo": nombres, "verificador": v.nombre}}
        run.guardar()
    if origen == "dueno":
        run.registrar_decision(run.fase_actual, "modelos", {"consejo": ", ".join(nombres), "verificador": v.nombre})


def eleccion_de(run: Ejecucion) -> dict | None:
    """La elección guardada, sin decir qué letra es cada modelo."""
    c = run.estado.get("config", {}).get("modelos")
    if not c:
        return None
    return {"nivel": run.estado["config"].get("nivel", "normal"), "consejo": sorted(c["consejo"].values()),
            "verificador": c["verificador"]}


def perfil_elegido(perfil: dict, elegidos: dict, modelos: dict[str, Modelo]) -> dict:
    """El perfil con los modelos elegidos en sus letras (``elegidos``: ``config.modelos``).
    El verificador del servidor queda siempre detrás: la anonimización solo admite uno local."""
    try:
        consejo = {x: modelos[elegidos["consejo"][x]] for x in LETRAS}
        verificador = modelos[elegidos["verificador"]]
    except KeyError as e:
        raise ValueError(f"el modelo {e} ya no está en el catálogo") from e
    web = perfil.get("web", {}).get("modelos", {})
    salida = {**perfil, "modelos": {x: m.definicion for x, m in consejo.items()},
              "web": {"modelos": {x: web[m.conexion] for x, m in consejo.items() if m.conexion in web}},
              "verificador": {**perfil["verificador"], "respaldo_primero": not verificador.local}}
    if verificador.local:
        usados = {m.identidad for m in consejo.values()}
        respaldos = [perfiles.aplicar_nivel(perfil, n).get("verificador_respaldo")
                     for n in perfiles.niveles_disponibles(perfil)]
        respaldos = [r for r in respaldos if r and perfiles.identidad(r) not in usados]
        salida["verificador"]["respaldo_primero"] = False
        salida["verificador_respaldo"] = respaldos[0] if respaldos else None
    else:
        salida["verificador_respaldo"] = verificador.definicion
    return salida


def seccion_informe(run: Ejecucion) -> list[str]:
    """Trazabilidad: qué modelos trabajaron, sin decir cuál dijo qué."""
    nombres = (run.estado.get("config", {}).get("modelos") or {}).get("nombres")
    if not nombres:
        return []
    return ["## Modelos elegidos", "", f"- Consejo: {'; '.join(nombres['consejo'])}.",
            f"- Verificador: {nombres['verificador']}.", "",
            "El motor repartió los papeles al azar. El informe no dice qué modelo aportó cada cosa.", ""]


# --- estimación de llamadas ----------------------------------------------------------------------------
PANEL_SUPUESTO, CARAS_SUPUESTAS = 5, 4


def estimar(run: Ejecucion) -> dict:
    """Llamadas al consejo, sin contar reintentos. Contrastado con las ejecuciones reales:
    29 en «Explorar» con 3 rondas y 6 especialidades (20 dic 2026)."""
    ficha = run.leer("ficha.json") if run.existe("ficha.json") else {}
    if run.tipo_encargo == "explorar":
        from tresia.motor.exploracion import RONDAS_POR_DEFECTO
        rondas = int(ficha.get("rondas") or RONDAS_POR_DEFECTO)
        panel = len(ficha["panel"]) if ficha else PANEL_SUPUESTO
        total = 1 + 3 * rondas + 3 * panel + 1 + (4 if ficha.get("ambito") == "general" else 0)   # propuestas y resumen
        detalle = f"{rondas} rondas y {panel} especialidades en el panel. Cada especialidad más suma 3; cada ronda, otras 3"
    else:
        caras = len(ficha.get("caras") or []) if ficha else CARAS_SUPUESTAS
        ciclo = 5 + 3 * caras        # constructor, atacante, corrección, dos evaluadores y tres revisiones por cara
        total = 6 + ciclo            # tres exploradores y tres cribadores
        detalle = f"un ciclo de validación y {caras} caras del problema. Cada ciclo más suma unas {ciclo}"
    return {"total": total, "por_modelo": round(total / 3), "detalle": detalle, "supuesto": not ficha}
