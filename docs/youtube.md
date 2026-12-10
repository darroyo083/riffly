# Importar desde YouTube

En el estudio, selecciona **YouTube**, pega un enlace a un vídeo y pulsa **Ver vídeo**. Puedes elegir toda la grabación o indicar el inicio y el final en formato `MM:SS`. Elige el instrumento y, si el proveedor lo permite, activa el aislamiento. Al abrir la tablatura, el reproductor usa el audio importado y cuenta desde el inicio del fragmento. **Ver en YouTube** abre el vídeo en el segundo de inicio que elegiste.

Riffly admite enlaces HTTPS a `youtube.com/watch`, `youtu.be` y `youtube.com/shorts`. La interfaz muestra el título y la miniatura. Con la YouTube Data API muestra la duración del vídeo. Sin una clave, consulta el título mediante oEmbed y, si hay una copia autorizada registrada, indica la duración de esa copia. El recorte admite de 0,25 segundos a 10 minutos y la copia de entrada puede ocupar hasta 100 MiB. Si el vídeo y el archivo tienen duraciones distintas, la importación queda limitada por el más corto.

## Fuentes de audio autorizadas

El enlace identifica el vídeo. FFmpeg trabaja con una copia que el operador tiene permiso para usar y compartir con los proveedores remotos. El catálogo inicial usa los MP3 originales de *Carefree* y *Clear Air*, publicados por Kevin MacLeod bajo CC BY 4.0 en Incompetech. Riffly muestra la atribución y comprueba la huella SHA-256 antes de recortar. Si tu enlace carece de una copia registrada, selecciona **Subir el audio manualmente**. Para tus propios vídeos, también puedes obtener el archivo en YouTube Studio y cargarlo o incorporarlo al catálogo. Carefree · Clear Air · [YouTube Studio](https://support.google.com/youtube/answer/56100)

Las condiciones de YouTube limitan la descarga y el acceso automatizado. Las políticas de la API también restringen guardar o separar el contenido audiovisual servido por YouTube. Se evaluaron yt-dlp, que mantiene extractores y requiere actualizaciones ante cambios de YouTube, y YouTube.js, que usa la API interna. Para evitar depender de esos mecanismos, Riffly consulta metadatos de YouTube y consume las copias autorizadas por separado. [Condiciones de YouTube](https://www.youtube.com/t/terms) · [Políticas de la API](https://developers.google.com/youtube/terms/developer-policies) · [yt-dlp](https://github.com/yt-dlp/yt-dlp) · [YouTube.js](https://github.com/LuanRT/YouTube.js)

### Añadir una copia propia en Docker

Guarda el audio y un `catalog.json` en la misma carpeta. Usa el ID exacto que consta en la URL y la duración verificada del archivo. Alinea el inicio del archivo con el vídeo para que las marcas de tiempo correspondan. Una intro o un montaje diferente producirán un desplazamiento.

```json
{
  "ID_DEL_VIDEO": {
    "file": "grabacion.wav",
    "duration": 195.25,
    "credit": "Título y autor de la grabación",
    "license_url": "https://example.org/licencia"
  }
}
```

Sustituye `ID_DEL_VIDEO` por los 11 caracteres reales. Define `RIFFLY_YOUTUBE_CATALOG=/app/authorized/catalog.json` en `.env` y monta esa carpeta en modo lectura con un archivo adicional de Compose. La aplicación lee el catálogo al arrancar.

```yaml
services:
  riffly:
    volumes:
      - ./authorized:/app/authorized:ro
```

```sh
docker compose -f compose.yaml -f compose.authorized.yaml up --build -d
```

Si quieres la duración exacta del vídeo, habilita YouTube Data API v3 en tu proyecto de Google y define `RIFFLY_YOUTUBE_API_KEY` en `.env`. Es opcional. Si la consulta devuelve un error HTTP por cuota o por clave, Riffly intenta oEmbed. [Documentación de videos.list](https://developers.google.com/youtube/v3/docs/videos/list)

## Caché, progreso y operación en un VPS

La URL se valida y se reduce al ID del vídeo. El backend usa destinos HTTPS fijos y rechaza redirecciones. En el catálogo editable solo admite archivos MP3 o WAV bajo la carpeta del catálogo. La aplicación informa de vídeos privados, retirados o restringidos según la respuesta disponible. El progreso aparece por etapas mientras el navegador consulta el trabajo en segundo plano.

El caché en SQLite reutiliza los trabajos con el mismo vídeo, huella de audio, recorte, pista, aislamiento, tempo y proveedor. Dos formas de la URL del mismo vídeo encuentran el mismo trabajo, incluso si sigue en cola, y abren su revisión guardada. Un fallo permite reintentar. El nombre del trabajo procede de la copia autorizada. El título consultado en YouTube se muestra en la vista previa y la respuesta lleva `Cache-Control: no-store`. Para una canción completa disponible en MP3, el proveedor recibe ese archivo compacto. Los recortes se preparan en WAV. El original descargado, la entrada temporal y la respuesta intermedia del separador se eliminan automáticamente. El audio normalizado de los trabajos listos se conserva en el volumen con la tablatura para reproducción, edición y exportación.

La instancia necesita salida HTTPS hacia YouTube y los proveedores de transcripción. La descarga de las dos pistas iniciales también usa Incompetech. El navegador consulta las miniaturas en `i.ytimg.com`. Una restricción regional, un bloqueo del centro de datos, un cambio de archivo en origen, un fallo remoto o una cuota pueden impedir la importación. Puedes usar una copia propia registrada si los metadatos públicos siguen accesibles, o subir el audio autorizado directamente. Compose mantiene un trabajo activo y los mismos límites de CPU y RAM del resto de Riffly. La función se ha probado en Docker local.

## Verificación

Las pruebas del backend cubren la validación de enlaces, las restricciones de acceso, los límites del recorte, la limpieza, el caché y el reintento tras un fallo. Las tres pruebas de YouTube de Playwright pasaron en Docker y Chromium con MuScriptor remoto. Vídeo Carefree · Vídeo Clear Air

| Prueba | Audio procesado | Notas en el borrador | Tiempo observado |
|---|---:|---:|---:|
| *Carefree*, de 0:02 a 0:14, reproducción sincronizada y caché | 12,0 s | 119 | 51,5 s |
| *Clear Air*, grabación completa | 183,8 s | 845 | ≈96 s |
| URL inválida y vuelta a la subida manual | — | — | 0,55 s |

El tiempo incluye metadatos, descarga de la copia autorizada, transcripción remota y comprobaciones del navegador. La ejecución local del contenedor que atendió estas pruebas y una segunda suite registró un pico de 112,5 MiB y 9,27 s acumulados de CPU hasta la comprobación de *Clear Air*. Para ese trabajo, el MP3 de entrada ocupó 7,0 MiB frente a los aproximadamente 31 MiB del WAV normalizado. La inspección del trabajo finalizado encontró únicamente el WAV de reproducción. Durante otras ejecuciones, la demo de MuScriptor devolvió errores temporales de disponibilidad.
