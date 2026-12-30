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
    propuestas = [p for p in prompts if "You design workable proposals" in p]
    [sintesis] = [p for p in prompts if "You write the short summary" in p]
    assert len(propuestas) == 3 and "### proposals" in sintesis and "### owner_ideas" not in sintesis
    [ataque] = [p for p in prompts if "You are the attacker" in p]
    assert "This is not a medical case" in ataque


def test_informe_general_sin_molde_medico(tmp_path):
    run, _, _ = _terminada(tmp_path)
    informe = run.leer("informe.md")
    for medico in ("Tratamientos", "Ensayos clínicos", "diagnóstico", "médicos", "clínica debe"):
        assert medico not in informe, medico
    for propio in ("## 1. Respuestas posibles", "## 2. Opciones que puedes tomar", "## 3. Proyectos y programas",
                   "No es asesoramiento financiero", "«Comprobada» quiere decir"):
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


# --- propuestas finales y resumen ---------------------------------------------------------------------------
def test_resumen_delante_e_informe_intacto(tmp_path):
    run, estado, _ = _terminada(tmp_path)
    resumen = run.leer("resumen.md")
    assert estado.espera == "dueno" and "**Así no, pero sí de otra manera.**" in resumen
    assert "La propusieron 3 de 3 modelos." in resumen                  # lo cuenta el motor; P99 no existe y no cuenta
    assert "https://example.org/A" in resumen and "sin verificar" in resumen
    assert "Las ideas que pediste" not in resumen
    assert "## 1. Respuestas posibles" in run.leer("informe.md") and "Así no, pero" not in run.leer("informe.md")


def test_una_idea_del_dueno_repite_solo_el_resumen(tmp_path):
    from tresia.motor import sintesis
    run = _terminada(tmp_path)[0]
    informe = run.leer("informe.md")
    with pytest.raises(ValueError, match="al menos una idea"):
        sintesis.pedir(run, "  ")
    tarjetas._pedir_propuestas(run, {"ideas": "Vender por suscripción\n\n"})
    rec, modelos = recursos()
    estado = avanzar(run, rec)
    prompts = [p for m in modelos.values() for p in m.prompts]
    assert estado.espera == "dueno" and len(prompts) == 4 and all("Vender por suscripción" in p for p in prompts)
    resumen = run.leer("resumen.md")
    assert "### Vender por suscripción" in resumen and "**Funciona con cambios.** En un país sí" in resumen
    assert "funciona con cambios; funciona con cambios; no funciona" in resumen or "no funciona" in resumen
    assert run.leer("informe.md") == informe and run.existe("sintesis/resumen_1.md")
    run.aprobar()
    assert avanzar(run, None).terminada
    with pytest.raises(ValueError, match="antes de aprobarlo"):
        sintesis.pedir(run, "Otra idea")


def test_ejecucion_con_informe_hecho_antes_de_existir_el_resumen(tmp_path):
    """Aprobar sin pedir el resumen cierra la ejecución sin gastar llamadas."""
    run = _terminada(tmp_path)[0]
    (run.carpeta / "resumen.md").unlink()
    run.estado["pendientes"] = {k: v for k, v in run.estado["pendientes"].items() if "final" not in k and "sintesis" not in k}
    run.guardar()
    run.aprobar()
    rec, modelos = recursos()
    assert avanzar(run, rec).terminada and not any(m.prompts for m in modelos.values())


def test_el_resumen_no_aparece_en_lo_medico(tmp_path):
    from tresia.motor import sintesis
    run, _, _ = _terminada(tmp_path, ambito="medico", rondas="1")
    assert run.existe("informe.md") and not run.existe("resumen.md")
    with pytest.raises(ValueError):
        sintesis.pedir(run, "Una idea")


def test_pagina_del_resumen_y_del_informe(tmp_path):
    from dataclasses import asdict
    from tresia.interfaz.servidor import Aplicacion
    from tresia.motor import Ejecucion
    run, estado, _ = _terminada(tmp_path)
    run.escribir("interfaz.json", {"estado": asdict(estado), "error": None, "fecha": ""})
    app = Aplicacion(tmp_path)
    html = app.render("ejecucion.html", **app.contexto_ejecucion(run.carpeta.name, Ejecucion.abrir(run.carpeta)))
    assert "Respuesta corta" in html and "/informe" in html and "pedir_propuestas" in html
    assert "1. Respuestas posibles" not in html                         # el informe largo, en su página


def test_version_para_imprimir_resumen_y_luego_informe(tmp_path):
    import http.client
    import threading
    from tresia.interfaz.servidor import Aplicacion, crear_servidor
    run, _, _ = _terminada(tmp_path)
    servidor = crear_servidor(Aplicacion(tmp_path), 0)
    puerto = servidor.server_address[1]
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    try:
        c = http.client.HTTPConnection("127.0.0.1", puerto)
        c.request("GET", f"/e/{run.carpeta.name}/final")
        r = c.getresponse()
        html = r.read().decode("utf-8")
    finally:
        servidor.shutdown()
        servidor.server_close()
    assert r.status == 200 and "data-imprimir" in html and "todavía no está aprobado" in html
    assert html.index("Respuesta corta") < html.index("1. Respuestas posibles")
    assert "<details>" not in html                                      # en papel no se puede desplegar nada


def test_el_entrevistador_dice_que_mira_cada_experto():
    cuerpo = papeles.cargar("interviewer").cuerpo
    assert "what this one should look at" in cuerpo and "one kind of expert per line" in cuerpo


def test_lo_abierto_llega_a_los_investigadores_y_al_informe():
    f = {"pregunta": "p", "hechos": [], "descartado": [], "probado": [], "consultados": [], "restricciones": [], "panel": [],
         "apuestas": ["Cobrar una cuota"], "abierto": ["Quién paga", "Por dónde empezar"]}
    caso = X._caso(f)
    assert caso["bets"] == ["Cobrar una cuota"]
    assert caso["open_points"][0] == {"id": "A1", "point": "Quién paga"}
    assert "open_points" not in X._caso({**f, "abierto": [], "apuestas": []})
    u = {"tratamientos": [{"nombre": "Una aseguradora", "abiertos": ["A1"], "fuentes": 2, "una_sola_fuente": False}]}
    texto = "\n".join(X._lo_abierto(f, u))
    assert "**Quién paga** Una aseguradora" in texto and "**Por dónde empezar** Nadie trajo alternativas" in texto
