# Propuesta H14 — Tipos de encargo, nivel de modelos, anonimización e investigación en internet

Estado: **aprobada por el dueño el 19 de diciembre de 2026.** No hay código escrito.

Decisiones del dueño (19 dic 2026):
- Nivel Alto: OpenAI `gpt-6.3-astra` (Codex `-m gpt-6.3-astra`, cuenta Work), Google `gemini-4-carbon`, Anthropic `claude-fable-5-2` (recomendado; alternativa `claude-opus-5-5` con esfuerzo alto si la suscripción no lo permite).
- Como `gemini-4-carbon` es hoy el respaldo del verificador y el respaldo no puede estar en la rotación, en nivel Alto el respaldo pasa a ser `gemini-4-neon` (elegido por el dueño).
- Rondas por defecto en «Explorar opciones»: 3 modelos × 3 rondas.
- Los ejemplos de §1 se tratan más adelante.
Fecha: 19 de diciembre de 2026. Amplía la propuesta del 11 de diciembre (ADDENDUM-prueba3, H14).

## 1. Tipo de encargo

Nuevo campo «Tipo de encargo» en la ficha. Se guarda en la ejecución como un perfil de ejecución. Cada tipo decide qué fases se ejecutan y qué sale al final.

| Tipo | Fases | Salida |
|---|---|---|
| **Mejorar un documento** | Todas, como hoy | Lo de hoy (cuatro salidas finales) |
| **Validar y encaminar una idea** | La fase A abre formas de hacer viable la idea; el constructor escribe una ruta | Veredicto (seguir / seguir con condiciones / no seguir), la ruta en pasos y una salida propuesta para cada bloqueo |
| **Estudiar un documento sin reescribirlo** | Sin fase A y sin constructor; las miradas expertas revisan el original | Hallazgos con el pasaje, el riesgo y una cláusula propuesta. Anonimización obligatoria (§3) |
| **Explorar opciones** (nuevo) | Investigación en rondas con internet (§4) | Informe de opciones (§5) |

«Explorar opciones» sirve para preguntas abiertas que piden investigar, por ejemplo un problema médico no resuelto. El objetivo es **encontrar propuestas y soluciones, no comparar modelos.**

Ejemplos que faltan del dueño: una oportunidad real del Opportunity Radar, un contrato con los puntos de vista deseados y un caso de exploración (anonimizado).

## 2. Nivel de los modelos

- Campo «Nivel» al crear la ejecución: **Normal** (el de hoy) o **Alto** (preguntas complejas o delicadas). Se guarda en `config` de la ejecución y queda como decisión registrada.
- El perfil gana una sección `[niveles.alto]` que cambia solo lo necesario de cada modelo: el argumento `--model` de Claude, el modelo y el esfuerzo de razonamiento de Codex, y el nombre del modelo de Gemini. Los nombres concretos van en `pc.local.toml` y los fija el dueño.
- Los recursos (`Recursos`) se construyen por ejecución según su nivel, no una sola vez al arrancar la interfaz. La rotación y el anonimato de A, B y C no cambian.
- La interfaz avisa de que el nivel Alto es más lento y gasta más cuota. `llamadas.jsonl` anota el nivel de cada llamada.
- El verificador del servidor no cambia: allí hay un solo modelo. El respaldo del verificador puede subir de nivel, como opción.

## 3. Anonimización (función general de la app)

Sustituye el bloqueo de «solo local» por la opción **«anonimizar y continuar»**. Vale para cualquier caso con personas reales: casos médicos, contratos, etc.

1. **Detección local.** Qwen en el servidor propio y reglas fijas marcan nombres, documentos de identidad, números de historia, direcciones, centros, profesionales, teléfonos, correos y fechas exactas.
2. **Sustitución que conserva el sentido.** Los datos pasan a marcadores: [PACIENTE], [MÉDICO 1], [HOSPITAL 1]. Las fechas pasan a relativas («año 0», «+3 años») para conservar la cronología. Se conservan los datos de valor clínico o técnico: edad aproximada, sexo, antecedentes.
3. **Revisión obligatoria del dueño.** La interfaz muestra el texto anonimizado y la lista de cambios. Se pueden añadir o quitar marcas. Nada sale sin esa aprobación.
4. **La tabla de correspondencias no sale del PC.** El informe final se puede leer con los datos reales, solo en local.
5. **Registro.** La ejecución guarda qué versión del texto recibió cada modelo.

Límite conocido: en casos raros, la combinación de detalles puede identificar a la persona aunque no haya nombres. Por eso la revisión del paso 3 es obligatoria.

## 4. Investigación en internet (tipo «Explorar opciones»)

- **Cada modelo investiga por su cuenta con su búsqueda web propia,** siempre con el texto anonimizado. Que encuentren cosas distintas es una ventaja: más caminos explorados.
- **El motor añade una búsqueda estructurada** como fuente común: PubMed, Europe PMC, ClinicalTrials.gov y guías clínicas abiertas. Trae resúmenes y, si hay, el texto completo en acceso abierto. Antes de lanzar las búsquedas, el motor filtra que no lleven datos privados, y el dueño ve la lista.
- **Rondas.** Tras cada ronda, cada modelo ve lo que encontraron los otros y puede seguir esas pistas. Los modelos proponen nuevas búsquedas (síndromes candidatos, combinaciones de síntomas, fármacos, mecanismos) y el motor también las ejecuta. El dueño fija el número de rondas (por ejemplo, 2 o 3).
- **El atacante busca huecos:** qué hipótesis nadie investigó, qué se descartó demasiado rápido, qué contradice la evidencia.
- **El resultado es una unión, no una votación.** Una propuesta que trae un solo modelo no se descarta: sale marcada como «una sola fuente».
- **Verificación de cada referencia.** El verificador comprueba que el artículo existe y dice lo que se afirma. Lo que no se comprueba se marca como «no comprobado». Esto corta las citas inventadas.
- Esta función solo se activa en «Explorar opciones». Las herramientas de los modelos siguen desactivadas en los demás tipos.

## 5. Informe de «Explorar opciones»

1. **Hipótesis ordenadas,** cada una con las fuentes que la apoyan o la contradicen.
2. **Tratamientos o soluciones descritos en la literatura,** incluidos los experimentales.
3. **Ensayos clínicos abiertos** que podrían encajar.
4. **A quién consultar.** Para cada especialidad: por qué (qué hipótesis cubre), qué llevar (estudios, lo ya probado y su resultado, la cronología), qué preguntar y en qué orden ir (qué consulta depende de otra). En casos de años sin resolver, también tipos de centro: hospitales universitarios, unidades multidisciplinares, programas de casos no diagnosticados. **No se nombran médicos ni centros concretos.**
5. **Fuentes** con enlace, marcadas como «verificada» o «no comprobada».

Entrada recomendada para la ficha: cronología, diagnósticos descartados, tratamientos probados y su resultado, especialistas ya consultados (para no repetirlos).

Aviso fijo en el informe: es material para preparar la conversación con los profesionales, no una indicación de tratamiento.

## 6. Orden de trabajo propuesto

1. Nivel de los modelos (§2): independiente y pequeño.
2. Anonimización (§3): la necesitan «estudiar un documento» y «explorar opciones».
3. Campo «tipo de encargo» con los tres tipos ya diseñados (§1).
4. «Explorar opciones» con investigación en internet (§4) y su informe (§5).

Cada paso en su propia rama, con un PR a main y sus pruebas.

## 7. Decisiones que necesita el dueño

- Aprobar esta propuesta, o los cambios que quiera.
- Nombres de los modelos de nivel Alto para `pc.local.toml`.
- Número de rondas por defecto en «Explorar opciones».
- Aprobar que la búsqueda web propia de los modelos se active solo en este tipo de encargo. Hoy está desactivada a propósito (`--tools ""`, `--sandbox read-only`).
- Los ejemplos de §1.
