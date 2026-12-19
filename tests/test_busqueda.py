"""Entrega 2 de «Explorar opciones» (PROPUESTA-H14 §4): búsqueda web de cada modelo, búsquedas del
motor aprobadas por el dueño, agrupación del verificador y comprobación de fuentes. Sin red."""

import json

import pytest

from test_exploracion import RONDA, Investigador, Verificador, caso, sin_red  # noqa: F401
from tresia import perfiles
from tresia.adaptadores import http
from tresia.motor import anonimizacion, busqueda, exploracion as X
from tresia.motor.flujo import avanzar
from tresia.motor.llamadas import Recursos


def test_perfil_web_solo_encima_y_sin_busqueda_por_defecto():
    p = perfiles.cargar("pc")
    assert 'web_search="disabled"' in p["modelos"]["B"]["argumentos"]          # Codex busca si no se le dice
    assert p["modelos"]["A"]["argumentos"][-2:] == ["--tools", ""]
    web = perfiles.aplicar_web(perfiles.aplicar_nivel(p, "normal"))
    assert "WebSearch,WebFetch" in web["A"]["argumentos"] and 'web_search="live"' in web["B"]["argumentos"]
    assert web["C"]["busqueda_web"] is True and not p["modelos"]["C"].get("busqueda_web")


def test_recursos_usan_el_modelo_web_solo_en_fichas_web():
    normal, con_web = Investigador("A"), Investigador("A")
    rec = Recursos(modelos={"A": normal}, verificadores=lambda r, f: [], modelos_web={"A": con_web})
    assert rec.modelo("A") is normal and rec.modelo("A", web=True) is con_web
    assert Recursos(modelos={"A": normal}, verificadores=lambda r, f: []).modelo("A", web=True) is normal


def test_gemini_anade_google_search_solo_si_se_pide(monkeypatch):
    enviados = []
    monkeypatch.setattr(http, "leer_clave", lambda d: "k")
    monkeypatch.setattr(http, "_post_json", lambda url, cuerpo, cab, t: enviados.append(cuerpo) or
                        {"candidates": [{"content": {"parts": [{"text": "{}"}]}}]})
    base = {"proveedor": "gemini", "tipo": "gemini", "modelo": "m", "url_base": "https://x"}
    http.AdaptadorGemini(base)._llamar("hola")
    http.AdaptadorGemini({**base, "busqueda_web": True})._llamar("hola")
    assert "tools" not in enviados[0] and enviados[1]["tools"] == [{"google_search": {}}]


def _con_ficha(tmp_path, rondas="2"):
    run = caso(tmp_path)
    avanzar(run, None)
    X.crear_ficha(run, {"pregunta": "¿Qué pasa?", "panel": "Reumatología", "rondas": rondas})
    run.aprobar()
    return run


def _ronda_hecha(tmp_path, rondas="2"):
    run = _con_ficha(tmp_path, rondas)
    modelos = {l: Investigador(l) for l in "ABC"}
    v = Verificador()
    rec = Recursos(modelos=modelos, verificadores=lambda r, f: [(v, "verificador-falso")])
    return run, rec, avanzar(run, rec), v


def test_busquedas_con_datos_del_caso_no_salen(tmp_path):
    run, _, estado, _ = _ronda_hecha(tmp_path)
    assert estado.paso == "busquedas_1"
    # Una búsqueda con un marcador de la anonimización no se propone; una añadida a mano se rechaza.
    datos = run.leer(X._ruta(1, "I1"))
    datos["searches"] = ["[persona 1] fever", "Schnitzler syndrome anakinra"]
    run.escribir(X._ruta(1, "I1"), datos)
    r = busqueda.proponer(run, 1)
    assert "Schnitzler syndrome anakinra" in r["propuestas"] and r["descartadas_por_privacidad"] == 1
    with pytest.raises(ValueError, match="datos del caso"):
        busqueda.aprobar(run, 1, [], ["[centro 1] rheumatology"])


def test_busquedas_aprobadas_se_lanzan_y_un_servicio_caido_no_para(tmp_path, monkeypatch):
    run, rec, _, _ = _ronda_hecha(tmp_path)
    busqueda.aprobar(run, 1, ["adult onset Still disease ferritin"])
    real = busqueda._obtener
    monkeypatch.setattr(busqueda, "_obtener", lambda url: (_ for _ in ()).throw(OSError("caído"))
                        if "clinicaltrials" in url else real(url))
    r = busqueda.lanzar(run, 1)
    assert r["resultados"]["pubmed"] and r["resultados"]["europepmc"] and r["errores"]
    assert any("Búsquedas del motor" in a["texto"] for a in run.estado.get("avisos", []))
    res = busqueda.resultados_para_ronda(run, 1)
    assert len(res["articles"]) == 1 and res["articles"][0]["pmid"] == "123456"      # sin repetir


def test_sin_busquedas_propuestas_no_se_para(tmp_path, monkeypatch):
    sin = {k: {**v, "searches": []} for k, v in RONDA.items()}
    monkeypatch.setattr("test_exploracion.RONDA", sin)
    run, _, estado, _ = _ronda_hecha(tmp_path)
    assert estado.fase == "informe"


def test_agrupacion_del_verificador_y_numeros_raros(tmp_path):
    run = _con_ficha(tmp_path, "1")
    v = Verificador({"hypotheses": [[2, 3], [3, 99]], "treatments": [[1]]})     # 1 es Schnitzler (del panel)
    rec = Recursos(modelos={l: Investigador(l) for l in "ABC"}, verificadores=lambda r, f: [(v, "verificador-falso")])
    avanzar(run, rec)
    u = run.leer(X.UNION)
    still = next(h for h in u["hipotesis"] if "Still" in h["nombre"])
    assert len(u["hipotesis"]) == 2 and still["fuentes"] == 3                          # Still + monogénico juntos
    assert run.leer(X.AGRUPACION)["tratamientos"] == []                                # un grupo de uno no vale
    assert "task «group-findings»" in v.prompts[0] and "1. " in v.prompts[0]


def test_estados_de_las_fuentes(tmp_path, monkeypatch):
    run = caso(tmp_path)
    union = {"hipotesis": [{"nombre": "Still", "refs": ["pmid:1", "pmid:2", "doi:x", "titulo:t"]}],
             "tratamientos": [], "ensayos": [{"nombre": "Ensayo", "registro": "NCT99999999", "refs": []}],
             "referencias": [{"clave": "pmid:1", "pmid": "1", "title": "Anakinra in Still"},
                             {"clave": "pmid:2", "pmid": "2", "title": "Something real"},
                             {"clave": "doi:x", "doi": "10.1/x"},
                             {"clave": "titulo:t", "title": "Lost title"}],
             "numeros": {"pmid:1": 1, "pmid:2": 2, "doi:x": 3, "titulo:t": 4}}
    run.escribir(X.UNION, union)

    def obtener(url):
        if "esummary" in url and "id=1" in url:
            return {"result": {"1": {"title": "Anakinra in Still disease"}}}
        if "esummary" in url and "id=2" in url:
            return {"result": {"2": {"title": "A completely different paper about cats"}}}
        if "EXT_ID%3A1" in url:
            return {"resultList": {"result": [{"pmid": "1", "title": "Anakinra in Still disease",
                                               "abstractText": "We found that anakinra   reduced flares."}]}}
        if "DOI" in url:
            return {"resultList": {"result": [{"doi": "10.1/x", "title": "Doi paper", "abstractText": ""}]}}
        if "/studies/NCT99999999" in url:
            raise OSError("404")
        return {"resultList": {"result": []}}
    monkeypatch.setattr(busqueda, "_obtener", obtener)
    datos = busqueda.comprobar_existencia(run, union)
    assert datos["referencias"]["pmid:2"]["estado"] == "no_encontrada"          # el PMID no es ese artículo
    assert datos["ensayos"]["NCT99999999"]["existe"] is False
    assert busqueda.preparar_comprobacion(run) == ["F1"]
    run.escribir("investigacion/fuentes/F1.json", {"checks": [
        {"source": "1", "claim": "x", "verdict": "supports", "quote": "anakinra reduced flares."}]})
    final = busqueda.cerrar_comprobacion(run)["referencias"]
    assert final["pmid:1"]["final"] == "verificada"                               # cita con espacios normalizados
    assert final["doi:x"]["final"] == "sin_resumen" and final["titulo:t"]["final"] == "no_comprobada"


def test_cita_inventada_no_verifica(tmp_path):
    run = caso(tmp_path)
    union = {"hipotesis": [{"nombre": "Still", "refs": ["pmid:123456"]}], "tratamientos": [], "ensayos": [],
             "referencias": [{"clave": "pmid:123456", "pmid": "123456"}], "numeros": {"pmid:123456": 1}}
    run.escribir(X.UNION, union)
    busqueda.comprobar_existencia(run, union)
    busqueda.preparar_comprobacion(run)
    run.escribir("investigacion/fuentes/F1.json", {"checks": [
        {"source": "1", "claim": "x", "verdict": "supports", "quote": "Anakinra cures everything."}]})
    assert busqueda.cerrar_comprobacion(run)["referencias"]["pmid:123456"]["final"] == "no_apoya"


def test_gemini_reintenta_si_corta_por_recitacion(monkeypatch):
    enviados = []
    respuestas = [{"candidates": [{"finishReason": "RECITATION"}]},
                  {"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}]
    monkeypatch.setattr(http, "leer_clave", lambda d: "k")
    monkeypatch.setattr(http, "_post_json", lambda url, cuerpo, cab, t: enviados.append(cuerpo) or respuestas.pop(0))
    texto, _ = http.AdaptadorGemini({"proveedor": "gemini", "tipo": "gemini", "modelo": "m", "url_base": "https://x",
                                     "busqueda_web": True})._llamar("hola")
    assert texto == "{}" and len(enviados) == 2
    assert "own words" in enviados[1]["contents"][0]["parts"][0]["text"]
