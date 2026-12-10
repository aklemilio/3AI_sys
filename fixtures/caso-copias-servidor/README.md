# Caso de prueba 2: plan de copias de un servidor doméstico

Ejecución real de la prueba 2 (27–30 nov 2026), copiada de `ejecuciones/` y anonimizada. Sirve para las pruebas de aceptación de `ADDENDUM-prueba2.md` (§3) en `tests/test_caso_copias_servidor.py`.

## Anonimización

Cada dato identificativo se sustituyó por **una sola palabra**, para que los recuentos no cambien:

| Original | Sustituto |
|---|---|
| nombre del servidor | `servidor-casa` |
| ciudad | `[ciudad]` |
| país (y su gentilicio) | `[país]`, `[nacional]` (`[country]`, `[national]` en inglés) |
| red privada | `[VPN]` |
| gestor de proyectos | `[gestor]` |

No contiene direcciones IP, nombres de equipos, rutas ni claves (la ficha ya los prohibía).

## Contenido

`ejecucion/` conserva la estructura de una ejecución, así que se abre con `Ejecucion.abrir`:

- `ficha.json`, `linea_base.json`, `materiales/`: el encuadre tal como se usó (con sus errores: la limitación del SAI está en «contexto»).
- `faseA/`, `criba/`, `grupos.json`, `ranking.json`, `cartera.json`: fase A, criba y cartera.
- `faseB/ciclo_1/`: versiones v1, v1.1 y v1.2 (adoptada), registros de cambios, notas del verificador, ataque, tarjetas, disposiciones y veredictos.
- `respuestas/fusion/V_trozo04_intento1.txt`: la respuesta de la fusión que repitió `E0:O2` en dos grupos.
- `decisiones.jsonl`, `llamadas.jsonl`, `informe.md`, `run.json`: decisiones, tiempos, consumo e informe.

No se copiaron `prompts/` ni el resto de `respuestas/`: repiten lo anterior.

## Valores esperados (sobre v1.2, la versión adoptada)

- Cuerpo 567 palabras, anexo 288 (límites 600 y 300).
- Cero alertas de recorte (v1.1: el cuerpo pasó de 625 a 586; v1.2: de 586 a 567; los dos dentro del límite).
- Las 7 secciones renombradas (sin códigos ni numeración) se reconocen; «Opciones aplazadas» pasó a línea de texto. La única sección perdida es «Pendiente del dueño», que el constructor borró: es un fallo real, no una falsa alarma.
- Las 6 preguntas abiertas para el dueño están en `faseB/ciclo_1/cambios_v1.2.json`. Con el motor del hito 7, la misma salida del constructor conserva la sección «Pendiente del dueño» con las 6 preguntas (la escribe el motor y no cuenta en los límites) y el informe las muestra.
- La ejecución real no tiene afirmaciones de v1.2 (solo de v1): el panel de la propuesta lo avisa. Las pruebas del hito 7 vuelven a extraerlas sobre v1.2 con cita literal.
