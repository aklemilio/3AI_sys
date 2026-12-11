"""Hito 12 (ADDENDUM-prueba3 §2): revisión por miradas expertas.

Las respuestas falsas de las miradas (``test_orquestacion.respuesta_mirada``) cubren todos los
casos de la regla: los tres revisores coinciden en un cambio (se aplica por regla), uno solo
propone algo, otro lo contradice y otro marca un bloqueo (los tres van al dueño).
"""

from test_orquestacion import (CAMBIO_A, CAMBIO_B, CAMBIO_C, CAMBIO_COMUN, _hasta_linea_base,  # noqa: F401
                               entorno)
from test_hito11 import tarjetas_html
from tresia.calculo import miradas as M
from tresia.motor import fase_b
from tresia.motor.flujo import avanzar


# --- la regla, sin motor ------------------------------------------------------------------------------
def _rev(*hallazgos):
    return {"findings": [{"id": f"F{i}", "passage": "x", "problem": "p", "severity": s, "change": c}
                         for i, (c, s) in enumerate(hallazgos, 1)]}


def test_la_regla_de_consolidacion():
    revisiones = {"R1": _rev(("a", "major"), ("b", "minor")), "R2": _rev(("a2", "minor")),
                  "R3": _rev(("c", "blocker"), ("d", "minor"))}
    agrupacion = {"groups": [{"members": ["R1-F1", "R2-F1"]}, {"members": ["R3-F1"]}, {"members": ["R1-F2"]},
                             {"members": ["R3-F2", "R9-F9"]}],
                  "contradictions": [{"members": ["R1-F2", "R3-F2"], "why": "x"}]}
    m = M.consolidar(2, "Psicólogo del trabajo", revisiones, agrupacion)
    por_cambio = {e["fix"]: e for e in m["elementos"]}
    assert por_cambio["a"]["resultado"] == "por_regla" and por_cambio["a"]["votos"] == 2
    assert por_cambio["a"]["otros_cambios"] == ["a2"]
    assert por_cambio["c"]["resultado"] == "dueno" and "bloqueo" in por_cambio["c"]["motivo"]
    assert por_cambio["b"]["resultado"] == "dueno" and por_cambio["b"]["contradice"] == [por_cambio["d"]["id"]]
    assert por_cambio["d"]["contradice"] == [por_cambio["b"]["id"]]
    assert all(e["id"].startswith("M2-") for e in m["elementos"])
    assert any("R9-F9" in a for a in m["avisos"])                  # referencia desconocida, quitada
    # Un hallazgo que el verificador olvidó queda solo y va al dueño; nada se pierde.
    m = M.consolidar(1, "x", revisiones, {"groups": [{"members": ["R1-F1", "R2-F1"]}]})
    assert sorted(h for e in m["elementos"] for h in e["members"]) == sorted(M.hallazgos(revisiones))


def test_un_bloqueo_va_al_dueno_aunque_coincidan_todos():
    revisiones = {r: _rev(("igual", "blocker")) for r in ("R1", "R2", "R3")}
    m = M.consolidar(1, "x", revisiones, {"groups": [{"members": ["R1-F1", "R2-F1", "R3-F1"]}]})
    assert m["elementos"][0]["resultado"] == "dueno" and m["elementos"][0]["votos"] == 3


# --- aceptación 4: el motor completo ------------------------------------------------------------------
def _hasta_las_tarjetas(run, recursos):
    _hasta_linea_base(run)
    avanzar(run, recursos)
    run.aprobar("Cartera")
    return avanzar(run, recursos)


def test_miradas_en_la_fase_b_y_en_el_informe(entorno):  # noqa: F811
    """Aceptación 4: cuatro secciones de experto con hallazgos citados y la consolidación aplicada."""
    from tresia.interfaz import tarjetas
    from tresia.motor.informe import generar_informe
    run, recursos, modelos, verificador = entorno
    e = _hasta_las_tarjetas(run, recursos)
    assert e.espera == "dueno"
    caras = run.leer("ficha.json")["caras"]
    assert len(caras) == 4

    # Cada cara, por los tres modelos, en el mismo paso que el atacante; el verificador agrupa cada una.
    pend = run.estado["pendientes"]["b1_ataque"]
    revisores = {r: p["asignado"] for r, p in pend.items() if r.startswith("M")}
    assert len(revisores) == 12 and "atacante" in pend
    for k in range(1, 5):
        assert sorted(revisores[f"M{k}{r}"] for r in ("R1", "R2", "R3")) == ["A", "B", "C"]
    assert verificador.tareas.count("group-reviews") == 4
    ficha_experto = run.leer("prompts/b1_ataque/M1R1.md")
    assert ficha_experto.startswith("You are an expert reviewer") and f"### face\n{caras[0]}" in ficha_experto

    # Consolidación: el cambio común se aplica por regla; el resto va al dueño.
    ms = fase_b.miradas(run, 1)
    assert [m["cara"] for m in ms] == caras
    for m in ms:
        resultado = {el["fix"]: el for el in m["elementos"]}
        assert resultado[CAMBIO_COMUN]["resultado"] == "por_regla" and resultado[CAMBIO_COMUN]["votos"] == 3
        assert resultado[CAMBIO_COMUN]["localizado"]
        assert resultado[CAMBIO_B]["resultado"] == "dueno" and resultado[CAMBIO_B]["gravedad"] == "blocker"
        assert resultado[CAMBIO_A]["contradice"] == [resultado[CAMBIO_C]["id"]]
    disp = run.leer("faseB/ciclo_1/disposiciones.json")
    comunes = [el["id"] for m in ms for el in m["elementos"] if el["fix"] == CAMBIO_COMUN]
    assert all(disp[i] == {"opcion": "apply", "nota": "", "origen": "por_regla"} for i in comunes)
    assert any(d["tipo"] == "consolidacion_miradas" and d["origen"] == "regla" for d in run.decisiones("fase_b"))

    # Tarjetas: las del dueño, una lista por experto; las de la regla, aparte y sin decidir de nuevo.
    t = tarjetas.tarjeta(run, {"espera": "dueno"})
    de_miradas = [c for c in t["tarjetas"] if c.get("mirada")]
    assert len(de_miradas) == 12 and len(t["por_regla"]) == 4
    assert t["tarjetas"].index(de_miradas[0]) > 0                   # después de las del atacante
    html = tarjetas_html(run, t)
    assert f"Mirada «{caras[0]}»" in html and "Se aplican por regla" in html

    # El dueño descarta el bloqueo de la primera mirada; el resto toma su valor por defecto.
    bloqueo = next(el["id"] for el in ms[0]["elementos"] if el["fix"] == CAMBIO_B)
    fase_b.decidir_tarjetas(run, {bloqueo: {"opcion": "reject", "nota": "Ya se anonimiza en origen"}},
                            usar_por_defecto=True)
    avanzar(run, recursos)
    correccion = run.leer("prompts/b1_correccion/constructor.md")
    assert CAMBIO_COMUN in correccion and CAMBIO_A not in correccion     # lo abierto no llega al constructor
    assert correccion.count(CAMBIO_B) == 3                               # 3 bloqueos aplicados por defecto
    fase_b.decidir_cierre_ciclo(run, "adoptar", "Suficiente")
    informe = generar_informe(run)

    seccion = informe.split("## Revisión por miradas expertas", 1)[1].split("\n## ", 1)[0]
    for cara in caras:
        assert f"### {cara}" in seccion
    assert seccion.count("aplicado por regla (3 revisores)") == 4
    assert "descartado por el dueño" in seccion and "abierto por defecto" in seccion
    assert "«" + ms[0]["elementos"][0]["passage"][:40] in seccion
    assert "**Qué funciona y hay que mantener:**" in seccion and "**Qué falta por completo:**" in seccion
    assert "### Mirada adversaria (atacante)" in seccion
