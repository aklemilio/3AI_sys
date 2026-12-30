"""Tarjetas de decisión (SPEC §9.3): una por cada puerta del dueño.

``tarjeta(run, estado)`` dice qué tarjeta toca y con qué datos; ``ACCIONES`` aplica
la respuesta del dueño con las funciones del motor (todas dejan registro con fecha
en ``decisiones.jsonl``). Cada tarjeta dice qué pasa si no respondes.
"""

from __future__ import annotations

import json
import re

from tresia.interfaz.vistas import ETIQUETAS, ORIGEN_CARTERA, explicaciones, md_a_html, nombre_participante
from tresia.motor import Ejecucion, anonimizacion, asistido, busqueda, derivacion, encuadre, exploracion, fase_b, pasos, preparacion, sintesis, supuestos
from tresia.motor.flujo import corregir_fusion
from tresia.motor.informe import aviso_respaldo, origen_version

MARCA_ANEXO = "# Anexo"   # título del anexo en el idioma del caso; el dueño puede cambiarlo

ACCION_CIERRE = [
    ("adoptar", "Adoptar esta versión", "Se cierra la fase B y se genera el informe."),
    ("ultima_pasada", "Pedir una última pasada", "El constructor aplica las condiciones de los evaluadores, "
     "los evaluadores juzgan la versión nueva y vuelves a decidir."),
    ("otro_ciclo", "Otro ciclo completo", "Empieza un ciclo nuevo con la rotación siguiente: otro constructor y otro atacante."),
]


EJE = {"effectiveness": "Eficacia frente al objetivo", "compliance": "Cumplimiento y coherencia",
       "addition": "Lo que le falta a la versión"}
SIRVE = {"yes": "sí", "partly": "en parte", "no": "no"}
GRAVEDAD_MIRADA = {"blocker": "bloqueo", "major": "importante", "minor": "menor"}


NOMBRE_CAMPO = {"objetivo": "Objetivo", "objeto_a_validar": "Objeto a validar", "restricciones": "Restricciones",
                "hechos_conocidos": "Hechos que ya sabes", "principios": "Tus principios",
                "prohibiciones": "Qué no se puede tocar, usar ni revelar",
                "cobertura_obligatoria": "Lo que tiene que cubrir", "destinatarios": "Para quién es",
                "caras": "Caras del problema", "foco_ataque": "Foco del ataque"}


def campos_enmendables(run: Ejecucion) -> list[dict]:
    """Los campos de la ficha que el dueño puede corregir en una puerta de la fase B, con su valor actual."""
    ficha = run.leer("ficha.json")
    salida = []
    for campo, (tipo, _) in fase_b.CAMPOS_ENMENDABLES.items():
        valor = encuadre.cobertura(ficha) if campo == "cobertura_obligatoria" else ficha.get(campo)
        texto = "\n".join(valor) if isinstance(valor, list) else str(valor or "")
        salida.append({"campo": campo, "nombre": NOMBRE_CAMPO[campo], "valor": texto, "lista": tipo is list})
    return salida


def _lineas(texto: str) -> list[str]:
    return [l.strip() for l in (texto or "").splitlines() if l.strip()]


# --- qué tarjeta toca ---------------------------------------------------------------------------
def tarjeta(run: Ejecucion, estado: dict | None) -> dict | None:
    if not estado or estado.get("espera") != "dueno":
        return None
    fase = run.fase_actual
    if fase == "ingesta":
        if estado.get("paso") == anonimizacion.PASO and (p := anonimizacion.propuesta(run)):
            veces = anonimizacion.apariciones(run)
            marcas = [{**m, "nombre_tipo": anonimizacion.TIPOS[m["tipo"]][0], "veces": veces.get(m["id"], 0)}
                      for m in p["marcas"]]
            return {"tipo": "anonimizacion", "marcas": marcas, "avisos": p.get("avisos", []),
                    "materiales": anonimizacion.vista_previa(run), "referencia_anio": p.get("referencia_anio"),
                    "tipos": {k: v[0] for k, v in anonimizacion.TIPOS.items() if k != "fecha"}}
        return {"tipo": "ingesta", "materiales": encuadre.materiales(run, True), "etiquetas": ETIQUETAS,
                "anonimizar": anonimizacion.activa(run)}
    if fase == "encuadre" and exploracion.es_exploracion(run):
        if not run.existe("ficha.json"):
            p = exploracion.propuesta(run)
            anterior = run.leer("encuadre/ficha_anterior.json") if run.existe("encuadre/ficha_anterior.json") else None
            de_idea = preparacion.valores_de_idea(run)
            valores = (exploracion.valores_de_propuesta(p) if p else
                       exploracion.valores_de_ficha(anterior) if anterior else de_idea)
            if p:                                      # lo que aprobó la persona manda: la propuesta solo rellena huecos
                valores = {**valores, **de_idea}
            # Una idea preparada sin expertos: se ofrece pedirlos, sin gastar la llamada por su cuenta.
            sin_panel = bool(de_idea) and not valores.get("panel")
            return {"tipo": "exploracion_ficha", "valores": valores, "propuesta": p, "sin_panel": sin_panel,
                    "de_idea": not anterior and bool(de_idea),
                    "rondas_defecto": exploracion.RONDAS_POR_DEFECTO, "max_rondas": exploracion.MAX_RONDAS,
                    "planteamiento": (run.leer(exploracion.PLANTEAMIENTO).get("texto", "")
                                      if run.existe(exploracion.PLANTEAMIENTO) else
                                      preparacion.PEDIR_PANEL if sin_panel and valores.get("ambito") == "general" else "")}
        f = run.leer("ficha.json")
        return {"tipo": "exploracion_confirmar", "ficha": f,
                "ambito": exploracion.AMBITOS[f.get("ambito", "medico")]}
    if fase == "investigacion" and (m := re.fullmatch(r"busquedas_(\d+)", estado.get("paso") or "")):
        r = busqueda.registro(run, int(m[1])) or {}
        return {"tipo": "busquedas", "ronda": int(m[1]), "propuestas": r.get("propuestas", []),
                "descartadas": r.get("descartadas_por_privacidad", 0), "maximo": busqueda.MAX_CONSULTAS}
    if fase == "encuadre":
        preguntas = [p for p in encuadre.preguntas() if p["clave"] != "materiales"]
        if not run.existe("ficha.json"):
            p = asistido.propuesta(run)
            de_idea = preparacion.valores_de_idea(run)      # aprobados por la persona: mandan sobre la propuesta
            etiquetas_ahora = {m["nombre"]: m["etiqueta"] for m in encuadre.materiales(run, True)}
            de_ingles = {"context": "contexto", "object": "objeto", "constraint": "restriccion", "evidence": "evidencia"}
            sugerencias = [{"nombre": s["name"], "etiqueta": de_ingles[s["label"]], "por_que": s.get("why", ""),
                            "ahora": etiquetas_ahora[s["name"]]}
                           for s in (p or {}).get("material_labels", [])
                           if s["name"] in etiquetas_ahora and etiquetas_ahora[s["name"]] == "contexto"
                           and de_ingles[s["label"]] == "restriccion"]   # solo esa: sacar límites del contexto
            return {"tipo": "encuadre", "preguntas": preguntas,
                    "valores": {**(asistido.valores_de_propuesta(p) if p else {}), **de_idea},
                    "de_idea": bool(de_idea),
                    "numeros": asistido.numeros_de_propuesta(p) if p else [],
                    "propuesta": p, "sugerencias": sugerencias, "etiquetas": ETIQUETAS,
                    "materiales": encuadre.materiales(run, True),
                    "planteamiento": (run.leer(asistido.PLANTEAMIENTO).get("texto", "")
                                      if run.existe(asistido.PLANTEAMIENTO) else "")}
        ficha = run.leer("ficha.json")
        valores = {k: ficha.get(k) for k in [p["clave"] for p in preguntas] + ["objetivo"] + list(CAMPOS_LISTA)
                   + ["objeto_a_validar", "criterios_criba", "cuotas_fase_a"]
                   if k not in ficha.get("valores_por_defecto", [])}
        valores["caras"] = "\n".join(ficha.get("caras", [])) if "caras" in valores else ""
        for k in CAMPOS_LISTA:
            valores[k] = "\n".join(valores.get(k) or [])
        valores["supuestos"] = supuestos.a_texto(ficha.get("supuestos"))
        valores["criterios_criba"] = "\n".join(f"{c}: {d}" for c, d in (valores.get("criterios_criba") or {}).items())
        if "etapas" not in ficha.get("valores_por_defecto", []):
            valores["etapas"] = "\n".join(ficha.get("etapas", []))
        valores |= {f"limite_{k}": v for k, v in (ficha.get("limites") or {}).items()}
        if "cartera_n" not in ficha.get("valores_por_defecto", []):
            valores["cartera_n"] = ficha.get("cartera_n")
        if anexo := (ficha.get("partes") or {}).get("anexo"):
            valores["titulo_anexo"] = (anexo[0] or "").lstrip("#").strip()
        return {"tipo": "ficha", "ficha": ficha, "preguntas": preguntas, "valores": valores,
                "por_defecto": set(ficha.get("valores_por_defecto", [])), "avisos": encuadre.avisos_de_ficha(ficha),
                "materiales": encuadre.materiales(run, True), "etiquetas": ETIQUETAS}
    if fase == "linea_base":
        return {"tipo": "linea_base"}
    if fase == "fusion":
        m = run.leer("metricas.json").get("fusion", {}) if run.existe("metricas.json") else {}
        return {"tipo": "fusion", "errores": m.get("errores", []), "detalle": estado.get("detalle", "")}
    if fase == "cartera":
        cartera = run.leer("cartera.json")
        nombres = {s["id"]: s["name"] for s in cartera["seleccion"]}
        def legibles(ids):
            return [nombres.get(i, i) for i in ids or []]
        cob = [{"item": c["item"], "por": legibles(c["por"]), "parcial": legibles(c.get("parcial")),
                "descartadas": legibles(c.get("descartadas")), "sin_comprobar": legibles(c.get("sin_comprobar"))}
               for c in cartera.get("cobertura", [])]
        # La «mejor de una etapa» puede ser desproporcionada: su viabilidad, junto al origen (§3).
        ranking = {f["id"]: f for f in run.leer("ranking.json")} if run.existe("ranking.json") else {}

        def viabilidad(i):
            med = ranking.get(i, {}).get("med", {})
            return next((v for k, v in med.items() if k.startswith(("feasib", "viabil", "factib"))), None)
        seleccion = [{**s, "viabilidad": viabilidad(s["id"])} for s in cartera["seleccion"]]
        nuevas = [{**o, "quien": nombre_participante(o.get("propuesta_por", ""))}
                  for o in cartera.get("nuevas_de_cribadores", [])]
        return {"tipo": "cartera", "seleccion": seleccion, "archivo": cartera["archivo"], "cobertura": cob,
                "nuevas": nuevas,
                "origen": ORIGEN_CARTERA, "explicaciones": explicaciones(run),
                "comprobada": pasos.comprobaciones_de_cobertura(run) is not None,
                "comprobaciones": pasos.detalle_de_cobertura(run)}
    if fase == "fase_b":
        b = fase_b.estado_b(run)
        carpeta = f"faseB/ciclo_{b['ciclo']}"
        if b["paso"] == "disposiciones":
            ataque = run.leer(f"{carpeta}/ataque.json") if run.existe(f"{carpeta}/ataque.json") else {"findings": []}
            nombres = {h["id"]: h for h in ataque.get("findings", []) + ataque.get("additions", [])}
            elementos = {e["id"]: {**e, "cara": m["cara"]} for m in fase_b.miradas(run, b["ciclo"]) for e in m["elementos"]}
            disp = run.leer(f"{carpeta}/disposiciones.json") if run.existe(f"{carpeta}/disposiciones.json") else {}

            def con_hallazgo(t):
                if t["finding"] in elementos:     # mirada experta: una lista por experto, después del atacante
                    e = elementos[t["finding"]]
                    return {**t, "eje": f"Mirada «{e['cara']}»", "mirada": True,
                            "hallazgo": {"name": e["name"], "severity": e["severity"],
                                         "gravedad": GRAVEDAD_MIRADA.get(e["gravedad"], e["gravedad"]),
                                         "fix": e["fix"], "pasaje": e["passage"], "localizado": e.get("localizado"),
                                         "votos": e["votos"], "motivo": e["motivo"]}}
                h = nombres.get(t["finding"], {})
                return {**t, "hallazgo": h,
                        "eje": EJE.get(h.get("axis") or ("addition" if h.get("kind") == "addition" else ""), "")}

            todas = [con_hallazgo(t) for t in run.leer(f"{carpeta}/tarjetas.json")["cards"]]
            tarjetas = [t for t in todas if t["finding"] not in disp]
            por_regla = [t for t in todas if disp.get(t["finding"], {}).get("origen") == "por_regla"]
            # Primero eficacia frente al objetivo, después cumplimiento (§1.4); luego cada mirada.
            orden = list(EJE.values()) + [""]
            tarjetas.sort(key=lambda t: (t.get("mirada", False), orden.index(t["eje"]) if t["eje"] in orden else 0))
            return {"tipo": "disposiciones", "ciclo": b["ciclo"], "tarjetas": tarjetas, "por_regla": por_regla,
                    "eficacia": ataque.get("effectiveness_review"), "enmendables": campos_enmendables(run),
                    "enmiendas": fase_b.enmiendas(run)}
        if b["paso"] == "adopcion":
            actual = fase_b.version_actual(run)
            notas_ruta = f"{carpeta}/notas_verificador_{actual['nombre']}.json"
            juicio = fase_b.veredictos(run, b["ciclo"])
            veredictos = [{"nombre": f"Evaluador {i}", "veredicto": v.get("verdict", ""),
                           "motivo": v.get("verdict_reason", ""), "problemas": v.get("new_problems", []),
                           "camino": v.get("path_to_ready", []),
                           "pendientes": [f for f in v.get("finding_status", []) if f.get("status") != "resolved"]}
                          for i, v in juicio["evaluadores"]]
            return {"tipo": "adopcion", "ciclo": b["ciclo"], "version": actual["nombre"],
                    "alertas": run.leer(notas_ruta).get("alertas", []) if run.existe(notas_ruta) else [],
                    "veredictos": veredictos, "veredictos_de": juicio["version"],
                    "veredictos_de_la_actual": juicio["de_la_actual"], "acciones": ACCION_CIERRE,
                    "supuestos": supuestos.valorar(run),
                    "preguntas": fase_b.preguntas_abiertas(run), "respaldo": aviso_respaldo(run),
                    "enmendables": campos_enmendables(run), "enmiendas": fase_b.enmiendas(run),
                    "origen": origen_version(actual), **coste_legible(derivacion.acumulado(run))}
    if fase == "informe":
        r = asistido.revision(run)
        if r:
            r = {**r, "faltan": sum(c["status"] != "covered" for c in r["contraste"])}
        return {"tipo": "informe", "html": md_a_html(run.leer("informe.md")) if run.existe("informe.md") else "",
                "revision": r, "general": exploracion.es_exploracion(run) and exploracion.es_general(exploracion.ficha(run)),
                "resumen": md_a_html(run.leer(sintesis.RESUMEN)) if run.existe(sintesis.RESUMEN) else ""}
    return {"tipo": "otra", "detalle": estado.get("detalle", "")}


def coste_legible(acum: dict) -> dict:
    t = acum["total"]
    return {"coste": f"{t['coste_usd']:.2f} USD" if t["coste_usd"] else "sin coste conocido",
            "tiempo": f"{t['segundos'] / 60:.1f} min", "llamadas": t["llamadas"],
            "con_anteriores": bool(acum["anteriores"].get("llamadas"))}


def salidas(run: Ejecucion) -> dict | None:
    """Las salidas finales (addendum §1.1): en el informe, antes o después de aprobarlo."""
    if run.fase_actual != "informe" or exploracion.es_exploracion(run):
        return None
    b = run.estado.get("fase_b", {})
    return {"cerrada": run.estado["fases"]["informe"] == "hecha", "hay_adoptada": bool(b.get("version_adoptada")),
            "adoptada": b.get("version_adoptada"), **coste_legible(derivacion.acumulado(run)),
            "reabribles": [(k, derivacion.NOMBRE_FASE[k]) for k in derivacion.REABRIBLES]}


# --- acciones del dueño ---------------------------------------------------------------------------
def nombre_de_material(texto: str, n: int) -> str:
    """Primer título o primera línea del texto (addendum §2: el nombre no puede quedar vacío)."""
    for linea in texto.splitlines():
        if limpia := re.sub(r"^[#>*\s-]+|[*_`]+", "", linea).strip():
            return limpia[:80]
    return f"Material {n}"


def _material(run, f):
    if any(d["tipo"] == "ingesta_cerrada" for d in run.decisiones("ingesta")):
        raise ValueError("La ingesta ya está cerrada: no se pueden añadir materiales.")
    nombre, texto = f.get("nombre", "").strip(), f.get("texto", "")
    if not texto.strip():
        raise ValueError("Pega el texto del material o cárgalo desde un archivo.")
    nombre = nombre or nombre_de_material(texto, len(encuadre.materiales(run, True)) + 1)
    encuadre.ingestar(run, nombre, f.get("etiqueta", ""), texto=texto, descripcion=f.get("descripcion", ""),
                      solo_fase_b=f.get("solo_fase_b") == "si")
    return f"Material «{nombre}» añadido."


def _cerrar_ingesta(run, f):
    encuadre.cerrar_ingesta(run)
    if anonimizacion.activa(run):
        return "Ingesta cerrada. Ahora se buscan los datos personales para que revises la anonimización."
    return "Ingesta cerrada."


def _anonimizacion_cambiar(run, f, listas):
    anonimizacion.cambiar(run, quitar=listas.get("quitar", []), restaurar=listas.get("restaurar", []),
                          anadir_texto=f.get("anadir_texto", ""), anadir_tipo=f.get("anadir_tipo", ""))
    return "Marcas actualizadas. Revisa el texto otra vez antes de aprobar."


def _anonimizacion_aprobar(run, f):
    if f.get("revisado") != "si":
        raise ValueError("Marca la casilla de que has revisado el texto anonimizado.")
    r = anonimizacion.aprobar(run)
    return f"Anonimización aprobada: {r['marcas']} datos, {r['sustituciones']} sustituciones. Desde ahora los modelos solo ven el texto anonimizado."


CAMPOS_LISTA = ("hechos_conocidos", "restricciones", "reglas_de_la_prueba", "principios")


def _criterios(texto: str) -> dict:
    """«nombre: definición», uno por línea. El nombre es la clave que usan los cribadores."""
    salida = {}
    for linea in _lineas(texto):
        nombre, _, definicion = linea.partition(":")
        clave = re.sub(r"\W+", "_", nombre.strip().lower()).strip("_")
        if not clave or not definicion.strip():
            raise ValueError(f"Criterio de criba sin definición: «{linea}». Escribe «nombre: definición».")
        salida[clave] = definicion.strip()
    if salida and len(salida) < 2:
        raise ValueError("Hacen falta al menos dos criterios de criba.")
    return salida


def _cuotas(f) -> dict | None:
    campos = {k: f.get(k, "").strip() for k in ("cuota_min", "cuota_max", "cuota_sin_ia")}
    if not any(campos.values()) and not f.get("cuota_marcada"):
        return None
    defecto = encuadre.CONFIGURACION_POR_DEFECTO["cuotas_fase_a"]
    try:
        cuotas = {"opciones_min": int(campos["cuota_min"] or defecto["opciones_min"]),
                  "opciones_max": int(campos["cuota_max"] or defecto["opciones_max"]),
                  "min_sin_ia": (float(campos["cuota_sin_ia"].rstrip("%")) / 100 if campos["cuota_sin_ia"]
                                 else defecto["min_sin_ia"]),
                  "una_por_etapa": f.get("cuota_una_por_etapa") == "si"}
    except ValueError as e:
        raise ValueError("Las cuotas de la fase A tienen que ser números.") from e
    if not 0 < cuotas["opciones_min"] <= cuotas["opciones_max"] or not 0 <= cuotas["min_sin_ia"] <= 1:
        raise ValueError("Cuotas de la fase A incoherentes: mínimo ≤ máximo y porcentaje entre 0 y 100.")
    return cuotas


def _encuadre(run, f):
    respuestas = {p["clave"]: f.get(p["clave"], "").strip() for p in encuadre.preguntas() if p["clave"] != "materiales"}
    respuestas["caras"] = _lineas(f.get("caras", ""))
    respuestas["objetivo"] = f.get("objetivo", "").strip()
    config = {"objeto_a_validar": f.get("objeto_a_validar", "").strip()}
    for k in CAMPOS_LISTA:
        if lineas := _lineas(f.get(k, "")):
            config[k] = lineas
    if lista := supuestos.de_texto(f.get("supuestos", "")):
        config["supuestos"] = lista
    if criterios := _criterios(f.get("criterios_criba", "")):
        config["criterios_criba"] = criterios
    if (cuotas := _cuotas(f)) is not None:
        config["cuotas_fase_a"] = cuotas
    if etapas := _lineas(f.get("etapas", "")):
        config["etapas"] = etapas
    limites = {k: int(f[k]) for k in ("limite_cuerpo", "limite_anexo") if f.get(k, "").strip().isdigit()}
    if limites:
        config["limites"] = {k.removeprefix("limite_"): v for k, v in limites.items()}
        # Sin marcas el verificador no sabe qué contar. El anexo empieza en el título «Annex».
        titulo = f.get("titulo_anexo", "").strip().lstrip("#").strip()
        marca = f"# {titulo}" if titulo else MARCA_ANEXO
        config["partes"] = ({"cuerpo": [None, marca], "anexo": [marca, None]}
                            if "limite_anexo" in limites else {"cuerpo": [None, None]})
    if f.get("cartera_n", "").strip().isdigit():
        config["cartera_n"] = int(f["cartera_n"])
    ficha = encuadre.responder_encuadre(run, respuestas, config)
    if asistido.propuesta(run):
        ficha["partio_de_propuesta_del_verificador"] = True
        run.escribir("ficha.json", ficha)
    return "Ficha creada. Revísala y confírmala."


def _pedir_propuesta(run, f):
    asistido.pedir_propuesta(run, f.get("planteamiento", ""))
    return "Propuesta pedida al verificador. El formulario se rellenará con ella."


def _reetiquetar(run, f):
    m = encuadre.reetiquetar(run, f.get("nombre", ""), f.get("etiqueta", ""))
    return f"«{m['nombre']}» ahora es {ETIQUETAS[m['etiqueta']].lower()}."


def _editar_material(run, f):
    m = encuadre.editar_material(run, f.get("nombre", ""), f.get("nuevo_nombre", ""), f.get("etiqueta", ""))
    return f"Material «{m['nombre']}»: {ETIQUETAS[m['etiqueta']].lower()}. El cambio queda registrado."


def _confirmar_ficha(run, f):
    if not run.existe("ficha.json"):
        raise ValueError("Todavía no hay ficha.")
    run.aprobar(f.get("comentario", "").strip() or "Ficha confirmada")
    return "Ficha confirmada."


def _explorar_propuesta(run, f):
    exploracion.pedir_propuesta(run, f.get("planteamiento", ""))
    return "Propuesta pedida: un investigador lee los materiales y propone la ficha y el panel."


def _explorar_ficha(run, f):
    exploracion.crear_ficha(run, {k: f.get(k, "") for k in ("ambito", "pregunta", "hechos", "descartado", "probado",
                                                             "consultados", "restricciones", "apuestas", "abierto", "supuestos", "panel", "rondas")})
    return "Ficha creada. Revísala y confírmala."


def _busquedas_aprobar(run, f, listas):
    n = int(f.get("ronda") or 0)
    nuevas = [x.strip() for x in f.get("nuevas", "").splitlines() if x.strip()]
    r = busqueda.aprobar(run, n, listas.get("elegidas", []), nuevas)
    if not r["aprobadas"]:
        return "Sin búsquedas del motor en esta ronda: la investigación sigue solo con la búsqueda de cada modelo."
    return f"{len(r['aprobadas'])} búsquedas aprobadas. El motor las lanza ahora y la ronda siguiente recibe los resultados."


def _explorar_cambiar(run, f):
    exploracion.cambiar_ficha(run)
    return "Puedes cambiar la ficha."


def _linea_base(run, f):
    encuadre.registrar_linea_base(run, _lineas(f.get("opciones", "")))
    return "Línea base guardada."


def _corregir_fusion(run, f):
    try:
        grupos = json.loads(f.get("grupos", ""))
    except json.JSONDecodeError as e:
        raise ValueError(f"El JSON de los grupos no es válido: {e}") from e
    informe = corregir_fusion(run, grupos)
    if not informe["valido"]:
        raise ValueError("La agrupación sigue sin ser válida: " + " ".join(informe["errores"]))
    return "Agrupación corregida y comprobada."


def _repetir_fusion(run, f):
    with run.cerrojo:
        run.estado["pendientes"].pop("fusion", None)
        run.guardar()
    run.registrar_decision("fusion", "repetir_fusion", {})
    return "Se vuelve a pedir la fusión al verificador."


def _cartera_cambiar(run, f, listas):
    anadir, quitar = listas.get("anadir", []), listas.get("quitar", [])
    if not anadir and not quitar:
        raise ValueError("Marca alguna opción para añadir o quitar.")
    pasos.decidir_cartera(run, anadir=anadir, quitar=quitar, motivo=f.get("motivo", "").strip())
    return "Cartera actualizada con tu decisión."


def _cartera_aprobar(run, f):
    run.aprobar(f.get("comentario", "").strip() or "Cartera confirmada")
    return "Cartera aprobada."


def _disposiciones(run, f):
    elegidas = {k.removeprefix("d_"): v for k, v in f.items() if k.startswith("d_") and v}
    decisiones = {h: {"opcion": o, "nota": f.get(f"n_{h}", "").strip()} for h, o in elegidas.items()}
    fase_b.decidir_tarjetas(run, decisiones, usar_por_defecto=True)
    return f"Decididas {len(decisiones)} tarjetas; el resto toma su valor por defecto."


def _cierre(run, f):
    fase_b.decidir_cierre_ciclo(run, f.get("accion", ""), f.get("motivo", "").strip())
    return "Decisión del ciclo registrada."


def _enmendar_ficha(run, f):
    campo = f.get("campo", "")
    fase_b.enmendar_ficha(run, campo, f.get("valor", ""), f.get("motivo", ""))
    return (f"Ficha corregida: «{NOMBRE_CAMPO.get(campo, campo)}». Queda como enmienda tuya con fecha y la "
            "reciben todos los papeles desde ahora.")


def _aprobar_informe(run, f):
    run.aprobar(f.get("comentario", "").strip() or "Informe aprobado")
    return "Informe aprobado."


def _pedir_propuestas(run, f):
    sintesis.pedir(run, f.get("ideas", ""))
    return "Tres modelos preparan propuestas finales y otro las reúne en el resumen. El informe completo no cambia."


ACCIONES = {
    "material": _material, "cerrar_ingesta": _cerrar_ingesta, "encuadre": _encuadre,
    "confirmar_ficha": _confirmar_ficha, "pedir_propuesta": _pedir_propuesta, "reetiquetar": _reetiquetar, "editar_material": _editar_material,
    "linea_base": _linea_base, "corregir_fusion": _corregir_fusion,
    "repetir_fusion": _repetir_fusion, "cartera_cambiar": _cartera_cambiar, "cartera_aprobar": _cartera_aprobar,
    "disposiciones": _disposiciones, "cierre": _cierre, "aprobar_informe": _aprobar_informe,
    "enmendar_ficha": _enmendar_ficha,
    "anonimizacion_cambiar": _anonimizacion_cambiar, "anonimizacion_aprobar": _anonimizacion_aprobar,
    "explorar_propuesta": _explorar_propuesta, "explorar_ficha": _explorar_ficha, "explorar_cambiar": _explorar_cambiar,
    "busquedas_aprobar": _busquedas_aprobar, "pedir_propuestas": _pedir_propuestas,
}
CON_LISTAS = {"cartera_cambiar", "anonimizacion_cambiar", "busquedas_aprobar"}
# En qué fase vale cada acción: una pestaña vieja no puede decidir otra puerta.
FASE_DE_ACCION = {
    "material": "ingesta", "cerrar_ingesta": "ingesta", "anonimizacion_cambiar": "ingesta",
    "anonimizacion_aprobar": "ingesta", "explorar_propuesta": "encuadre", "explorar_ficha": "encuadre",
    "explorar_cambiar": "encuadre", "encuadre": "encuadre", "confirmar_ficha": "encuadre",
    "pedir_propuesta": "encuadre", "reetiquetar": "encuadre", "editar_material": "encuadre",
    "linea_base": "linea_base", "corregir_fusion": "fusion", "repetir_fusion": "fusion",
    "cartera_cambiar": "cartera", "cartera_aprobar": "cartera", "disposiciones": "fase_b", "cierre": "fase_b",
    "enmendar_ficha": "fase_b",
    "aprobar_informe": "informe", "pedir_propuestas": "informe", "busquedas_aprobar": "investigacion",
}
