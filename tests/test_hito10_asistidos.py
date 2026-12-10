"""Hito 10 (addendum §1.2 y §1.3): encuadre asistido y revisión asistida."""

import hashlib
import json
import re
import shutil
from pathlib import Path

import pytest

from test_orquestacion import _primera_frase, respuesta_revision
from tresia.adaptadores.base import Adaptador
from tresia.interfaz import tarjetas
from tresia.motor import Ejecucion, asistido, encuadre, manual
from tresia.motor.flujo import avanzar
from tresia.motor.informe import generar_informe
from tresia.motor.llamadas import Recursos

CASO2 = Path(__file__).resolve().parent.parent / "fixtures" / "caso-copias-servidor" / "ejecucion"

PROPUESTA_CASO2 = {
    "objective": "Diseñar un plan de copias de seguridad para un servidor doméstico Linux sin copia externa.",
    "object_to_validate": "El plan de una página con pasos y rutina mensual",
    "constraints": ["El SAI no tiene puerto de datos: no avisa de los cortes ni permite apagado automático",
                    "El servidor no tiene puertos expuestos a internet"],
    "known_facts": ["El servidor está en casa, en [ciudad]", "La red es [VPN] con acceso por túnel SSH"],
    "test_rules": ["Nada se ejecuta en el servidor durante la prueba"],
    "owner_principles": ["Proporcionalidad"],
    "must_cover": ["Copia local", "Copia fuera de casa", "Restauración probada"],
    "chain_stages": ["identificar datos", "copia local", "copia fuera de casa"],
    "screening_criteria": {"impacto": "efecto en el objetivo", "coste": "gasto casi nulo"},
    "phase_a_quotas": {"min": 10, "max": 20},
    "length_limits": {"body": 600, "annex": 300},
    "portfolio_size": 8,
    "material_labels": [{"name": "Descripción del servidor", "label": "constraint",
                         "why": "Incluye el límite del SAI, que tiene que llegar a los papeles."}],
    "notes": ["El volumen de datos está sin completar."],
}


class VerificadorAsistido(Adaptador):
    """Responde a las tareas framing, review y plain-version; guarda los prompts."""

    def __init__(self, review=None):
        super().__init__({"proveedor": "falso"})
        self.prompts = []
        self.review = review or []          # respuestas preparadas para «review», en orden

    def _llamar(self, prompt):
        self.prompts.append(prompt)
        tarea = re.search(r"Run ONLY the task «([\w-]+)»", prompt).group(1)
        if tarea == "framing":
            datos = PROPUESTA_CASO2
        elif tarea == "review":
            datos = self.review.pop(0)(prompt) if self.review else respuesta_revision(prompt)
        elif tarea == "plain-version":
            datos = {"text": "## Qué hacer\n\nCada noche se hace una copia. " + _primera_frase(prompt)}
        else:
            raise AssertionError(tarea)
        texto = json.dumps(datos, ensure_ascii=False)
        return texto, texto


def recursos(v):
    return Recursos(modelos={}, verificadores=lambda run, ficha: [(v, "verificador-falso")])


def huella(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


# --- encuadre asistido ------------------------------------------------------------------------
@pytest.fixture
def en_encuadre(tmp_path):
    run = Ejecucion.crear(tmp_path, "Copias (encuadre asistido)")
    indice = json.loads((CASO2 / "materiales" / "indice.json").read_text(encoding="utf-8"))
    for m in indice:
        encuadre.ingestar(run, m["nombre"], m["etiqueta"],
                          texto=(CASO2 / "materiales" / m["archivo"]).read_text(encoding="utf-8"))
    encuadre.cerrar_ingesta(run)
    avanzar(run)
    assert run.fase_actual == "encuadre"
    return run


def test_la_propuesta_lee_tambien_el_contexto_y_rellena_el_formulario(en_encuadre):
    run, v = en_encuadre, VerificadorAsistido()
    asistido.pedir_propuesta(run, "Quiero un plan sencillo; el SAI no avisa de los cortes.")
    e = avanzar(run, recursos(v))
    assert e.espera == "dueno" and "propone el verificador" in e.detalle
    prompt = v.prompts[0]
    assert "SAI sin puerto de datos" in prompt                  # material de contexto: solo para esta tarea
    assert "context (other roles never see it)" in prompt
    assert "Quiero un plan sencillo" in prompt

    t = tarjetas.tarjeta(run, {"espera": "dueno"})
    assert t["tipo"] == "encuadre" and t["propuesta"]
    assert "SAI no tiene puerto de datos" in t["valores"]["restricciones"]          # aceptación §1.2, parte del motor
    assert "en casa" in t["valores"]["hechos_conocidos"]
    assert t["valores"]["reglas_de_la_prueba"] == "Nada se ejecuta en el servidor durante la prueba"
    # Los números no se rellenan (el verificador los inventaba): solo se enseñan.
    assert not {"cuotas_fase_a", "limite_cuerpo", "limite_anexo", "cartera_n"} & set(t["valores"])
    assert t["numeros"] == ["cuotas de la fase A: 10–20 opciones", "límites de palabras: cuerpo 600, anexo 300",
                            "opciones en la cartera: 8"]
    assert t["sugerencias"] == [{"nombre": "Descripción del servidor", "etiqueta": "restriccion", "ahora": "contexto",
                                 "por_que": "Incluye el límite del SAI, que tiene que llegar a los papeles."}]


def test_el_dueno_edita_confirma_y_el_contexto_sigue_sin_llegar_a_los_papeles(en_encuadre):
    run, v = en_encuadre, VerificadorAsistido()
    asistido.pedir_propuesta(run)
    avanzar(run, recursos(v))
    valores = tarjetas.tarjeta(run, {"espera": "dueno"})["valores"]
    formulario = {k: str(x) for k, x in valores.items() if not isinstance(x, dict)}
    formulario["hechos_conocidos"] += "\nEl PC con Windows está en la misma casa"     # el dueño corrige
    tarjetas._encuadre(run, formulario)
    ficha = run.leer("ficha.json")
    assert ficha["partio_de_propuesta_del_verificador"]
    assert ficha["restricciones"][0].startswith("El SAI no tiene puerto de datos")
    assert ficha["reglas_de_la_prueba"] == ["Nada se ejecuta en el servidor durante la prueba"]
    assert ficha["hechos_conocidos"][-1] == "El PC con Windows está en la misma casa"
    assert ficha["etapas"] == PROPUESTA_CASO2["chain_stages"]
    assert ficha["cartera_n"] == 10 and "cartera_n" in ficha["valores_por_defecto"]   # el número no venía relleno
    # Nada avanza sin su confirmación.
    assert avanzar(run, recursos(v)).detalle == "Confirma la ficha del caso."
    tarjetas._confirmar_ficha(run, {})
    from tresia.motor.fase_a import preparar_fase_a
    fichas = preparar_fase_a(run)
    assert all("SAI sin puerto de datos" not in f for f in fichas.values())          # contexto: nunca
    assert all("El SAI no tiene puerto de datos" in f for f in fichas.values())      # restricción: sí
    assert all("Nada se ejecuta en el servidor" not in f for f in fichas.values())   # regla de la prueba: no


def test_cambiar_la_etiqueta_que_sugiere_el_verificador(en_encuadre):
    run = en_encuadre
    tarjetas._reetiquetar(run, {"nombre": "Descripción del servidor", "etiqueta": "restriccion"})
    assert next(m for m in encuadre.materiales(run) if m["nombre"] == "Descripción del servidor")["etiqueta"] == "restriccion"
    assert run.decisiones("encuadre")[-1]["tipo"] == "reetiquetar"
    with pytest.raises(ValueError):
        tarjetas._reetiquetar(run, {"nombre": "No existe", "etiqueta": "objeto"})


def test_la_propuesta_es_opcional_y_las_etapas_y_caras_por_defecto_estan_vacias(en_encuadre):
    run = en_encuadre
    assert avanzar(run).detalle.startswith("Responde a las preguntas del encuadre")
    tarjetas._encuadre(run, {"objetivo": "Objetivo.", "objeto_a_validar": "El plan"})
    ficha = run.leer("ficha.json")
    assert ficha["etapas"] == [] and ficha["caras"] == []
    assert not ficha.get("partio_de_propuesta_del_verificador")
    with pytest.raises(ValueError, match="Ya hay ficha"):
        asistido.pedir_propuesta(run)


def test_sin_verificador_la_propuesta_queda_para_el_modo_manual(en_encuadre):
    run = en_encuadre
    asistido.pedir_propuesta(run)
    e = avanzar(run, Recursos(modelos={}, verificadores=lambda run, ficha: []))
    assert e.espera == "respuestas" and e.paso == asistido.PASO_ENCUADRE
    manual.recibir_respuesta(run, asistido.PASO_ENCUADRE, "V", json.dumps(PROPUESTA_CASO2, ensure_ascii=False))
    assert avanzar(run).detalle.startswith("Revisa la ficha que propone el verificador")


# --- revisión asistida (aceptación 5) -----------------------------------------------------------
@pytest.fixture
def adoptada(tmp_path):
    """La prueba 2 justo después de adoptar la v1.2, antes de aprobar el informe."""
    shutil.copytree(CASO2, tmp_path / "c2")
    run = Ejecucion.abrir(tmp_path / "c2")
    run.estado["fases"]["informe"] = "en_curso"
    run.guardar()
    decisiones = run.carpeta / "decisiones.jsonl"          # sin la aprobación del informe
    lineas = decisiones.read_text(encoding="utf-8").splitlines()
    decisiones.write_text("".join(l + "\n" for l in lineas if json.loads(l)["fase"] != "informe"), encoding="utf-8")
    (run.carpeta / "informe.md").unlink(missing_ok=True)
    return run


def test_aceptacion_5_contraste_con_cita_y_version_llana_derivada(adoptada):
    run, v = adoptada, VerificadorAsistido()
    ruta_v12 = run.carpeta / "faseB" / "ciclo_1" / "version_v1.2.md"
    antes = huella(ruta_v12)
    e = avanzar(run, recursos(v))
    assert e.espera == "dueno" and e.fase == "informe"
    r = asistido.revision(run)
    assert r["version"] == "v1.2"
    cobertura = [c for c in r["contraste"] if c["kind"] == "must_cover"]
    ficha = run.leer("ficha.json")
    assert [c["item"] for c in cobertura] == encuadre.cobertura(ficha) and len(cobertura) == 6
    assert all(c["status"] == "covered" and c["located"] and c["quote"] for c in cobertura)
    assert {c["item"] for c in r["contraste"] if c["kind"] == "constraint"} == {"Servidor sin internet",
                                                                               "Datos de voz de terceros"}
    # La versión llana es un archivo aparte, marcado como derivado; la adoptada no cambia.
    llana = (run.carpeta / asistido.LLANA).read_text(encoding="utf-8")
    assert llana.startswith("> Versión para el dueño en lenguaje llano, derivada de la versión v1.2.")
    assert huella(ruta_v12) == antes
    assert run.estado["fase_b"]["version_adoptada"] == "v1.2"
    informe = run.leer("informe.md")
    assert "## Revisión asistida" in informe and "| tiene que cubrir | Copia local" not in informe
    assert informe.count("| tiene que cubrir |") == 6 and "| cubierto |" in informe
    assert "derivada de v1.2, no la reemplaza" in informe


def test_el_contraste_pide_reintento_si_falta_un_punto_o_la_cita_no_esta(adoptada):
    run = adoptada
    mala = lambda p: {**respuesta_revision(p), "contrast": [{**c, "quote": "una frase que no está en el texto"}  # noqa: E731
                                                          for c in respuesta_revision(p)["contrast"][1:]]}
    v = VerificadorAsistido(review=[mala])
    avanzar(run, recursos(v))
    reintento = run.leer("prompts/revision/contraste_reintento1.md")
    assert "is missing from \"contrast\"" in reintento and "is not in the text word for word" in reintento
    assert all(c["located"] for c in asistido.revision(run)["contraste"])           # el segundo intento vale


def test_alerta_de_proporcionalidad_y_puntos_sin_cubrir_en_la_tarjeta(adoptada):
    run = adoptada

    def sobredimensionado(p):
        d = respuesta_revision(p)
        d["contrast"][0] |= {"status": "missing", "quote": ""}
        d["proportionality"] = {"oversized": True, "why": "Tres destinos y monitorización para un solo servidor.",
                                "suggestion": "Quitar el disco rotado."}
        return d

    avanzar(run, recursos(VerificadorAsistido(review=[sobredimensionado])))
    t = tarjetas.tarjeta(run, {"espera": "dueno"})
    assert t["revision"]["proporcionalidad"]["oversized"] and t["revision"]["faltan"] == 1
    informe = run.leer("informe.md")
    assert "> **Alerta de proporcionalidad:** Tres destinos" in informe and "| falta | —" in informe
    assert any("Alerta de proporcionalidad" in a["texto"] for a in run.estado["avisos"])


def test_una_ejecucion_ya_cerrada_no_se_revisa_ni_se_toca(tmp_path):
    shutil.copytree(CASO2, tmp_path / "c2")
    run = Ejecucion.abrir(tmp_path / "c2")
    e = avanzar(run, recursos(VerificadorAsistido()))
    assert e.terminada and not run.existe(asistido.REVISION)


def test_la_pantalla_muestra_los_bloques_plegables_y_las_citas_del_informe():
    from tresia.interfaz.vistas import md_a_html
    html = md_a_html("<details open><summary>Texto <b></summary>\n\n## T\n\n</details>\n\n> **Atención:** uno\n> dos")
    assert "<details open><summary>Texto &lt;b&gt;</summary>" in html and "</details>" in html
    assert "&lt;/details&gt;" not in html
    assert "<blockquote><p><strong>Atención:</strong> uno<br>dos</p></blockquote>" in html


def test_la_propuesta_no_rellena_un_solo_criterio_ni_sugerencias_que_no_son_sacar_limites(en_encuadre):
    run = en_encuadre
    asistido.pedir_propuesta(run)
    run.escribir(asistido.PROPUESTA, {**PROPUESTA_CASO2, "screening_criteria": {"name": "privacidad y viabilidad"},
                                      "material_labels": [{"name": "Descripción del servidor", "label": "object"},
                                                          {"name": "Situación Actual", "label": "constraint"}]})
    t = tarjetas.tarjeta(run, {"espera": "dueno"})
    assert "criterios_criba" not in t["valores"]             # el dueño ve los de por defecto y puede enviar
    assert t["sugerencias"] == []                            # solo «de contexto a restricción»


def test_el_ejemplo_de_framing_no_trae_numeros_que_copiar():
    from tresia import papeles
    ficha = papeles.componer_ficha("verifier", {"materials": []}, "framing")
    assert '"min": 15' not in ficha and '"body": 600' not in ficha and '"portfolio_size": 10' not in ficha
    assert "where the equipment is" in ficha
