# Importar directamente desde YouTube

En el estudio, selecciona **YouTube** y pega el enlace. Riffly muestra el título, la duración y la miniatura. Elige el instrumento y pulsa **Crear tablatura**. Para transcribir un solo, selecciona **Fragmento** e indica el inicio y el final, por ejemplo `2:30` y `3:15`. Puedes pegar enlaces de `youtube.com/watch`, `youtu.be` y `youtube.com/shorts`.

La importación funciona con la configuración predeterminada de Docker. El enlace se resuelve con yt-dlp y su descargador obtiene una pista de audio. FFmpeg recorta el tramo y lo entrega al mismo motor de transcripción, separación opcional y digitación que usan las subidas. Al abrir la tablatura, el reproductor cuenta desde el inicio del fragmento. **Ver en YouTube** abre el vídeo en el segundo de inicio que elegiste.

## Caché y límites

- El caché de SQLite reutiliza un trabajo con el mismo vídeo, recorte, instrumento, aislamiento, tempo y proveedor. Un enlace corto y otro largo al mismo vídeo comparten el trabajo. Si falló, **Reintentar transcripción** conserva el trabajo y reutiliza el audio que ya se descargó.
- Puedes procesar hasta 10 minutos por trabajo. La descarga de entrada está limitada a 100 MiB y dos minutos. Para recortar, Riffly descarga primero la pista de audio completa del vídeo. Un vídeo largo puede superar el límite aun cuando selecciones un solo corto.
- La descarga intermedia se elimina al terminar. El audio normalizado de los trabajos listos permanece en el volumen junto a la tablatura para reproducción, edición y exportación. Las tablaturas de importaciones anteriores se conservan en el historial.

## Docker y VPS

```sh
docker compose up --build -d
```

La imagen incluye FFmpeg, yt-dlp y Node 24, que ejecuta los componentes JavaScript de yt-dlp. El servicio publica su puerto en loopback. Mantiene un trabajo activo y los límites de 2 vCPU y 768 MiB. La inferencia sigue a cargo de los proveedores remotos configurados. La importación usa la salida HTTPS del servidor hacia YouTube y su CDN y el navegador carga la miniatura desde `i.ytimg.com`. [Documentación de yt-dlp](https://github.com/yt-dlp/yt-dlp) · [Componentes JavaScript de yt-dlp](https://github.com/yt-dlp/yt-dlp/wiki/EJS)

| Mensaje o situación | Qué puedes hacer |
|---|---|
| Vídeo privado, restringido o bloqueado para la IP del VPS | Usa **Subir el audio manualmente** con un archivo que puedas utilizar. |
| YouTube o el proveedor no está disponible | Reintenta más tarde. Los trabajos fallidos pueden volver a solicitarse. |
| La canción supera 10 minutos | Selecciona un fragmento. Si la pista original supera el límite de descarga, sube el fragmento como MP3 o WAV. |
| YouTube cambia su reproductor | Revisa la versión de yt-dlp en `backend/requirements.txt` y reconstruye la imagen después de actualizarla. |

Usa la función con vídeos que puedas descargar. Las condiciones de YouTube distinguen el consumo personal de la descarga de contenido. La integración usa acceso público sin iniciar sesión. [Condiciones de YouTube](https://www.youtube.com/t/terms)

## Validación reproducible

Pasaron 40 pruebas del backend y los seis casos Playwright en Docker y Chromium. Un ID de vídeo no disponible devolvió HTTP 404 con acceso a la subida manual. Vídeo Carefree · Vídeo Clear Air

| Importación real | Audio en la tablatura | Notas | Tiempo de la prueba |
|---|---:|---:|---:|
| *Carefree*, de 0:02 a 0:14, con cursor sincronizado y verificación del caché | 12,0 s | 115 | 37,6 s |
| *Clear Air*, grabación completa | 183,8 s | 841 | 47,2 s |

El tiempo incluye la consulta, la descarga, el procesamiento, la inferencia remota y las comprobaciones del navegador. La instancia de pruebas registró un pico de 353 MiB y 24 s de CPU acumulados durante la validación. Las mediciones corresponden a Docker local con la configuración de recursos de Compose.
