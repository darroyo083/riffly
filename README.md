# Riffly

Riffly convierte grabaciones en borradores editables de tablatura de guitarra y bajo. Se puede practicar sobre la grabación original o sobre una pista aislada y exportar a Guitar Pro 7 o MIDI. El perfil CUDA puede aislar y transcribir en el mismo trabajo con modelos locales. [Instalación del aislamiento local](docs/aislamiento-local.md) · [Evaluación de la transcripción](docs/transcripcion.md) · [Comparativa de detectores locales](docs/precision-musical.md) · [Modo de práctica y revisión de Renacer](docs/practica.md)

## Inicio rápido

```sh
docker compose up --build -d
```

Abre [Riffly](http://127.0.0.1:8000), selecciona un MP3 o WAV o pega un enlace de YouTube, y elige el instrumento. Activa el aislamiento si quieres escuchar la pista separada. Puedes definir el tempo al subir el archivo o corregirlo al editar. Riffly admite hasta 100 MiB de entrada y 10 minutos por trabajo. El proveedor puede imponer un límite inferior. [Importación desde YouTube](docs/youtube.md)

Con el perfil CUDA, pega un enlace de YouTube y pulsa **Crear tablatura**. Si están instalados sus pesos, Riffly selecciona BS-RoFormer-SW y usa Dettato para detectar notas. Becruily y HTDemucs CPU aparecen en el mismo selector. El editor permite alternar entre la mezcla y el WAV aislado sin perder el punto de reproducción. [Perfil local de calidad](docs/transcripcion.md)

El código de Riffly tiene licencia MIT y el contenedor distribuye alphaTab y Bravura con sus avisos respectivos. Las condiciones de los modelos alojados, los archivos de audio y los servicios externos se aplican por separado. [Licencia de Riffly](LICENSE) · [Código y licencia de alphaTab](https://github.com/CoderLine/alphaTab) · [Bravura](https://github.com/steinbergmedia/bravura)

## Arquitectura

```mermaid
flowchart LR
  React["React / TypeScript / alphaTab"] -->|"Archivos, enlaces, estado y ediciones"| API["FastAPI"]
  API -->|"Metadatos públicos"| YouTube["YouTube"]
  API --> Store["SQLite y archivos persistentes"]
  Store --> Worker["Cola de transcripción"]
  Store --> Local["Cola de aislamiento local · un trabajo activo"]
  Local --> Models["BS-RoFormer-SW, Becruily o HTDemucs"]
  Models -->|"WAV reutilizables"| Store
  Worker -->|"Audio del vídeo"| Audio["yt-dlp / FFmpeg"]
  Worker -->|"Opcional: pista WAV"| Demucs["Demucs alojado"]
  Worker -->|"Notas y tempo"| MuScriptor["Dettato local u opción externa"]
  Worker -->|"Digitación y borrador"| Store
  Store -->|"Audio y borrador"| React
  React --> Export["Guitar Pro 7 / MIDI"]
```

- **API y almacenamiento**. FastAPI guarda la entrada y devuelve un ID. SQLite persiste la cola, el progreso, el tempo y las revisiones. El trabajador reanuda trabajos interrumpidos al arrancar. La escritura de revisiones detecta ediciones concurrentes. El servidor entrega el audio con peticiones parciales.
- **Procesamiento**. FFmpeg valida y prepara el audio para reproducción. El separador remoto devuelve el WAV elegido. MuScriptor devuelve eventos con el tiempo en segundos y la cuadrícula rítmica. Riffly conserva los tiempos de origen y usa el BPM recibido para la rejilla, ya que el MIDI de exportación del proveedor puede desplazar el origen al ajustar compases.
- **Tablatura**. La búsqueda en haz escoge cuerdas y trastes por frase, con evidencia de TabCNN cuando está disponible. La interfaz aumenta la resolución rítmica si el tempo y la distancia entre ataques lo requieren. alphaTab dibuja, sincroniza el cursor y exporta. Puedes elegir cinco modos y cambiar de afinación a partir de las notas guardadas. [Diseño y benchmarks de digitación](docs/digitacion.md)

### Proveedores

Los adaptadores viven en [`providers.py`](backend/riffly/providers.py). Cada transcriptor normaliza su respuesta a notas en segundos y un BPM opcional. El separador anuncia qué instrumentos puede aislar y entrega el audio de una pista. El navegador recibe esas capacidades desde `/api/capabilities`.

| Variable | Valores y comportamiento |
|---|---|
| `RIFFLY_TRANSCRIBER` | `muscriptor` por defecto. `dettato` como alternativa polifónica sin clasificación de instrumentos. |
| `RIFFLY_LOCAL_TRANSCRIBER` | `dettato` por defecto en el perfil CUDA para el flujo con aislamiento local. Usa `none` para volver al transcriptor externo configurado. |
| `RIFFLY_MUSCRIPTOR_URL` | Endpoint base alternativo con `POST /transcribe` y eventos SSE compatibles con MuScriptor. |
| `RIFFLY_MUSCRIPTOR_TOKEN` | Token Bearer del servidor, si el endpoint propio lo exige. |
| `RIFFLY_SEPARATOR` | `demucs-six` por defecto. También admite `retro-six`, `demucs-space` (bajo), `remote-stem` y `none`. |
| `RIFFLY_SEPARATOR_FALLBACKS` | Lista separada por comas. Por defecto `retro-six,demucs-space`. Riffly prueba los compatibles con el instrumento. |
| `RIFFLY_DEMUCS6_URL` | Endpoint compatible con `POST /api/separate` y `GET /api/track/{song}/{stem}`. |
| `RIFFLY_STEM_URL` | URL HTTPS de Gradio para `remote-stem`, con endpoint `/separate`, entrada de archivo y nombre de pista, salida de archivo en la primera posición. |
| `RIFFLY_DETTATO_URL`, `RIFFLY_DEMUCS_URL` | URLs alternativas de los respectivos Spaces. |
| `RIFFLY_HF_TOKEN`, `RIFFLY_STEM_TOKEN` | Tokens opcionales para Hugging Face y un separador Gradio privado. |

**Privacidad y disponibilidad.** La página identifica los servicios que recibirán el audio. Las demos públicas son gratuitas durante las pruebas y pueden aplicar cuotas, suspenderse o cambiar. Demucs Visualizer sirve sus WAV por URL y su implementación pública no documenta un plazo de borrado. Utiliza grabaciones compartibles con este perfil de pruebas. Para uso privado sostenido, configura endpoints externos administrados con condiciones de retención y disponibilidad acordes con el uso. [Código del separador de demostración](https://huggingface.co/spaces/ShuaiBiRen/demucs-visualizer/blob/main/app.py) · [API de MuScriptor](https://muscriptor.kyutai.org/openapi.json)

### VPS de 4 vCPU y 8 GB

Compose base usa un proceso, un trabajo de transcripción activo, un límite de 2 vCPU y 768 MiB, arranque automático y un volumen persistente. El perfil de aislamiento aumenta ese límite. El puerto se publica en loopback. Para abrirlo desde fuera del VPS, usa un túnel SSH o un proxy HTTPS con autenticación y añade el dominio a `RIFFLY_HOSTS` junto a `localhost,127.0.0.1`. El historial es compartido en la instancia. Incluye el volumen en tus copias y controla cuánto disco ocupan los WAV. [Límites de CPU y RAM del aislamiento](docs/aislamiento-local.md#vps-y-formatos)

```sh
ssh -L 8000:127.0.0.1:8000 usuario@tu-vps
docker compose logs -f riffly
```

## Validación reproducible

Las pruebas unitarias e integración usan una respuesta controlada para comprobar errores, persistencia y el contrato HTTP. Las pruebas Playwright suben WAV y MP3 reales y dependen de la disponibilidad de los proveedores.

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

Si la separación remota falla, Riffly pasa automáticamente a MuScriptor con el audio original. El historial permite reintentar un trabajo fallido y eliminar el audio y la tablatura de trabajos terminados. [Proveedores, tiempos de espera y pruebas de recuperación](docs/recuperacion.md)

## Edición local y trazabilidad

Abre una canción y elige **Mezcla editable → Editar en tab**. Pulsa un traste para seleccionar su ataque, incluso si es la continuación ligada de una nota. Elige otra posición de la misma altura o usa **Eliminar nota** o Supr. La posición usa la afinación de la pista y los trastes 0–24. Se descartan cuerdas ocupadas y movimientos que romperían un ligado o slide. Para mover esas notas, edita antes la técnica en la lista. Eliminar el destino quita el enlace entrante.

Deshacer y rehacer mantienen hasta 50 pasos en la sesión del editor. Usa Ctrl o Cmd + Z, con Mayús para rehacer, o Ctrl + Y. Guarda antes de salir. Al guardar cambios de notas, la tabla SQLite local manual_references registra la revisión, fecha, modelos disponibles y partituras anterior y posterior. Tras regenerar se compara contra el borrador regenerado. Los registros son referencias para revisión humana, sin entrenamiento automático ni envío al visor. Eliminar la canción desde Riffly elimina sus referencias de la base activa. Las copias de seguridad son independientes.

El encabezado muestra el aislamiento y los transcriptores registrados. En las nuevas transcripciones se distingue YourMT3+ descartado de un consenso sin recorte. La cobertura compara el número de candidatos de guitarra de YourMT3+ con el de Dettato, con un mínimo del 70 %. No mide coincidencia de notas ni exactitud. MuScriptor puede ejecutarse como verificador aunque se conserve Dettato. El historial anterior conserva sus etiquetas originales y los datos ausentes se indican como tales.

[Afinaciones Drop y avisos de registro](docs/tuning-register.md) · [Separación estéreo conservadora](docs/stereo-consensus.md)

### CLI y servidor MCP local

Gestiona trabajos y métricas desde terminal (`.\riffly.cmd`) o un cliente MCP stdio. Consulta [instalación, comandos y configuración](docs/cli-mcp.md). Los enlaces de vídeo sirven para localizar trabajos existentes o asociar un audio local aportado; no descargan música.
