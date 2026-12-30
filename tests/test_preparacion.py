"""Fase 0, «Preparar la idea» (PROPUESTA-SSB131, entrega 1)."""

import json

import pytest

from tresia import papeles
from tresia.adaptadores import Adaptador, AdaptadorError
from tresia.motor import preparacion as P

IDEA = ("Quiero una app para que las clínicas veterinarias pequeñas recuerden a los dueños las vacunas "
        "de sus perros. Hoy lo hacen con llamadas a mano y se les olvida la mitad.")


class Falso(Adaptador):
    """Devuelve las respuestas en orden y guarda los prompts."""

    def __init__(self, respuestas, local=False):
        super().__init__({"proveedor": "falso", "local": local})
        self.respuestas, self.prompts = list(respuestas), []

    def _llamar(self, prompt):
        self.prompts.append(prompt)
        r = self.respuestas.pop(0)
        if isinstance(r, Exception):
            raise r
        texto = r if isinstance(r, str) else "```json\n" + json.dumps(r, ensure_ascii=False) + "\n```"
        return texto, texto


def turno(secciones=None, preguntas=None, borrador=None):
    return {"sections": secciones or [], "questions": preguntas or [], "draft": borrador or {}}


def sec(id_, status, quote="", note=""):
    return {"id": id_, "status": status, "quote": quote, "note": note}


def preg(section, question, anchor="", why="Sin esto no se puede probar.", examples=("Por ejemplo, X.", "O bien, Y."), open_as=""):
    return {"section": section, "question": question, "anchor": anchor, "why": why, "examples": list(examples), "open_as": open_as}


SUPUESTOS = [{"text": f"Supuesto {i}", "falsified_if": f"Si pasa {i}"} for i in range(1, 4)]


@pytest.fixture
def idea(tmp_path):
    return P.Idea.crear(tmp_path, IDEA, "mejorar")


def test_el_papel_y_el_esquema_existen():
    assert "interviewer" in papeles.PAPELES
    ficha = papeles.componer_ficha("interviewer", {"x": 1}, "turn")
    assert "### turn" in ficha and "Case inputs" in ficha
    assert papeles.esquema_de("interviewer") == "interviewer-turn"


def test_apartados_comunes_y_por_tipo():
    ids = [a["id"] for a in P.apartados("mejorar")]
    assert ids[:5] == ["problema", "propuesta", "supuestos", "restricciones", "exito"]
    assert "destinatarios" in ids and "historia" not in ids
    explorar = {a["id"]: a for a in P.apartados("explorar")}
    assert explorar["propuesta"]["nombre"] == "Qué quiere averiguar"
    assert "especialidades" in explorar
    with pytest.raises(ValueError):
        P.apartados("otro")


def test_crear_tapa_datos_y_rechaza_tipos_no_disponibles(tmp_path):
    i = P.Idea.crear(tmp_path, "Escríbeme a ana.perez@correo.com o al 612 345 678 sobre la idea.")
    assert "[correo]" in i.estado["mensajes"][0]["texto"] and "ana.perez" not in json.dumps(i.estado)
    assert "[teléfono]" in i.estado["mensajes"][0]["texto"]
    assert i.estado["avisos"]
    with pytest.raises(ValueError):
        P.Idea.crear(tmp_path, "algo", "estudiar")
    with pytest.raises(ValueError):
        P.Idea.crear(tmp_path, "  ")


def test_suficiente_sin_cita_de_la_persona_baja_a_vago(idea):
    r = P.ejecutar_turno(idea, Falso([turno([
        sec("problema", "sufficient", "Hoy lo hacen con llamadas a mano y se les olvida la mitad"),
        sec("propuesta", "sufficient", "una app que manda recordatorios automáticos"),   # no lo dijo
    ])]))
    assert r.ok
    ap = idea.estado["apartados"]
    assert ap["problema"]["estado"] == P.SUFICIENTE
    assert ap["propuesta"]["estado"] == P.VAGO and ap["propuesta"]["cita"] == ""


def test_preguntas_genericas_cerradas_o_de_mas_se_descartan(idea):
    datos = turno([sec("problema", "sufficient", "Hoy lo hacen con llamadas a mano"),
                   sec("propuesta", "vague")], [
        preg("problema", "¿A quién le duele?", "Hoy lo hacen con llamadas a mano"),     # cerrado
        preg("propuesta", "¿Quién es tu público objetivo?"),                            # genérica (vago, sin ancla)
        preg("propuesta", "Dijiste «una app»: ¿la usa la clínica o el dueño del perro?",
             "Quiero una app para que las clínicas"),
        preg("propuesta", "¿Otra sobre lo mismo?", "Quiero una app para que las clínicas"),
        preg("supuestos", "¿Qué tiene que ser cierto?"),                               # falta: sin ancla vale
        preg("restricciones", "¿Cuánto cuesta?", "esto no lo dijo nadie nunca"),        # ancla inventada
        preg("exito", "¿Qué medirías?"),
        preg("ya_probado", "¿Probaron algo?"),                                          # pasa del máximo
    ])
    r = P.ejecutar_turno(idea, Falso([datos]))
    assert r.ok and len(r.descartadas) == 4
    qs = idea.estado["preguntas"]
    assert [q["apartado"] for q in qs] == ["propuesta", "supuestos", "exito"]
    assert len(qs) == P.MAX_PREGUNTAS
    assert idea.estado["mensajes"][-1]["quien"] == "entrevistador"


def test_json_invalido_se_reintenta_una_vez_con_el_prompt_completo(idea):
    falso = Falso(["no es json", turno([sec("problema", "vague")])])
    assert P.ejecutar_turno(idea, falso).ok
    assert len(falso.prompts) == 2 and "Your previous answer" in falso.prompts[1]
    assert falso.prompts[1].startswith(falso.prompts[0][:200])
    assert (idea.carpeta / "respuestas" / "turno1_intento1.txt").exists()


def test_json_invalido_dos_veces_no_avanza(idea):
    r = P.ejecutar_turno(idea, Falso(["nada", "tampoco"]))
    assert not r.ok and idea.estado["turnos"] == 0


def test_fallo_del_modelo_se_informa(idea):
    r = P.ejecutar_turno(idea, Falso([AdaptadorError("sin conexión")]))
    assert not r.ok and "sin conexión" in r.errores[0]


def test_nunca_un_modelo_local(idea):
    with pytest.raises(ValueError):
        P.ejecutar_turno(idea, Falso([], local=True))
    with pytest.raises(ValueError):
        P.definicion_entrevistador({"preparacion": {"entrevistador": "V"}, "modelos": {"V": {"tipo": "ollama"}}})
    assert P.definicion_entrevistador({"modelos": {"A": {"tipo": "cli"}}}) == {"tipo": "cli"}


def test_no_lo_se_y_no_aplica(idea):
    P.ejecutar_turno(idea, Falso([turno(preguntas=[
        preg("supuestos", "¿Qué tiene que ser cierto?"), preg("fuera_de_alcance", "¿Qué no quieres tocar?"),
        preg("exito", "¿Qué medirías?")])]))
    q = {x["apartado"]: x["id"] for x in idea.estado["preguntas"]}
    with pytest.raises(ValueError):
        P.responder(idea, {q["supuestos"]: P.NO_APLICA_RESPUESTA})       # el núcleo siempre aplica
    P.responder(idea, {q["supuestos"]: P.NO_SE, q["fuera_de_alcance"]: P.NO_APLICA_RESPUESTA,
                       q["exito"]: "Que el 80 % de las vacunas se pongan a tiempo, escríbeme a a@b.com"})
    ap = idea.estado["apartados"]
    assert ap["supuestos"]["estado"] == P.DESCONOCIDO and ap["fuera_de_alcance"]["estado"] == P.NO_APLICA
    ultimo = idea.estado["mensajes"][-1]
    assert "No lo sé" in ultimo["texto"] and "[correo]" in ultimo["texto"]
    assert "¿Qué medirías?" not in ultimo["propio"]          # las citas solo valen de la persona
    assert idea.estado["preguntas"] == []
    # El modelo no puede devolver «vago» lo que la persona declaró; sí «suficiente» con cita.
    P.ejecutar_turno(idea, Falso([turno([sec("supuestos", "vague"), sec("fuera_de_alcance", "missing"),
                                         sec("exito", "unknown")])]))
    assert idea.estado["apartados"]["exito"]["estado"] == P.FALTA        # el modelo no declara por la persona
    assert idea.estado["apartados"]["supuestos"]["estado"] == P.DESCONOCIDO
    assert idea.estado["apartados"]["fuera_de_alcance"]["estado"] == P.NO_APLICA
    with pytest.raises(ValueError):
        P.responder(idea, {}, "")


def _todo(idea, estado=P.SUFICIENTE):
    for a in idea.estado["apartados"].values():
        a["estado"] = estado


def test_regla_de_lista(idea):
    assert P.preparacion_lista(idea)[0] == P.NO_LISTA
    _todo(idea)
    estado, motivos = P.preparacion_lista(idea)
    assert estado == P.NO_LISTA and "supuestos" in motivos[0]          # faltan supuestos con prueba
    idea.estado["borrador"] = {"assumptions": SUPUESTOS[:2] + [{"text": "sin prueba"}]}
    assert P.preparacion_lista(idea)[0] == P.NO_LISTA
    idea.estado["borrador"] = {"assumptions": SUPUESTOS}
    assert P.preparacion_lista(idea) == (P.LISTA, [])
    idea.estado["apartados"]["restricciones"]["estado"] = P.DESCONOCIDO
    idea.estado["apartados"]["fuera_de_alcance"]["estado"] = P.NO_APLICA
    assert P.preparacion_lista(idea)[0] == P.LISTA
    idea.estado["apartados"]["exito"]["estado"] = P.VAGO
    assert P.preparacion_lista(idea)[0] == P.CON_HUECOS
    # «No lo sé» en los supuestos no castiga si hay tres con su prueba; vago, o con menos de tres, sí.
    idea.estado["apartados"]["supuestos"]["estado"] = P.DESCONOCIDO
    assert P.preparacion_lista(idea)[0] == P.CON_HUECOS
    idea.estado["borrador"] = {"assumptions": SUPUESTOS[:2]}
    assert P.preparacion_lista(idea)[0] == P.NO_LISTA
    idea.estado["borrador"] = {"assumptions": SUPUESTOS}
    idea.estado["apartados"]["supuestos"]["estado"] = P.VAGO
    assert P.preparacion_lista(idea)[0] == P.NO_LISTA
    idea.estado["apartados"]["supuestos"]["estado"] = P.SUFICIENTE
    idea.estado["apartados"]["propuesta"]["estado"] = P.DESCONOCIDO
    assert P.preparacion_lista(idea)[0] == P.NO_LISTA
    idea.estado["apartados"]["propuesta"]["estado"] = P.VAGO
    assert P.preparacion_lista(idea)[0] == P.NO_LISTA


def test_aprobar_exige_motivo_si_no_esta_lista(idea):
    idea.estado["borrador"] = {"title": "Recordatorios", "problem": "Olvidan vacunas", "proposal": "App",
                               "assumptions": SUPUESTOS, "constraints": ["Menos de 20 € al mes"],
                               "success": "80 % a tiempo", "out_of_scope": ["Facturación"],
                               "already_tried": ["Llamadas a mano"], "extra": {"destinatarios": "Clínicas",
                                                                              "inventado": "x"}}
    idea.estado["apartados"]["restricciones"]["estado"] = P.DESCONOCIDO
    ficha = P.ficha_desde_borrador(idea)
    assert ficha["supuestos"][0] == {"texto": "Supuesto 1", "falso_si": "Si pasa 1", "propuesto": False}
    assert ficha["adicionales"] == {"destinatarios": "Clínicas"}
    assert ficha["desconocidos"] == ["Restricciones"]
    with pytest.raises(ValueError):
        P.aprobar_ficha(idea, ficha)
    aprobada = P.aprobar_ficha(idea, ficha, "Quiero ver qué dice el consejo")
    assert aprobada["preparacion"]["estado"] == P.NO_LISTA
    md = (idea.carpeta / "ficha_idea.md").read_text(encoding="utf-8")
    assert "# Recordatorios" in md and "*Sería falso si:* Si pasa 1" in md and "Quiero ver qué dice" in md
    assert idea.estado["fase"] == "aprobada" and idea.estado["decisiones"][-1]["tipo"] == "aprobar_ficha"
    with pytest.raises(ValueError):
        P.responder(idea, {}, "más")
    P.reabrir(idea)
    assert idea.estado["fase"] == "conversando"
    with pytest.raises(ValueError):
        P.aprobar_ficha(idea, {**ficha, "problema": ""}, "motivo")


def test_valores_para_encargo_sin_numeros():
    ficha = {"problema": "Olvidan vacunas", "propuesta": "App de recordatorios", "exito": "80 % a tiempo",
             "restricciones": ["Menos de 20 € al mes", "RGPD"], "ya_probado": ["Llamadas"],
             "fuera_de_alcance": ["Facturación", "Precios"],
             "adicionales": {"destinatarios": "Clínicas pequeñas", "efecto": "Que la clínica decida comprarla",
                             "historia": "Desde 2019", "especialidades": "Digestivo: SIBO"}}
    m = P.valores_para_encargo(ficha, "mejorar")
    assert m["objeto_a_validar"] == "App de recordatorios" and m["objetivo"] == "Que la clínica decida comprarla"
    assert m["restricciones"] == "Menos de 20 € al mes\nRGPD" and m["prohibiciones"] == "Facturación; Precios"
    assert "cartera_n" not in m and "cuotas" not in json.dumps(m)
    e = P.valores_para_encargo(ficha, "explorar")
    assert e["pregunta"] == "App de recordatorios" and e["panel"] == "Digestivo: SIBO"
    assert e["hechos"] == "Olvidan vacunas\nDesde 2019"


def test_el_prompt_lleva_estado_conversacion_y_borrador(idea):
    idea.estado["apartados"]["exito"]["estado"] = P.DESCONOCIDO
    prompt = P.componer_turno(idea)
    assert '"current_status": "unknown"' in prompt
    assert "se les olvida la mitad" in prompt and "(none yet)" in prompt
    assert "Run ONLY the task «turn»" in prompt


def test_el_perfil_define_el_entrevistador_en_la_nube():
    from tresia import perfiles
    perfil = perfiles.cargar("pc")
    assert perfil["preparacion"]["entrevistador"] == "A"
    assert P.definicion_entrevistador(perfil)["proveedor"] == "claude"


def test_validar_una_idea_se_lanza_como_investigacion(tmp_path):
    i = P.Idea.crear(tmp_path, IDEA)
    assert i.tipo == "validar" and P.tipos_disponibles()["validar"] == "Validar una idea"
    assert {"alternativas", "primer_paso", "especialidades"} <= set(i.estado["apartados"])
    assert "destinatarios" not in i.estado["apartados"]
    assert "validate an idea" in P.componer_turno(i)
    assert P.tipo_de_ejecucion("validar") == "explorar" and P.tipo_de_ejecucion("explorar") == "explorar"
    v = P.valores_para_encargo({"problema": "Olvidan vacunas", "propuesta": "App", "exito": "80 % a tiempo",
                                "ya_probado": ["Llamadas"], "fuera_de_alcance": ["Precios"],
                                "adicionales": {"alternativas": "SMS del programa de gestión",
                                                "primer_paso": "Probar con dos clínicas",
                                                "especialidades": "Veterinario: si lo usaría"}}, "validar")
    assert v["ambito"] == "general" and v["pregunta"].endswith("La idea: App") and v["panel"] == "Veterinario: si lo usaría"
    assert v["hechos"].splitlines() == ["Olvidan vacunas", "Alternativas actuales: SMS del programa de gestión",
                                        "Primer paso posible: Probar con dos clínicas", "Qué demostraría que funciona: 80 % a tiempo"]
    assert v["probado"] == "Llamadas" and v["restricciones"] == "Fuera de alcance: Precios"


def _aprobada(tmp_path, tipo="validar", **cambios):
    i = P.Idea.crear(tmp_path / "ideas", IDEA, tipo)
    ficha = {"titulo": "Recordatorios", "problema": "Olvidan vacunas", "propuesta": "App", "supuestos": [], "restricciones": [],
             "exito": "", "fuera_de_alcance": [], "ya_probado": [], "adicionales": {}, "desconocidos": []} | cambios
    P.aprobar_ficha(i, ficha, "Prueba")
    return i


def test_lanzar_una_idea_no_pasa_por_la_ingesta(tmp_path):
    from tresia.interfaz import tarjetas
    from tresia.motor.flujo import avanzar
    i = _aprobada(tmp_path)
    run = P.lanzar(i, tmp_path / "ej", "manual")
    assert avanzar(run, None).fase == "encuadre"                                    # directo a la ficha del caso
    t = tarjetas.tarjeta(run, {"espera": "dueno"})
    assert t["sin_panel"] and "tipos de experto" in t["planteamiento"] and not run.estado["pendientes"]   # se ofrece, no se lanza sola
    assert avanzar(P.lanzar(i, tmp_path / "ej2", "manual", con_materiales=True), None).fase == "ingesta"
    con = P.lanzar(_aprobada(tmp_path / "b", adicionales={"especialidades": "Legal: permisos"}), tmp_path / "ej4", "manual")
    avanzar(con, None)
    assert not tarjetas.tarjeta(con, {"espera": "dueno"})["sin_panel"]
    # «Mejorar un documento» necesita el documento: su ingesta sigue abierta.
    assert avanzar(P.lanzar(_aprobada(tmp_path / "c", "mejorar"), tmp_path / "ej5", "manual"), None).fase == "ingesta"


def test_la_ficha_de_la_idea_manda_sobre_la_propuesta_del_panel(tmp_path):
    from tresia.interfaz import tarjetas
    from tresia.motor import exploracion
    from tresia.motor.flujo import avanzar
    run = P.lanzar(_aprobada(tmp_path), tmp_path / "ej", "manual")
    avanzar(run, None)
    run.escribir(exploracion.PROPUESTA, {"question": "Otra", "key_facts": ["Otro"], "ruled_out": ["Nada"],
                                         "panel": [{"specialty": "Legal", "why": "permisos"}]})
    t = tarjetas.tarjeta(run, {"espera": "dueno"})
    assert t["valores"]["pregunta"].endswith("La idea: App") and t["valores"]["hechos"] == "Olvidan vacunas"
    assert t["valores"]["panel"] == "Legal: permisos" and t["valores"]["ambito"] == "general"


def test_lo_que_se_escribio_deja_de_ser_desconocido(tmp_path):
    ficha = {"problema": "Olvidan vacunas", "exito": "", "supuestos": [{"texto": "Pagarán", "falso_si": "nadie paga"}],
             "adicionales": {"alternativas": "SMS"},
             "desconocidos": ["Problema y usuario", "Supuestos críticos", "Criterio de éxito", "Alternativas actuales o competencia"]}
    assert P.desconocidos(ficha) == ["Criterio de éxito"]
    from tresia.motor import supuestos
    assert supuestos.de_idea(ficha).splitlines() == ["Pagarán | Sería falso si: nadie paga", "No se sabe: Criterio de éxito"]


def test_una_idea_antigua_sin_expertos_se_abre(tmp_path):
    i = P.Idea.crear(tmp_path, IDEA)
    del i.estado["apartados"]["especialidades"]
    i.guardar()
    assert P.Idea.abrir(i.carpeta).estado["apartados"]["especialidades"]["estado"] == P.FALTA
    assert P.resumen_estado(P.Idea.abrir(i.carpeta))["apartados"]


def test_desde_una_idea_no_hay_linea_base_ni_novedad(tmp_path):
    from tresia.motor import encuadre
    from tresia.motor.flujo import avanzar
    run = P.lanzar(_aprobada(tmp_path, "mejorar"), tmp_path / "ej", "manual")
    encuadre.cerrar_ingesta(run)
    avanzar(run, None)
    encuadre.responder_encuadre(run, {"objetivo": "Mejorarla"}, {"objeto_a_validar": "El documento"})
    run.aprobar()
    assert avanzar(run, None).fase == "fase_a" and encuadre.sin_linea_base(run)

# --- abrir la idea en lugar de encasillarla -------------------------------------------------------
PIDE = IDEA + " Quiero que el consejo proponga otras formas de plantear el negocio."


@pytest.fixture
def abierta(tmp_path):
    return P.Idea.crear(tmp_path, PIDE, "validar")


def _primer_turno(idea, **mas):
    datos = turno([sec("problema", "vague"), sec("primer_paso", "open", "proponga otras formas de plantear el negocio")],
                  [preg("problema", "¿Qué clínicas?", "las clínicas veterinarias pequeñas",
                        examples=("Clínicas rurales de un solo veterinario", "Cadenas con varias sedes"),
                        open_as="¿A qué clínicas les serviría más?")],
                  {"problem": "Se olvidan vacunas", "proposal": "Una app", "assumptions": SUPUESTOS,
                   "bets": [{"text": "Empezar por clínicas"}], "open": ["Quién paga"]})
    datos["request_quotes"] = ["Quiero que el consejo proponga otras formas de plantear el negocio", "esto no lo dijo nadie"]
    datos["paths"] = [{"name": "Venderlo a aseguradoras", "changes": "Paga otro."}, {"name": "Avisos por teléfono", "changes": "Sin app."}]
    falso = Falso([datos | mas])
    assert P.ejecutar_turno(idea, falso).ok
    return falso


def test_lo_que_pide_se_conserva_literal_y_llega_a_la_pregunta(abierta):
    _primer_turno(abierta)
    pedido = "Quiero que el consejo proponga otras formas de plantear el negocio"
    assert P.ficha_desde_borrador(abierta)["pedido"] == pedido          # lo inventado no entra
    P.ejecutar_turno(abierta, Falso([turno(borrador={"problem": "x", "proposal": "Una app"})]))
    ficha = P.ficha_desde_borrador(abierta)
    assert ficha["pedido"] == pedido and "Quién paga" in ficha["abierto"]   # el modelo no puede perderlos
    valores = P.valores_para_encargo(ficha, "validar")
    assert valores["pregunta"].startswith(pedido) and "Quién paga" in valores["abierto"]
    assert PIDE in P.ficha_en_markdown(abierta, ficha) and PIDE not in P.ficha_en_markdown(abierta, ficha, con_original=False)


def test_que_lo_explore_el_consejo_cierra_la_pregunta(abierta):
    _primer_turno(abierta)
    assert abierta.estado["apartados"]["primer_paso"]["estado"] == P.ABIERTO     # lo dijo la persona, con cita
    P.responder(abierta, {abierta.estado["preguntas"][0]["id"]: P.QUE_EXPLORE}, caminos=["C1"])
    assert abierta.estado["apartados"]["problema"]["estado"] == P.ABIERTO
    abierto = P.ficha_desde_borrador(abierta)["abierto"]
    assert "¿A qué clínicas les serviría más?" in abierto and any("Venderlo a aseguradoras" in x for x in abierto)
    assert "aseguradoras" not in abierta.texto_de_la_persona()                    # un camino no es una cita suya
    r = P.ejecutar_turno(abierta, Falso([turno([sec("problema", "vague")], [preg("problema", "¿Y cuáles exactamente?",
                                                                                "las clínicas veterinarias pequeñas")])]))
    assert r.descartadas and not abierta.estado["preguntas"]
    assert abierta.estado["apartados"]["problema"]["estado"] == P.ABIERTO
    _todo(abierta, P.ABIERTO)
    abierta.estado["borrador"]["assumptions"] = SUPUESTOS
    assert P.preparacion_lista(abierta) == (P.LISTA, [])


def test_no_insiste_mas_de_dos_veces(abierta):
    for _ in range(P.MAX_VECES):
        P.ejecutar_turno(abierta, Falso([turno([sec("problema", "vague")], [preg("problema", "¿Cuáles?", "las clínicas veterinarias")])]))
        assert len(abierta.estado["preguntas"]) == 1
    r = P.ejecutar_turno(abierta, Falso([turno([sec("problema", "vague")], [preg("problema", "¿Cuáles?", "las clínicas veterinarias")])]))
    assert not abierta.estado["preguntas"] and "ya se preguntó" in r.descartadas[0]
    P.dejar_abierto(abierta, "problema")
    assert abierta.estado["apartados"]["problema"]["estado"] == P.ABIERTO
    with pytest.raises(ValueError):
        P.dejar_abierto(abierta, "problema")


def test_un_ejemplo_copiado_no_pasa_por_un_hecho(abierta):
    _primer_turno(abierta)
    P.responder(abierta, {abierta.estado["preguntas"][0]["id"]: "clínicas rurales de un solo veterinario"})
    assert "sale de un ejemplo" in abierta.estado["mensajes"][-1]["texto"]
    P.ejecutar_turno(abierta, Falso([turno(borrador={"problem": "x", "proposal": "y", "bets": [
        {"text": "Empezar por clínicas rurales de un solo veterinario"}, {"text": "Cobrar una cuota"}]})]))
    ficha = P.ficha_desde_borrador(abierta)
    assert [x["sugerido"] for x in ficha["apuestas"]] == [True, False]
    P.guardar_ficha(abierta, {**ficha, "apuestas": [x["texto"] for x in ficha["apuestas"]]})     # como llega del formulario
    assert [x["sugerido"] for x in P.ficha_desde_borrador(abierta)["apuestas"]] == [True, False]
    assert "salió de un ejemplo" in P.valores_para_encargo(P.ficha_desde_borrador(abierta), "validar")["apuestas"]


def test_repetir_la_entrevista_parte_del_texto_original(abierta):
    _primer_turno(abierta)
    P.responder(abierta, {abierta.estado["preguntas"][0]["id"]: "clínicas rurales de un solo veterinario"}, "Tengo un socio.")
    otra = P.rehacer(abierta)
    assert otra.carpeta != abierta.carpeta and otra.texto_inicial() == PIDE and otra.estado["turnos"] == 0
    assert "Tengo un socio." in otra.texto_de_la_persona() and otra.estado["borrador"] == {}
    assert otra.estado["sugeridos"] == ["clínicas rurales de un solo veterinario"]


def test_mejorar_un_documento_no_propone_caminos(idea):
    falso = Falso([turno() | {"paths": [{"name": "Otro", "changes": "x"}]}])
    P.ejecutar_turno(idea, falso)
    assert idea.estado["caminos"] == [] and "### opening\nfalse" in falso.prompts[0]
