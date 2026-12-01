Tercera versión de prueba de la V2. Es una versión de arreglos: hace el programa más firme y trae las correcciones que se hicieron después de la beta 2 (que hasta ahora no le llegaban a nadie, porque el número de versión no había cambiado). Para usarla todos los días sigue estando la **V1** (es la que instalan los instaladores).

## Novedades

- **Ya no se pierde todo si la transcripción se corta.** Mientras transcribe, el programa guarda el avance más o menos una vez por minuto en un archivo `Nombre.parcial.txt`. Si se apaga el computador, cancelas o falla algo, ahí queda lo transcrito hasta ese momento. Cuando termina bien, ese archivo se borra solo.
- **Una sola persona hablando.** La pregunta «¿Identifico quién habla?» ahora tiene la opción **1 persona** (antes había que elegir «No lo sé»).
- **Si falta la clave para identificar hablantes, el programa lo dice al tiro**, en la misma pregunta, y te deja ponerla ahí o seguir sin identificar. Antes fallaba después de responder todo.
- **Errores de descarga más claros.** Cuando un video es privado, ya no existe o el sitio rechaza la descarga, el programa lo dice así; antes decía «No hay conexión a internet» aunque hubiera.
- **Si un enlace dejó de funcionar:** en Configuración › Buscar actualizaciones, cuando ya tienes la última versión, puedes actualizar solo el componente que descarga videos.
- **Un error inesperado en el menú ya no cierra el programa:** se muestra, queda guardado el detalle y vuelves al menú.
- **Un enlace que es una lista de videos** baja solo el primero (antes bajaba la lista entera y después fallaba).
- **Audio en silencio:** el programa avisa «No se detectó voz en el audio» en vez de decir «Listo» y preguntar por los nombres de 0 hablantes.
- **Los audios descargados de un enlace** se guardan en una carpeta fija (`Transcriptor`, dentro de tus descargas) si no elegiste otra en Configuración. Antes quedaban en la carpeta desde donde abrías el programa.
- También: los números repetidos de verdad («7 7 7 7 2») ya no se borran como si fueran un error de la transcripción; un texto sin puntuación ya no queda en un solo párrafo gigante; una descarga de modelo cortada a medias ya no aparece como «descargado»; y ya no falla al guardar en un archivo lo que el programa muestra en pantalla, ni al leer un archivo de configuración editado a mano.

Desde la línea de comandos (`transcriptor transcribir ... --sin-preguntas`) todo funciona igual que antes.

## Instalar esta beta

Si ya tienes la beta 2: abre `transcriptor` y entra a **Configuración › Buscar actualizaciones**.

Si no, primero instala la V1 con el instalador normal. Después, en la misma ventana donde hiciste la instalación:
```
uv tool install --force --reinstall-package transcriptor-pro --python 3.11 "transcriptor-pro[diarizacion] @ https://github.com/Mxgsr/Transcriptor-pro/archive/refs/heads/v2.zip"
```

Para volver a la V1, ejecuta otra vez el instalador normal.
