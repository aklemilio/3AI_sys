"""«Explorar opciones» fuera de lo médico: ámbito de la ficha, papeles propios, sin bases médicas e informe."""

import re

import pytest

from test_exploracion import caso, recursos, sin_red  # noqa: F401
from tresia import papeles
from tresia.interfaz import tarjetas
from tresia.motor import busqueda, exploracion as X
from tresia.motor.flujo import avanzar

FICHA = {"ambito": "general", "pregunta": "¿Merece la pena?", "rondas": "2",
         "panel": "Promotor rural: márgenes\nAsesor de inversión: retorno"}


def _terminada(tmp_path, **cambios):
    run = caso(tmp_path)
    rec, modelos = recursos()
    avanzar(run, rec)
    tarjetas._explorar_ficha(run, FICHA | cambios)
    run.aprobar()
    return run, avanzar(run, rec), [p for m in modelos.values() for p in m.prompts]


def test_general_no_para_en_busquedas_medicas_y_usa_sus_papeles(tmp_path, monkeypatch):
    def prohibido(*a, **k):
        raise AssertionError("un caso no médico no lanza búsquedas en bases médicas")
    monkeypatch.setattr(busqueda, "lanzar", prohibido)
    monkeypatch.setattr(busqueda, "proponer", prohibido)
    run, estado, prompts = _terminada(tmp_path)
    assert estado.fase == "informe"
    assert not any(d["tipo"] == "busquedas_aprobadas" for d in run.decisiones())    # nadie aprobó nada por el dueño
    rondas = [p for p in prompts if "task «round»" in p]
    panel = [p for p in prompts if "You review, as an experienced specialist" in p]
    assert len(rondas) == 6 and len(panel) == 6                                     # 2 rondas y 2 expertos, 3 modelos
    assert all("This is not a medical case" in p and "ClinicalTrials" not in p for p in rondas + panel)
    [ataque] = [p for p in prompts if "You are the attacker" in p]
    assert "This is not a medical case" in ataque


def test_informe_general_sin_molde_medico(tmp_path):
    run, _, _ = _terminada(tmp_path)
    informe = run.leer("informe.md")
    for medico in ("Tratamientos", "Ensayos clínicos", "diagnóstico", "médicos", "clínica debe"):
        assert medico not in informe, medico
    for propio in ("## 1. Respuestas posibles", "## 2. Opciones que puedes tomar", "## 3. Proyectos y programas",
                   "No es asesoramiento financiero", "«sin comprobar»"):
        assert propio in informe, propio


def test_una_fuente_fuera_de_las_bases_medicas_no_es_falsa(monkeypatch):
    monkeypatch.setattr(busqueda, "europepmc", lambda *a, **k: [])
    ley = {"title": "Ley de ordenación de la edificación", "url": "https://example.org/ley"}
    articulo = {"title": "Cohousing prices", "doi": "10.1000/x"}
    assert busqueda._buscar_general(ley)[0] == "no_comprobada"
    assert busqueda._buscar_general(articulo)[0] == "no_comprobada"
    assert busqueda._buscar_referencia(articulo)[0] == "no_encontrada"              # en lo médico no cambia


def test_ficha_sin_ambito_es_medica(tmp_path):
    run, estado, prompts = _terminada(tmp_path, ambito="")
    assert X.ficha(run)["ambito"] == "medico" and not X.es_general({"tipo": "explorar"})
    assert estado.paso == "busquedas_1"
    assert all("This is not a medical case" not in p for p in prompts)
    assert X.valores_de_ficha({k: v for k, v in X.ficha(run).items() if k != "ambito"})["ambito"] == "medico"


def test_ambito_desconocido_se_rechaza(tmp_path):
    run = caso(tmp_path)
    avanzar(run, recursos()[0])
    with pytest.raises(ValueError, match="médico"):
        tarjetas._explorar_ficha(run, FICHA | {"ambito": "otro"})


def test_papeles_generales_comparten_esquema():
    assert papeles.esquema_de("researcher-general", "round") == papeles.esquema_de("researcher", "round")
    assert papeles.esquema_de("specialist-review-general") == papeles.esquema_de("specialist-review")
    for papel in ("researcher-general", "specialist-review-general"):
        assert not re.search(r"patient|dose|PubMed|clinical", papeles.cargar(papel).cuerpo)


def test_la_tarjeta_pide_el_ambito_y_avisa_de_un_panel_de_una_linea(tmp_path):
    from dataclasses import asdict
    from tresia.interfaz.servidor import Aplicacion
    from tresia.motor import Ejecucion
    run = caso(tmp_path)
    app = Aplicacion(tmp_path)

    def pagina():
        estado = asdict(avanzar(run, None))
        run.escribir("interfaz.json", {"estado": estado, "error": None, "fecha": ""})
        return app.render("ejecucion.html", **app.contexto_ejecucion(run.carpeta.name, Ejecucion.abrir(run.carpeta)))
    html = pagina()
    assert html.count('name="ambito"') == 2 and 'required checked' not in html      # se elige: nada marcado de antemano
    tarjetas._explorar_ficha(run, FICHA | {"panel": "Expertos: promotor, gestor y asesor"})
    html = pagina()
    assert "una sola línea" in html and "Otro: negocio" in html
