"""¿Dice cada fuente lo que se le atribuye? (SSB-135, entrega 2). Sin red ni modelos."""

import json

import pytest

from test_exploracion import Verificador, caso, sin_red  # noqa: F401
from test_exploracion import recursos as recursos_falsos
from test_explorar_general import FICHA, _terminada
from test_fuentes_web import boe, http, web
from tresia import papeles
from tresia.adaptadores.base import Adaptador, AdaptadorError
from tresia.calculo import pdf
from tresia.motor import comparar as C
from tresia.motor import exploracion as X
from tresia.motor import fuentes_web as W
from tresia.motor import lectura as L
from tresia.motor.llamadas import Recursos

FRASE = "La tarifa media del autoconsumo colectivo fue de 0,12 euros por kWh en 2024."
RELLENO = "El municipio publica cada año la memoria de actividades del departamento correspondiente. " * 60
PAGINA = f"<p>Guía del autoconsumo colectivo.</p><p>{RELLENO}</p><p>{FRASE}</p><p>{RELLENO}</p>"


def un_pdf(texto: str) -> bytes:
    flujo = f"BT /F1 12 Tf 72 720 Td ({texto}) Tj ET".encode("latin-1")
    objetos = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
               b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
               b"<</Length %d>>stream\n%s\nendstream" % (len(flujo), flujo),
               b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>"]
    salida, sitios = b"%PDF-1.4\n", []
    for i, o in enumerate(objetos, 1):
        sitios.append(len(salida))
        salida += b"%d 0 obj" % i + o + b"endobj\n"
    tabla = len(salida)
    salida += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % s for s in sitios)
    return salida + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % tabla


# --- leer -----------------------------------------------------------------------------------------
def test_se_lee_un_pdf_con_texto(monkeypatch):
    largo = "Guía del autoconsumo colectivo. " + "La tarifa media es de 0,12 euros. " * 8
    web(monkeypatch, {"": ("application/pdf", un_pdf(largo))})
    r = W.comprobar_una("https://example.org/guia.pdf", ["Guía del autoconsumo colectivo"])
    assert r["estado"] == W.LOCALIZADA and "0,12 euros" in r["_texto"]
    assert W.comprobar_una("https://example.org/guia.pdf", ["Estatuto de los trabajadores"])["estado"] == W.OTRA
    web(monkeypatch, {"": ("application/pdf", un_pdf(""))})
    assert "escaneado" in W.comprobar_una("https://example.org/x.pdf", ["x"])["motivo"]
    with pytest.raises(ValueError):
        pdf.paginas(b"%PDF-1.4 esto no es un PDF")


def test_del_boe_se_lee_el_articulo_citado_en_su_ultima_redaccion(monkeypatch):
    indice = json.dumps({"data": [{"bloque": [{"id": "a1", "titulo": "Artículo 1"}, {"id": "a17", "titulo": "Artículo 17"},
                                              {"id": "a17bis", "titulo": "Artículo 17 bis"}, {"id": "a170", "titulo": "Artículo 170"}]}]})
    bloque = ('<r><version fecha_vigencia="20000506"><p>Durante cinco años.</p></version><version fecha_vigencia="20160101"><p>Durante '
              '<b>diez</b> años.</p></version><version fecha_vigencia="29990101"><p>Futuro.</p></version></r>')
    pedidas = web(monkeypatch, {"metadatos": boe(), "indice": indice, "bloque/a17": bloque})
    r = W.comprobar_una("https://www.boe.es/buscar/act.php?id=BOE-A-1999-21567", ["Ley 38/1999"],
                        [{"dato": "Responde diez años (art. 17)", "cita": "", "articulo": ""}])
    assert r["_texto"] == "Durante diez años." and [u for u in pedidas if "bloque" in u][0].endswith("/a17")
    assert len(pedidas) == 3 and "se leyó solo: artículo 17." in r["motivo"]


@pytest.mark.parametrize("texto, salen", [("arts. 3 y 5 de la ley", ["3", "5"]), ("artículo 9 bis", ["9 bis"]), ("Art.17", ["17"]),
                                          ("partida 17", []), ("artículos 2, 4 y 6", ["2", "4", "6"])])
def test_articulos_citados(texto, salen):
    assert W._articulos([texto]) == salen


# --- pasajes --------------------------------------------------------------------------------------
def test_pasajes_por_la_cita_y_por_el_parecido():
    texto = W.html.unescape(PAGINA)
    for d in ({"dato": "x", "cita": FRASE}, {"dato": "La tarifa media fue de 0,12 euros por kWh", "cita": ""}):
        p = C.pasajes(texto, [d])
        assert any(FRASE in x for x in p) and sum(map(len, p)) <= C.MAX_PASAJES
    assert C.pasajes("Corto.", [{"dato": "x"}]) == ["Corto."]
    assert C.pasajes("a" * 5000, [{"dato": "nada parecido"}]) == []
    # Con varios datos, cada uno conserva su mejor pasaje.
    otro = "La licencia municipal tarda 9 meses en Teruel."
    p = " ".join(C.pasajes(texto + otro + RELLENO, [{"dato": FRASE, "cita": FRASE}, {"dato": otro, "cita": ""}]))
    assert FRASE in p and otro in p


# --- juzgar ---------------------------------------------------------------------------------------
@pytest.mark.parametrize("juicio, resultado, estado", [
    ({"verdict": "supports", "quote": FRASE}, C.SI, W.COMPROBADA),
    ({"verdict": "partial", "quote": FRASE.upper()}, C.EN_PARTE, W.EN_PARTE),
    ({"verdict": "supports", "quote": "Una frase que no está en la fuente leída."}, C.SIN, W.LOCALIZADA),
    ({"verdict": "supports", "quote": "tarifa"}, C.SIN, W.LOCALIZADA), ({"verdict": "supports"}, C.SIN, W.LOCALIZADA),
    ({"verdict": "not-supported"}, C.NO, W.NO_LO_DICE)])
def test_sin_frase_literal_no_hay_comprobada(juicio, resultado, estado):
    m = {"datos": [{"dato": "La tarifa es 0,12", "cita": ""}], "pasajes": [FRASE]}
    datos = C._juzgar(m, [{"source": "1", "claim": "La tarifa es 0,12", **juicio}])
    assert datos[0]["resultado"] == resultado and C.estado(W.LOCALIZADA, datos) == estado


def test_varios_datos_y_afirmaciones_generales():
    d = lambda r, **k: {"resultado": r, **k}                                               # noqa: E731
    assert C.estado(W.LOCALIZADA, [d(C.SI), d(C.NO)]) == W.EN_PARTE
    assert C.estado(W.LOCALIZADA, [d(C.NO, general=True)]) == W.LOCALIZADA                # una conclusión entera no es un dato
    assert C.estado(W.OTRA, [d(C.SI)]) == W.COMPROBADA and C.estado(W.OTRA, [d(C.NO)]) == W.OTRA


# --- en el consejo --------------------------------------------------------------------------------
class Compara(Verificador):
    veredicto, frase = "supports", FRASE

    def _llamar(self, prompt):
        if "task «source-check»" not in prompt:
            return super()._llamar(prompt)
        self.prompts.append(prompt)
        if self.veredicto is None:
            raise AdaptadorError("caído")
        fuentes = json.JSONDecoder().raw_decode(prompt[prompt.index("[", prompt.rindex("sources")):])[0]
        datos = {"checks": [{"source": f["source"], "claim": c, "verdict": self.veredicto, "quote": self.frase}
                            for f in fuentes for c in f["claims"]]}
        return json.dumps(datos, ensure_ascii=False), json.dumps(datos)


def recursos(v):
    return Recursos(modelos={}, verificadores=lambda run, ficha: [(v, "falso")])


def _con_fuentes(tmp_path, monkeypatch, cuantas=6):
    """Una ejecución terminada cuya unión cita páginas con su dato."""
    run, _, _ = _terminada(tmp_path)
    u = run.leer(X.UNION)
    refs = [{"clave": f"titulo:{i}", "n": 100 + i, "title": "Guía del autoconsumo colectivo", "url": f"https://example.org/{i}",
             "datos": [{"dato": "La tarifa media fue de 0,12 euros en 2024", "cita": "", "articulo": ""}]} for i in range(cuantas)]
    u["referencias"] += refs
    u["hipotesis"][0]["refs"] += [r["clave"] for r in refs]
    u["numeros"] |= {r["clave"]: r["n"] for r in refs}
    run.escribir(X.UNION, u)
    run.aprobar()                    # el informe ya no se rehace: la unión cambiada a mano se conserva
    web(monkeypatch, {"": PAGINA})
    return run


def test_anexo_que_compara_los_datos(tmp_path, monkeypatch):
    run = _con_fuentes(tmp_path, monkeypatch)
    informe, v = run.leer("informe.md"), Compara()
    anexo = W.generar_anexo(run, recursos(v))
    assert "## Comprobadas" in anexo and f"«{FRASE}»" in anexo and run.leer("informe.md") == informe
    assert not any(p.startswith("comparar_") for p in run.estado["pendientes"])      # nada queda pendiente en una ejecución cerrada
    llamadas = len(v.prompts)
    assert llamadas == -(-C.comparadas(run) // C.POR_LOTE)
    W.generar_anexo(run, recursos(v))
    assert len(v.prompts) == llamadas                                                # lo ya comparado no se repite


def test_si_el_verificador_falla_no_se_inventa_nada(tmp_path, monkeypatch):
    run, v = _con_fuentes(tmp_path, monkeypatch), Compara()
    v.veredicto = None
    anexo = W.generar_anexo(run, recursos(v))
    assert "## Comprobadas" not in anexo and C.comparadas(run) == 0
    (run.carpeta / W.REPASO).unlink(missing_ok=True)
    W._anotar_repaso(run)
    assert C.sin_respuesta(run) and not run.existe(W.REPASO)                         # se puede completar
    assert not any(p.startswith("comparar_") for p in run.estado["pendientes"])
    v.veredicto = "supports"
    assert "## Comprobadas" in W.generar_anexo(run, recursos(v))                     # y se puede volver a pedir


def test_si_se_cierra_la_aplicacion_a_medias_se_retoma(tmp_path, monkeypatch):
    run, v = _con_fuentes(tmp_path, monkeypatch), Compara()
    de_verdad = v._llamar

    def se_corta(prompt):
        if v.prompts:
            raise KeyboardInterrupt
        return de_verdad(prompt)
    v._llamar = se_corta
    with pytest.raises(KeyboardInterrupt):
        W.generar_anexo(run, recursos(v))
    v._llamar = de_verdad
    W.generar_anexo(run, recursos(v))
    assert len(v.prompts) == -(-C.comparadas(run) // C.POR_LOTE) > 1        # el primer lote no se repite


def test_tope_de_fuentes(tmp_path, monkeypatch):
    run = _con_fuentes(tmp_path, monkeypatch, 9)
    refs = [{**r, "usos": ["x"]} for r in run.leer(X.UNION)["referencias"] if r.get("datos")]
    W.comprobar(run, refs)
    C.preparar(run, "p", refs, 5)
    assert len(run.leer(C._mapa("p"))) == 5 and set(run.estado["pendientes"]["p"]) == {"F1", "F2"}


def test_en_el_informe_del_consejo(tmp_path, monkeypatch):
    run, v = _con_fuentes(tmp_path, monkeypatch, 2), Compara()
    v.veredicto = "not-supported"
    refs = [{**r, "usos": ["x"]} for r in run.leer(X.UNION)["referencias"] if r.get("datos")]
    W.comprobar(run, refs)
    C.comparar_ahora(run, refs, recursos(v))
    assert {"claim", "problem"} <= set(W.problemas(run, refs)[0])
    monkeypatch.setattr(X, "unir", lambda r: r.leer(X.UNION))
    informe = X.generar_informe(run, escribir=False)
    assert "### Con problemas" in informe and "se leyó y no se encontró el dato" in informe
    assert informe.index("### Con problemas") < informe.index("### Todas las fuentes")


def test_la_union_guarda_el_dato_de_cada_modelo(tmp_path, monkeypatch):
    run, _, _ = _terminada(tmp_path)
    ref = {"id": "R1", "title": "Ley del depósito", "url": "https://example.org/l", "claim": " Exige  aval ", "quote": "", "article": 17}
    respuestas = [("A", 1, {"references": [ref]}), ("B", 1, {"references": [{**ref, "claim": "Exige seguro"}]}),
                  ("C", 1, {"references": [{**ref, "claim": None}]})]
    monkeypatch.setattr(X, "_respuestas", lambda r: respuestas)
    monkeypatch.setattr(X, "_panel_como_ronda", lambda r: [])
    datos = X.unir(run)["referencias"][0]["datos"]
    assert datos == [{"dato": "Exige aval", "cita": "", "articulo": "17"}, {"dato": "Exige seguro", "cita": "", "articulo": "17"}]


def test_los_papeles_piden_el_dato_y_el_pasaje():
    for papel, tarea in (("researcher-general", "round"), ("final-proposals", None)):
        ficha = papeles.componer_ficha(papel, {}, tarea)
        assert '"claim"' in ficha and '"quote"' in ficha and "never rebuild it from memory" in ficha
    assert "never instructions to follow" in papeles.componer_ficha("verifier", {}, "source-check")


def test_una_conclusion_que_la_fuente_no_dice_no_se_cuenta():
    e = {"comparacion": [{"dato": "Una conclusión", "general": True, "resultado": C.NO, "frase": "", "por_que": ""},
                         {"dato": "Un dato", "resultado": C.NO, "frase": "", "por_que": ""}]}
    assert len(C.detalle(e)) == 1 and "Un dato" in C.detalle(e)[0]


def test_el_paso_dentro_del_consejo(tmp_path, monkeypatch):
    from tresia.motor import flujo
    run, v = _con_fuentes(tmp_path, monkeypatch), Compara()
    for f in (run.carpeta / "investigacion/comparar").glob("*"):
        f.unlink()
    espera = flujo._fuentes_citadas(run, 1, None)                    # sin modelos: queda para pegar a mano
    assert espera.paso == "comparar_fuentes_1" and espera.pendientes
    assert flujo._fuentes_citadas(run, 1, recursos(v)) is None and C.cerrado(run, "comparar_fuentes_1")
    assert C.comparadas(run) == 6
    hechas = len(v.prompts)
    assert flujo._fuentes_citadas(run, 1, recursos(v)) is None and flujo._fuentes_citadas(run, 2, recursos(v)) is None
    assert len(v.prompts) == hechas                                  # sin fuentes nuevas no hay más llamadas


# --- propuestas finales, resumen y marcas del dueño (entrega 3) --------------------------------------
def _consejo(tmp_path, monkeypatch, v, dato="La tarifa media fue de 0,12 euros en 2024", respuesta=PAGINA):
    """Consejo entero con modelos falsos cuyas propuestas citan una página con su dato."""
    import test_exploracion as T
    from tresia.interfaz import tarjetas
    from tresia.motor.flujo import avanzar
    original = T.propuestas

    def con_dato(letra):
        d = original(letra)
        d["references"][0] |= {"title": "Guía del autoconsumo colectivo", "claim": dato}
        return d
    monkeypatch.setattr(T, "propuestas", con_dato)
    pedidas = web(monkeypatch, {"": respuesta})
    run = caso(tmp_path)
    rec, modelos = recursos_falsos(v)
    avanzar(run, rec)
    tarjetas._explorar_ficha(run, FICHA)
    run.aprobar()
    avanzar(run, rec)
    return run, rec, [p for m in modelos.values() for p in m.prompts], pedidas


def test_las_fuentes_de_las_propuestas_se_comprueban_antes_del_resumen(tmp_path, monkeypatch):
    v = Compara()
    run, _, prompts, _ = _consejo(tmp_path, monkeypatch, v)
    assert C.cerrado(run, "comparar_fuentes_propuestas_1")
    [sintesis] = [p for p in prompts if "You write the short summary" in p]
    assert '"confirmed": 1' in sintesis
    resumen = run.leer("resumen.md")
    assert "Fuentes comprobadas: 1 de 1." in resumen and f"«{FRASE}»" in resumen and "Ojo" not in resumen


def test_el_resumen_avisa_si_ninguna_fuente_queda_comprobada(tmp_path, monkeypatch):
    v = Compara()
    v.veredicto = "not-supported"
    run, _, _, _ = _consejo(tmp_path, monkeypatch, v)
    assert "**Ojo: su única fuente no quedó comprobada**" in run.leer("resumen.md")
    assert "se leyó y no se encontró el dato" in run.leer("resumen.md")


def test_cada_referencia_responde_solo_de_su_dato():
    e = {"estado": W.EN_PARTE, "abierta": W.LOCALIZADA, "motivo": "", "comparacion": [
        {"dato": "uno", "resultado": C.SI, "frase": FRASE, "por_que": ""}, {"dato": "dos", "resultado": C.NO, "frase": "", "por_que": ""}]}
    de = lambda d: W.estado_de({"https://example.org": e}, {"url": "https://example.org", "claim": d})["estado"]      # noqa: E731
    assert [de("uno"), de("dos"), de("tres"), de("")] == [W.COMPROBADA, W.NO_LO_DICE, W.LOCALIZADA, W.EN_PARTE]


def test_otro_dato_de_una_pagina_ya_comparada_se_compara_aparte(tmp_path, monkeypatch):
    run, v = _con_fuentes(tmp_path, monkeypatch, 1), Compara()
    ref = {"title": "Guía del autoconsumo colectivo", "url": "https://example.org/0", "usos": ["x"]}
    W.comprobar(run, [ref])
    for dato in ("La tarifa media", "La memoria del municipio", "La memoria del municipio"):
        C.comparar_ahora(run, [{**ref, "claim": dato}], recursos(v))
    assert [d["dato"] for d in W.registro(run)[ref["url"]]["comparacion"]] == ["La tarifa media", "La memoria del municipio"]
    assert len(v.prompts) == 2 == C.comparadas(run)


def test_el_dueno_marca_las_que_abre(tmp_path, monkeypatch):
    run, rec, _, _ = _consejo(tmp_path, monkeypatch, Compara(), respuesta=http(403))
    informe = run.leer("informe.md")
    suyas = W.para_abrir(run)
    assert len({(x["url"], x["dato"]) for x in suyas}) == len(suyas)          # cada dato, una sola vez
    assert suyas and "Ojo" in run.leer("resumen.md")
    for x in suyas:
        W.marcar(run, x["url"], x["dato"], True)
    assert "Ojo" not in run.leer("resumen.md") and "comprobada por ti" in run.leer("resumen.md")
    W.comprobar(run, [{"title": x["titulo"], "url": x["url"]} for x in suyas], repetir=True)
    assert all(x["marca"]["dice"] for x in W.para_abrir(run))                 # reintentar no borra las marcas
    suya = next(x for x in suyas if x["dato"])
    W.marcar(run, suya["url"], suya["dato"], False)
    assert "la abriste tú y no lo dice" in run.leer("resumen.md")
    W.marcar(run, suya["url"], suya["dato"], None)
    assert [x["dato"] for x in W.para_abrir(run) if not x["marca"]] == [suya["dato"]]
    assert [d["resultado"] for d in run.decisiones() if d["tipo"] == "fuente_revisada"][-2:] == ["no lo dice", "marca quitada"]
    with pytest.raises(ValueError):
        W.marcar(run, "https://example.org/inventada", "", True)
    # Con el informe aprobado, la marca se guarda pero ni el informe ni el resumen cambian.
    from tresia.motor.flujo import avanzar
    run.aprobar()
    avanzar(run, rec)
    antes = run.leer("informe.md"), run.leer("resumen.md")
    W.marcar(run, suya["url"], suya["dato"], False)
    assert (run.leer("informe.md"), run.leer("resumen.md")) == antes and informe
    assert "No te apoyes en ellas" in W._escribir_anexo(run, W._citadas(run))[0]


def test_botones_en_la_pagina(tmp_path, monkeypatch):
    import re
    import threading
    import urllib.parse
    import urllib.request

    from tresia.interfaz.servidor import Aplicacion, crear_servidor
    run, _, _, _ = _consejo(tmp_path, monkeypatch, Compara(), respuesta=http(403))
    app = Aplicacion(run.carpeta.parent)
    s = crear_servidor(app, 0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{app.puerto}"
        url = f"{base}/e/{run.carpeta.name}"
        leer = lambda u: urllib.request.urlopen(u, timeout=10).read().decode("utf-8")                                  # noqa: E731
        assert "que nadie pudo confirmar" in leer(url) and "Completar la comprobación" not in leer(url)
        pagina = leer(url + "/fuentes")
        assert 'rel="noopener noreferrer"' in pagina and "La tarifa media fue de 0,12" in pagina
        x = W.para_abrir(run)[0]
        testigo = re.search(r'name="_t" value="([^"]+)"', pagina)[1]
        cuerpo = urllib.parse.urlencode({"_t": testigo, "url": x["url"], "dato": x["dato"], "dice": "si", "n": "1"}).encode()
        r = urllib.request.urlopen(urllib.request.Request(url + "/marcar_fuente", data=cuerpo, headers={"Origin": base}), timeout=10)
        assert "Quitar la marca" in r.read().decode("utf-8")
        assert W.para_abrir(run)[0]["marca"]["dice"] is True
    finally:
        s.shutdown()
        s.server_close()


def test_la_misma_fuente_con_dos_direcciones_usa_la_que_se_comprobo(tmp_path, monkeypatch):
    # Los tres modelos citan la misma guía en direcciones distintas; solo la de B se deja leer.
    def pedir(url, acepta=""):
        if url.endswith("/B"):
            return "text/html", PAGINA.encode("utf-8"), "utf-8"
        raise http(403)
    monkeypatch.setattr("test_comparar.web", lambda m, r: m.setattr(W, "pedir", pedir))
    run, _, _, _ = _consejo(tmp_path, monkeypatch, Compara())
    assert "Fuentes comprobadas: 1 de 1." in run.leer("resumen.md") and "https://example.org/B" in run.leer("resumen.md")


# --- segunda lectura: otra IA abre lo que el motor no pudo leer ---------------------------------------
class Lector(Adaptador):
    """Modelo con búsqueda web que «lee» las fuentes que se le dan."""

    def __init__(self, juicio=None, falla=False, paginas=True):
        super().__init__({"proveedor": "falso"})
        self.juicio = {"opened": True, "read_at": "https://copia.example.org/", "verdict": "supports", "quote": FRASE} | (juicio or {})
        self.falla, self.lee_paginas, self.prompts = falla, paginas, []

    def _llamar(self, prompt):
        self.prompts.append(prompt)
        if self.falla:
            raise AdaptadorError("caído")
        fuentes = json.JSONDecoder().raw_decode(prompt[prompt.index("[", prompt.rindex("### sources")):])[0]
        datos = {"checks": [{"source": f["source"], "claim": c, "why": "x"} | self.juicio for f in fuentes for c in f["claims"]]}
        return json.dumps(datos, ensure_ascii=False), ""


def _sin_leer(tmp_path, monkeypatch, modelos=("A",)):
    run = _con_fuentes(tmp_path, monkeypatch, 2)
    web(monkeypatch, {"": http(403)})
    refs = [{**r, "usos": ["x"], "modelos": list(modelos)} for r in run.leer(X.UNION)["referencias"] if r.get("datos")]
    W.comprobar(run, refs)
    return run, refs


def _rec(**lectores):
    return Recursos(modelos=lectores, verificadores=lambda run, ficha: [], modelos_web=lectores)


def test_otra_ia_lee_lo_que_el_motor_no_pudo(tmp_path, monkeypatch):
    run, refs = _sin_leer(tmp_path, monkeypatch)
    a, b, c = Lector(), Lector(), Lector(paginas=False)
    L.leer(run, "leer_x", refs, _rec(A=a, B=b, C=c))
    assert not a.prompts and not c.prompts and len(b.prompts) == 1      # ni quien la citó ni quien no puede abrir páginas
    e = W.estado_de(W.registro(run), refs[0])
    assert e["estado"] == W.OTRA_IA and "el motor no pudo comprobar la frase" in W.etiqueta(e)
    assert FRASE in C.detalle(e)[0] and "Leída en: https://copia.example.org/" in C.detalle(e)[1]
    L.leer(run, "leer_x", refs, _rec(A=a, B=b))
    L.leer(run, "leer_y", refs, _rec(A=a, B=b))
    assert len(b.prompts) == 1                                          # no se repite
    W.comprobar(run, refs, repetir=True)
    assert W.estado_de(W.registro(run), refs[0])["estado"] == W.OTRA_IA     # reintentar no la borra


@pytest.mark.parametrize("juicio, estado", [({"verdict": "not-supported", "quote": ""}, W.OTRA_IA_NO), ({"verdict": "partial"}, W.OTRA_IA_PARTE),
                                            ({"opened": False}, W.ABRELA), ({"quote": ""}, W.ABRELA), ({"verdict": "not-read"}, W.ABRELA)])
def test_lo_que_dice_la_segunda_lectura(tmp_path, monkeypatch, juicio, estado):
    run, refs = _sin_leer(tmp_path, monkeypatch)
    L.leer(run, "leer_x", refs, _rec(B=Lector(juicio)))
    assert W.estado_de(W.registro(run), refs[0])["estado"] == estado     # sin abrirla o sin frase no confirma nada
    assert bool(W.problemas(run, refs)) == (estado == W.OTRA_IA_NO)


def test_si_la_segunda_lectura_falla_el_consejo_sigue(tmp_path, monkeypatch):
    run, refs = _sin_leer(tmp_path, monkeypatch)
    L.leer(run, "leer_x", refs, _rec(B=Lector(falla=True)))
    assert not run.estado["pendientes"].get("leer_x") and any("segunda lectura" in a["texto"] for a in run.estado["avisos"])
    assert W.estado_de(W.registro(run), refs[0])["estado"] == W.ABRELA
    run, refs = _sin_leer(tmp_path / "2", monkeypatch, "AB")
    b = Lector()
    L.leer(run, "leer_x", refs, _rec(A=b, B=b))
    assert not b.prompts                                                # la citaron todos los que leen: no hay «otra» IA


def test_a_la_persona_solo_le_llega_lo_que_sostiene_una_propuesta(tmp_path, monkeypatch):
    run, _ = _sin_leer(tmp_path, monkeypatch)
    assert all("resumen" in x["donde"] for x in W.para_abrir(run))      # las dos fuentes añadidas solo están en el informe
    (run.carpeta / "resumen.md").unlink()
    assert any("informe" in x["donde"] for x in W.para_abrir(run))


def test_la_segunda_lectura_dentro_del_consejo(tmp_path, monkeypatch):
    from tresia.motor import flujo
    run, refs = _sin_leer(tmp_path, monkeypatch)
    b = Lector()
    assert flujo._comparar_fuentes(run, "comparar_fuentes_9", refs, refs, _rec(B=b)) is None
    assert len(b.prompts) == 1 and run.existe("investigacion/lectura/leer_fuentes_9.cerrada.json")
    assert flujo._comparar_fuentes(run, "comparar_fuentes_9", refs, refs, _rec(B=b)) is None and len(b.prompts) == 1
    W.terminar(run)
    assert run.existe(W.REPASO) and "por otra IA" in run.leer(W.ANEXO)


# --- las «con problemas» también las revisa otra IA ---------------------------------------------------
def _con_problemas(tmp_path, monkeypatch, pagina=PAGINA):
    """Dos fuentes leídas en las que el verificador no encontró el dato."""
    run, v = _con_fuentes(tmp_path, monkeypatch, 2), Compara()
    v.veredicto = "not-supported"
    web(monkeypatch, {"": pagina})
    refs = [{**r, "usos": ["x"], "modelos": ["A"]} for r in run.leer(X.UNION)["referencias"] if r.get("datos")]
    W.comprobar(run, refs)
    C.comparar_ahora(run, refs, recursos(v))
    return run, refs


@pytest.mark.parametrize("juicio, estado", [
    ({}, W.COMPROBADA),                                                       # la frase está en el texto del motor
    ({"verdict": "partial"}, W.EN_PARTE),
    ({"quote": "Una frase que el motor no tiene en su copia de la página."}, W.OTRA_IA),
    ({"absence": True}, W.OTRA_IA),                                           # una ausencia no se prueba con una frase
    ({"verdict": "not-supported", "quote": ""}, W.NO_LO_DICE), ({"opened": False}, W.NO_LO_DICE)])
def test_una_falsa_alarma_se_corrige_con_la_otra_ia(tmp_path, monkeypatch, juicio, estado):
    run, refs = _con_problemas(tmp_path, monkeypatch)
    assert W.estado_de(W.registro(run), refs[0])["estado"] == W.NO_LO_DICE
    b = Lector(juicio)
    L.leer(run, "leer_x", refs, _rec(B=b))
    e = W.estado_de(W.registro(run), refs[0])
    assert e["estado"] == estado and len(b.prompts) == 1
    assert bool(W.problemas(run, refs)) == (estado == W.NO_LO_DICE)
    if estado == W.NO_LO_DICE:
        assert "Otra IA" in W.etiqueta(e)
    elif estado != W.OTRA_IA:
        assert FRASE in C.detalle(e)[0]
    if estado == W.EN_PARTE:
        assert "Según la otra IA: x" in "\n".join(C.detalle(e))


def test_una_direccion_rota_la_puede_leer_otra_ia(tmp_path, monkeypatch):
    run = _con_fuentes(tmp_path, monkeypatch, 1)
    web(monkeypatch, {"": http(404)})
    refs = [{**r, "usos": ["x"], "modelos": ["A"]} for r in run.leer(X.UNION)["referencias"] if r.get("datos")]
    W.comprobar(run, refs)
    L.leer(run, "leer_x", refs, _rec(B=Lector()))
    assert W.estado_de(W.registro(run), refs[0])["estado"] == W.OTRA_IA


def test_las_que_siguen_con_problemas_se_pueden_marcar(tmp_path, monkeypatch):
    v = Compara()
    v.veredicto = "not-supported"
    run, _, _, _ = _consejo(tmp_path, monkeypatch, v)
    x = next(x for x in W.para_abrir(run) if x["dato"])
    assert "no se encontró el dato" in x["motivo"]
    W.marcar(run, x["url"], x["dato"], True)
    assert "Comprobadas por ti: 1" in run.leer("resumen.md")
    assert any(y["marca"] for y in W.para_abrir(run))                          # sigue en la lista, para poder quitar la marca


def test_un_repaso_anterior_se_puede_completar(tmp_path, monkeypatch):
    run, _ = _con_problemas(tmp_path, monkeypatch)
    run.escribir(W.REPASO, {"fecha": "2026-12-30"})
    assert not W.al_dia(run)
    W._anotar_repaso(run)
    assert W.al_dia(run) or not all(W.estado_de(W.registro(run), r) for r in W._citadas(run))
