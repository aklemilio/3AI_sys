"""Hito 8 (ADDENDUM-prueba2 §1.1 y §3.3): las cuatro salidas del final del proceso.
Cada salida funciona sin modificar la ejecución original (mismo hash de archivos)."""

import hashlib
import shutil
from pathlib import Path

import pytest

from test_orquestacion import _hasta_linea_base, entorno  # noqa: F401  (fixture)
from tresia.motor import Ejecucion, derivacion, fase_b, pasos
from tresia.motor.flujo import avanzar

CASO2 = Path(__file__).resolve().parent.parent / "fixtures" / "caso-copias-servidor" / "ejecucion"


def huella(carpeta: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(p for p in carpeta.rglob("*") if p.is_file()):
        h.update(f.relative_to(carpeta).as_posix().encode())
        h.update(f.read_bytes())
    return h.hexdigest()


def _hasta_el_informe(run, recursos):
    _hasta_linea_base(run)
    avanzar(run, recursos)
    pasos.decidir_cartera(run, anadir=["C03"], motivo="Rescate urgente de cintas")
    run.aprobar("Cartera")
    avanzar(run, recursos)
    fase_b.decidir_tarjetas(run, {"A1": {"opcion": "reject"}}, usar_por_defecto=True)
    avanzar(run, recursos)
    fase_b.decidir_cierre_ciclo(run, "adoptar", "Suficiente para el piloto")
    e = avanzar(run, recursos)
    assert e.fase == "informe" and e.espera == "dueno"


@pytest.fixture
def cerrada(tmp_path) -> Ejecucion:
    """La ejecución real de la prueba 2, cerrada."""
    destino = tmp_path / "base" / "20261130-000000_caso-2"
    shutil.copytree(CASO2, destino)
    return Ejecucion.abrir(destino)


@pytest.mark.parametrize("salida,desde,fase", [
    ("otro_ciclo", None, "fase_b"), ("reabrir", "linea_base", "linea_base"), ("reabrir", "fase_a", "fase_a"),
    ("reabrir", "criba", "criba"), ("reabrir", "cartera", "cartera"), ("reiniciar", None, "encuadre")])
def test_cada_salida_desde_una_ejecucion_cerrada_no_toca_la_original(cerrada, salida, desde, fase):
    antes = huella(cerrada.carpeta)
    nueva = derivacion.derivar(cerrada, salida, "Probar otra salida", desde)
    assert huella(cerrada.carpeta) == antes                                    # aceptación §3.3
    assert "deriva_de" not in cerrada.estado and nueva.carpeta != cerrada.carpeta
    d = nueva.estado["deriva_de"]
    assert (d["carpeta"], d["salida"], d["motivo"]) == (cerrada.carpeta.name, salida, "Probar otra salida")
    assert nueva.fase_actual == fase and nueva.decisiones()[-1]["tipo"] == "derivacion"
    assert nueva.existe("anterior/version.md") and nueva.existe("materiales/indice.json")
    assert not nueva.existe("informe.md")
    # Lo anterior a la fase elegida se conserva; lo posterior, no.
    assert nueva.existe("linea_base.json") == (fase not in ("encuadre", "linea_base"))
    assert nueva.existe("grupos.json") == (fase in ("criba", "cartera", "fase_b"))
    assert nueva.existe("cartera.json") == (fase == "fase_b")
    assert nueva.existe("ficha.json")                                          # también al reiniciar, como borrador
    # Aun así, la siguiente vuelta del motor tampoco toca la original.
    avanzar(nueva)
    assert huella(cerrada.carpeta) == antes


def test_reiniciar_deja_la_ficha_editable(cerrada):
    from tresia.interfaz import tarjetas
    nueva = derivacion.derivar(cerrada, "reiniciar", "Corregir la ficha: el SAI es una restricción")
    e = avanzar(nueva)
    assert e.fase == "encuadre" and e.espera == "dueno"
    t = tarjetas.tarjeta(nueva, {"espera": "dueno"})
    assert t["tipo"] == "ficha" and t["ficha"]["objetivo"] == cerrada.leer("ficha.json")["objetivo"]


def test_reabrir_desde_el_encuadre_deja_la_ficha_y_los_materiales_editables(cerrada):
    """ADDENDUM-prueba3 §3: reabrir también desde el encuadre."""
    from tresia.interfaz import tarjetas
    from tresia.motor import encuadre
    nueva = derivacion.derivar(cerrada, "reabrir", "Las etapas eran una por sección", "encuadre")
    e = avanzar(nueva)
    assert e.fase == "encuadre" and e.espera == "dueno" and nueva.estado["deriva_de"]["desde"] == "encuadre"
    t = tarjetas.tarjeta(nueva, {"espera": "dueno"})
    assert t["tipo"] == "ficha" and t["materiales"]
    m = t["materiales"][0]
    encuadre.editar_material(nueva, m["nombre"], m["nombre"] + " (rev.)")
    assert nueva.leer("ficha.json")["materiales"][0]["nombre"] == m["nombre"] + " (rev.)"
    from test_hito11 import tarjetas_html
    html = tarjetas_html(nueva, tarjetas.tarjeta(nueva, {"espera": "dueno"}))
    assert "Materiales: cambiar nombre o etiqueta" in html and "Título del anexo" in html
    assert "<li>" in html                     # campos de varias líneas como lista


def test_motivo_obligatorio_y_solo_desde_el_informe(cerrada, entorno):  # noqa: F811
    with pytest.raises(ValueError, match="motivo"):
        derivacion.derivar(cerrada, "otro_ciclo", "  ")
    with pytest.raises(ValueError, match="reabrir"):
        derivacion.derivar(cerrada, "reabrir", "x", "fase_b")
    run, _, _, _ = entorno
    with pytest.raises(RuntimeError, match="informe"):
        derivacion.derivar(run, "reiniciar", "x")


def test_otro_ciclo_completo_y_comparacion_en_el_informe(entorno):  # noqa: F811
    run, recursos, modelos, _ = entorno
    _hasta_el_informe(run, recursos)
    antes = huella(run.carpeta)
    acum = derivacion.acumulado(run)
    assert acum["total"]["llamadas"] > 0

    nueva = derivacion.derivar(run, "otro_ciclo", "Revisa los derechos de las emisoras")
    modelos["A"].run_ref[0] = nueva          # los evaluadores falsos leen la ejecución en curso
    e = avanzar(nueva, recursos)
    assert e.espera == "dueno" and "tarjetas" in e.detalle
    b = nueva.estado["fase_b"]
    assert b["ciclo"] == 2 and [v["nombre"] for v in b["versiones"]] == ["v1", "v1.1"]   # parte de la adoptada
    ataque = nueva.leer("prompts/b2_ataque/atacante.md")
    assert "Revisa los derechos de las emisoras" in ataque and not nueva.existe("prompts/b2_constructor")
    assert nueva.estado["pendientes"]["b2_ataque"]["atacante"]["asignado"] == "C"            # rotación del ciclo 2

    fase_b.decidir_tarjetas(nueva, usar_por_defecto=True)
    e = avanzar(nueva, recursos)
    # Corrección, verificación, veredicto cruzado y pasada final, sin preguntar.
    assert e.espera == "dueno" and "Adoptar" in e.detalle
    assert [v["nombre"] for v in nueva.estado["fase_b"]["versiones"]] == ["v1", "v1.1", "v2.1", "v2.2"]
    correccion = nueva.leer("prompts/b2_correccion/constructor.md")
    assert "Revisa los derechos de las emisoras" in correccion
    fase_b.decidir_cierre_ciclo(nueva, "adoptar", "Mejor que la anterior")
    avanzar(nueva, recursos)

    informe = nueva.leer("informe.md")
    comp = informe.split("## Comparación con la ejecución anterior", 1)[1].split("\n## ", 1)[0]
    assert "| Versión | v1.1 | v2.2 |" in comp and "Preguntas abiertas" in comp and "Afirmaciones" in comp
    assert "Revisa los derechos de las emisoras" in comp and "Coste conocido acumulado del caso" in comp
    total = derivacion.acumulado(nueva)
    assert total["anteriores"]["llamadas"] == acum["total"]["llamadas"]
    assert total["total"]["llamadas"] == acum["total"]["llamadas"] + total["esta"]["llamadas"]
    assert huella(run.carpeta) == antes


def test_reabrir_desde_la_criba_rehace_criba_y_cartera(entorno):  # noqa: F811
    run, recursos, _, _ = entorno
    _hasta_el_informe(run, recursos)
    antes = huella(run.carpeta)
    nueva = derivacion.derivar(run, "reabrir", "Otra criba con los criterios corregidos", "criba")
    assert nueva.existe("grupos.json") and not nueva.existe("criba/S1.json") and not nueva.existe("cartera.json")
    assert "criba" not in nueva.estado["pendientes"] and "fase_a" in nueva.estado["pendientes"]
    assert not [d for d in nueva.decisiones() if d["fase"] == "cartera"]
    e = avanzar(nueva, recursos)
    assert e.fase == "cartera" and e.espera == "dueno" and nueva.existe("criba/S1.json")
    assert huella(run.carpeta) == antes


def test_la_interfaz_ofrece_las_salidas_y_lleva_a_la_nueva(tmp_path):
    import threading
    from test_interfaz import Cliente
    from tresia.interfaz import tarjetas
    from tresia.interfaz.servidor import Aplicacion, crear_servidor
    base = tmp_path / "ejecuciones"
    shutil.copytree(CASO2, base / "20261130-000000_caso-2")
    original = Ejecucion.abrir(base / "20261130-000000_caso-2")
    s = tarjetas.salidas(original)
    assert s["cerrada"] and s["hay_adoptada"] and s["adoptada"] == "v1.2"
    assert [k for k, _ in s["reabribles"]] == ["encuadre", "linea_base", "fase_a", "criba", "cartera"]
    assert s["coste"].endswith("USD") and s["llamadas"] > 0
    antes = huella(original.carpeta)

    app = Aplicacion(base, perfil=None)
    servidor = crear_servidor(app, 0)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    try:
        c = Cliente(app)
        _, pagina, _ = c.get(f"/e/{original.carpeta.name}")
        assert "Ejecución cerrada: ¿qué más quieres hacer?" in pagina and "Otro ciclo de fase B" in pagina
        estado, _, destino = c.post(f"/e/{original.carpeta.name}/derivar", {"salida": "reabrir", "desde": "cartera",
                                                                             "motivo": ""})
        assert destino == f"/e/{original.carpeta.name}"                  # sin motivo no se crea nada
        assert len(list(base.iterdir())) == 1
        estado, _, destino = c.post(f"/e/{original.carpeta.name}/derivar", {"salida": "reabrir", "desde": "cartera",
                                                                             "motivo": "Añadir la custodia de claves"})
        assert estado == 303 and destino != f"/e/{original.carpeta.name}"
        app.trabajos.esperar(base / destino.removeprefix("/e/"), 60)
        _, pagina, _ = c.get(destino)
        assert "Deriva de" in pagina and f'href="/e/{original.carpeta.name}"' in pagina
        assert "Añadir la custodia de claves" in pagina
    finally:
        servidor.shutdown()
        servidor.server_close()
    assert huella(original.carpeta) == antes
