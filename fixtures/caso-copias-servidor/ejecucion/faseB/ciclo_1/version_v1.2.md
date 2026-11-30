# Plan de copias (a implantar)

## Qué se protege

- Lista blanca autorizada: USB, PC, nube, disco rotado.
- Resto crítico (voces, bases mixtas, sin clasificar): USB, PC, disco rotado.
- Re-descargable: se anota cómo recuperarlo.

El dueño autoriza la lista antes de subir; lo nuevo o modificado va como resto crítico hasta revalidarse.

## A: cadena nocturna en el servidor

Temporizador systemd (Persistent=true, fuera de la franja de cortes); para al primer fallo: volcado transaccional nativo por base en su contenedor, publicado en carpeta temporal restringida con código 0 y tamaño mínimo; copia deduplicada y cifrada (restic o Borg) al USB, verificación rápida, testigo «USB»; poda escalonada, inactiva en la primera ronda.

Antes de publicar: fijar por motor modo coherente y objetos y restaurar un volcado por base con su consulta; repetir si cambia el método. Probar disparo omitido (también al arrancar en la franja de cortes) y cadena interrumpida, que se repite entera.

## B: PC y nube

- Premisa por confirmar: servidor, USB y PC en el [país]. El servidor envía cifrados al PC, solo por LAN, «completo», «nube» y testigo «USB»; sin LAN, reintenta la noche siguiente.
- Receptor nativo de solo añadir y poda con credenciales aparte, probado en un repositorio de prueba: el servidor añade, no borra ni sustituye.
- Repositorios fuera de toda carpeta de Syncthing.
- Al recibir, al arrancar y a diario hasta confirmar, el PC sube «nube», cifrado tal cual, de forma transaccional nativa a almacenamiento versionado (proveedor pendiente) que conserve la última generación válida.
- Ensayo previo con repositorio y proveedor reales: subida cortada no sustituye la válida; desde el equipo de recuperación se accede a la cuenta, descifra y restaura.
- Testigos «PC» y «nube» al confirmar. Aviso diario y al arrancar del PC si superan 48 h (USB), 72 h (PC) o 7 días (nube), o tras 48 h sin noticias del servidor.

## C: disco rotado

Dos discos cifrados: uno desconectado en casa, otro en domicilio de confianza en el [país]. Mensualmente: actualizar y verificar el de casa, sacarlo y traer el otro; anotar la fecha de la generación fuera.

## D: sobres

- Frases de paso en dos sobres sellados (casa y persona de confianza), nunca con el disco rotado; credenciales del proveedor, en sobres aparte.
- Frase nueva: probarla en el equipo de recuperación y actualizar ambos sobres antes de retirar la anterior (guardada mientras la usen discos).
- Guía impresa y fechada, sin claves, IP, equipos ni rutas: qué se copia y dónde, cómo restaurar y recuperar la cuenta del proveedor, dónde están los sobres; va con el disco rotado.

## Rutina mensual

- Revisar avisos; rotar el disco aparte.
- Restaurar, fuera del servidor, un archivo al azar (hash) y los volcados previstos ese mes en el calendario, indicando el destino probado, en contenedor aislado con su consulta; la nube, solo por la dirección remota. Borrar lo restaurado.
- Anotar resultado, tiempo, espacio y fecha de la generación fuera; fechar la guía.

Primera ronda, sin poda: medir tiempo, descarga, traslado y espacio; fijar presupuesto, retención, umbral de poda y calendario con intervalo máximo por base y destino.

## Advertencias honestas

- Incendio o robo: quedan disco rotado y nube; lo no apto para nube, solo en el disco (objetivo: un mes).
- Servidor atacado: cae el USB; quedan PC y disco en frío.
- PC apagado: PC y nube se detienen sin aviso.
- Puede pasar inadvertida una base de la lista blanca con voces o un volcado defectuoso.
- Copia cifrada sin su sobre: perdida.

# Annex

## Soporte de las afirmaciones

Registro de fuentes vacío: sin URL; todo es razonamiento.

1. **3-2-1 por clase.** Lista blanca: cuatro copias además del original; resto crítico: tres (USB, PC, disco rotado); fuera de casa, disco rotado y, para la lista, nube. Soportes: discos externos y disco del PC, de tipo por identificar; hasta entonces, «dos soportes» no está demostrado para el resto crítico.
2. **Las voces quedan en el [país] solo si se confirma la ubicación** de servidor, USB y PC; envío solo por LAN; disco custodiado allí. La lista blanca reduce, no elimina, el riesgo de subida accidental.
3. **La nube se sube desde el PC.** Premisa: el servidor no tiene internet.
4. **Persistent=true cubre el disparo omitido, no la cadena interrumpida**, que se repite entera. Premisas: cribado de C19; parada al primer fallo; ambos casos se prueban.
5. **Volcados coherentes.** Modo transaccional nativo por motor; restauración antes de publicar (C06, A8).
6. **El servidor no borra el historial del PC.** Solo añadir probado; credenciales de poda aparte; repositorios fuera de Syncthing, que replica borrados (solo el versionado los recupera; otros datos sincronizados van en «solo recibir» con versionado).
7. **La nube se recupera sin el PC.** Repositorio subido cifrado tal cual; ensayo remoto de acceso, descifrado y restauración; credenciales del proveedor en sobres.
8. **Fuera de casa: siempre una generación; un mes es objetivo, no máximo.** El disco sale antes de que vuelva el otro; un fallo o retraso deja otra más antigua, cuya fecha se anota.
9. **El PC conoce cada antigüedad.** Testigos tras confirmación; el «USB» viaja con el envío; el silencio del servidor avisa aparte.
10. **La poda no actúa sin retención fijada.** Inactiva en la primera ronda.

Opciones aplazadas: ninguna.
