"""Modo manual (SPEC §3): el motor genera la ficha, el dueño la copia en la web
del modelo y pega la respuesta. Sirve igual para los adaptadores automáticos:
ellos solo sustituyen el «copiar y pegar» por una llamada.

Cada ficha enviada y cada respuesta bruta se guardan en ``prompts/`` y ``respuestas/``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from tresia import papeles
from tresia.calculo import citas, esquemas
from tresia.calculo.limpieza_json import INSTRUCCION_REINTENTO, JSONIrrecuperable, extraer_json
from tresia.calculo.versiones import separar_registro
from tresia.motor.ejecucion import Ejecucion

MAX_REINTENTOS = 1


@dataclass
class ResultadoRespuesta:
    ok: bool
    datos: dict | None = None
    errores: list[str] = field(default_factory=list)
    ficha_reintento: str | None = None   # si no es válida y queda reintento
    agotado: bool = False                # sin reintentos: hace falta intervención


_BLOQUE_JSON = re.compile(r"```(?:json|JSON)?[ \t]*\r?\n.*?```", re.DOTALL)
MIN_TEXTO_ENTREGABLE = 200


def separar_entregable(texto: str) -> str:
    """Parte en Markdown de una respuesta del constructor: todo lo anterior al
    registro de cambios o, si no lo hay, el texto sin el bloque JSON."""
    documento, registro = separar_registro(texto)
    if registro:
        return documento.strip()
    bloques = list(_BLOQUE_JSON.finditer(texto))
    if bloques:
        ultimo = bloques[-1]
        return (texto[: ultimo.start()] + texto[ultimo.end():]).strip()
    return texto.strip()


def preparar_ficha(run: Ejecucion, paso: str, ranura: str, papel: str, entradas: dict,
                   destino: str, tarea: str | None = None, asignado: str | None = None,
                   destino_texto: str | None = None, validar_texto: dict | None = None) -> str:
    """Compone la ficha, la guarda y deja la ranura pendiente de respuesta.
    ``asignado``: letra del modelo de la rotación («A», «B», «C») o «verificador»;
    ``None`` = solo modo manual. ``destino_texto``: dónde guardar el entregable en
    Markdown que acompaña al JSON (papel constructor). ``validar_texto``: datos para
    validar ese entregable (``anterior``: ruta de la versión anterior; ``marcas``:
    títulos de nivel 1 que pide el motor)."""
    from tresia.motor import anonimizacion
    entradas, tapados = anonimizacion.filtrar(run, entradas)
    ficha, tapados_ficha = anonimizacion.filtrar(run, papeles.componer_ficha(papel, entradas, tarea))
    if tapados or tapados_ficha:
        from tresia.motor.llamadas import _anotar_aviso
        _anotar_aviso(run, f"{paso} {ranura}: se taparon datos reales que aparecían en la ficha (por ejemplo, en un "
                           "texto escrito a mano). La ficha guardada es la que se envía.")
    with run.cerrojo:
        run.escribir(f"prompts/{paso}/{ranura}.md", ficha)
        if papel == "verifier":
            # Las entradas estructuradas permiten trocear la tarea si no cabe en el servidor.
            run.escribir(f"prompts/{paso}/{ranura}.entradas.json", entradas)
        run.estado["pendientes"].setdefault(paso, {})[ranura] = {
            "papel": papel, "tarea": tarea, "destino": destino, "destino_texto": destino_texto,
            "asignado": asignado, "esquema": papeles.esquema_de(papel, tarea),
            "intentos": 0, "estado": "esperando", **({"validar_texto": validar_texto} if validar_texto else {}),
            **({"supuestos": [s["id"] for s in entradas["assumptions"]]} if entradas.get("assumptions") else {}),
        }
        run.guardar()
    return ficha


def recibir_respuesta(run: Ejecucion, paso: str, ranura: str, texto: str,
                      comprobar_citas: bool = True, via: str = "manual") -> ResultadoRespuesta:
    """Limpia, valida y guarda la respuesta pegada. Si falla, prepara un reintento
    que pide solo el JSON (una vez); después marca la ranura como agotada.
    ``comprobar_citas``: en «claims», una cita que no está en el texto pide un
    reintento; si ya no quedan, se acepta y el motor la marca como no localizada.
    ``via``: «manual» (pegada por el dueño) o «modelo» (llamada automática); queda
    en la ranura para saber de dónde salió cada versión."""
    with run.cerrojo:
        run.estado["pendientes"][paso][ranura]["via"] = via
        return _recibir(run, paso, ranura, texto, comprobar_citas)


def problemas_de_citas(run: Ejecucion, paso: str, ranura: str, datos) -> list[str]:
    """Citas de «claims» o del contraste de la revisión («review») que no están
    literalmente en el texto enviado; en «review», también los puntos que faltan."""
    pend = run.estado["pendientes"][paso][ranura]
    ruta = f"prompts/{paso}/{ranura}.entradas.json"
    if pend.get("tarea") not in ("claims", "review") or not isinstance(datos, dict) or not run.existe(ruta):
        return []
    if pend["tarea"] == "review":
        from tresia.motor.asistido import problemas_de_contraste
        return problemas_de_contraste(datos, run.leer(ruta))
    return citas.citas_ausentes(datos.get("claims", []), run.leer(ruta).get("text", ""))


def _recibir(run: Ejecucion, paso: str, ranura: str, texto: str, comprobar_citas: bool = True) -> ResultadoRespuesta:
    pend = run.estado["pendientes"][paso][ranura]
    pend["intentos"] += 1
    run.escribir(f"respuestas/{paso}/{ranura}_intento{pend['intentos']}.txt", texto)

    # El entregable del constructor se conserva aunque el JSON falle: el reintento
    # pide solo el JSON y no debe perderse el texto ya escrito. Antes se limpia y se
    # valida (ADDENDUM-prueba3 §1.1): un entregable con llamadas de herramienta, repetido
    # o desproporcionado no se acepta nunca tal cual.
    errores_entregable: list[str] = []
    if pend.get("destino_texto"):
        libre = separar_entregable(texto)
        if len(libre) >= MIN_TEXTO_ENTREGABLE:
            pend["texto_entregable"] = libre
    try:
        from tresia.calculo.salida_constructor import sin_llamadas
        datos = extraer_json(sin_llamadas(texto))     # el JSON nunca está dentro de una llamada de herramienta
        errores = esquemas.errores(pend["esquema"], datos) if pend["esquema"] else []
    except JSONIrrecuperable as e:
        datos, errores = None, [str(e)]
    if pend.get("destino_texto"):
        if not pend.get("texto_entregable") and isinstance(datos, dict):
            # Hay modelos que meten el documento dentro del JSON («version», «deliverable»…).
            dentro = next((datos[k] for k in ("deliverable", "version", "document", "markdown")
                           if isinstance(datos.get(k), str) and len(datos[k]) >= MIN_TEXTO_ENTREGABLE), None)
            if dentro:
                pend["texto_entregable"] = dentro.strip()
        if pend.get("texto_entregable"):
            errores_entregable = _validar_entregable(run, pend)
    if not errores and pend.get("destino_texto") and not pend.get("texto_entregable"):
        errores = ["The deliverable in Markdown is missing: answer with the full deliverable and then the JSON block."]
    errores = errores_entregable + errores
    if not errores and pend.get("texto_entregable"):
        # El recorte pedido no se cumplió (prueba 3: 1.975 → 2.112 con orden de recortar):
        # un reintento con el recuento del motor; si sigue, se acepta con un aviso.
        if recorte := problemas_de_recorte(run, pend):
            if pend["intentos"] <= MAX_REINTENTOS:
                errores = errores_entregable = recorte     # se pide el entregable entero otra vez
                pend.pop("texto_entregable", None)
            else:
                from tresia.motor.ejecucion import _ahora
                run.estado.setdefault("avisos", []).append(
                    {"fecha": _ahora(), "texto": f"{paso} {ranura}: la versión sigue por encima del límite de "
                                                 "palabras tras el reintento; se acepta y el verificador lo señalará."})
    if not errores and comprobar_citas and pend["intentos"] <= MAX_REINTENTOS:
        errores = problemas_de_citas(run, paso, ranura, datos)
    if not errores:
        # Reglas de contenido («nada sale sin propuesta»): un reintento; si siguen sin
        # cumplirse, la respuesta se acepta con un aviso visible (no se pierde el trabajo).
        from tresia.calculo.contratos import problemas_de_contrato
        from tresia.motor.ejecucion import _ahora
        contrato = problemas_de_contrato(pend.get("papel"), pend.get("tarea"), datos, pend.get("supuestos"))
        if contrato and pend["intentos"] <= MAX_REINTENTOS:
            errores = contrato
        elif contrato:
            run.estado.setdefault("avisos", []).append(
                {"fecha": _ahora(), "texto": f"{paso} {ranura}: la respuesta se aceptó sin cumplir todas las reglas "
                                             f"de contenido tras el reintento ({len(contrato)} pendientes)."})

    if not errores:
        run.escribir(pend["destino"], datos)
        if pend.get("destino_texto"):
            run.escribir(pend["destino_texto"], pend.pop("texto_entregable") + "\n")
        pend["estado"] = "recibida"
        run.guardar()
        return ResultadoRespuesta(ok=True, datos=datos)

    if pend["intentos"] <= MAX_REINTENTOS:
        detalle = "\n".join(f"- {e}" for e in errores[:10])
        instruccion = REINTENTO_ENTREGABLE if errores_entregable else INSTRUCCION_REINTENTO
        ficha = f"{instruccion}\n\nProblems found:\n{detalle}\n"
        run.escribir(f"prompts/{paso}/{ranura}_reintento{pend['intentos']}.md", ficha)
        pend["estado"] = "reintento"
        run.guardar()
        return ResultadoRespuesta(ok=False, errores=errores, ficha_reintento=ficha)

    pend["estado"] = "agotado"
    run.guardar()
    return ResultadoRespuesta(ok=False, errores=errores, agotado=True)


REINTENTO_ENTREGABLE = (
    "Your deliverable was rejected by the engine. Reply again with the full deliverable in Markdown, "
    "followed by the JSON block. Write the document directly in your answer: do not call tools, do not write "
    "files, do not include drafts, logs or commands."
)


def _validar_entregable(run: Ejecucion, pend: dict) -> list[str]:
    """Limpia el entregable guardado en la ranura y devuelve sus problemas. Si siguen,
    se descarta para que el reintento no lo reutilice."""
    from tresia.calculo import salida_constructor
    from tresia.motor.ejecucion import _ahora
    limpio, avisos = salida_constructor.limpiar(pend["texto_entregable"])
    pend["texto_entregable"] = limpio
    for a in avisos:
        run.estado.setdefault("avisos", []).append({"fecha": _ahora(), "texto": a})
    v = pend.get("validar_texto") or {}
    anterior = run.leer(v["anterior"]) if v.get("anterior") and run.existe(v["anterior"]) else None
    errores = salida_constructor.problemas(limpio, anterior, v.get("marcas"))
    if errores:
        pend.pop("texto_entregable", None)
    return errores


def problemas_de_recorte(run: Ejecucion, pend: dict) -> list[str]:
    """En una corrección, una parte con límite de palabras que lo supera y que no bajó
    respecto a la versión anterior: el recorte pedido no se cumplió. La primera versión
    no se reintenta por tamaño (lo señala el verificador). Devuelve el problema en inglés con
    el recuento del motor, para el reintento del constructor."""
    from tresia.calculo import pendientes as P
    from tresia.calculo.recuento import recuento_por_partes
    v = pend.get("validar_texto") or {}
    limites = v.get("limites") or {}
    if not limites:
        return []
    partes = {k: tuple(x) for k, x in (v.get("partes") or {}).items()} or {"cuerpo": (None, None)}
    anterior = run.leer(v["anterior"]) if v.get("anterior") and run.existe(v["anterior"]) else None
    if anterior is None:
        return []
    try:
        nuevo = recuento_por_partes(P.quitar(pend["texto_entregable"]), partes, limites)
        previo = recuento_por_partes(P.quitar(anterior), partes, limites)
    except ValueError:
        return []          # falta una marca de parte: lo señala la validación del entregable
    nombres = {"cuerpo": "body", "anexo": "annex"}
    problemas = []
    for parte, r in nuevo.items():
        if not isinstance(r, dict) or not r.get("excede"):
            continue
        antes = (previo.get(parte) or {}).get("palabras")
        if antes is not None and r["palabras"] < antes:
            continue       # se pasa todavía, pero recortó: el ciclo siguiente sigue recortando
        desde = f" (previous version: {antes})" if antes is not None else ""
        problemas.append(f"The {nombres.get(parte, parte)} has {r['palabras']} words by the engine's count{desde}; "
                         f"the limit is {r['limite']}. Cut it below the limit: "
                         "merge repeated points and shorten explanations, keep every source and every owner "
                         "decision. The engine's count is final; do not report your own.")
    return problemas


def paso_completo(run: Ejecucion, paso: str) -> bool:
    ranuras = run.estado["pendientes"].get(paso, {})
    return bool(ranuras) and all(r["estado"] == "recibida" for r in ranuras.values())


def paso_preparado(run: Ejecucion, paso: str) -> bool:
    return bool(run.estado["pendientes"].get(paso))


def ranuras_sin_respuesta(run: Ejecucion, paso: str) -> list[str]:
    return [r for r, p in run.estado["pendientes"].get(paso, {}).items() if p["estado"] != "recibida"]
