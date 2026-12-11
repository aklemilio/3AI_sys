"""Prueba 2 (ADDENDUM-prueba2.md, hito 6): comprobaciones deterministas con la ejecución real,
anonimizada, del caso «plan de copias de un servidor doméstico»."""

import json
import shutil
from pathlib import Path

import pytest

from tresia.calculo.limpieza_json import extraer_json
from tresia.calculo.versiones import comparar
from tresia.motor import Ejecucion, fase_b
from tresia.motor.troceo import _comprobar_cobertura, reparar_cobertura
from tresia.motor.verificador import verificar_version

CASO = Path(__file__).resolve().parent.parent / "fixtures" / "caso-copias-servidor" / "ejecucion"
CICLO = CASO / "faseB" / "ciclo_1"


def _ficha() -> dict:
    return json.loads((CASO / "ficha.json").read_text(encoding="utf-8"))


def _partes() -> dict:
    return {k: tuple(v) for k, v in _ficha()["partes"].items()}


def _completo(version: str) -> str:
    """Entregable más su registro de cambios, como lo arma la fase B."""
    return ((CICLO / f"version_{version}.md").read_text(encoding="utf-8") + "\n\nChange register\n"
            + (CICLO / f"cambios_{version}.json").read_text(encoding="utf-8"))


@pytest.fixture
def run(tmp_path) -> Ejecucion:
    destino = tmp_path / "ejecucion"
    shutil.copytree(CASO, destino)
    return Ejecucion.abrir(destino)


# --- recuento y alertas sobre la versión adoptada (addendum §3.1) ---------------------------------
def test_recuento_de_la_version_adoptada(run):
    notas = verificar_version(run, 1, "v1.2", _completo("v1.2"), anterior=_completo("v1.1"),
                              partes=_partes(), limites=_ficha()["limites"])
    assert notas["recuento"]["cuerpo"]["palabras"] == 567
    assert notas["recuento"]["anexo"]["palabras"] in (287, 288)


@pytest.mark.parametrize("anterior,nueva", [("v1", "v1.1"), ("v1.1", "v1.2")])
def test_sin_falsas_alarmas_de_recorte(anterior, nueva):
    """El recorte se mide sobre el cuerpo y no se exige si el cuerpo ya está bajo su límite."""
    c = comparar(_completo(anterior), _completo(nueva), partes=_partes(), limites=_ficha()["limites"])
    assert c.medida_recorte == "cuerpo"
    assert c.recortes_declarados            # los cambios declaran recortes…
    assert c.recortes_no_producidos == []   # …pero el cuerpo ya está bajo 600 palabras
    assert not [a for a in c.alertas if a.startswith("Recorte")]


def test_v1_1_mide_el_cuerpo_y_no_el_documento():
    c = comparar(_completo("v1"), _completo("v1.1"), partes=_partes(), limites=_ficha()["limites"])
    assert (c.palabras_anteriores, c.palabras_nuevas) == (625, 586)


def test_recorte_no_producido_da_una_sola_alerta_por_version():
    """Sin límite que lo excuse, cuatro cambios que declaran recorte dan una alerta, no cuatro."""
    c = comparar(_completo("v1"), _completo("v1.1"), partes=_partes(), limites={"cuerpo": 500})
    assert len(c.recortes_no_producidos) == 4
    alertas = [a for a in c.alertas if a.startswith("Recorte")]
    assert len(alertas) == 1
    assert "A9 en §1" in alertas[0] and "cuerpo pasó de 625 a 586" in alertas[0]


# --- secciones (addendum §2, «Sección perdida») -----------------------------------------------------
def test_titulos_sin_codigos_ni_numeracion_no_son_secciones_perdidas():
    c = comparar(_completo("v1.1"), _completo("v1.2"), partes=_partes(), limites=_ficha()["limites"])
    renombradas = {r["antes"]: r["despues"] for r in c.secciones_renombradas}
    assert renombradas["2. Programa A: cadena nocturna (C19, C06, C08, C23, A8)"] == "A: cadena nocturna en el servidor"
    assert renombradas["1. Qué se protege (C01, A1)"] == "Qué se protege"
    assert len(renombradas) == 7
    assert c.secciones_nuevas == []
    assert c.secciones_en_texto == ["Opciones aplazadas"]     # «Opciones aplazadas: ninguna.»
    # La única pérdida real: el constructor borró «Pendiente del dueño» (addendum §2, preguntas abiertas).
    assert c.secciones_perdidas == ["Pendiente del dueño"]


# --- atacante: propuestas nuevas con ID (addendum §2) ------------------------------------------------
def test_las_propuestas_nuevas_del_atacante_reciben_id():
    ataque = json.loads((CICLO / "ataque.json").read_text(encoding="utf-8"))
    datos, avisos = fase_b.normalizar_ataque(ataque)
    assert [h["id"] for h in datos["findings"]] == [f"A{i}" for i in range(1, 10)]
    assert [(a["id"], a["kind"]) for a in datos["additions"]] == [("A10", "addition"), ("A11", "addition")]
    assert avisos == []


def test_ids_repetidos_o_ausentes_se_renumeran():
    datos, avisos = fase_b.normalizar_ataque({"findings": [
        {"id": "A1", "name": "x", "severity": "high"}, {"id": "A1", "name": "y", "severity": "low"},
        {"name": "z"}], "additions": [{"name": "nueva"}]})
    assert [h["id"] for h in datos["findings"]] == ["A1", "A2", "A3"]
    assert datos["findings"][2]["severity"] == "medium"
    assert datos["additions"][0]["id"] == "A4"
    assert len(avisos) == 3


def test_las_disposiciones_de_las_propuestas_nuevas_llegan_al_constructor(run):
    """En la prueba 2 las tarjetas de las dos propuestas se guardaron por nombre y su disposición
    no llegaba a la corrección. Ahora llegan, también desde ejecuciones antiguas."""
    hallazgos = {h.get("id") or h["name"]: h for h in fase_b._hallazgos_con_disposiciones(run, 1)}
    disp = json.loads((CICLO / "disposiciones.json").read_text(encoding="utf-8"))
    nueva = hallazgos["Puesta en servicio comprobable"]
    assert nueva["owner_disposition"] == disp["Puesta en servicio comprobable"]["opcion"]
    assert len(hallazgos) == 11


def test_tarjetas_por_nombre_pasan_a_id():
    ataque, _ = fase_b.normalizar_ataque(json.loads((CICLO / "ataque.json").read_text(encoding="utf-8")))
    tarjetas = fase_b.normalizar_tarjetas(json.loads((CICLO / "tarjetas.json").read_text(encoding="utf-8")), ataque)
    assert [t["finding"] for t in tarjetas["cards"]] == [f"A{i}" for i in range(1, 12)]


# --- fusión troceada: opción repetida en dos grupos (addendum §2, «E0:O2») ----------------------------
def test_fusion_repara_una_opcion_repetida():
    respuesta = (CASO / "respuestas" / "fusion" / "V_trozo04_intento1.txt").read_text(encoding="utf-8")
    grupos = extraer_json(respuesta)["groups"]
    refs = sorted({m for g in grupos for m in g["members"]}, key=lambda r: int(r.split("O")[1]))
    with pytest.raises(Exception, match="E0:O2"):
        _comprobar_cobertura(grupos, refs, "entre etapas")
    reparados, avisos = reparar_cobertura(grupos, refs)
    _comprobar_cobertura(reparados, refs, "entre etapas")     # ya no falla
    assert any("E0:O2 estaba en más de un grupo" in a for a in avisos)
    assert len(reparados) == len(grupos) - 1                   # el grupo que solo tenía E0:O2 desaparece


def test_fusion_repara_referencias_desconocidas_y_ausentes():
    grupos = [{"name": "g1", "members": ["X1", "ZZ"], "matches_baseline": False}]
    reparados, avisos = reparar_cobertura(grupos, ["X1", "X2"], {"X2": "Opción dos"})
    assert [g["members"] for g in reparados] == [["X1"], ["X2"]]
    assert reparados[1]["name"] == "Opción dos"
    assert len(avisos) == 2


# --- afirmaciones sobre la versión adoptada (addendum §2 y §3.2, hito 7) ----------------------------
def _hasta_la_verificacion_final(run):
    """La ejecución real se cerró sin afirmaciones de v1.2. Se vuelve al paso que ahora
    existe tras la última pasada: el verificador extrae las afirmaciones de v1.2."""
    with run.cerrojo:
        b = run.estado["fase_b"]
        b["paso"] = "verificacion_final"
        b.pop("version_adoptada", None)
        run.estado["fases"]["fase_b"] = "en_curso"
        run.estado["fase_actual"] = "fase_b"
        run.guardar()
    e = fase_b.avanzar_fase_b(run)
    assert e.espera == "respuestas" and e.paso == "verificacion_final"


AFIRMACIONES_V1_2 = [
    {"quote": "Dos discos cifrados: uno desconectado en casa, otro en domicilio de confianza en el [país].",
     "text": "A second encrypted disk is kept off-site.", "type": "position", "strength": "strong"},
    # Con viñeta, negrita o saltos de línea en el original: la cita se localiza igual.
    {"quote": "Repositorios fuera de toda carpeta de Syncthing.",
     "text": "Repositories stay outside Syncthing.", "type": "reasoning", "premises": ["Sync propagates deletions."],
     "strength": "weak"},
    # Una «fuente» que el motor no pudo comprobar (sin red): nunca 🔗.
    {"quote": "Temporizador systemd (Persistent=true, fuera de la franja de cortes)",
     "text": "systemd timers with Persistent=true run missed jobs.", "type": "source",
     "url": "https://www.freedesktop.org/software/systemd/man/systemd.timer.html",
     "fragment": "Persistent=", "strength": "strong"},
]


def _respuesta(afirmaciones):
    return "```json\n" + json.dumps({"claims": afirmaciones}, ensure_ascii=False) + "\n```"


def _hasta_la_adopcion_con_veredictos_finales(run):
    """Desde el hito 11 los evaluadores juzgan la versión de la última pasada antes de la
    adopción (ADDENDUM-prueba3 §1.3). Se pegan los veredictos reales del ciclo."""
    from test_orquestacion import con_contrato_evaluador
    from tresia.motor import manual
    e = fase_b.avanzar_fase_b(run)
    assert e.paso == "veredicto_final" and e.espera == "respuestas"
    for i in (1, 2):
        texto = json.dumps(con_contrato_evaluador(json.loads((CICLO / f"veredicto_V{i}.json").read_text(encoding="utf-8"))))
        assert manual.recibir_respuesta(run, "b1_veredicto_final", f"V{i}", texto).ok
    e = fase_b.avanzar_fase_b(run)
    assert e.paso == "adopcion"
    return e


def test_sin_afirmaciones_de_la_version_adoptada_hay_aviso_destacado(run):
    from tresia.interfaz import vistas
    p = vistas.propuesta(run)
    assert p["version"] == "v1.2" and p["afirmaciones_de"] == "v1"
    assert "no de la v1.2" in p["aviso"]


def test_afirmaciones_de_v1_2_con_cita_localizada_y_sin_enlaces_falsos(run):
    from tresia.interfaz import vistas
    from tresia.motor import manual
    _hasta_la_verificacion_final(run)
    ficha = run.leer("prompts/b1_verificacion_final/claims.md")
    assert "### claims" in ficha and "### merge" not in ficha     # solo la tarea pedida
    assert "Programa A" not in ficha and "Dos discos cifrados" in ficha   # el texto es el de v1.2

    # Una paráfrasis no pasa: el motor pide el JSON otra vez con la cita exacta.
    parafrasis = [{**AFIRMACIONES_V1_2[0], "quote": "Hay dos discos cifrados, uno en casa y otro fuera."}]
    r = manual.recibir_respuesta(run, "b1_verificacion_final", "claims", _respuesta(parafrasis))
    assert not r.ok and "word for word" in r.ficha_reintento
    r = manual.recibir_respuesta(run, "b1_verificacion_final", "claims", _respuesta(AFIRMACIONES_V1_2))
    assert r.ok

    _hasta_la_adopcion_con_veredictos_finales(run)
    datos = run.leer(f"{CICLO.relative_to(CASO).as_posix()}/verificador_claims_v1.2.json")["claims"]
    assert all(c["engine_quote"]["located"] for c in datos)
    texto = (CICLO / "version_v1.2.md").read_text(encoding="utf-8")
    c = datos[0]
    assert texto[c["engine_quote"]["start"]:c["engine_quote"]["end"]].startswith("Dos discos cifrados")
    assert datos[2]["strength"] == "unsupported" and datos[2]["model_strength"] == "strong"

    fase_b.decidir_cierre_ciclo(run, "adoptar", "Plan suficiente")
    p = vistas.propuesta(run)
    assert p["afirmaciones_de"] == "v1.2" and p["aviso"] is None and p["sin_localizar"] == 0
    assert all(a["localizada"] and a["marcada"] for a in p["afirmaciones"])
    assert [a["icono"] for a in p["afirmaciones"]] == ["⚖️", "🧠", "🧠"]       # ninguna 🔗 sin fragmento verificado
    assert p["afirmaciones"][2]["solidez"] == "sin respaldo"
    assert p["html"].count("<mark id=\"af") == 3


def test_tras_el_reintento_una_cita_ausente_se_acepta_marcada(run):
    from tresia.interfaz import vistas
    from tresia.motor import manual
    _hasta_la_verificacion_final(run)
    mala = AFIRMACIONES_V1_2[:1] + [{**AFIRMACIONES_V1_2[1], "quote": "Los repositorios nunca se sincronizan."}]
    assert not manual.recibir_respuesta(run, "b1_verificacion_final", "claims", _respuesta(mala)).ok
    assert manual.recibir_respuesta(run, "b1_verificacion_final", "claims", _respuesta(mala)).ok
    fase_b.avanzar_fase_b(run)
    assert any("1 citas no están literalmente" in a["texto"] for a in run.estado["avisos"])
    p = vistas.propuesta(run)
    assert p["sin_localizar"] == 1 and not p["afirmaciones"][1]["localizada"]
    assert p["afirmaciones"][1]["origen"] == "la cita no está en ninguna versión"


# --- «Pendiente del dueño» no se puede borrar (addendum §2 y §3.1, hito 7) -------------------------
def _ultima_pasada_de_nuevo(run, cambios: dict, texto: str | None = None):
    """Repite la última pasada de la prueba 2 con una salida nueva del constructor."""
    from tresia.motor import manual
    with run.cerrojo:
        b = run.estado["fase_b"]
        b["versiones"] = b["versiones"][:2]          # v1 y v1.1
        b["paso"] = "ultima_pasada"
        b.pop("version_adoptada", None)
        run.estado["pendientes"].pop("b1_ultima_pasada", None)
        run.estado["fases"]["fase_b"] = "en_curso"
        run.estado["fase_actual"] = "fase_b"
        run.guardar()
    fase_b.avanzar_fase_b(run)
    texto = texto if texto is not None else (CICLO / "version_v1.2.md").read_text(encoding="utf-8")
    respuesta = texto + "\n\n```json\n" + json.dumps(cambios, ensure_ascii=False) + "\n```\n"
    assert manual.recibir_respuesta(run, "b1_ultima_pasada", "constructor", respuesta).ok
    e = fase_b.avanzar_fase_b(run)
    assert e.paso == "verificacion_final"


def test_el_constructor_no_puede_borrar_las_preguntas_abiertas(run):
    """La v1.2 real borró «Pendiente del dueño». La misma salida, pasada por el motor
    actual, conserva la sección con las 6 preguntas, fuera del límite de palabras."""
    from tresia.motor.informe import generar_informe
    cambios = json.loads((CICLO / "cambios_v1.2.json").read_text(encoding="utf-8"))
    _ultima_pasada_de_nuevo(run, cambios)

    texto = run.leer("faseB/ciclo_1/version_v1.2.md")
    seccion = texto.split("## Pendiente del dueño", 1)[1]
    assert all(q in seccion for q in cambios["open_questions_for_owner"])
    notas = run.leer("faseB/ciclo_1/notas_verificador_v1.2.json")
    assert notas["comparacion"]["secciones_perdidas"] == []          # ni pérdida real ni falsa alarma
    assert notas["recuento"]["cuerpo"]["palabras"] == 567              # la sección no cuenta
    assert not [a for a in notas["alertas"] if a.startswith("Recorte")]

    assert len(fase_b.preguntas_abiertas(run)) == 6
    informe = generar_informe(run)
    bloque = informe.split("## Preguntas abiertas para el dueño", 1)[1].split("\n## ", 1)[0]
    assert sum(l[:2] in {f"{i}." for i in range(1, 10)} for l in bloque.splitlines()) == 6


def test_una_pregunta_solo_se_cierra_si_se_resuelve_explicitamente(run):
    cambios = json.loads((CICLO / "cambios_v1.2.json").read_text(encoding="utf-8"))
    _ultima_pasada_de_nuevo(run, cambios)
    p1, p2 = fase_b.preguntas_abiertas(run)[:2]
    # Otra pasada: el constructor omite todas las preguntas y resuelve solo una.
    version = {"nombre": "v1.3", "ruta": "faseB/ciclo_1/version_v1.3.md", "cambios": "faseB/ciclo_1/cambios_v1.3.json"}
    run.escribir(version["ruta"], (CICLO / "version_v1.2.md").read_text(encoding="utf-8"))
    run.escribir(version["cambios"], {"changes": [], "open_questions_for_owner": [],
                                      "resolved_questions": [{"id": p1["id"], "how": "Owner decision: all in [país]."}]})
    fase_b._actualizar_preguntas(run, version)
    abiertas = fase_b.preguntas_abiertas(run)
    assert len(abiertas) == 5 and p1["id"] not in {p["id"] for p in abiertas} and p2 in abiertas
    assert p2["texto"] in run.leer(version["ruta"]) and p1["texto"] not in run.leer(version["ruta"])


def test_la_adopcion_exige_motivo_y_muestra_las_preguntas(run):
    from tresia.interfaz import tarjetas
    cambios = json.loads((CICLO / "cambios_v1.2.json").read_text(encoding="utf-8"))
    _ultima_pasada_de_nuevo(run, cambios)
    from tresia.motor import manual
    respuesta = "```json\n" + json.dumps({"claims": AFIRMACIONES_V1_2[:2]}, ensure_ascii=False) + "\n```"
    assert manual.recibir_respuesta(run, "b1_verificacion_final", "claims", respuesta).ok
    e = _hasta_la_adopcion_con_veredictos_finales(run)
    t = tarjetas.tarjeta(run, {"espera": e.espera})
    assert t["tipo"] == "adopcion" and len(t["preguntas"]) == 6
    with pytest.raises(ValueError, match="motivo"):
        fase_b.decidir_cierre_ciclo(run, "adoptar", "   ")
    fase_b.decidir_cierre_ciclo(run, "adoptar", "Plan suficiente")
