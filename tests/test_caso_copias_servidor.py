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
