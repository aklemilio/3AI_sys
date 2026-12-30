"""Leyes y páginas citadas: existen, son las que dicen ser y siguen vigentes (SSB-135, entrega 1). Sin red."""

import json
import socket
import urllib.error

import pytest

from test_exploracion import sin_red  # noqa: F401
from test_explorar_general import _terminada
from tresia.interfaz.servidor import Aplicacion
from tresia.motor import exploracion as X
from tresia.motor import fuentes_web as W
from tresia.motor.llamadas import marcar_solo_local

RED = W.problema_de_red
PEDIR = W.pedir                    # la de verdad: conftest la sustituye en cada prueba
PAGINA = "<html><script>var x</script><p>Guía del autoconsumo colectivo.</p>" + "<p>Texto de relleno.</p>" * 30


def web(monkeypatch, respuestas):
    pedidas = []

    def pedir(url, acepta=""):
        pedidas.append(url)
        r = next((v for k, v in respuestas.items() if k in url), OSError("no responde"))
        if isinstance(r, Exception):
            raise r
        tipo, datos = r if isinstance(r, tuple) else ("text/html", r)
        return tipo, datos if isinstance(datos, bytes) else datos.encode("utf-8"), "utf-8"
    monkeypatch.setattr(W, "pedir", pedir)
    return pedidas


def http(codigo):
    return urllib.error.HTTPError("https://example.org", codigo, "x", None, None)


@pytest.mark.parametrize("respuesta, estado", [
    (PAGINA, W.LOCALIZADA), (PAGINA.replace("autoconsumo colectivo", "otra cosa") * 8, W.OTRA), (http(404), W.ROTA), (http(410), W.ROTA),
    (http(403), W.ABRELA), (http(500), W.ABRELA), (OSError("corte"), W.ABRELA), ("<html></html>", W.ABRELA),
    (("application/octet-stream", b"%PDF-1.7 roto"), W.ABRELA)])
def test_estado_de_cada_pagina(monkeypatch, respuesta, estado):
    web(monkeypatch, {"example.org": respuesta})
    assert W.comprobar_una("https://example.org/x", ["Guía de autoconsumo colectivo"])["estado"] == estado


def boe(**cambios):
    return json.dumps({"data": [{"titulo": "Ley 38/1999, de Ordenación de la Edificación.", "numero_oficial": "38/1999",
                                 "estatus_derogacion": "N", "estatus_anulacion": "N", "vigencia_agotada": "N"} | cambios]})


def test_normas_del_boe(monkeypatch):
    url = "https://www.boe.es/buscar/act.php?id=BOE-A-1999-21567"
    web(monkeypatch, {"datosabiertos": boe()})
    assert W.comprobar_una(url, ["Ley 38/1999 (LOE), art. 17"])["estado"] == W.LOCALIZADA
    mal = W.comprobar_una(url, ["Ley 49/1960, sobre propiedad horizontal"])
    assert mal["estado"] == W.OTRA and "38/1999" in mal["motivo"]
    web(monkeypatch, {"datosabiertos": boe(estatus_derogacion="S")})
    assert W.comprobar_una(url, ["Ley 38/1999"])["estado"] == W.DEROGADA
    # Sin texto consolidado: se lee la página de la disposición, no el PDF.
    pedidas = web(monkeypatch, {"datosabiertos": http(404), "txt.php": PAGINA})
    pdf = "https://www.boe.es/boe/dias/2026/11/27/pdfs/BOE-A-2026-24925.pdf"
    assert W.comprobar_una(pdf, ["Guía del autoconsumo colectivo"])["estado"] == W.LOCALIZADA
    assert pedidas[-1].endswith("txt.php?id=BOE-A-2026-24925")
    # Otro sitio que lleva «boe.es» en el nombre no es el BOE.
    pedidas = web(monkeypatch, {"noboe.es": PAGINA})
    W.comprobar_una("https://noboe.es/BOE-A-1999-21567", ["x"])
    assert not any("datosabiertos" in u for u in pedidas)


@pytest.mark.parametrize("url", ["file:///c:/x", "ftp://example.org/x", "http://127.0.0.1/", "http://192.168.1.1/", "http://100.64.0.1/",
                                 "http://[::1]/", "http://[::ffff:10.0.0.1]/", "http://example.org:8080/", "http://u:p@example.org/", "nada"])
def test_no_se_abre_lo_que_no_es_publico(monkeypatch, url):
    pedidas = web(monkeypatch, {})
    assert W.comprobar_una(url, ["x"])["estado"] == W.NO_PUBLICA and not pedidas


def test_un_nombre_publico_que_lleva_a_la_red_local(monkeypatch):
    monkeypatch.setattr(W, "pedir", PEDIR)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("10.0.0.5", 80))])
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: pytest.fail("no debe conectar"))
    assert W.comprobar_una("http://example.org/x", ["x"])["estado"] == W.NO_PUBLICA
    with pytest.raises(W.NoPublica):                   # y tampoco siguiendo una redirección
        W._Redirecciones().redirect_request(None, None, 302, "", {}, "http://169.254.169.254/")


def test_un_aviso_o_un_archivo_no_son_otra_pagina(monkeypatch):
    aviso = "<p>Este proceso demora demasiado, es probable que su conexión esté muy lenta. " + "Vuelva a intentarlo más tarde. " * 8 + "</p>"
    for cuerpo in (aviso, "PK\x03\x04\x14\x00\x06\x00" + "contenido comprimido \x01\x02 " * 100):
        web(monkeypatch, {"": cuerpo})
        assert W.comprobar_una("https://example.org/x", ["Ley 21.719 de protección de datos"])["estado"] == W.ABRELA


def test_direccion_con_acentos():
    assert W.limpiar("https://example.org/año 1#p") == "https://example.org/a%C3%B1o%201"
    assert W.limpiar("https://example.org/a%20b?x=1&y=2") == "https://example.org/a%20b?x=1&y=2"


def test_en_el_informe_y_en_el_panel(tmp_path, monkeypatch):
    pedidas = web(monkeypatch, {"": http(404)})
    run, estado, prompts = _terminada(tmp_path)
    assert estado.fase == "informe" and pedidas and len(pedidas) == len(set(pedidas))      # cada dirección, una vez
    informe = run.leer("informe.md")
    assert "Con problemas: " in informe and "Sin verificar, no se pudieron leer: " in informe
    assert "**localizada" not in informe
    panel = [p for p in prompts if "You review, as an experienced specialist" in p]
    assert all("sources_that_failed_the_engine_check" in p for p in panel)


def test_anexo_de_un_informe_hecho(tmp_path, monkeypatch):
    run, _, _ = _terminada(tmp_path)
    informe, resumen = run.leer("informe.md"), run.leer("resumen.md")
    pedidas = web(monkeypatch, {"": http(404)})
    (run.carpeta / W.REGISTRO).unlink(missing_ok=True)
    assert Aplicacion.puede_comprobar_fuentes(run)
    app = Aplicacion(tmp_path)
    app.trabajos.lanzar(run.carpeta, W.generar_anexo)
    app.trabajos.esperar(run.carpeta)
    anexo = run.leer(W.ANEXO)
    assert pedidas and "## Con problemas" in anexo and "no que diga lo que el informe le atribuye" in anexo
    assert "Resumen [1]" in anexo or "resumen [1]" in anexo
    assert "la dirección no existe" in run.leer("informe.md") != informe       # sin aprobar, recoge el resultado
    run.aprobar()
    informe, resumen = run.leer("informe.md"), run.leer("resumen.md")
    web(monkeypatch, {"": OSError("corte")})
    assert "## Sin verificar" in W.generar_anexo(run)       # se vuelven a probar las que fallaron
    assert run.leer("informe.md") == informe and run.leer("resumen.md") == resumen       # aprobado, no cambia


def test_solo_local_no_abre_nada(tmp_path, monkeypatch):
    run, _, _ = _terminada(tmp_path)
    (run.carpeta / W.REGISTRO).unlink()
    assert "El motor no abrió las direcciones" in X.generar_informe(run, escribir=False)
    marcar_solo_local(run, True, "prueba")
    pedidas = web(monkeypatch, {"": PAGINA})
    assert W.comprobar(run, [{"title": "x", "url": "https://example.org/nueva"}]) == W.registro(run) and not pedidas
    with pytest.raises(ValueError):
        W.generar_anexo(run)


def test_no_se_insiste_en_un_sitio_que_no_responde_ni_se_pasa_del_tope(tmp_path, monkeypatch):
    run, _, _ = _terminada(tmp_path)
    refs = [{"title": "x", "url": f"https://mudo.example.org/{i}"} for i in range(6)]
    pedidas = web(monkeypatch, {})
    hechas = W.comprobar(run, refs)
    assert len(pedidas) == W.SILENCIOS and all(hechas[r["url"]]["estado"] == W.ABRELA for r in refs)
    monkeypatch.setattr(W, "TOPE", -1)
    pedidas = web(monkeypatch, {"": PAGINA})
    otra = {"title": "x", "url": "https://otro.example.org/"}
    assert W.comprobar(run, [otra])[otra["url"]]["motivo"] == "No dio tiempo a abrirla." and not pedidas


@pytest.mark.parametrize("ip, dice", [("10.0.0.102", "cambia las direcciones"), ("198.18.0.4", "cambia las direcciones"),
                                      (None, "No hay conexión"), ("93.184.215.14", "")])
def test_una_red_que_cambia_las_direcciones_no_estropea_el_resultado(tmp_path, monkeypatch, ip, dice):
    run, _, _ = _terminada(tmp_path)
    (run.carpeta / W.ANEXO).unlink()
    antes, pedidas = W.registro(run), web(monkeypatch, {"": PAGINA})

    def resolver(*a, **k):
        if ip is None:
            raise socket.gaierror("sin red")
        return [(2, 1, 6, "", (ip, 443))]
    monkeypatch.setattr(socket, "getaddrinfo", resolver)
    monkeypatch.setattr(W, "problema_de_red", RED)
    refs = [{"title": "x", "url": "https://example.org/nueva"}]
    W.comprobar(run, refs)
    W.comprobar(run, refs)
    if not dice:
        assert len(pedidas) == 1 and "https://example.org/nueva" in W.registro(run)
        return
    assert W.registro(run) == antes and not pedidas
    assert sum(dice in a["texto"] for a in run.estado["avisos"]) == 1        # se avisa una vez
    with pytest.raises(ValueError, match=dice):
        W.generar_anexo(run)
    assert not run.existe(W.ANEXO)
