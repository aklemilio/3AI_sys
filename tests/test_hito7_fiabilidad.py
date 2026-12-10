"""Hito 7 (ADDENDUM-prueba2 §2): decisiones vinculantes, motivos completos, disposiciones
por defecto, origen de cada versión y aviso destacado de caída al respaldo."""

from test_orquestacion import _hasta_linea_base, entorno  # noqa: F401  (fixture)
from tresia.motor import fase_b, pasos
from tresia.motor.flujo import avanzar
from tresia.motor.informe import generar_informe
from tresia.motor.llamadas import Recursos

MOTIVO_LARGO = ("Regla 3-2-1: tres copias, dos soportes distintos, una fuera de casa. " * 6).strip()


def _hasta_las_tarjetas(run, recursos):
    _hasta_linea_base(run)
    avanzar(run, recursos)
    pasos.decidir_cartera(run, anadir=["C03"], motivo=MOTIVO_LARGO)
    run.aprobar("Cartera")
    avanzar(run, recursos)


def test_decisiones_del_dueno_vinculantes_y_motivos_completos(entorno):  # noqa: F811
    run, recursos, _, _ = entorno
    _hasta_las_tarjetas(run, recursos)
    # El motivo de la cartera llega entero a la cartera y al constructor.
    c03 = next(s for s in run.leer("cartera.json")["seleccion"] if s["id"] == "C03")
    assert c03["motivo"].endswith(MOTIVO_LARGO)
    assert MOTIVO_LARGO in run.leer("prompts/b1_constructor/constructor.md")

    fase_b.decidir_tarjetas(run, {"A1": {"opcion": "reject", "nota": "Fuera de alcance"}}, usar_por_defecto=True)
    avanzar(run, recursos)
    # La disposición elegida por el dueño es vinculante; las tomadas por defecto, no.
    vinculantes = fase_b.decisiones_vinculantes(run)
    assert any("finding A1" in d and "«reject»" in d and "Fuera de alcance" in d for d in vinculantes)
    assert not any("finding A2" in d for d in vinculantes)
    correccion = run.leer("prompts/b1_correccion/constructor.md")
    assert "finding A1" in correccion and '"disposition_by_default": true' in correccion

    fase_b.decidir_cierre_ciclo(run, "ultima_pasada", "Quita la mención a los donantes")
    avanzar(run, recursos)
    ultima = run.leer("prompts/b1_ultima_pasada/constructor.md")
    assert "Quita la mención a los donantes" in ultima        # como instrucción y como decisión vinculante
    assert ultima.count("Quita la mención a los donantes") == 2


def test_lo_no_decidido_no_llega_al_constructor(entorno):  # noqa: F811
    run, recursos, _, _ = entorno
    _hasta_las_tarjetas(run, recursos)
    fase_b.decidir_tarjetas(run, usar_por_defecto=True)
    disp = run.leer("faseB/ciclo_1/disposiciones.json")
    del disp["A2"]                                            # un hallazgo sin disposición
    run.escribir("faseB/ciclo_1/disposiciones.json", disp)
    hallazgos = fase_b._decididos(run, 1)
    assert "A2" not in {h["id"] for h in hallazgos} and hallazgos
    assert any("sin disposición del dueño no se pasan" in a["texto"] for a in run.estado["avisos"])


def test_origen_de_versiones_y_disposiciones_por_defecto_en_el_informe(entorno):  # noqa: F811
    run, recursos, _, _ = entorno
    _hasta_las_tarjetas(run, recursos)
    fase_b.decidir_tarjetas(run, {"A1": {"opcion": "reject"}}, usar_por_defecto=True)
    avanzar(run, recursos)
    assert all(v["origen"]["via"] == "modelo" for v in run.estado["fase_b"]["versiones"])
    fase_b.decidir_cierre_ciclo(run, "adoptar", "Suficiente para el piloto")
    informe = generar_informe(run)
    assert "**v1** (ciclo 1, construcción; entregada por el modelo)" in informe
    assert "## Disposiciones de los hallazgos" in informe
    nombres = {h["id"]: h["name"] for h in run.leer("faseB/ciclo_1/ataque.json")["findings"]}
    assert f"Ciclo 1, «{nombres['A1']}»: «reject» (decidida por el dueño)" in informe   # sin códigos sueltos
    assert f"Ciclo 1, «{nombres['A2']}»: «apply» **(por defecto)**" in informe
    decisiones = informe.split("## Decisiones del dueño", 1)[1].split("\n## ", 1)[0]
    assert "disposicion" not in decisiones and MOTIVO_LARGO in decisiones
    assert "> **Atención:**" not in informe                   # el verificador falso es el del servidor


def test_aviso_destacado_si_el_verificador_cae_al_respaldo(entorno):  # noqa: F811
    from tresia.interfaz import tarjetas
    run, recursos, _, verificador = entorno
    run.estado["verificador_servidor"] = "ollama:servidor"   # el falso no es el del servidor: hizo de respaldo
    run.guardar()
    _hasta_las_tarjetas(run, recursos)
    fase_b.decidir_tarjetas(run, usar_por_defecto=True)
    e = avanzar(run, recursos)
    t = tarjetas.tarjeta(run, {"espera": e.espera})
    assert "modelo de respaldo" in t["respaldo"] and "Verificador: fusión de opciones" in t["respaldo"]
    fase_b.decidir_cierre_ciclo(run, "adoptar", "Vale")
    informe = generar_informe(run)
    assert informe.split("\n")[4].startswith("> **Atención:** el verificador del servidor no hizo")


def test_version_pegada_a_mano(entorno):  # noqa: F811
    run, recursos, _, _ = entorno
    _hasta_linea_base(run)
    avanzar(run, recursos)
    run.aprobar("Cartera")
    sin_constructor = Recursos(modelos={k: v for k, v in recursos.modelos.items() if k != "A"},
                               verificadores=recursos.verificadores)
    e = avanzar(run, sin_constructor)
    assert e.espera == "respuestas"
    from test_orquestacion import leer
    from tresia.motor import manual
    assert manual.recibir_respuesta(run, "b1_constructor", "constructor", leer("v4_builder.txt")).ok
    avanzar(run, recursos)
    v1 = run.estado["fase_b"]["versiones"][0]
    assert v1["origen"] == {"via": "manual", "intentos": 1}
