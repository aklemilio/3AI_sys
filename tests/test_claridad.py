"""Prueba de claridad de la ficha de la idea (PROPUESTA-SSB131 §5, entrega 4)."""

import threading

import pytest

from test_ideas import BORRADOR, abrir, enviar, formulario, nueva
from test_interfaz import Cliente
from test_modelos import CATALOGO, perfil
from test_preparacion import IDEA, Falso, turno
from tresia.adaptadores import AdaptadorError
from tresia.interfaz import tarjetas
from tresia.interfaz.ideas import Ideas
from tresia.interfaz.servidor import Aplicacion, crear_servidor
from tresia.motor import Ejecucion, claridad
from tresia.motor import modelos as M
from tresia.motor import preparacion as P


def duda(cita="Dos clínicas de prueba", **extra):
    return {"quote": cita, "readings": ["Dos clientes que pagan", "Dos que la prueban gratis"],
            "would_assume": "Que es gratis", "rewrite": "Dos clínicas la prueban gratis un mes.", **extra}


RESPUESTA = {"understanding": "Una app que avisa de las vacunas.", "doubts": [duda()]}
FICHA = {**BORRADOR, "extra": {"alternativas": "SMS", "primer_paso": "Dos clínicas de prueba"}}


@pytest.fixture
def idea(tmp_path):
    i = P.Idea.crear(tmp_path, IDEA, "validar")
    P.ejecutar_turno(i, Falso([turno([], [], FICHA)]))
    return i


def test_lee_solo_la_ficha_y_descarta_citas_inventadas(idea):
    falso = Falso([{**RESPUESTA, "doubts": [duda(), duda("esto no lo dice la ficha"), duda("")]}])
    claridad.pedir(idea)
    assert claridad.probar(idea, falso)
    [prompt] = falso.prompts
    assert "Recordatorios de vacunas" in prompt and IDEA[:40] not in prompt      # sin la conversación
    r = claridad.resultado(P.Idea.abrir(idea.carpeta))
    assert [d["cita"] for d in r["dudas"]] == ["Dos clínicas de prueba", ""] and r["descartadas"] == 1
    assert r["vigente"] and not idea.estado["claridad_pendiente"]
    P.guardar_ficha(idea, {**P.ficha_desde_borrador(idea), "exito": "90 % a tiempo"})
    assert not claridad.resultado(idea)["vigente"]


def test_reintento_fallos_y_solo_en_la_nube(idea):
    falso = Falso(["no es json", RESPUESTA])
    assert claridad.probar(idea, falso) and "Problems found" in falso.prompts[1]
    assert not claridad.probar(idea, Falso(["mal", "peor"])) and "formato" in idea.estado["claridad"]["error"]
    assert not claridad.probar(idea, Falso([AdaptadorError("sin conexión")]))
    local = Falso([RESPUESTA], local=True)
    assert not claridad.probar(idea, local) and local.prompts == []
    P.aprobar_ficha(idea, P.ficha_desde_borrador(idea), "vale")
    with pytest.raises(ValueError, match="aprobada"):
        claridad.pedir(idea)


def test_siempre_otro_modelo_y_mejor_de_otra_familia(tmp_path, monkeypatch):
    monkeypatch.setattr(M, "disponible", lambda m: (True, ""))
    ideas = Ideas(tmp_path, perfil(), None, M.catalogo_de(perfil(), CATALOGO))
    i = P.Idea.crear(tmp_path, IDEA)
    orden = [m.id for m in ideas.para_claridad(i)]
    assert orden[0] == "gpt" and "claude" not in orden and "servidor" not in orden
    assert orden.index("gem") < orden.index("opus")                               # misma familia, al final
    assert ideas.segundo_modelo(i).definicion["ejecutable"] == "codex"
    with pytest.raises(ValueError, match="Propuesta: «GPT base»"):
        ideas.comprobar_segundo_modelo(i, "claude")
    assert "misma familia" in ideas.comprobar_segundo_modelo(i, "opus") and not ideas.comprobar_segundo_modelo(i, "gem")
    j = P.Idea.crear(tmp_path / "j", IDEA, entrevistador="gpt")
    assert ideas.para_claridad(j)[0].id == "claude"
    monkeypatch.setattr(M, "disponible", lambda m: (m.id == "claude", ""))
    with pytest.raises(ValueError, match="segundo modelo"):
        ideas.comprobar_segundo_modelo(i, "")


@pytest.fixture
def web(tmp_path):
    falso, segundo = Falso([]), Falso([])
    app = Aplicacion(tmp_path / "e", perfil={"modelos": {"A": {"proveedor": "claude", "ejecutable": "claude"}}},
                     entrevistador=lambda nivel: falso, claridad=lambda: segundo)
    servidor = crear_servidor(app, 0)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    yield app, Cliente(app), falso, segundo
    servidor.shutdown()
    servidor.server_close()


def test_por_la_interfaz_y_los_supuestos_llegan_al_encuadre(web):
    app, c, falso, segundo = web
    trio = (app, c, falso)
    ident = nueva(trio, turno([], [], FICHA))
    pagina = c.get(f"/i/{ident}")[1]
    assert "Probar la claridad" in pagina and "Lo que entendió" not in pagina
    segundo.respuestas.append(RESPUESTA)
    _, pagina = enviar(trio, ident, "claridad", formulario(pagina) | {"exito": "90 % a tiempo"})
    assert "90 % a tiempo" in segundo.prompts[0]                                  # prueba lo que hay en pantalla
    assert "Prueba de claridad: 1 duda." in pagina and "Dos clínicas la prueban gratis un mes." in pagina
    assert "ha cambiado" not in pagina
    segundo.respuestas.append(AdaptadorError("claude caído"))
    _, pagina = enviar(trio, ident, "claridad", formulario(pagina))
    assert "no se pudo hacer" in pagina and "claude" not in pagina.lower()

    _, pagina = enviar(trio, ident, "aprobar", formulario(pagina) | {"motivo": "vale"})
    assert "Probar la claridad" not in pagina
    destino, _ = enviar(trio, ident, "lanzar", {"datos_reales": "no"})
    run = Ejecucion.abrir(app.base / destino.removeprefix("/e/"))
    app.trabajos.esperar(run.carpeta)
    run.estado["fase_actual"] = "encuadre"
    valores = tarjetas.tarjeta(run, {"espera": "dueno"})["valores"]
    assert valores["supuestos"].splitlines()[0] == "Supuesto 1 | Sería falso si: Si pasa 1"


def test_cerrar_la_aplicacion_a_medias_no_bloquea(web):
    app, c, falso, _ = web
    trio = (app, c, falso)
    ident = nueva(trio, turno([], [], FICHA))
    claridad.pedir(abrir(app, ident))                                             # se cerró antes de terminar
    falso.respuestas.append(turno([], [], {**FICHA, "title": "Otro título"}))
    _, pagina = enviar(trio, ident, "responder", {"libre": "Empiezo por perros"})
    assert "Otro título" in pagina and abrir(app, ident).estado["claridad_pendiente"] is False
