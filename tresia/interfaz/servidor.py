"""Servidor local de la interfaz (biblioteca estándar + Jinja2).

Seguridad:
- Solo escucha en 127.0.0.1 y rechaza cabeceras ``Host`` u ``Origin`` de otro sitio
  (así una web abierta en el navegador no puede hablar con la herramienta).
- Todo formulario lleva un código de control que cambia en cada arranque.
- Las plantillas escapan todo el texto de los modelos.
"""

from __future__ import annotations

import hmac
import json
import os
import re
import secrets
import threading
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

from tresia import perfiles
from tresia.interfaz import eleccion as E
from tresia.interfaz import ideas as I
from tresia.interfaz import tarjetas as T
from tresia.interfaz import vistas as V
from tresia.interfaz.trabajo import Trabajos, ultimo_estado
from tresia.motor import Ejecucion, anonimizacion, derivacion, encuadre, fuentes_web, manual, modelos
from tresia.motor.ejecucion import FASES
from tresia.motor.llamadas import Recursos, _anotar_aviso, fijar_nivel, marcar_solo_local, nivel, solo_local

AQUI = Path(__file__).resolve().parent
ESTATICOS = {"estilo.css": "text/css; charset=utf-8", "app.js": "text/javascript; charset=utf-8"}
_ID = re.compile(r"[\w.-]{1,120}")
MAX_CUERPO = 20 * 1024 * 1024


class Aplicacion:
    def __init__(self, base: Path, perfil: dict | None = None, recursos=None, motivo_sin_recursos: str = "",
                 entrevistador=None, catalogo: dict | None = None,
                 claridad=None):
        self.base = Path(base)
        self.base.mkdir(parents=True, exist_ok=True)
        self.token = secrets.token_urlsafe(24)
        # Modelos que se pueden elegir (PROPUESTA-SSB131 §7 bis). Sin un perfil completo, ninguno.
        self.catalogo = modelos.catalogo_de(perfil, catalogo) if modelos.configurable(perfil) else {}
        self.ocultar = V.Ocultador(perfil, [m.definicion for m in self.catalogo.values()])
        self.perfil = perfil
        self.recursos = recursos
        self.motivo_sin_recursos = motivo_sin_recursos
        # Recursos por nivel de los modelos (PROPUESTA-H14 §2); se crean la primera vez que hacen falta.
        self._recursos_nivel = {"normal": recursos}
        self._recursos_elegidos: dict[str, Recursos] = {}
        self.niveles = perfiles.niveles_disponibles(perfil) if recursos is not None else ["normal"]
        self.trabajos = Trabajos(self.recursos_para)
        # Fase 0, «Preparar la idea»: nivel -> modelo entrevistador. Las ideas viven en su propia carpeta.
        self.ideas = I.Ideas(self.base / "ideas", perfil, entrevistador, self.catalogo, claridad)
        self.mensajes: dict[str, list[tuple[str, str]]] = {}
        self._cerrojo = threading.Lock()
        self.puerto = 0
        self.env = Environment(loader=FileSystemLoader(AQUI / "plantillas"), autoescape=select_autoescape(["html"]),
                               trim_blocks=True, lstrip_blocks=True)
        self.env.filters["md"] = lambda t: Markup(V.md_a_html(t or ""))
        self.env.filters["oculto"] = lambda t: self.ocultar(t or "")
        self.env.filters["fase"] = lambda k: V.NOMBRE_FASE.get(k, k)
        self.env.filters["fecha"] = lambda f: (f or "")[:16].replace("T", " ")
        self.env.globals.update(etiquetas=V.ETIQUETAS, nombre_ranura=V.nombre_ranura, sirve=T.SIRVE)

    # --- recursos y estado ------------------------------------------------------------------
    def recursos_para(self, run: Ejecucion):
        if run.estado.get("config", {}).get("modo") == "manual" or self.recursos is None:
            return None
        nv = nivel(run)
        if elegidos := run.estado["config"].get("modelos"):
            return self._recursos_de(run, elegidos, nv)
        with self._cerrojo:
            if nv not in self._recursos_nivel:
                try:
                    self._recursos_nivel[nv] = Recursos.desde_perfil(self.perfil, nv)
                except Exception as e:
                    # Nunca se baja de nivel en silencio: sin sus modelos, las fichas quedan para el modo manual.
                    _anotar_aviso(run, f"No se pudieron preparar los modelos del nivel «{perfiles.NIVELES.get(nv, nv)}»: {e}. "
                                       "Las fichas quedan para el modo manual.")
                    return None
            return self._recursos_nivel[nv]

    def _recursos_de(self, run: Ejecucion, elegidos: dict, nv: str):
        clave = json.dumps([elegidos["consejo"], elegidos["verificador"], nv], sort_keys=True)
        with self._cerrojo:
            if clave not in self._recursos_elegidos:
                try:
                    r = Recursos.desde_perfil(modelos.perfil_elegido(self.perfil, elegidos, self.catalogo))
                    r.nivel = nv
                    self._recursos_elegidos[clave] = r
                except Exception as e:      # nunca se cambia de modelo en silencio
                    _anotar_aviso(run, f"No se pudieron preparar los modelos elegidos: {e}. "
                                       "Las fichas quedan para el modo manual.")
                    return None
            return self._recursos_elegidos[clave]

    def modelos_de_partida(self, run: Ejecucion, eleccion: dict | None = None) -> None:
        """Al arrancar se fijan los modelos y se reparten las letras: los del nivel, o ``eleccion``."""
        if self.catalogo and self.recursos is not None and run.estado["config"].get("modo") != "manual" \
                and not run.estado["config"].get("modelos") and modelos.se_puede_cambiar(run):
            origen = "dueno" if eleccion else "nivel"
            modelos.asignar(run, eleccion or modelos.por_defecto(self.perfil, self.catalogo, nivel(run)),
                            self.catalogo, origen)

    def carpeta(self, ident: str) -> Path | None:
        if not _ID.fullmatch(ident or "") or ident in (".", ".."):
            return None
        c = self.base / ident
        return c if (c / "run.json").is_file() else None

    def avisar(self, ident: str, tipo: str, texto: str) -> None:
        with self._cerrojo:
            self.mensajes.setdefault(ident, []).append((tipo, texto))

    def mensajes_de(self, ident: str) -> list[tuple[str, str]]:
        with self._cerrojo:
            return self.mensajes.pop(ident, [])

    def render(self, plantilla: str, **ctx) -> str:
        return self.env.get_template(plantilla).render(token=self.token, **ctx)

    def ejecuciones(self) -> list[dict]:
        salida = []
        for c in self.base.iterdir():
            if not (c / "run.json").is_file():
                continue
            try:
                run = Ejecucion.abrir(c)
            except (OSError, ValueError):
                continue
            ui = ultimo_estado(run)
            espera = run.espera_dueno() or (ui.get("estado") or {}).get("espera") == "dueno"
            salida.append({"id": c.name, "nombre": run.estado["nombre"], "fase": V.NOMBRE_FASE[run.fase_actual],
                           "espera_dueno": espera, "trabajando": self.trabajos.trabajando(c),
                           "respuestas": (ui.get("estado") or {}).get("espera") == "respuestas",
                           "terminada": bool((ui.get("estado") or {}).get("terminada")),
                           "actualizada": run.estado.get("actualizada", ""),
                           "modo": run.estado.get("config", {}).get("modo", "automatico")})
        return sorted(salida, key=lambda e: e["actualizada"], reverse=True)

    def pendientes(self, run: Ejecucion) -> list[dict]:
        return [{"paso": paso, "ranura": r, "nombre": V.nombre_ranura(paso, r),
                 "estado": V.ESTADO_RANURA.get(p["estado"], p["estado"])}
                for paso, ranuras in run.estado.get("pendientes", {}).items()
                for r, p in ranuras.items() if p["estado"] != "recibida"]

    def contexto_ejecucion(self, ident: str, run: Ejecucion) -> dict:
        ui = ultimo_estado(run)
        trabajando = self.trabajos.trabajando(run.carpeta)
        fases = [{"nombre": n, "estado": run.estado["fases"][k], "texto": V.ESTADO_FASE[run.estado["fases"][k]],
                  "actual": k == run.fase_actual} for k, n, _ in FASES if run.estado["fases"][k] != "no_aplica"]
        avisos = [{"fecha": a["fecha"], "texto": V.aviso_legible(a["texto"], run, self.ocultar)}
                  for a in run.estado.get("avisos", [])]
        return {"id": ident, "run": run, "nombre": run.estado["nombre"], "fases": fases,
                "fase": V.NOMBRE_FASE[run.fase_actual], "ui": ui.get("estado"), "fecha_ui": ui.get("fecha"),
                "error": self.ocultar(ui["error"], run) if ui.get("error") else None,
                "trabajando": trabajando, "tarjeta": None if trabajando else T.tarjeta(run, ui.get("estado")),
                "pendientes": self.pendientes(run), "avisos": list(reversed(avisos)),
                "metricas": V.metricas_legibles(run), "mensajes": self.mensajes_de(ident),
                "modo": run.estado.get("config", {}).get("modo", "automatico"),
                "sin_recursos": self.recursos is None, "motivo_sin_recursos": self.motivo_sin_recursos,
                "hay_resultados": run.existe("grupos.json"), "hay_propuesta": bool(run.estado.get("fase_b", {}).get("versiones")),
                "hay_informe": run.existe("informe.md"),
                "salidas": None if trabajando else T.salidas(run),
                "idea": ({**run.estado["idea"], "existe": self.ideas.carpeta(run.estado["idea"]["id"]) is not None}
                         if run.estado.get("idea") else None),
                "deriva_de": self._deriva_de(run), "solo_local": solo_local(run),
                "anonimizar": anonimizacion.activa(run), "anonimizada": anonimizacion.aprobada(run),
                "puede_anonimizar": run.fase_actual == "ingesta" and not anonimizacion.aprobada(run),
                "nivel": perfiles.NIVELES.get(nivel(run), nivel(run)),
                "tipo_encargo": run.tipo_encargo,
                "modelos_origen": (run.estado.get("config", {}).get("modelos") or {}).get("origen"),
                "puede_elegir": E.puede(self, run),
                "puede_fuentes": self.puede_comprobar_fuentes(run), "hay_fuentes": run.existe(fuentes_web.ANEXO),
                "fuentes_tuyas": len([x for x in fuentes_web.para_abrir(run) if not x["marca"]]) if self.puede_comprobar_fuentes(run) else 0,
                "fuentes_sin_dato": self.puede_comprobar_fuentes(run) and not fuentes_web.con_dato(run)}

    @staticmethod
    def puede_comprobar_fuentes(run: Ejecucion) -> bool:
        return run.fase_actual == "informe" and run.existe("informe.md") and fuentes_web.permitido(run)

    def _deriva_de(self, run: Ejecucion) -> dict | None:
        d = run.estado.get("deriva_de")
        if not d:
            return None
        return {**d, "existe": self.carpeta(d["carpeta"]) is not None}


class Manejador(BaseHTTPRequestHandler):
    app: Aplicacion
    server_version = "tresia"
    sys_version = ""

    def log_request(self, code="-", size="-"):    # sin ruido en la consola; los errores sí se muestran
        if str(getattr(code, "value", code))[:1] in ("4", "5"):
            super().log_request(code, size)

    # --- utilidades ---------------------------------------------------------------------
    def _origen_valido(self) -> bool:
        permitidos = {f"127.0.0.1:{self.app.puerto}", f"localhost:{self.app.puerto}"}
        if self.headers.get("Host", "") not in permitidos:
            return False
        origen = self.headers.get("Origin")
        return origen is None or origen in {f"http://{h}" for h in permitidos}

    def _enviar(self, codigo: int, cuerpo: str | bytes, tipo: str = "text/html; charset=utf-8") -> None:
        datos = cuerpo.encode("utf-8") if isinstance(cuerpo, str) else cuerpo
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(datos)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        # «same-origin», no «no-referrer»: con «no-referrer» los navegadores envían los
        # formularios con «Origin: null» y la comprobación de origen los rechazaría.
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
                         "form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(datos)

    def _ir(self, destino: str) -> None:
        self.send_response(HTTPStatus.SEE_OTHER)
        self.send_header("Location", destino)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _error(self, codigo: int, texto: str) -> None:
        self._enviar(codigo, self.app.render("error.html", codigo=codigo, texto=texto))

    def _formulario(self) -> tuple[dict, dict]:
        largo = int(self.headers.get("Content-Length") or 0)
        if largo > MAX_CUERPO:
            raise ValueError("El envío es demasiado grande.")
        crudo = self.rfile.read(largo).decode("utf-8", errors="replace")
        pares = urllib.parse.parse_qs(crudo, keep_blank_values=True)
        return {k: v[-1] for k, v in pares.items()}, pares

    # --- GET ------------------------------------------------------------------------------
    def do_GET(self):
        if not self._origen_valido():
            return self._error(403, "Solo se admiten peticiones desde esta misma herramienta.")
        ruta = urllib.parse.urlparse(self.path).path
        try:
            return self._get(ruta)
        except Exception as e:   # pragma: no cover - se muestra en pantalla
            return self._error(500, f"Error interno: {type(e).__name__}: {e}")

    def _get(self, ruta: str):
        a = self.app
        if ruta == "/":
            return self._enviar(200, a.render("ejecuciones.html", ejecuciones=a.ejecuciones(),
                                              sin_recursos=a.recursos is None, motivo_sin_recursos=a.motivo_sin_recursos,
                                              niveles=[(n, perfiles.NIVELES[n]) for n in a.niveles],
                                              elegibles=bool(a.catalogo) and a.recursos is not None))
        if m := re.fullmatch(r"/estatico/([\w.]+)", ruta):
            if m[1] not in ESTATICOS:
                return self._error(404, "No existe.")
            return self._enviar(200, (AQUI / "estatico" / m[1]).read_bytes(), ESTATICOS[m[1]])
        if ruta == "/ideas" or ruta.startswith("/i/"):
            return I.ver(self, ruta)
        m = re.fullmatch(r"/e/([^/]+)(?:/(resultados|propuesta|decisiones|informe|informe-real|resumen|resumen-real|final|final-real|fuentes|modelos|manual/([^/]+)/([^/]+)))?/?", ruta)
        if not m or not (carpeta := a.carpeta(m[1])):
            return self._error(404, "Esa ejecución no existe.")
        ident, vista = m[1], m[2]
        run = Ejecucion.abrir(carpeta)
        if vista == "modelos":
            return E.ver(self, ident, run)
        comun = {"id": ident, "nombre": run.estado["nombre"], "tipo_encargo": run.tipo_encargo}
        if vista is None:
            return self._enviar(200, a.render("ejecucion.html", **a.contexto_ejecucion(ident, run)))
        if vista in ("resultados", "propuesta") and run.tipo_encargo == "explorar":
            return self._ir(f"/e/{ident}/informe")     # «Explorar opciones» no tiene cartera ni constructor
        if vista == "resultados":
            return self._enviar(200, a.render("resultados.html", **comun, r=V.resultados(run), sin_base=encuadre.sin_linea_base(run)))
        if vista == "propuesta":
            return self._enviar(200, a.render("propuesta.html", **comun, p=V.propuesta(run)))
        if vista in ("informe", "informe-real", "resumen", "resumen-real"):
            doc = vista.removesuffix("-real")
            texto = run.leer(f"{doc}.md") if run.existe(f"{doc}.md") else ""
            real = vista.endswith("-real") and anonimizacion.aprobada(run)
            if real:          # solo en este PC: la interfaz escucha únicamente en 127.0.0.1
                texto = anonimizacion.desanonimizar(run, texto)
            return self._enviar(200, a.render("informe.html", **comun, html=Markup(V.md_a_html(texto)),
                                              anonimizada=anonimizacion.aprobada(run), real=real, doc=doc,
                                              otro={"informe": "resumen", "resumen": "informe"}[doc] if run.existe("resumen.md") else ""))
        if vista == "fuentes":
            trabajando = a.trabajos.trabajando(carpeta)
            tuyas = fuentes_web.para_abrir(run) if not trabajando and a.puede_comprobar_fuentes(run) else []
            return self._enviar(200, a.render("fuentes.html", **comun, trabajando=trabajando, tuyas=tuyas,
                                              html=Markup(V.md_a_html(run.leer(fuentes_web.ANEXO))) if run.existe(fuentes_web.ANEXO) else ""))
        if vista in ("final", "final-real"):      # para imprimir o guardar como PDF: el resumen y detrás el informe
            real = vista == "final-real" and anonimizacion.aprobada(run)
            partes = [run.leer(n) for n in ("resumen.md", "informe.md", fuentes_web.ANEXO) if run.existe(n)]
            if real:
                partes = [anonimizacion.desanonimizar(run, t) for t in partes]
            aprobado = [d["fecha"] for d in run.decisiones() if d["fase"] == "informe" and d["tipo"] == "aprobacion"]
            return self._enviar(200, a.render(
                "final.html", **comun, anonimizada=anonimizacion.aprobada(run), real=real, aprobado=aprobado[-1] if aprobado else "",
                partes=[Markup(V.md_a_html(t).replace("<details>", "<details open>")) for t in partes]))
        if vista == "decisiones":
            decisiones = [{**d, "fase_nombre": V.NOMBRE_FASE.get(d["fase"], d["fase"]),
                           "detalle": ", ".join(f"{k}: {v}" for k, v in d.items()
                                                if k not in ("fecha", "fase", "tipo", "origen"))}
                          for d in reversed(run.decisiones())]
            return self._enviar(200, a.render("decisiones.html", **comun, decisiones=decisiones))
        paso, ranura = urllib.parse.unquote(m[3]), urllib.parse.unquote(m[4])
        pend = run.estado.get("pendientes", {}).get(paso, {}).get(ranura)
        if not pend:
            return self._error(404, "Esa ficha no existe.")
        ficha = run.leer(f"prompts/{paso}/{ranura}.md")
        reintento = None
        if pend["estado"] == "reintento":
            r = f"prompts/{paso}/{ranura}_reintento{pend['intentos']}.md"
            reintento = run.leer(r) if run.existe(r) else None
        return self._enviar(200, a.render("manual.html", **comun, paso=paso, ranura=ranura,
                                          rol=V.nombre_ranura(paso, ranura), pend=pend, ficha=ficha,
                                          estado=V.ESTADO_RANURA.get(pend["estado"], pend["estado"]),
                                          reintento=reintento, mensajes=a.mensajes_de(ident),
                                          constructor=bool(pend.get("destino_texto")), solo_local=solo_local(run)))

    # --- POST ----------------------------------------------------------------------------
    def do_POST(self):
        if not self._origen_valido():
            return self._error(403, "Solo se admiten peticiones desde esta misma herramienta.")
        try:
            f, listas = self._formulario()
        except ValueError as e:
            return self._error(413, str(e))
        if not hmac.compare_digest(f.get("_t", ""), self.app.token):
            return self._error(403, "Formulario caducado o ajeno: recarga la página y vuelve a intentarlo.")
        ruta = urllib.parse.urlparse(self.path).path
        try:
            return self._post(ruta, f, listas)
        except Exception as e:   # pragma: no cover
            return self._error(500, f"Error interno: {type(e).__name__}: {e}")

    def _post(self, ruta: str, f: dict, listas: dict):
        a = self.app
        if ruta == "/nueva":
            nombre = f.get("nombre", "").strip()
            if not nombre:
                return self._ir("/")
            modo = "manual" if f.get("modo") == "manual" else "automatico"
            run = Ejecucion.crear(a.base, nombre, {"modo": modo})
            datos_reales = f.get("datos_reales", "solo_local" if f.get("solo_local") == "si" else "no")
            if datos_reales == "solo_local":
                marcar_solo_local(run, True, "Marcado al crear la ejecución")
            elif datos_reales == "anonimizar":
                anonimizacion.marcar(run, True, "Elegido al crear la ejecución")
            if f.get("tipo_encargo") == "explorar":
                run.fijar_tipo_encargo("explorar", "Elegido al crear la ejecución")
            if (nv := f.get("nivel", "normal")) != "normal" and nv in a.niveles:
                fijar_nivel(run, nv, "Elegido al crear la ejecución")
            a.modelos_de_partida(run)
            if f.get("elegir_modelos") == "si" and E.puede(a, run):
                a.trabajos.lanzar(run.carpeta)
                return self._ir(f"/e/{run.carpeta.name}/modelos")
            a.trabajos.lanzar(run.carpeta)
            return self._ir(f"/e/{run.carpeta.name}")

        if ruta.startswith(("/ideas/", "/i/")):
            return I.recibir(self, ruta, f)
        m = re.fullmatch(r"/e/([^/]+)/(avanzar|modo|modelos|solo_local|anonimizar|derivar|fuentes|marcar_fuente|accion/(\w+)|manual/([^/]+)/([^/]+))", ruta)
        if not m or not (carpeta := a.carpeta(m[1])):
            return self._error(404, "Esa ejecución no existe.")
        ident = m[1]
        if a.trabajos.trabajando(carpeta):
            a.avisar(ident, "aviso", "El motor está trabajando: espera a que termine para decidir.")
            return self._ir(f"/e/{ident}")
        run = Ejecucion.abrir(carpeta)

        if m[2] == "avanzar":
            a.trabajos.lanzar(carpeta)
            return self._ir(f"/e/{ident}")

        if m[2] == "modelos":
            return E.guardar(self, ident, run, f, listas)

        if m[2] == "marcar_fuente":
            valor = {"si": True, "no": False, "quitar": None}
            if a.trabajos.trabajando(carpeta) or not self.app.puede_comprobar_fuentes(run) or f.get("dice") not in valor:
                a.avisar(ident, "error", "Ahora no se puede marcar esa fuente. Espera a que el motor termine y vuelve a probar.")
                return self._ir(f"/e/{ident}")
            try:
                fuentes_web.marcar(run, f.get("url", ""), f.get("dato", ""), valor[f["dice"]])
            except ValueError as e:
                a.avisar(ident, "error", str(e))
                return self._ir(f"/e/{ident}")
            return self._ir(f"/e/{ident}/fuentes#" + (f"t{f['n']}" if re.fullmatch(r"\d{1,4}", f.get("n", "")) else "tuyas"))

        if m[2] == "fuentes":
            if not self.app.puede_comprobar_fuentes(run):
                a.avisar(ident, "error", "Las fuentes se comprueban con el informe hecho, en casos no médicos que no sean «solo local».")
                return self._ir(f"/e/{ident}")
            if (problema := fuentes_web.problema_de_red()):
                a.avisar(ident, "error", problema)
                return self._ir(f"/e/{ident}")
            recursos = a.recursos_para(run) if f.get("comparar") else None
            if f.get("comparar") and recursos is None:
                a.avisar(ident, "error", "No hay modelos disponibles para comparar los datos.")
                return self._ir(f"/e/{ident}")
            a.trabajos.lanzar(carpeta, lambda r: fuentes_web.generar_anexo(r, recursos))
            return self._ir(f"/e/{ident}/fuentes")

        if m[2] == "derivar":
            try:
                nueva = derivacion.derivar(run, f.get("salida", ""), f.get("motivo", ""), f.get("desde") or None)
            except (ValueError, RuntimeError) as e:
                a.avisar(ident, "error", str(e))
                return self._ir(f"/e/{ident}")
            a.avisar(nueva.carpeta.name, "ok", f"Ejecución nueva, derivada de «{run.estado['nombre']}».")
            a.trabajos.lanzar(nueva.carpeta)
            return self._ir(f"/e/{nueva.carpeta.name}")

        if m[2] == "modo":
            modo = "manual" if f.get("modo") == "manual" else "automatico"
            with run.cerrojo:
                run.estado.setdefault("config", {})["modo"] = modo
                run.guardar()
            run.registrar_decision(run.fase_actual, "modo", {"modo": modo})
            a.modelos_de_partida(run)
            a.avisar(ident, "ok", "Modo manual: copiarás y pegarás las fichas." if modo == "manual"
                     else "Modo automático: el motor llamará a los modelos.")
            a.trabajos.lanzar(carpeta)
            return self._ir(f"/e/{ident}")

        if m[2] == "solo_local":
            activar = f.get("solo_local") == "si"
            motivo = f.get("motivo", "").strip()
            if not activar and not motivo:
                a.avisar(ident, "error", "Escribe el motivo para quitar la marca «solo local».")
                return self._ir(f"/e/{ident}")
            marcar_solo_local(run, activar, motivo)
            a.avisar(ident, "ok", "Caso marcado como «solo local»." if activar else "Marca «solo local» quitada.")
            return self._ir(f"/e/{ident}")

        if m[2] == "anonimizar":
            activar = f.get("anonimizar") == "si"
            try:
                anonimizacion.marcar(run, activar, f.get("motivo", "").strip())
            except ValueError as e:
                a.avisar(ident, "error", str(e))
                return self._ir(f"/e/{ident}")
            a.avisar(ident, "ok", "Se anonimizará al cerrar la ingesta: revisarás el texto antes de que salga nada."
                     if activar else "Ya no se anonimiza este caso.")
            a.trabajos.lanzar(carpeta)
            return self._ir(f"/e/{ident}")

        if m[3]:
            accion = T.ACCIONES.get(m[3])
            if not accion:
                return self._error(404, "Acción desconocida.")
            if T.FASE_DE_ACCION[m[3]] != run.fase_actual:
                a.avisar(ident, "error", "Esa decisión ya no corresponde a la fase actual. Revisa la pantalla.")
                return self._ir(f"/e/{ident}")
            try:
                texto = accion(run, f, listas) if m[3] in T.CON_LISTAS else accion(run, f)
            except (ValueError, RuntimeError) as e:
                a.avisar(ident, "error", str(e))
                return self._ir(f"/e/{ident}")
            a.avisar(ident, "ok", texto)
            if m[3] != "material":            # añadir materiales no cierra nada: no hace falta avanzar
                a.trabajos.lanzar(carpeta)
            return self._ir(f"/e/{ident}")

        paso, ranura = urllib.parse.unquote(m[4]), urllib.parse.unquote(m[5])
        pend = run.estado.get("pendientes", {}).get(paso, {}).get(ranura)
        if not pend:
            return self._error(404, "Esa ficha no existe.")
        volver = f"/e/{ident}/manual/{urllib.parse.quote(paso)}/{urllib.parse.quote(ranura)}"
        texto = f.get("respuesta", "")
        if not texto.strip():
            a.avisar(ident, "error", "Pega la respuesta del modelo antes de enviarla.")
            return self._ir(volver)
        if pend["estado"] == "recibida":
            a.avisar(ident, "aviso", "Esta ficha ya tenía respuesta; no se ha cambiado.")
            return self._ir(f"/e/{ident}")
        with run.cerrojo:
            if pend["estado"] == "agotado":   # el dueño vuelve a pegar: se le da otra vez un reintento
                pend.update(estado="esperando", intentos=0)
                run.guardar()
        res = manual.recibir_respuesta(run, paso, ranura, texto)
        if res.ok:
            a.avisar(ident, "ok", f"Respuesta de «{V.nombre_ranura(paso, ranura)}» recibida y validada.")
            a.trabajos.lanzar(carpeta)
            return self._ir(f"/e/{ident}")
        a.avisar(ident, "error", "La respuesta no es válida: " + "; ".join(res.errores[:5]))
        return self._ir(volver)


class _Servidor(ThreadingHTTPServer):
    # En Windows, reutilizar la dirección deja abrir dos aplicaciones en el mismo puerto y contesta la vieja.
    allow_reuse_address = os.name != "nt"


def crear_servidor(app: Aplicacion, puerto: int = 8765) -> ThreadingHTTPServer:
    manejador = type("ManejadorTresia", (Manejador,), {"app": app})
    servidor = _Servidor(("127.0.0.1", puerto), manejador)
    servidor.daemon_threads = True
    app.puerto = servidor.server_address[1]
    return servidor
