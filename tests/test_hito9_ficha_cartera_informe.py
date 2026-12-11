"""Hito 9 (addendum §1.2 campos y §2): campos de la ficha, «tiene que cubrir» en la
cartera y arreglos del informe."""

import json
import shutil
from pathlib import Path

import pytest

from tresia.calculo.cartera import cartera_por_regla, cubre
from tresia.interfaz import tarjetas
from tresia.motor import Ejecucion, encuadre
from tresia.motor.fase_a import _encuadre_para_papeles
from tresia.motor.informe import generar_informe

CASO2 = Path(__file__).resolve().parent.parent / "fixtures" / "caso-copias-servidor" / "ejecucion"


# --- ficha -------------------------------------------------------------------------------------
def test_la_ficha_exige_objeto_a_validar_y_guarda_los_campos_nuevos(tmp_path):
    run = Ejecucion.crear(tmp_path, "Ficha")
    with pytest.raises(ValueError, match="objeto a validar"):
        tarjetas._encuadre(run, {"objetivo": "Un plan de copias."})
    tarjetas._encuadre(run, {
        "objetivo": "Un plan de copias.", "objeto_a_validar": "El plan de una página",
        "hechos_conocidos": "El servidor está en casa\nEl SAI no avisa de los cortes",
        "principios": "Proporcionalidad\nNada de pago",
        "criterios_criba": "impacto: efecto en el objetivo\ncoste bajo: casi gratis",
        "cuota_min": "8", "cuota_max": "12", "cuota_sin_ia": "50", "cuota_una_por_etapa": "si"})
    ficha = run.leer("ficha.json")
    assert ficha["objeto_a_validar"] == "El plan de una página"
    assert ficha["hechos_conocidos"] == ["El servidor está en casa", "El SAI no avisa de los cortes"]
    assert ficha["principios"] == ["Proporcionalidad", "Nada de pago"]
    assert ficha["criterios_criba"] == {"impacto": "efecto en el objetivo", "coste_bajo": "casi gratis"}
    # Los prioritarios por defecto (impact, inclusion) no existen aquí: se toman de los criterios del dueño.
    assert ficha["criterios_prioritarios"] == ["impacto", "coste_bajo"]
    assert ficha["cuotas_fase_a"] == {"opciones_min": 8, "opciones_max": 12, "min_sin_ia": 0.5, "una_por_etapa": True}
    for k in ("objeto_a_validar", "hechos_conocidos", "principios", "criterios_criba", "cuotas_fase_a"):
        assert k not in ficha["valores_por_defecto"]
    # Los papeles reciben los hechos como hechos y el objeto a validar.
    papeles = _encuadre_para_papeles(ficha)
    assert papeles["known_facts"] == ficha["hechos_conocidos"]
    assert papeles["object_to_validate"] == "El plan de una página"


def test_la_ficha_rechaza_criterios_y_cuotas_incoherentes(tmp_path):
    run = Ejecucion.crear(tmp_path, "Ficha")
    base = {"objetivo": "Objetivo.", "objeto_a_validar": "El plan"}
    with pytest.raises(ValueError, match="sin definición"):
        tarjetas._encuadre(run, {**base, "criterios_criba": "impacto\ncoste: bajo"})
    with pytest.raises(ValueError, match="al menos dos"):
        tarjetas._encuadre(run, {**base, "criterios_criba": "impacto: efecto"})
    with pytest.raises(ValueError, match="incoherentes"):
        tarjetas._encuadre(run, {**base, "cuota_min": "20", "cuota_max": "10"})
    tarjetas._encuadre(run, base)
    ficha = run.leer("ficha.json")
    assert {"principios", "criterios_criba", "cuotas_fase_a"} <= set(ficha["valores_por_defecto"])


def test_el_material_sin_nombre_lo_toma_del_texto(tmp_path):
    run = Ejecucion.crear(tmp_path, "Materiales")
    tarjetas._material(run, {"nombre": "", "texto": "\n# **Encargo:** plan de copias\n\nTexto.", "etiqueta": "objeto"})
    assert encuadre.materiales(run)[0]["nombre"] == "Encargo: plan de copias"
    with pytest.raises(ValueError, match="texto"):
        tarjetas._material(run, {"nombre": "", "texto": "  ", "etiqueta": "objeto"})


# --- cartera ----------------------------------------------------------------------------------
def _fila(i, tot, stage="s", covers=()):
    return {"id": i, "name": f"Opción {i}", "tot": tot, "med": {"impact": tot, "inclusion": tot}, "stage": stage,
            "covers": list(covers)}


def test_la_cobertura_de_la_ficha_sale_como_lista():
    ficha = {"cobertura_obligatoria": "Copia local; copia fuera de casa;\ncifrado y custodia de claves."}
    assert encuadre.cobertura(ficha) == ["Copia local", "copia fuera de casa", "cifrado y custodia de claves"]
    assert len(encuadre.cobertura(json.loads((CASO2 / "ficha.json").read_text(encoding="utf-8")))) == 6
    assert encuadre.cobertura({"cobertura_obligatoria": ["a", " b. "]}) == ["a", "b"]


def test_la_cartera_anade_la_mejor_opcion_de_cada_tiene_que_cubrir_que_falta():
    ranking = [_fila("C1", 20), _fila("C2", 19, covers=["copia fuera de casa"]), _fila("C3", 18),
               _fila("C4", 10, covers=["Copia local"]), _fila("C5", 9, covers=["Copia local cifrada"])]
    items = ["Copia local", "Copia fuera de casa", "Custodia de claves"]
    c = cartera_por_regla(ranking, 2, [], cobertura=items)
    ids = [s["id"] for s in c["seleccion"]]
    assert ids == ["C1", "C2", "C4"]                     # C4 es la mejor que cubre «Copia local»
    anadida = c["seleccion"][2]
    assert anadida["origen"] == "cobertura" and "«Copia local»" in anadida["motivo"]
    assert c["cobertura"] == [{"item": "Copia local", "por": ["C4"]},
                              {"item": "Copia fuera de casa", "por": ["C2"]},   # mayúsculas no importan
                              {"item": "Custodia de claves", "por": []}]        # ninguna opción: se ve el hueco
    # Si el dueño quita la única opción que cubría algo, el hueco también se ve.
    c2 = cartera_por_regla(ranking, 2, [], quitar_dueno=["C2"], cobertura=items)
    assert {"item": "Copia fuera de casa", "por": []} in c2["cobertura"]


def test_cubre_tolera_copias_parciales_pero_no_cosas_distintas():
    assert cubre({"covers": ["Copia local."]}, "copia local")
    assert cubre({"covers": ["cifrado"]}, "Cifrado y custodia de claves")
    assert not cubre({"covers": ["copia local"]}, "copia fuera de casa")
    assert not cubre({}, "copia local")


def test_la_tarjeta_de_cartera_avisa_de_lo_que_falta(tmp_path):
    run = Ejecucion.crear(tmp_path, "Cartera")
    run.escribir("cartera.json", cartera_por_regla([_fila("C1", 20, covers=["copia local"])], 1, [],
                                                   cobertura=["copia local", "rutina mensual"]))
    run.estado["fase_actual"] = "cartera"
    run.guardar()
    t = tarjetas.tarjeta(run, {"espera": "dueno"})
    assert t["tipo"] == "cartera"
    assert [{k: c[k] for k in ("item", "por")} for c in t["cobertura"]] == \
        [{"item": "copia local", "por": ["Opción C1"]}, {"item": "rutina mensual", "por": []}]


# --- informe ----------------------------------------------------------------------------------
@pytest.fixture
def caso2(tmp_path):
    shutil.copytree(CASO2, tmp_path / "c2")
    return Ejecucion.abrir(tmp_path / "c2")


def test_el_informe_incluye_el_texto_adoptado_y_descuenta_las_esperas(caso2):
    informe = generar_informe(caso2)
    assert "<summary>Texto de la versión adoptada</summary>" in informe
    assert "### Plan de copias (a implantar)" in informe          # títulos bajados dos niveles
    tiempo = informe.split("## Tiempo y consumo por fase", 1)[1].split("\n## ", 1)[0]
    fila_b = next(l for l in tiempo.splitlines() if l.startswith("| Fase B"))
    reloj, espera = (float(x.strip().removesuffix(" min")) for x in fila_b.split("|")[4:6])
    assert reloj < 60 and espera > 4000                          # antes salía 4116,7 min de reloj


def test_el_informe_sin_codigos_sueltos_y_con_fuentes_explicadas(caso2):
    informe = generar_informe(caso2)
    decisiones = informe.split("## Decisiones del dueño", 1)[1].split("\n## ", 1)[0]
    assert "ids=" not in decisiones and "«Copia local cifrada en disco USB externo»" in decisiones
    assert "Ciclo 1, «" in informe                               # hallazgos por su nombre
    assert "El caso no citó fuentes con dirección web" in informe
    metricas = informe.split("## Métricas por fase", 1)[1].split("\n## ", 1)[0]
    assert "20 no estaban en la línea base" in metricas and "3 no estaban en la línea base" in metricas
    assert "{'" not in metricas.split("| Cartera", 1)[1]           # orígenes en frase, no un diccionario
