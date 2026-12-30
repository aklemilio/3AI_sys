# 3AI_sys — sistema de tres IA

Herramienta local para ampliar y validar ideas, documentos, código o negocios con tres modelos de proveedores distintos. Primero abre opciones y después las valida de forma medible. Motor determinista en Python, papeles en `skills/*/SKILL.md` y decisiones humanas en puntos fijos.

La especificación del MVP está en [SPEC.md](SPEC.md).

## Estado

- Hito 1 de 5: motor con estado en disco, esquemas JSON, modo manual, fusión, agregación de la criba y cartera por regla.
- Hito 2 de 5: verificador determinista: recuento propio, comparación entre versiones y comprobación y registro de fuentes.
- Hito 3 de 5 (en curso): adaptadores de Claude y Codex (CLI), Gemini (API de pago) y Ollama (verificador), rotación en cuadrado latino y verificador con respaldo. Claude, Codex, Gemini y el verificador del servidor probados con una llamada real.

- Orquestación del flujo completo (`tresia/motor/flujo.py`): ingesta, encuadre, línea base, fase A, verificación A, fusión, criba, agregación, cartera, ciclo de la fase B e informe, en modo automático o manual.
- Troceo del verificador del servidor (`tresia/motor/troceo.py`): las tareas que no caben en su contexto fijo de 8192 tokens se resuelven por partes (claims y compliance por secciones; timeline con una tabla intermedia; arbitrate por lotes; merge por etapas y luego entre etapas). Si un trozo falla, se usa el respaldo con la ficha completa. El modo manual no cambia.

### Interfaz local

```powershell
& "$env:LOCALAPPDATA\tresia\venv\Scripts\python.exe" -m tresia.interfaz --abrir
```

Hay que lanzarlo desde la carpeta del proyecto: el paquete no se instala en el entorno virtual. Abre `http://127.0.0.1:8765/`. Solo escucha en esta máquina. Las ejecuciones se guardan en `ejecuciones/` (no se sube al repositorio); otra carpeta con `--carpeta`. Pantallas: ejecuciones, ejecución (fases, paso actual, avisos y métricas), tarjetas de decisión en cada puerta del dueño, resultados, propuesta final con sus afirmaciones, informe, registro de decisiones y modo manual (copiar la ficha y pegar la respuesta). Los modelos aparecen como «Explorador 1, 2, 3», «Cribador 1, 2, 3», etc.; nunca su identidad.

### Preparar una idea antes del consejo

La sección **Ideas** de la interfaz es la fase previa: una conversación corta con un solo modelo en la nube (el entrevistador, `[preparacion]` en el perfil) hasta que la idea está clara. Un semáforo muestra qué falta, la ficha se edita y se aprueba, y «Lanzar al consejo» crea la ejecución con la ficha del caso ya rellenada, sin pasar por la ingesta de materiales ni por la línea base. «Validar una idea» se lanza como una investigación de un caso no médico: busca en la web, la revisan los expertos de la ficha y se comprueban las fuentes. «Mejorar un documento» sí pide el documento. Las ideas se guardan en `ideas/`, dentro de la carpeta de ejecuciones. Los correos, teléfonos, direcciones y documentos se tapan antes de enviar, pero **no los nombres de personas**: no los escribas.

El entrevistador primero abre la idea y después la ordena. Propone caminos distintos que podría tomar, y la ficha separa lo **fijo** (el consejo lo respeta), la **apuesta actual** (la compara con alternativas) y lo **abierto** (busca varias alternativas para cada punto). «Que lo explore el consejo» es una respuesta válida, no un hueco. Lo que pides al consejo se conserva con tus palabras, y lo que sale de un ejemplo del entrevistador queda marcado. «Repetir la entrevista» empieza otra vez desde tu texto original sin tocar la idea anterior.

### Explorar opciones: casos médicos y de otro tipo

La ficha pregunta el ámbito. En un caso médico, el motor busca además en PubMed, Europe PMC y ClinicalTrials.gov y comprueba ahí las fuentes. En los demás (un negocio, un proyecto, una decisión) buscan solo los modelos en la web, y el motor abre cada dirección citada para ver si existe, si es la fuente que dice ser y, en las normas del BOE, si sigue vigente. Lee también los PDF con texto. Todo es automático y va antes del informe: el verificador compara cada fuente leída con el dato que se toma de ella y copia la frase que lo apoya; sin una frase que el motor encuentre en el texto, ninguna sale «comprobada». Las que el motor no pudo leer, y las que parecen fallar, las revisa otra IA, distinta de las que las citaron (papel `source-reader`). Si el motor encuentra en el texto la frase que copió, quedan «comprobadas»; si no, «confirmada por otra IA», que vale menos. Las fuentes de las propuestas finales pasan por lo mismo antes de escribir el resumen, que avisa si ninguna quedó comprobada. A la persona solo le llega lo que nadie pudo confirmar y sostiene una propuesta; revisarlo es opcional. En una ejecución anterior a este cambio, «Completar la comprobación» lo hace todo de una vez y, si el informe no está aprobado, lo actualiza.

En los casos no médicos, el informe completo lleva delante un resumen: respuesta corta, conclusiones, propuestas finales y próximos pasos. Tres modelos preparan las propuestas y otro las reúne. Antes de aprobar puedes pedir que se examine una idea tuya: son 4 llamadas y la investigación no se repite.

El botón «Imprimir o guardar en PDF» reúne en un solo documento el resumen, si lo hay, y el informe completo.

### Supuestos críticos y prueba de claridad

Los supuestos de la idea pasan a la ficha del encargo («supuesto | Sería falso si: condición»). El atacante y las miradas expertas dan un veredicto por cada uno y el informe dice cuáles caen, cuáles se sostienen y cuáles quedan abiertos. Hacen falta dos modelos de acuerdo, así que conviene declarar alguna cara del problema.

Antes de aprobar la ficha de una idea, «Probar la claridad» pide a un segundo modelo, distinto del entrevistador, que la lea sin la conversación y diga qué entendería distinto. Es una llamada y no bloquea nada.

### Elegir los modelos

Antes de que empiece el consejo, «Elegir los modelos» deja cambiar los tres del consejo y el verificador, comprueba las reglas y estima las llamadas. El catálogo está en `perfiles/catalogo.toml`; los modelos propios van en `perfiles/catalogo.local.toml`, que no se sube. Las letras A, B y C se reparten al azar en cada ejecución creada desde la interfaz, y el informe lista los modelos elegidos sin decir cuál aportó cada cosa.

### Fuentes y consumo

- **Fuentes:** el motor descarga cada fuente que citan los papeles (fase A, ataque, registro de cambios del constructor y afirmaciones del verificador) y busca el fragmento en la página. Los cribadores, el atacante y los evaluadores reciben el resultado. Una fuente inaccesible se vuelve a intentar en la pasada siguiente. Sin conexión, se desactiva con `"comprobar_fuentes": false` en la ficha.
- **Consumo:** cada llamada a un modelo deja una línea en `llamadas.jsonl` (tiempo, caracteres, tokens y coste cuando el proveedor los da). El informe lo suma por fase. Para calcular el coste de Gemini, añade en `perfiles/pc.local.toml` `precio_usd_por_millon = { entrada = …, salida = … }` en su modelo.

### Uso desde Python

```python
from tresia import perfiles
from tresia.motor import Ejecucion, encuadre, fase_b, pasos
from tresia.motor.flujo import avanzar
from tresia.motor.llamadas import Recursos

run = Ejecucion.crear("ejecuciones", "Mi caso")
recursos = Recursos.desde_perfil(perfiles.cargar("pc"))   # o None para modo manual
encuadre.ingestar(run, "Propuesta", "objeto", ruta="propuesta.md")
encuadre.cerrar_ingesta(run)
encuadre.responder_encuadre(run, {"objetivo": "..."})
run.aprobar()                                             # ⛔ ficha
encuadre.registrar_linea_base(run, ["opción obvia 1", "opción obvia 2"])
estado = avanzar(run, recursos)                           # se detiene en cada ⛔
```

### Modelos

El perfil `perfiles/pc.toml` define los modelos A, B y C, el verificador y su respaldo. Los valores locales (dirección del servidor, modelos concretos, rutas) van en `perfiles/pc.local.toml`, que no se sube al repositorio. La clave de Gemini se lee de la variable de entorno `GEMINI_API_KEY` o del almacén de credenciales de Windows; nunca se guarda en disco.

### Método de recuento de palabras

Se sustituyen por espacios los símbolos `|`, `*`, `#` y la comilla invertida, y se separa el texto por espacios. Se descartan las piezas formadas solo por guiones ASCII (viñetas y separadores de tabla). Las rayas tipográficas (`—`, `–`) sí cuentan como palabra. Con este método, `fixtures/caso-libanes-c4/v42.md` da 1590 palabras de cuerpo y 798 de anexo (A–F).

## Puesta en marcha (Windows)

El entorno virtual vive fuera de la carpeta del proyecto:

```powershell
py -3.12 -m venv "$env:LOCALAPPDATA\tresia\venv"
& "$env:LOCALAPPDATA\tresia\venv\Scripts\python.exe" -m pip install jsonschema truststore jinja2 pypdf pytest
$env:PYTHONDONTWRITEBYTECODE = 1
& "$env:LOCALAPPDATA\tresia\venv\Scripts\python.exe" -m pytest -q -p no:cacheprovider
```

## Estructura

- `tresia/calculo/`: cálculos deterministas (limpieza de JSON, esquemas, fusión, agregación, cartera, recuento, versiones y fuentes).
- `tresia/motor/`: estado de cada ejecución, fases con puertas del dueño, modo manual, pasos del flujo y verificador determinista.
- `tresia/papeles.py`: compone la ficha (prompt) a partir de cada `SKILL.md`.
- `skills/`: papeles (prompts en inglés).
- `schemas/`: esquemas JSON de la salida de cada papel.
- `fixtures/caso-libanes-c4/`: caso real usado en las pruebas de aceptación.
- `tests/`: pruebas de aceptación de la sección 11 de la SPEC.
