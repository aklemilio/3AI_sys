"""Comparación entre versiones del entregable (SPEC §7, lección 19).

Detecta sin modelo:
- secciones perdidas, añadidas o renombradas;
- URL de fuentes perdidas;
- recortes declarados en el registro de cambios que no se ven en el recuento.

Acepta texto Markdown (encabezados ``#``) y texto plano exportado, donde los
encabezados son líneas cortas que empiezan por «1.», «A.», «Annex», «Programme»…
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from tresia.calculo import pendientes
from tresia.calculo.limpieza_json import JSONIrrecuperable, extraer_json
from tresia.calculo.recuento import palabras, tramo, urls

# Marcadores del registro de cambios que el constructor añade al final.
_INICIO_REGISTRO = re.compile(r"^\s*#*\s*\**\s*(change register|registro de cambios)", re.IGNORECASE | re.MULTILINE)
_PALABRAS_RECORTE = re.compile(
    r"\b(compress\w*|condens\w*|shorten\w*|trim\w*|cut\b|reduc\w*|remove duplicat\w*|"
    r"recort\w*|acort\w*|condensa\w*|reduci\w*|resum\w*)",
    re.IGNORECASE,
)
_ENCABEZADO_MD = re.compile(r"^\s{0,3}(#{1,6})\s+(.*\S)\s*$")
_ENCABEZADO_PLANO = re.compile(r"^(?:(?:\d{1,2}\.|[A-Z]\.|Programme\b|Programa\b)\s*\S.*|(?:Annex|Anexo)\b.*)$")
_PREFIJO = re.compile(r"^(\d{1,2}|[A-Z])\.\s")
_ETIQUETAS = re.compile(r"\s*\[[^\]]*\]")
_PALABRAS_FUENTES = re.compile(r"\b(source|sources|fuente|fuentes|references|referencias)\b", re.IGNORECASE)

UMBRAL_RECORTE = 0.10   # un recorte declarado debe reducir al menos un 10 %
SEMEJANZA_TITULOS = 0.75  # parte de las palabras del título más corto que debe estar en el otro

# Para comparar títulos: paréntesis (códigos como «(C01, A1)»), numeración inicial («1.», «A:»,
# «Programa B:») y signos sueltos no cuentan.
_PARENTESIS = re.compile(r"\([^)]*\)")
_NUMERACION = re.compile(r"^(?:(?:programa|programme|program|anexo|annex)\s+)?(?:\d{1,2}|[a-z])\s*[.):]\s*", re.IGNORECASE)
_PALABRA = re.compile(r"\w+", re.UNICODE)


def _limpiar_titulo(t: str) -> str:
    t = t.replace("*", "").replace("`", "")
    t = _ETIQUETAS.sub("", t)
    return re.sub(r"\s+", " ", t).strip()


def normalizar_titulo(t: str) -> str:
    """Título sin paréntesis, sin numeración inicial, en minúsculas y con espacios simples."""
    t = _PARENTESIS.sub(" ", t)
    for _ in range(2):        # «2. Programa A: …» lleva dos numeraciones seguidas
        t = _NUMERACION.sub("", t.strip())
    return " ".join(_PALABRA.findall(t.lower()))


def _semejantes(a: str, b: str) -> bool:
    """Dos títulos normalizados se tienen por el mismo si comparten al menos dos palabras
    y el 75 % de las del más corto (o si uno de una palabra está en el otro)."""
    pa, pb = set(a.split()), set(b.split())
    if not pa or not pb:
        return False
    comunes = len(pa & pb)
    menor = min(len(pa), len(pb))
    return comunes / menor >= SEMEJANZA_TITULOS and (comunes >= 2 or menor == 1)


def separar_registro(texto: str) -> tuple[str, str]:
    """Devuelve (documento, registro de cambios)."""
    m = _INICIO_REGISTRO.search(texto)
    return (texto[: m.start()], texto[m.start():]) if m else (texto, "")


def cambios_declarados(texto_registro: str) -> list[dict]:
    if not texto_registro:
        return []
    try:
        datos = extraer_json(texto_registro)
    except JSONIrrecuperable:
        return []
    return datos.get("changes", []) if isinstance(datos, dict) else []


def secciones(documento: str) -> list[dict]:
    """Encabezados con su clave de comparación: el prefijo («1», «A») si lo hay,
    si no el título normalizado. Dentro del anexo las letras llevan prefijo «anexo:».
    La primera línea con texto es el título del documento y no cuenta como sección."""
    salida, en_anexo = [], False
    lineas = documento.splitlines()
    primera = next((i for i, l in enumerate(lineas) if l.strip()), None)
    for i, linea in enumerate(lineas):
        if i == primera:
            continue
        if m := _ENCABEZADO_MD.match(linea):
            titulo = _limpiar_titulo(m.group(2))
        elif _ENCABEZADO_PLANO.match(linea.strip()) and len(linea.split()) <= 12 and not linea.rstrip().endswith((".", ";", ":")):
            titulo = _limpiar_titulo(linea)
        else:
            continue
        if not titulo:
            continue
        if re.fullmatch(r"(annex|anexo)", titulo, re.IGNORECASE):
            en_anexo = True
        p = _PREFIJO.match(titulo)
        clave = (p.group(1) if p else titulo.lower())
        if en_anexo and p:
            clave = "anexo:" + clave
        salida.append({"clave": clave, "titulo": titulo})
    # Una clave repetida (p. ej. una lista numerada confundida con encabezado) se queda con la primera.
    vistas, unicas = set(), []
    for s in salida:
        if s["clave"] not in vistas:
            vistas.add(s["clave"])
            unicas.append(s)
    return unicas


@dataclass
class Comparacion:
    secciones_perdidas: list[str] = field(default_factory=list)
    secciones_nuevas: list[str] = field(default_factory=list)
    secciones_renombradas: list[dict] = field(default_factory=list)
    secciones_en_texto: list[str] = field(default_factory=list)   # el encabezado pasó a ser una línea de texto
    registro_de_fuentes_perdido: list[str] = field(default_factory=list)
    urls_anteriores: int = 0
    urls_nuevas: int = 0
    urls_perdidas: list[str] = field(default_factory=list)
    palabras_anteriores: int = 0
    palabras_nuevas: int = 0
    medida_recorte: str = "documento"          # «cuerpo» si se conocen las partes
    recortes_declarados: list[dict] = field(default_factory=list)
    recortes_no_producidos: list[dict] = field(default_factory=list)

    @property
    def alertas(self) -> list[str]:
        a = []
        if self.urls_perdidas:
            todas = " (todas)" if self.urls_nuevas == 0 and self.urls_anteriores else ""
            a.append(f"Se perdieron {len(self.urls_perdidas)} de {self.urls_anteriores} URL de fuentes{todas}.")
        if self.registro_de_fuentes_perdido:
            a.append("Desapareció el registro de fuentes: " + "; ".join(self.registro_de_fuentes_perdido) + ".")
        for s in self.secciones_perdidas:
            a.append(f"Sección perdida: {s}.")
        if self.recortes_no_producidos:   # una sola alerta por versión, con todos los cambios que lo declaran
            r = self.recortes_no_producidos[0]
            donde = ", ".join(dict.fromkeys(f"{x['addresses']} en {x['section']}" if x.get("section") else str(x["addresses"])
                                            for x in self.recortes_no_producidos))
            a.append(f"Recorte declarado que no se produjo ({donde}): {r['motivo']}")
        return a

    def como_dict(self) -> dict:
        return asdict(self) | {"alertas": self.alertas}


def emparejar_secciones(anteriores: list[dict], nuevas: list[dict]) -> tuple[list[tuple[dict, dict]], list[dict], list[dict]]:
    """Empareja secciones de dos versiones: primero por clave (prefijo «1», «A»), después por
    título normalizado y por último por semejanza de palabras. Devuelve (pares, perdidas, nuevas)."""
    libres_a, libres_n = list(anteriores), list(nuevas)
    pares: list[tuple[dict, dict]] = []
    for clave in (lambda s: s["clave"], lambda s: normalizar_titulo(s["titulo"])):
        for a in list(libres_a):
            n = next((x for x in libres_n if clave(x) and clave(x) == clave(a)), None)
            if n is not None:
                pares.append((a, n))
                libres_a.remove(a)
                libres_n.remove(n)
    for a in list(libres_a):
        na = normalizar_titulo(a["titulo"])
        n = next((x for x in libres_n if _semejantes(na, normalizar_titulo(x["titulo"]))), None)
        if n is not None:
            pares.append((a, n))
            libres_a.remove(a)
            libres_n.remove(n)
    return pares, libres_a, libres_n


def _en_texto(titulo: str, documento: str) -> bool:
    """El encabezado desapareció pero su título abre una línea del texto («Opciones aplazadas: ninguna.»)
    o una celda de una tabla (un elemento de lista que pasó a fila de tabla no es una sección perdida)."""
    norm = normalizar_titulo(titulo)
    if not norm:
        return False
    for linea in documento.splitlines():
        trozos = linea.strip().strip("|").split("|") if linea.lstrip().startswith("|") else [linea]
        if any(normalizar_titulo(t).startswith(norm) for t in trozos):
            return True
    return False


def _palabras_medidas(documento: str, partes: dict | None) -> tuple[int, str]:
    """Palabras del cuerpo si se conocen las partes; si no, del documento entero."""
    if partes and "cuerpo" in partes:
        try:
            return palabras(tramo(documento, *partes["cuerpo"])), "cuerpo"
        except ValueError:
            pass
    return palabras(documento), "documento"


def comparar(anterior: str, nueva: str, umbral_recorte: float = UMBRAL_RECORTE,
             partes: dict[str, tuple[str | None, str | None]] | None = None,
             limites: dict[str, int] | None = None) -> Comparacion:
    """``partes`` y ``limites`` como en el recuento: con ellas el recorte se mide sobre el
    cuerpo y no se exige si el cuerpo nuevo ya está dentro de su límite."""
    doc_a, reg_a = separar_registro(anterior)
    doc_n, reg_n = separar_registro(nueva)
    c = Comparacion()

    pares, perdidas, nuevas = emparejar_secciones(secciones(doc_a), secciones(doc_n))
    c.secciones_en_texto = [s["titulo"] for s in perdidas if _en_texto(s["titulo"], doc_n)]
    c.secciones_perdidas = [s["titulo"] for s in perdidas if s["titulo"] not in c.secciones_en_texto]
    c.secciones_nuevas = [s["titulo"] for s in nuevas]
    for a, n in pares:
        if a["titulo"].lower() != n["titulo"].lower():
            c.secciones_renombradas.append({"antes": a["titulo"], "despues": n["titulo"]})
            if _PALABRAS_FUENTES.search(a["titulo"]) and not _PALABRAS_FUENTES.search(n["titulo"]):
                c.registro_de_fuentes_perdido.append(f"«{a['titulo']}» pasó a «{n['titulo']}»")
    for t in c.secciones_perdidas:
        if _PALABRAS_FUENTES.search(t):
            c.registro_de_fuentes_perdido.append(f"«{t}» ya no existe")
    c.secciones_renombradas.sort(key=lambda r: r["antes"])

    # Las URL cuentan en todo el texto: también las del registro de cambios (respaldos).
    u_a, u_n = urls(anterior), set(urls(nueva))
    c.urls_anteriores, c.urls_nuevas = len(u_a), len(u_n)
    c.urls_perdidas = [u for u in u_a if u not in u_n]

    # «Pendiente del dueño» no cuenta en los límites: la escribe el motor.
    cuenta_a, cuenta_n = pendientes.quitar(doc_a), pendientes.quitar(doc_n)
    c.palabras_anteriores, c.medida_recorte = _palabras_medidas(cuenta_a, partes)
    c.palabras_nuevas, medida_n = _palabras_medidas(cuenta_n, partes)
    if medida_n != c.medida_recorte:      # una marca de partes falta en una de las dos: se compara el documento
        c.palabras_anteriores, c.palabras_nuevas, c.medida_recorte = palabras(cuenta_a), palabras(cuenta_n), "documento"
    limite = (limites or {}).get("cuerpo") if c.medida_recorte == "cuerpo" else None
    dentro_del_limite = limite is not None and c.palabras_nuevas <= limite
    reduccion = 1 - c.palabras_nuevas / c.palabras_anteriores if c.palabras_anteriores else 0
    for cambio in cambios_declarados(reg_n):
        texto = f"{cambio.get('change', '')}"
        if not _PALABRAS_RECORTE.search(texto):
            continue
        r = {"section": cambio.get("section", ""), "addresses": cambio.get("addresses", ""),
             "change": texto, "reduccion": round(reduccion, 4)}
        c.recortes_declarados.append(r)
        if reduccion < umbral_recorte and not dentro_del_limite:
            r = dict(r, motivo=(
                f"el {c.medida_recorte} pasó de {c.palabras_anteriores} a {c.palabras_nuevas} palabras "
                f"(reducción del {reduccion:.1%}; se esperaba al menos un {umbral_recorte:.0%})."
            ))
            c.recortes_no_producidos.append(r)
    return c
