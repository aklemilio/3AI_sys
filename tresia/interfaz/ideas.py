"""Sección «Ideas» (PROPUESTA-SSB131, entrega 2): preparar una idea antes del consejo.

Pantallas: la lista de ideas y, por cada una, la conversación con el entrevistador, el
panel de apartados, la ficha editable y el botón «Lanzar al consejo». Las reglas las
aplica el motor (``tresia.motor.preparacion``); aquí solo se pintan y se recogen.
"""

from __future__ import annotations

import re
import traceback
from pathlib import Path
from typing import Callable

from tresia import adaptadores, perfiles
from tresia.adaptadores import Adaptador
from tresia.interfaz.trabajo import Trabajos
from tresia.motor import anonimizacion, claridad, modelos
from tresia.motor import preparacion as P

_ID = re.compile(r"[\w.-]{1,120}")
ERROR = "interfaz.json"            # por qué falló el último turno, si falló
FILAS_SUPUESTOS = 5                # la ficha pide de 3 a 5; siempre queda al menos una fila libre
SEMAFORO = {P.FALTA: "falta", P.VAGO: "vago", P.SUFICIENTE: "suficiente",
            P.DESCONOCIDO: "declarado", P.NO_APLICA: "declarado", P.ABIERTO: "abierto"}


class TrabajosIdea(Trabajos):
    """Un turno del entrevistador, o la prueba de claridad, en segundo plano por idea."""

    def __init__(self, entrevistador, segundo_modelo):
        super().__init__(entrevistador)
        self.segundo_modelo = segundo_modelo

    def _correr(self, carpeta: Path) -> None:
        idea = P.Idea.abrir(carpeta)
        if idea.estado.get("claridad_pendiente"):
            try:
                claridad.probar(idea, self.segundo_modelo(idea))
            except Exception as e:
                idea.escribir("interfaz_error.txt", traceback.format_exc())
                claridad.anotar_fallo(idea, f"{type(e).__name__}: {e}")
            return
        try:
            r = P.ejecutar_turno(idea, self.recursos_para(idea))
            error = "" if r.ok else "; ".join(r.errores[:5])
        except Exception as e:     # se muestra en pantalla; el detalle queda en disco
            idea.escribir("interfaz_error.txt", traceback.format_exc())
            error = f"{type(e).__name__}: {e}"
        idea.escribir(ERROR, {"error": error})


class Ideas:
    def __init__(self, base: Path, perfil: dict | None, entrevistador: Callable[[str], Adaptador] | None = None,
                 catalogo: dict | None = None, segundo_modelo: Callable[[], Adaptador] | None = None):
        self.base, self.perfil = Path(base), perfil
        self._entrevistador, self.catalogo = entrevistador, catalogo or {}
        self._segundo_modelo = segundo_modelo
        self.trabajos = TrabajosIdea(lambda idea: self.entrevistador(idea.estado.get("nivel", "normal"),
                                                                    idea.estado.get("entrevistador", "")),
                                     self.segundo_modelo)
        self.motivo = ""
        if entrevistador is None:
            try:
                P.definicion_entrevistador(perfil or {})
            except ValueError as e:
                self.motivo = str(e) if perfil else "No hay perfil de modelos."

    def elegibles(self) -> list:
        """Los que pueden entrevistar: en la nube y disponibles en esta instalación."""
        return [m for m in self.catalogo.values() if not m.local and modelos.disponible(m)[0]]

    def entrevistador(self, nivel: str, elegido: str = "") -> Adaptador:
        if self._entrevistador:
            return self._entrevistador(nivel)
        if elegido:
            if elegido not in self.catalogo:
                raise ValueError(f"El entrevistador elegido («{elegido}») ya no está en el catálogo.")
            return adaptadores.crear(self.catalogo[elegido].definicion)
        return adaptadores.crear(P.definicion_entrevistador(perfiles.aplicar_nivel(self.perfil or {}, nivel)))

    # --- prueba de claridad: siempre otro modelo que el entrevistador ---
    def _quien_entrevista(self, idea: P.Idea) -> tuple[str, str]:
        """(identidad, familia) del entrevistador de esta idea."""
        m = self.catalogo.get(idea.estado.get("entrevistador", ""))
        if not m:
            d = P.definicion_entrevistador(perfiles.aplicar_nivel(self.perfil or {}, idea.estado.get("nivel", "normal")))
            m = self.catalogo.get(modelos._buscar(self.catalogo, d) or "")
            if not m:
                return perfiles.identidad(d), ""
        return m.identidad, m.familia

    def para_claridad(self, idea: P.Idea) -> list:
        """Los que pueden hacer la prueba, el recomendado primero: de otra familia que el
        entrevistador y, entre ellos, los del nivel de la idea."""
        if not self.catalogo or self.motivo:
            return []
        identidad, familia = self._quien_entrevista(idea)
        nivel = idea.estado.get("nivel", "normal")
        del_nivel = modelos.por_defecto(self.perfil, self.catalogo,
                                        nivel if nivel in perfiles.niveles_disponibles(self.perfil) else "normal")["consejo"]
        otros = [m for m in self.elegibles() if m.identidad != identidad]
        return sorted(otros, key=lambda m: (m.familia == familia, m.id not in del_nivel, m.coste == "alto"))

    def segundo_modelo(self, idea: P.Idea) -> Adaptador:
        if self._segundo_modelo:
            return self._segundo_modelo()
        opciones = self.para_claridad(idea)
        elegido = idea.estado.get("claridad_modelo", "")
        m = next((x for x in opciones if x.id == elegido), None) if elegido else next(iter(opciones), None)
        if not m:
            raise ValueError("Ese modelo ya no está disponible para la prueba de claridad." if elegido
                             else "No hay otro modelo disponible para la prueba de claridad.")
        return adaptadores.crear(m.definicion)

    def comprobar_segundo_modelo(self, idea: P.Idea, elegido: str) -> str:
        """Un aviso si se puede pero no conviene; ValueError, con propuesta, si no se puede."""
        if self._segundo_modelo:
            return ""
        opciones = self.para_claridad(idea)
        if not opciones:
            raise ValueError("La prueba de claridad necesita un segundo modelo en la nube, distinto del entrevistador, "
                             "y no hay ninguno disponible en esta instalación.")
        if not elegido:
            return ""
        m = next((x for x in opciones if x.id == elegido), None)
        if not m:
            raise ValueError("La prueba de claridad la tiene que hacer un modelo disponible y distinto del entrevistador. "
                             f"Propuesta: «{opciones[0].nombre}».")
        familia = self._quien_entrevista(idea)[1]
        if m.familia == familia and opciones[0].familia != familia:
            return (f"«{m.nombre}» es de la misma familia que el entrevistador y puede entender lo mismo que él. "
                    f"De otra familia tienes «{opciones[0].nombre}».")
        return ""

    def carpeta(self, ident: str) -> Path | None:
        if not _ID.fullmatch(ident or "") or ident in (".", ".."):
            return None
        c = self.base / ident
        return c if (c / "idea.json").is_file() else None

    def lista(self) -> list[dict]:
        salida = []
        for c in self.base.iterdir() if self.base.is_dir() else []:
            if not (c / "idea.json").is_file():
                continue
            try:
                idea = P.Idea.abrir(c)
            except (OSError, ValueError):
                continue
            estado, _ = P.preparacion_lista(idea)
            salida.append({"id": c.name, "titulo": titulo(idea), "tipo": P.tipos_disponibles().get(idea.tipo, idea.tipo),
                           "aprobada": idea.estado["fase"] == "aprobada", "lista": P.LISTA_LEGIBLE[estado],
                           "clase": estado, "trabajando": self.trabajos.trabajando(c),
                           "lanzamientos": len(idea.estado["lanzamientos"]), "actualizada": idea.estado["actualizada"]})
        return sorted(salida, key=lambda i: i["actualizada"], reverse=True)


def titulo(idea: P.Idea) -> str:
    propio = ((idea.estado["borrador"] or {}).get("title") or "").strip()
    if propio:
        return propio
    texto = " ".join(idea.estado["mensajes"][0]["texto"].split())
    return texto if len(texto) <= 80 else texto[:79].rstrip() + "…"


# --- pantallas ------------------------------------------------------------------------------------
def ver(m, ruta: str):
    a = m.app
    if ruta == "/ideas":
        return m._enviar(200, a.render("ideas.html", ideas=a.ideas.lista(), tipos=P.tipos_disponibles(),
                                       aviso=P.AVISO_PRIVACIDAD, motivo=a.ocultar(a.ideas.motivo), texto="",
                                       niveles=a.niveles, entrevistadores=a.ideas.elegibles(),
                                       mensajes=a.mensajes_de("ideas")))
    r = re.fullmatch(r"/i/([^/]+)/?", ruta)
    if not r or not (carpeta := a.ideas.carpeta(r[1])):
        return m._error(404, "Esa idea no existe.")
    return m._enviar(200, a.render("idea.html", **contexto(a, r[1], P.Idea.abrir(carpeta))))


def contexto(a, ident: str, idea: P.Idea) -> dict:
    trabajando = a.ideas.trabajos.trabajando(idea.carpeta)
    aprobada = idea.estado["fase"] == "aprobada"
    error = idea.leer(ERROR)["error"] if (idea.carpeta / ERROR).exists() else ""
    ficha = P.ficha_desde_borrador(idea)
    filas = ficha["supuestos"] + [{"texto": "", "falso_si": "", "propuesto": False}]
    filas += [{"texto": "", "falso_si": "", "propuesto": False}] * (FILAS_SUPUESTOS - len(filas))
    resumen = P.resumen_estado(idea)
    nombres = {x["id"]: x["nombre"] for x in resumen["apartados"]}
    comunes = {c[0] for c in P.COMUNES}
    return {
        "idea_id": ident, "titulo": titulo(idea), "estado": idea.estado, "trabajando": trabajando,
        "tipo": P.tipos_disponibles().get(idea.tipo, idea.tipo), "tipo_id": idea.tipo,
        "aprobada": aprobada, "error": a.ocultar(error) if error and idea.estado.get("turno_pendiente") else "",
        "turno_pendiente": idea.estado.get("turno_pendiente", False), "resumen": resumen, "semaforo": SEMAFORO,
        "preguntas": [{**p, "nombre": nombres[p["apartado"]], "nucleo": p["apartado"] in P.NUCLEO}
                      for p in resumen["preguntas"]],
        "caminos": [c for c in idea.estado["caminos"] if not c["elegido"]] if not aprobada else [],
        "puede_abrir": bool(idea.estado["turnos"]) and not (aprobada or trabajando or idea.estado.get("turno_pendiente")),
        "puede_rehacer": bool(idea.estado["turnos"]) and not trabajando,
        "ficha": ficha, "filas": filas, "nombres": nombres,
        "adicionales": [x for x in resumen["apartados"] if x["id"] not in comunes],
        "claridad": claridad.resultado(idea) if not aprobada else None,
        "claridad_pendiente": bool(idea.estado.get("claridad_pendiente")),
        "claridad_opciones": a.ideas.para_claridad(idea) if not aprobada else [],
        "claridad_puede": not aprobada and (a.ideas._segundo_modelo is not None or bool(a.ideas.para_claridad(idea))),
        "ficha_md": idea.leer("ficha_idea.md") if aprobada else "",
        "avisos": list(reversed(idea.estado["avisos"])), "aviso": P.AVISO_PRIVACIDAD,
        "lanzamientos": [{**x, "existe": a.carpeta(x["carpeta"]) is not None}
                         for x in reversed(idea.estado["lanzamientos"])],
        "niveles": a.niveles, "sin_recursos": a.recursos is None, "mensajes": a.mensajes_de(f"idea:{ident}"),
    }


# --- formularios ------------------------------------------------------------------------------------
def _lineas(texto: str) -> list[str]:
    return [x.strip() for x in (texto or "").splitlines() if x.strip()]


def ficha_del_formulario(f: dict) -> dict:
    numeros = sorted(int(k[2:]) for k in f if re.fullmatch(r"s_\d{1,3}", k))
    return {
        **({"pedido": f["pedido"]} if "pedido" in f else {}),
        **{k: _lineas(f[k]) for k in ("apuestas", "abierto") if k in f},
        "titulo": f.get("titulo", ""), "problema": f.get("problema", ""), "propuesta": f.get("propuesta", ""),
        "supuestos": [{"texto": f[f"s_{i}"], "falso_si": f.get(f"f_{i}", "")} for i in numeros],
        "restricciones": _lineas(f.get("restricciones", "")), "exito": f.get("exito", ""),
        "fuera_de_alcance": _lineas(f.get("fuera_de_alcance", "")), "ya_probado": _lineas(f.get("ya_probado", "")),
        "adicionales": {k[3:]: v for k, v in f.items() if k.startswith("ad_")},
    }


def _responder(idea: P.Idea, f: dict) -> None:
    respuestas, aparte = {}, []
    for p in idea.estado["preguntas"]:
        texto, marca = f.get(f"r_{p['id']}", "").strip(), f.get(f"m_{p['id']}", "")
        if marca in (P.NO_SE, P.NO_APLICA_RESPUESTA, P.QUE_EXPLORE):
            respuestas[p["id"]] = marca
            if texto:              # «no lo sé, pero sospecho que…»: lo escrito no se pierde
                aparte.append(texto)
        else:
            respuestas[p["id"]] = texto
    P.responder(idea, respuestas, "\n\n".join([*aparte, f.get("libre", "").strip()]),
                [c["id"] for c in idea.estado["caminos"] if f.get(f"c_{c['id']}")])


def _sin_claridad_a_medias(idea: P.Idea) -> None:
    """Si la aplicación se cerró durante la prueba, lo siguiente que se pida es un turno, no la prueba."""
    idea.estado["claridad_pendiente"] = False
    idea.guardar()


def recibir(m, ruta: str, f: dict):
    a = m.app
    if ruta == "/ideas/nueva":
        nivel, elegido = f.get("nivel", "normal"), f.get("entrevistador", "")
        try:
            if elegido and elegido not in {x.id for x in a.ideas.elegibles()}:
                raise ValueError("Ese entrevistador no está disponible. Deja el del nivel o elige otro.")
            if a.ideas.motivo:
                raise ValueError(f"No hay entrevistador: {a.ocultar(a.ideas.motivo)}")
            idea = P.Idea.crear(a.ideas.base, f.get("texto", ""), f.get("tipo_encargo", "validar"),
                                nivel if nivel in a.niveles else "normal", elegido)
        except ValueError as e:
            a.avisar("ideas", "error", str(e))
            return m._ir("/ideas")
        a.ideas.trabajos.lanzar(idea.carpeta)
        return m._ir(f"/i/{idea.carpeta.name}")

    r = re.fullmatch(r"/i/([^/]+)/(responder|avanzar|guardar|abrir|claridad|aprobar|reabrir|rehacer|lanzar)", ruta)
    if not r or not (carpeta := a.ideas.carpeta(r[1])):
        return m._error(404, "Esa idea no existe.")
    ident, accion, buzon = r[1], r[2], f"idea:{r[1]}"
    volver = f"/i/{ident}"
    if a.ideas.trabajos.trabajando(carpeta):
        a.avisar(buzon, "aviso", "Un modelo está leyendo tu idea: espera a que termine.")
        return m._ir(volver)
    idea = P.Idea.abrir(carpeta)
    # Una pestaña vieja no puede pisar lo que cambió en un turno posterior.
    if accion in ("responder", "guardar", "abrir", "claridad", "aprobar") and f.get("turno") != str(idea.estado["turnos"]):
        a.avisar(buzon, "error", "La página era de un turno anterior y no se ha guardado nada. Revisa la versión actual.")
        return m._ir(volver)
    try:
        if accion == "responder":
            _sin_claridad_a_medias(idea)
            _responder(idea, f)
            a.ideas.trabajos.lanzar(carpeta)
        elif accion == "avanzar":
            if not idea.estado.get("turno_pendiente"):
                raise ValueError("No hay ningún turno pendiente.")
            _sin_claridad_a_medias(idea)
            a.ideas.trabajos.lanzar(carpeta)
        elif accion == "guardar":
            P.guardar_ficha(idea, ficha_del_formulario(f))
            a.avisar(buzon, "ok", "Cambios guardados. El entrevistador los tendrá en cuenta en el turno siguiente.")
        elif accion == "claridad":
            P.guardar_ficha(idea, ficha_del_formulario(f))      # se prueba lo que hay en pantalla
            elegido = f.get("claridad_modelo", "")
            aviso = a.ideas.comprobar_segundo_modelo(idea, elegido)
            claridad.pedir(idea, elegido)
            if aviso:
                a.avisar(buzon, "aviso", aviso)
            a.ideas.trabajos.lanzar(carpeta)
        elif accion == "aprobar":
            P.guardar_ficha(idea, ficha_del_formulario(f))      # primero se guarda: un error no pierde los cambios
            P.aprobar_ficha(idea, P.ficha_desde_borrador(idea), f.get("motivo", ""))
            a.avisar(buzon, "ok", "Ficha aprobada. Ya puedes lanzarla al consejo.")
        elif accion == "abrir":
            P.dejar_abierto(idea, f.get("apartado", ""))
            a.avisar(buzon, "ok", "Queda abierto: el consejo buscará varias alternativas.")
        elif accion == "rehacer":
            if a.ideas.motivo:
                raise ValueError(f"No hay entrevistador: {a.ocultar(a.ideas.motivo)}")
            nueva = P.rehacer(idea)
            a.ideas.trabajos.lanzar(nueva.carpeta)
            return m._ir(f"/i/{nueva.carpeta.name}")
        elif accion == "reabrir":
            P.reabrir(idea)
            a.avisar(buzon, "ok", "Vuelves a la conversación. Para lanzar otra vez, aprueba de nuevo la ficha.")
        else:
            return _lanzar(m, idea, f)
    except ValueError as e:
        a.avisar(buzon, "error", str(e))
    return m._ir(volver)


def _lanzar(m, idea: P.Idea, f: dict):
    a = m.app
    modo = "manual" if f.get("modo") == "manual" or a.recursos is None else "automatico"
    nivel = f.get("nivel", "normal")
    run = P.lanzar(idea, a.base, modo, nivel if nivel in a.niveles else "normal", f.get("materiales") == "si")
    # Una idea relanzada en el mismo nivel reutiliza los modelos que elegiste la vez anterior.
    previa = idea.estado.get("modelos")
    vale = bool(previa and a.catalogo and previa["nivel"] == run.estado["config"]["nivel"]
                and not modelos.validar(previa, a.catalogo, run.tipo_encargo)[0])
    a.modelos_de_partida(run, previa if vale else None)
    if f.get("datos_reales") == "anonimizar":
        anonimizacion.marcar(run, True, "Elegido al lanzar la idea")
    abierta = not any(d["tipo"] == "ingesta_cerrada" for d in run.decisiones("ingesta"))
    a.avisar(run.carpeta.name, "ok", "Ejecución creada con la ficha de tu idea. " + (
        "Añade los materiales y cierra la ingesta: la ficha del caso ya viene rellenada." if abierta else
        "La ficha del caso ya viene rellenada: revísala y confírmala para empezar."))
    a.trabajos.lanzar(run.carpeta)
    return m._ir(f"/e/{run.carpeta.name}")
