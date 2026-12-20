"""Nivel de los modelos (PROPUESTA-H14 §2): «Normal» o «Alto» por ejecución.

Un nivel cambia solo los modelos de la rotación y el respaldo del verificador; los
recursos se crean por ejecución; el nivel queda registrado como decisión y en cada
línea de ``llamadas.jsonl``; la interfaz nunca muestra los nombres de los modelos.
"""

import threading

import pytest

from test_interfaz import Cliente
from tresia import perfiles
from tresia.adaptadores import AdaptadorCLI, AdaptadorGemini
from tresia.adaptadores.base import Respuesta
from tresia.interfaz import servidor as S
from tresia.interfaz import vistas
from tresia.interfaz.servidor import Aplicacion, crear_servidor
from tresia.motor import Ejecucion, consumo
from tresia.motor.llamadas import Recursos, candidatos_verificador, fijar_nivel, nivel


def perfil_prueba() -> dict:
    return {
        "modelos": {
            "A": {"proveedor": "claude", "tipo": "cli", "ejecutable": "claude",
                  "argumentos": ["-p", "--output-format", "json", "--tools", ""]},
            "B": {"proveedor": "chatgpt", "tipo": "cli", "ejecutable": "codex",
                  "argumentos": ["exec", "--sandbox", "read-only", "-"]},
            "C": {"proveedor": "gemini", "tipo": "gemini", "modelo": "gemini-normal", "clave_env": "NO_EXISTE"},
        },
        "verificador": {"proveedor": "ollama", "tipo": "ollama", "modelo": "", "url_base": ""},
        "verificador_respaldo": {"proveedor": "gemini", "tipo": "gemini", "modelo": "gemini-alto", "clave_env": "NO_EXISTE"},
        "niveles": {"alto": {
            "modelos": {"A": {"argumentos_extra": ["--model", "claude-fable-5-2"]},
                        "B": {"argumentos_extra": ["-m", "gpt-6.3-astra", "-c", "model_reasoning_effort=high"]},
                        "C": {"modelo": "gemini-alto"}},
            "verificador_respaldo": {"modelo": "gemini-respaldo-alto"},
        }},
    }


# --- perfil -----------------------------------------------------------------------------------------
def test_normal_deja_el_perfil_igual_y_alto_cambia_solo_lo_suyo():
    p = perfil_prueba()
    assert perfiles.aplicar_nivel(p, "normal") is p
    alto = perfiles.aplicar_nivel(p, "alto")
    assert alto["modelos"]["C"]["modelo"] == "gemini-alto"
    assert alto["modelos"]["C"]["clave_env"] == "NO_EXISTE"                # el resto de la definición se conserva
    assert alto["modelos"]["A"]["argumentos"] == p["modelos"]["A"]["argumentos"]
    assert alto["verificador_respaldo"]["modelo"] == "gemini-respaldo-alto"
    assert alto["verificador"] == p["verificador"]                         # el del servidor no cambia
    assert p["modelos"]["C"]["modelo"] == "gemini-normal"                  # el original no se toca


def test_niveles_disponibles_y_errores():
    assert perfiles.niveles_disponibles(perfil_prueba()) == ["normal", "alto"]
    assert perfiles.niveles_disponibles({"modelos": {}}) == ["normal"]
    assert perfiles.niveles_disponibles(None) == ["normal"]
    with pytest.raises(ValueError):
        perfiles.aplicar_nivel({"modelos": {}}, "alto")
    p = perfil_prueba()
    p["niveles"]["alto"]["verificador"] = {"modelo": "otro"}
    with pytest.raises(ValueError, match="verificador"):
        perfiles.aplicar_nivel(p, "alto")


def test_perfil_del_repositorio_carga_con_nivel_alto_si_esta_definido():
    p = perfiles.cargar("pc")
    for nv in perfiles.niveles_disponibles(p):
        alto = perfiles.aplicar_nivel(p, nv)
        rotacion = {perfiles.identidad(d) for d in alto["modelos"].values()}
        assert perfiles.identidad(alto["verificador_respaldo"]) not in rotacion


# --- adaptadores ------------------------------------------------------------------------------------
def test_argumentos_extra_van_antes_del_guion_final():
    alto = perfiles.aplicar_nivel(perfil_prueba(), "alto")
    a, b = AdaptadorCLI(alto["modelos"]["A"]), AdaptadorCLI(alto["modelos"]["B"])
    assert a.argumentos == ["-p", "--output-format", "json", "--tools", "", "--model", "claude-fable-5-2"]
    assert b.argumentos == ["exec", "--sandbox", "read-only", "-m", "gpt-6.3-astra",
                            "-c", "model_reasoning_effort=high", "-"]
    assert AdaptadorCLI(perfil_prueba()["modelos"]["B"]).argumentos == ["exec", "--sandbox", "read-only", "-"]


def test_recursos_por_nivel():
    normal = Recursos.desde_perfil(perfil_prueba())
    alto = Recursos.desde_perfil(perfil_prueba(), "alto")
    assert (normal.nivel, alto.nivel) == ("normal", "alto")
    assert isinstance(alto.modelos["C"], AdaptadorGemini) and alto.modelos["C"].modelo == "gemini-alto"
    assert normal.modelos["C"].modelo == "gemini-normal"


def test_respaldo_que_entra_en_la_rotacion_del_nivel_se_descarta():
    """Si el nivel Alto usa en la rotación el modelo del respaldo y no cambia el respaldo, no se usa."""
    p = perfil_prueba()
    del p["niveles"]["alto"]["verificador_respaldo"]
    alto = perfiles.aplicar_nivel(p, "alto")
    assert candidatos_verificador(None, alto) == []


def test_nivel_que_verifica_con_el_respaldo(tmp_path, monkeypatch):
    """Decisión del dueño (20 dic 2026): Qwen verifica en «Normal»; en «Alto», el respaldo Gemini.
    El del servidor queda detrás: lo sigue usando la anonimización (solo admite un modelo local)."""
    from tresia.adaptadores import AdaptadorOllama
    disponibles = {"ollama": True, "gemini": True}
    monkeypatch.setattr(AdaptadorOllama, "disponible", lambda self: (disponibles["ollama"], "apagado"))
    monkeypatch.setattr(AdaptadorGemini, "disponible", lambda self: (disponibles["gemini"], "sin clave"))
    p = perfil_prueba()
    p["niveles"]["alto"]["usar_verificador_servidor"] = False
    tipos = lambda perfil, run=None: [type(a).__name__ for a, _ in candidatos_verificador(run, perfil)]  # noqa: E731

    assert tipos(perfiles.aplicar_nivel(p, "normal")) == ["AdaptadorOllama", "AdaptadorGemini"]
    alto = perfiles.aplicar_nivel(p, "alto")
    run = Ejecucion.crear(tmp_path, "Caso")
    assert tipos(alto, run) == ["AdaptadorGemini", "AdaptadorOllama"]
    assert [a.local for a, _ in candidatos_verificador(run, alto)] == [False, True]   # la anonimización toma el local
    disponibles["ollama"] = False
    assert tipos(alto, run) == ["AdaptadorGemini"]
    assert not Ejecucion.abrir(run.carpeta).estado.get("avisos")          # elegido por el nivel: sin aviso
    disponibles.update(ollama=True, gemini=False)
    assert tipos(alto, run) == ["AdaptadorOllama"]
    assert "previsto para este nivel" in Ejecucion.abrir(run.carpeta).estado["avisos"][-1]["texto"]


# --- ejecución y registro ---------------------------------------------------------------------------
class Falso:
    definicion = {}


def test_nivel_queda_como_decision_y_en_cada_llamada(tmp_path):
    run = Ejecucion.crear(tmp_path, "Caso de prueba")
    assert nivel(run) == "normal"
    fijar_nivel(run, "alto", "Pregunta delicada")
    assert nivel(run) == "alto"
    assert any(d["tipo"] == "nivel_modelos" and d["nivel"] == "alto" for d in run.decisiones())
    consumo.registrar(run, "fase_a", "E1", "prompt", "2026-12-19T10:00:00", 1.0,
                      respuesta=Respuesta("{}", "{}", 1.0), adaptador=Falso(), etiqueta="A")
    assert consumo.llamadas(run)[-1]["nivel"] == "alto"
    with pytest.raises(ValueError):
        fijar_nivel(run, "maximo")


def test_ocultador_tapa_los_modelos_del_nivel_alto():
    ocultar = vistas.Ocultador(perfil_prueba())
    texto = ocultar("Falló gpt-6.3-astra; luego claude-fable-5-2 y gemini-respaldo-alto con esfuerzo high.")
    assert "astra" not in texto and "fable" not in texto
    assert "high" in texto                                                 # «high» no es un nombre de modelo


# --- interfaz ---------------------------------------------------------------------------------------
@pytest.fixture
def app_con_niveles(tmp_path, monkeypatch):
    creados = []

    def desde_perfil(perfil, nv="normal"):
        creados.append(nv)
        return Recursos(modelos={}, verificadores=lambda run, ficha: [], nivel=nv)

    monkeypatch.setattr(S.Recursos, "desde_perfil", staticmethod(desde_perfil))
    normal = Recursos(modelos={}, verificadores=lambda run, ficha: [])
    app = Aplicacion(tmp_path / "ejecuciones", perfil=perfil_prueba(), recursos=normal)
    servidor = crear_servidor(app, 0)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    yield app, Cliente(app), creados, normal
    servidor.shutdown()
    servidor.server_close()


def test_formulario_ofrece_el_nivel_y_la_ejecucion_lo_guarda(app_con_niveles):
    app, cliente, creados, normal = app_con_niveles
    _, pagina, _ = cliente.get("/")
    assert "Nivel de los modelos" in pagina and 'value="alto"' in pagina
    estado, _, destino = cliente.post("/nueva", {"nombre": "Consulta compleja", "modo": "manual", "nivel": "alto"})
    assert estado == 303
    ident = destino.removeprefix("/e/")
    app.trabajos.esperar(app.base / ident, 30)
    run = Ejecucion.abrir(app.base / ident)
    assert nivel(run) == "alto"
    _, pagina, _ = cliente.get(destino)
    assert "Nivel de los modelos: <strong>Alto</strong>" in pagina
    for secreto in ("astra", "fable", "gemini-alto"):
        assert secreto not in pagina

    # Recursos por ejecución: en automático, el nivel Alto usa los suyos (creados una sola vez).
    run.estado["config"]["modo"] = "automatico"
    assert app.recursos_para(run).nivel == "alto"
    assert app.recursos_para(run).nivel == "alto"
    assert creados == ["alto"]
    run.estado["config"]["nivel"] = "normal"
    assert app.recursos_para(run) is normal


def test_nivel_desconocido_en_el_formulario_se_ignora(app_con_niveles):
    app, cliente, _, _ = app_con_niveles
    _, _, destino = cliente.post("/nueva", {"nombre": "Otro caso", "modo": "manual", "nivel": "maximo"})
    ident = destino.removeprefix("/e/")
    app.trabajos.esperar(app.base / ident, 30)
    assert nivel(Ejecucion.abrir(app.base / ident)) == "normal"


def test_sin_niveles_en_el_perfil_no_se_ofrece_el_campo(tmp_path):
    app = Aplicacion(tmp_path / "e", perfil={"modelos": {}}, recursos=Recursos(modelos={}, verificadores=lambda r, f: []))
    servidor = crear_servidor(app, 0)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    try:
        _, pagina, _ = Cliente(app).get("/")
        assert "Nivel de los modelos" not in pagina
    finally:
        servidor.shutdown()
        servidor.server_close()


def test_error_de_claude_muestra_el_motivo_del_json():
    """Sin créditos para un modelo, Claude sale con código 1, stderr vacío y el motivo en el JSON."""
    import sys
    from tresia.adaptadores import AdaptadorError
    guion = ("import json,sys; sys.stdin.read(); "
             "print(json.dumps({'is_error': True, 'result': 'You are out of usage credits.'})); sys.exit(1)")
    a = AdaptadorCLI({"proveedor": "claude", "tipo": "cli", "ejecutable": sys.executable,
                      "argumentos": ["-c", guion], "salida": "claude_json"})
    with pytest.raises(AdaptadorError, match="out of usage credits"):
        a.llamar("hola")
