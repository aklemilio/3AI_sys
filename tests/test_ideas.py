"""Sección «Ideas» de la interfaz (PROPUESTA-SSB131, entrega 2): de la idea a la ejecución por HTTP."""

import json
import re
import threading

import pytest

from test_interfaz import Cliente
from test_preparacion import IDEA, SUPUESTOS, Falso, preg, sec, turno
from tresia.adaptadores import AdaptadorError
from tresia.interfaz import tarjetas
from tresia.interfaz.servidor import Aplicacion, crear_servidor
from tresia.motor import Ejecucion, anonimizacion, encuadre
from tresia.motor import preparacion as P

BORRADOR = {"title": "Recordatorios de vacunas", "problem": "Se olvida la mitad", "proposal": "Una app",
            "assumptions": [{**s, "proposed": True} for s in SUPUESTOS], "constraints": ["Menos de 20 € al mes"],
            "success": "80 % a tiempo", "out_of_scope": ["Facturación"], "already_tried": ["Llamadas a mano"],
            "extra": {"alternativas": "SMS", "primer_paso": "Dos clínicas"}}


@pytest.fixture
def web(tmp_path):
    falso = Falso([])
    app = Aplicacion(tmp_path / "ejecuciones", perfil={"modelos": {"A": {"proveedor": "claude", "ejecutable": "claude"}}},
                     entrevistador=lambda nivel: falso)
    servidor = crear_servidor(app, 0)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    yield app, Cliente(app), falso
    servidor.shutdown()
    servidor.server_close()


def nueva(web, *respuestas, tipo="validar", texto=IDEA):
    app, c, falso = web
    falso.respuestas += respuestas
    estado, _, destino = c.post("/ideas/nueva", {"texto": texto, "tipo_encargo": tipo})
    assert estado == 303 and destino.startswith("/i/")
    ident = destino.removeprefix("/i/")
    app.ideas.trabajos.esperar(app.ideas.base / ident)
    return ident


def abrir(app, ident):
    return P.Idea.abrir(app.ideas.base / ident)


def enviar(web, ident, accion, datos=()):
    app, c, _ = web
    datos = {"turno": str(abrir(app, ident).estado["turnos"]), **dict(datos)}
    estado, _, destino = c.post(f"/i/{ident}/{accion}", datos)
    assert estado == 303
    app.ideas.trabajos.esperar(app.ideas.base / ident)
    return destino, c.get(destino)[1]


def formulario(pagina):
    """Lo que enviaría el navegador al aprobar la ficha sin tocarla."""
    import html
    form = re.search(r'action="/i/[^"]+/aprobar".*?</form>', pagina, re.S)[0]
    campos = {n: html.unescape(v) for n, v in re.findall(r'<textarea name="(\w+)"[^>]*>(.*?)</textarea>', form, re.S)}
    return campos | {"titulo": html.unescape(re.search(r'name="titulo"[^>]*value="([^"]*)"', form)[1])}


def test_de_la_idea_a_la_ejecucion(web):
    app, c, falso = web
    assert "Nueva idea" in c.get("/ideas")[1]
    ident = nueva(web, turno([sec("problema", "sufficient", "se les olvida la mitad")],
                             [preg("propuesta", "¿La usa la clínica o el dueño?", "Quiero una app para que las clínicas"),
                              preg("exito", "¿Qué medirías?")], BORRADOR))
    pagina = c.get(f"/i/{ident}")[1]
    assert "¿La usa la clínica o el dueño?" in pagina and "No lista" in pagina
    assert pagina.count('value="__no_aplica__"') == 1              # el núcleo siempre aplica
    q = {p["apartado"]: p["id"] for p in abrir(app, ident).estado["preguntas"]}

    falso.respuestas.append(turno([], [], BORRADOR))
    _, pagina = enviar(web, ident, "responder", {f"r_{q['propuesta']}": "La usa la recepción de la clínica",
                                                 f"m_{q['exito']}": P.NO_SE, f"r_{q['exito']}": "Quizá las citas"})
    idea = abrir(app, ident)
    assert idea.estado["apartados"]["exito"]["estado"] == P.DESCONOCIDO
    assert "Quizá las citas" in idea.estado["mensajes"][2]["texto"]       # lo escrito junto a «No lo sé» no se pierde
    assert "no tiene más preguntas" in pagina and "Volver a pedir el turno" not in pagina

    datos = formulario(pagina) | {"problema": "Olvidan la mitad; dudas a ana@correo.com", "s_4": "Pagarían por ello",
                                  "f_4": "Nadie paga"}
    _, pagina = enviar(web, ident, "aprobar", datos)
    assert "escribe el motivo" in pagina and "Olvidan la mitad" in pagina     # el error no pierde los cambios
    assert "[correo]" in pagina and "ana@correo.com" not in pagina
    borrador = abrir(app, ident).estado["borrador"]
    assert [s["proposed"] for s in borrador["assumptions"]] == [True, True, True, False]
    _, pagina = enviar(web, ident, "aprobar", formulario(pagina) | {"motivo": "Quiero verla ya"})
    assert "Lanzar al consejo" in pagina and "Quiero verla ya" in pagina

    destino, pagina = enviar(web, ident, "lanzar", {"datos_reales": "no", "modo": "manual"})
    run = Ejecucion.abrir(app.base / destino.removeprefix("/e/"))
    app.trabajos.esperar(run.carpeta)
    assert run.tipo_encargo == "explorar" and run.estado["nombre"] == "Recordatorios de vacunas"
    [m] = encuadre.materiales(run)
    assert m["etiqueta"] == "objeto" and "Pagarían por ello" in run.leer(f"materiales/{m['archivo']}")
    assert f'href="/i/{ident}"' in c.get(destino)[1] and destino in c.get(f"/i/{ident}")[1]
    pagina = c.get(destino)[1]                                                # sin pasar por la ingesta ni la línea base
    assert "Cerrar la ingesta" not in pagina and 'value="general" checked' in pagina
    assert "rellenado con la ficha de tu idea" in pagina and "Menos de 20 € al mes" in pagina
    from tresia.motor.informe import generar_informe
    informe = generar_informe(Ejecucion.abrir(run.carpeta))
    assert "La idea se lanzó como «No lista»" in informe and "Quiero verla ya" in informe
    assert not any("claude" in p.lower() for p in c.paginas)


def test_fallo_del_entrevistador_se_ve_y_se_reintenta(web):
    app, c, falso = web
    ident = nueva(web, AdaptadorError("claude sin conexión"))
    pagina = c.get(f"/i/{ident}")[1]
    assert "sin conexión" in pagina and "Volver a pedir el turno" in pagina and "claude" not in pagina.lower()
    falso.respuestas += ["no es json", "tampoco"]
    enviar(web, ident, "avanzar")
    falso.respuestas += ["otra vez mal", turno([], [], BORRADOR)]        # volver a pedirlo da otro reintento
    _, pagina = enviar(web, ident, "avanzar")
    assert "mensaje error" not in pagina and abrir(app, ident).estado["turnos"] == 1
    assert len(list((app.ideas.base / ident / "respuestas").iterdir())) == 4
    _, pagina = enviar(web, ident, "avanzar")
    assert "No hay ningún turno pendiente" in pagina


def test_pestana_vieja_y_acciones_fuera_de_lugar(web):
    app, c, falso = web
    ident = nueva(web, turno([], [], BORRADOR))
    c.post(f"/i/{ident}/guardar", {"turno": "0", "problema": "pisado"})
    assert "turno anterior" in c.get(f"/i/{ident}")[1]
    assert abrir(app, ident).estado["borrador"]["problem"] == "Se olvida la mitad"
    destino, pagina = enviar(web, ident, "lanzar")
    assert destino == f"/i/{ident}" and "Aprueba la ficha" in pagina
    assert c.get("/i/no-existe")[0] == 404 and c.get("/i/..")[0] == 404
    assert c.post(f"/i/{ident}/guardar", {}, token=False)[0] == 403
    assert "Escribe tu idea" in c.get(c.post("/ideas/nueva", {"texto": " "})[2])[1]


def test_guardar_llega_al_entrevistador_y_reabrir(web):
    app, c, falso = web
    ident = nueva(web, turno([], [], BORRADOR))
    enviar(web, ident, "guardar", formulario(c.get(f"/i/{ident}")[1]) | {"propuesta": "Una app con avisos por SMS"})
    falso.respuestas.append(turno([], [], BORRADOR))
    enviar(web, ident, "responder", {"libre": "Empiezo por perros"})
    assert "Una app con avisos por SMS" in falso.prompts[-1]
    enviar(web, ident, "aprobar", formulario(c.get(f"/i/{ident}")[1]) | {"motivo": "vale"})
    _, pagina = enviar(web, ident, "reabrir")
    assert "Aprobar la ficha" in pagina


def test_explorar_rellena_su_ficha_y_respeta_la_anonimizacion(web, monkeypatch):
    app, c, falso = web
    borrador = {**BORRADOR, "proposal": "Por qué recae Fulano", "extra": {"especialidades": "Digestivo: SIBO"}}
    ident = nueva(web, turno([], [], borrador), tipo="explorar")
    enviar(web, ident, "aprobar", formulario(c.get(f"/i/{ident}")[1]) | {"motivo": "vale"})
    destino, _ = enviar(web, ident, "lanzar", {"datos_reales": "anonimizar"})
    run = Ejecucion.abrir(app.base / destino.removeprefix("/e/"))
    app.trabajos.esperar(run.carpeta)
    assert run.tipo_encargo == "explorar" and anonimizacion.activa(run)
    run.estado["fase_actual"] = "encuadre"
    t = tarjetas.tarjeta(run, {"espera": "dueno"})
    assert t["valores"]["pregunta"] == "Por qué recae Fulano" and t["valores"]["panel"] == "Digestivo: SIBO"
    monkeypatch.setattr(anonimizacion, "tabla", lambda r: [{"marcador": "[PERSONA_1]", "tipo": "persona",
                                                            "texto": "Fulano", "variantes": []}])
    assert "Fulano" not in json.dumps(tarjetas.tarjeta(run, {"espera": "dueno"})["valores"])


def test_sin_modelos_no_se_ofrece(tmp_path):
    app = Aplicacion(tmp_path)
    assert app.ideas.motivo and app.ideas.lista() == []
