"""Tipo de encargo «Explorar opciones» (PROPUESTA-H14 §1, §4 y §5), entrega 1.

Fases por tipo, ficha con panel (propuesta por un investigador y corregida por el dueño),
rondas de tres investigadores a ciegas, unión (no votación) e informe con aviso fijo.
"""

import json
import re
import threading
from pathlib import Path

import pytest

from test_interfaz import Cliente
from tresia.adaptadores.base import Adaptador
from tresia.interfaz.servidor import Aplicacion, crear_servidor
from tresia.motor import Ejecucion, encuadre, exploracion as X
from tresia.motor.ejecucion import NO_APLICA
from tresia.motor.flujo import avanzar
from tresia.motor.llamadas import Recursos

HISTORIA = (Path(__file__).resolve().parent.parent / "fixtures" / "caso-exploracion-inventado" / "historia.md").read_text(encoding="utf-8")

RONDA = {
    "A": {"hypotheses": [{"id": "H1", "name": "Enfermedad de Still del adulto", "likelihood": "high",
                          "supports": ["fiebre en picos", "ferritina alta"], "against": [], "tests": ["ferritina glicosilada"],
                          "refs": ["R1"]}],
          "treatments": [{"name": "Anakinra", "for": "H1", "evidence": "case-series", "experimental": False, "refs": ["R1"]}],
          "specialists": [{"specialty": "Reumatología", "why": "Still", "bring": ["analíticas"], "ask": ["¿ferritina glicosilada?"],
                           "after": ""}],
          "references": [{"id": "R1", "title": "Adult-onset Still's disease", "pmid": "123456", "year": "2020"}],
          "searches": ["adult onset Still disease ferritin"], "gaps": ["Falta la ferritina glicosilada"]},
    "B": {"hypotheses": [{"id": "H1", "name": "Still del adulto", "likelihood": "medium", "supports": ["erupción"],
                          "refs": ["X9"]}],
          "trials": [{"title": "Ensayo de un inhibidor de IL-1", "registry_id": "NCT00000001", "why": "Still refractario"}],
          "specialists": [{"specialty": "Enfermedades autoinflamatorias", "why": "brotes periódicos", "after": "Reumatología"}],
          "references": [{"id": "X9", "title": "Otra revisión", "pmid": "123456"}]},
    "C": {"hypotheses": [{"id": "H1", "name": "Síndrome autoinflamatorio monogénico", "likelihood": "low",
                          "tests": ["panel genético"], "refs": []}],
          "specialists": [{"specialty": "Genética clínica", "why": "descartar causa monogénica"}]},
}
PANEL = {"question": "¿Qué explica los brotes febriles y qué opciones quedan?", "key_facts": ["Fiebre cada 4–6 semanas"],
         "ruled_out": ["Lupus"], "tried": ["Hidroxicloroquina: sin respuesta"], "consulted": ["Reumatología"],
         "constraints": ["No puede viajar fuera de su comunidad"],
         "panel": [{"specialty": "Reumatología", "why": "artritis"}, {"specialty": "Dermatología", "why": "erupción"}]}


def revision(letra):
    """Lo que devuelve un especialista del panel: valora H1 y echa en falta otra hipótesis."""
    return {"assessments": [{"id": "H1", "view": "plausible" if letra != "C" else "doubtful",
                             "why": "la ferritina encaja" if letra != "C" else "falta ferritina glicosilada"},
                            {"id": "H99", "view": "plausible"}],
            "missing": [{"kind": "hypothesis", "name": "Síndrome de Schnitzler", "why": "urticaria y fiebre", "refs": ["P1"]},
                        {"kind": "test", "name": "Electroforesis de proteínas", "why": "buscar gammapatía"}],
            "red_flags": ["Descartar síndrome de activación macrofágica si la ferritina sube mucho"],
            "questions": ["¿Tiene sentido pedir IL-18?"], "bring": ["Ferritinas seriadas"],
            "references": [{"id": "P1", "title": "Schnitzler syndrome review", "pmid": "555"}]}


ATAQUE = {"effectiveness_review": {"result_needed": "Preparar las consultas", "parts": [], "can_decide_at_exit": "yes"},
          "findings": [{"id": "A1", "name": "Falta descartar linfoma", "axis": "effectiveness", "severity": "high",
                        "section": "Hipótesis", "problem": "No se plantea un linfoma", "fix": "Añadir la biopsia como pregunta"}],
          "additions": [{"name": "Calendario de brotes", "description": "Registrar fechas de fiebre", "why": "ver periodicidad"}],
          "verdict": "ready with conditions", "verdict_reason": "Sirve para preparar las consultas si se añade el linfoma.",
          "path_to_ready": ["Añadir el linfoma"]}


def propuestas(letra):
    """Dos modelos proponen lo mismo y el tercero otra cosa; todos opinan de la idea del dueño."""
    nombre = "Depósito ante tercero" if letra != "C" else "Cobrar por gestionar"
    return {"proposals": [{"name": nombre, "how_it_works": "El dinero lo guarda un tercero", "first_step": "Hablar con un notario",
                           "refs": ["R1"]}],
            "owner_ideas": [{"id": "O1", "verdict": "works_with_changes" if letra != "C" else "does_not_work",
                             "why": "Depende del país", "refs": ["R1"]}],
            "references": [{"id": "R1", "title": f"Ley del depósito {letra}", "url": f"https://example.org/{letra}"}]}


SINTESIS = {"answer": "Así no, pero sí de otra manera.", "conclusions": [{"text": "Hace falta terreno", "confidence": "high"}],
            "proposals": [{"name": "Dinero en manos de un tercero", "how_it_works": "Se libera por hitos",
                           "first_step": "Hablar con un notario", "risks": ["No sirve para gastar antes"],
                           "built_from": ["P1", "P2", "P3", "P99"]}],
            "owner_ideas": [{"id": "O1", "verdict": "works_with_changes", "explanation": "En un país sí", "disagreement": "Uno lo niega"}],
            "next_steps": [{"step": "Elegir país", "decides": "Qué ley se aplica"}]}


class Investigador(Adaptador):
    def __init__(self, letra):
        super().__init__({"proveedor": "falso", "tipo": "falso"})
        self.letra, self.prompts = letra, []

    def _llamar(self, prompt):
        self.prompts.append(prompt)
        if "task «panel»" in prompt:
            datos = PANEL
        elif "You review, as an experienced specialist" in prompt:
            datos = revision(self.letra)
        elif "You are the attacker" in prompt:
            datos = ATAQUE
        elif "You design workable proposals" in prompt:
            datos = propuestas(self.letra)
        elif "You write the short summary" in prompt:
            datos = SINTESIS
        else:
            datos = RONDA[self.letra]
        return json.dumps(datos, ensure_ascii=False), json.dumps(datos, ensure_ascii=False)


class Verificador(Adaptador):
    """Agrupa «Enfermedad de Still del adulto» con «Síndrome autoinflamatorio monogénico» solo si se le pide;
    por defecto no agrupa nada. En la comprobación de fuentes, apoya con una cita del resumen."""
    def __init__(self, grupos=None):
        super().__init__({"proveedor": "falso", "tipo": "falso"})
        self.grupos, self.prompts = grupos or {"hypotheses": [], "treatments": []}, []

    def _llamar(self, prompt):
        self.prompts.append(prompt)
        if "task «group-findings»" in prompt:
            datos = self.grupos
        else:
            fuentes = re.findall(r'"source": "(\d+)"', prompt)
            datos = {"checks": [{"source": s, "claim": "x", "verdict": "supports",
                                 "quote": "Anakinra was effective in adult-onset Still's disease."} for s in fuentes]}
        return json.dumps(datos), json.dumps(datos)


@pytest.fixture(autouse=True)
def sin_red(monkeypatch):
    """Nada sale a la red en las pruebas: PubMed, Europe PMC y ClinicalTrials.gov falsos."""
    from tresia.motor import busqueda

    def obtener(url):
        if "esummary" in url:
            return {"result": {"123456": {"title": "Adult-onset Still's disease", "fulljournalname": "Rheum", "pubdate": "2020"}}}
        if "esearch" in url:
            return {"esearchresult": {"idlist": ["123456"]}}
        if "europepmc" in url:
            return {"resultList": {"result": [{"pmid": "123456", "title": "Adult-onset Still's disease", "pubYear": "2020",
                                               "abstractText": "Background. Anakinra was effective in adult-onset Still's disease."}]}}
        if "/studies/NCT00000001" in url:
            return {"protocolSection": {"identificationModule": {"nctId": "NCT00000001", "briefTitle": "IL-1 trial"},
                                        "statusModule": {"overallStatus": "RECRUITING"},
                                        "contactsLocationsModule": {"locations": [{"country": "Spain"}]}}}
        if "clinicaltrials" in url:
            return {"studies": []}
        raise OSError("sin red")
    monkeypatch.setattr(busqueda, "_obtener", obtener)


def recursos(verificador=None):
    modelos = {l: Investigador(l) for l in "ABC"}
    v = verificador or Verificador()
    return Recursos(modelos=modelos, verificadores=lambda run, ficha: [(v, "verificador-falso")]), modelos


def caso(tmp_path):
    run = Ejecucion.crear(tmp_path, "Caso de exploración", {"tipo_encargo": "explorar"})
    encuadre.ingestar(run, "Historia", "objeto", texto=HISTORIA)
    encuadre.ingestar(run, "Notas mías", "contexto", texto="Esto solo lo veo yo.")
    encuadre.cerrar_ingesta(run)
    return run


# --- fases por tipo --------------------------------------------------------------------------------
def test_fases_por_tipo(tmp_path):
    run = caso(tmp_path)
    assert run.estado["fases"]["linea_base"] == NO_APLICA and run.estado["fases"]["fase_b"] == NO_APLICA
    assert run.estado["fases"]["investigacion"] == "pendiente"
    mejorar = Ejecucion.crear(tmp_path / "m", "Mejorar")
    assert mejorar.estado["fases"]["investigacion"] == NO_APLICA
    assert mejorar.tipo_encargo == "mejorar"


def test_ejecucion_antigua_sin_la_fase_nueva_se_abre(tmp_path):
    run = Ejecucion.crear(tmp_path, "Antigua")
    datos = json.loads((run.carpeta / "run.json").read_text(encoding="utf-8"))
    del datos["fases"]["investigacion"]
    (run.carpeta / "run.json").write_text(json.dumps(datos), encoding="utf-8")
    assert Ejecucion.abrir(run.carpeta).estado["fases"]["investigacion"] == NO_APLICA


def test_tipo_solo_en_la_ingesta(tmp_path):
    run = Ejecucion.crear(tmp_path, "x")
    run.fijar_tipo_encargo("explorar")
    assert run.estado["fases"]["cartera"] == NO_APLICA
    assert any(d["tipo"] == "tipo_encargo" for d in run.decisiones())
    with pytest.raises(ValueError):
        run.fijar_tipo_encargo("otro")
    run = caso(tmp_path / "b")
    avanzar(run, None)
    with pytest.raises(ValueError):
        run.fijar_tipo_encargo("mejorar")


# --- ficha -----------------------------------------------------------------------------------------
def test_ficha_validaciones(tmp_path):
    run = caso(tmp_path)
    avanzar(run, None)
    with pytest.raises(ValueError, match="pregunta"):
        X.crear_ficha(run, {"panel": "Reumatología"})
    with pytest.raises(ValueError, match="panel"):
        X.crear_ficha(run, {"pregunta": "¿Qué pasa?"})
    with pytest.raises(ValueError, match="rondas"):
        X.crear_ficha(run, {"pregunta": "¿Qué pasa?", "panel": "Reumatología", "rondas": "9"})
    f = X.crear_ficha(run, {"pregunta": "¿Qué pasa?", "panel": "Reumatología: artritis\nGenética"})
    assert f["rondas"] == 3 and f["panel"][1] == {"especialidad": "Genética", "por_que": ""}


# --- flujo completo --------------------------------------------------------------------------------
def test_flujo_completo_con_propuesta_rondas_e_informe(tmp_path):
    run = caso(tmp_path)
    rec, modelos = recursos()
    estado = avanzar(run, rec)
    assert (estado.fase, estado.espera) == ("encuadre", "dueno")

    X.pedir_propuesta(run, "Quiero saber qué opciones quedan")
    estado = avanzar(run, rec)
    assert "propone el investigador" in estado.detalle
    prompt_panel = modelos["A"].prompts[0]
    assert "task «panel»" in prompt_panel and "Esto solo lo veo yo" not in prompt_panel   # nunca el contexto
    valores = X.valores_de_propuesta(X.propuesta(run))
    assert valores["panel"] == "Reumatología: artritis\nDermatología: erupción"

    X.crear_ficha(run, {**valores, "rondas": "2"})
    run.aprobar("Ficha confirmada")
    estado = avanzar(run, rec)
    # Tras la ronda 1, el dueño ve las búsquedas del motor antes de que salga nada.
    assert (estado.fase, estado.paso, estado.espera) == ("investigacion", "busquedas_1", "dueno")
    from tresia.motor import busqueda
    assert busqueda.registro(run, 1)["propuestas"] == ["adult onset Still disease ferritin"]
    busqueda.aprobar(run, 1, ["adult onset Still disease ferritin"], ["Still disease IL-18"])
    estado = avanzar(run, rec)
    assert (estado.fase, estado.espera) == ("informe", "dueno")
    assert X.rondas_hechas(run) == 2
    prompts_ronda = [p for m in modelos.values() for p in m.prompts if "task «round»" in p]
    assert len(prompts_ronda) == 6
    segunda = [p for p in prompts_ronda if "2 of 2" in p]
    assert len(segunda) == 3 and all("previous_findings" in p and "Enfermedad de Still del adulto" in p for p in segunda)
    clave = re.compile(r"### engine_search_results\n")
    assert all(clave.search(p) and "Still disease IL-18" in p for p in segunda)
    assert not any(clave.search(p) for p in prompts_ronda if "1 of 2" in p)
    assert not any(re.search(r"\b[ABC]\b\s*brought", p) for p in segunda)                 # nunca quién trajo qué

    u = run.leer(X.UNION)
    still = next(h for h in u["hipotesis"] if "Still" in h["nombre"])
    assert "Still del adulto" in still["nombre"] and still["fuentes"] == 2 and not still["una_sola_fuente"]
    mono = next(h for h in u["hipotesis"] if "monogénico" in h["nombre"])
    assert mono["una_sola_fuente"]
    ref = next(r for r in u["referencias"] if r["clave"] == "pmid:123456")
    assert len(ref["modelos"]) == 2                                                    # el mismo PMID se une
    assert any(r["clave"] == "pmid:555" for r in u["referencias"])                     # y la del panel también entra

    informe = run.leer("informe.md")
    assert informe.count("No es un diagnóstico ni una indicación de tratamiento") == 2
    assert informe.index("Still del adulto") < informe.index("monogénico")
    assert "una sola fuente" in informe and "NCT00000001" in informe
    assert "### Enfermedades autoinflamatorias" in informe and "Después de: Reumatología" in informe
    assert "Dermatología" in informe.split("## 5. A quién consultar")[1]           # del panel, sin tratar
    # Panel: 2 especialidades × 3 revisores; valoraciones por hallazgo y lo que añade, en la unión.
    revisiones = [p for m in modelos.values() for p in m.prompts if "You review, as an experienced specialist" in p]
    assert len(revisiones) == 6 and all("H1" in p for p in revisiones)
    assert "Panel: plausible para Reumatología, Dermatología; dudosa para Reumatología, Dermatología." in informe
    schn = next(h for h in u["hipotesis"] if "Schnitzler" in h["nombre"])
    assert schn["del_panel"] == ["Reumatología", "Dermatología"]
    assert "## 4. Revisión del panel de especialistas" in informe and "Electroforesis de proteínas" in informe
    assert "Descartar síndrome de activación macrofágica" in informe
    # Revisión crítica: lee el borrador (sin la sección crítica) y sus hallazgos entran en el informe.
    ataques = [p for m in modelos.values() for p in m.prompts if "You are the attacker" in p]
    assert len(ataques) == 1 and "Revisión del panel de especialistas" in ataques[0]
    assert "**Falta descartar linfoma** (gravedad alta; Hipótesis)" in informe and "Qué hacer: Añadir la biopsia" in informe
    assert "**Falta: Calendario de brotes.**" in informe and "Para que el informe sirva: Añadir el linfoma" in informe
    assert "**verificada**" in informe                        # existe y el resumen lo apoya, con cita
    assert "NCT00000001 (en ClinicalTrials.gov: reclutando; países: Spain)" in informe

    run.aprobar("Informe aprobado")
    assert avanzar(run, rec).terminada


def test_modo_manual_deja_las_fichas_de_la_ronda(tmp_path):
    run = caso(tmp_path)
    avanzar(run, None)
    X.crear_ficha(run, {"pregunta": "¿Qué pasa?", "panel": "Reumatología", "rondas": "1"})
    run.aprobar()
    estado = avanzar(run, None)
    assert estado.espera == "respuestas" and estado.detalle.startswith("Ronda 1 de 1")
    assert sorted(estado.pendientes) == ["I1", "I2", "I3"]
    assert all(p["web"] for p in run.estado["pendientes"]["ronda_1"].values())       # con búsqueda web


# --- interfaz --------------------------------------------------------------------------------------
@pytest.fixture
def app(tmp_path):
    rec, _ = recursos()
    aplicacion = Aplicacion(tmp_path / "ejecuciones", perfil={"modelos": {}}, recursos=rec)
    servidor = crear_servidor(aplicacion, 0)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    yield aplicacion, Cliente(aplicacion)
    servidor.shutdown()
    servidor.server_close()


def test_interfaz_de_punta_a_punta(app):
    aplicacion, cliente = app
    _, pagina, _ = cliente.get("/")
    assert 'value="explorar"' in pagina
    _, _, destino = cliente.post("/nueva", {"nombre": "Caso médico inventado", "modo": "automatico",
                                            "tipo_encargo": "explorar"})
    carpeta = aplicacion.base / destino.removeprefix("/e/")
    esperar = lambda: aplicacion.trabajos.esperar(carpeta, 30)  # noqa: E731
    esperar()
    cliente.post(f"{destino}/accion/material", {"nombre": "Historia", "etiqueta": "objeto", "texto": HISTORIA})
    cliente.post(f"{destino}/accion/cerrar_ingesta")
    esperar()
    _, pagina, _ = cliente.get(destino)
    assert "Explorar opciones" in pagina and "Panel de especialidades" in pagina
    assert "Línea base" not in pagina and "Investigación en rondas" in pagina

    cliente.post(f"{destino}/accion/explorar_propuesta", {"planteamiento": ""})
    esperar()
    _, pagina, _ = cliente.get(destino)
    assert "Dermatología: erupción" in pagina
    cliente.post(f"{destino}/accion/explorar_ficha", {"pregunta": "¿Qué explica los brotes?", "panel": "Reumatología: artritis",
                                                      "rondas": "1"})
    esperar()
    _, pagina, _ = cliente.get(destino)
    assert "¿Confirmas la ficha del caso?" in pagina and "7 llamadas a modelos" in pagina
    cliente.post(f"{destino}/accion/confirmar_ficha")
    esperar()
    run = Ejecucion.abrir(carpeta)
    assert run.fase_actual == "informe"
    _, pagina, _ = cliente.get(f"{destino}/informe")
    assert "Still del adulto" in pagina and "No es un diagnóstico" in pagina
    _, pagina, _ = cliente.get(destino)
    assert "Salidas finales" not in pagina

    # Al terminar, todo lleva al informe: no hay cartera ni constructor (ni «Resultados» ni «Propuesta»).
    cliente.post(f"{destino}/accion/aprobar_informe", {"comentario": "Informe aprobado"})
    esperar()
    _, pagina, _ = cliente.get(destino)
    assert f'href="{destino}/informe">Ver el informe' in pagina
    assert "propuesta final" not in pagina.casefold()
    assert f'href="{destino}/propuesta"' not in pagina and f'href="{destino}/resultados"' not in pagina
    for vista in ("propuesta", "resultados"):
        codigo, _, a_donde = cliente.get(f"{destino}/{vista}")
        assert codigo == 303 and a_donde == f"{destino}/informe"
