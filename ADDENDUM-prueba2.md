# Addendum al SPEC — lecciones de la prueba 2 (30 nov 2026)

Origen: ejecución de la prueba 2 (caso sencillo: plan de copias de seguridad de un servidor doméstico), revisada en el chat de diseño contra una referencia de validación. Complementa `SPEC.md`; en caso de conflicto manda este addendum.

Prioridad: **P1** = rompe la confianza en el resultado; **P2** = confunde al dueño o le hace perder tiempo; **P3** = pulido.

Decisiones del dueño sobre este addendum (30 nov 2026): se aprueban los cambios en el papel del verificador que piden 1.2, 1.3 y la cita literal de afirmaciones; el caso de prueba 2 se publica anonimizado; 1.1 pasa de P1 a P2 y se hace después de los errores.

---

## 1. Funciones nuevas

### 1.1 Salidas al final del proceso (P2)
El paso «Informe y entregable final» ofrece cuatro salidas en vez de solo «Aprobar»:

1. **Aprobar** — cierra la ejecución.
2. **Otro ciclo de fase B** — parte de la versión adoptada; motivo obligatorio; atacante → árbitro → disposiciones → corrección → veredicto cruzado → pasada final. Se numera (ciclo 2…) sin borrar el anterior.
3. **Reabrir desde una fase** — el dueño elige: línea base, fase A, criba o cartera. Se reutiliza lo anterior a la fase elegida y se rehace lo posterior. (Reabrir desde el encuadre equivale a reiniciar completo.)
4. **Reiniciar completo** — nueva ejecución enlazada, con los mismos materiales precargados y la ficha editable.

Condiciones comunes:
- La ejecución original queda intacta; lo derivado lleva `deriva_de` + motivo en `registro`. El enlace vive solo en la ejecución derivada.
- Al terminar, el informe compara versión nueva vs anterior: cuerpo, afirmaciones, preguntas abiertas, coste.
- Cada ciclo muestra coste y tiempo acumulados antes de lanzarse.

Aceptación: desde una ejecución cerrada se puede lanzar cada salida; la carpeta original no cambia (hash de archivos igual antes y después).

### 1.2 Encuadre asistido (P2)
Antes de la ficha, un paso opcional en el que el verificador fijo (fuera de la rotación) lee los materiales y el planteamiento del dueño y **propone** la ficha rellena: objetivo, objeto a validar, restricciones, hechos conocidos, etapas de la cadena, criterios de criba, principios del dueño, cuotas de fase A, límites de palabras y tamaño de cartera. El dueño edita y confirma; nada avanza sin su confirmación.

Reglas que debe aplicar la propuesta (salen de errores reales de la prueba 2):
- **Todo lo que limita soluciones es restricción, no contexto.** El campo «contexto» no llega a los modelos; si una limitación va ahí aparecen opciones imposibles (en la prueba: «apagado limpio con SAI» con un SAI que no avisa).
- **Separar principios sobre la prueba de restricciones sobre el entregable.** «Nada se ejecuta en el servidor» era una regla de la prueba; el constructor la trató como límite del plan.
- **Hechos conocidos explícitos.** Lo que el dueño sabe (ubicación de los equipos, red, proveedores) va como hecho, para que no vuelva como «premisa por confirmar».
- **Objeto a validar obligatorio.**
- Etapas de la cadena y caras por defecto **vacías**, no heredadas del caso libanés.

Aceptación: con los materiales de la prueba 2, la ficha propuesta pone la limitación del SAI en restricciones y la ubicación en hechos.

### 1.3 Revisión asistida y versión para el dueño (P2)
Tras adoptar y antes de aprobar, el verificador fijo produce:
- Un **contraste con la ficha**: cada «tiene que cubrir» y cada restricción → cubierto / parcial / falta, con la cita literal del texto.
- Una **versión legible para el dueño** (lenguaje llano, sin jerga innecesaria, una página), marcada como derivada y sin reemplazar la versión adoptada.
- Una **alerta de proporcionalidad** si el plan parece sobredimensionado para el objetivo declarado (lección 17).

---

## 2. Errores a corregir

### Afirmaciones y trazabilidad
- **P1** El panel «Propuesta final y su porqué» mostró las afirmaciones extraídas de **v1**, no de la versión adoptada (v1.2): 4 de 19 ya no aplicaban. Volver a extraer sobre la versión adoptada antes de presentarla; si falla, aviso destacado en pantalla.
- **P1** Las 19 afirmaciones salen «no localizadas literalmente en ninguna versión» (mismo fallo que en la v5 del caso libanés). El verificador debe devolver una **cita literal** o un desplazamiento en el texto, no una paráfrasis; el motor valida que la cita exista.
- **P1** Una afirmación sin fuente comprobada no puede llevar 🔗. Si no hay URL con fragmento verificado → 🧠 con solidez «sin respaldo».

### Preguntas y decisiones del dueño
- **P1** Las preguntas abiertas para el dueño (6 en `cambios_v1.2.json`) no aparecen en pantalla ni en el informe. Mostrarlas en la decisión de adopción y en el informe; el constructor no puede borrar «Pendiente del dueño» para ahorrar palabras (no cuenta en el límite del cuerpo).
- **P2** El informe debe distinguir las disposiciones aceptadas explícitamente de las aplicadas por defecto (`por_defecto=True`).
- **P2** No se puede adoptar con motivo vacío (obligatorio o, como mínimo, aviso).
- **P2** El motivo de la decisión de cartera aparece truncado («Volcados de las bases de dat…»). No truncar en registro ni informe.
- **P2** (de la v5) Las decisiones del dueño deben llegar como **vinculantes** a la ficha del constructor, y ninguna disposición «no decidida» se aplica de forma provisional.

### Cartera
- **P2** La regla cubre etapas de la cadena pero no comprueba los «tiene que cubrir» de la ficha (quedaron fuera copia local y custodia de claves; tuvo que añadirlas el dueño). Añadir: mejor opción de cada «tiene que cubrir» ausente, con origen «cobertura».

### Comprobaciones del verificador
- **P1** Alerta de recorte: mide el documento entero en vez del cuerpo (falsa alarma en v1.1: documento 828→839 palabras, con un cuerpo de 586 que ya estaba bajo el límite de 600) y se repite 4 veces en v1.1 y 2 en v1.2. Medir el cuerpo, deduplicar, y no exigir un 10 % si el cuerpo ya está bajo el límite.
- **P2** «Sección perdida»: compara títulos literalmente; al quitar códigos entre paréntesis las 9 secciones salieron como perdidas. Normalizar títulos (quitar paréntesis con códigos, numeración, mayúsculas) antes de comparar.
- **P2** Dos hallazgos del atacante llegaron sin ID ni severidad. Validar contra el esquema y rechazar o completar.

### Proveedores y robustez
- **P1** Ollama en el servidor del verificador corta respuestas por longitud; verificador y árbitro caen siempre al respaldo. Subir `num_predict`/contexto o trocear la tarea; registrar qué modelo produjo cada salida.
- **P2** La fusión falló con `E0:O2` (numeración repetida o descuadrada). Validar IDs antes de fusionar y renumerar si hace falta.
- **P2** El constructor no respondió en 900 s en la última pasada y la versión apareció después (¿manual o reintento?). Registrar siempre el origen de cada versión: modelo, modo manual o reintento.

### Pantalla e informe
- **P2** El informe no incluye el texto de la propuesta adoptada, solo una ruta relativa. Incluirlo o enlazarlo.
- **P2** Tiempo de reloj de fase B = 4116,7 min porque incluye días esperando al dueño. Descontar esperas humanas y mostrarlas aparte.
- **P2** Dos métricas de «nuevas frente a la línea base» (20 en fusión, 3 en cartera) sin distinguir. Etiquetas distintas.
- **P2** La sección «Fuentes» sale vacía sin explicación. Decir «el caso no citó fuentes» o avisar si debía haberlas.
- **P2** En el PDF exportado no se ve el detalle del evaluador 2.
- **P3** Códigos sueltos junto a nombres legibles (regla: no mostrar códigos al dueño). En el informe del constructor, códigos solo en el JSON de trazabilidad.
- **P3** El título «Annex» sale en inglés en un documento en castellano: usar el idioma del caso.

### Ficha (formulario)
- **P2** Faltan campos para criterios de criba, principios del dueño, cuotas de fase A, hechos conocidos y objeto a validar (ver 1.2).
- **P3** El campo «Nombre» de materiales puede quedar vacío; derivarlo del archivo.

---

## 3. Pruebas de aceptación nuevas
1. **Fixture prueba 2**: añadir `fixtures/caso-copias-servidor/` (anonimizado: ficha corregida, línea base, salidas de la ejecución). Esperado sobre la versión adoptada (v1.2): cuerpo 567 / anexo 287–288 palabras; cero «secciones perdidas»; cero alertas de recorte; 6 preguntas abiertas visibles en el informe.
2. **Afirmaciones**: sobre v1.2, cada afirmación tiene cita localizada en el texto; ninguna 🔗 sin fragmento verificado.
3. **Salidas finales**: las cuatro de 1.1 funcionan sin modificar la ejecución original.
4. **Ollama**: una tarea de verificación larga termina sin caer al respaldo, o el informe lo dice de forma destacada.
5. **Revisión asistida**: sobre v1.2 de la prueba 2, el contraste marca cada «tiene que cubrir» de la ficha con su cita, y la versión legible queda como derivada sin tocar la adoptada.
