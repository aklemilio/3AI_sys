# Plan de copias de seguridad del servidor doméstico

Regla 3-2-1 y comprobación mensual; nada se ejecuta en el servidor.

## 1. Qué se protege (C01, A1)

- Apto para nube (lista blanca autorizada): USB, PC, nube, disco rotado.
- Resto crítico (voces, bases mixtas, sin clasificar): USB, PC, disco rotado.
- Re-descargable (imágenes, medios, paquetes): se anota cómo recuperarlo.

El dueño autoriza la lista blanca antes de la primera subida; lo nuevo o modificado espera revalidación.

## 2. Programa A: cadena nocturna (C19, C06, C08, C23, A8)

Un temporizador systemd (Persistent=true, fuera de la franja de cortes) ejecuta, parando al primer fallo:
1. Volcado transaccional nativo de cada base en su contenedor, a una carpeta temporal restringida; publicado con código 0 y tamaño mínimo.
2. Copia deduplicada y cifrada (restic o Borg) al USB con retención escalonada; verificación rápida, poda y testigo «USB».

Antes de activar publicación y poda: fijar por motor modo coherente y objetos necesarios, y restaurar un volcado por base con su consulta de control; repetir si cambia el método.

## 3. Programa B: PC y nube (C09, C16, A2–A5)

1. Premisa: servidor, USB y PC están en el [país]. El servidor cifra y envía al PC, solo por la LAN doméstica, «completo» y «nube» (lista blanca); sin LAN, aplaza y anota.
2. Antes del primer envío: receptor nativo de solo añadir, credenciales de poda separadas y prueba con la cuenta del servidor en un repositorio de prueba: añade, no borra ni sustituye.
3. Repositorios fuera de Syncthing («solo recibir», con versionado).
4. El PC sube «nube» de forma transaccional nativa a un almacenamiento versionado (proveedor pendiente), conservando la última generación remota válida.
5. Reintentos hasta confirmar; testigos «PC» y «nube». El PC, al arrancar y a diario, avisa si superan 48 h (USB), 72 h (PC) o 7 días (nube).

## 4. Programa C: disco rotado (C12)

Dos discos cifrados: uno desconectado en casa, otro en un domicilio de confianza en el [país]. Cada mes se actualiza y verifica el de casa, sale y después vuelve el otro; se anota la fecha.

## 5. Programa D: sobres (C17, C27, A7)

- Frases de paso en dos sobres sellados (casa y persona de confianza), nunca junto al disco rotado.
- Al cambiar una frase: probarla desde un equipo de recuperación y actualizar ambos sobres antes de retirar la anterior, guardada mientras la usen discos vigentes.
- Guía impresa y fechada, sin claves, IP, equipos ni rutas: qué se copia, dónde, cómo restaurar y dónde están los sobres; va con el disco rotado.

## 6. Rutina mensual (C24, A4, A6)

1. Revisar avisos.
2. Restaurar según el calendario un archivo al azar, comparando su hash, y cada volcado en un contenedor aislado con su consulta de control; borrar lo restaurado. La nube se lee desde la dirección remota, sin acceso local.
3. Rotar el disco (Programa C) aparte.
4. Anotar resultado, tiempo y espacio; fechar la guía.

La primera ronda completa mide tiempo, descarga, traslado y espacio en el PC, y fija presupuesto, umbral de poda y calendario con intervalo máximo por base y destino.

## 7. Advertencias honestas

- Ante incendio o robo solo quedan disco rotado y nube; lo no apto para nube, en un disco de hasta un mes.
- Un servidor atacado alcanza el USB; quedan el PC de solo añadir y el disco en frío.
- PC apagado: ni PC ni nube avanzan, y nadie avisa.
- Pueden pasar inadvertidos un cambio interno que meta voces en una base de la lista blanca o un volcado posterior defectuoso.
- Una copia cifrada sin su sobre está perdida.

# Annex

## Soporte de las afirmaciones

El registro de fuentes está vacío; no se cita ninguna URL. Todo se apoya en razonamiento:

1. **Se cumple 3-2-1.** Premisas: cuatro copias además del original (USB, PC, nube, disco rotado); soportes distintos; disco rotado y nube fuera de casa.
2. **Las voces no salen del [país].** Premisas: servidor, USB y PC en el [país] (premisa declarada, pendiente de confirmar); envío solo por la LAN; «nube» solo admite la lista blanca; custodia del disco en el [país].
3. **La nube se sube desde el PC.** Premisa: el servidor no tiene internet.
4. **Persistent=true recupera ejecuciones perdidas por cortes.** Premisa: condición del cribado de C19.
5. **Los volcados son coherentes.** Premisas: modo transaccional nativo por motor; ensayo de restauración antes de publicar y podar (C06, A8).
6. **El servidor no puede borrar el historial del PC.** Premisas: receptor de solo añadir probado en el alta; credenciales de poda separadas; repositorios fuera de Syncthing.
7. **Siempre queda una generación fuera.** Premisa: el disco nuevo sale antes de que vuelva el otro.
8. **La pérdida fuera de casa puede llegar a un mes.** Premisa: rotación mensual.
9. **Syncthing no es una copia.** Premisa: replica los borrados; solo el versionado los recupera.
10. **Cada destino tiene antigüedad propia.** Premisas: testigos separados tras confirmación; reintentos (A3).
11. **La prueba de nube valida la copia remota.** Premisa: se restaura desde la dirección remota sin acceso al repositorio local (A4).

## Opciones aplazadas

Ninguna. Las once opciones siguen integradas.

## Pendiente del dueño

Ver las preguntas abiertas.
