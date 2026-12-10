# Riffly

Riffly convierte grabaciones en borradores editables de tablatura de guitarra y bajo. Se puede practicar sobre la grabación original o sobre una pista aislada y exportar el trabajo a Guitar Pro 7 o MIDI. La inferencia se ejecuta en servicios externos. La aplicación y sus archivos se alojan en un solo servidor sin GPU.

## Inicio rápido

```sh
docker compose up --build -d
```

Abre [Riffly](http://127.0.0.1:8000), selecciona un MP3 o WAV o pega un enlace de YouTube, y elige el instrumento. Activa el aislamiento si quieres escuchar la pista separada. Puedes definir el tempo al subir el archivo o corregirlo al editar. Riffly admite hasta 100 MiB de entrada y 10 minutos por trabajo. El proveedor puede imponer un límite inferior. [Importación desde YouTube](docs/youtube.md)

El repositorio de GitHub es privado. El código de Riffly tiene licencia MIT y el contenedor distribuye alphaTab y Bravura con sus avisos respectivos. Las condiciones de los modelos alojados, los archivos de audio y los servicios externos se aplican por separado. [Licencia de Riffly](LICENSE) · [Código y licencia de alphaTab](https://github.com/CoderLine/alphaTab) · [Bravura](https://github.com/steinbergmedia/bravura)

## Arquitectura

```mermaid
flowchart LR
  React["React / TypeScript / alphaTab"] -->|"Archivos, enlaces, estado y ediciones"| API["FastAPI"]
  API -->|"Metadatos públicos"| YouTube["YouTube"]
  API --> Store["SQLite y archivos persistentes"]
  Store --> Worker["Un trabajo de fondo a la vez"]
  Worker -->|"Audio del vídeo"| Audio["yt-dlp / FFmpeg"]
  Worker -->|"Opcional: pista WAV"| Demucs["Demucs alojado"]
  Worker -->|"Notas y tempo"| MuScriptor["Transcriptor alojado"]
  Worker -->|"Digitación y borrador"| Store
  Store -->|"Audio y borrador"| React
  React --> Export["Guitar Pro 7 / MIDI"]
```

- **API y almacenamiento**. FastAPI guarda la entrada y devuelve un ID. SQLite persiste la cola, el progreso, el tempo y las revisiones. El trabajador reanuda trabajos interrumpidos al arrancar. La escritura de revisiones detecta ediciones concurrentes. El servidor entrega el audio con peticiones parciales.
- **Procesamiento**. FFmpeg valida y prepara el audio para reproducción. El separador remoto devuelve el WAV elegido. MuScriptor devuelve eventos con el tiempo en segundos y la cuadrícula rítmica. Riffly conserva los tiempos de origen y usa el BPM recibido para la rejilla, ya que el MIDI de exportación del proveedor puede desplazar el origen al ajustar compases.
- **Tablatura**. La búsqueda en haz escoge cuerdas y trastes por frase. La interfaz convierte el borrador a una rejilla con resolución de semifusas y usa alphaTab para dibujar, sincronizar el cursor y exportar. Puedes elegir cinco modos y cambiar de afinación a partir de las notas guardadas, sin volver a enviar el audio. Los cambios se guardan en la base de datos. Para exportar basta el borrador abierto. [Diseño y benchmarks de digitación](docs/digitacion.md)

### Proveedores

Los adaptadores viven en [`providers.py`](backend/riffly/providers.py). Cada transcriptor normaliza su respuesta a notas en segundos y un BPM opcional. El separador anuncia qué instrumentos puede aislar y entrega el audio de una pista. El navegador recibe esas capacidades desde `/api/capabilities`. Véase la [comparativa y configuración de proveedores](docs/proveedores.md) y el [benchmark reproducible](docs/benchmark-proveedores.md).

| Variable | Valores y comportamiento |
|---|---|
| `RIFFLY_TRANSCRIBER` | `muscriptor` por defecto; `dettato` (Gradio compatible), `mvsep` (Dettato), `mvsep-basic-pitch` y `basic-pitch-local` son opciones explícitas. |
| `RIFFLY_MUSCRIPTOR_URL` | Endpoint base alternativo con `POST /transcribe` y eventos SSE compatibles con MuScriptor. |
| `RIFFLY_MUSCRIPTOR_TOKEN` | Token Bearer del servidor, si el endpoint propio lo exige. |
| `RIFFLY_SEPARATOR` | `demucs-six` por defecto para guitarra y bajo. `demucs-space` para el bajo con un Space de 4 pistas. `remote-stem` para un Gradio externo controlado por el operador; `mvsep` optativo para guitarra y bajo. `none` para desactivar el aislamiento. |
| `RIFFLY_SEPARATOR_FALLBACKS`, `RIFFLY_TRANSCRIBER_FALLBACKS` | Listas ordenadas de IDs separados por comas. Si no queda separador viable, se usa la mezcla original con aviso. |
| `RIFFLY_DEMUCS6_URL` | Endpoint compatible con `POST /api/separate` y `GET /api/track/{song}/{stem}`. |
| `RIFFLY_STEM_URL` | URL HTTPS de Gradio para `remote-stem`, con endpoint `/separate`, entrada de archivo y nombre de pista, salida de archivo en la primera posición. |
| `RIFFLY_DETTATO_URL`, `RIFFLY_DEMUCS_URL` | URLs alternativas de los respectivos Spaces. |
| `RIFFLY_HF_TOKEN`, `RIFFLY_STEM_TOKEN` | Tokens opcionales para Hugging Face y un separador Gradio privado. |

**Privacidad y disponibilidad.** La página identifica los servicios que recibirán el audio. Las demos públicas son gratuitas durante las pruebas y pueden aplicar cuotas, suspenderse o cambiar. Demucs Visualizer sirve sus WAV por URL y su implementación pública no documenta un plazo de borrado. Utiliza grabaciones compartibles con este perfil de pruebas. Para uso privado sostenido, configura endpoints externos administrados con condiciones de retención y disponibilidad acordes con el uso. [Código del separador de demostración](https://huggingface.co/spaces/ShuaiBiRen/demucs-visualizer/blob/main/app.py) · [API de MuScriptor](https://muscriptor.kyutai.org/openapi.json)

### VPS de 4 vCPU y 8 GB

Compose usa un proceso, un trabajo activo, un límite de 2 vCPU y 768 MiB, arranque automático y un volumen persistente. El puerto se publica en loopback. Para abrirlo desde fuera del VPS, usa un túnel SSH o un proxy HTTPS con autenticación y añade el dominio a `RIFFLY_HOSTS` junto a `localhost,127.0.0.1`. El historial es compartido en la instancia. Incluye el volumen en tus copias y controla cuánto disco ocupan los WAV.

```sh
ssh -L 8000:127.0.0.1:8000 usuario@tu-vps
docker compose logs -f riffly
```

## Validación reproducible

Las pruebas unitarias y de integración comprueban fallos, recuperación y el contrato HTTP con respuestas controladas. La prueba Playwright de gestión de trabajos utiliza un proveedor simulado; los escenarios de Playwright en vivo sí dependen de servicios externos.

La batería cubre el contrato HTTP, los casos de digitación, el caché y las restricciones de YouTube. Playwright prueba las exportaciones GP7 y MIDI, la edición con sincronización, la pista aislada en vista móvil y dos vídeos reales con copia autorizada. Las pruebas en vivo dependen de la disponibilidad y cuotas de los proveedores.

```sh
python -m venv .venv
# Activa .venv antes de continuar.
python -m pip install -r backend/requirements-dev.txt
python -m pytest -q backend/tests
python -m benchmarks.fixtures .lab/fixtures
ffmpeg -i .lab/fixtures/mix.wav .lab/fixtures/mix.mp3
RIFFLY_PORT=8087 docker compose up --build -d
cd frontend
npm ci
npx playwright install chromium
npm test
```

Para desarrollo sin Docker, usa Python 3.12, Node 24, FFmpeg y la instalación anterior. Node debe estar disponible en el PATH del backend para yt-dlp. Desde la raíz ejecuta `python -m uvicorn backend.riffly.main:app --port 8000`. Ejecuta `npm run dev` en `frontend/` para abrir Vite, que redirige `/api` al backend.

La transcripción produce un borrador. Una misma altura se toca en diferentes cuerdas, las duraciones pueden alargarse, el tempo puede salir a la mitad y una pista aislada puede perder notas. Las opciones principal y rítmica aplican heurísticas sobre la guitarra. El editor permite añadir y exportar técnicas. La detección automática depende de las señales del proveedor. [Investigación y validación del MVP](docs/evaluacion.md)
