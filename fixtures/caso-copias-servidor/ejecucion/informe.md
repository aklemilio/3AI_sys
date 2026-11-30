# Informe: Plan de copias de seguridad para servidor-casa

**Objetivo:** Diseñar un plan de copias de seguridad para un servidor doméstico Linux que hoy no tiene copia externa: un plan de una página con pasos y una rutina mensual de comprobación.

## Propuesta final

Versión adoptada: **v1.2** (`faseB/ciclo_1/version_v1.2.md`), tras 1 ciclo(s) de validación.

## Métricas por fase

| Fase | Resultado |
|---|---|
| Fase A | 61 opciones (58 sin IA); 0 fuentes citadas; 0 avisos |
| Fusión | 30 grupos; 20 nuevos frente a la línea base (67%); Jaccard {'E1-E2': 0.52, 'E1-E3': 0.41, 'E2-E3': 0.52}; aportes únicos {'E1': 7, 'E2': 3, 'E3': 3} |
| Criba | 30 evaluadas; 0 eliminadas; 5 con desacuerdo; 9 opciones nuevas |
| Cartera | 11 seleccionadas {'corte': 6, 'etapa': 2, 'dueno': 3}; 19 archivadas (pueden volver) |

## Cartera

- Volcados lógicos coherentes de bases de datos — Entre las 6 primeras
- Rotación física de discos cifrados en otro domicilio — Entre las 6 primeras
- Ensayo mensual de restauración en entorno aislado — Entre las 6 primeras
- Guía impresa de una página sin datos sensibles — Entre las 6 primeras
- Cifrado en el servidor antes de sincronizar — Entre las 6 primeras
- Clasificar datos y excluir lo re-descargable — Entre las 6 primeras
- Automatización secuencial mediante temporizador del sistema — Mejor opción de la etapa «automatización», que faltaba
- Alerta en Windows por antigüedad de archivo testigo — Mejor opción de la etapa «avisos y seguimiento», que faltaba
- Copia local cifrada en disco USB externo — Añadida por decisión del dueño **(decisión del dueño)**
- Convertir PC Windows en copia versionada inmutable — Añadida por decisión del dueño **(decisión del dueño)**
- Guardar claves aparte en sobres o custodia externa — Añadida por decisión del dueño **(decisión del dueño)**

## Ciclos de validación

- **v1** (ciclo 1, constructor): «cuerpo» tiene 625 palabras; el límite es 600.
- **v1.1** (ciclo 1, correccion): Recorte declarado que no se produjo (A9): el documento pasó de 828 a 839 palabras (reducción del -1.3%; se esperaba al menos un 10%).; Recorte declarado que no se produjo (A9): el documento pasó de 828 a 839 palabras (reducción del -1.3%; se esperaba al menos un 10%).; Recorte declarado que no se produjo (A9): el documento pasó de 828 a 839 palabras (reducción del -1.3%; se esperaba al menos un 10%).; Recorte declarado que no se produjo (A9): el documento pasó de 828 a 839 palabras (reducción del -1.3%; se esperaba al menos un 10%).
- **v1.2** (ciclo 1, ultima_pasada): Sección perdida: 1. Qué se protege (C01, A1).; Sección perdida: 2. Programa A: cadena nocturna (C19, C06, C08, C23, A8).; Sección perdida: 3. Programa B: PC y nube (C09, C16, A2–A5).; Sección perdida: 4. Programa C: disco rotado (C12).; Sección perdida: 5. Programa D: sobres (C17, C27, A7).; Sección perdida: 6. Rutina mensual (C24, A4, A6).; Sección perdida: 7. Advertencias honestas.; Sección perdida: Opciones aplazadas.; Sección perdida: Pendiente del dueño.; Recorte declarado que no se produjo (V1-A9, principle): el documento pasó de 839 a 855 palabras (reducción del -1.9%; se esperaba al menos un 10%).; Recorte declarado que no se produjo (V1-N3): el documento pasó de 839 a 855 palabras (reducción del -1.9%; se esperaba al menos un 10%).

## Decisiones del dueño

- 2026-11-27T13:33 · ingesta · ingesta_cerrada: materiales=5
- 2026-11-27T13:49 · linea_base · linea_base: opciones=12
- 2026-11-27T14:15 · cartera · anadir: ids=['C08', 'C09', 'C17'], motivo=Regla 3-2-1: tres copias, dos soportes distintos, una fuera de casa. Copia local con una herramienta de copias deduplicadas y cifradas (por ejemplo restic o Borg) a un disco externo. Copia externa cifrada en la nube. Disco externo en frío que se rota a otro lugar físico. Volcados de las bases de dat
- 2026-11-27T14:30 · fase_b · disposicion: ciclo=1, hallazgo=A1, opcion=Aplicar con cambios: lista blanca previa y aviso sobre cambios internos, por_defecto=True
- 2026-11-27T14:30 · fase_b · disposicion: ciclo=1, hallazgo=A2, opcion=Aplicar con cambios: restringir envío a red local y declarar ubicación como premisa, por_defecto=True
- 2026-11-27T14:30 · fase_b · disposicion: ciclo=1, hallazgo=A3, opcion=Aplicar: separar antigüedad por destino con reintentos y advertencia de equipo apagado, por_defecto=True
- 2026-11-27T14:30 · fase_b · disposicion: ciclo=1, hallazgo=A4, opcion=Aplicar con cambios: subida transaccional nativa y restauración directa desde la dirección remota, por_defecto=True
- 2026-11-27T14:30 · fase_b · disposicion: ciclo=1, hallazgo=A5, opcion=Aplicar: receptor nativo de solo añadir, exclusión de sincronización y prueba en el alta, por_defecto=True
- 2026-11-27T14:30 · fase_b · disposicion: ciclo=1, hallazgo=A6, opcion=Aplicar con cambios: muestreo rotatorio mensual, traslado separado y ajuste tras la primera copia, por_defecto=True
- 2026-11-27T14:30 · fase_b · disposicion: ciclo=1, hallazgo=A7, opcion=Aplicar: probar la frase nueva y actualizar ambos sobres antes de retirar el acceso anterior, por_defecto=True
- 2026-11-27T14:30 · fase_b · disposicion: ciclo=1, hallazgo=A8, opcion=Aplicar con cambios: volcado transaccional nativo, ensayo inicial antes de podar y aviso honesto, por_defecto=True
- 2026-11-27T14:30 · fase_b · disposicion: ciclo=1, hallazgo=A9, opcion=Aplicar: eliminar repeticiones entre los pasos diarios y la rutina mensual hasta bajar de 600 palabras, por_defecto=True
- 2026-11-27T14:30 · fase_b · disposicion: ciclo=1, hallazgo=Puesta en servicio comprobable, opcion=Aplicar con cambios: condición única de alta en tres hitos verificados, por_defecto=True
- 2026-11-27T14:30 · fase_b · disposicion: ciclo=1, hallazgo=Referencia de integridad por generación, opcion=Rechazar: usar la verificación criptográfica integrada en la propia herramienta de copias, por_defecto=True
- 2026-11-30T10:24 · fase_b · cierre_ciclo: ciclo=1, accion=ultima_pasada, motivo=Aplicar las condiciones de los evaluadores. «Nada se ejecuta en el servidor» se refería a la prueba, no al plan: el plan describe lo que se implantará. Comprobar el proveedor y el método de la nube con el repositorio real pasa a ser un hito de puesta en servicio, no un requisito que el plan pueda demostrar. Mantener el cuerpo por debajo de 600 palabras.
- 2026-11-30T11:06 · fase_b · cierre_ciclo: ciclo=1, accion=adoptar, motivo=

## Avisos del proceso

- 2026-11-27T13:52 · fusion V: falló la tarea por partes (Fusión troceada (entre etapas): faltan [] y sobran o se repiten ['E0:O2'].). Se usa el modelo de respaldo, fuera de la rotación.
- 2026-11-27T14:18 · b1_verificacion claims: falló la tarea por partes (Trozo 1: La respuesta de Ollama se cortó por longitud. Se descarta.). Se usa el modelo de respaldo, fuera de la rotación.
- 2026-11-27T14:21 · b1_arbitraje arbitro: el modelo falló (La respuesta de Ollama se cortó por longitud. Se descarta.). Se usa el modelo de respaldo, fuera de la rotación.
- 2026-11-30T10:39 · b1_ultima_pasada constructor: el modelo no respondió («claude» no respondió en 900 s.). La ficha queda para el modo manual.

## Tiempo y consumo por fase

| Fase | Llamadas | Fallidas | Tiempo (reloj) | Tiempo (suma de llamadas) | Tokens entrada / salida | Coste conocido |
|---|---|---|---|---|---|---|
| Fase A | 3 | 0 | 2.3 min | 5.5 min | 6.559 / 24.584 | 0.29 USD |
| Fusión | 5 | 0 | 3.3 min | 3.3 min | 21.627 / 10.508 | — |
| Criba | 3 | 0 | 0.9 min | 2.0 min | 16.493 / 10.206 | 0.18 USD |
| Fase B, ciclo 1 | 15 | 3 | 4116.7 min | 40.6 min | 90.062 / 163.038 | 2.90 USD |

El tiempo de reloj va de la primera a la última llamada de la fase (las llamadas en paralelo se solapan). El coste es el que informa el proveedor o el calculado con los precios del perfil; con suscripción es orientativo. 4 llamadas no traen datos de consumo.

## Fuentes



El motor descarga cada fuente citada y busca el fragmento en la página. Nada se marca como verificado sin fragmento comprobado.

## Método

Recuento de palabras: Se sustituyen por espacios los símbolos | * # y la comilla invertida; se separa por espacios; se descartan las piezas formadas solo por guiones ASCII (viñetas y separadores de tabla). Las rayas tipográficas (—, –) cuentan como palabra.
Fases: Ingesta de materiales → Encuadre y ficha del caso → Línea base → Fase A: abrir opciones → Verificación de la fase A → Fusión de opciones → Criba ciega → Agregación → Cartera por regla → Fase B: validar → Informe y entregable final.
