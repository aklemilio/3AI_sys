# Propuesta SSB-135: comprobar las leyes y páginas web citadas

Estado: **aprobada por el dueño el 2026-12-29**, con las cinco recomendaciones del §10.

## 1. Problema

En los casos no médicos, el motor solo comprueba artículos de PubMed y Europe PMC. En el
primer consejo real sobre una idea de negocio, 133 de las 134 fuentes del informe quedaron
«sin comprobar». La revisión crítica señaló además imprecisiones en varias normas citadas.

## 2. Qué se midió (2026-12-29)

Se abrieron, solo para leer, las 115 direcciones distintas del informe y del resumen de ese
consejo:

| Resultado | Direcciones |
|---|---|
| Página web con texto que se puede leer | 61 |
| PDF (hoy el motor no los lee) | 20 |
| El sitio rechaza programas automáticos (15 son de Légifrance) | 22 |
| Dirección que no existe (error 404) | 4 |
| Página que responde sin texto útil | 4 |
| Otros fallos | 4 |

Además:

- **38 de las 134 fuentes del informe no traen dirección.** No hay nada que abrir.
- **El motor no sabe qué dice cada fuente.** Los modelos solo indican que la fuente apoya
  una hipótesis general, no el dato concreto. Sin eso, abrir la página no demuestra nada.
- **El BOE tiene un servicio oficial de datos** que funciona sin clave: da el texto por
  artículo e indica si la norma está derogada. Leer el artículo evita manejar leyes
  enteras, que llegan al millón de caracteres.

Conclusión: se podría leer cerca del 70 % de las direcciones (81 de 115). El resto
necesita que las abra una persona, y el informe tiene que decirlo.

## 3. Idea central

Cada fuente pasa por dos preguntas distintas, y el informe enseña las dos respuestas:

1. **¿Existe y es la que dice ser?** Lo responde el motor, sin modelos.
2. **¿Dice lo que se le atribuye?** Lo propone un modelo con una cita literal, y el motor
   comprueba que la cita está en el texto descargado.

Reglas que se mantienen: nada se marca como comprobado sin cita literal, y nada se borra
porque una fuente falle. Se marca, para que decida el dueño.

## 4. Cómo funcionaría

1. **Pedir el dato, no solo la fuente.** Por cada referencia, los investigadores generales
   y el papel de propuestas finales añaden dos campos: qué dato concreto sostiene
   (`claim`) y el pasaje que lo dice (`quote`). En las leyes, también el artículo.
2. **Abrir.** El motor descarga cada dirección una sola vez. Las normas españolas del BOE
   se leen por el servicio oficial, artículo por artículo.
3. **Comprobar la identidad.** Compara el título con el contenido. En el BOE, mira también
   si la norma está derogada.
4. **Buscar el pasaje.** Si la cita aparece literal, la fuente pasa al paso 5 con ese
   pasaje. Si no aparece, el motor elige los fragmentos de la página más cercanos al dato.
5. **Comparar.** El verificador dice si esos fragmentos apoyan el dato, en parte o no, y
   copia la frase. El motor rechaza las frases que no estén en el texto.

### Resultado de cada fuente

| Estado | Qué significa |
|---|---|
| Comprobada | Se abrió y una frase literal apoya el dato |
| Apoya en parte | Dice algo parecido, más débil o para otro caso |
| No lo dice | Se abrió y no se encontró apoyo en los fragmentos revisados |
| Norma derogada | El BOE indica que ya no está vigente |
| Dirección rota | La página no existe |
| Ábrela tú | El sitio no admite programas, o no hay texto que leer |
| Sin dirección | El modelo no dio enlace |

## 5. Cuándo se hace y cuánto cuesta

- **Tras la última ronda, antes del panel.** Así los especialistas ya saben qué fuentes
  fallan. Se repite después del panel, solo con las fuentes que añadan los expertos. (Los
  artículos médicos se siguen comprobando al final de la investigación.)
- **Otra vez tras las propuestas finales,** solo con las fuentes nuevas y antes de escribir
  el resumen. Si ninguna fuente de una propuesta queda comprobada, el resumen lo dice.
- **Abrir y comprobar la identidad no gasta llamadas.** Comparar sí: con 4 fuentes por
  llamada, un tope de 40 fuentes son unas 10 llamadas al verificador.
- **Orden de prioridad para el tope:** fuentes de las propuestas finales, después las de
  los supuestos que caen y después las más citadas. Lo que quede fuera se indica como «sin
  comparar».
  *Entrega 2:* primero las que traen un dato concreto y, entre ellas, las más citadas. Hasta
  30 antes del panel; el resto queda para lo que añadan los expertos. Al comparar todavía no
  hay supuestos resueltos ni propuestas.
  *Entrega 3:* el tope se reparte: 24 antes del panel, hasta 28 después y el resto, 12 como
  mínimo, para las propuestas finales. No se da prioridad a los supuestos que caen, porque
  se resuelven cuando la mayor parte ya está comparada.

## 6. Qué vería el dueño

- El informe empieza la sección «Fuentes» con el recuento y pone delante **las que fallan**.
- Cada fuente comprobada muestra la frase literal que la respalda.
- Las de «Ábrela tú» salen en una lista corta con el enlace y el dato que hay que buscar.
  El dueño marca «Lo dice» o «No lo dice», y queda registrado como comprobación suya.
- En una ejecución ya terminada, un botón «Comprobar las fuentes» crea un **anexo aparte**.
  El informe aprobado no cambia.

En esas ejecuciones no hay dato concreto por fuente. El verificador usaría las frases del
informe que citan cada una, así que el resultado será menos preciso.

## 7. Seguridad y privacidad

- Las direcciones vienen de un modelo: el motor solo abre páginas públicas por http o
  https. Rechaza direcciones de la red local, también si llega a ellas por una redirección.
- Límites de tamaño y de tiempo, pocas descargas a la vez y pausa entre las del mismo sitio.
- El texto descargado se trata como datos: si contiene instrucciones, no se obedecen.
- No se esquivan los bloqueos de los sitios. Si rechazan programas, la fuente va a «Ábrela tú».
- Solo se envía la dirección. En los casos marcados «solo local» no se abre nada.

## 8. Lo que no resuelve

- Que una fuente diga algo no significa que sea cierto ni que se aplique al caso.
- «No lo dice» puede ser un fallo al elegir los fragmentos en un texto muy largo.
- No detecta la norma o la sentencia que falta por citar.
- No sustituye al abogado ni al asesor.

## 9. Entregas

1. **Abrir e identificar.** Descarga segura, BOE, estados sin modelo, lista «Ábrela tú» y
   anexo para ejecuciones terminadas. Ya detecta direcciones rotas y normas derogadas.
2. **Comparar el dato.** Campos nuevos en los papeles, lectura de PDF, fragmentos y
   comparación con cita literal.
3. **Propuestas y resumen.** Segunda comprobación, avisos en el resumen y marcas del dueño.

**Aceptación:** con las fuentes del consejo real, las 4 direcciones rotas salen como rotas,
las de Légifrance como «Ábrela tú» y ninguna fuente sale «Comprobada» sin frase literal
localizada. Además, el dueño revisa a mano 10 fuentes comprobadas y coinciden al menos 9.

## 10. Decisiones del dueño

| Nº | Decisión | Recomendación |
|---|---|---|
| 1 | Cambiar los papeles `researcher-general` y `final-proposals` para pedir el dato y el pasaje | Sí: sin eso no se puede comprobar lo que dice la fuente |
| 2 | Añadir la dependencia `pypdf` para leer PDF con texto | Sí: son 20 de 115 direcciones, y sirve también para SSB-132 |
| 3 | Leyes francesas: dejarlas en «Ábrela tú», o darse de alta en el servicio oficial de Légifrance (habría que confirmar condiciones y clave) | Empezar por «Ábrela tú» |
| 4 | Modelo que compara: el verificador del nivel elegido, o siempre uno en la nube | El verificador del nivel, como ahora |
| 5 | Tope de fuentes que se comparan por consejo | 40 |
