# Evaluación de transcripción y separación

Consulta y pruebas realizadas el 10 de diciembre de 2026. Las cifras de los servicios comerciales proceden de su documentación. Las latencias y métricas de precisión corresponden a ejecuciones reales en los endpoints que aceptaron pruebas gratuitas.

## Comparación de APIs externas

| Proveedor | Salida útil para Riffly | Coste y límites | Prueba |
|---|---|---|---|
| [MuScriptor de Kyutai](https://muscriptor.kyutai.org/) · [API](https://muscriptor.kyutai.org/openapi.json) | Eventos de nota con instrumento y tiempos, polifonía, tempo y pulsos. MIDI y MusicXML. | 0 USD en la demo. El servidor upstream fija 15 minutos. La demo pública puede responder 503 y carece de SLA publicado. | Siete muestras con el adaptador final. |
| [Hugging Face Spaces](https://huggingface.co/docs/hub/spaces-api-endpoints) · [tarifas](https://huggingface.co/docs/inference-providers/main/en/pricing) | Espacios públicos de Basic Pitch, Dettato y Demucs. La salida depende de cada Space. | 0 USD en las demos probadas. ZeroGPU restringe las ejecuciones sin autenticación. La página actual de Inference Providers indica que las cuentas Free carecen de créditos mensuales de Inference Providers. | Tres transcripciones Dettato antes de agotar ZeroGPU, cinco Basic Pitch y dos Spaces de separación. |
| [Replicate Demucs](https://replicate.com/cjwbw/demucs/api/schema) · [tarifas](https://replicate.com/pricing) | WAV/MP3 por instrumento. La variante de seis pistas ofrece guitarra y bajo. Requiere transcriptor adicional. | T4 a 0,000225 USD por segundo de cómputo. Una ejecución hipotética de 20–60 s costaría 0,0045–0,0135 USD por canción, solo separación. Algunos modelos tienen pruebas antes de habilitar facturación. | Contrato y tarifa verificados. Predicción sin medir. |
| [fal.ai Demucs](https://fal.ai/models/fal-ai/demucs/api) | Separación con `htdemucs_6s`, guitarra y bajo. Sin contrato de notas o tablatura verificado. | La consulta pública de precios del endpoint respondió que requiere API key. Coste y latencia por canción sin verificar. | Esquema comprobado y autenticación requerida. |
| [Gemini API](https://ai.google.dev/gemini-api/docs/audio) · [tarifas](https://ai.google.dev/gemini-api/docs/pricing) | Análisis de audio y salidas generativas. Su servicio de transcripción documenta voz, con marcas de tiempo de texto. Sin contrato para notas MIDI, bends o stems musicales. | Depende del modelo y de los tokens. Los niveles gratuitos no ofrecen una salida musical verificable para este flujo. | Documentación comprobada. Sin inferencias. |
| [Klangio](https://api-docs.klang.io/) | Notas de guitarra y bajo, acordes con tiempos, BPM, compás, rasgueo, stems y GP5. | La demo de consumo ofrece 30 s. Precio por canción y cuota de API sin verificar. | Contrato comprobado. Sin exportaciones por API. [Planes de la app](https://klang.io/help/what-klangio-can-do/) |
| [Mirelo Audio-to-MIDI Pro](https://mirelo.ai/models/audio-to-midi) · [API](https://mirelo.ai/api-docs) · [precios](https://mirelo.ai/pricing) | MIDI por instrumento, acordes, tempo, métrica y MusicXML. Las partes MIDI no son pistas WAV separadas. | 5 créditos/s según la tabla publicada. 900 créditos por una canción de 3 min. La página estima unos 16 min en Free y exige consultar el acceso y condiciones de cada producto. | Contrato comprobado. Sin credenciales ni inferencias. |
| [Music.AI / Moises](https://music.ai/pricing/) | Módulos de guitarra solista, guitarra rítmica, bajo, acordes y pulsos. La tabla de API no acredita notas con digitación de guitarra. | Pay-as-you-go. Una pista de guitarra o bajo general cuesta unos 0,21 USD por 3 min. Una pista de guitarra solista o rítmica cuesta unos 0,30 USD por 3 min. Los módulos de análisis se suman. | Contrato y tarifas revisados. Sin inferencias. |
| [MVSep](https://mirror.mvsep.com/en/full_api) · [créditos](https://mvsep.com/en/credits) | Variantes de separación especializadas en bajo, guitarra y guitarra acústica. | API con token y créditos según algoritmo. Sin coste por canción validado con una ejecución. | Documentación revisada. Sin inferencias. |
| [Apify Basic Pitch](https://apify.com/magnova/audio-to-midi-converter) | MIDI, notas, velocidad, BPM y tonalidad para audio recibido por URL. | 0,01 USD/min empezado, unos 0,03 USD por 3 min. Sin separación en ese actor. | Contrato y tarifa revisados. Sin inferencias. |

El perfil predeterminado usa MuScriptor porque fue repetible en las pruebas, entregó tiempos absolutos y BPM y permitió indicar la familia instrumental. Demucs Visualizer aporta guitarra y bajo como audio reproducible sin credenciales ni cargos en las ejecuciones realizadas. El aislamiento es opcional, ya que el resultado depende de la mezcla. Dettato fue preciso en las tres muestras que pudo procesar antes del límite de cuota. Su alternativa de configuración es especialmente apropiada para audio preaislado.

## Código y modelos revisados

| Proyecto | Licencia y mantenimiento observado | Dependencias y ejecución upstream |
|---|---|---|
| [TabGen](https://github.com/aguilasa/tabgen) | MIT, revisión `e2f3992` del 21 nov 2026. | Python 3.10–3.11, FFmpeg, Demucs, Basic Pitch ONNX, madmom, Riley GAPS con PyTorch. CPU o CUDA para separación. Exporta GP5, MIDI y MusicXML. |
| [TabForge](https://github.com/Vheissu/tabforge) | MIT, `dafeaab` del 10 may 2026. | Python 3.11 recomendado para el trabajador, FastAPI, Celery, Redis, Postgres, Demucs, Basic Pitch y FFmpeg. Más servicios que el proceso único de Riffly. |
| [TaBello](https://github.com/JackF007/taBello) | GPL-3.0-or-later, `15503bc` del 10 dic 2026. | Electron/TypeScript, FFmpeg, ONNX Runtime y Demucs opcional. Aplicación de escritorio con edición y extensiones para audio y vídeo. |
| [Tab Agent](https://github.com/sgm-audio/tab-agent-pro) | MIT, `1f45083` del 19 nov 2026. | Python 3.11+, PyTorch, torchaudio, Basic Pitch ONNX y Gradio. Su arranque documentado usa Linux CPU. |
| [Audio2GP](https://github.com/zhuoqizheng/audio2gp) | MIT, `2dd9a01` del 29 oct 2026. | Demucs, Basic Pitch, PyGuitarPro, alphaTab y madmom. Los pesos de detección de compás de madmom citados por el proyecto son CC BY-NC-SA 4.0. |
| [Demucs](https://github.com/facebookresearch/demucs) · [fork](https://github.com/adefossez/demucs) | MIT. Meta archivó el repo el 1 ene 2025. El fork declara mantenimiento limitado. | PyTorch, torchaudio, FFmpeg. CPU o CUDA. `htdemucs_6s` añade guitarra y piano. Se ejecutó Demucs a través de dos servicios remotos. |
| [Spotify Basic Pitch](https://github.com/spotify/basic-pitch) | Apache-2.0. Último push observado 13 nov 2025. | Python, librosa y runtimes como ONNX. Polifonía, tiempos de nota y bends. Se probó a través de un Space. |
| [MuScriptor](https://github.com/muscriptor/muscriptor) · [pesos](https://huggingface.co/muscriptor) | Código MIT. Último push observado 29 nov 2026. | Modelo multitimbre con servidor HTTP publicado. Se ejecuta en su demo hospedada, fuera de Riffly. |
| [TART](https://arxiv.org/abs/2609.11904) · [Riley GAPS](https://huggingface.co/xavriley/midi-transcription-models) | TART es investigación de técnicas expresivas y asignación cuerda/traste. No se verificó un endpoint público evaluable. El repositorio de pesos de Riley indica MIT. | TART publica resultados de bends y digitación de su propio protocolo. GAPS requiere un runtime compatible con PyTorch y aparece integrado en TabGen. |

Se clonaron los cinco primeros proyectos para inspeccionar sus fuentes. La decisión posterior de externalizar la inferencia sustituyó la instalación y ejecución locales por pruebas contra APIs alojadas. No se incorporó código de la lista al repositorio de Riffly.

## Resultados reproducibles

Cinco clips sintéticos originales de 8,5 s con referencia exacta más dos fragmentos de 10 s de GuitarSet. Se emparejó altura MIDI y ataque a ±50 ms con correspondencia uno a uno. La digitación y los errores temporales se calculan sobre las notas emparejadas. Para acordes se cuenta cuántos incluyen todas las alturas de referencia. Puede haber alturas sobrantes. El BPM y los tiempos se observan por separado.

| Muestra | MuScriptor SSE F1 | Basic Pitch alojado F1 | Dettato alojado F1 | MuScriptor cuerda y traste | Error de ataque / duración de MuScriptor | Acordes recuperados |
|---|---:|---:|---:|---:|---:|---:|
| Riff | 1,000 | 0,933 | — | 64,3 % | 11,4 / 177,9 ms | — |
| Acordes | 0,950 | 0,976 | 1,000 | 100 % | 17,8 / 311,3 ms | 7 de 8 |
| Solo con bends | 0,966 | 0,933 | — | 64,3 % | 11,4 / 177,9 ms | — |
| Bajo | 0,933 | 0,400 | 1,000 | 50,0 % | 3,6 / 237,1 ms | — |
| Mezcla sintética | 0,894 | 0,779 | 1,000 | 100 % | 12,3 / 202,9 ms | 8 de 8 |
| GuitarSet acompañamiento | 0,873 | — | — | 39,6 % | 13,2 / 266,9 ms | 7 de 10 |
| GuitarSet solo | 0,839 | — | — | 38,5 % | 14,8 / 244,0 ms | 0 de 2 |

- MuScriptor tardó 1,94–3,50 s. Basic Pitch vía el Space de Avans06 tardó 6,73–8,33 s y pasó por su exportador MIDI. Dettato tardó 6,27–6,75 s en las tres ejecuciones completadas. Sus demás peticiones devolvieron un error de cuota ZeroGPU. [Space Basic Pitch](https://huggingface.co/spaces/avans06/Audio-To-MIDI-And-Advanced-Renderer) · [Space Dettato](https://huggingface.co/spaces/kobimusic/dettato-audio-to-midi)
- MuScriptor detectó 69 BPM en la sucesión de acordes (referencia 68,6), 120 BPM en riff, solo, bajo y mezcla, y 65 BPM en los dos recortes de GuitarSet (129 BPM anotados). Registró 0 de 2 bends en el solo. El resultado alojado de Basic Pitch también recuperó 0 de 2.
- Demucs Visualizer obtuvo seis WAV en 21,0 s. En la mezcla sintética el SI-SDR del bajo pasó de −4,41 a 10,80 dB. El del Space de cuatro pistas alcanzó 13,16 dB. En guitarra pasó de 1,45 a −6,61 dB y el transcriptor obtuvo cero notas del aislado. Riffly recurrió al original cuando no obtuvo notas del aislado. La prueba cubre una mezcla, sin una estimación de rendimiento generalizable. Otro Space de seis pistas devolvió límite ZeroGPU.
- Los datos reales son los primeros 10 s de `00_BN1-129-Eb_comp` y `00_BN1-129-Eb_solo` de GuitarSet v1.1.0, Qingyang Xi, Rachel M. Bittner, Johan Pauwels, Xuzhou Ye y Juan Pablo Bello. El repositorio solo contiene el script para recuperarlos. [Fuente original](https://zenodo.org/records/3371780) · [Conjunto tabular](https://huggingface.co/datasets/jhartquist/guitarset) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

```sh
python -m benchmarks.fixtures .lab/fixtures
python -m benchmarks.guitarset .lab/guitarset
python -m benchmarks.evaluate --live muscriptor
python -m benchmarks.evaluate --live muscriptor --fixtures .lab/guitarset
python -m benchmarks.evaluate --live dettato
```

Los comandos `--live` envían los clips al proveedor. Para analizar archivos MIDI capturados sin volver a subir audio, usa `--captured-midi CARPETA`. Las muestras y las capturas quedan fuera del repositorio.

## Consumo durante la validación

En Docker Desktop con contenedor Linux, una carga MP3 sintética de 178,5 s completó la transcripción sin aislamiento en 24,05 s y devolvió 275 notas. El contenedor acumuló 2,24 s de CPU, con un máximo muestreado equivalente a 1,20 vCPU y un pico de 107,68 MiB contabilizado por cgroups. Docker confirmó que el contenedor carecía de asignaciones de GPU. Estas cifras miden el servidor de Riffly, mientras el cómputo de los modelos ocurre en infraestructura externa.
