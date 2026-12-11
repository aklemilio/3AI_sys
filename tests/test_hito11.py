"""Hito 11 (ADDENDUM-prueba3 §1): fiabilidad y sentido del resultado."""

from test_orquestacion import _hasta_linea_base, entorno, leer  # noqa: F401  (fixture)
from tresia.calculo import salida_constructor as SC
from tresia.calculo.versiones import separar_registro
from tresia.motor import manual
from tresia.motor.flujo import avanzar
from tresia.motor.llamadas import Recursos

LLAMADA_BASH = ('<invoke name="Bash">\n<parameter name="command">cd "C:/tmp" && awk \'/^# Annex$/{a=1} '
                '{if(a) an+=NF; else b+=NF} END{print "body",b,"annex",an}\' draft.md</parameter>\n</invoke>\n')


def envuelto(documento: str, registro: str, repeticiones: int = 40) -> str:
    """Una respuesta como la de la prueba 3: el documento dentro de una llamada «Write»,
    después decenas de llamadas repetidas y al final el bloque JSON."""
    return ('<invoke name="Write">\n<parameter name="file_path">C:\\tmp\\draft.md</parameter>\n'
            f'<parameter name="content">{documento}</parameter>\n</invoke>\n' + LLAMADA_BASH * repeticiones
            + "\n" + registro)


# --- 1.1 Validar la salida del constructor ---------------------------------------------------------
def test_limpiar_extrae_el_documento_de_la_llamada_write():
    doc, reg = separar_registro(leer("v4_builder.txt"))
    limpio, avisos = SC.limpiar(envuelto(doc, ""))
    assert limpio == doc.strip() and avisos and "41 llamadas" in avisos[0]
    assert not SC.problemas(limpio)


def test_problemas_sin_limpieza_posible():
    doc = "# Guía\n\nTexto del documento con contenido suficiente para ser una versión real.\n"
    con_llamadas = doc + "<invoke name=\"Bash\">\n<parameter name=\"command\">ls</parameter>\n"   # sin cerrar
    assert any("tool-call markup" in p for p in SC.problemas(con_llamadas))
    duplicado = doc + "\n" + doc
    assert any("appears 2 times" in p for p in SC.problemas(duplicado))
    assert not SC.problemas(doc + "\n# Annex\n\nUno.\n", marcas_permitidas=["# Annex"])
    bucle = doc + ("La misma línea larga repetida por un bucle del modelo.\n" * 20)
    assert any("repeated 20 times" in p for p in SC.problemas(bucle))
    anterior = "x" * 4000
    assert any("times the size" in p for p in SC.problemas("y" * 9000, anterior))
    assert not SC.problemas("y" * 7000, anterior)


def _hasta_el_constructor_a_mano(run, recursos):
    _hasta_linea_base(run)
    avanzar(run, recursos)
    run.aprobar("Cartera")
    sin_constructor = Recursos(modelos={k: v for k, v in recursos.modelos.items() if k != "A"},
                               verificadores=recursos.verificadores)
    e = avanzar(run, sin_constructor)
    assert e.espera == "respuestas"


def test_version_envuelta_se_limpia_y_nunca_se_adopta_tal_cual(entorno):  # noqa: F811
    run, recursos, _, _ = entorno
    _hasta_el_constructor_a_mano(run, recursos)
    doc, reg = separar_registro(leer("v4_builder.txt"))
    res = manual.recibir_respuesta(run, "b1_constructor", "constructor", envuelto(doc, reg))
    assert res.ok
    texto = run.leer("faseB/ciclo_1/version_v1.md")
    assert "<invoke" not in texto and "awk" not in texto and texto.strip() == doc.strip()
    assert any("llamada de herramienta" in a["texto"] for a in run.estado["avisos"])


def test_version_que_no_se_puede_limpiar_pide_reintento_y_pasa_a_manual(entorno):  # noqa: F811
    run, recursos, _, _ = entorno
    _hasta_el_constructor_a_mano(run, recursos)
    doc, reg = separar_registro(leer("v4_builder.txt"))
    roto = doc + "\n\n" + doc + "\n\n" + reg               # el documento dos veces
    res = manual.recibir_respuesta(run, "b1_constructor", "constructor", roto)
    assert not res.ok and "rejected by the engine" in res.ficha_reintento
    assert "do not call tools" in res.ficha_reintento
    res = manual.recibir_respuesta(run, "b1_constructor", "constructor", roto)
    assert res.agotado and not run.existe("faseB/ciclo_1/version_v1.md")
    # Pegada bien, se acepta.
    with run.cerrojo:
        run.estado["pendientes"]["b1_constructor"]["constructor"].update(estado="esperando", intentos=0)
    assert manual.recibir_respuesta(run, "b1_constructor", "constructor", leer("v4_builder.txt")).ok


def test_documento_dentro_del_json_se_acepta(entorno):  # noqa: F811
    import json
    run, recursos, _, _ = entorno
    _hasta_el_constructor_a_mano(run, recursos)
    doc, _ = separar_registro(leer("v4_builder.txt"))
    datos = {"version": doc, "changes": [{"change": "Primera versión", "addresses": "portfolio"}]}
    res = manual.recibir_respuesta(run, "b1_constructor", "constructor", "```json\n" + json.dumps(datos) + "\n```")
    assert res.ok and run.leer("faseB/ciclo_1/version_v1.md").strip() == doc.strip()


# --- 1.2 Marca «solo local» por caso ------------------------------------------------------------------
class _Verificador:
    """Verificador que cuenta sus llamadas. El local no admite fichas largas (como el servidor)."""

    def __init__(self, local, max_tokens=None):
        from tresia.adaptadores.base import Adaptador
        self.a = Adaptador({"proveedor": "falso", "local": local})
        self.llamadas = 0
        if max_tokens is not None:
            self.a.cabe = lambda prompt: (len(prompt) // 3 < max_tokens, "no cabe")

        def _llamar(prompt):
            self.llamadas += 1
            if hasattr(self.a, "cabe") and not self.a.cabe(prompt)[0]:
                from tresia.adaptadores import AdaptadorError
                raise AdaptadorError("no cabe en el contexto")
            return '{"groups": []}', ""
        self.a._llamar = _llamar


def test_solo_local_no_envia_fichas_a_la_nube(entorno):  # noqa: F811
    from tresia.motor.llamadas import marcar_solo_local
    run, recursos, modelos, verificador = entorno
    marcar_solo_local(run, True, "Mapas de personas reales")
    _hasta_linea_base(run)
    e = avanzar(run, recursos)
    assert e.fase == "fase_a" and e.espera == "respuestas" and sorted(e.pendientes) == ["E1", "E2", "E3"]
    assert all(not m.llamadas for m in modelos.values())          # ningún modelo de la nube recibió nada
    assert sum("solo local" in a["texto"] for a in run.estado["avisos"]) == 3
    avanzar(run, recursos)                                        # repetir no duplica los avisos
    assert sum("solo local" in a["texto"] for a in run.estado["avisos"]) == 3
    assert any(d["tipo"] == "solo_local" for d in run.decisiones())


def test_solo_local_tarea_que_no_cabe_no_cae_a_la_nube(entorno):  # noqa: F811
    """Aceptación 2: con «solo local», una tarea que no cabe en el verificador no cae a la nube."""
    from tresia.motor import manual as M
    from tresia.motor.llamadas import ejecutar_verificador, marcar_solo_local
    run, _, _, _ = entorno
    marcar_solo_local(run, True)
    ficha = M.preparar_ficha(run, "encuadre_asistido", "V", "verifier",
                             {"owner_statement": "x" * 30000, "materials": []}, "encuadre/propuesta.json",
                             tarea="framing", asignado="verificador")
    local, nube = _Verificador(local=True, max_tokens=5000), _Verificador(local=False)
    r = ejecutar_verificador(run, "encuadre_asistido", "V", ficha, [(local.a, "local"), (nube.a, "nube")])
    assert r.pasa_a_manual and nube.llamadas == 0
    assert run.estado["pendientes"]["encuadre_asistido"]["V"]["estado"] != "recibida"
    # Sin la marca, el mismo caso sí usaría el respaldo.
    marcar_solo_local(run, False, "prueba")
    r = ejecutar_verificador(run, "encuadre_asistido", "V", ficha, [(local.a, "local"), (nube.a, "nube")])
    assert nube.llamadas >= 1
