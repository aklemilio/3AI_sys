# Plan de copias de seguridad del servidor doméstico

Regla 3-2-1 con comprobación mensual. Es un plan: nada se ejecuta en el servidor.

## 1. Qué se protege (C01)

| Clase | Ejemplos | Destinos |
|---|---|---|
| Crítico | BD, configuración, documentos | USB, PC, nube, disco rotado |
| Crítico y sensible | voces de colaboradores | USB, PC, disco rotado; nunca la nube |
| Re-descargable | imágenes, medios, paquetes | ninguno; se anota cómo recuperarlo |

## 2. Programa A: cadena nocturna (C19, C06, C08, C23)

1. Un único temporizador systemd con Persistent=true se lanza cada noche, fuera de la franja habitual de cortes de luz, y ejecuta en orden:
   1. Volcado nativo de cada base dentro de su contenedor, en una carpeta temporal con permisos restrictivos. Se publica solo si termina con código 0 y supera un tamaño mínimo.
   2. Copia deduplicada y cifrada (restic o Borg) al USB local, con retención diaria, semanal y mensual.
   3. Verificación rápida y limpieza por retención.
   4. Si un paso falla, la secuencia se detiene. Solo una ejecución completa actualiza el fichero testigo.
2. El PC Windows lee el testigo por [VPN] al arrancar y a diario. Avisa si supera 48 h; para la nube, el umbral es mayor.

## 3. Programa B: segunda copia y nube a través del PC (C09, C16, decisión del dueño)

1. El servidor cifra antes de enviar y escribe por [VPN] dos repositorios en el PC: «completo» y «nube» (sin voces). El PC solo maneja bloques cifrados.
2. El destino en el PC solo acepta añadir: el servidor no puede borrar el historial. La poda la hace el dueño a mano.
3. Syncthing en el PC pasa a «solo recibir» con versionado escalonado. Sincronizar no es copiar.
4. Con cada generación cerrada, el PC sube el repositorio «nube» a un almacenamiento con versionado. Proveedor pendiente.

## 4. Programa C: disco en frío fuera de casa (C12)

Dos discos cifrados: uno desconectado en casa y otro en un domicilio de confianza en el [país]. Cada mes se actualiza y verifica el de casa, se lleva fuera y solo entonces se trae el otro, así que siempre queda una generación fuera. Se anota la fecha de la última copia externa válida.

## 5. Programa D: sobre de continuidad (C17, C27)

- Frases de paso en papel, en dos sobres sellados: uno en casa y otro con una persona de confianza, nunca junto al disco rotado.
- Guía impresa de una página, fechada y sin claves, IP, nombres de equipos ni rutas: qué se copia, dónde, cómo restaurar y dónde están los sobres. Se guarda junto al disco rotado.

## 6. Rutina mensual (mismo día, 30–45 min) (C24)

1. Revisar el testigo y los avisos del mes.
2. Desde cada copia (USB, PC, nube desde el PC y disco que sale de casa):
   - restaurar un archivo al azar y comparar su hash con la referencia de su generación;
   - restaurar el último volcado de cada base en un contenedor temporal aislado y hacer una consulta de control.
   Alternar proyectos cada mes y borrar lo restaurado al terminar.
3. Rotar el disco (Programa C).
4. Revisar la clasificación si se añadió un servicio.
5. Si cambió alguna clave, comprobar que la frase escrita abre el repositorio.
6. Anotar fecha y resultado en el registro y actualizar la fecha de la guía.

## 7. Advertencias honestas

- USB y PC están bajo el mismo techo. Ante incendio o robo solo sobreviven el disco rotado y la nube; las voces dependen de un solo disco con hasta un mes de antigüedad.
- El USB queda conectado: un ataque al servidor puede alcanzarlo. Lo compensan el destino del PC que solo acepta añadir y el disco en frío.
- Con el PC apagado, ni la segunda copia ni la nube avanzan; el aviso lo detecta.
- Una copia cifrada sin su sobre es una copia perdida.

# Annex

## Soporte de las afirmaciones

El registro de fuentes está vacío; no se cita ninguna URL. Todo se apoya en razonamiento:

1. **Se cumple 3-2-1.** Premisas: además del original hay cuatro copias (USB, PC, nube, disco rotado); soportes distintos (USB, disco del PC, nube); disco rotado y nube fuera de casa.
2. **Las voces no salen del [país].** Premisas: restricción de los materiales; el repositorio «nube» las excluye; la custodia física está en el [país].
3. **La nube se sube desde el PC.** Premisa: el servidor no tiene internet y se accede por [VPN].
4. **Persistent=true recupera ejecuciones perdidas por cortes.** Premisa: condición del cribado de C19.
5. **Los volcados evitan copias corruptas de bases vivas.** Premisa: condición del cribado de C06.
6. **Un servidor comprometido no puede borrar el historial del PC.** Premisa: destino que solo acepta añadir y poda manual.
7. **Siempre queda una generación fuera.** Premisa: el disco nuevo sale antes de que vuelva el otro.
8. **La pérdida fuera de casa puede llegar a un mes.** Premisa: rotación mensual.
9. **Syncthing no es una copia.** Premisa: replica los borrados; solo el versionado permite recuperarlos.

## Opciones aplazadas

Ninguna. Las once opciones están integradas.

## Pendiente del dueño

Ver las preguntas abiertas.
