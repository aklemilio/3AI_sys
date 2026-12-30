"""Lo que ve el dueño: nombres legibles, sin identidad de modelos y sin códigos sueltos.

Funciones puras sobre la carpeta de la ejecución; el servidor solo las pasa a las
plantillas. Nada de aquí escribe en disco.
"""

from __future__ import annotations

import html
import re

from tresia.calculo import citas
from tresia.calculo import fuentes as F
from tresia.motor import Ejecucion, encuadre
from tresia.motor.ejecucion import FASES

NOMBRE_FASE = {k: n for k, n, _ in FASES}
ESTADO_FASE = {"pendiente": "Pendiente", "en_curso": "En curso", "espera_dueno": "Espera tu decisión", "hecha": "Hecha", "no_aplica": "No aplica"}
ESTADO_RANURA = {"esperando": "Esperando respuesta", "reintento": "Falta el JSON corregido",
                 "agotado": "Respuesta no válida", "recibida": "Recibida"}
TAREA = {"merge": "fusión de opciones", "claims": "afirmaciones", "timeline": "orden temporal",
         "compliance": "cumplimiento de tus decisiones", "arbitrate": "tarjetas del árbitro", "premises": "premisas",
         "framing": "propuesta de ficha", "review": "contraste con la ficha", "plain-version": "versión llana"}
ETIQUETAS = {"objeto": "Objeto a validar", "contexto": "Contexto (nunca llega a los modelos)",
             "restriccion": "Restricción", "evidencia": "Evidencia"}
RESPALDO = {"source": ("🔗", "Fuente con fragmento"), "reasoning": ("🧠", "Razonamiento con premisas"),
            "owner": ("👤", "Conocimiento del dueño"), "position": ("⚖️", "Postura declarada")}
SOLIDEZ = {"strong": "sólida", "weak": "débil", "unsupported": "sin respaldo"}
ESTADO_FUENTE = {"verificada": "verificada", "no_coincide": "el fragmento no coincide", "inaccesible": "inaccesible",
                 "sin_fragmento": "sin fragmento", "sin_comprobar": "sin comprobar"}
CRITERIO = {"impact": "Impacto", "feasibility": "Viabilidad", "evidence": "Evidencia", "safety": "Seguridad",
            "inclusion": "Inclusión"}
ORIGEN_CARTERA = {"corte": "Por regla", "regla": "Por regla", "empate": "Empate en el corte", "etapa": "Cubre una etapa",
                  "cobertura": "Cubre algo que la ficha pide",
                  "combinacion": "Combinación", "dueno": "Decisión tuya"}


# --- nombres de las ranuras ------------------------------------------------------------------------
def nombre_ranura(paso: str, ranura: str) -> str:
    """«Explorador 2», «Verificador: afirmaciones (ciclo 1)»… Nunca el modelo."""
    n = ranura[1:] if ranura[1:].isdigit() else ""
    if paso == "fase_a":
        return f"Explorador {n}"
    if paso == "criba":
        return f"Cribador {n}"
    if paso == "fusion":
        return "Verificador: fusión de opciones"
    if paso == "encuadre_asistido":
        return "Verificador: propuesta de ficha"
    if paso == "exploracion_panel":
        return "Investigador: propuesta de ficha y panel"
    if paso == "anonimizacion":
        return "Verificador local: datos personales"
    if paso == "revision_panel" and (m := re.fullmatch(r"S(\d+)-(\d)", ranura)):
        return f"Especialista {m[1]} (revisor {m[2]})"
    if paso == "ataque_exploracion":
        return "Revisión crítica del borrador"
    if paso.startswith("propuestas_finales_"):
        return f"Propuestas finales {n}"
    if paso.startswith("sintesis_"):
        return "Resumen final"
    if paso == "agrupar_hallazgos":
        return "Verificador: agrupar lo que es lo mismo"
    if paso == "comprobar_fuentes":
        return f"Verificador: comprobar fuentes (lote {n})"
    if paso.startswith("comparar_fuentes_"):
        cuales = " de las propuestas" if "propuestas" in paso else ""
        return f"Verificador: comparar datos con sus fuentes{cuales} (lote {n})"
    if paso.startswith("leer_fuentes_"):
        return f"Otra IA lee las fuentes que faltan (lote {n})"
    if m := re.fullmatch(r"ronda_(\d+)", paso):
        return f"Investigador {n} (ronda {m[1]})"
    if paso == "revision":
        return "Verificador: " + ("contraste con la ficha" if ranura == "contraste" else "versión llana")
    if paso.startswith("verificador_"):
        return "Verificador: " + TAREA.get(paso.removeprefix("verificador_"), "tarea")
    if m := re.fullmatch(r"b(\d+)_(\w+)", paso):
        ciclo, sub = m.groups()
        if sub == "ataque" and (mm := re.fullmatch(r"M(\d+)R(\d)", ranura)):
            return f"Mirada experta {mm[1]}, revisor {mm[2]} (ciclo {ciclo})"
        if sub == "agrupacion":
            return f"Verificador: agrupa la mirada {ranura.removeprefix('M')} (ciclo {ciclo})"
        nombre = {
            "constructor": "Constructor", "correccion": "Constructor: corrección",
            "ultima_pasada": "Constructor: última pasada", "ataque": "Atacante", "arbitraje": "Árbitro",
            "veredicto": f"Evaluador {n}", "verificacion": "Verificador: " + TAREA.get(ranura, "tarea"),
            "verificacion_correccion": "Verificador: afirmaciones de la corrección",
            "verificacion_final": "Verificador: afirmaciones de la última pasada",
            "veredicto_final": f"Evaluador {n}: versión de la última pasada",
        }.get(sub, "Paso de la fase B")
        return f"{nombre} (ciclo {ciclo})"
    return "Paso del motor"


def nombre_participante(clave: str) -> str:
    """Claves de métricas (E1, S2…) a nombre legible."""
    if m := re.fullmatch(r"E(\d)", clave):
        return f"Explorador {m[1]}"
    if m := re.fullmatch(r"S(\d)", clave):
        return f"Cribador {m[1]}"
    if m := re.fullmatch(r"E(\d)-E(\d)", clave):
        return f"Exploradores {m[1]} y {m[2]}"
    return clave


# --- identidad de los modelos -----------------------------------------------------------------------
GENERICOS = ["claude", "anthropic", "codex", "chatgpt", "openai", "gpt", "gemini", "google"]


def _modelos_en_argumentos(args: list[str]) -> list[str]:
    """Nombres de modelo dentro de los argumentos de un nivel: tras «-m»/«--model» o en «model=…»."""
    nombres = []
    for previo, arg in zip(["", *args], args):
        if previo in ("-m", "--model", "--fallback-model"):
            nombres.append(arg)
        elif m := re.fullmatch(r"model=[\"']?([^\"']+)[\"']?", arg):
            nombres.append(m[1])
    return nombres


class Ocultador:
    """Quita de los textos visibles los nombres de los modelos de la rotación
    (proveedor, ejecutable, modelo e identidades guardadas)."""

    def __init__(self, perfil: dict | None = None, otras: list[dict] | None = None):
        palabras = set(GENERICOS)
        definiciones = list((perfil or {}).get("modelos", {}).values()) + list(otras or [])
        for cambios in (perfil or {}).get("niveles", {}).values():      # también los modelos de cada nivel
            definiciones += list(cambios.get("modelos", {}).values())
        for d in definiciones:
            palabras |= {str(d.get(k, "")) for k in ("proveedor", "ejecutable", "modelo")}
            palabras |= set(_modelos_en_argumentos(d.get("argumentos_extra", [])))
        self.base = {p.lower() for p in palabras if len(p) >= 3}

    def __call__(self, texto: str, run: Ejecucion | None = None) -> str:
        palabras = set(self.base)
        if run is not None:
            palabras |= {str(v).lower() for v in run.estado.get("identidades", {}).values() if len(str(v)) >= 3}
        for p in sorted(palabras, key=len, reverse=True):
            texto = re.sub(rf"(?i)(?<![\w-]){re.escape(p)}(?![\w])[\w.:-]*", "[modelo]", texto)
        return texto


def aviso_legible(texto: str, run: Ejecucion, ocultar: Ocultador) -> str:
    """Los avisos del motor empiezan por «<paso> <ranura>:»; se traduce a nombre legible."""
    if m := re.match(r"(\S+) (\S+): ", texto):
        paso, ranura = m.groups()
        if ranura in run.estado.get("pendientes", {}).get(paso, {}):
            texto = nombre_ranura(paso, ranura) + ": " + texto[m.end():]
    return ocultar(texto, run)


# --- markdown mínimo --------------------------------------------------------------------------------
def _en_linea(s: str) -> str:
    s = html.escape(s, quote=True)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)",
               r'<a href="\2" target="_blank" rel="noopener noreferrer">\1</a>', s)
    s = re.sub(r'(?<![">])(https?://[^\s<)\]]+)', r'<a href="\1" target="_blank" rel="noopener noreferrer">\1</a>', s)
    return s


def _celdas(linea: str) -> list[str]:
    return [c.strip() for c in linea.strip().strip("|").split("|")]


def _enumerados(numero: str | None, texto: str) -> list[tuple[str | None, str]]:
    """«1) uno 2) dos» escrito en una sola línea son dos puntos de la lista, no uno."""
    puntos, n = [], 1
    while numero == "1" and (corte := re.search(rf"\s{n + 1}\)\s", texto)):
        puntos.append((str(n), texto[:corte.start()]))
        texto, n = texto[corte.end():], n + 1
    return puntos + [(str(n) if puntos else numero, texto)]


def md_a_html(texto: str) -> str:
    """Encabezados, listas (también anidadas, con el número que trae el texto), tablas, citas (>), bloques plegables del informe, negrita, código
    y enlaces. Todo lo demás, párrafos."""
    salida, parrafo, listas = [], [], []        # listas: las que están abiertas, de fuera adentro
    lineas = texto.splitlines()

    def cerrar_listas(quedan: int = 0):
        while len(listas) > quedan:
            salida[-1] += "</li>"
            salida.append(f"</{listas.pop()}>")

    def punto(nivel: int, numero: str | None, contenido: str):
        tipo = "ol" if numero else "ul"
        nivel = min(nivel, len(listas))
        cerrar_listas(nivel + 1)
        if len(listas) == nivel + 1 and listas[-1] != tipo:
            cerrar_listas(nivel)
        if len(listas) == nivel + 1:
            salida[-1] += "</li>"
        else:
            salida.append(f"<{tipo}>")
            listas.append(tipo)
        # El número es el del texto: las fuentes tienen saltos y el resto del informe las cita por él.
        salida.append((f'<li value="{int(numero)}">' if numero else "<li>") + _en_linea(contenido))

    def cerrar():
        if parrafo:
            salida.append("<p>" + "<br>".join(_en_linea(l) for l in parrafo) + "</p>")
            parrafo.clear()
        cerrar_listas()

    i = 0
    while i < len(lineas):
        linea = lineas[i].rstrip()
        if not linea.strip():
            cerrar()
        elif m := re.match(r"(#{1,6})\s+(.*)", linea):
            cerrar()
            nivel = min(len(m[1]) + 1, 6)
            salida.append(f"<h{nivel}>{_en_linea(m[2].strip('* '))}</h{nivel}>")
        elif m := re.fullmatch(r"\s*<details( open)?><summary>(.*)</summary>\s*", linea):
            cerrar()      # bloques plegables del informe (texto adoptado, versión llana)
            salida.append(f"<details{' open' if m[1] else ''}><summary>{_en_linea(m[2])}</summary>")
        elif linea.strip() == "</details>":
            cerrar()
            salida.append("</details>")
        elif linea.startswith(">"):
            cerrar()
            cita = []
            while i < len(lineas) and lineas[i].startswith(">"):
                cita.append(lineas[i][1:].strip())
                i += 1
            salida.append("<blockquote><p>" + "<br>".join(_en_linea(c) for c in cita if c) + "</p></blockquote>")
            continue
        elif re.fullmatch(r"\s*(-{3,}|\*{3,})\s*", linea):
            cerrar()
            salida.append("<hr>")
        elif linea.lstrip().startswith("|"):
            cerrar()
            filas = []
            while i < len(lineas) and lineas[i].lstrip().startswith("|"):
                filas.append(lineas[i])
                i += 1
            cuerpo = [f for f in filas if not re.fullmatch(r"\s*\|[\s:|-]+\|?\s*", f)]
            if cuerpo:
                salida.append("<table><thead><tr>" + "".join(f"<th>{_en_linea(c)}</th>" for c in _celdas(cuerpo[0]))
                              + "</tr></thead><tbody>"
                              + "".join("<tr>" + "".join(f"<td>{_en_linea(c)}</td>" for c in _celdas(f)) + "</tr>"
                                        for f in cuerpo[1:]) + "</tbody></table>")
            continue
        elif m := re.match(r"(\s*)(?:[-*+]|(\d{1,6})[.)])\s+(.*)", linea):
            if parrafo:
                cerrar()
            for numero, contenido in _enumerados(m[2], m[3]):
                punto(len(m[1]) // 2, numero, contenido)
        else:
            if listas:
                cerrar()
            parrafo.append(linea)
        i += 1
    cerrar()
    return "\n".join(salida)


# --- métricas -----------------------------------------------------------------------------------------
METRICA = {
    "opciones": "Opciones", "sin_ia": "Sin IA", "fuentes_citadas": "Fuentes citadas", "avisos": "Avisos",
    "fuentes_verificadas": "Fuentes verificadas por el motor", "fuentes_no_verificadas": "Fuentes que no se pudieron verificar",
    "grupos": "Grupos", "nuevos": "Grupos que no estaban en la línea base", "novedad": "Novedad", "jaccard": "Solapamiento (Jaccard)",
    "aportes_unicos": "Aportes únicos", "en_los_tres": "En los tres exploradores", "grupos_con_ia": "Grupos que dependen de IA",
    "opciones_por_explorador": "Opciones por explorador", "opciones_evaluadas": "Opciones evaluadas",
    "eliminadas": "Eliminadas", "votos_fatales": "Votos fatales", "con_desacuerdo": "Con desacuerdo",
    "opciones_nuevas_propuestas": "Opciones nuevas propuestas", "evaluaciones_incompletas": "Evaluaciones incompletas",
    "seleccionadas": "Seleccionadas", "por_origen": "Por origen", "nuevas_frente_a_linea_base": "Elegidas que no estaban en la línea base",
    "tiene_que_cubrir_sin_opcion": "«Tiene que cubrir» sin ninguna opción",
    "archivadas": "Archivadas (pueden volver)", "valido": "Agrupación válida",
}
OCULTAS = {"errores", "sin_asignar", "repetidas", "desconocidas", "sin_nombre", "nombres_largos", "por_explorador"}


def _valor(v) -> str:
    if isinstance(v, bool):
        return "sí" if v else "no"
    if isinstance(v, float):
        return f"{v:.0%}" if 0 <= v <= 1 else f"{v:.2f}"
    if isinstance(v, dict):
        return "; ".join(f"{nombre_participante(str(k))}: {_valor(x)}" for k, x in v.items())
    if isinstance(v, list):
        return ", ".join(_valor(x) for x in v) or "—"
    return str(v)


def metricas_legibles(run: Ejecucion) -> list[dict]:
    """[{fase, filas: [(nombre, valor)]}] en el orden de las fases."""
    todas = run.leer("metricas.json") if run.existe("metricas.json") else {}
    salida, sin_base = [], encuadre.sin_linea_base(run)
    for clave, nombre, _ in FASES:
        if not (m := todas.get(clave)):
            continue
        filas = [(METRICA.get(k, k.replace("_", " ").capitalize()), _valor(v)) for k, v in m.items()
                 if k not in OCULTAS and not (sin_base and k in ("nuevos", "novedad", "nuevas_frente_a_linea_base"))]
        salida.append({"fase": nombre, "clave": clave, "filas": filas})
    return salida


# --- resultados ------------------------------------------------------------------------------------------
def _opciones_exploradores(run: Ejecucion) -> dict[str, dict]:
    salida = {}
    for e in ("E1", "E2", "E3"):
        if run.existe(f"faseA/{e}.json"):
            for o in run.leer(f"faseA/{e}.json").get("options", []):
                salida[f"{e}:{o.get('id')}"] = {**o, "explorador": nombre_participante(e)}
    return salida


def explicaciones(run: Ejecucion, limite: int = 320) -> dict[str, str]:
    """Explicación breve de cada grupo (para el globo de la cartera): la descripción
    de su primera opción, recortada, y cuántas variantes más reúne."""
    grupos = run.leer("grupos.json") if run.existe("grupos.json") else {}
    opciones = _opciones_exploradores(run)
    salida = {}
    for gid, g in grupos.items():
        descripciones = [d for d in (opciones.get(m, {}).get("description", "").strip()
                                     for m in g.get("members", [])) if d]
        if not descripciones:
            continue
        texto = descripciones[0]
        if len(texto) > limite:
            texto = texto[:limite].rsplit(" ", 1)[0] + "…"
        if len(descripciones) > 1:
            n = len(descripciones) - 1
            texto += f" (Reúne {n} variante{'s' if n > 1 else ''} más.)"
        salida[gid] = texto
    return salida


def resultados(run: Ejecucion) -> dict:
    """Tabla de grupos por nombre con puntuaciones, novedad, desacuerdos y detalle."""
    grupos = run.leer("grupos.json") if run.existe("grupos.json") else {}
    ranking = run.leer("ranking.json") if run.existe("ranking.json") else []
    cartera = run.leer("cartera.json") if run.existe("cartera.json") else {"seleccion": [], "archivo": []}
    en_cartera = {s["id"]: ORIGEN_CARTERA.get(s["origen"], s["origen"]) for s in cartera["seleccion"]}
    opciones = _opciones_exploradores(run)
    notas: dict[str, list[str]] = {}
    for s in ("S1", "S2", "S3"):
        if run.existe(f"criba/{s}.json"):
            for a in run.leer(f"criba/{s}.json").get("assessments", []):
                partes = [x for x in (a.get("note"), f"Rescate: {a['rescue']}" if a.get("rescue") else "",
                                      f"Voto fatal: {a.get('fatal_reason') or a.get('fatal')}" if a.get("fatal") else "") if x]
                if partes:
                    notas.setdefault(a["id"], []).append(f"{nombre_participante(s)}: " + " · ".join(map(str, partes)))
    criterios = list(ranking[0]["med"]) if ranking else []
    filas = []
    vistos = set()
    for pos, f in enumerate(ranking, 1):
        g = grupos.get(f["id"], {})
        vistos.add(f["id"])
        filas.append({
            "pos": pos, "id": f["id"], "nombre": f["name"], "etapa": f.get("stage", ""), "total": f["tot"],
            "medianas": [f["med"].get(c) for c in criterios], "desacuerdo": [CRITERIO.get(c, c) for c in f.get("dis", [])],
            "nuevo": f.get("new", False), "ia": f.get("ai", False), "cartera": en_cartera.get(f["id"]),
            "miembros": [{"nombre": opciones.get(m, {}).get("name", "Opción sin nombre"),
                          "descripcion": opciones.get(m, {}).get("description", ""),
                          "explorador": opciones.get(m, {}).get("explorador", "")} for m in g.get("members", [])],
            "notas": notas.get(f["id"], []),
        })
    for gid, g in grupos.items():      # antes de la criba, o grupos eliminados
        if gid not in vistos:
            filas.append({"pos": None, "id": gid, "nombre": g["name"], "etapa": "", "total": None, "medianas": [],
                          "desacuerdo": [], "nuevo": not g.get("baseline", False), "ia": False, "cartera": None,
                          "miembros": [{"nombre": opciones.get(m, {}).get("name", "Opción sin nombre"),
                                        "descripcion": opciones.get(m, {}).get("description", ""),
                                        "explorador": opciones.get(m, {}).get("explorador", "")} for m in g.get("members", [])],
                          "notas": notas.get(gid, [])})
    eliminadas = run.leer("criba/eliminadas.json") if run.existe("criba/eliminadas.json") else []
    nuevas = run.leer("criba/opciones_nuevas.json") if run.existe("criba/opciones_nuevas.json") else []
    return {"criterios": [CRITERIO.get(c, c) for c in criterios], "filas": filas,
            "eliminadas": eliminadas, "nuevas": [{**o, "propuesta_por": nombre_participante(o.get("propuesta_por", ""))}
                                                 for o in nuevas],
            "archivo": cartera["archivo"], "sin_grupos": not grupos,
            "opciones_sueltas": [] if grupos else list(opciones.values())}


# --- propuesta final y su porqué --------------------------------------------------------------------
def _marcar_citas(texto: str, tramos: dict[int, tuple[int, int, str, str]]) -> str:
    """Resalta cada cita localizada en el Markdown antes de pasarlo a HTML. Los
    marcadores son caracteres de uso privado que sobreviven a ``md_a_html``; una cita
    de varias líneas solo lleva un ancla al principio, para no romper la estructura."""
    inicios: dict[int, list[str]] = {}
    finales: dict[int, list[str]] = {}
    for n, (a, b, _, _) in tramos.items():
        inicios.setdefault(a, []).append(f"\ue000{n}\ue001")
        if "\n" not in texto[a:b]:
            finales.setdefault(b, []).append(f"\ue002{n}\ue003")
    salida, previo = [], 0
    for pos in sorted(set(inicios) | set(finales)):
        salida += [texto[previo:pos], *finales.get(pos, []), *inicios.get(pos, [])]
        previo = pos
    cuerpo = md_a_html("".join(salida) + texto[previo:])

    def inicio(m):
        n = int(m[1])
        _, _, icono, tipo = tramos[n]
        cerrada = f"\ue002{n}\ue003" in cuerpo
        return (f'<mark id="af{n}" title="{html.escape(tipo, quote=True)}">{icono} ' if cerrada
                else f'<a id="af{n}" class="ancla" title="{html.escape(tipo, quote=True)}">{icono}</a> ')
    cuerpo = re.sub("\ue000(\\d+)\ue001", inicio, cuerpo)
    return re.sub("\ue002\\d+\ue003", "</mark>", cuerpo)


def _respaldo(c: dict, registro: dict) -> tuple[str, str, str]:
    """(icono, tipo, estado de la fuente). 🔗 solo si el motor encontró el fragmento en la
    página; una «fuente» sin comprobar cuenta como razonamiento sin respaldo (addendum §2)."""
    if c.get("type") != "source":
        icono, tipo = RESPALDO.get(c.get("type"), ("•", c.get("type", "")))
        return icono, tipo, ""
    e = registro.get(F.clave(c["url"], c.get("fragment") or "")) if c.get("url") else None
    if e and e["estado"] == F.VERIFICADA and c.get("fragment"):
        return *RESPALDO["source"], ESTADO_FUENTE[F.VERIFICADA]
    estado = (ESTADO_FUENTE.get(e["estado"], e["estado"]) if e else
              "no está en el registro de fuentes" if c.get("url") else "sin URL")
    return "🧠", "Fuente sin comprobar: cuenta como razonamiento", estado


def propuesta(run: Ejecucion) -> dict | None:
    """El entregable (adoptado o el último) con sus afirmaciones, su respaldo, la
    cita literal y la primera versión en la que aparece cada una."""
    b = run.estado.get("fase_b", {})
    versiones = b.get("versiones", [])
    if not versiones:
        return None
    nombre = b.get("version_adoptada") or versiones[-1]["nombre"]
    version = next(v for v in versiones if v["nombre"] == nombre)
    texto = run.leer(version["ruta"])
    indice = versiones.index(version)

    # Solo valen las afirmaciones extraídas de esta misma versión; si no las hay, se
    # muestran las de la última anterior con un aviso destacado.
    claims, de_version = [], None
    for v in reversed(versiones[: indice + 1]):
        ruta = f"faseB/ciclo_{v['ciclo']}/verificador_claims_{v['nombre']}.json"
        if run.existe(ruta):
            claims, de_version = run.leer(ruta).get("claims", []), v["nombre"]
            break

    registro = run.leer("fuentes.json") if run.existe("fuentes.json") else {}
    textos = [(v["nombre"], v["ciclo"], v["paso"], run.leer(v["ruta"])) for v in versiones[: indice + 1]
              if run.existe(v["ruta"])]
    tramos, salida = {}, []
    for i, c in enumerate(claims, 1):
        cita = c.get("quote") or ""
        icono, tipo, estado_fuente = _respaldo(c, registro)
        tramo = citas.localizar(cita, texto) if cita else None
        if tramo:
            tramos[i] = (*tramo, icono, tipo)
        origen = next((f"{n} (ciclo {ci}, {'construcción' if p == 'constructor' else 'corrección'})"
                       for n, ci, p, t in textos if cita and citas.localizar(cita, t)), None)
        url = c.get("url") or ""
        if not re.match(r"https?://", url):   # nada de javascript: ni rutas raras en los enlaces
            url = ""
        salida.append({"n": i, "texto": c.get("text", ""), "cita": cita, "localizada": bool(tramo),
                       "icono": icono, "tipo": tipo,
                       "solidez": ("" if c.get("type") == "position" else SOLIDEZ.get(c.get("strength"), c.get("strength") or "")),
                       "repeticiones": c.get("repeats", 1),
                       "solidez_modelo": SOLIDEZ.get(c.get("model_strength"), c.get("model_strength", "")),
                       "url": url, "fragmento": c.get("fragment", ""), "premisas": c.get("premises", []),
                       "nota": c.get("note", ""), "estado_fuente": estado_fuente,
                       "origen": origen or ("sin cita literal" if not cita else "la cita no está en ninguna versión"),
                       "marcada": bool(tramo)})
    aviso = None
    if de_version is None:
        aviso = f"El verificador todavía no ha extraído las afirmaciones de la versión {nombre}."
    elif de_version != nombre:
        aviso = (f"Las afirmaciones son de la versión {de_version}, no de la {nombre} que se muestra: "
                 "algunas pueden no aplicar ya. Falta extraerlas de esta versión.")
    sin_localizar = sum(not a["localizada"] for a in salida)
    return {"version": nombre, "adoptada": bool(b.get("version_adoptada")), "html": _marcar_citas(texto, tramos),
            "afirmaciones": salida, "afirmaciones_de": de_version, "aviso": aviso, "sin_localizar": sin_localizar}
