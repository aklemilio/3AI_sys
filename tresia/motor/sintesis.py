"""Propuestas finales y resumen de «Explorar opciones» (casos no médicos).

Con la investigación, el panel y la revisión crítica cerrados, tres modelos proponen por
separado qué se podría hacer (``final-proposals``, con búsqueda web) y uno lo reúne en un
resumen corto (``synthesis``). El informe completo no cambia: el resumen va delante.

El dueño puede pedir que se examine una idea suya; entonces se repite solo este paso, en otra
vuelta, y la investigación no se toca. Cuántos modelos respaldan una propuesta lo cuenta el
motor con ``built_from``: el resumen no lo dice por su cuenta.
"""

from __future__ import annotations

from tresia.motor import comparar
from tresia.motor import exploracion as X
from tresia.motor import fuentes_web as W
from tresia.motor import manual
from tresia.motor import supuestos as SUP
from tresia.motor.ejecucion import HECHA, Ejecucion

RESUMEN = "resumen.md"
PEDIDOS = "sintesis/pedidos.json"
RANURAS = ("F1", "F2", "F3")
MAX_HALLAZGOS = 30
CONFIANZA = {"high": "alta", "medium": "media", "low": "baja"}
VEREDICTO = {"works": "funciona", "works_with_changes": "funciona con cambios", "does_not_work": "no funciona"}


def paso_propuestas(n: int) -> str:
    return f"propuestas_finales_{n}"


def paso_sintesis(n: int) -> str:
    return f"sintesis_{n}"


def pedidos(run: Ejecucion) -> dict:
    return run.leer(PEDIDOS) if run.existe(PEDIDOS) else {"vuelta": 1, "ideas": []}


def _ideas(run: Ejecucion) -> list[dict]:
    return [{"id": f"O{i}", "idea": t} for i, t in enumerate(pedidos(run)["ideas"], start=1)]


def pedir(run: Ejecucion, texto: str = "") -> dict:
    """El dueño pide otra vuelta, con ideas suyas (una por línea) que se suman a las anteriores."""
    if not X.es_general(X.ficha(run)) or run.fase_actual != "informe" or run.estado["fases"]["informe"] == HECHA:
        raise ValueError("Las propuestas finales se piden con el informe hecho y antes de aprobarlo.")
    p = pedidos(run)
    nuevas = [" ".join(l.split())[:600] for l in texto.splitlines() if l.strip()]
    if not nuevas and run.existe(RESUMEN):
        raise ValueError("Escribe al menos una idea que quieras que se examine.")
    X._anadir(p["ideas"], nuevas)
    if manual.paso_preparado(run, paso_propuestas(p["vuelta"])):
        p["vuelta"] += 1
    run.escribir(PEDIDOS, p)
    if run.existe(RESUMEN):
        run.escribir(f"sintesis/resumen_{p['vuelta'] - 1}.md", run.leer(RESUMEN))
        (run.carpeta / RESUMEN).unlink()
    run.registrar_decision("informe", "pedir_propuestas", {"vuelta": p["vuelta"], "ideas": nuevas})
    return p


# --- lo que leen los papeles ----------------------------------------------------------------------
def _hallazgos(run: Ejecucion) -> dict:
    u, vistas = run.leer(X.UNION), X.vistas_del_panel(run)

    def panel(x: dict) -> list[str]:
        return list(dict.fromkeys(f"{v['especialidad']}: {v['vista']}" for v in X._vistas_de(vistas, x)))[:6]
    return {
        "candidate_answers": [{"name": h["nombre"], "brought_by": f"{h['fuentes']} of 3", "panel": panel(h),
                               "supports": h.get("apoya", [])[:2], "against": h.get("en_contra", [])[:2]}
                              for h in u["hipotesis"][:MAX_HALLAZGOS]],
        "options": [{"name": t["nombre"], "brought_by": f"{t['fuentes']} of 3", "panel": panel(t),
                     "note": " ".join(t.get("notas", [])[:1])[:500]} for t in u["tratamientos"][:MAX_HALLAZGOS]],
        "comparable_projects": [{"name": e["nombre"], "why": " ".join(e.get("por_que", [])[:1])[:300]}
                                for e in u["ensayos"][:15]],
        "panel_warnings": [{"expert": e["especialidad"], "warnings": e["alarmas"][:4]} for e in X.resumen_panel(run)],
        "gaps": X._por_frecuencia(u["huecos"])[:15]}


def _comunes(run: Ejecucion) -> dict:
    v = SUP.valorar(run)
    entradas = {
        "case": X._caso(X.ficha(run)),
        "assumption_results": [{"assumption": s["texto"], "result": {"cae": "falls", "se_sostiene": "holds"}.get(
            s["resultado"], "open"), "reasons": [r["por_que"][:500] for r in s["razones"][:4]]}
            for s in (v or {}).get("supuestos", [])],
        "findings": _hallazgos(run)}
    if run.existe(X.ATAQUE):
        a = run.leer(X.ATAQUE)
        entradas["critical_review"] = {
            "verdict": a.get("verdict_reason", ""),
            "problems": [{k: h.get(k, "") for k in ("name", "problem", "fix")} for h in a.get("findings") or []],
            "missing": [{k: h.get(k, "") for k in ("name", "description")} for h in a.get("additions") or []]}
    return entradas


def _ruta(n: int, ranura: str) -> str:
    return f"sintesis/vuelta_{n}/{ranura}.json"


def preparar_propuestas(run: Ejecucion) -> None:
    from tresia.motor.llamadas import asignacion_ciega
    n = pedidos(run)["vuelta"]
    entradas = _comunes(run)
    if ideas := _ideas(run):
        entradas["owner_ideas"] = ideas
    asignacion = asignacion_ciega(run, paso_propuestas(n), list(RANURAS))
    for r in RANURAS:
        manual.preparar_ficha(run, paso_propuestas(n), r, "final-proposals", entradas, _ruta(n, r),
                              asignado=asignacion[r])
    with run.cerrojo:
        for r in RANURAS:
            run.estado["pendientes"][paso_propuestas(n)][r]["web"] = True
        run.guardar()


def _recibidas(run: Ejecucion, n: int) -> list[tuple[str, dict]]:
    return [(r, run.leer(_ruta(n, r))) for r in RANURAS if run.existe(_ruta(n, r))]


def _numeradas(run: Ejecucion, n: int) -> list[tuple[str, str, dict]]:
    """(P1, ranura, propuesta) de las tres respuestas, siempre en el mismo orden."""
    todas = [(r, p) for r, d in _recibidas(run, n) for p in d.get("proposals") or []]
    return [(f"P{i}", r, p) for i, (r, p) in enumerate(todas, start=1)]


def preparar_sintesis(run: Ejecucion) -> None:
    from tresia.motor.llamadas import asignacion_ciega
    n = pedidos(run)["vuelta"]
    entradas = _comunes(run)
    hechas = W.registro(run)
    refs = {r: {x.get("id"): x for x in d.get("references") or []} for r, d in _recibidas(run, n)}
    entradas["proposals"] = [
        {"id": i, **{k: v for k, v in p.items() if k != "refs"},
         **({"source_check": _recuento_en(hechas, [refs[r][k] for k in p.get("refs") or [] if k in refs[r]])} if hechas else {})}
        for i, r, p in _numeradas(run, n)]
    if ideas := _ideas(run):
        entradas["owner_ideas"] = [{**o, "opinions": [
            {k: x.get(k, "") for k in ("verdict", "why", "how", "limits")}
            for _, d in _recibidas(run, n) for x in d.get("owner_ideas") or [] if x.get("id") == o["id"]]} for o in ideas]
    letra = asignacion_ciega(run, paso_sintesis(n), ["S", "-", "--"])["S"]
    manual.preparar_ficha(run, paso_sintesis(n), "S", "synthesis", entradas, _ruta(n, "sintesis"), asignado=letra)


def fuentes_de_propuestas(run: Ejecucion, n: int) -> list[dict]:
    """Las referencias que usa alguna propuesta o alguna opinión sobre una idea del dueño, con para qué."""
    salida, ideas = [], {o["id"]: o["idea"] for o in _ideas(run)}
    de = run.estado.get("asignacion", {}).get(paso_propuestas(n), {})
    for r, d in _recibidas(run, n):
        usos: dict[str, list[str]] = {}
        for nombre, x in [(p.get("name", ""), p) for p in d.get("proposals") or []] \
                + [(ideas.get(o.get("id"), ""), o) for o in d.get("owner_ideas") or []]:
            for k in x.get("refs") or []:
                usos.setdefault(k, []).append(nombre)
        salida += [{**x, "usos": usos[x["id"]], "modelos": [de[r]] if r in de else []} for x in d.get("references") or [] if x.get("id") in usos]
    return salida


def _recuento_en(hechas: dict, refs: list[dict]) -> dict:
    """Para el papel que escribe el resumen: cuántas fuentes de la propuesta respaldan de verdad su dato."""
    e = [W.estado_de(hechas, x).get("estado") for x in refs]
    return {"sources": len(e), "confirmed": sum(x in (W.COMPROBADA, W.CONFIRMADA) for x in e), "confirmed_by_another_model": e.count(W.OTRA_IA),
            "partly": e.count(W.EN_PARTE) + e.count(W.OTRA_IA_PARTE),
            "failed": sum(x in W.FALLAN for x in e)}


def _vale(hechas: dict, x: dict) -> bool:
    return W.estado_de(hechas, x).get("estado") in (W.COMPROBADA, W.CONFIRMADA)


# --- el resumen -----------------------------------------------------------------------------------
def _fuentes(run: Ejecucion, n: int, usadas: set[str], ideas: bool) -> tuple[dict[str, list[int]], list[dict]]:
    """Las fuentes de las propuestas usadas, numeradas sin repetir. (id de propuesta u «Ideas» → números, referencias)."""
    por_ranura = {r: {x.get("id"): x for x in d.get("references") or []} for r, d in _recibidas(run, n)}
    numeros, lista, de, hechas = {}, [], {}, W.registro(run)
    asignados = run.estado.get("asignacion", {}).get(paso_propuestas(n), {})

    def anotar(quien: str, ranura: str, refs) -> None:
        for i in refs or []:
            x = por_ranura[ranura].get(i)
            if not x or not (clave := X._clave_ref(x)):
                continue
            if clave not in numeros:
                numeros[clave] = len(numeros) + 1
                lista.append({**x, "claim": "", "datos": [], "modelos": []})
            junta = lista[numeros[clave] - 1]             # otro modelo puede tomar de la misma fuente otro dato
            X._anadir(junta["modelos"], [asignados.get(ranura, "")])
            junta["url"] = junta.get("url") or x.get("url")
            if W.direccion(x) != W.direccion(junta) and _vale(hechas, x) and not _vale(hechas, junta):
                junta |= {"url": x.get("url"), "doi": x.get("doi"), "datos": []}      # la misma fuente, por la dirección que se pudo leer
            if str(x.get("claim") or "").strip() and (d := W.dato(x)) not in junta["datos"]:
                junta["datos"].append(d)
            de.setdefault(quien, []).append(numeros[clave])
    for i, r, p in _numeradas(run, n):
        if i in usadas:
            anotar(i, r, p.get("refs"))
    if ideas:
        for r, d in _recibidas(run, n):
            for o in d.get("owner_ideas") or []:
                anotar(o.get("id", ""), r, o.get("refs"))
    return de, lista


def _plegado(titulo: str, lineas: list[str]) -> list[str]:
    return [f"<details><summary>{titulo}</summary>", "", *lineas, "", "</details>", ""]


def _citas(numeros) -> str:
    n = sorted(set(numeros))
    return " Fuentes: " + ", ".join(f"[{x}]" for x in n) + "." if n else ""


def _usadas(run: Ejecucion, n: int) -> tuple[list[dict], dict[str, str]]:
    """Las propuestas del resumen, con los ids de las que sale cada una («de»), y de qué ranura es cada id."""
    ranura_de = {i: r for i, r, _ in _numeradas(run, n)}
    return [{**p, "de": [i for i in dict.fromkeys(p.get("built_from") or []) if i in ranura_de]}
            for p in run.leer(_ruta(n, "sintesis")).get("proposals") or []], ranura_de


def referencias(run: Ejecucion) -> list[tuple[int, dict, list[str]]]:
    """(número en el resumen, referencia, para qué se usa). Vacía si no hay resumen."""
    n = pedidos(run)["vuelta"]
    if not run.existe(RESUMEN) or not run.existe(_ruta(n, "sintesis")):
        return []
    propuestas, ideas = _usadas(run, n)[0], _ideas(run)
    de, lista = _fuentes(run, n, {i for p in propuestas for i in p["de"]}, bool(ideas))
    usos: dict[int, list[str]] = {}
    for nombre, ids in [(p["name"], p["de"]) for p in propuestas] + [(o["idea"], [o["id"]]) for o in ideas]:
        for k in {x for i in ids for x in de.get(i, [])}:
            usos.setdefault(k, []).append(nombre)
    return [(k, x, usos.get(k, [])) for k, x in enumerate(lista, start=1)]


def _aviso_de_fuentes(hechas: dict, refs: list[dict]) -> str:
    """Qué respaldo real tienen las fuentes de una propuesta. Vacío si no se abrieron."""
    if not hechas:
        return ""
    if not refs:
        return " **Ojo: no cita ninguna fuente.**"
    e = [W.estado_de(hechas, x).get("estado") for x in refs]
    bien, parte = sum(x in (W.COMPROBADA, W.CONFIRMADA) for x in e), e.count(W.EN_PARTE) + e.count(W.OTRA_IA_PARTE)
    otra, nadie = e.count(W.OTRA_IA), e.count(W.ABRELA)
    resto = "; ".join(x for x in (f"{otra} confirmada{'s' if otra > 1 else ''} por otra IA" if otra else "",
                                  f"{parte} lo dice{'n' if parte > 1 else ''} solo en parte" if parte else "",
                                  f"{nadie} sin verificar" if nadie else "") if x)
    if bien:
        return f" Fuentes comprobadas: {bien} de {len(e)}{f' ({resto})' if resto else ''}."
    return f" **Ojo: ninguna de sus {len(e)} fuentes quedó comprobada**{f' ({resto})' if resto else ''}." if len(e) > 1 else \
        f" **Ojo: su única fuente no quedó comprobada**{f' ({resto})' if resto else ''}."


def _linea_fuente(n: int, x: dict, hechas: dict) -> str:
    texto = ". ".join(str(x[c]) for c in ("authors", "title", "journal", "year") if x.get(c))
    enlace = x.get("url") or (f"DOI {x['doi']}" if x.get("doi") else "")
    e = W.estado_de(hechas, x) if hechas else {}
    return "\n".join([f"{n}. {texto}{f' ({enlace})' if enlace else ''} — {W.etiqueta(e) if e else 'sin comprobar'}.",
                      *comparar.detalle(e, "   ")])


def generar_resumen(run: Ejecucion) -> str:
    n = pedidos(run)["vuelta"]
    s, ideas = run.leer(_ruta(n, "sintesis")), _ideas(run)
    hechas = W.registro(run)
    propuestas, ranura_de = _usadas(run, n)
    de, referencias_ = _fuentes(run, n, {i for p in propuestas for i in p["de"]}, bool(ideas))
    fuentes = [_linea_fuente(i, x, hechas) for i, x in enumerate(referencias_, start=1)]
    lineas = [f"# Resumen: {run.estado['nombre']}", "", X.AVISO_GENERAL, "",
              "Lo escribió un modelo a partir del informe completo y de las propuestas de tres modelos. "
              "El informe completo sigue aparte, con todo el detalle.", "",
              "## Respuesta corta", "", f"**{s['answer']}**", ""]
    if s.get("answer_why"):
        lineas += [s["answer_why"], ""]
    if s.get("conclusions"):
        lineas += ["## Conclusiones", ""]
        lineas += [f"{i}. {c['text']} (confianza {CONFIANZA.get(c.get('confidence'), 'sin indicar')})"
                   for i, c in enumerate(s["conclusions"][:10], start=1)] + [""]
    if propuestas:
        lineas += ["## Propuestas finales", "", "De la más a la menos aconsejable.", ""]
    for i, p in enumerate(propuestas[:5], start=1):
        modelos = len({ranura_de[x] for x in p["de"]})
        respaldo = f"La propusieron {modelos} de 3 modelos." if modelos > 1 else \
            "La propuso un solo modelo." if modelos else "El resumen no dice de qué propuesta sale: compruébala."
        lineas += [f"### {i}. {p['name']}", "", f"{p['how_it_works']}", "",
                   f"{respaldo}{_citas(x for q in p['de'] for x in de.get(q, []))}"
                   + _aviso_de_fuentes(hechas, [referencias_[x - 1] for x in sorted({x for q in p["de"] for x in de.get(q, [])})]), ""]
        lineas += [f"- **{t}:** {p[k]}" for t, k in (("De dónde cobras", "owner_income"), ("Primer paso", "first_step"))
                   if p.get(k)] + [""]
        detalle = [f"- **{t}:** {p[k]}" for t, k in (("Tu papel", "owner_role"), ("El primer dinero", "money"),
                                                     ("Abandónala si", "stops_if")) if p.get(k)]
        for t, k in (("Qué exige", "requires"), ("Riesgos", "risks")):
            if p.get(k):
                detalle += ["", f"**{t}**", ""] + [f"- {x}" for x in p[k]]
        if detalle:
            lineas += _plegado("Tu papel, dinero, requisitos y riesgos", detalle)
    if ideas:
        dichas = {o.get("id"): o for o in s.get("owner_ideas") or []}
        lineas += ["## Las ideas que pediste examinar", ""]
        for o in ideas:
            d = dichas.get(o["id"])
            lineas += [f"### {o['idea']}", ""]
            if not d:
                lineas += ["El resumen no la valoró.", ""]
                continue
            votos = [VEREDICTO[x["verdict"]] for _, r in _recibidas(run, n) for x in r.get("owner_ideas") or []
                     if x.get("id") == o["id"] and x.get("verdict") in VEREDICTO]
            lineas += [f"**{VEREDICTO.get(d.get('verdict'), 'Sin veredicto').capitalize()}.** {d.get('explanation', '')}"
                       + _citas(de.get(o["id"], []))
                       + _aviso_de_fuentes(hechas, [referencias_[x - 1] for x in sorted(set(de.get(o["id"], [])))]), ""]
            if votos:
                lineas += [f"- Lo que dijo cada modelo: {'; '.join(votos)}."]
            if d.get("disagreement"):
                lineas += [f"- En qué no coinciden: {d['disagreement']}"]
            lineas.append("")
    if (v := SUP.valorar(run)):
        lineas += ["## Tus supuestos", ""] + [f"- **{x['legible'].capitalize()}:** {x['texto']}" for x in v["supuestos"]] + [""]
    if s.get("discarded"):
        lineas += _plegado("Lo que no conviene, y por qué", [f"- **{x['name']}:** {x['why']}" for x in s["discarded"]])
    if s.get("next_steps"):
        lineas += ["## Próximos pasos", ""] + [f"{i}. {x['step']}" + (f" Decide: {x['decides']}" if x.get("decides") else "")
                                               for i, x in enumerate(s["next_steps"], start=1)] + [""]
    if s.get("missing_numbers"):
        lineas += _plegado("Números que faltan, y dónde conseguirlos",
                           [f"- **{x['number']}**" + (f" {x['where']}" if x.get("where") else "") for x in s["missing_numbers"]])
    if fuentes:
        if hechas:
            lineas += _plegado(f"Fuentes de las propuestas ({len(fuentes)})", [
                "«Comprobada» quiere decir que una frase literal de la fuente apoya el dato, no que sea cierto ni que se aplique a tu "
                "caso. " + W.recuento(hechas, [{**x, "n": i} for i, x in enumerate(referencias_, start=1)]), "", *fuentes])
        else:
            lineas += _plegado(f"Fuentes de las propuestas ({len(fuentes)}, sin comprobar)",
                               ["El motor no las ha comprobado: abre las que sostengan una decisión.", "", *fuentes])
    texto = "\n".join(lineas)
    run.escribir(RESUMEN, texto)
    return texto
