"""Ventana de configuración: elegir los modelos (PROPUESTA-SSB131 §7 bis, entrega 3)."""

import json
import re
import threading

import pytest

from test_interfaz import Cliente
from test_nivel_modelos import perfil_prueba
from tresia import perfiles
from tresia.interfaz.servidor import Aplicacion, crear_servidor
from tresia.motor import Ejecucion
from tresia.motor import modelos as M
from tresia.motor import preparacion as P
from tresia.motor.llamadas import Recursos, candidatos_verificador, usos_del_respaldo

CATALOGO = {"modelos": {
    "claude": {"nombre": "Claude base", "familia": "Claude", "conexion": "A", "coste": "medio"},
    "opus": {"nombre": "Claude Opus", "familia": "Claude", "conexion": "A", "coste": "alto",
             "cambios": {"argumentos_extra": ["--model", "claude-opus"]}},
    "gpt": {"nombre": "GPT base", "familia": "ChatGPT", "conexion": "B", "coste": "medio"},
    "gem": {"nombre": "Gemini normal", "familia": "Gemini", "conexion": "C", "cambios": {"modelo": "gemini-normal"}},
    "gem2": {"nombre": "Gemini dos", "familia": "Gemini", "conexion": "C", "cambios": {"modelo": "gemini-dos"}},
    "servidor": {"nombre": "Servidor", "familia": "Local", "conexion": "verificador"},
}}


def perfil():
    p = perfil_prueba()
    p["verificador"] = {**p["verificador"], "modelo": "qwen", "url_base": "http://127.0.0.1:9", "habilitado": True}
    p["web"] = {"modelos": {"A": {"tiempo_maximo": 1800}, "B": {"tiempo_maximo": 1700}}}      # C no busca en la web
    return p


SI = lambda m: (True, "")  # noqa: E731


@pytest.fixture
def cat(monkeypatch):
    monkeypatch.setattr(M, "disponible", SI)
    return M.catalogo_de(perfil(), CATALOGO)


def validar(cat, consejo, verificador="servidor", tipo="mejorar", esta=SI):
    return M.validar({"consejo": consejo, "verificador": verificador}, cat, tipo, esta)


def test_catalogo_y_valores_por_defecto(cat):
    d = M.por_defecto(perfil(), cat)
    assert d == {"nivel": "normal", "consejo": ["claude", "gpt", "gem"], "verificador": "servidor"}
    alto = M.por_defecto(perfil(), cat, "alto")          # no están en el catálogo: se añaden solos
    assert len(set(alto["consejo"])) == 3 and all(i in cat for i in alto["consejo"])
    assert cat[alto["consejo"][2]].definicion["modelo"] == "gemini-alto"
    p = perfil()
    p["niveles"]["alto"]["usar_verificador_servidor"] = False
    c = M.catalogo_de(p, CATALOGO)
    assert c[M.por_defecto(p, c, "alto")["verificador"]].definicion["modelo"] == "gemini-respaldo-alto"
    assert not M.configurable({"modelos": {"A": {"proveedor": "x"}}}) and not M.configurable(None)


def test_catalogo_del_repositorio():
    p = perfiles.cargar("pc")
    c = M.catalogo_de(p)
    texto = (perfiles.CARPETA / "catalogo.toml").read_text(encoding="utf-8")
    assert "http" not in texto and "AIza" not in texto
    for nv in perfiles.niveles_disponibles(p):
        d = M.por_defecto(p, c, nv)
        assert len(set(d["consejo"])) == 3 and M.validar(d, c, "explorar", SI) == ([], [])


def test_reglas_con_propuesta_de_arreglo(cat):
    assert validar(cat, ["claude", "gpt", "gem"]) == ([], [])
    [e], _ = validar(cat, ["claude", "gpt"])
    assert "has marcado 2" in e and "Propuesta: «Gemini" in e           # la familia que falta
    [e], _ = validar(cat, ["claude", "gpt", "gem", "opus"])
    assert "Quita los que sobran" in e
    [e], _ = validar(cat, ["claude", "gpt", "gem"], "gem")
    assert "no puede verificar su propio trabajo" in e and "Propuesta de verificador:" in e
    [e], _ = validar(cat, ["claude", "gpt", "gem"], "")
    assert "Falta el verificador" in e
    [e], _ = validar(cat, ["claude", "gpt", "servidor"], "gem")
    assert "solo sirve de verificador" in e
    [e], _ = validar(cat, ["claude", "gpt", "gem"], tipo="explorar")
    assert "no puede buscar en la web" in e and "Propuesta: «" in e and "gemini" not in e.split("Propuesta")[1].lower()
    [e], _ = validar(cat, ["claude", "gpt", "gem"], esta=lambda m: (m.id != "gpt", "no instalado"))
    assert "GPT base» no está disponible" in e and "no instalado" in e
    assert "ya no está en el catálogo" in validar(cat, ["claude", "gpt", "fantasma"])[0][0]
    errores, [aviso] = validar(cat, ["claude", "opus", "gpt"])           # misma familia: solo se avisa
    assert not errores and "familia Claude" in aviso


def test_letras_al_azar_y_perfil_elegido(cat, tmp_path):
    run = Ejecucion.crear(tmp_path, "Caso")
    e = {"nivel": "normal", "consejo": ["claude", "opus", "gpt"], "verificador": "gem"}
    repartos = set()
    for _ in range(60):
        M.asignar(run, e, cat, "dueno")
        repartos.add(tuple(run.estado["config"]["modelos"]["consejo"].values()))
    assert len(repartos) > 1 and all(sorted(r) == ["claude", "gpt", "opus"] for r in repartos)
    elegidos = Ejecucion.abrir(run.carpeta).estado["config"]["modelos"]
    assert "http" not in json.dumps(elegidos)
    p = M.perfil_elegido(perfil(), elegidos, cat)
    r = Recursos.desde_perfil(p)
    for letra, id_ in elegidos["consejo"].items():
        assert r.modelos[letra].definicion == cat[id_].definicion
        assert r.modelo(letra, web=True).tiempo_maximo == (1700 if id_ == "gpt" else 1800)   # la web sigue al modelo
    assert p["verificador_respaldo"]["modelo"] == "gemini-normal" and p["verificador"]["respaldo_primero"]
    # Con el del servidor, el respaldo es uno que no esté en el consejo.
    M.asignar(run, {**e, "verificador": "servidor"}, cat)
    p = M.perfil_elegido(perfil(), run.estado["config"]["modelos"], cat)
    assert not p["verificador"]["respaldo_primero"] and p["verificador_respaldo"]["modelo"] == "gemini-alto"
    with pytest.raises(ValueError, match="catálogo"):
        M.perfil_elegido(perfil(), {"consejo": {"A": "x", "B": "gpt", "C": "gem"}, "verificador": "gem2"}, cat)
    run.estado["identidades"]["fase_a:E1"] = "B"
    with pytest.raises(ValueError, match="antes de que empiece"):
        M.asignar(run, e, cat)


def test_verificador_elegido_no_cuenta_como_respaldo(cat, tmp_path, monkeypatch):
    from tresia.adaptadores import AdaptadorGemini, AdaptadorOllama
    monkeypatch.setattr(AdaptadorOllama, "disponible", lambda self: (True, ""))
    monkeypatch.setattr(AdaptadorGemini, "disponible", lambda self: (True, ""))
    run = Ejecucion.crear(tmp_path, "Caso")
    M.asignar(run, {"consejo": ["claude", "opus", "gpt"], "verificador": "gem"}, cat, "dueno")
    p = M.perfil_elegido(perfil(), run.estado["config"]["modelos"], cat)
    (primero, ident), (segundo, _) = candidatos_verificador(run, p)
    assert ident == "gemini:gemini-normal" and segundo.local              # la anonimización sigue teniendo uno local
    run.estado["pendientes"] = {"fusion": {"V": {"papel": "verifier", "estado": "recibida", "via": "modelo"}}}
    run.estado["identidades"]["fusion:V"] = ident
    assert usos_del_respaldo(run) == []
    run.estado["identidades"]["fusion:V"] = "ollama:qwen"
    assert usos_del_respaldo(run) == [("fusion", "V")]


def test_estimacion(tmp_path):
    run = Ejecucion.crear(tmp_path, "Caso", {"tipo_encargo": "explorar"})
    assert M.estimar(run)["supuesto"]
    run.escribir("ficha.json", {"rondas": 3, "panel": [{}] * 6})
    assert M.estimar(run)["total"] == 29                                  # la ejecución real del 20 dic 2026
    otro = Ejecucion.crear(tmp_path, "Otro")
    otro.escribir("ficha.json", {"caras": []})
    assert M.estimar(otro)["total"] == 11                                 # las reales de noviembre, sin miradas


# --- interfaz ---------------------------------------------------------------------------------------
@pytest.fixture
def web(tmp_path, cat):
    vacio = Recursos(modelos={}, verificadores=lambda run, ficha: [])
    app = Aplicacion(tmp_path / "e", perfil=perfil(), recursos=vacio, catalogo=CATALOGO)
    servidor = crear_servidor(app, 0)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    yield app, Cliente(app)
    servidor.shutdown()
    servidor.server_close()


def crear(app, c, **datos):
    _, _, destino = c.post("/nueva", {"nombre": "Caso", "modo": "automatico", **datos})
    ident = destino.split("/")[2]
    app.trabajos.esperar(app.base / ident)
    return ident, destino


def test_ventana_de_punta_a_punta(web):
    app, c = web
    ident, destino = crear(app, c, elegir_modelos="si")
    assert destino == f"/e/{ident}/modelos"
    pagina = c.get(destino)[1]
    assert set(re.findall(r'name="consejo" value="(\w+)"[^>]*checked', pagina)) == {"claude", "gpt", "gem"}
    assert "llamadas al consejo" in pagina
    alto = c.get(destino + "?nivel=alto")[1]
    assert 'name="nivel" value="alto"' in alto and 'value="claude" aria-label="Claude base en el consejo" checked' not in alto
    estado, pagina, _ = c.post(destino, [("consejo", "claude"), ("consejo", "opus"), ("verificador", "gem")])
    assert estado == 200 and "has marcado 2" in pagina                     # se conserva lo marcado
    assert set(re.findall(r'name="consejo" value="(\w+)"[^>]*checked', pagina)) == {"claude", "opus"}
    _, _, ir = c.post(destino, [("consejo", "claude"), ("consejo", "opus"), ("consejo", "gpt"), ("verificador", "gem")])
    pagina = c.get(ir)[1]
    assert "Modelos guardados" in pagina and "elegidos por ti" in pagina and "familia" in pagina
    run = Ejecucion.abrir(app.base / ident)
    r = app.recursos_para(run)
    assert {m.definicion.get("argumentos_extra", [""])[-1] for m in r.modelos.values()} == {"", "claude-opus"}
    assert app.recursos_para(run) is r
    # Cuando el consejo ya ha trabajado, se cierra.
    run.estado["identidades"]["fase_a:E1"] = "A"
    run.guardar()
    assert c.post(destino, {"verificador": "gem"})[2] == f"/e/{ident}"
    assert "Ya no se pueden cambiar" in c.get(f"/e/{ident}")[1]


def test_sin_elegir_tambien_se_reparten_las_letras(web):
    app, c = web
    ident, destino = crear(app, c)
    assert destino == f"/e/{ident}"
    m = Ejecucion.abrir(app.base / ident).estado["config"]["modelos"]
    assert m["origen"] == "nivel" and sorted(m["consejo"].values()) == ["claude", "gem", "gpt"]
    pagina = c.get(destino)[1]
    assert "los del nivel Normal" in pagina and "Claude base" not in pagina
    manual, _ = crear(app, c, modo="manual", nombre="Otro caso")
    assert "modelos" not in Ejecucion.abrir(app.base / manual).estado["config"]
    c.post(f"/e/{manual}/modo", {"modo": "automatico"})
    app.trabajos.esperar(app.base / manual)
    assert Ejecucion.abrir(app.base / manual).estado["config"]["modelos"]


def test_informe_lista_los_modelos_sin_decir_quien_es_quien(web):
    from tresia.motor.informe import generar_informe
    app, c = web
    ident, _ = crear(app, c)
    informe = generar_informe(Ejecucion.abrir(app.base / ident))
    assert "- Consejo: Claude base; GPT base; Gemini normal." in informe and "- Verificador: Servidor." in informe


def test_idea_relanzada_reutiliza_y_entrevistador_elegido(web):
    app, c = web
    assert "Modelo que te entrevista" in c.get("/ideas")[1]
    idea = P.Idea.crear(app.ideas.base, "Una app", entrevistador="gpt")
    assert app.ideas.entrevistador("normal", "gpt").definicion["ejecutable"] == "codex"
    assert app.ideas.entrevistador("normal").definicion["ejecutable"] == "claude"
    with pytest.raises(ValueError):
        app.ideas.entrevistador("normal", "fantasma")
    P.guardar_ficha(idea, {"titulo": "App", "problema": "p", "propuesta": "q"})
    P.aprobar_ficha(idea, P.ficha_desde_borrador(idea), "vale")

    def lanzar():
        _, _, destino = c.post(f"/i/{idea.carpeta.name}/lanzar", {"nivel": "normal"})
        app.trabajos.esperar(app.base / destino.split("/")[2])
        return destino

    destino = lanzar()
    c.post(destino + "/modelos", [("consejo", "claude"), ("consejo", "opus"), ("consejo", "gpt"), ("verificador", "gem")])
    import time
    time.sleep(1.1)                    # la carpeta de la ejecución lleva la hora con segundos
    m = Ejecucion.abrir(app.base / lanzar().split("/")[2]).estado["config"]["modelos"]
    assert m["origen"] == "dueno" and sorted(m["consejo"].values()) == ["claude", "gpt", "opus"]
    assert "no está disponible" in c.get(c.post("/ideas/nueva", {"texto": "x", "entrevistador": "servidor"})[2])[1]
