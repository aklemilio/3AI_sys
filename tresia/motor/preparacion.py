"""Fase 0, «Preparar la idea» (PROPUESTA-SSB131).

Antes del consejo, una persona conversa con **un** modelo en la nube (el entrevistador)
para construir su idea sin encasillarla: primero la abre (qué busca, qué caminos distintos
podría tomar) y después separa lo **fijo** (el consejo lo respeta), la **apuesta actual** (la
compara con alternativas) y lo **abierto** (le toca explorarlo). El resultado es la **ficha de la idea**, de una página, que rellena la
ficha del encargo sin otra llamada a un modelo.

Reglas:
- El modelo propone y el motor decide: el modelo valora cada apartado; un apartado solo
  cuenta como suficiente si el motor localiza la cita literal de la persona. Si la idea
  está lista lo calcula ``preparacion_lista`` con una regla fija.
- «No lo sé» es una respuesta válida: el apartado queda como desconocido declarado, que el
  consejo tendrá que probar.
- «Que lo explore el consejo» también: el apartado queda abierto y el motor conserva el punto.
- Lo que la persona pide al consejo se conserva con sus palabras exactas.
- Lo que sale de un ejemplo del entrevistador se marca como sugerido, no como un hecho.
- No se insiste: como mucho dos preguntas por apartado en toda la entrevista.
- Como máximo tres preguntas por turno, ancladas en lo que dijo la persona.
- Solo modelos en la nube; nunca el servidor propio. Antes de enviar, cada mensaje pasa por
  las reglas fijas de la anonimización (sin modelo, en el PC): correos, teléfonos, documentos,
  historias, direcciones y profesionales se tapan.

Una idea no es una ejecución: vive en su propia carpeta y puede lanzar varias.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from pathlib import Path

from tresia import papeles
from tresia.adaptadores import Adaptador, AdaptadorError
from tresia.calculo import citas, esquemas
from tresia.calculo.limpieza_json import INSTRUCCION_REINTENTO, JSONIrrecuperable, extraer_json
from tresia.motor.ejecucion import TIPOS_ENCARGO, Ejecucion, _ahora, _escribir_atomico, _slug

PAPEL = "interviewer"
MAX_PREGUNTAS = 3
MAX_VECES = 2              # preguntas sobre un mismo apartado en toda la entrevista
MAX_CAMINOS = 5            # caminos nuevos por turno
MIN_SUPUESTOS = 3
MAX_REINTENTOS = 1

# --- apartados ---------------------------------------------------------------------------
# (id, nombre visible, qué significa para el modelo). El id viaja al modelo tal cual.
COMUNES = [
    ("problema", "Problema y usuario",
     "Who has the problem, how much it hurts them, and how they solve it today."),
    ("propuesta", "Propuesta o hipótesis central",
     "What is proposed and why it would be better than what people do today."),
    ("supuestos", "Supuestos críticos",
     "The 3 to 5 things that must be true for the idea to work, each with what would show it is false."),
    ("restricciones", "Restricciones",
     "What is fixed: what any solution must respect because the person will not change it or nobody can. "
     "A present circumstance that could change is a bet, not a constraint."),
    ("exito", "Criterio de éxito",
     "Which metric or result would show that the idea works."),
    ("fuera_de_alcance", "Fuera de alcance",
     "What the person does not want discussed or changed."),
    ("ya_probado", "Lo que ya se probó o se descartó",
     "What was already tried or ruled out, and with what result."),
]
# En algunos tipos, un apartado común se entiende de otra manera.
COMUNES_POR_TIPO = {
    "explorar": {
        "problema": ("Situación y a quién afecta",
                     "The situation that is not solved, whom it affects and how it is handled today."),
        "propuesta": ("Qué quiere averiguar",
                      "What the person suspects or wants to find out, and why the answers so far are not enough."),
        "supuestos": ("Supuestos de partida",
                      "The 3 to 5 beliefs the question rests on (for example, that a diagnosis is right), "
                      "each with what would show it is false."),
        "exito": ("Qué cuenta como respuesta útil",
                  "What result of the research would be useful: a list of hypotheses, whom to consult, a trial..."),
    },
}
POR_TIPO = {
    "mejorar": [
        ("destinatarios", "Para quién es el documento", "Who will read the document and what they already know."),
        ("efecto", "Qué debe provocar", "What decision or effect the document must produce in its readers."),
    ],
    "explorar": [
        ("historia", "Historia de la situación", "How the situation evolved, with the key facts and results so far."),
        ("especialidades", "Especialidades que deberían opinar",
         "Which kinds of experts should evaluate the options, and which of them were already consulted. "
         "Write one kind of expert per line, as «Expert: why», never several on the same line."),
    ],
    # Definidos para cuando existan estos tipos de encargo (PROPUESTA-H14, aparcados).
    "validar": [
        ("alternativas", "Alternativas actuales o competencia", "What people use instead today, and who else offers it."),
        ("primer_paso", "Primer paso posible", "The first small step that could be taken to test the idea."),
        ("especialidades", "Expertos que deberían opinar",
         "Which kinds of experts should review this idea (market, legal, money, the people who would use it...). "
         "Write one kind of expert per line, as «Expert: what to look at», never several on the same line."),
    ],
    "estudiar": [
        ("preocupacion", "Qué preocupa", "What worries the person about the document."),
        ("puntos_de_vista", "Desde qué puntos de vista", "From which points of view the document should be studied."),
    ],
}
NUCLEO = ("problema", "propuesta", "supuestos")       # sin ellos la idea no está lista

FALTA, VAGO, SUFICIENTE, DESCONOCIDO, NO_APLICA = "falta", "vago", "suficiente", "desconocido", "no_aplica"
ABIERTO = "abierto"
ESTADO_LEGIBLE = {FALTA: "falta", VAGO: "vago", SUFICIENTE: "suficiente",
                  DESCONOCIDO: "desconocido (declarado)", NO_APLICA: "no aplica", ABIERTO: "abierto: lo explora el consejo"}
_DEL_MODELO = {"missing": FALTA, "vague": VAGO, "sufficient": SUFICIENTE, "open": ABIERTO}
_AL_MODELO = {FALTA: "missing", VAGO: "vague", SUFICIENTE: "sufficient",
              DESCONOCIDO: "unknown", NO_APLICA: "not_applicable", ABIERTO: "open"}
CERRADOS = (SUFICIENTE, DESCONOCIDO, NO_APLICA, ABIERTO)       # no se pregunta más por ellos

LISTA, CON_HUECOS, NO_LISTA = "lista", "lista_con_huecos", "no_lista"
LISTA_LEGIBLE = {LISTA: "Lista", CON_HUECOS: "Lista con huecos", NO_LISTA: "No lista"}

NO_SE, NO_APLICA_RESPUESTA, QUE_EXPLORE = "__no_se__", "__no_aplica__", "__explorar__"

AVISO_PRIVACIDAD = ("Lo que escribas aquí se envía a un modelo en la nube. No escribas nombres de personas "
                    "ni datos que las identifiquen. Correos, teléfonos, documentos, direcciones y nombres de "
                    "profesionales se tapan antes de enviar.")


# «Validar una idea» se lanza como investigación de un caso no médico: busca en la web, la revisan
# expertos y se comprueban las fuentes (decisión del dueño, 30 dic 2026; antes, «Mejorar un documento»).
TIPOS_PREPARACION = {"validar": "Validar una idea", **TIPOS_ENCARGO}
TIPO_DE_EJECUCION = {"validar": "explorar"}


def tipos_disponibles() -> dict[str, str]:
    """Los tipos que se pueden preparar hoy."""
    return dict(TIPOS_PREPARACION)


def se_abre(tipo: str) -> bool:
    """¿La entrevista abre la idea antes de concretarla? Un documento por mejorar ya tiene forma."""
    return tipo != "mejorar"


def tipo_de_ejecucion(tipo: str) -> str:
    """El tipo de encargo con el que se lanza al consejo una idea de este tipo."""
    return TIPO_DE_EJECUCION.get(tipo, tipo)


def apartados(tipo: str) -> list[dict]:
    if tipo not in POR_TIPO:
        raise ValueError(f"Tipo de encargo desconocido: «{tipo}».")
    cambios = COMUNES_POR_TIPO.get(tipo, {})
    salida = []
    for id_, nombre, sentido in COMUNES:
        nombre, sentido = cambios.get(id_, (nombre, sentido))
        salida.append({"id": id_, "nombre": nombre, "sentido": sentido, "nucleo": id_ in NUCLEO})
    salida += [{"id": i, "nombre": n, "sentido": s, "nucleo": False} for i, n, s in POR_TIPO[tipo]]
    return salida


# --- privacidad ----------------------------------------------------------------------------
_TIPOS_TAPADOS = {"correo": "correo", "telefono": "teléfono", "documento": "documento", "historia": "historia",
                  "direccion": "dirección", "profesional": "profesional"}


def tapar(texto: str) -> tuple[str, list[str]]:
    """Las reglas fijas de la anonimización, sin modelo. Las fechas no se tapan: en una idea
    suelen ser plazos, no datos de una persona."""
    from tresia.motor.anonimizacion import detectar_con_reglas
    tapados = []
    for h in sorted(detectar_con_reglas(texto), key=lambda h: -len(h["texto"])):
        if h["tipo"] in _TIPOS_TAPADOS and h["texto"] in texto:
            texto = texto.replace(h["texto"], f"[{_TIPOS_TAPADOS[h['tipo']]}]")
            tapados.append(_TIPOS_TAPADOS[h["tipo"]])
    return texto, tapados


# --- la idea en disco ------------------------------------------------------------------------
class Idea:
    """Una carpeta por idea con ``idea.json`` (estado y conversación), los prompts y las
    respuestas brutas del entrevistador, y la ficha aprobada (``ficha_idea.json`` y ``.md``)."""

    def __init__(self, carpeta: Path):
        self.carpeta = Path(carpeta)
        self.estado = json.loads((self.carpeta / "idea.json").read_text(encoding="utf-8"))
        self.cerrojo = threading.RLock()
        for a in apartados(self.tipo):       # ideas empezadas antes de que existiera un apartado
            self.estado["apartados"].setdefault(a["id"], {
                "estado": NO_APLICA if self.estado["fase"] == "aprobada" else FALTA, "cita": "", "nota": ""})
        for clave, vacio in (("caminos", []), ("veces", {}), ("sugeridos", [])):
            self.estado.setdefault(clave, vacio)

    @classmethod
    def crear(cls, base: Path, texto: str, tipo: str = "validar", nivel: str = "normal",
              entrevistador: str = "") -> "Idea":
        texto = (texto or "").strip()
        if not texto:
            raise ValueError("Escribe tu idea para empezar.")
        if tipo not in tipos_disponibles():
            raise ValueError(f"Tipo de encargo no disponible: «{tipo}».")
        from datetime import datetime
        carpeta = Path(base) / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}_{_slug(texto[:60])}"
        base_nombre, n = carpeta.name, 2
        while carpeta.exists():              # dos ideas iguales en el mismo segundo
            carpeta, n = carpeta.with_name(f"{base_nombre}-{n}"), n + 1
        carpeta.mkdir(parents=True, exist_ok=False)
        enviado, tapados = tapar(texto)
        estado = {
            "creada": _ahora(), "actualizada": _ahora(), "tipo_encargo": tipo, "nivel": nivel,
            "entrevistador": entrevistador,      # del catálogo; vacío = el del nivel
            "fase": "conversando",          # conversando | aprobada
            "apartados": {a["id"]: {"estado": FALTA, "cita": "", "nota": ""} for a in apartados(tipo)},
            "mensajes": [{"quien": "persona", "texto": enviado, "fecha": _ahora()}],
            "preguntas": [], "borrador": {}, "turnos": 0, "turno_pendiente": True, "avisos": [], "decisiones": [], "lanzamientos": [],
        }
        if tapados:
            estado["avisos"].append(_aviso_tapados(tapados))
        _escribir_atomico(carpeta / "idea.json", json.dumps(estado, ensure_ascii=False, indent=1))
        return cls(carpeta)

    @classmethod
    def abrir(cls, carpeta: Path) -> "Idea":
        return cls(carpeta)

    def guardar(self) -> None:
        with self.cerrojo:
            self.estado["actualizada"] = _ahora()
            _escribir_atomico(self.carpeta / "idea.json", json.dumps(self.estado, ensure_ascii=False, indent=1))

    def escribir(self, relativa: str, contenido) -> None:
        texto = contenido if isinstance(contenido, str) else json.dumps(contenido, ensure_ascii=False, indent=1)
        _escribir_atomico(self.carpeta / relativa, texto)

    def leer(self, relativa: str):
        texto = (self.carpeta / relativa).read_text(encoding="utf-8")
        return json.loads(texto) if relativa.endswith(".json") else texto

    @property
    def tipo(self) -> str:
        return self.estado["tipo_encargo"]

    def texto_de_la_persona(self) -> str:
        return "\n\n".join(m.get("propio", m["texto"]) for m in self.estado["mensajes"] if m["quien"] == "persona")

    def texto_inicial(self) -> str:
        return self.estado["mensajes"][0]["texto"]

    def decidir(self, tipo: str, contenido: dict) -> None:
        self.estado["decisiones"].append({"fecha": _ahora(), "tipo": tipo, **contenido})


def _aviso_tapados(tapados: list[str]) -> dict:
    return {"fecha": _ahora(), "texto": f"Se taparon {len(tapados)} datos antes de enviar ({', '.join(sorted(set(tapados)))})."}


# --- turno del entrevistador ---------------------------------------------------------------
_TIPO_EN_INGLES = {"validar": "validate an idea: a council will research it on the web and experts will review it", "mejorar": "improve an existing document",
                   "explorar": "explore options for an unsolved problem"}

def componer_turno(idea: Idea) -> str:
    estado = idea.estado
    entradas = {
        "request_type": f"{estado['tipo_encargo']} ({_TIPO_EN_INGLES[estado['tipo_encargo']]})",
        "opening": "true" if se_abre(idea.tipo) else "false",
        "sections": [{"id": a["id"], "meaning": a["sentido"], "core": a["nucleo"],
                      "times_asked": estado["veces"].get(a["id"], 0),
                      "current_status": _AL_MODELO[estado["apartados"][a["id"]]["estado"]]}
                     for a in apartados(idea.tipo)],
        "conversation": [{"from": "person" if m["quien"] == "persona" else "interviewer", "text": m["texto"]}
                         for m in estado["mensajes"]],
        "paths_shown": [{"name": c["nombre"], "changes": c["cambia"], "marked_by_person": c["elegido"]}
                        for c in estado["caminos"]] or "(none yet)",
        "current_draft": estado["borrador"] or "(none yet)",
    }
    return papeles.componer_ficha(PAPEL, entradas, "turn")


@dataclass
class ResultadoTurno:
    ok: bool
    errores: list[str] = field(default_factory=list)
    reintento: str | None = None       # instrucción para reintentar, si queda
    descartadas: list[str] = field(default_factory=list)


def recibir_turno(idea: Idea, texto: str) -> ResultadoTurno:
    """Valida la respuesta del entrevistador y aplica las reglas del motor."""
    with idea.cerrojo:
        n = idea.estado["turnos"] + 1
        intento = idea.estado.setdefault("intentos", 0) + 1
        idea.estado["intentos"] = intento
        # Un turno que se vuelve a pedir no pisa las respuestas anteriores.
        k = len(list((idea.carpeta / "respuestas").glob(f"turno{n}_intento*.txt"))) + 1
        idea.escribir(f"respuestas/turno{n}_intento{k}.txt", texto)
        try:
            datos = extraer_json(texto)
            errores = esquemas.errores(papeles.esquema_de(PAPEL), datos)
        except JSONIrrecuperable as e:
            datos, errores = None, [str(e)]
        if errores:
            idea.guardar()
            if intento <= MAX_REINTENTOS:
                detalle = "\n".join(f"- {e}" for e in errores[:10])
                return ResultadoTurno(False, errores, f"{INSTRUCCION_REINTENTO}\n\nProblems found:\n{detalle}\n")
            return ResultadoTurno(False, errores)
        descartadas = _aplicar(idea, datos)
        idea.estado["turnos"], idea.estado["intentos"], idea.estado["turno_pendiente"] = n, 0, False
        idea.guardar()
        return ResultadoTurno(True, descartadas=descartadas)


def _aplicar(idea: Idea, datos: dict) -> list[str]:
    estado, persona = idea.estado, idea.texto_de_la_persona()
    validos = {a["id"] for a in apartados(idea.tipo)}
    for s in datos.get("sections", []):
        if s["id"] not in validos:
            continue
        actual = estado["apartados"][s["id"]]
        if s["status"] not in _DEL_MODELO:
            continue                  # «unknown» y «not_applicable» solo los declara la persona
        nuevo = _DEL_MODELO[s["status"]]
        cita = (s.get("quote") or "").strip()
        if nuevo in (SUFICIENTE, ABIERTO) and not citas.localizar(cita, persona):
            nuevo = VAGO              # sin cita de la persona no hay «suficiente» ni «abierto»
        if actual["estado"] in (DESCONOCIDO, NO_APLICA, ABIERTO) and nuevo not in (SUFICIENTE, ABIERTO):
            continue                  # lo declarado por la persona solo cambia con una respuesta clara
        actual.update(estado=nuevo, cita=cita if nuevo in (SUFICIENTE, ABIERTO) else "", nota=(s.get("note") or "").strip())

    preguntas, descartadas, vistos = [], [], set()
    for q in datos.get("questions", []):
        motivo = _motivo_para_descartar(q, estado, persona, validos, vistos)
        if motivo:
            descartadas.append(f"{q.get('question', '')[:80]} — {motivo}")
            continue
        vistos.add(q["section"])
        preguntas.append({"id": f"t{estado['turnos'] + 1}p{len(preguntas) + 1}", "apartado": q["section"],
                          "pregunta": q["question"].strip(), "por_que": q["why"].strip(),
                          "ejemplos": [x.strip() for x in q["examples"][:3]], "ancla": (q.get("anchor") or "").strip(),
                          "abierta": (q.get("open_as") or "").strip()})
        estado["veces"][q["section"]] = estado["veces"].get(q["section"], 0) + 1
        if len(preguntas) == MAX_PREGUNTAS:
            break
    estado["preguntas"] = preguntas
    estado["borrador"] = _fundir_borrador(idea, datos)
    if se_abre(idea.tipo):
        ya = {citas.normalizar(c["nombre"]) for c in estado["caminos"]}
        for c in (datos.get("paths") or [])[:MAX_CAMINOS]:
            if citas.normalizar(c["name"]) not in ya:
                ya.add(citas.normalizar(c["name"]))
                estado["caminos"].append({"id": f"C{len(estado['caminos']) + 1}", "nombre": c["name"].strip(),
                                          "cambia": c["changes"].strip(), "elegido": False})
    if preguntas:
        texto = "\n".join(f"{i}. {p['pregunta']}" for i, p in enumerate(preguntas, 1))
        estado["mensajes"].append({"quien": "entrevistador", "texto": texto, "fecha": _ahora()})
    if descartadas:
        estado["avisos"].append({"fecha": _ahora(), "texto": f"El motor descartó {len(descartadas)} preguntas: "
                                                             + "; ".join(descartadas)})
    return descartadas


def _anadir(lista: list[str], textos) -> list[str]:
    """Añade los textos que aún no están (sin contar mayúsculas ni espacios)."""
    ya = {citas.normalizar(x) for x in lista}
    for t in textos:
        if (t := " ".join((t or "").split())) and citas.normalizar(t) not in ya:
            ya.add(citas.normalizar(t))
            lista.append(t)
    return lista


def _fundir_borrador(idea: Idea, datos: dict) -> dict:
    """El borrador nuevo del modelo, sin que pueda perder lo que el motor conserva: los puntos
    abiertos y lo que la persona pide al consejo, con sus palabras."""
    antes, persona = idea.estado["borrador"] or {}, idea.texto_de_la_persona()
    nuevo = dict(datos.get("draft") or antes)
    nuevo["open"] = _anadir(list(antes.get("open") or []), nuevo.get("open") or [])
    pedido = antes.get("request") or ""
    if not antes.get("request_edited"):
        for c in datos.get("request_quotes") or []:
            if (sitio := citas.localizar(c, persona)):
                literal = " ".join(persona[slice(*sitio)].split())
                if citas.normalizar(literal) not in citas.normalizar(pedido):
                    pedido = f"{pedido}\n{literal}".strip()
    nuevo["request"], nuevo["request_edited"] = pedido, bool(antes.get("request_edited"))
    for lista, marca in (("bets", "suggested"), ("assumptions", "proposed")):
        nuevo[lista] = [{**x, marca: bool(x.get(marca)) or _es_sugerido(idea, x["text"])} for x in nuevo.get(lista) or []]
    return nuevo


def _ejemplos(idea: Idea) -> list[str]:
    """Todos los ejemplos que ha dado el entrevistador, leídos de sus respuestas."""
    salida = []
    for f in sorted((idea.carpeta / "respuestas").glob("turno*.txt")):
        try:
            preguntas = extraer_json(f.read_text(encoding="utf-8")).get("questions") or []
        except (JSONIrrecuperable, AttributeError):
            continue
        for q in preguntas:
            if isinstance(q, dict):
                salida += [x for x in [*(q.get("examples") or []), q.get("example")] if isinstance(x, str)]
    return salida


def _viene_de_ejemplo(texto: str, ejemplos: list[str]) -> bool:
    """¿La respuesta es un ejemplo del entrevistador, o un trozo suyo, copiado?"""
    t = citas.normalizar(texto).strip(" .;:,«»\"'")
    return len(t) >= 12 and any(t in citas.normalizar(e) for e in ejemplos)


def _es_sugerido(idea: Idea, texto: str) -> bool:
    t = citas.normalizar(texto)
    return any(citas.normalizar(s).strip(" .;:,«»\"'") in t for s in idea.estado["sugeridos"])


def _motivo_para_descartar(q: dict, estado: dict, persona: str, validos: set, vistos: set) -> str:
    if q["section"] not in validos:
        return "apartado desconocido"
    if estado["apartados"][q["section"]]["estado"] in CERRADOS:
        return "el apartado ya está cerrado"
    if estado["veces"].get(q["section"], 0) >= MAX_VECES:
        return f"ya se preguntó {MAX_VECES} veces por ese apartado"
    if q["section"] in vistos:
        return "segunda pregunta sobre el mismo apartado"
    ancla = (q.get("anchor") or "").strip()
    if ancla and not citas.localizar(ancla, persona):
        return "el ancla no está en lo que dijo la persona"
    if not ancla and estado["apartados"][q["section"]]["estado"] != FALTA:
        return "pregunta genérica: no se apoya en nada de lo dicho"
    return ""


def ejecutar_turno(idea: Idea, adaptador: Adaptador) -> ResultadoTurno:
    """Prepara el turno, llama al entrevistador y procesa la respuesta (un reintento).
    Las CLI no recuerdan la conversación: cada turno lleva el estado completo."""
    if idea.estado["fase"] != "conversando":
        raise ValueError("La ficha de la idea ya está aprobada.")
    if adaptador.local:
        raise ValueError("La preparación de la idea usa solo modelos en la nube.")
    idea.estado["intentos"] = 0           # volver a pedir el turno da otra vez un reintento
    prompt = componer_turno(idea)
    n = idea.estado["turnos"] + 1
    idea.escribir(f"prompts/turno{n}.md", prompt)
    enviar = prompt
    while True:
        try:
            r = adaptador.llamar(enviar)
        except AdaptadorError as e:
            _registrar_llamada(idea, n, None, str(e))
            return ResultadoTurno(False, [f"El entrevistador no respondió: {e}"])
        _registrar_llamada(idea, n, r.segundos)
        res = recibir_turno(idea, r.texto)
        if res.ok or not res.reintento:
            return res
        enviar = f"{prompt}\n\n---\nYour previous answer:\n{r.texto[:20000]}\n\n---\n{res.reintento}"


def _registrar_llamada(idea: Idea, turno: int, segundos: float | None, error: str = "") -> None:
    linea = {"fecha": _ahora(), "turno": turno, "segundos": segundos, **({"error": error} if error else {})}
    with open(idea.carpeta / "llamadas.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(linea, ensure_ascii=False) + "\n")


# --- respuestas de la persona ----------------------------------------------------------------
def responder(idea: Idea, respuestas: dict[str, str] | None = None, libre: str = "", caminos=()) -> None:
    """La persona contesta las preguntas del turno. Cada respuesta es un texto, ``QUE_EXPLORE``,
    ``NO_SE`` o ``NO_APLICA_RESPUESTA``; ``libre`` es lo que quiera añadir aparte y ``caminos``,
    los identificadores de los que le interesan."""
    if idea.estado["fase"] != "conversando":
        raise ValueError("La ficha de la idea ya está aprobada.")
    respuestas = {k: (v or "").strip() for k, v in (respuestas or {}).items()}
    preguntas = {p["id"]: p for p in idea.estado["preguntas"]}
    lineas, propio, tapados, abiertos, sugeridos = [], [], [], [], []
    ejemplos = _ejemplos(idea)
    for qid, valor in respuestas.items():
        p = preguntas.get(qid)
        if not p or not valor:
            continue
        apartado = idea.estado["apartados"][p["apartado"]]
        if valor == NO_SE:
            apartado.update(estado=DESCONOCIDO, cita="", nota="La persona no lo sabe: queda como supuesto a probar.")
            lineas.append(f"«{p['pregunta']}» — No lo sé.")
        elif valor == QUE_EXPLORE:
            apartado.update(estado=ABIERTO, cita="", nota="")
            abiertos.append(p.get("abierta") or p["pregunta"])
            lineas.append(f"«{p['pregunta']}» — Que lo explore el consejo: queda abierto.")
        elif valor == NO_APLICA_RESPUESTA:
            if p["apartado"] in NUCLEO:
                raise ValueError(f"«{_nombre(idea, p['apartado'])}» siempre aplica: responde o di «No lo sé».")
            apartado.update(estado=NO_APLICA, cita="", nota="")
            lineas.append(f"«{p['pregunta']}» — No aplica.")
        else:
            texto, t = tapar(valor)
            tapados += t
            de_ejemplo = _viene_de_ejemplo(texto, ejemplos)
            if de_ejemplo:
                sugeridos.append(texto)
            lineas.append(f"«{p['pregunta']}» — {texto}" + (" (sale de un ejemplo del entrevistador)" if de_ejemplo else ""))
            propio.append(texto)
    elegidos = [c for c in idea.estado["caminos"] if c["id"] in set(caminos) and not c["elegido"]]
    if elegidos:
        lineas.append("Caminos que me interesa explorar: " + "; ".join(c["nombre"] for c in elegidos) + ".")
        abiertos += [f"Camino por explorar: {c['nombre']}. {c['cambia']}" for c in elegidos]
    if libre.strip():
        texto, t = tapar(libre.strip())
        tapados += t
        lineas.append(texto)
        propio.append(texto)
    if not lineas:
        raise ValueError("No hay nada que enviar: responde al menos una pregunta, marca un camino o escribe algo.")
    with idea.cerrojo:
        for c in elegidos:
            c["elegido"] = True
        _anadir(idea.estado["sugeridos"], sugeridos)
        _abrir_puntos(idea, abiertos)
        idea.estado["mensajes"].append({"quien": "persona", "texto": "\n".join(lineas),
                                        "propio": "\n\n".join(propio), "fecha": _ahora()})
        idea.estado["preguntas"], idea.estado["turno_pendiente"] = [], True
        if tapados:
            idea.estado["avisos"].append(_aviso_tapados(tapados))
        idea.guardar()


def _abrir_puntos(idea: Idea, textos: list[str]) -> None:
    b = idea.estado["borrador"] = dict(idea.estado["borrador"] or {})
    b["open"] = _anadir(list(b.get("open") or []), textos)


def dejar_abierto(idea: Idea, id_: str) -> None:
    """La persona deja un apartado entero para que lo explore el consejo, sin otra llamada."""
    if idea.estado["fase"] != "conversando":
        raise ValueError("La ficha de la idea ya está aprobada.")
    apartado = idea.estado["apartados"].get(id_)
    if not apartado or apartado["estado"] in CERRADOS:
        raise ValueError("Ese apartado no está pendiente.")
    with idea.cerrojo:
        _abrir_puntos(idea, [_nombre(idea, id_) + (f": {apartado['nota']}" if apartado["nota"] else "")])
        apartado.update(estado=ABIERTO, cita="", nota="")
        idea.estado["preguntas"] = [p for p in idea.estado["preguntas"] if p["apartado"] != id_]
        idea.decidir("dejar_abierto", {"apartado": id_})
        idea.guardar()


def rehacer(idea: Idea) -> Idea:
    """Otra entrevista desde el principio, con el texto original y lo que la persona ya respondió.
    La idea anterior no se toca. Lo que copió de un ejemplo entra marcado como sugerido."""
    propias = [t for m in idea.estado["mensajes"][1:] if m["quien"] == "persona" and (t := m.get("propio", m["texto"]).strip())]
    nueva = Idea.crear(idea.carpeta.parent, idea.texto_inicial(), idea.tipo, idea.estado.get("nivel", "normal"),
                       idea.estado.get("entrevistador", ""))
    ejemplos = _ejemplos(idea)
    trozos = [x for t in propias for x in t.split("\n\n") if _viene_de_ejemplo(x, ejemplos)]
    nueva.estado["sugeridos"] = _anadir(list(idea.estado["sugeridos"]), trozos)
    if propias:
        texto = "\n\n".join(propias)
        aviso = ("\n\n(Salió de un ejemplo del entrevistador: " + "; ".join(nueva.estado["sugeridos"]) + ")"
                 if nueva.estado["sugeridos"] else "")
        nueva.estado["mensajes"].append({"quien": "persona", "texto": f"Lo que ya respondí en una entrevista anterior:\n\n{texto}{aviso}",
                                         "propio": texto, "fecha": _ahora()})
    nueva.decidir("rehacer", {"desde": idea.carpeta.name})
    nueva.guardar()
    return nueva


def _nombre(idea: Idea, id_: str) -> str:
    return next(a["nombre"] for a in apartados(idea.tipo) if a["id"] == id_)


# --- ¿está lista? (lo decide el motor) ---------------------------------------------------------
def supuestos_con_prueba(borrador: dict) -> list[dict]:
    return [s for s in (borrador or {}).get("assumptions") or []
            if (s.get("text") or "").strip() and (s.get("falsified_if") or "").strip()]


def preparacion_lista(idea: Idea) -> tuple[str, list[str]]:
    """(estado, motivos). Lista: todo suficiente, abierto o declarado y al menos tres supuestos con su
    prueba de falsedad. Con huecos: el problema y la propuesta suficientes y los supuestos
    completos, aunque la persona haya dicho «No lo sé» sobre ellos (decisión del dueño, 28 dic
    2026); algo más vago o sin tratar. Si no, no lista."""
    est = {k: v["estado"] for k, v in idea.estado["apartados"].items()}
    motivos = []
    for a in apartados(idea.tipo):
        if est[a["id"]] not in CERRADOS:
            motivos.append(f"{a['nombre']}: {ESTADO_LEGIBLE[est[a['id']]]}")
    n = len(supuestos_con_prueba(idea.estado["borrador"]))
    if n < MIN_SUPUESTOS:
        motivos.append(f"Hay {n} supuestos con su prueba de falsedad; hacen falta al menos {MIN_SUPUESTOS}.")
    nucleo_ok = (est["problema"] in (SUFICIENTE, ABIERTO) and est["propuesta"] in (SUFICIENTE, ABIERTO)
                 and est["supuestos"] in (SUFICIENTE, DESCONOCIDO, ABIERTO) and n >= MIN_SUPUESTOS)
    if not motivos:
        return LISTA, []
    return (CON_HUECOS if nucleo_ok else NO_LISTA), motivos


# --- ficha de la idea -------------------------------------------------------------------------
def ficha_desde_borrador(idea: Idea) -> dict:
    """La ficha de la idea con las claves en español, para que la persona la edite."""
    b = idea.estado["borrador"] or {}
    lista = lambda xs: [x.strip() for x in xs or [] if x and x.strip()]  # noqa: E731
    desconocidos = [_nombre(idea, k) for k, v in idea.estado["apartados"].items() if v["estado"] == DESCONOCIDO]
    return {
        "titulo": (b.get("title") or "").strip(),
        "pedido": (b.get("request") or "").strip(),
        "problema": (b.get("problem") or "").strip(),
        "propuesta": (b.get("proposal") or "").strip(),
        "supuestos": [{"texto": s["text"].strip(), "falso_si": (s.get("falsified_if") or "").strip(),
                       "propuesto": bool(s.get("proposed"))} for s in b.get("assumptions") or [] if s.get("text")],
        "restricciones": lista(b.get("constraints")),
        "apuestas": [{"texto": x["text"].strip(), "sugerido": bool(x.get("suggested"))} for x in b.get("bets") or []
                     if (x.get("text") or "").strip()],
        "abierto": lista(b.get("open")),
        "exito": (b.get("success") or "").strip(),
        "fuera_de_alcance": lista(b.get("out_of_scope")),
        "ya_probado": lista(b.get("already_tried")),
        "adicionales": {k: v.strip() for k, v in (b.get("extra") or {}).items()
                        if k in {a["id"] for a in apartados(idea.tipo)} and v and v.strip()},
        "desconocidos": desconocidos,
        "texto_inicial": idea.texto_inicial() if se_abre(idea.tipo) else "",
    }


def guardar_ficha(idea: Idea, ficha: dict) -> None:
    """Los cambios de la persona en la ficha pasan al borrador vigente: el entrevistador los
    recibe en el turno siguiente. También aquí se tapan los datos personales."""
    if idea.estado["fase"] != "conversando":
        raise ValueError("La ficha de la idea ya está aprobada: vuelve a la conversación para cambiarla.")
    tapados: list[str] = []

    def limpio(v):
        if isinstance(v, str):
            texto, t = tapar(v.strip())
            tapados.extend(t)
            return texto
        if isinstance(v, list):
            return [x for x in map(limpio, v) if x]
        return {k: limpio(x) for k, x in v.items()}

    # Lo que propuso el entrevistador sigue marcado mientras la persona no lo reescriba.
    antes = idea.estado["borrador"] or {}
    actual = ficha_desde_borrador(idea)
    ficha = {**{k: actual[k] for k in ("pedido", "apuestas", "abierto")}, **ficha}
    sugeridas = {x["texto"] for x in actual["apuestas"] if x["sugerido"]}
    apuestas = [x["texto"] if isinstance(x, dict) else x for x in ficha["apuestas"] or []]
    pedido = limpio(ficha["pedido"] or "").replace("\r\n", "\n")
    propuestos = {s["text"].strip() for s in (idea.estado["borrador"] or {}).get("assumptions") or [] if s.get("proposed")}
    supuestos = [{"text": limpio(s["texto"]), "falsified_if": limpio(s.get("falso_si") or ""),
                  "proposed": s["texto"].strip() in propuestos}
                 for s in ficha.get("supuestos") or [] if (s.get("texto") or "").strip()]
    borrador = {
        "title": limpio(ficha.get("titulo") or ""), "problem": limpio(ficha.get("problema") or ""),
        "proposal": limpio(ficha.get("propuesta") or ""), "assumptions": supuestos,
        "request": pedido, "request_edited": bool(antes.get("request_edited")) or pedido != actual["pedido"],
        "bets": [{"text": limpio(x), "suggested": x.strip() in sugeridas} for x in apuestas if x.strip()],
        "open": limpio(ficha["abierto"] or []),
        "constraints": limpio(ficha.get("restricciones") or []), "success": limpio(ficha.get("exito") or ""),
        "out_of_scope": limpio(ficha.get("fuera_de_alcance") or []),
        "already_tried": limpio(ficha.get("ya_probado") or []), "extra": limpio(ficha.get("adicionales") or {}),
    }
    with idea.cerrojo:
        idea.estado["borrador"] = borrador
        if tapados:
            idea.estado["avisos"].append(_aviso_tapados(tapados))
        idea.guardar()


def aprobar_ficha(idea: Idea, ficha: dict, motivo: str = "") -> dict:
    """La persona aprueba la ficha (editada o no). Si la idea no está lista, hace falta el
    motivo: queda registrado y llega al informe."""
    estado, motivos = preparacion_lista(idea)
    if estado != LISTA and not motivo.strip():
        raise ValueError(f"La idea está «{LISTA_LEGIBLE[estado]}». Para lanzarla igualmente, escribe el motivo.")
    if not (ficha.get("problema") or "").strip() or not (ficha.get("propuesta") or "").strip():
        raise ValueError("La ficha necesita al menos el problema y la propuesta.")
    ficha = {**ficha, "preparacion": {"estado": estado, "pendiente": motivos, "motivo": motivo.strip()}}
    with idea.cerrojo:
        idea.escribir("ficha_idea.json", ficha)
        idea.escribir("ficha_idea.md", ficha_en_markdown(idea, ficha))
        idea.estado["fase"] = "aprobada"
        idea.decidir("aprobar_ficha", {"estado": estado, "motivo": motivo.strip()})
        idea.guardar()
    return ficha


def reabrir(idea: Idea) -> None:
    """Vuelve a la conversación; la ficha aprobada se conserva hasta la siguiente aprobación."""
    with idea.cerrojo:
        idea.estado["fase"] = "conversando"
        idea.decidir("reabrir", {})
        idea.guardar()


def desconocidos(ficha: dict) -> list[str]:
    """Los apartados que la persona dijo no saber y siguen vacíos. Si después se escribió algo en
    ellos, ya no se presentan al consejo como desconocidos."""
    ids: dict[str, set] = {}
    for tipo in POR_TIPO:
        for a in apartados(tipo):
            ids.setdefault(a["nombre"], set()).add(a["id"])
    extra = ficha.get("adicionales") or {}
    return [n for n in ficha.get("desconocidos") or [] if not any(ficha.get(i) or extra.get(i) for i in ids.get(n, ()))]


def _apuesta(x: dict) -> str:
    return x["texto"] + (" (salió de un ejemplo del entrevistador, no de algo que la persona sepa)" if x.get("sugerido") else "")


def ficha_en_markdown(idea: Idea, ficha: dict, con_original: bool = True) -> str:
    partes = [f"# {ficha.get('titulo') or 'Ficha de la idea'}", ""]

    def seccion(titulo, cuerpo):
        if cuerpo:
            partes.extend([f"## {titulo}", cuerpo, ""])

    nombres = {a["id"]: a["nombre"] for a in apartados(idea.tipo)}
    vinetas = lambda xs: "\n".join(f"- {x}" for x in xs)  # noqa: E731
    seccion("Lo que la persona pide al consejo, con sus palabras", ficha.get("pedido"))
    seccion(nombres["problema"], ficha.get("problema"))
    seccion(nombres["propuesta"], ficha.get("propuesta"))
    seccion(nombres["supuestos"], "\n".join(
        f"{i}. {s['texto']}" + (f" — *Sería falso si:* {s['falso_si']}" if s.get("falso_si") else "")
        for i, s in enumerate(ficha.get("supuestos") or [], 1)))
    seccion(nombres["restricciones"], vinetas(ficha.get("restricciones") or []))
    seccion("Apuestas actuales (se pueden cambiar por algo mejor)", vinetas(_apuesta(x) for x in ficha.get("apuestas") or []))
    seccion("Abierto (lo explora el consejo)", vinetas(ficha.get("abierto") or []))
    seccion(nombres["exito"], ficha.get("exito"))
    seccion(nombres["fuera_de_alcance"], vinetas(ficha.get("fuera_de_alcance") or []))
    seccion(nombres["ya_probado"], vinetas(ficha.get("ya_probado") or []))
    for k, v in (ficha.get("adicionales") or {}).items():
        seccion(nombres.get(k, k), v)
    seccion("Desconocidos declarados", vinetas(desconocidos(ficha)))
    if con_original:
        seccion("Lo que la persona escribió al empezar (si algo difiere, vale lo de arriba)",
                "\n".join(f"> {x}".rstrip() for x in (ficha.get("texto_inicial") or "").splitlines()))
    prep = ficha.get("preparacion") or {}
    if prep.get("estado") and prep["estado"] != LISTA:
        seccion("Estado de la preparación",
                f"{LISTA_LEGIBLE[prep['estado']]}. Motivo para lanzarla: {prep.get('motivo') or '—'}\n\n"
                + vinetas(prep.get("pendiente") or []))
    return "\n".join(partes).rstrip() + "\n"


# --- paso a la ficha del encargo (determinista, sin modelo) ------------------------------------
def valores_para_encargo(ficha: dict, tipo: str) -> dict:
    """Valores del formulario de la ficha del encargo. Mismas claves que el encuadre asistido
    («mejorar») o que la propuesta del panel («explorar» y «validar», que se lanza como
    investigación). Los números no se rellenan."""
    lineas = lambda xs: "\n".join(x for x in xs or [] if x)  # noqa: E731
    con = lambda nombre, x: f"{nombre}: {x}" if x else ""  # noqa: E731
    extra = ficha.get("adicionales") or {}
    pedido = " ".join((ficha.get("pedido") or "").split())
    if tipo == "explorar":
        valores = {
            "pregunta": f"{pedido} {ficha.get('propuesta', '')}".strip(),
            "hechos": "\n".join(x for x in [ficha.get("problema", ""), extra.get("historia", "")] if x),
            "probado": lineas(ficha.get("ya_probado")),
            "restricciones": lineas(ficha.get("restricciones")),
            "panel": extra.get("especialidades", ""),
        }
    elif tipo == "validar":
        valores = {
            "ambito": "general",
            "pregunta": f"{pedido or PREGUNTA_DE_VALIDAR} La idea: {ficha['propuesta']}" if ficha.get("propuesta") else "",
            "hechos": lineas([ficha.get("problema", ""), con("Alternativas actuales", extra.get("alternativas")),
                              con("Primer paso posible", extra.get("primer_paso")),
                              con("Qué demostraría que funciona", ficha.get("exito"))]),
            "probado": lineas(ficha.get("ya_probado")),
            "restricciones": lineas([*(ficha.get("restricciones") or []),
                                     *(con("Fuera de alcance", x) for x in ficha.get("fuera_de_alcance") or [])]),
            "panel": extra.get("especialidades", ""),
        }
    else:
        valores = {
            "objetivo": extra.get("efecto") or ficha.get("exito", ""),
            "objeto_a_validar": ficha.get("propuesta", ""),
            "restricciones": lineas(ficha.get("restricciones")),
            "hechos_conocidos": lineas(ficha.get("ya_probado")),
            "cobertura_obligatoria": ficha.get("exito", ""),
            "prohibiciones": "; ".join(ficha.get("fuera_de_alcance") or []),
            "destinatarios": extra.get("destinatarios", ""),
        }
    if tipo != "mejorar":
        valores |= {"apuestas": lineas(_apuesta(x) for x in ficha.get("apuestas") or []), "abierto": lineas(ficha.get("abierto"))}
    from tresia.motor import supuestos
    valores["supuestos"] = supuestos.de_idea(ficha)
    return {k: v for k, v in valores.items() if v}


PREGUNTA_DE_VALIDAR = ("¿Puede funcionar esta idea, quién la usaría y quién la pagaría, qué hay ya parecido "
                       "y qué habría que cambiar?")
PEDIR_PANEL = ("No es un caso médico: quiero validar la idea de los materiales. Propón de 3 a 5 tipos de experto para "
               "revisarla (por ejemplo mercado, legal, dinero o quienes la usarían), cada uno con lo que debe mirar en esta idea.")
VALORES_IDEA = "encuadre_idea.json"       # fuera de encuadre/: sigue valiendo al reabrir desde el encuadre


def lanzar(idea: Idea, base: Path, modo: str = "automatico", nivel: str = "", con_materiales: bool = False) -> Ejecucion:
    """Crea una ejecución del consejo a partir de la ficha aprobada, sin llamar a ningún modelo:
    la ficha entra como material «objeto a validar» y rellena el formulario del encuadre. La
    ingesta se cierra sola, salvo que la persona quiera añadir materiales o haya un documento que
    aportar («Mejorar un documento»). Una idea puede lanzarse varias veces."""
    from tresia.motor import encuadre
    if idea.estado["fase"] != "aprobada":
        raise ValueError("Aprueba la ficha de la idea antes de lanzarla al consejo.")
    ficha = idea.leer("ficha_idea.json")
    nivel = nivel or idea.estado.get("nivel", "normal")
    titulo = ficha.get("titulo") or "Idea sin título"
    run = Ejecucion.crear(base, titulo[:120], {"modo": modo, "nivel": nivel,
                                               "tipo_encargo": tipo_de_ejecucion(idea.tipo)})
    encuadre.ingestar(run, "Ficha de la idea", "objeto", texto=ficha_en_markdown(idea, ficha),
                      descripcion="Preparada y aprobada antes del consejo")
    run.escribir(VALORES_IDEA, valores_para_encargo(ficha, idea.tipo))
    prep = ficha.get("preparacion") or {}
    run.estado["idea"] = {"id": idea.carpeta.name, "titulo": titulo, "estado": prep.get("estado", LISTA),
                          "motivo": prep.get("motivo", ""), "pendiente": prep.get("pendiente", [])}
    run.guardar()
    run.registrar_decision("ingesta", "lanzar_idea", {
        "idea": titulo, "preparacion": LISTA_LEGIBLE[prep.get("estado", LISTA)], "motivo": prep.get("motivo", "")})
    if run.tipo_encargo == "explorar" and not con_materiales:
        encuadre.cerrar_ingesta(run)
    with idea.cerrojo:
        idea.estado["lanzamientos"].append({"fecha": _ahora(), "carpeta": run.carpeta.name, "nivel": nivel})
        idea.guardar()
    return run


def valores_de_idea(run: Ejecucion) -> dict:
    """Los valores del formulario que dejó la idea, ya sin los datos que tape la anonimización."""
    from tresia.motor import anonimizacion
    return anonimizacion.filtrar(run, run.leer(VALORES_IDEA))[0] if run.existe(VALORES_IDEA) else {}


def nota_de_informe(run: Ejecucion) -> list[str]:
    """Si la idea se lanzó sin estar lista, el informe lo dice."""
    i = run.estado.get("idea") or {}
    if not i or i.get("estado") == LISTA:
        return []
    return [f"> **La idea se lanzó como «{LISTA_LEGIBLE[i['estado']]}».** Motivo: {i.get('motivo') or '—'} "
            + ("Quedaba por aclarar: " + "; ".join(i["pendiente"]) if i.get("pendiente") else ""), ""]


# --- el entrevistador del perfil ---------------------------------------------------------------
def definicion_entrevistador(perfil: dict) -> dict:
    """La definición del modelo entrevistador: ``[preparacion] entrevistador`` es la letra de un
    modelo de la rotación (así sigue al nivel) o una tabla con su propia definición."""
    elegido = (perfil.get("preparacion") or {}).get("entrevistador", "A")
    definicion = perfil.get("modelos", {}).get(elegido) if isinstance(elegido, str) else elegido
    if not definicion:
        raise ValueError(f"El perfil no define el entrevistador «{elegido}».")
    if definicion.get("local", definicion.get("tipo") == "ollama"):
        raise ValueError("La preparación de la idea usa solo modelos en la nube: el entrevistador no puede ser local.")
    return definicion


def resumen_estado(idea: Idea) -> dict:
    """Lo que necesita la interfaz para pintar el panel de apartados."""
    estado, motivos = preparacion_lista(idea)
    return {
        "lista": estado, "lista_legible": LISTA_LEGIBLE[estado], "motivos": motivos,
        "apartados": [{**a, **idea.estado["apartados"][a["id"]],
                       "estado_legible": ESTADO_LEGIBLE[idea.estado["apartados"][a["id"]]["estado"]]}
                      for a in apartados(idea.tipo)],
        "preguntas": idea.estado["preguntas"],
    }
