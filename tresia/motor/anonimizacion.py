"""Anonimización de los materiales (PROPUESTA-H14 §3): «anonimizar y continuar».

Para casos con personas reales (médicos, contratos...). Al cerrar la ingesta:

1. **Detección local.** Reglas fijas (correos, teléfonos, documentos, números de historia,
   direcciones, profesionales con título, fechas) y el verificador del servidor propio
   (tarea ``personal-data``), troceando los materiales. Nunca un modelo en la nube: si el
   verificador local no está, solo se aplican las reglas, con aviso.
2. **Sustitución que conserva el sentido.** Marcadores ([PACIENTE], [PROFESIONAL 1],
   [CENTRO 1]...) y fechas relativas ([año 0], [año +3, mayo]) para no perder la cronología.
   Edad, sexo y antecedentes no se tocan.
3. **Revisión obligatoria del dueño.** Ve el texto anonimizado y la lista de marcas; puede
   quitar o añadir. Nada avanza (ni sale hacia ningún modelo) sin su aprobación.
4. **La tabla de correspondencias no sale del PC.** Queda en ``anonimizacion/`` con los
   originales; los materiales de la ejecución pasan a ser los anonimizados, así que todo el
   motor trabaja ya sin datos reales. El informe se puede leer con los datos reales en local.
5. **Registro.** Cada ficha se guarda tal como se envió (ya filtrada) y, como red de
   seguridad, cualquier dato real de la tabla que aparezca en una ficha (por ejemplo, en un
   texto escrito a mano) se tapa antes de guardarla, con aviso.
"""

from __future__ import annotations

import html
import re
import unicodedata

from markupsafe import Markup

from tresia.motor import manual
from tresia.motor.ejecucion import Ejecucion, _ahora

PASO = "anonimizacion"
CARPETA = "anonimizacion"
PROPUESTA = f"{CARPETA}/propuesta.json"
TABLA = f"{CARPETA}/tabla.json"
ORIGINALES = f"{CARPETA}/originales"
PALABRAS_TROZO = 900            # el verificador del servidor tiene 8192 tokens de contexto

TIPOS = {   # tipo -> (nombre legible, base del marcador)
    "paciente": ("Paciente o persona principal", "PACIENTE"),
    "persona": ("Otra persona", "PERSONA"),
    "profesional": ("Profesional (médico, abogado...)", "PROFESIONAL"),
    "centro": ("Centro (hospital, clínica...)", "CENTRO"),
    "organizacion": ("Organización o empresa", "ORGANIZACIÓN"),
    "lugar": ("Lugar (ciudad, barrio...)", "LUGAR"),
    "direccion": ("Dirección", "DIRECCIÓN"),
    "documento": ("Documento de identidad", "DOCUMENTO"),
    "historia": ("Número de historia o expediente", "Nº DE HISTORIA"),
    "telefono": ("Teléfono", "TELÉFONO"),
    "correo": ("Correo electrónico", "CORREO"),
    "fecha": ("Fecha exacta", ""),
}
_TIPO_DEL_MODELO = {"patient": "paciente", "person": "persona", "professional": "profesional", "center": "centro",
                    "organization": "organizacion", "place": "lugar", "address": "direccion",
                    "id_number": "documento", "record_number": "historia", "phone": "telefono",
                    "email": "correo", "date": "fecha"}
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
         "octubre", "noviembre", "diciembre"]
_MESES_EN = ["january", "february", "march", "april", "may", "june", "july", "august", "september",
             "october", "november", "december"]


# --- estado de la ejecución ------------------------------------------------------------------------
def activa(run: Ejecucion) -> bool:
    """¿Se anonimiza esta ejecución? «solo local» manda sobre «anonimizar»."""
    config = run.estado.get("config", {})
    return bool(config.get("anonimizar")) and not config.get("solo_local")


def aprobada(run: Ejecucion) -> bool:
    return run.existe(TABLA)


def marcar(run: Ejecucion, valor: bool, motivo: str = "") -> None:
    """Activa o quita «anonimizar y continuar». Solo mientras dura la ingesta: después los
    materiales ya pudieron llegar a los modelos."""
    if run.fase_actual != "ingesta" or aprobada(run):
        raise ValueError("La anonimización se elige durante la ingesta, antes de aprobarla.")
    with run.cerrojo:
        run.estado.setdefault("config", {})["anonimizar"] = bool(valor)
        if valor:
            run.estado["config"]["solo_local"] = False      # anonimizar sustituye al bloqueo de «solo local»
        run.guardar()
    run.registrar_decision("ingesta", "anonimizar", {"activado": bool(valor), "motivo": motivo})


# --- reglas fijas ----------------------------------------------------------------------------------
_MES = r"(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|se?ptiembre|octubre|noviembre|diciembre" \
       r"|january|february|march|april|may|june|july|august|september|october|november|december)"
_FECHAS = [
    re.compile(r"\b(?P<d>\d{1,2})[/.-](?P<m>\d{1,2})[/.-](?P<a>(?:19|20)\d{2})\b"),
    re.compile(r"\b(?P<a>(?:19|20)\d{2})-(?P<m>\d{1,2})-(?P<d>\d{1,2})\b"),
    re.compile(rf"(?i)\b(?P<d>\d{{1,2}})\s+(?:de\s+)?(?P<mes>{_MES})\s+(?:de(?:l)?\s+)?(?P<a>(?:19|20)\d{{2}})\b"),
    re.compile(rf"(?i)\b(?P<mes>{_MES})\s+(?P<d>\d{{1,2}}),?\s+(?P<a>(?:19|20)\d{{2}})\b"),
    re.compile(rf"(?i)\b(?P<mes>{_MES})\s+(?:de(?:l)?\s+)?(?P<a>(?:19|20)\d{{2}})\b"),
    # Un año suelto solo con contexto de fecha («en 2019», «desde 2017»): «2000 mg» no es una fecha.
    re.compile(r"(?i)\b(?:en|desde|hasta|del|año|in|since|until)\s+(?P<solo>(?P<a>(?:19|20)\d{2}))\b"),
]
_REGLAS = [
    ("correo", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")),
    ("historia", re.compile(r"(?i)\b(?:NHC|n\.?\s?º?\s?de historia|historia cl[ií]nica|expediente|SIP|CIP|NUHSA)"
                            r"\s*(?:n\.?\s?º|nº|:|#)?\s*:?\s*[A-Z]{0,3}[-\s]?\d[\d-]{3,}\b")),
    ("documento", re.compile(r"\b[XYZ]?\d{7,8}[-\s]?[A-Z]\b")),
    ("telefono", re.compile(r"(?<![\w+])(?:\+\d{1,3}[\s.-]?)?\(?\d{2,4}\)?(?:[\s.-]?\d{2,4}){2,4}\b")),
    ("direccion", re.compile(r"(?i)\b(?:calle|c/|avda\.?|avenida|plaza|pza\.?|paseo|camino|carrera|rue|street)"
                             r"\s+[^\n,;.]{2,40}?,?\s+(?:n\.?\s?º\s?)?\d{1,4}\b")),
    ("profesional", re.compile(r"\b(?:Dr|Dra|Prof|Lic|Ldo|Lda)\.\s?[A-ZÁÉÍÓÚÑ][\w'’-]+(?:\s+[A-ZÁÉÍÓÚÑ][\w'’-]+){0,2}"
                               r"|\b(?:Doctor|Doctora)\s+[A-ZÁÉÍÓÚÑ][\w'’-]+(?:\s+[A-ZÁÉÍÓÚÑ][\w'’-]+){0,2}")),
]


def _digitos(texto: str) -> int:
    return sum(c.isdigit() for c in texto)


def detectar_con_reglas(texto: str) -> list[dict]:
    """Datos que se reconocen por su forma. Cada uno: tipo, texto literal y, en las fechas, año y mes."""
    halladas, ocupado = [], []

    def libre(a, b):
        return all(b <= x or a >= y for x, y in ocupado)

    for expr in _FECHAS:
        for m in expr.finditer(texto):
            grupo = "solo" if "solo" in expr.groupindex else 0      # del año suelto, solo el año
            if not libre(*m.span(grupo)):
                continue
            mes = None
            if m.groupdict().get("m"):
                mes = int(m["m"]) if 1 <= int(m["m"]) <= 12 else None
            elif m.groupdict().get("mes"):
                nombre = m["mes"].lower().replace("setiembre", "septiembre")
                mes = (MESES.index(nombre) if nombre in MESES else _MESES_EN.index(nombre)) + 1
            halladas.append({"tipo": "fecha", "texto": m.group(grupo), "anio": int(m["a"]), "mes": mes})
            ocupado.append(m.span(grupo))
    for tipo, expr in _REGLAS:
        for m in expr.finditer(texto):
            t = m.group(0).strip()
            if not libre(*m.span()):
                continue
            if tipo == "telefono" and not 9 <= _digitos(t) <= 15:
                continue
            halladas.append({"tipo": tipo, "texto": t})
            ocupado.append(m.span())
    return halladas


# --- detección con el verificador local --------------------------------------------------------------
def trozos(texto: str, palabras: int = PALABRAS_TROZO) -> list[str]:
    """Parte un material por párrafos para que cada parte quepa en el verificador del servidor."""
    salida, actual, n = [], [], 0
    for parrafo in re.split(r"\n\s*\n", texto):
        p = len(parrafo.split())
        if actual and n + p > palabras:
            salida.append("\n\n".join(actual))
            actual, n = [], 0
        actual.append(parrafo)
        n += p
    if actual:
        salida.append("\n\n".join(actual))
    return [t for t in salida if t.strip()]


def preparar_deteccion(run: Ejecucion) -> list[str]:
    """Una ficha del verificador por trozo de cada material (también el contexto: lo leen el
    encuadre asistido y el dueño). Devuelve las ranuras."""
    from tresia.motor.encuadre import materiales
    ranuras = []
    for i, m in enumerate(materiales(run, True), start=1):
        for j, trozo in enumerate(trozos(run.leer(f"materiales/{m['archivo']}")), start=1):
            ranura = f"M{i}_{j}"
            manual.preparar_ficha(run, PASO, ranura, "verifier", {"text": trozo}, f"{CARPETA}/modelo/{ranura}.json",
                                  tarea="personal-data", asignado="verificador")
            ranuras.append(ranura)
    return ranuras


def _detectar_con_modelo(run: Ejecucion, recursos) -> tuple[list[dict], list[str]]:
    """Entidades que encuentra el verificador local. Si no hay verificador local (o falla), vacío
    y un aviso: nunca se manda a un modelo en la nube, ni se deja como ficha para pegar a mano."""
    from tresia.motor.llamadas import ejecutar_verificador
    avisos = []
    if recursos is None:
        return [], ["Modo manual: no se llamó al verificador local; solo se aplicaron las reglas fijas. "
                    "Revisa la lista con más cuidado y añade los nombres que falten."]
    ranuras = preparar_deteccion(run)
    entidades = []
    for r in ranuras:
        ficha = run.leer(f"prompts/{PASO}/{r}.md")
        locales = [(a, e) for a, e in recursos.verificadores(run, ficha) if getattr(a, "local", False)]
        if not locales:
            avisos.append("El verificador local no está disponible (o una parte no cabe): esa parte solo pasó por "
                          "las reglas fijas. Revisa con más cuidado y añade los nombres que falten.")
            continue
        ejecutar_verificador(run, PASO, r, ficha, locales[:1])
        destino = f"{CARPETA}/modelo/{r}.json"
        if not run.existe(destino):
            avisos.append("El verificador local no devolvió una respuesta válida para una parte: solo se aplicaron "
                          "las reglas fijas en ella.")
            continue
        trozo = run.leer(f"prompts/{PASO}/{r}.entradas.json")["text"]
        for e in run.leer(destino).get("entities", []):
            tipo = _TIPO_DEL_MODELO.get(e.get("kind", ""))
            menciones = [x for x in [e.get("text", ""), *(e.get("mentions") or [])] if x and x in trozo]
            if tipo and tipo != "fecha" and menciones:      # las fechas las calculan las reglas
                entidades.append({"tipo": tipo, "texto": menciones[0], "variantes": menciones[1:]})
    with run.cerrojo:                 # estas fichas llevan datos reales: nunca quedan para pegar a mano
        run.estado["pendientes"].pop(PASO, None)
        run.guardar()
    return entidades, sorted(set(avisos))


# --- propuesta de marcas -------------------------------------------------------------------------
def _norm(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto.casefold())
    return " ".join("".join(c for c in t if not unicodedata.combining(c)).split())


def _marcador_fecha(anio: int, mes: int | None, referencia: int) -> str:
    rel = anio - referencia
    base = "año 0" if rel == 0 else f"año {rel:+d}"
    return f"[{base}, {MESES[mes - 1]}]" if mes else f"[{base}]"


def _numerar(marcas: list[dict]) -> None:
    """Marcadores legibles: [PACIENTE] si hay uno, [PROFESIONAL 1], [PROFESIONAL 2]..."""
    por_tipo: dict[str, list[dict]] = {}
    for m in marcas:
        if m["tipo"] != "fecha" and m["activa"]:
            por_tipo.setdefault(m["tipo"], []).append(m)
    for tipo, lista in por_tipo.items():
        base = TIPOS[tipo][1]
        for i, m in enumerate(lista, start=1):
            m["marcador"] = f"[{base}]" if tipo == "paciente" and len(lista) == 1 else f"[{base} {i}]"


_TITULO = re.compile(r"^(?:dr|dra|doctor|doctora|prof|profesor|profesora|lic|ldo|lda)\.?\s+")
_NUMERICOS = {"documento", "historia", "telefono"}


def _claves(tipo: str, textos: list[str]) -> set[str]:
    """Formas que identifican la misma entidad: sin título («Dr. Javier Soto» = «Javier Soto») y,
    en los números, solo las cifras («NHC: 7788123» = «7788123»)."""
    claves = set()
    for t in textos:
        n = _norm(t)
        claves |= {n, _TITULO.sub("", n)}
        if tipo in _NUMERICOS and _digitos(t) >= 5:
            claves.add("#" + "".join(c for c in t if c.isdigit()))
    return claves


def _unir(marcas: list[dict], nueva: dict, origen: str) -> None:
    """Junta una entidad con otra igual (mismo texto, una de sus variantes, el mismo nombre con o
    sin título, o el mismo número). Se conserva como texto principal la forma más larga."""
    claves = _claves(nueva["tipo"], [nueva["texto"], *nueva.get("variantes", [])])
    for m in marcas:
        if m["tipo"] == "fecha" or nueva["tipo"] == "fecha":
            if m["tipo"] == nueva["tipo"] == "fecha" and _norm(m["texto"]) == _norm(nueva["texto"]):
                return
            continue
        if claves & _claves(m["tipo"], [m["texto"], *m["variantes"]]):
            for v in [nueva["texto"], *nueva.get("variantes", [])]:
                if _norm(v) != _norm(m["texto"]) and _norm(v) not in {_norm(x) for x in m["variantes"]}:
                    m["variantes"].append(v)
            if origen not in m["origen"]:
                m["origen"].append(origen)
            if origen == "reglas" and m["tipo"] in _NUMERICOS and nueva["tipo"] in _NUMERICOS:
                m["tipo"] = nueva["tipo"]          # en los números, la regla (por su etiqueta) es más precisa
            larga = max([m["texto"], *m["variantes"]], key=len)
            if larga != m["texto"]:
                m["variantes"] = [v for v in m["variantes"] if v != larga] + [m["texto"]]
                m["texto"] = larga
            return
    marcas.append({"id": f"M{len(marcas) + 1:02d}", "tipo": nueva["tipo"], "texto": nueva["texto"],
                   "variantes": [v for v in nueva.get("variantes", []) if _norm(v) != _norm(nueva["texto"])],
                   "origen": [origen], "activa": True, "marcador": "",
                   **({"anio": nueva["anio"], "mes": nueva.get("mes")} if nueva["tipo"] == "fecha" else {})})


def proponer(run: Ejecucion, recursos=None) -> dict:
    """Detecta y deja la propuesta de marcas para la revisión del dueño."""
    from tresia.motor.encuadre import materiales
    textos = [run.leer(f"materiales/{m['archivo']}") for m in materiales(run, True)]
    marcas: list[dict] = []
    entidades, avisos = _detectar_con_modelo(run, recursos)
    for e in entidades:
        _unir(marcas, e, "verificador local")
    for texto in textos:
        for e in detectar_con_reglas(texto):
            _unir(marcas, e, "reglas")
    for nombre in [m["nombre"] for m in materiales(run, True)]:     # los nombres de los materiales llegan a los papeles
        for e in detectar_con_reglas(nombre):
            _unir(marcas, e, "reglas")
    propuesta = {"fecha": _ahora(), "marcas": marcas, "avisos": avisos}
    _recalcular(propuesta)
    run.escribir(PROPUESTA, propuesta)
    return propuesta


def _recalcular(propuesta: dict) -> None:
    fechas = [m for m in propuesta["marcas"] if m["tipo"] == "fecha" and m["activa"]]
    propuesta["referencia_anio"] = min((m["anio"] for m in fechas), default=None)
    for m in fechas:
        m["marcador"] = _marcador_fecha(m["anio"], m.get("mes"), propuesta["referencia_anio"])
    _numerar(propuesta["marcas"])


def propuesta(run: Ejecucion) -> dict | None:
    return run.leer(PROPUESTA) if run.existe(PROPUESTA) else None


# --- sustitución ---------------------------------------------------------------------------------
def _pares(marcas: list[dict]) -> list[tuple[str, str]]:
    """(texto real, marcador), los más largos primero para que «Juan García» gane a «García»."""
    pares = []
    for m in marcas:
        if m.get("activa", True):
            for t in [m["texto"], *m.get("variantes", [])]:
                if len(t.strip()) >= 3:
                    pares.append((t.strip(), m["marcador"]))
    return sorted(set(pares), key=lambda p: len(p[0]), reverse=True)


def sustituir(texto: str, marcas: list[dict]) -> tuple[str, int]:
    """Cambia cada dato real por su marcador. Devuelve el texto y cuántos cambios hizo."""
    pares = _pares(marcas)
    if not pares or not texto:
        return texto, 0
    por_clave = {p[0].casefold(): p[1] for p in pares}
    expr = re.compile(r"(?<![\w])(?:" + "|".join(re.escape(p[0]) for p in pares) + r")(?![\w])", re.IGNORECASE)
    cambios = 0

    def cambio(m):
        nonlocal cambios
        cambios += 1
        return por_clave[m.group(0).casefold()]

    return expr.sub(cambio, texto), cambios


def vista_previa(run: Ejecucion) -> list[dict]:
    """Cada material anonimizado con los marcadores resaltados (HTML ya escapado)."""
    from tresia.motor.encuadre import materiales
    p = propuesta(run) or {"marcas": []}
    marcadores = sorted({m["marcador"] for m in p["marcas"] if m["activa"] and m["marcador"]}, key=len, reverse=True)
    salida = []
    for m in materiales(run, True):
        texto, n = sustituir(run.leer(f"materiales/{m['archivo']}"), p["marcas"])
        escapado = html.escape(texto)
        if marcadores:
            expr = re.compile("|".join(re.escape(html.escape(x)) for x in marcadores))
            escapado = expr.sub(lambda x: f"<mark>{x.group(0)}</mark>", escapado)
        salida.append({"nombre": sustituir(m["nombre"], p["marcas"])[0], "cambios": n, "html": Markup(escapado)})
    return salida


def apariciones(run: Ejecucion) -> dict[str, int]:
    """Cuántas veces aparece cada marca en los materiales (para la lista de la revisión)."""
    from tresia.motor.encuadre import materiales
    p = propuesta(run) or {"marcas": []}
    texto = "\n".join(run.leer(f"materiales/{m['archivo']}") for m in materiales(run, True))
    return {m["id"]: sustituir(texto, [{**m, "activa": True, "marcador": "·"}])[1] for m in p["marcas"]}


# --- revisión del dueño --------------------------------------------------------------------------
def cambiar(run: Ejecucion, quitar: list[str] | None = None, restaurar: list[str] | None = None,
            anadir_texto: str = "", anadir_tipo: str = "") -> dict:
    """El dueño quita o recupera marcas, o añade una nueva (texto literal y tipo)."""
    from tresia.motor.encuadre import materiales
    p = propuesta(run)
    if p is None or aprobada(run):
        raise ValueError("No hay anonimización pendiente de revisar.")
    for m in p["marcas"]:
        if m["id"] in (quitar or []):
            m["activa"] = False
        if m["id"] in (restaurar or []):
            m["activa"] = True
    anadir_texto = (anadir_texto or "").strip()
    if anadir_texto:
        if anadir_tipo not in TIPOS or anadir_tipo == "fecha":
            raise ValueError("Elige el tipo del dato que añades (las fechas exactas se detectan solas).")
        if len(anadir_texto) < 3:
            raise ValueError("El dato que añades debe tener al menos 3 caracteres.")
        textos = "\n".join(run.leer(f"materiales/{m['archivo']}") for m in materiales(run, True))
        nombres = "\n".join(m["nombre"] for m in materiales(run, True))
        if anadir_texto.casefold() not in (textos + "\n" + nombres).casefold():
            raise ValueError(f"«{anadir_texto}» no aparece en los materiales: cópialo tal como está escrito.")
        _unir(p["marcas"], {"tipo": anadir_tipo, "texto": anadir_texto}, "dueño")
    _recalcular(p)
    run.escribir(PROPUESTA, p)
    run.registrar_decision("ingesta", "anonimizacion_cambio",
                           {"quitadas": len(quitar or []), "recuperadas": len(restaurar or []), "anadida": bool(anadir_texto)})
    return p


def aprobar(run: Ejecucion) -> dict:
    """Aplica la anonimización revisada: guarda los originales y la tabla en ``anonimizacion/``
    (no salen del PC) y deja anonimizados los materiales de la ejecución."""
    p = propuesta(run)
    if p is None or aprobada(run):
        raise ValueError("No hay anonimización pendiente de aprobar.")
    activas = [m for m in p["marcas"] if m["activa"]]
    with run.cerrojo:
        indice = run.leer("materiales/indice.json")
        run.escribir(f"{ORIGINALES}/indice.json", indice)
        cambios = 0
        for m in indice:
            original = run.leer(f"materiales/{m['archivo']}")
            run.escribir(f"{ORIGINALES}/{m['archivo']}", original)
            texto, n = sustituir(original, activas)
            cambios += n
            run.escribir(f"materiales/{m['archivo']}", texto)
            m["nombre"] = sustituir(m["nombre"], activas)[0]
            m["descripcion"] = sustituir(m.get("descripcion", ""), activas)[0]
            m["palabras"] = len(texto.split())
        run.escribir("materiales/indice.json", indice)
        run.escribir(TABLA, {"fecha": _ahora(), "referencia_anio": p.get("referencia_anio"),
                             "marcas": [{k: m[k] for k in ("marcador", "tipo", "texto", "variantes")} for m in activas]})
    por_tipo: dict[str, int] = {}
    for m in activas:
        por_tipo[m["tipo"]] = por_tipo.get(m["tipo"], 0) + 1
    # En el registro, solo recuentos: nunca los datos reales.
    resumen = {"marcas": len(activas), "por_tipo": por_tipo, "sustituciones": cambios,
               "quitadas_por_el_dueno": sum(1 for m in p["marcas"] if not m["activa"])}
    run.registrar_decision("ingesta", "anonimizacion_aprobada", resumen)
    return resumen


# --- después de aprobar ----------------------------------------------------------------------------
def tabla(run: Ejecucion) -> list[dict]:
    return run.leer(TABLA)["marcas"] if aprobada(run) else []


def filtrar(run: Ejecucion, valor):
    """Red de seguridad antes de guardar una ficha: tapa cualquier dato real de la tabla.
    Acepta texto o estructuras (las entradas del verificador). Devuelve (valor, cambios)."""
    marcas = tabla(run)
    if not marcas:
        return valor, 0
    total = 0

    def recorrer(v):
        nonlocal total
        if isinstance(v, str):
            t, n = sustituir(v, marcas)
            total += n
            return t
        if isinstance(v, list):
            return [recorrer(x) for x in v]
        if isinstance(v, dict):
            return {k: recorrer(x) for k, x in v.items()}
        return v

    return recorrer(valor), total


def desanonimizar(run: Ejecucion, texto: str) -> str:
    """El texto con los datos reales, para leerlo solo en este PC. Si un marcador corresponde a
    varios originales (dos fechas del mismo mes), se muestran todos."""
    marcas = tabla(run)
    if not marcas or not texto:
        return texto
    reales: dict[str, list[str]] = {}
    for m in marcas:
        reales.setdefault(m["marcador"], [])
        if m["texto"] not in reales[m["marcador"]]:
            reales[m["marcador"]].append(m["texto"])
    expr = re.compile("|".join(re.escape(k) for k in sorted(reales, key=len, reverse=True)))
    return expr.sub(lambda x: " / ".join(reales[x.group(0)]), texto)
