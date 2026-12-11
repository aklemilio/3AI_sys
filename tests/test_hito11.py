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
            self.a.max_prompt = max_tokens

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


# --- 1.3 Evaluadores tras la última pasada ------------------------------------------------------------
def test_tras_la_ultima_pasada_los_evaluadores_juzgan_la_version_nueva(entorno):  # noqa: F811
    """Aceptación 3: tras una última pasada, los veredictos mostrados son de la versión nueva."""
    from tresia.interfaz import tarjetas
    from tresia.motor import fase_b, pasos
    run, recursos, _, verificador = entorno
    _hasta_linea_base(run)
    avanzar(run, recursos)
    pasos.decidir_cartera(run, anadir=["C03"], motivo="Rescate")
    run.aprobar("Cartera")
    avanzar(run, recursos)
    fase_b.decidir_tarjetas(run, usar_por_defecto=True)
    e = avanzar(run, recursos)
    t = tarjetas.tarjeta(run, {"espera": e.espera})
    assert t["veredictos_de"] == "v1.1" and t["veredictos_de_la_actual"]

    fase_b.decidir_cierre_ciclo(run, "ultima_pasada", "Quita la mención a los donantes")
    e = avanzar(run, recursos)
    assert e.espera == "dueno" and fase_b.version_actual(run)["nombre"] == "v1.2"
    assert run.existe("faseB/ciclo_1/veredicto_V1_v1.2.json") and run.existe("faseB/ciclo_1/veredicto_V2_v1.2.json")
    final = run.leer("prompts/b1_veredicto_final/V1.md")
    assert "Quita la mención a los donantes" in final            # juzgan si se cumplió lo pedido
    t = tarjetas.tarjeta(run, {"espera": e.espera})
    assert t["veredictos_de"] == "v1.2" and t["veredictos_de_la_actual"]

    # Una segunda última pasada rehace afirmaciones y veredictos sobre la v1.3.
    claims_antes = verificador.tareas.count("claims")
    fase_b.decidir_cierre_ciclo(run, "ultima_pasada", "Otra vuelta")
    avanzar(run, recursos)
    assert fase_b.version_actual(run)["nombre"] == "v1.3"
    assert verificador.tareas.count("claims") == claims_antes + 1
    assert fase_b.veredictos(run, 1)["version"] == "v1.3"


def test_veredictos_anteriores_marcados(entorno):  # noqa: F811
    from tresia.interfaz import tarjetas
    from tresia.motor import fase_b, pasos
    run, recursos, _, _ = entorno
    _hasta_linea_base(run)
    avanzar(run, recursos)
    run.aprobar("Cartera")
    avanzar(run, recursos)
    fase_b.decidir_tarjetas(run, usar_por_defecto=True)
    avanzar(run, recursos)
    fase_b.decidir_cierre_ciclo(run, "ultima_pasada", "Una vuelta más")
    sin_evaluadores = Recursos(modelos={"A": recursos.modelos["A"]}, verificadores=recursos.verificadores)
    avanzar(run, sin_evaluadores)                    # los evaluadores no responden: quedan a mano
    with run.cerrojo:                                # el dueño fuerza la adopción sin el veredicto nuevo
        run.estado["fase_b"]["paso"] = "adopcion"
    t = tarjetas.tarjeta(run, {"espera": "dueno"})
    assert t["version"] == "v1.2" and t["veredictos_de"] == "v1.1" and not t["veredictos_de_la_actual"]


# --- 1.4 El atacante revisa primero la eficacia; nada sale sin propuesta ----------------------------------
def test_contrato_del_atacante():
    from tresia.calculo.contratos import problemas_de_contrato as P
    base = {"findings": [{"id": "A1", "name": "x", "axis": "compliance", "severity": "high", "problem": "p", "fix": "f"}],
            "verdict": "ready"}
    assert any("effectiveness_review" in p for p in P("attacker", None, base))
    revision = {"result_needed": "Una decisión al salir", "parts": [{"part": "Parte 4", "feeds_result": "no"}],
                "can_decide_at_exit": "partly"}
    assert any("no effectiveness finding" in p for p in P("attacker", None, {**base, "effectiveness_review": revision}))
    bien = {**base, "effectiveness_review": revision,
            "findings": base["findings"] + [{"id": "A2", "axis": "effectiveness", "severity": "critical",
                                             "problem": "p", "fix": "f", "alternative": "a"}]}
    assert P("attacker", None, bien) == []
    assert any("path_to_ready" in p for p in P("attacker", None, {**bien, "verdict": "not ready"}))
    sin_alternativa = {**bien, "findings": [dict(bien["findings"][1], alternative="")]}
    assert any('no "alternative"' in p for p in P("attacker", None, sin_alternativa))


def test_contrato_del_evaluador():
    from tresia.calculo.contratos import problemas_de_contrato as P
    v = {"finding_status": [{"id": "A1", "status": "partial", "why": "w"}], "verdict": "ready with conditions"}
    errores = P("cross-verdict", None, v)
    assert any("next_fix" in e for e in errores) and any("path_to_ready" in e for e in errores)
    v = {**v, "finding_status": [{"id": "A1", "status": "partial", "next_fix": "n"}], "path_to_ready": ["Paso 1"]}
    assert P("cross-verdict", None, v) == []


def test_reintento_por_contrato_y_aceptacion_con_aviso(entorno):  # noqa: F811
    import json
    from tresia.motor import manual as M
    run, _, _, _ = entorno
    M.preparar_ficha(run, "b1_veredicto", "V1", "cross-verdict", {"version": "x"}, "faseB/ciclo_1/veredicto_V1.json")
    malo = json.dumps({"finding_status": [{"id": "A1", "status": "not_resolved"}], "verdict": "not ready"})
    r = M.recibir_respuesta(run, "b1_veredicto", "V1", malo)
    assert not r.ok and "next_fix" in r.ficha_reintento
    r = M.recibir_respuesta(run, "b1_veredicto", "V1", malo)   # tras el reintento se acepta, con aviso
    assert r.ok and any("reglas de contenido" in a["texto"] for a in run.estado["avisos"])


def test_tarjetas_por_eje_preguntas_con_propuesta_e_informe(entorno):  # noqa: F811
    import json
    from tresia.interfaz import tarjetas
    from tresia.motor import fase_b, pasos
    from tresia.motor.informe import generar_informe
    run, recursos, modelos, _ = entorno
    _hasta_linea_base(run)
    avanzar(run, recursos)
    run.aprobar("Cartera")
    e = avanzar(run, recursos)
    t = tarjetas.tarjeta(run, {"espera": e.espera})
    ejes = [c["eje"] for c in t["tarjetas"]]
    assert ejes[0] == "Eficacia frente al objetivo" and ejes == sorted(ejes, key=lambda x: (x != ejes[0], x == ""))
    assert t["eficacia"]["can_decide_at_exit"] == "partly"
    html = tarjetas_html(run, t)
    assert html.index("Eficacia frente al objetivo") < html.index("Cumplimiento y coherencia")
    assert "¿Logra la versión su objetivo?" in html and "Corregir la ficha" in html and "Si no la aceptas:" in html

    # El constructor deja una pregunta con su respuesta recomendada.
    version = fase_b.version_actual(run)
    cambios = run.leer(version["cambios"])
    cambios["open_questions_for_owner"] = [{"question": "¿Quién custodia las cintas?",
                                            "recommended_answer": "El archivo municipal", "why": "Ya tiene sala"}]
    run.escribir(version["cambios"], cambios)
    fase_b._actualizar_preguntas(run, version)
    assert "¿Quién custodia las cintas? → El archivo municipal" in run.leer(version["ruta"])

    fase_b.decidir_tarjetas(run, usar_por_defecto=True)
    avanzar(run, recursos)
    fase_b.decidir_cierre_ciclo(run, "adoptar", "Suficiente")
    informe = generar_informe(run)
    propuestas = informe.split("## Qué proponemos ahora", 1)[1].split("\n## ", 1)[0]
    assert "El archivo municipal" in propuestas and "Resolve the partial findings." in propuestas
    assert informe.index("## Qué proponemos ahora") < informe.index("## Propuesta final")


def test_el_motivo_de_otro_ciclo_llega_al_atacante(entorno):  # noqa: F811
    from tresia.motor import fase_b
    run, recursos, _, _ = entorno
    _hasta_linea_base(run)
    avanzar(run, recursos)
    run.aprobar("Cartera")
    avanzar(run, recursos)
    fase_b.decidir_tarjetas(run, usar_por_defecto=True)
    avanzar(run, recursos)
    fase_b.decidir_cierre_ciclo(run, "otro_ciclo", "Prioriza la eficacia del cuestionario")
    avanzar(run, recursos)
    assert "Owner's reason for this cycle: Prioriza la eficacia del cuestionario" in run.leer("prompts/b2_ataque/atacante.md")


# --- 1.5 Corregir la ficha a mitad de ejecución -----------------------------------------------------------
def test_enmienda_de_la_ficha_en_fase_b(entorno):  # noqa: F811
    """Aceptación 5: enmienda registrada; el constructor y el verificador usan la ficha enmendada."""
    import pytest
    from tresia.interfaz import tarjetas
    from tresia.motor import fase_b
    from tresia.motor.informe import generar_informe
    run, recursos, _, _ = entorno
    _hasta_linea_base(run)
    avanzar(run, recursos)
    run.aprobar("Cartera")
    with pytest.raises(RuntimeError):                     # fuera de una puerta de la fase B, no
        fase_b.enmendar_ficha(run, "restricciones", "x", "y")
    e = avanzar(run, recursos)
    t = tarjetas.tarjeta(run, {"espera": e.espera})
    assert any(c["campo"] == "restricciones" for c in t["enmendables"])
    with pytest.raises(ValueError, match="motivo"):
        fase_b.enmendar_ficha(run, "restricciones", "Datos en el dispositivo de la persona", "")
    tarjetas.ACCIONES["enmendar_ficha"](run, {"campo": "restricciones", "valor": "Datos en el dispositivo de la persona\nProceso por API",
                                              "motivo": "La regla del servidor era de la validación, no del producto"})
    ficha = run.leer("ficha.json")
    assert ficha["restricciones"] == ["Datos en el dispositivo de la persona", "Proceso por API"]
    assert run.existe("ficha_original.json") and run.leer("ficha_original.json")["restricciones"] == []
    assert ficha["enmiendas"][0]["motivo"].startswith("La regla del servidor")
    assert any(d["tipo"] == "enmienda_ficha" for d in run.decisiones("fase_b"))

    fase_b.decidir_tarjetas(run, usar_por_defecto=True)
    avanzar(run, recursos)
    correccion = run.leer("prompts/b1_correccion/constructor.md")
    assert "Datos en el dispositivo de la persona" in correccion and "Owner amended the case sheet" in correccion
    fase_b.decidir_cierre_ciclo(run, "otro_ciclo", "Otra vuelta con la ficha corregida")
    avanzar(run, recursos)
    cumplimiento = run.leer("prompts/b2_verificacion/compliance.md")
    assert "Owner amended the case sheet" in cumplimiento and "Proceso por API" in cumplimiento
    fase_b.decidir_tarjetas(run, usar_por_defecto=True)
    avanzar(run, recursos)
    fase_b.decidir_cierre_ciclo(run, "adoptar", "Vale")
    informe = generar_informe(run)
    assert "## Correcciones de la ficha durante la validación" in informe and "Proceso por API" in informe


# --- 1.6 Cobertura comprobada por el verificador ---------------------------------------------------------
def test_la_cobertura_cuenta_solo_lo_que_confirma_el_verificador(entorno):  # noqa: F811
    """Aceptación 6: una etiqueta «parcial» o «no» no cuenta; la regla busca una opción confirmada
    y, si no la hay, el «tiene que cubrir» queda «sin opción confirmada»."""
    from tresia.interfaz import tarjetas
    from tresia.motor import pasos
    run, recursos, modelos, verificador = entorno
    for m in modelos.values():
        m.etiquetas = {"E1:O3": ["Rescate de cintas"], "E1:O2": ["Rescate de cintas"],
                       "E1:O17": ["Consentimiento oral"]}
    verificador.cobertura = {("C04", "Rescate de cintas"): "partial", ("C35", "Consentimiento oral"): "no"}
    _hasta_linea_base(run)
    ficha = run.leer("ficha.json")
    ficha["cobertura_obligatoria"] = ["Rescate de cintas", "Consentimiento oral"]
    run.escribir("ficha.json", ficha)

    e = avanzar(run, recursos)
    assert e.fase == "cartera" and e.espera == "dueno"
    assert verificador.tareas.count("coverage-check") == 1
    prompt = run.leer("prompts/cobertura/verificador.md")
    assert "Run ONLY the task «coverage-check»" in prompt and "C35" in prompt and "C21" not in prompt

    cartera = run.leer("cartera.json")
    cob = {c["item"]: c for c in cartera["cobertura"]}
    assert cob["Rescate de cintas"]["por"] == ["C03"]                       # la confirmada, añadida por la regla
    assert any(s["id"] == "C03" and s["origen"] == "cobertura" for s in cartera["seleccion"])
    assert "C04" not in cob["Rescate de cintas"]["por"]
    assert cob["Consentimiento oral"]["por"] == []
    assert not any(s["id"] == "C35" and s["origen"] == "cobertura" for s in cartera["seleccion"])
    assert run.leer("metricas.json")["cartera"]["tiene_que_cubrir_sin_opcion"] == ["Consentimiento oral"]

    t = tarjetas.tarjeta(run, {"espera": "dueno"})
    assert t["comprobada"] and any(c["estado"] == "parcial" for c in t["comprobaciones"])
    html = tarjetas_html(run, t)
    assert "Sin opción confirmada" in html and "Consentimiento oral" in html


def tarjetas_html(run, t):
    """La página de la ejecución, servida de verdad, con la tarjeta de la cartera."""
    import threading
    from test_interfaz import Cliente
    from tresia.interfaz.servidor import Aplicacion, crear_servidor
    run.escribir("interfaz.json", {"estado": {"fase": run.fase_actual, "espera": "dueno"}, "error": None, "fecha": None})
    app = Aplicacion(run.carpeta.parent, perfil=None)
    servidor = crear_servidor(app, 0)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    try:
        return Cliente(app).get(f"/e/{run.carpeta.name}")[1]
    finally:
        servidor.shutdown()