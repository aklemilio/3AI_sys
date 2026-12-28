"""Supuestos críticos en el consejo (PROPUESTA-SSB131 §6, entrega 4)."""

import json
import re

import pytest

from test_exploracion import caso, recursos, sin_red  # noqa: F401
from test_orquestacion import _entrada_json, entorno  # noqa: F401
from tresia import papeles
from tresia.calculo import esquemas
from tresia.calculo.contratos import problemas_de_contrato
from tresia.interfaz import tarjetas
from tresia.motor import Ejecucion, encuadre, exploracion as X
from tresia.motor import supuestos as S
from tresia.motor.flujo import avanzar
from tresia.motor.informe import generar_informe

TEXTO = ("Las familias ceden sus cintas | Sería falso si: menos de 3 de 10 aceptan\n"
         "Las cintas aún se pueden leer | sería falso si se borran al digitalizar\n"
         "No se sabe: Criterio de éxito")
# modelo -> veredicto de SUP1, SUP2 y SUP3
VEREDICTOS = {"A": ("falls", "holds", "open"), "B": ("falls", "holds", "open"), "C": ("holds", "holds", "open")}


def checks(letra, prompt):
    ids = [a["id"] for a in _entrada_json(prompt, "assumptions")]
    return [{"id": i, "verdict": v, "why": f"Motivo {i}", "test": f"Prueba {i}"} for i, v in zip(ids, VEREDICTOS[letra])]


def con_supuestos(modelo):
    """El modelo falso, que además valora los supuestos si los recibe."""
    original = modelo._llamar
    modelo.recibidos = []

    def llamar(prompt):
        modelo.recibidos.append(prompt)
        texto, bruto = original(prompt)
        if "### assumptions\n" in prompt and not prompt.startswith("You are the builder"):
            datos = json.loads(re.search(r"\{.*\}", texto, re.S)[0])
            datos["assumption_checks"] = checks(modelo.letra, prompt)
            texto = json.dumps(datos, ensure_ascii=False)
        return texto, bruto
    modelo._llamar = llamar


# --- ficha -----------------------------------------------------------------------------------------
def test_texto_de_ida_y_vuelta():
    lista = S.de_texto(TEXTO + "\n\n | sin supuesto")
    assert [s["id"] for s in lista] == ["SUP1", "SUP2", "SUP3"]
    assert lista[0]["falso_si"] == "menos de 3 de 10 aceptan" and lista[1]["falso_si"] == "se borran al digitalizar"
    assert S.de_texto(S.a_texto(lista)) == lista
    [raro] = S.de_texto(S.a_texto([{"texto": "a | b\nc", "falso_si": "x | y"}]))       # ni «|» ni saltos rompen la línea
    assert (raro["texto"], raro["falso_si"]) == ("a / b c", "x / y")
    assert S.para_papeles({}) == {} and S.para_papeles({"supuestos": []}) == {}


def test_lo_que_la_persona_no_sabe_tambien_se_prueba():
    texto = S.de_idea({"supuestos": [{"texto": "Pagarán", "falso_si": "nadie paga"}],
                       "desconocidos": ["Supuestos críticos", "Supuestos de partida", "Criterio de éxito"]})
    assert texto.splitlines() == ["Pagarán | Sería falso si: nadie paga", "No se sabe: Criterio de éxito"]


@pytest.mark.parametrize("votos,esperado", [
    ([("A", "falls"), ("B", "falls"), ("C", "holds")], S.CAE),
    ([("A", "holds"), ("B", "holds"), ("C", "open")], S.SE_SOSTIENE),
    ([("A", "holds"), ("B", "holds"), ("C", "falls")], S.ABIERTO),            # alguien lo da por falso
    ([("A", "falls"), ("A", "falls"), ("A", "falls")], S.ABIERTO),            # un modelo repetido es una voz
    ([("A", "holds"), ("A", "falls"), ("B", "holds")], S.ABIERTO),
    ([("A", "outside"), ("B", "holds")], S.ABIERTO),
    ([], S.ABIERTO)])
def test_regla_por_modelos(votos, esperado):
    assert S.decidir(votos)[0] == esperado


# --- papeles, esquemas y contratos ---------------------------------------------------------------------
def test_papeles_y_esquemas():
    for papel in ("attacker", "expert-review", "specialist-review"):
        assert "assumption_checks" in papeles.cargar(papel).cuerpo
    assert "{assumptions}" in papeles.cargar("builder").cuerpo
    check = {"id": "SUP1", "verdict": "outside", "why": "x"}
    assert not esquemas.errores("expert-review", {"findings": [], "assumption_checks": [check]})
    assert esquemas.errores("attacker", {"findings": [], "verdict": "ready", "assumption_checks": [check]})


def test_contrato_exige_un_veredicto_por_supuesto():
    datos = {"findings": [], "assumption_checks": [{"id": "SUP1", "verdict": "open", "why": "falta"}]}
    p = problemas_de_contrato("expert-review", None, datos, ["SUP1", "SUP2"])
    assert len(p) == 2 and "SUP2" in p[0] and '"test"' in p[1]
    assert problemas_de_contrato("expert-review", None, datos) == []             # sin supuestos, como siempre
    assert problemas_de_contrato("builder", None, {}, ["SUP1"]) == []


def test_aviso_si_no_hay_caras():
    aviso = next(a for a in encuadre.avisos_de_ficha({"supuestos": S.de_texto(TEXTO)}) if "supuestos" in a)
    assert "Propuesta:" in aviso
    assert not encuadre.avisos_de_ficha({"supuestos": S.de_texto(TEXTO), "caras": ["Familias"]})


# --- «Mejorar» y «Validar», de punta a punta ----------------------------------------------------------------
def test_fase_b_valora_los_supuestos(entorno, monkeypatch):  # noqa: F811
    monkeypatch.setattr("tresia.motor.verificador.comprobacion_activa", lambda run: False)     # nada sale a la red
    monkeypatch.setattr("tresia.motor.fase_b.comprobacion_activa", lambda run: False)
    run, rec, modelos, verificador = entorno
    for m in modelos.values():
        con_supuestos(m)
    enviados = []
    original = verificador._llamar
    verificador._llamar = lambda p: enviados.append(p) or original(p)
    encuadre.ingestar(run, "Objetivo", "objeto", texto="Preserve the spoken Lebanese heritage at risk of being lost.")
    avanzar(run)
    encuadre.cerrar_ingesta(run)
    avanzar(run)
    from conftest import ETAPAS_C4
    tarjetas._encuadre(run, {"objetivo": "Preserve the spoken heritage.", "objeto_a_validar": "The portfolio",
                             "caras": "Families\nFunders", "supuestos": TEXTO, "etapas": "\n".join(ETAPAS_C4)})
    t = tarjetas.tarjeta(run, {"espera": "dueno"})
    assert t["ficha"]["supuestos"][0]["id"] == "SUP1" and S.de_texto(t["valores"]["supuestos"]) == t["ficha"]["supuestos"]
    run.aprobar()
    avanzar(run)
    encuadre.registrar_linea_base(run, ["Grabar a los mayores"])
    avanzar(run, rec)
    assert S.valorar(run) is None
    run.aprobar("Cartera confirmada")
    avanzar(run, rec)
    assert run.estado["fase_b"]["paso"] == "disposiciones"

    todos = [p for m in modelos.values() for p in m.recibidos]
    con = {p[:30] for p in todos if "### assumptions\n" in p}
    assert con == {"You are the builder. Another m"[:30], "You are the attacker. Another m"[:30], "You are an expert reviewer. Yo"[:30]}
    assert not any("### assumptions\n" in p for p in enviados)                  # al verificador no le llegan

    v = S.valorar(run)
    assert v["version"] == "v1"
    assert [s["resultado"] for s in v["supuestos"]] == [S.CAE, S.SE_SOSTIENE, S.ABIERTO]
    informe = generar_informe(run)
    assert "**Caen 1, se sostienen 1 y quedan abiertos 1.**" in informe
    assert "De 3 modelo(s), 2 lo dan por falso y 1 lo sostienen." in informe
    assert "- Cae, según Atacante: Motivo SUP1" in informe and "Mirada «Families»" in informe
    assert "Cómo comprobarlo: Prueba SUP3" in informe
    seccion = informe.split("## Supuestos críticos")[1].split("\n## ")[0]
    assert not re.search(r"\b[ABC]\b", seccion)                                 # nunca qué modelo


def test_sin_supuestos_nada_cambia(tmp_path):
    run = Ejecucion.crear(tmp_path, "Antigua")
    run.escribir("ficha.json", {"objetivo": "x", "caras": ["y"]})
    assert S.valorar(run) is None and S.seccion_informe(run) == []


# --- «Explorar» ---------------------------------------------------------------------------------------------
def test_explorar_valora_los_supuestos(tmp_path):
    run = caso(tmp_path)
    rec, modelos = recursos()
    for m in modelos.values():
        con_supuestos(m)
    avanzar(run, rec)
    tarjetas._explorar_ficha(run, {"pregunta": "¿Qué pasa?", "panel": "Reumatología: artritis", "rondas": "1",
                                   "supuestos": TEXTO})
    f = X.ficha(run)
    assert S.de_texto(X.valores_de_ficha(f)["supuestos"]) == f["supuestos"]
    run.aprobar()
    estado = avanzar(run, rec)
    if estado.paso and estado.paso.startswith("busquedas"):
        from tresia.motor import busqueda
        busqueda.aprobar(run, 1, [], [])
        estado = avanzar(run, rec)
    assert estado.fase == "informe"
    todos = [p for m in modelos.values() for p in m.recibidos]
    assert not any("### assumptions\n" in p for p in todos if "task «round»" in p)   # los investigadores no cambian
    [ataque] = [p for p in todos if "You are the attacker" in p]
    assert "### assumptions\n" in ataque and "Motivo SUP1" not in ataque            # no ve lo que dijo el panel
    informe = run.leer("informe.md")
    assert "**Caen 1, se sostienen 1 y quedan abiertos 1.**" in informe and "según Reumatología" in informe
    assert informe.index("## Supuestos críticos") < informe.index("## 1. Hipótesis")
