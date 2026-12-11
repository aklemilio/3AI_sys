"""Hito 13: correcciones P2 y P3 del ADDENDUM-prueba3 (§3)."""

from tresia.calculo import pendientes
from tresia.calculo.cartera import combinaciones_de_cribadores
from tresia.calculo.contratos import problemas_de_contrato
from tresia.motor import Ejecucion, encuadre
from tresia.motor.flujo import avanzar


# --- encuadre asistido -------------------------------------------------------------------------
def test_propuesta_de_ficha_con_demasiadas_etapas_o_restricciones_pide_reintento():
    bien = {"chain_stages": ["a", "b", "c", "d"], "constraints": ["x"] * 5}
    assert problemas_de_contrato("verifier", "framing", bien) == []
    mal = {"chain_stages": [str(i) for i in range(9)], "constraints": ["x"] * 12}
    problemas = problemas_de_contrato("verifier", "framing", mal)
    assert len(problemas) == 2 and "chain_stages" in problemas[0] and "constraints" in problemas[1]
    assert problemas_de_contrato("verifier", "claims", mal) == []


# --- ficha ---------------------------------------------------------------------------------------
def test_avisos_de_ficha_detectan_criterios_solapados_y_demasiados():
    ficha = {"criterios_criba": {"impact": "Real effect on the objective",
                                 "impact_size": "How large the effect on the objective is",
                                 "cost": "Money and time needed"}}
    avisos = encuadre.avisos_de_ficha(ficha)
    assert any("impact" in a and "impact_size" in a for a in avisos)
    assert not any("cost" in a for a in avisos)
    muchos = {"criterios_criba": {f"c{i}": f"definition number {i} about topic{i}" for i in range(8)}}
    assert any("8 criterios" in a for a in encuadre.avisos_de_ficha(muchos))


def test_editar_material_tras_cerrar_la_ingesta_queda_registrado(tmp_path):
    run = Ejecucion.crear(tmp_path, "Materiales editables")
    encuadre.ingestar(run, "Notas", "contexto", texto="Límite: 90 minutos por sesión.")
    encuadre.ingestar(run, "Documento", "objeto", texto="El documento a validar.")
    encuadre.cerrar_ingesta(run)
    avanzar(run)
    assert run.fase_actual == "encuadre"
    m = encuadre.editar_material(run, "Notas", "Límites de la sesión", "restriccion")
    assert m["nombre"] == "Límites de la sesión" and m["etiqueta"] == "restriccion"
    decision = [d for d in run.decisiones() if d["tipo"] in ("editar_material", "reetiquetar")][-1]
    assert decision["nombre"]["ahora"] == "Límites de la sesión"
    assert decision["etiqueta"]["ahora"] == "restriccion"


# --- cartera -------------------------------------------------------------------------------------
def test_opcion_nueva_de_dos_cribadores_entra_y_la_suelta_explica_por_que_no():
    nuevas = [
        {"name": "Shared offline evidence kit", "description": "A kit.", "builds_on": ["C01"], "propuesta_por": "S1"},
        {"name": "Offline evidence kit shared by teams", "description": "Same.", "builds_on": ["C01"], "propuesta_por": "S2"},
        {"name": "Weekly radio slot", "description": "Other idea.", "builds_on": ["C05"], "propuesta_por": "S3"},
    ]
    combinaciones, estado = combinaciones_de_cribadores(nuevas)
    assert len(combinaciones) == 1 and combinaciones[0]["propuesta_por"] == ["S1", "S2"]
    assert [e["entra"] for e in estado] == [True, True, False]
    assert "solo la propuso un cribador" in estado[2]["motivo"]


def test_mismo_cribador_no_hace_combinacion_consigo_mismo():
    nuevas = [{"name": "Evidence kit", "propuesta_por": "S1"}, {"name": "Evidence kit offline", "propuesta_por": "S1"}]
    combinaciones, estado = combinaciones_de_cribadores(nuevas)
    assert combinaciones == [] and not any(e["entra"] for e in estado)


# --- «Pendiente del dueño» -------------------------------------------------------------------------
def test_seccion_del_dueno_en_el_idioma_del_entregable_y_sustituye_la_del_constructor():
    ingles = ("# Plan\n\nThe team will review the evidence and the plan with the partners in the region.\n\n"
              "## Pending owner decisions\n\n- written by the builder\n")
    salida = pendientes.poner(ingles, ["Budget? → Use the existing one"])
    assert "## Pending owner decisions" in salida and "written by the builder" not in salida
    assert salida.count("Pending owner decisions") == 1
    espanol = "# Plan\n\nEl equipo revisará las pruebas y el plan con los socios de la región para el mes.\n"
    assert "## Pendiente del dueño" in pendientes.poner(espanol, [])
    assert "Ninguna pregunta abierta." in pendientes.poner(espanol, [])


def test_preguntas_parecidas_se_juntan():
    assert pendientes.parecidas("Who approves the field budget for the pilot?",
                                "Which person approves the pilot field budget?")
    assert not pendientes.parecidas("Who approves the field budget?", "When does the radio slot start?")


# --- afirmaciones ------------------------------------------------------------------------------------
def test_referencia_interna_no_es_fuente_y_las_posturas_se_agrupan_sin_solidez():
    from tresia.calculo.afirmaciones import depurar, es_referencia_interna
    assert es_referencia_interna("Annex C") and es_referencia_interna("see Table 2") and es_referencia_interna("#anexo")
    assert not es_referencia_interna("https://example.org/annex") and not es_referencia_interna("")
    datos = {"claims": [
        {"quote": "q1", "text": "Costs fall by half", "type": "source", "url": "Annex C", "fragment": "x", "strength": "weak"},
        {"quote": "q2", "text": "Community archives should stay local", "type": "position", "strength": "weak"},
        {"quote": "q3", "text": "Community archives must stay local", "type": "position", "strength": "weak"},
        {"quote": "q4", "text": "Radio reaches 80% of homes", "type": "source", "url": "https://example.org", "fragment": "80%",
         "strength": "strong"}]}
    resumen = depurar(datos)
    assert resumen == {"internal_references": 1, "positions_merged": 1}
    interna = datos["claims"][0]
    assert interna["type"] == "reasoning" and "url" not in interna and "Annex C" in interna["premises"][0]
    posturas = [c for c in datos["claims"] if c["type"] == "position"]
    assert len(posturas) == 1 and posturas[0]["repeats"] == 2 and "strength" not in posturas[0]


# --- recorte no cumplido ---------------------------------------------------------------------------------
def test_cuerpo_por_encima_del_limite_sin_recortar_pide_reintento(tmp_path):
    from tresia.motor.manual import problemas_de_recorte
    run = Ejecucion.crear(tmp_path, "Recorte")
    run.escribir("faseB/version_v1.md", "# Plan\n\n" + "palabra " * 120)
    pend = {"validar_texto": {"anterior": "faseB/version_v1.md", "limites": {"cuerpo": 100},
                              "partes": {"cuerpo": [None, None]}}}
    pend["texto_entregable"] = "# Plan\n\n" + "palabra " * 130 + "\n\n## Pendiente del dueño\n\n- " + "x " * 50
    problemas = problemas_de_recorte(run, pend)
    assert len(problemas) == 1 and "previous version" in problemas[0] and "limit is 100" in problemas[0]
    pend["texto_entregable"] = "# Plan\n\n" + "palabra " * 110         # se pasa, pero recortó: no se reintenta
    assert problemas_de_recorte(run, pend) == []
    pend["texto_entregable"] = "# Plan\n\n" + "palabra " * 90
    assert problemas_de_recorte(run, pend) == []

# --- árbitro y secciones ------------------------------------------------------------------------------
def test_opciones_del_arbitro_unificadas_y_hallazgos_con_titulo():
    from tresia.motor import fase_b
    ataque, _ = fase_b.normalizar_ataque({"findings": [
        {"id": "A10", "problem": "The budget table double counts the radio slot. It adds 400 USD.", "severity": "major"},
        {"id": "A11", "name": "  ", "problem": "", "severity": "minor"}]})
    assert ataque["findings"][0]["name"] == "The budget table double counts the radio slot"
    assert ataque["findings"][1]["name"] == "Hallazgo A11"
    tarjetas = fase_b.normalizar_tarjetas({"cards": [{"finding": "A10", "question": "?", "default": "Option B: Reject",
        "options": [{"label": "**Option A: Apply with change** — remove the duplicate", "consequence": ""},
                    {"label": "Option B: Reject", "consequence": "The total stays wrong."},
                    {"label": "apply", "consequence": "As proposed."}]}]}, ataque)
    opciones = tarjetas["cards"][0]["options"]
    assert [o["label"] for o in opciones] == ["Apply with change", "Reject", "apply"]
    assert opciones[0]["consequence"] == "remove the duplicate"
    assert tarjetas["cards"][0]["default"] == "Reject"


def test_elemento_de_lista_que_pasa_a_tabla_no_es_seccion_perdida():
    from tresia.calculo.versiones import comparar
    antes = "# Plan\n\n## 1. Objetivo\n\nTexto del objetivo.\n\n## 2. Fases\n\n3. Grabación de testimonios\n\nTexto.\n"
    despues = ("# Plan\n\n## 1. Objetivo\n\nTexto del objetivo.\n\n## 2. Fases\n\n| Fase | Qué |\n|---|---|\n"
               "| Grabación de testimonios | Texto. |\n")
    assert comparar(antes, despues).secciones_perdidas == []