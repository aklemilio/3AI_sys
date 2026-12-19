"""Anonimización (PROPUESTA-H14 §3): «anonimizar y continuar».

Detección local (reglas + verificador del servidor, nunca la nube), revisión obligatoria
del dueño, materiales anonimizados para todo el motor, tabla solo en el PC, red de
seguridad al guardar cada ficha e informe legible con los datos reales en local.
"""

import json
import threading

import pytest

from test_interfaz import Cliente
from tresia.adaptadores.base import Adaptador
from tresia.interfaz.servidor import Aplicacion, crear_servidor
from tresia.motor import Ejecucion, anonimizacion as A, asistido, encuadre
from tresia.motor.flujo import avanzar
from tresia.motor.llamadas import Recursos

TEXTO = """Informe de Ana López Pérez, mujer de 45 años, NHC: 4455667.

Ingresó el 12/03/2019 en el Hospital Clínico San Rafael. La Dra. Marta Ruiz pidió una resonancia en marzo de 2019.
Desde 2017 toma 2000 mg de metformina. Teléfono +34 612 345 678, correo ana.lopez@mail.com.

En el control del 3 de mayo de 2021, Ana dijo que el dolor seguía. López no responde a los antiinflamatorios."""


class VerificadorLocal(Adaptador):
    """Hace de Qwen en el servidor propio: devuelve las entidades que un modelo encontraría."""

    def __init__(self, local=True):
        super().__init__({"proveedor": "ollama", "tipo": "ollama", "local": local})
        self.llamadas = []

    def _llamar(self, prompt):
        self.llamadas.append(prompt)
        datos = {"entities": [
            {"kind": "patient", "text": "Ana López Pérez", "mentions": ["Ana", "López", "Ana López"]},
            {"kind": "center", "text": "Hospital Clínico San Rafael", "mentions": []},
            {"kind": "professional", "text": "Marta Ruiz", "mentions": ["Dra. Marta Ruiz"]},
            {"kind": "person", "text": "Nombre inventado", "mentions": []},     # no está en el texto: se descarta
        ]}
        return json.dumps(datos), json.dumps(datos)


def recursos_con(verificador):
    return Recursos(modelos={}, verificadores=lambda run, ficha: [(verificador, "verificador-falso")])


def caso(tmp_path, texto=TEXTO, anonimizar=True):
    run = Ejecucion.crear(tmp_path, "Caso médico")
    if anonimizar:
        A.marcar(run, True, "prueba")
    encuadre.ingestar(run, "Informe de Ana López", "objeto", texto=texto)
    encuadre.ingestar(run, "Notas", "contexto", texto="Ana López vive en Calle Mayor 12.")
    encuadre.cerrar_ingesta(run)
    return run


# --- reglas y sustitución ----------------------------------------------------------------------------
def test_reglas_reconocen_datos_por_su_forma():
    tipos = {(d["tipo"], d["texto"]) for d in A.detectar_con_reglas(TEXTO)}
    for esperado in [("fecha", "12/03/2019"), ("fecha", "marzo de 2019"), ("fecha", "2017"),
                     ("fecha", "3 de mayo de 2021"), ("historia", "NHC: 4455667"), ("telefono", "+34 612 345 678"),
                     ("correo", "ana.lopez@mail.com"), ("profesional", "Dra. Marta Ruiz")]:
        assert esperado in tipos
    textos = {d["texto"] for d in A.detectar_con_reglas(TEXTO)}
    assert not any("2000" in t or "45 años" in t for t in textos)        # dosis y edad se quedan


def test_sustituir_gana_el_texto_mas_largo_y_respeta_las_palabras():
    marcas = [{"texto": "Ana López Pérez", "variantes": ["Ana", "López"], "marcador": "[PACIENTE]", "activa": True}]
    texto, n = A.sustituir("Ana López Pérez vino. ana no. Anabel sí. López.", marcas)
    assert texto == "[PACIENTE] vino. [PACIENTE] no. Anabel sí. [PACIENTE]."
    assert n == 3


# --- flujo -----------------------------------------------------------------------------------------
def test_flujo_completo_con_verificador_local(tmp_path):
    run = caso(tmp_path)
    verificador = VerificadorLocal()
    estado = avanzar(run, recursos_con(verificador))
    assert (estado.fase, estado.paso, estado.espera) == ("ingesta", A.PASO, "dueno")
    assert verificador.llamadas and "Run ONLY the task «personal-data»" in verificador.llamadas[0]
    assert A.PASO not in run.estado["pendientes"]                     # nunca queda para pegar a mano

    p = A.propuesta(run)
    por_texto = {m["texto"]: m for m in p["marcas"]}
    assert por_texto["Ana López Pérez"]["marcador"] == "[PACIENTE]"
    assert "Nombre inventado" not in por_texto
    assert por_texto["12/03/2019"]["marcador"] == "[año +2, marzo]"   # 2017 es el año 0
    assert por_texto["2017"]["marcador"] == "[año 0]"
    medico = next(m for m in p["marcas"] if "Marta Ruiz" in [m["texto"], *m["variantes"]])
    assert set(medico["origen"]) == {"verificador local", "reglas"}

    # Sin aprobar, avanzar no sale de la puerta.
    assert avanzar(run, recursos_con(verificador)).paso == A.PASO

    # El dueño quita una marca y añade otra.
    A.cambiar(run, quitar=[por_texto["2017"]["id"]], anadir_texto="metformina", anadir_tipo="persona")
    with pytest.raises(ValueError, match="no aparece"):
        A.cambiar(run, anadir_texto="Juan Nadie", anadir_tipo="persona")
    resumen = A.aprobar(run)
    assert resumen["marcas"] >= 8

    objeto = run.leer("materiales/" + encuadre.materiales(run)[0]["archivo"])
    for real in ("Ana", "López", "Marta Ruiz", "San Rafael", "4455667", "612 345 678", "ana.lopez@mail.com",
                 "12/03/2019", "metformina"):
        assert real not in objeto
    assert "2017" in objeto and "45 años" in objeto and "2000 mg" in objeto
    assert "[PACIENTE]" in objeto and "[CENTRO 1]" in objeto
    assert encuadre.materiales(run)[0]["nombre"] == "Informe de [PACIENTE]"
    assert "Ana López Pérez" in run.leer(f"{A.ORIGINALES}/" + encuadre.materiales(run)[0]["archivo"])

    decision = next(d for d in run.decisiones() if d["tipo"] == "anonimizacion_aprobada")
    assert "Ana" not in json.dumps(decision, ensure_ascii=False)       # el registro solo lleva recuentos

    estado = avanzar(run, recursos_con(verificador))
    assert estado.fase == "encuadre"

    # Red de seguridad: un nombre real escrito a mano por el dueño no llega a la ficha.
    asistido.pedir_propuesta(run, "Quiero opciones para Ana López, que vive en Calle Mayor 12.")
    asistido.preparar_propuesta(run)
    ficha = run.leer(f"prompts/{asistido.PASO_ENCUADRE}/V.md")
    assert "Ana López" not in ficha and "Calle Mayor 12" not in ficha and "[PACIENTE]" in ficha
    assert any("se taparon datos reales" in a["texto"] for a in run.estado["avisos"])

    # Lectura local con los datos reales.
    assert A.desanonimizar(run, "[PACIENTE] fue al [CENTRO 1]") == "Ana López Pérez fue al Hospital Clínico San Rafael"


def test_verificador_en_la_nube_nunca_recibe_los_datos(tmp_path):
    run = caso(tmp_path)
    nube = VerificadorLocal(local=False)
    avanzar(run, recursos_con(nube))
    assert nube.llamadas == []
    p = A.propuesta(run)
    assert any("verificador local no está disponible" in a for a in p["avisos"])
    assert all(m["origen"] == ["reglas"] for m in p["marcas"])


def test_modo_manual_solo_reglas_con_aviso(tmp_path):
    run = caso(tmp_path)
    estado = avanzar(run, None)
    assert estado.paso == A.PASO
    assert any("Modo manual" in a for a in A.propuesta(run)["avisos"])


def test_sin_anonimizar_el_flujo_no_cambia(tmp_path):
    run = caso(tmp_path, anonimizar=False)
    assert avanzar(run, None).fase == "encuadre"
    assert not run.existe(A.PROPUESTA)


def test_solo_local_manda_y_anonimizar_solo_en_la_ingesta(tmp_path):
    run = Ejecucion.crear(tmp_path, "x")
    A.marcar(run, True)
    assert A.activa(run)
    run.estado["config"]["solo_local"] = True
    assert not A.activa(run)
    run = caso(tmp_path / "b", anonimizar=False)
    avanzar(run, None)
    with pytest.raises(ValueError):
        A.marcar(run, True)


def test_las_fechas_del_mismo_mes_se_leen_juntas(tmp_path):
    run = caso(tmp_path, texto="Visitas el 02/05/2020 y el 20/05/2020, y en 2018.")
    avanzar(run, None)
    A.aprobar(run)
    assert "[año +2, mayo]" in run.leer("materiales/" + encuadre.materiales(run)[0]["archivo"])
    assert A.desanonimizar(run, "[año +2, mayo]") == "02/05/2020 / 20/05/2020"


# --- interfaz --------------------------------------------------------------------------------------
@pytest.fixture
def app(tmp_path):
    aplicacion = Aplicacion(tmp_path / "ejecuciones", perfil={"modelos": {}},
                            recursos=recursos_con(VerificadorLocal()))
    servidor = crear_servidor(aplicacion, 0)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    yield aplicacion, Cliente(aplicacion)
    servidor.shutdown()
    servidor.server_close()


def test_interfaz_revision_y_aprobacion(app):
    aplicacion, cliente = app
    _, pagina, _ = cliente.get("/")
    assert 'value="anonimizar"' in pagina
    _, _, destino = cliente.post("/nueva", {"nombre": "Caso médico", "modo": "automatico", "datos_reales": "anonimizar"})
    ident = destino.removeprefix("/e/")
    carpeta = aplicacion.base / ident
    aplicacion.trabajos.esperar(carpeta, 30)
    _, pagina, _ = cliente.get(destino)
    assert "Se anonimizará" in pagina

    cliente.post(f"{destino}/accion/material", {"nombre": "Informe", "etiqueta": "objeto", "texto": TEXTO})
    cliente.post(f"{destino}/accion/cerrar_ingesta")
    aplicacion.trabajos.esperar(carpeta, 30)
    _, pagina, _ = cliente.get(destino)
    assert "Revisa la anonimización" in pagina and "<mark>[PACIENTE]</mark>" in pagina

    # No se pueden añadir materiales con la ingesta cerrada, ni aprobar sin la casilla.
    cliente.post(f"{destino}/accion/material", {"nombre": "Otro", "etiqueta": "evidencia", "texto": "Más datos de Ana"})
    assert len(encuadre.materiales(Ejecucion.abrir(carpeta))) == 1
    cliente.post(f"{destino}/accion/anonimizacion_aprobar")
    aplicacion.trabajos.esperar(carpeta, 30)
    assert not A.aprobada(Ejecucion.abrir(carpeta))

    cliente.post(f"{destino}/accion/anonimizacion_aprobar", {"revisado": "si"})
    aplicacion.trabajos.esperar(carpeta, 30)
    run = Ejecucion.abrir(carpeta)
    assert A.aprobada(run) and run.fase_actual == "encuadre"
    _, pagina, _ = cliente.get(destino)
    assert "Caso anonimizado" in pagina and "Ana López" not in pagina

    run.escribir("informe.md", "# Informe\n\nOpciones para [PACIENTE].")
    _, pagina, _ = cliente.get(f"{destino}/informe")
    assert "[PACIENTE]" in pagina and "informe-real" in pagina
    _, pagina, _ = cliente.get(f"{destino}/informe-real")
    assert "Ana López Pérez" in pagina and "solo para leerla en este PC" in pagina


def test_misma_entidad_con_titulo_o_etiqueta_se_une():
    """Prueba real del 19 dic: «Dr. Javier Soto» (reglas) y «Javier Soto» (verificador) eran dos marcas."""
    marcas = []
    A._unir(marcas, {"tipo": "profesional", "texto": "Javier Soto"}, "verificador local")
    A._unir(marcas, {"tipo": "documento", "texto": "7788123"}, "verificador local")
    A._unir(marcas, {"tipo": "profesional", "texto": "Dr. Javier Soto"}, "reglas")
    A._unir(marcas, {"tipo": "historia", "texto": "NHC: 7788123"}, "reglas")
    assert len(marcas) == 2
    assert marcas[0]["texto"] == "Dr. Javier Soto" and marcas[0]["variantes"] == ["Javier Soto"]
    assert marcas[1]["texto"] == "NHC: 7788123"
    assert marcas[1]["tipo"] == "historia"
    texto, _ = A.sustituir("El Dr. Javier Soto vio a la paciente. Soto no.", [{**marcas[0], "marcador": "[P]"}])
    assert texto == "El [P] vio a la paciente. Soto no."
