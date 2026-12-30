"""Supuestos críticos en el consejo (PROPUESTA-SSB131 §6, entrega 4).

La ficha del encargo lleva los supuestos de la idea, cada uno con lo que mostraría que es
falso. El atacante, las miradas expertas y el panel los reciben como blancos y dan un
veredicto por supuesto; el constructor los recibe para no tratarlos como hechos.

El modelo valora y el motor decide, contando **modelos**, no respuestas (un mismo modelo
puede revisar varias caras):

- **cae**: al menos dos modelos lo dan por falso, y son más que los que lo sostienen;
- **se sostiene**: al menos dos modelos lo sostienen y ninguno lo da por falso;
- **queda abierto**: todo lo demás, también lo que solo valoró un modelo.
"""

from __future__ import annotations

import re

from tresia.motor.ejecucion import Ejecucion

MINIMO = 2                     # modelos que hacen falta para cerrar un supuesto
CAE, SE_SOSTIENE, ABIERTO = "cae", "se_sostiene", "abierto"
RESULTADO_LEGIBLE = {CAE: "cae", SE_SOSTIENE: "se sostiene", ABIERTO: "queda abierto"}
VEREDICTO_LEGIBLE = {"falls": "Cae", "holds": "Se sostiene", "open": "No se puede decidir"}
NO_SE_SABE = "No se sabe:"     # lo que la persona declaró desconocido al preparar la idea
_FALSO_SI = re.compile(r"^\s*ser[ií]a\s+falso\s+si\s*:?\s*", re.IGNORECASE)
_plano = lambda t: " ".join(str(t or "").split())  # noqa: E731


# --- la ficha ------------------------------------------------------------------------------------
def de_texto(texto: str) -> list[dict]:
    """Del formulario: «supuesto | Sería falso si: condición», uno por línea."""
    salida = []
    for linea in (texto or "").splitlines():
        supuesto, _, falso_si = linea.partition("|")
        if supuesto.strip():
            salida.append({"id": f"SUP{len(salida) + 1}", "texto": _plano(supuesto),
                           "falso_si": _plano(_FALSO_SI.sub("", falso_si))})
    return salida


def a_texto(supuestos: list[dict]) -> str:
    limpio = lambda t: _plano(t).replace("|", "/")  # noqa: E731
    return "\n".join(limpio(s["texto"]) + (f" | Sería falso si: {limpio(s['falso_si'])}" if s.get("falso_si") else "")
                     for s in supuestos or [] if _plano(s.get("texto")))


def de_idea(ficha_idea: dict) -> str:
    """Los supuestos de la ficha de la idea y, detrás, los apartados que la persona dijo no saber."""
    from tresia.motor.preparacion import COMUNES, COMUNES_POR_TIPO, desconocidos as sin_saber
    propios = {n for i, n, _ in COMUNES if i == "supuestos"} | {
        c["supuestos"][0] for c in COMUNES_POR_TIPO.values() if "supuestos" in c}
    desconocidos = [{"texto": f"{NO_SE_SABE} {d}"} for d in sin_saber(ficha_idea) if d not in propios]
    return a_texto([*(ficha_idea.get("supuestos") or []), *desconocidos])


def para_papeles(ficha: dict | None) -> dict:
    """La entrada de los papeles; vacía si la ficha no tiene supuestos."""
    lista = (ficha or {}).get("supuestos") or []
    return {"assumptions": [{"id": s["id"], "assumption": s["texto"], "false_if": s.get("falso_si") or ""}
                            for s in lista]} if lista else {}


# --- la valoración -----------------------------------------------------------------------------------
def _voces(run: Ejecucion) -> tuple[str, list[tuple[str, str, dict]]]:
    """(versión juzgada, [(modelo, quién, comprobación)]). El modelo solo se usa para contar."""
    from tresia.motor import exploracion
    if exploracion.es_exploracion(run):
        voces = [(modelo, p["especialidad"], c) for modelo, p, datos in exploracion._revisiones(run)
                 for c in datos.get("assumption_checks") or []]
        if run.existe(exploracion.ATAQUE):
            letra = run.estado.get("asignacion", {}).get("ataque_exploracion", {}).get("X", "X")
            voces += [(letra, "Revisión crítica", c) for c in run.leer(exploracion.ATAQUE).get("assumption_checks") or []]
        return "", voces
    from tresia.motor import fase_b
    from tresia.motor.llamadas import rotacion
    b = run.estado.get("fase_b") or {}
    for ciclo in range(b.get("ciclo", 0), 0, -1):          # el último ciclo que se atacó
        ruta = f"faseB/ciclo_{ciclo}/ataque.json"
        if not run.existe(ruta):
            continue
        voces = [(rotacion(ciclo)["atacante"], "Atacante", c) for c in run.leer(ruta).get("assumption_checks") or []]
        for k, cara in enumerate(fase_b.caras_revisadas(run.leer("ficha.json")), 1):
            for r, datos in fase_b.revisiones_de_mirada(run, ciclo, k).items():
                voces += [(fase_b._modelo_de_revisor(k, r, ciclo), f"Mirada «{cara}»", c)
                          for c in datos.get("assumption_checks") or []]
        version = next((v["nombre"] for v in b.get("versiones", [])
                        if v["ciclo"] == ciclo and v["paso"] == "constructor"), "")
        return version, voces
    return "", []


def decidir(votos: list[tuple[str, str]]) -> tuple[str, str]:
    """(resultado, motivo) a partir de [(modelo, veredicto)]. Un modelo que lo da por falso
    desde algún punto de vista cuenta como que cae, aunque desde otro lo sostenga."""
    caen = {m for m, v in votos if v == "falls"}
    sostienen = {m for m, v in votos if v == "holds"} - caen
    opinan = {m for m, v in votos if v in VEREDICTO_LEGIBLE}
    if not opinan:
        return ABIERTO, "Nadie lo valoró."
    cuenta = f"De {len(opinan)} modelo(s), {len(caen)} lo dan por falso y {len(sostienen)} lo sostienen."
    if len(caen) >= MINIMO and len(caen) > len(sostienen):
        return CAE, cuenta
    if len(sostienen) >= MINIMO and not caen:
        return SE_SOSTIENE, cuenta
    if len(opinan) < MINIMO:
        return ABIERTO, "Solo lo valoró un modelo, y hacen falta dos para cerrarlo."
    return ABIERTO, cuenta


def valorar(run: Ejecucion) -> dict | None:
    """El resultado de cada supuesto. None si la ficha no tiene o si todavía no se han atacado."""
    ficha = run.leer("ficha.json") if run.existe("ficha.json") else {}
    lista = ficha.get("supuestos") or []
    version, voces = _voces(run) if lista else ("", [])
    if not voces:
        return None
    salida = []
    for s in lista:
        suyas = [(m, quien, c) for m, quien, c in voces if c.get("id") == s["id"] and c.get("verdict") in VEREDICTO_LEGIBLE]
        resultado, motivo = decidir([(m, c["verdict"]) for m, _, c in suyas])
        orden = list(VEREDICTO_LEGIBLE)
        razones = [{"veredicto": VEREDICTO_LEGIBLE[c["verdict"]], "quien": quien, "por_que": _plano(c.get("why"))}
                   for _, quien, c in sorted(suyas, key=lambda x: orden.index(x[2]["verdict"]))]
        pruebas = list(dict.fromkeys(_plano(c.get("test")) for _, _, c in suyas if _plano(c.get("test"))))
        salida.append({**s, "resultado": resultado, "legible": RESULTADO_LEGIBLE[resultado], "motivo": motivo,
                       "razones": razones, "pruebas": pruebas})
    return {"version": version, "supuestos": salida}


MAX_RAZONES, MAX_PRUEBAS = 6, 3


def seccion_informe(run: Ejecucion) -> list[str]:
    v = valorar(run)
    if not v:
        ficha = run.leer("ficha.json") if run.existe("ficha.json") else {}
        if not ficha.get("supuestos"):
            return []
        return ["## Supuestos críticos", "", "El consejo no los ha valorado: siguen todos abiertos.", ""] \
            + [f"- {s['texto']}" for s in ficha["supuestos"]] + [""]
    cuenta = {r: sum(1 for s in v["supuestos"] if s["resultado"] == r) for r in RESULTADO_LEGIBLE}
    lineas = ["## Supuestos críticos", "",
              f"**Caen {cuenta[CAE]}, se sostienen {cuenta[SE_SOSTIENE]} y quedan abiertos {cuenta[ABIERTO]}.**"
              + (f" Se valoraron sobre la versión {v['version']}; las posteriores pueden haber corregido lo que cae."
                 if v["version"] else ""), "",
              "Un supuesto cae o se sostiene cuando coinciden al menos dos modelos; si alguno lo da por falso, no se da por "
              "sostenido. «Se sostiene» quiere decir que resistió la revisión, no que esté demostrado.", ""]
    for i, s in enumerate(v["supuestos"], 1):
        lineas += [f"### {i}. {s['texto']}", "", f"**{s['legible'].capitalize()}.** {s['motivo']}"
                   + (f" Sería falso si: {s['falso_si']}" if s.get("falso_si") else ""), ""]
        lineas += [f"- {r['veredicto']}, según {r['quien']}: {r['por_que']}" for r in s["razones"][:MAX_RAZONES]]
        if len(s["razones"]) > MAX_RAZONES:
            lineas.append(f"- … y {len(s['razones']) - MAX_RAZONES} valoraciones más.")
        lineas += [f"- Cómo comprobarlo: {p}" for p in s["pruebas"][:MAX_PRUEBAS]] + [""]
    return lineas
