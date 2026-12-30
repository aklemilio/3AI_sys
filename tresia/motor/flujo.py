"""Avance de una ejecución completa (SPEC §4). Un solo punto de entrada:

    estado = avanzar(run, recursos)

Avanza todo lo que pueda sin el dueño y se detiene en tres casos:
- ``espera == "dueno"``: una puerta ⛔ o un dato que solo puede dar el dueño;
- ``espera == "respuestas"``: fichas sin respuesta (modo manual o modelo caído);
- ``terminada``: informe aprobado.
La interfaz (hito 4) solo tiene que mostrar este estado y llamar a las funciones
de decisión del dueño.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from tresia.motor import (anonimizacion, asistido, busqueda, comparar, encuadre, exploracion, fase_a, fase_b, fuentes_web, lectura, manual,
                          pasos, sintesis)
from tresia.motor.ejecucion import HECHA, Ejecucion
from tresia.motor.informe import generar_informe


@dataclass
class Estado:
    fase: str
    paso: str = ""
    espera: str | None = None        # "dueno" | "respuestas" | None
    detalle: str = ""
    terminada: bool = False
    pendientes: list[str] = field(default_factory=list)


def _aprobada(run: Ejecucion, fase: str) -> bool:
    return any(d["tipo"] == "aprobacion" for d in run.decisiones(fase))


def _paso_con_modelo(run: Ejecucion, paso: str, preparar, recursos) -> Estado | None:
    """Prepara, envía y comprueba un paso con modelo. ``None`` = completo."""
    from tresia.motor.llamadas import ejecutar_paso
    if not manual.paso_preparado(run, paso):
        preparar(run)
    if recursos is not None and not manual.paso_completo(run, paso):
        ejecutar_paso(run, paso, recursos)
    if manual.paso_completo(run, paso):
        return None
    faltan = manual.ranuras_sin_respuesta(run, paso)
    return Estado(run.fase_actual, paso, "respuestas", "Faltan respuestas de los modelos o pegadas a mano.", pendientes=faltan)


def _fuentes_citadas(run: Ejecucion, vuelta: int, recursos) -> Estado | None:
    """Abre las direcciones nuevas y compara cada dato con el texto. ``None`` = hecho."""
    union = run.leer(exploracion.UNION)
    usos = comparar.usos(union)
    referencias = [{**r, "usos": usos[r["clave"]]} for r in union["referencias"] if r["clave"] in usos]
    # Las que ningún hallazgo usa se abren igual (el informe no las cita), pero no gastan comparación.
    return _comparar_fuentes(run, f"comparar_fuentes_{vuelta}", union["referencias"], referencias, recursos)


def _comparar_fuentes(run: Ejecucion, paso: str, abrir: list[dict], referencias: list[dict], recursos) -> Estado | None:
    """El motor abre las direcciones, el verificador compara cada dato y otra IA revisa las que falten o parezcan fallar."""
    if not fuentes_web.permitido(run):
        return None
    if not comparar.cerrado(run, paso):
        fuentes_web.comprobar(run, abrir)
        if comparar.preparar(run, paso, referencias, comparar.TOPE if recursos is not None else comparar.TOPE_MANUAL) and (
                e := _paso_con_modelo(run, paso, lambda r: None, recursos)):
            e.detalle = "Comparar los datos con sus fuentes: " + e.detalle
            return e
        comparar.cerrar(run, paso)
    lectura.leer(run, paso.replace("comparar_", "leer_"), referencias, recursos)      # después: necesita saber cuáles fallan
    return None


def avanzar(run: Ejecucion, recursos=None) -> Estado:
    while True:
        fase = run.fase_actual
        if fase == "ingesta":
            # Solo el cierre explícito: cambiar el modo o la marca «solo local» no cierra la ingesta.
            if not any(d["tipo"] == "ingesta_cerrada" for d in run.decisiones("ingesta")):
                return Estado(fase, espera="dueno", detalle="Añade los materiales con su etiqueta y cierra la ingesta.")
            if anonimizacion.activa(run) and not anonimizacion.aprobada(run):
                # Nada sale hacia ningún modelo sin la revisión del dueño (PROPUESTA-H14 §3).
                if not anonimizacion.propuesta(run):
                    anonimizacion.proponer(run, recursos)
                return Estado(fase, paso=anonimizacion.PASO, espera="dueno",
                              detalle="Revisa la anonimización: quita o añade marcas y apruébala.")
            run.avanzar()

        elif fase == "encuadre" and exploracion.es_exploracion(run):
            if not run.existe("ficha.json"):
                if exploracion.propuesta_pedida(run) and not exploracion.propuesta(run):
                    if (e := _paso_con_modelo(run, exploracion.PASO_PANEL, exploracion.preparar_propuesta, recursos)):
                        return e
                if exploracion.propuesta(run):
                    return Estado(fase, espera="dueno", detalle="Revisa la ficha que propone el investigador, "
                                  "corrígela y créala.")
                return Estado(fase, espera="dueno", detalle="Escribe la pregunta, los hechos y el panel de "
                              "especialidades, o pide una propuesta.")
            if not _aprobada(run, fase):
                run.pedir_aprobacion()
                return Estado(fase, espera="dueno", detalle="Confirma la ficha del caso.")
            run.avanzar()

        elif fase == "investigacion":
            f = exploracion.ficha(run)
            for n in range(1, f["rondas"] + 1):
                if (e := _paso_con_modelo(run, exploracion.paso_ronda(n),
                                          lambda r, n=n: exploracion.preparar_ronda(r, n), recursos)):
                    e.detalle = f"Ronda {n} de {f['rondas']}: " + e.detalle
                    return e
                if n < f["rondas"] and not exploracion.es_general(f):
                    # Búsquedas del motor entre rondas: el dueño ve la lista antes de que salga nada.
                    r_ = busqueda.registro(run, n) or busqueda.proponer(run, n)
                    if r_["aprobadas"] is None:
                        if not r_["propuestas"]:
                            busqueda.aprobar(run, n, [])
                        else:
                            return Estado(fase, paso=busqueda.paso_busquedas(n), espera="dueno",
                                          detalle=f"Ronda {n} de {f['rondas']} hecha. Revisa las búsquedas que el motor "
                                                  "lanzará en PubMed, Europe PMC y ClinicalTrials.gov y apruébalas.")
                    if not busqueda.lanzadas(run, n):
                        busqueda.lanzar(run, n)
            # Las fuentes citadas se abren y se comparan antes del panel, para que sepa cuáles fallan.
            exploracion.unir(run)
            if (e := _fuentes_citadas(run, 1, recursos)):
                return e
            if (e := _paso_con_modelo(run, exploracion.PASO_REVISION, exploracion.preparar_revision_panel, recursos)):
                e.detalle = "Revisión del panel de especialistas: " + e.detalle
                return e
            exploracion.unir(run)       # con lo que añadió el panel
            if (e := _paso_con_modelo(run, exploracion.PASO_AGRUPAR, exploracion.preparar_agrupacion, recursos)):
                e.detalle = "Agrupar lo que es lo mismo: " + e.detalle
                return e
            if not run.existe(exploracion.AGRUPACION):
                exploracion.cerrar_agrupacion(run)
            if (e := _fuentes_citadas(run, 2, recursos)):       # las que añadió el panel
                return e
            # La revisión crítica lee el borrador ya agrupado, con el panel.
            if (e := _paso_con_modelo(run, exploracion.PASO_ATAQUE, exploracion.preparar_ataque, recursos)):
                e.detalle = "Revisión crítica del borrador: " + e.detalle
                return e
            if not run.existe(busqueda.REFERENCIAS):
                busqueda.comprobar_existencia(run, run.leer(exploracion.UNION))
            if not busqueda.comprobacion_cerrada(run):
                if busqueda.hay_que_comparar(run) and (
                        e := _paso_con_modelo(run, busqueda.PASO_FUENTES, busqueda.preparar_comprobacion, recursos)):
                    e.detalle = "Comprobar las fuentes: " + e.detalle
                    return e
                busqueda.cerrar_comprobacion(run)
            run.avanzar()

        elif fase == "encuadre":
            if not run.existe("ficha.json"):
                if asistido.propuesta_pedida(run) and not asistido.propuesta(run):
                    if (e := _paso_con_modelo(run, asistido.PASO_ENCUADRE, asistido.preparar_propuesta, recursos)):
                        return e
                if asistido.propuesta(run):
                    return Estado(fase, espera="dueno", detalle="Revisa la ficha que propone el verificador, "
                                  "corrígela y créala.")
                return Estado(fase, espera="dueno", detalle="Responde a las preguntas del encuadre o pide una "
                              "propuesta al verificador.")
            if not _aprobada(run, fase):
                run.pedir_aprobacion()
                return Estado(fase, espera="dueno", detalle="Confirma la ficha del caso.")
            run.avanzar()

        elif fase == "linea_base":
            if run.estado.get("idea") and not run.existe("linea_base.json"):
                run.escribir("linea_base.json", {"origen": "idea", "opciones": []})     # partiendo de una idea no se pide
            if not run.existe("linea_base.json"):
                return Estado(fase, espera="dueno", detalle="Escribe la lista de opciones obvias (línea base).")
            run.avanzar()

        elif fase == "fase_a":
            if (e := _paso_con_modelo(run, fase_a.PASO_FASE_A, fase_a.preparar_fase_a, recursos)):
                return e
            run.avanzar()

        elif fase == "verificacion_a":
            fase_a.verificar_fase_a(run)
            run.avanzar()

        elif fase == "fusion":
            if (e := _paso_con_modelo(run, fase_a.PASO_FUSION, fase_a.preparar_fusion, recursos)):
                return e
            informe = fase_a.cerrar_fusion(run)
            if not informe["valido"]:
                run.pedir_aprobacion()
                return Estado(fase, espera="dueno",
                              detalle="La agrupación no es válida: " + " ".join(informe["errores"])
                              + " Corrígela (corregir_fusion) o vuelve a pedirla.")
            run.avanzar()

        elif fase == "criba":
            if (e := _paso_con_modelo(run, "criba", pasos.preparar_criba, recursos)):
                return e
            run.avanzar()

        elif fase == "agregacion":
            pasos.agregar_criba(run)
            run.avanzar()

        elif fase == "cartera":
            if not run.existe("cartera.json"):
                # El verificador confirma las etiquetas de «tiene que cubrir» antes de la regla (§1.6).
                if pasos.etiquetas_por_comprobar(run):
                    if (e := _paso_con_modelo(run, pasos.PASO_COBERTURA, pasos.preparar_cobertura, recursos)):
                        return e
                pasos.proponer_cartera(run)
            if not _aprobada(run, fase):
                run.pedir_aprobacion()
                return Estado(fase, espera="dueno", detalle="Revisa la cartera: añade o quita opciones y apruébala.")
            run.avanzar()

        elif fase == "fase_b":
            eb = fase_b.avanzar_fase_b(run, recursos)
            if eb.espera:
                pend = manual.ranuras_sin_respuesta(run, fase_b.nombre_paso(eb.ciclo, eb.paso))
                return Estado(fase, f"ciclo {eb.ciclo}: {eb.paso}", eb.espera, eb.detalle, pendientes=pend)
            run.avanzar()

        elif fase == "informe" and exploracion.es_exploracion(run):
            if not run.existe("informe.md"):
                exploracion.generar_informe(run)
            if run.estado["fases"]["informe"] == HECHA:
                return Estado(fase, terminada=True, detalle="Ejecución terminada. Nada se envía ni se publica sin aprobación.")
            if exploracion.es_general(exploracion.ficha(run)) and not run.existe(sintesis.RESUMEN) and not _aprobada(run, fase):
                # Propuestas finales y resumen: van delante del informe, que no cambia.
                n = sintesis.pedidos(run)["vuelta"]
                if (e := _paso_con_modelo(run, sintesis.paso_propuestas(n), sintesis.preparar_propuestas, recursos)):
                    e.detalle = "Propuestas finales: " + e.detalle
                    return e
                # Las fuentes de las propuestas se comprueban antes del resumen, que dice en cuáles no te puedes apoyar.
                suyas = sintesis.fuentes_de_propuestas(run, n)
                if (e := _comparar_fuentes(run, f"comparar_fuentes_propuestas_{n}", suyas, suyas, recursos)):
                    return e
                if (e := _paso_con_modelo(run, sintesis.paso_sintesis(n), sintesis.preparar_sintesis, recursos)):
                    e.detalle = "Resumen: " + e.detalle
                    return e
                sintesis.generar_resumen(run)
                fuentes_web.terminar(run)
            if not _aprobada(run, fase):
                run.pedir_aprobacion()
                return Estado(fase, espera="dueno", detalle="Revisa el informe y apruébalo.")
            run.avanzar()
            run.estado["fases"]["informe"] = HECHA

        elif fase == "informe":
            if asistido.revision_pendiente(run) and run.estado["fases"]["informe"] != HECHA:
                if (e := _paso_con_modelo(run, asistido.PASO_REVISION, asistido.preparar_revision, recursos)):
                    return e
                asistido.cerrar_revision(run)
                generar_informe(run)          # el informe incluye la revisión
            if not run.existe("informe.md"):
                generar_informe(run)
            if run.estado["fases"]["informe"] == HECHA:
                return Estado(fase, terminada=True, detalle="Ejecución terminada. Nada se envía ni se publica sin aprobación.")
            if not _aprobada(run, fase):
                run.pedir_aprobacion()
                return Estado(fase, espera="dueno", detalle="Revisa el informe y apruébalo.")
            run.avanzar()
            run.estado["fases"]["informe"] = HECHA
            run.guardar()
        else:
            raise RuntimeError(f"Fase desconocida: {fase}")


def corregir_fusion(run: Ejecucion, grupos) -> dict:
    """El dueño corrige la agrupación (o pega otra); se vuelve a comprobar."""
    run.escribir("fusion_verificador.json", grupos)
    run.registrar_decision("fusion", "correccion_grupos", {"grupos": len(grupos.get("groups", grupos))})
    return fase_a.cerrar_fusion(run)
