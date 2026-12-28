# Propuesta SSB-131: preparación de la idea antes del consejo

Estado: **aprobada por el dueño el 2026-12-21**, con las recomendaciones del §10:
entrevistador Claude y prueba de claridad con un modelo de otra familia; los supuestos
críticos pasan al consejo como blancos (cambio de papeles aprobado); privacidad opción a;
ventana de configuración del §7 bis. Queda abierta la idea para la prueba real (entrega 4).

## 1. Problema

Una idea verde o ambigua que entra directamente al consejo produce críticas genéricas
(«falta definir el público», «depende del presupuesto»). Los modelos discuten qué quiso
decir el usuario en lugar de si sus supuestos se sostienen. Hasta ahora el tema se
construía fuera, en un chat. El MVP tiene que hacerlo dentro, porque será un producto web
para cualquier persona, no solo para el dueño.

El encuadre asistido actual (H10) no resuelve esto. Propone la ficha a partir de lo que ya
hay, pero no pregunta, no detecta lo que falta y no decide si la idea está lista.

## 2. Idea central

Una **fase 0, «Preparar la idea»**: una conversación uno a uno entre el usuario y **un**
modelo en la nube, que hace de entrevistador. No es un consejo, porque en esta etapa
varios modelos solo multiplicarían el ruido. La conversación termina con una **ficha de la
idea** de una página, que alimenta directamente la ingesta y la ficha del encargo.

Tres reglas heredadas del motor:

- **El modelo propone y el motor decide.** El modelo valora cada apartado y el motor
  calcula si la idea está lista, con una regla fija.
- **Nada sale sin propuesta.** Cada pregunta trae por qué importa y un ejemplo de
  respuesta concreta para esa idea.
- **«No lo sé» es una respuesta válida.** No bloquea: se convierte en un supuesto
  declarado que el consejo tendrá que probar. Lo importante no es que todo esté
  respondido, sino que todo esté tratado.

## 3. Apartados que se comprueban

**Comunes a todo encargo** (los cinco del dueño):

1. Problema y usuario: a quién le duele y cómo lo resuelve hoy.
2. Propuesta o hipótesis central: qué propone y por qué sería mejor.
3. Supuestos críticos: las 3 a 5 cosas que tienen que ser ciertas. Cada una con «cómo
   sabríamos que es falsa».
4. Restricciones: presupuesto, tiempo, tecnología, regulación, canal.
5. Criterio de éxito: qué métrica o resultado validaría la idea.

Más dos apartados que el informe de las pruebas echa en falta: **fuera de alcance** (lo
que no se quiere discutir) y **lo que ya se probó o se descartó**.

**Según el tipo de encargo**, porque no todo es una idea de negocio:

| Tipo | Apartados adicionales |
|---|---|
| Validar y encaminar una idea | Alternativas actuales o competencia, primer paso que se puede dar |
| Explorar opciones (p. ej., caso médico) | Situación y su historia, qué se intentó y con qué resultado, especialidades que deberían opinar, qué cuenta como solución |
| Mejorar un documento | Para quién es el documento, qué decisión o efecto debe provocar |
| Estudiar un documento | Qué preocupa, desde qué puntos de vista |

Los apartados de los tipos aparcados (validar idea, estudiar documento) quedan definidos
para el futuro; las entregas usan primero «Explorar opciones» y «Mejorar un documento».

## 4. Cómo funciona un turno

1. El usuario escribe su idea en texto libre (y puede adjuntar materiales en texto).
2. En cada turno el modelo recibe la idea, la conversación completa y el estado de los
   apartados. Responde en JSON:
   - el estado de cada apartado (`falta`, `vago` o `suficiente`), con la **cita literal**
     de las palabras del usuario que lo respaldan. El motor comprueba la cita, como ya
     hace con las afirmaciones; un apartado sin cita localizable no cuenta como suficiente;
   - **como máximo tres preguntas**, cada una con su apartado, por qué importa y una
     respuesta de ejemplo;
   - el borrador vigente de la ficha de la idea.
3. Contra el ruido genérico: el prompt prohíbe preguntas que valdrían para cualquier idea
   y obliga a que cada pregunta nombre algo concreto de lo dicho. El motor rechaza las
   preguntas sobre un apartado que ya está `suficiente`.
4. El usuario responde, dice «no lo sé» o marca una pregunta como «no aplica».

Cada turno es independiente: se reenvía todo el estado. Funciona igual con las CLI de hoy
y con las API de un producto web.

## 5. ¿Está lista? (lo decide el motor)

- **Lista**: todos los apartados son `suficiente` o están declarados como desconocidos, y
  hay al menos tres supuestos críticos con su prueba de falsedad.
- **Lista con huecos**: algún apartado está `vago` o `falta`, pero el problema y la hipótesis
  están `suficiente` y hay al menos tres supuestos con su prueba de falsedad. Un «no lo sé»
  en los supuestos no lo impide (cambio aprobado por el dueño el 2026-12-28).
- **No lista**: falta el problema, la hipótesis o los supuestos.

El usuario puede lanzar igualmente una idea «no lista». En ese caso escribe el motivo, que
queda registrado y aparece en el informe final, como ya pasa con las decisiones del dueño.

**Prueba de claridad (opcional, recomendada):** antes de cerrar, un **segundo** modelo en
la nube lee solo la ficha de la idea, sin la conversación, y dice qué entendería distinto
o qué tendría que suponer. Es la comprobación más directa de que el consejo no discutirá
qué quiso decir el usuario. Cuesta una llamada.

## 6. Salida: la ficha de la idea

Una página como máximo (`idea.md` + `idea.json`), editable y aprobada por el usuario:
problema y usuario, hipótesis, supuestos críticos (con la prueba de falsedad de cada uno),
restricciones, criterio de éxito, fuera de alcance, ya probado, desconocidos declarados y
los apartados del tipo de encargo.

**Paso a la ingesta, sin otra llamada a un modelo:**

- La ficha de la idea entra como material «objeto a validar».
- La ficha del encargo se rellena **de forma determinista** a partir de la ficha de la
  idea: restricciones → restricciones; ya probado → hechos conocidos; criterio de éxito →
  tiene que cubrir; fuera de alcance → prohibiciones; especialidades → panel. Sigue la
  misma regla de H10: los números no se rellenan, solo se muestran.
- **Los supuestos críticos pasan a ser un campo nuevo de la ficha del encargo.** El
  atacante y las miradas expertas los reciben como blancos explícitos. El informe dice,
  para cada supuesto, si se sostiene, cae o queda abierto. Esto es lo que convierte la
  preparación en un análisis profundo, y **cambia reglas de los papeles** (attacker,
  expert-review, specialist-review, builder): necesita tu aprobación.

## 7. Producto independiente

- La interfaz tendrá una sección nueva, **«Ideas»**, separada de las ejecuciones. Una idea
  guarda su conversación y su ficha (`ideas/<id>/conversacion.jsonl`, `idea.json`) y
  puede lanzar varias ejecuciones (p. ej., una en Normal y otra en Alto, o una versión
  revisada).
- **Solo modelos en la nube**, nunca el servidor. El entrevistador es configurable en el
  perfil (`[preparacion]`), con un modelo por nivel. Para el MVP usamos las CLI que ya
  funcionan; en el producto web serán llamadas a API detrás del mismo adaptador.
- No hay búsqueda web en la preparación: el objetivo es aclarar lo que el usuario quiere
  decir, no investigar. La investigación es trabajo del consejo.
- El papel nuevo será `skills/interviewer/SKILL.md`, con los prompts en inglés, y el
  motor nuevo irá en `tresia/motor/preparacion.py`.

## 7 bis. Ventana de configuración: el usuario elige los modelos

Antes de arrancar, el usuario abre una ventana de configuración con un **catálogo de
modelos**. Al elegir el nivel (Normal o Alto), los modelos por defecto de ese nivel
aparecen marcados. Puede dejarlos tal cual, que es lo habitual, o cambiarlos.

**Qué se elige (por papel, no por modelo suelto):**

| Papel | Cuántos | Por defecto |
|---|---|---|
| Entrevistador (fase 0) | 1 | según el nivel |
| Prueba de claridad | 1 | de otra familia que el entrevistador |
| Consejo (rotación A, B, C) | 3 | los tres del nivel |
| Verificador | 1 | Qwen en Normal, el respaldo en la nube en Alto |

La anonimización no se elige: sigue siendo local mientras no se decida la opción c del §8.

**Catálogo** (`perfiles/catalogo.toml`, sin claves). Por cada modelo guarda el nombre
visible, la familia, cómo se llama (CLI hoy, API en la web), si busca en la web, el
contexto, una etiqueta de coste y velocidad, y si está **disponible** en esta instalación
(CLI instalada o clave configurada). Un modelo no disponible se muestra, pero no se puede
marcar.

**Reglas que comprueba el motor** (al guardar, con un mensaje claro y una propuesta de
arreglo, nunca un simple «no»):

- Los tres del consejo deben ser **distintos**. Si son de la misma familia, solo se avisa,
  porque la diversidad de familias es lo que da valor a las tres IA.
- El verificador no puede estar en el consejo (regla actual).
- En «Explorar opciones», los tres del consejo deben poder buscar en la web.
- La prueba de claridad, de otro modelo que el entrevistador.
- Antes de arrancar se muestra una **estimación de llamadas** para ese tipo de encargo y
  ese tamaño de panel (la fórmula ya se conoce por las pruebas), marcando las de los
  modelos caros.

**Lo que no cambia:** durante la ejecución la interfaz sigue sin decir quién es A, B o C.
El usuario elige el conjunto de modelos, pero el motor reparte las letras al azar al
arrancar. Así se mantiene la evaluación a ciegas. El informe final lista los modelos
usados (sin decir cuál dijo qué), por trazabilidad.

**Hecho en la entrega 3 (2026-12-28).** La fila «Prueba de claridad» llegó con la entrega 4: el
modelo se elige en la página de la idea, junto al botón de la prueba.

**Dónde se guarda:** la selección queda en la ejecución (`run.json`, `config.modelos`), y una
idea relanzada la reutiliza. En el producto web habrá además unos valores por defecto
**por usuario**. En el MVP basta con los del nivel en el perfil.

## 8. Privacidad (punto abierto)

La conversación va a la nube **antes** de la anonimización, y hoy la anonimización solo
admite un modelo local. Hay tres opciones:

- **a) Recomendada para el MVP:** aviso visible («no escribas nombres ni datos que
  identifiquen a personas») + la parte de **reglas** de la anonimización (sin modelo,
  local) aplicada a cada mensaje antes de enviarlo. La ficha de la idea ya sale limpia
  hacia la ingesta.
- **b)** Solo el aviso.
- **c)** Anonimización con modelo en la nube. Es lo que necesitará el producto web, pero
  cambia la regla actual «nunca en la nube» y conviene decidirlo aparte.

## 9. Entregas (cada una con su rama y su PR a `main`)

1. **Motor y papel**: `interviewer`, apartados por tipo, esquema JSON, comprobación de
   citas, regla de «lista», ficha de la idea y paso determinista a la ficha del encargo.
   Pruebas con un adaptador simulado y una llamada real.
2. **Interfaz**: sección «Ideas», conversación con un panel de apartados con semáforo,
   edición y aprobación de la ficha, botón «Lanzar al consejo» que crea la ejecución ya
   rellena. Comprobación en el navegador.
3. **Ventana de configuración**: catálogo, valores por defecto por nivel, reglas de
   selección, estimación de llamadas y letras al azar. Es independiente de la entrega 1
   y también sirve para las ejecuciones actuales, así que puede ir antes.
4. **Supuestos en el consejo** (requiere aprobar el cambio de los papeles): campo de
   supuestos en la ficha, atacante y miradas apuntando a ellos, sección del informe por
   supuesto, y prueba de claridad con un segundo modelo. Prueba real con una idea tuya.

**Reglas de la entrega 4 (2026-12-28):**

- Cada supuesto recibe un veredicto (cae, se sostiene o abierto) del atacante y de cada mirada
  experta o especialidad. El motor cuenta modelos, no respuestas: **cae** si al menos dos lo dan
  por falso y son mayoría; **se sostiene** si al menos dos lo sostienen y ninguno lo da por falso;
  lo demás **queda abierto**, con la prueba más barata que lo cerraría.
- La palabra del dueño no basta para sostener un supuesto, aunque esté en los hechos conocidos.
- Lo que la persona dijo no saber entra como «No se sabe: …» y también se valora.
- Sin caras en la ficha solo valora el atacante, así que todo queda abierto: la ficha avisa.
- El verificador, los evaluadores y los investigadores no reciben los supuestos.

## 10. Decisiones que necesito

1. ¿Apruebas la fase 0 tal como está (un entrevistador, la regla de «lista» del motor y
   «no lo sé» como supuesto declarado)?
2. ¿Qué modelo hace de entrevistador? Mi recomendación es Claude, con el modelo que
   corresponda al nivel, y uno de otra familia (Gemini o Codex) para la prueba de claridad.
3. ¿Los supuestos críticos pasan al consejo como blancos explícitos (cambia las reglas de
   cuatro papeles)?
4. Privacidad: ¿opción a, b o c?
5. Ventana de configuración: ¿apruebas el §7 bis, con las letras repartidas al azar y el
   informe listando los modelos usados?
6. Para la prueba real de la entrega 4: ¿con qué idea? (¿una oportunidad del Opportunity
   Radar?)
