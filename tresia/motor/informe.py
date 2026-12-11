"""Informe final en español (SPEC §4.11 y §10): qué se hizo, qué decidió el dueño,
métricas por fase y cómo se verificó. Determinista: solo lee la carpeta de la ejecución."""

from __future__ import annotations

import re

from tresia.calculo.recuento import METODO
from tresia.motor import consumo
from tresia.motor.ejecucion import FASES, Ejecucion


def _tabla(filas: list[list], cabecera: list[str]) -> str:
    lineas = ["| " + " | ".join(cabecera) + " |", "|" + "---|" * len(cabecera)]
    lineas += ["| " + " | ".join(str(c) for c in f) + " |" for f in filas]
    return "\n".join(lineas)


def _origen_legible(origen: str) -> str:
    """«faseA:E2» → «Explorador 2 (fase A)»; «ataque_ciclo_1» → «Atacante (ciclo 1)»…"""
    if m := re.fullmatch(r"faseA:E(\d)", origen):
        return f"Explorador {m[1]} (fase A)"
    if m := re.fullmatch(r"ataque_ciclo_(\d+)", origen):
        return f"Atacante (ciclo {m[1]})"
    if origen.startswith("afirmaciones:"):
        return f"afirmaciones de la versión {origen.split(':', 1)[1]}"
    if origen.endswith(":anterior"):
        return f"versión anterior a {origen.split(':', 1)[0]}"
    return f"versión {origen}"


PASO_VERSION = {"constructor": "construcción", "correccion": "corrección", "ultima_pasada": "última pasada"}


def origen_version(v: dict) -> str:
    """De dónde salió cada versión (addendum §2): llamada al modelo, reintento o modo manual."""
    o = v.get("origen") or {}
    if not o:
        return "origen no registrado"
    if o.get("via") == "manual":
        return "pegada a mano en modo manual"
    return "entregada por el modelo" + (" tras un reintento" if o.get("intentos", 1) > 1 else "")


def aviso_respaldo(run: Ejecucion) -> str | None:
    """Aviso destacado si alguna tarea del verificador la hizo el modelo de respaldo."""
    from tresia.interfaz.vistas import nombre_ranura
    from tresia.motor.llamadas import usos_del_respaldo
    usos = usos_del_respaldo(run)
    if not usos:
        return None
    tareas = ", ".join(dict.fromkeys(nombre_ranura(p, r) for p, r in usos))
    return (f"el verificador del servidor no hizo {len(usos)} tareas y las hizo el modelo de respaldo, fuera de la "
            f"rotación: {tareas}. Revisa los avisos del proceso para saber por qué.")


def _resumen_afirmaciones(datos: dict | None) -> str:
    claims = (datos or {}).get("claims", [])
    if not claims:
        return "sin afirmaciones extraídas"
    sin_respaldo = sum(c.get("strength") == "unsupported" for c in claims)
    localizadas = sum((c.get("engine_quote") or {}).get("located", False) for c in claims)
    return f"{len(claims)} ({localizadas} con cita localizada; {sin_respaldo} sin respaldo)"


def _usd(v: float) -> str:
    return f"{v:.2f} USD" if v else "—"


def comparacion_con_anterior(run: Ejecucion) -> list[str]:
    """Si la ejecución deriva de otra: versión nueva frente a la anterior (cuerpo,
    afirmaciones, preguntas abiertas y coste). Addendum §1.1."""
    from tresia.calculo.versiones import comparar
    from tresia.motor.derivacion import acumulado
    from tresia.motor.fase_b import preguntas_abiertas
    deriva = run.estado.get("deriva_de") or {}
    anterior = deriva.get("anterior")
    b = run.estado.get("fase_b", {})
    nueva = next((v for v in b.get("versiones", []) if v["nombre"] == b.get("version_adoptada")), None)
    if not deriva:
        return []
    partes = ["## Comparación con la ejecución anterior", "",
              f"Esta ejecución deriva de «{deriva['nombre']}» ({deriva['salida'].replace('_', ' ')}, desde "
              f"{dict((k, n) for k, n, _ in FASES).get(deriva['desde'], deriva['desde']).lower()}). "
              f"Motivo del dueño: {deriva['motivo']}", ""]
    if not anterior or not nueva or not run.existe(anterior["ruta"]):
        return partes + ["No hay dos versiones adoptadas que comparar todavía.", ""]
    ficha = run.leer("ficha.json") if run.existe("ficha.json") else {}
    partes_doc = {k: tuple(v) for k, v in (ficha.get("partes") or {}).items()} or None
    c = comparar(run.leer(anterior["ruta"]), run.leer(nueva["ruta"]), partes=partes_doc, limites=ficha.get("limites"))
    claims_nueva = f"faseB/ciclo_{nueva['ciclo']}/verificador_claims_{nueva['nombre']}.json"
    antes_p = [p for p in (run.leer("anterior/preguntas.json") if run.existe("anterior/preguntas.json") else [])
               if not p.get("resuelta_en")]
    ahora_p = preguntas_abiertas(run)
    textos_antes = {p["texto"] for p in antes_p}
    textos_ahora = {p["texto"] for p in ahora_p}
    acum = acumulado(run)
    filas = [
        ["Versión", anterior["version"], nueva["nombre"]],
        [f"Palabras ({c.medida_recorte})", c.palabras_anteriores, c.palabras_nuevas],
        ["Afirmaciones", _resumen_afirmaciones(run.leer("anterior/afirmaciones.json")
                                               if run.existe("anterior/afirmaciones.json") else None),
         _resumen_afirmaciones(run.leer(claims_nueva) if run.existe(claims_nueva) else None)],
        ["Preguntas abiertas", len(antes_p), len(ahora_p)],
        ["Coste conocido", _usd(acum["anteriores"].get("coste_usd", 0)), _usd(acum["esta"]["coste_usd"])],
        ["Tiempo de llamadas", f"{acum['anteriores'].get('segundos', 0) / 60:.1f} min", f"{acum['esta']['segundos'] / 60:.1f} min"],
    ]
    partes += [_tabla(filas, ["", "Anterior", "Nueva"]), ""]
    cambios = []
    if c.secciones_nuevas:
        cambios.append("Secciones nuevas: " + ", ".join(f"«{s}»" for s in c.secciones_nuevas) + ".")
    if c.secciones_perdidas:
        cambios.append("Secciones que ya no están: " + ", ".join(f"«{s}»" for s in c.secciones_perdidas) + ".")
    if nuevas := sorted(textos_ahora - textos_antes):
        cambios.append("Preguntas nuevas: " + " · ".join(nuevas))
    if cerradas := sorted(textos_antes - textos_ahora):
        cambios.append("Preguntas que ya no están abiertas: " + " · ".join(cerradas))
    partes += [f"- {x}" for x in cambios] or ["- Sin cambios de secciones ni de preguntas."]
    partes += ["", f"Coste conocido acumulado del caso: {_usd(acum['total']['coste_usd'])}; "
               f"{acum['total']['llamadas']} llamadas; {acum['total']['segundos'] / 60:.1f} min de llamadas.", ""]
    return partes


NOMBRE_FASE = {k: n for k, n, _ in FASES}
ORIGEN_LEGIBLE = {"corte": "por regla", "empate": "por empate en el corte", "etapa": "por etapa que faltaba",
                  "cobertura": "por algo que la ficha pide cubrir", "combinacion": "combinaciones",
                  "dueno": "por decisión del dueño"}
TIPO_DECISION = {"anadir": "añadió a la cartera", "quitar": "quitó de la cartera", "cierre_ciclo": "cierre de ciclo",
                 "adopcion": "adopción", "derivacion": "nueva ejecución derivada", "linea_base": "línea base"}


def _nombres_de_opciones(run: Ejecucion) -> dict[str, str]:
    nombres = {}
    for archivo in ("ranking.json",):
        if run.existe(archivo):
            nombres |= {f["id"]: f["name"] for f in run.leer(archivo)}
    if run.existe("cartera.json"):
        c = run.leer("cartera.json")
        nombres |= {s["id"]: s["name"] for s in c["seleccion"] + c["archivo"]}
    return nombres


def _nombre_hallazgo(run: Ejecucion, d: dict) -> str:
    ruta = f"faseB/ciclo_{d['ciclo']}/ataque.json"
    if run.existe(ruta):
        for h in run.leer(ruta).get("findings", []):
            if h.get("id") == d["hallazgo"]:
                return f"«{h.get('name') or d['hallazgo']}»"
    return d["hallazgo"]


def _decision_legible(run: Ejecucion, d: dict) -> str:
    """Sin códigos sueltos (addendum §2): las opciones por su nombre y los campos en frase."""
    nombres = _nombres_de_opciones(run)
    resto = {k: v for k, v in d.items() if k not in ("fecha", "fase", "tipo", "origen")}
    partes = [TIPO_DECISION.get(d["tipo"], d["tipo"].replace("_", " "))]
    if ids := resto.pop("ids", None):
        partes.append(", ".join(f"«{nombres.get(i, i)}»" for i in ids))
    if motivo := resto.pop("motivo", None):
        partes.append(f"motivo: {motivo}")
    partes += [f"{k.replace('_', ' ')}: {v}" for k, v in resto.items() if v not in (None, "", [], {})]
    return "; ".join(partes)


def revision_asistida(run: Ejecucion) -> list[str]:
    """Contraste con la ficha, alerta de proporcionalidad y versión llana (addendum §1.3)."""
    from tresia.motor.asistido import CLASE_LEGIBLE, ESTADO_LEGIBLE, revision
    r = revision(run)
    if not r:
        return []
    partes = ["## Revisión asistida", "",
              f"El verificador contrastó la versión {r['version']} con la ficha. El motor comprueba que cada cita "
              "esté literalmente en el texto.", ""]
    prop = r.get("proporcionalidad") or {}
    if prop.get("oversized"):
        partes += [f"> **Alerta de proporcionalidad:** {prop.get('why', '')}"
                   + (f" Propuesta: {prop['suggestion']}" if prop.get("suggestion") else ""), ""]
    elif prop.get("why"):
        partes += [f"Proporcionalidad: sin alerta. {prop['why']}", ""]
    filas = [[CLASE_LEGIBLE[c["kind"]], c["item"], ESTADO_LEGIBLE.get(c["status"], c["status"]),
              (f"«{c['quote']}»" + ("" if c["located"] else " **(no está en el texto)**")) if c.get("quote") else "—"]
             for c in r["contraste"]]
    if filas:
        partes += [_tabla([[str(x).replace("|", "/").replace("\n", " ") for x in f] for f in filas],
                          ["Tipo", "Punto de la ficha", "Estado", "Cita"]), ""]
    if r.get("version_llana") and run.existe(r["version_llana"]):
        partes += [f"<details><summary>Versión para el dueño en lenguaje llano ({r['palabras_version_llana']} palabras; "
                   f"derivada de {r['version']}, no la reemplaza)</summary>", "",
                   re.sub(r"^(#{1,4}) ", lambda m: "#" * min(len(m[1]) + 2, 6) + " ",
                          run.leer(r["version_llana"]).strip(), flags=re.M), "", "</details>", ""]
    return partes


GRAVES = ("critical", "high")


def propuestas(run: Ejecucion) -> list[dict]:
    """Lo que el sistema propone hacer ahora, ordenado por impacto (regla «nada sale sin
    propuesta», 11 dic 2026). Cada elemento: {grupo, texto}. Determinista: solo junta lo
    que ya propusieron los papeles sobre la versión adoptada (o la última)."""
    from tresia.motor.asistido import revision
    from tresia.motor.fase_b import preguntas_abiertas, veredictos
    b = run.estado.get("fase_b", {})
    versiones = b.get("versiones", [])
    if not versiones:
        return []
    nombre = b.get("version_adoptada") or versiones[-1]["nombre"]
    ciclo = next(v["ciclo"] for v in versiones if v["nombre"] == nombre)
    juicio = veredictos(run, ciclo)
    salida: list[dict] = []
    vistos: set[str] = set()

    def anadir(grupo: str, texto: str) -> None:
        clave = " ".join(texto.lower().split())
        if texto.strip() and clave not in vistos:
            vistos.add(clave)
            salida.append({"grupo": grupo, "texto": texto.strip()})

    if juicio["version"] == nombre:
        for _, v in juicio["evaluadores"]:
            for p in v.get("new_problems", []):
                if p.get("severity") in GRAVES:
                    anadir("Resolver antes de usarla", f"{p.get('name') or p.get('problem', '')}: {p.get('fix', '')}")
        for _, v in juicio["evaluadores"]:
            for f in v.get("finding_status", []):
                if f.get("status") != "resolved" and f.get("next_fix"):
                    anadir("Terminar lo que quedó a medias", f["next_fix"])
    for p in preguntas_abiertas(run):
        anadir("Decidir", f"{p['texto']} — propuesta: {p['recomendacion']}" if p.get("recomendacion")
               else f"{p['texto']} — sin propuesta del constructor")
    if juicio["version"] == nombre:
        for _, v in juicio["evaluadores"]:
            for paso in v.get("path_to_ready") or []:
                anadir("Pasos para dejarla lista", paso)
    r = revision(run)
    if r and r.get("version") == nombre:
        for c in r["contraste"]:
            if c["status"] in ("partial", "missing") and c.get("proposal"):
                anadir("Cubrir lo que pide la ficha", f"«{c['item']}»: {c['proposal']}")
        prop = r.get("proporcionalidad") or {}
        if prop.get("oversized") and prop.get("suggestion"):
            anadir("Ajustar el tamaño", prop["suggestion"])
    return salida


def _seccion_propuestas(run: Ejecucion) -> list[str]:
    lista = propuestas(run)
    if not lista:
        return []
    partes = ["## Qué proponemos ahora", "",
              "Ordenado por impacto. Sale de lo que propusieron los evaluadores, el constructor y el verificador "
              "sobre la versión final; tú decides qué se hace.", ""]
    grupo = None
    for p in lista:
        if p["grupo"] != grupo:
            grupo = p["grupo"]
            partes += [f"**{grupo}**", ""]
        partes.append(f"- {p['texto']}")
        if p is lista[-1] or lista[lista.index(p) + 1]["grupo"] != grupo:
            partes.append("")
    return partes


def generar_informe(run: Ejecucion) -> str:
    ficha = run.leer("ficha.json") if run.existe("ficha.json") else {}
    metricas = run.leer("metricas.json") if run.existe("metricas.json") else {}
    b = run.estado.get("fase_b", {})
    partes = [f"# Informe: {run.estado['nombre']}", ""]
    partes += [f"**Objetivo:** {ficha.get('objetivo', '')}", ""]
    if aviso := aviso_respaldo(run):
        partes += [f"> **Atención:** {aviso}", ""]
    partes += _seccion_propuestas(run)

    adoptada = b.get("version_adoptada")
    ruta = next((v["ruta"] for v in b.get("versiones", []) if v["nombre"] == adoptada), None)
    partes += ["## Propuesta final", "",
               f"Versión adoptada: **{adoptada}** (`{ruta}`), tras {b.get('ciclo', 0)} ciclo(s) de validación."
               if adoptada else "Todavía no hay versión adoptada.", ""]
    if ruta and run.existe(ruta):
        # El texto entero, con los títulos dos niveles más abajo para que no rompan el índice del informe.
        texto_adoptado = re.sub(r"^(#{1,4}) ", lambda m: "#" * min(len(m[1]) + 2, 6) + " ",
                                run.leer(ruta).strip(), flags=re.M)
        partes += ["<details open><summary>Texto de la versión adoptada</summary>", "", texto_adoptado, "",
                   "</details>", ""]

    if b.get("versiones"):
        from tresia.motor.fase_b import preguntas
        lista = preguntas(run)
        abiertas = [p for p in lista if not p.get("resuelta_en")]
        partes += ["## Preguntas abiertas para el dueño", ""]
        partes += [f"{i}. {p['texto']}" + (f" Propuesta: {p['recomendacion']}" if p.get("recomendacion") else "")
                   for i, p in enumerate(abiertas, 1)] or ["Ninguna."]
        resueltas = [p for p in lista if p.get("resuelta_en")]
        if resueltas:
            partes += ["", "Resueltas durante la validación:", ""]
            partes += [f"- {p['texto']} — resuelta en {p['resuelta_en']}: {p['como']}" for p in resueltas]
        partes.append("")

    if enm := ficha.get("enmiendas"):
        def plano(v):
            return "; ".join(v) if isinstance(v, list) else str(v or "—")
        partes += ["## Correcciones de la ficha durante la validación", "",
                   "El dueño corrigió estos campos en una puerta de la fase B. Desde ese momento todos los papeles "
                   "y el verificador usaron la ficha corregida; la original está en `ficha_original.json`.", ""]
        partes += [f"- {e['fecha'][:16].replace('T', ' ')} · ciclo {e.get('ciclo', '?')} · **{e['campo'].replace('_', ' ')}**: "
                   f"{plano(e['ahora'])} (antes: {plano(e['antes'])}). Motivo: {e['motivo']}" for e in enm]
        partes.append("")

    partes += revision_asistida(run)
    partes += comparacion_con_anterior(run)

    partes += ["## Métricas por fase", ""]
    fusion, agr, cartera, fase_a = (metricas.get(k, {}) for k in ("fusion", "agregacion", "cartera", "fase_a"))
    filas = []
    if fase_a:
        filas.append(["Fase A", f"{fase_a.get('opciones')} opciones ({fase_a.get('sin_ia')} sin IA); "
                                f"{fase_a.get('fuentes_citadas')} fuentes citadas; {fase_a.get('avisos')} avisos"])
    if fusion:
        filas.append(["Fusión", f"{fusion.get('grupos')} grupos; de ellos, {fusion.get('nuevos')} no estaban en la línea base "
                                f"({fusion.get('novedad', 0):.0%}); Jaccard {fusion.get('jaccard')}; "
                                f"aportes únicos {fusion.get('aportes_unicos')}"])
    if agr:
        filas.append(["Criba", f"{agr.get('opciones_evaluadas')} evaluadas; {agr.get('eliminadas')} eliminadas; "
                               f"{agr.get('con_desacuerdo')} con desacuerdo; {agr.get('opciones_nuevas_propuestas')} opciones nuevas"])
    if cartera:
        origenes = ", ".join(f"{n} {ORIGEN_LEGIBLE.get(o, o)}" for o, n in (cartera.get("por_origen") or {}).items())
        nuevas = cartera.get("nuevas_frente_a_linea_base")
        filas.append(["Cartera", f"{cartera.get('seleccionadas')} seleccionadas ({origenes}); "
                                 + (f"de ellas, {nuevas} no estaban en la línea base; " if nuevas is not None else "")
                                 + f"{cartera.get('archivadas')} archivadas (pueden volver)"
                                 + ("; sin opción confirmada para: " + ", ".join(f"«{x}»" for x in falta)
                                    if (falta := cartera.get("tiene_que_cubrir_sin_opcion")) else "")])
    partes += [_tabla(filas, ["Fase", "Resultado"]) if filas else "Sin métricas todavía.", ""]

    if run.existe("cartera.json"):
        partes += ["## Cartera", ""]
        partes += [f"- {s['name']} — {s['motivo']}" + (" **(decisión del dueño)**" if s["origen"] == "dueno" else "")
                   for s in run.leer("cartera.json")["seleccion"]]
        partes.append("")

    partes += ["## Ciclos de validación", ""]
    for v in b.get("versiones", []):
        notas_ruta = f"faseB/ciclo_{v['ciclo']}/notas_verificador_{v['nombre']}.json"
        alertas = run.leer(notas_ruta).get("alertas", []) if run.existe(notas_ruta) else []
        partes.append(f"- **{v['nombre']}** (ciclo {v['ciclo']}, {PASO_VERSION.get(v['paso'], v['paso'])}; "
                      f"{origen_version(v)}): "
                      + ("; ".join(alertas) if alertas else "sin alertas del verificador determinista."))
    partes.append("")

    disposiciones = [d for d in run.decisiones("fase_b") if d["tipo"] == "disposicion"]
    if disposiciones:
        por_defecto = [d for d in disposiciones if d.get("por_defecto")]
        partes += ["## Disposiciones de los hallazgos", "",
                   f"{len(disposiciones) - len(por_defecto)} decididas por el dueño; {len(por_defecto)} aplicadas por "
                   "defecto, sin respuesta del dueño.", ""]
        partes += [f"- Ciclo {d['ciclo']}, {_nombre_hallazgo(run, d)}: «{d['opcion']}» "
                   + ("**(por defecto)**" if d.get("por_defecto") else "(decidida por el dueño)")
                   + (f". Nota: {d['nota']}" if d.get("nota") else "") for d in disposiciones]
        partes.append("")

    decisiones = [d for d in run.decisiones() if d["origen"] in ("dueno",)
                  and d["tipo"] not in ("aprobacion", "disposicion", "enmienda_ficha")]
    partes += ["## Decisiones del dueño", ""]
    partes += [f"- {d['fecha'][:16].replace('T', ' ')} · {NOMBRE_FASE.get(d['fase'], d['fase'])} · {_decision_legible(run, d)}"
               for d in decisiones] or ["- Ninguna además de las aprobaciones."]
    partes.append("")

    avisos = run.estado.get("avisos", [])
    partes += ["## Avisos del proceso", ""]
    partes += [f"- {a['fecha'][:16]} · {a['texto']}" for a in avisos] or ["- Ninguno."]
    partes.append("")

    resumen = consumo.resumen_por_fase(run)
    if resumen:
        def minutos(s):
            return f"{s / 60:.1f} min"
        filas = [[r["fase"], r["llamadas"], r["fallidas"], minutos(r["reloj_segundos"]),
                  minutos(r.get("espera_segundos", 0)), minutos(r["segundos"]),
                  f"{r['tokens_entrada']:,} / {r['tokens_salida']:,}".replace(",", "."),
                  f"{r['coste_usd']:.2f} USD" if r["coste_usd"] else "—"] for r in resumen]
        sin_datos = sum(r["sin_datos_de_consumo"] for r in resumen)
        partes += ["## Tiempo y consumo por fase", "",
                   _tabla(filas, ["Fase", "Llamadas", "Fallidas", "Tiempo (reloj)", "Esperas", "Tiempo (suma de llamadas)",
                                  "Tokens entrada / salida", "Coste conocido"]), "",
                   "El tiempo de reloj cuenta solo los ratos con alguna llamada en marcha (las llamadas en paralelo "
                   "cuentan una vez). Las esperas son los ratos sin ninguna llamada entre la primera y la última de la "
                   "fase: sobre todo, el dueño decidiendo. El coste es el que informa el proveedor o el calculado con los precios del perfil; "
                   "con suscripción es orientativo." + (f" {sin_datos} llamadas no traen datos de consumo." if sin_datos else ""),
                   ""]

    if not run.existe("fuentes.json") or not run.leer("fuentes.json"):
        partes += ["## Fuentes", "", "El caso no citó fuentes con dirección web: las afirmaciones se apoyan en "
                   "razonamientos con premisas, en lo que sabe el dueño o en posturas declaradas. "
                   + ("La ficha pedía fuentes con fragmento verificado como prueba: revisa si hacían falta."
                      if "fuente" in str(ficha.get("criterios_prueba", "")).lower() else ""), ""]
    else:
        estados: dict[str, int] = {}
        for e in run.leer("fuentes.json").values():
            estados[e["estado"]] = estados.get(e["estado"], 0) + 1
        partes += ["## Fuentes", "", ", ".join(f"{k}: {v}" for k, v in sorted(estados.items())),
                   "", "El motor descarga cada fuente citada y busca el fragmento en la página. "
                   "Nada se marca como verificado sin fragmento comprobado.", ""]
        fallidas = [e for e in run.leer("fuentes.json").values() if e["estado"] in ("no_coincide", "inaccesible")]
        if fallidas:
            partes += ["Fuentes citadas que no se pudieron verificar:", ""]
            partes += [f"- {e['url']} — {e['estado'].replace('_', ' ')}"
                       + (f" ({e['comprobaciones'][-1]['nota']})" if e.get("comprobaciones") else "")
                       + f"; citada en {', '.join(_origen_legible(c) for c in e['citada_en'])}" for e in fallidas[:40]]
            if len(fallidas) > 40:
                partes.append(f"- … y {len(fallidas) - 40} más (ver fuentes.json).")
            partes.append("")

    partes += ["## Método", "", f"Recuento de palabras: {METODO}",
               "Fases: " + " → ".join(n for _, n, _ in FASES) + ".", ""]
    texto = "\n".join(partes)
    run.escribir("informe.md", texto)
    return texto
