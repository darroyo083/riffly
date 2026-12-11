# Aislamiento local

## Uso

Abre **Aislamiento local**, sube un MP3 o WAV o selecciona una transcripción preparada del historial. Elige un modelo y pulsa **Aislar instrumentos**. Las pistas quedan guardadas, con reproducción y descarga WAV. Ejecuta otro modelo sobre el mismo audio para comparar sus resultados. Si repites audio y modelo con los mismos pesos, Riffly reutiliza el trabajo. **Generar tablatura de guitarra** o **Generar tablatura de bajo** envía esa pista al transcriptor configurado y abre el flujo normal de digitación y exportación.

El proceso de aislamiento puede funcionar sin conexión una vez instalados los pesos. La cola persiste en SQLite y ejecuta un solo modelo a la vez. Cada trabajo lanza un proceso que libera la VRAM al salir. El progreso mide las ventanas procesadas. La estimación empieza tras la primera ventana y puede fluctuar con el calentamiento de CUDA. El audio temporal se elimina al terminar. Cada pista estéreo guardada ocupa unos 10,1 MiB por minuto. HTDemucs guarda seis pistas, por lo que Renacer ocupa unos 384 MiB por resultado.

## Instalación

Activa el entorno de Python e instala `backend/requirements.txt` para disponer de `httpx`. El instalador comprueba SHA-256 de los pesos y no requiere credenciales. Configura `RIFFLY_MODEL_DIR` si quieres guardarlos fuera de `.lab/isolation/models`.

En Docker con CPU

```sh
python -m benchmarks.isolation_weights
docker compose -f compose.yaml -f compose.isolation.yaml up --build -d
```

En Docker con GPU NVIDIA

```sh
python -m benchmarks.isolation_weights --cuda
docker compose -f compose.yaml -f compose.isolation.yaml -f compose.isolation.gpu.yaml up --build -d
```

El perfil GPU requiere un controlador NVIDIA con CUDA 12.8 y acceso a la GPU desde Docker. Usa PyTorch 2.8 y ONNX Runtime GPU 1.23.2. El perfil CPU usa ONNX Runtime 1.23.2. Añade `--quality` a la descarga para habilitar BS-RoFormer-SW en CUDA. Este checkpoint ocupa 700 MB y su espejo público carece de una licencia propia declarada. Becruily permite el uso personal no comercial según su autor. Los pesos se guardan fuera del repositorio. [Condiciones de Becruily](https://huggingface.co/becruily/mel-band-roformer-guitar/discussions/9) · [Checkpoint de BS-RoFormer-SW](https://huggingface.co/dshdaaf/separation-models/tree/main/6STEMS/6STEMS-BS-Roformer-SW) · [Demucs](https://github.com/facebookresearch/demucs) · [Exportación ONNX de HTDemucs](https://github.com/HRSadeghi/demucs-onnx)

## Mediciones con canciones reales

El portátil dispone de un Intel Core i7-12700H con 14 núcleos y 20 hilos, 15,64 GiB de RAM instalados y una RTX 4060 Laptop con 8.188 MiB de VRAM. Docker vio la GPU con el controlador 596.36. Se verificaron una operación CUDA con PyTorch y las ejecuciones CUDA de los dos adaptadores. Los tiempos de proceso excluyen la carga inicial y el primer clip puede incluir calentamiento. La RAM es el RSS del proceso en MiB. La VRAM y el pico de GPU corresponden al dispositivo completo. La columna CPU expresa núcleos de uso medio.

| Modelo y entorno | 15 s | 30 s | 60 s | Renacer 6:20 | Carga | RAM pico | VRAM pico | CPU / GPU | Pesos |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Becruily PyTorch, adaptador de Riffly | 1,9 s | 2,9 s | 5,8 s | 35,2 s | 4,5 s | 1.503 MiB | 820 MiB | 0,87 / 82 % | 45,1 MB |
| Becruily, Audio Separator | 15,5 s | 1,9 s | 3,8 s | 25,5 s | 1,6 s | 2.456 MiB | 820 MiB | 1,29 / 95 % | 45,1 MB |
| HTDemucs ONNX CUDA | 8,3 s | 3,6 s | 6,5 s | 42,3 s | 3,5 s | 1.578 MiB | 1.714 MiB | 0,71 / 80 % | 110,4 MB |
| HTDemucs ONNX CPU en Docker, cuatro hilos | 7,9 s | 16,0 s | 33,4 s | 2:42 | 2,4 s | 2.081 MiB | — | 3,77 / — | 110,4 MB |
| HTDemucs ONNX CPU nativo en Windows, cuatro hilos | 13,7 s | 26,2 s | 51,3 s | 5:43 | 1,7 s | 1.367 MiB | — | 3,21 / — | 110,4 MB |
| BS-RoFormer-SW CUDA, adaptador de Riffly | — | — | — | 70,5 s | 14,3 s | 1.528 MiB | 1.740 MiB | 0,91 / 100 % | 699,4 MB |
| BS-RoFormer-SW CUDA, Audio Separator | 3,7 s | 4,5 s | 9,6 s | — | 16,0 s | 2.253 MiB | 1.960 MiB | 0,99 / 100 % | 699,4 MB |
| Dry Paint Dealer, sobre la guitarra de Becruily | 2,1 s | 2,5 s | 4,7 s | 31,7 s | 6,8 s | 2.352 MiB | 1.528 MiB | 1,19 / 100 % | 337,1 MB |
| Becruily ONNX CUDA experimental | 79,6 s | — | — | — | 2,5 s | 1.199 MiB | 7.922 MiB | 0,90 / 100 % | 63,0 MB |
| Becruily ONNX CPU experimental | 6:20 | — | — | — | 1,2 s | 5.538 MiB | — | 1,11 / — | 63,0 MB |

Se validó otra canción completa de 5:31, *Follow the Road*. Becruily tardó 34,0 s más 4,1 s de carga. HTDemucs CUDA tardó 64,1 s más 6,7 s de carga. La variación entre canciones y arranques hace preferible un rango para planificar. Los modelos procesaron ventanas con solapamiento y un WAV estéreo de 44,1 kHz. Becruily usa ventanas de 6 s, mezcla de Hamming y autocast con CUDA. La implementación conserva la longitud original para alinear los WAV. Follow the Road, copia CC BY del autor

En el flujo completo de Riffly, reutilizando la mezcla de Renacer ya preparada, la primera ejecución del trabajador tardó 28,7 s con Becruily, 29,6 s con HTDemucs CUDA y 77,5 s con BS-RoFormer-SW. Este tiempo incluye carga, inferencia y escritura de pistas. Los tres WAV de guitarra tienen exactamente la misma cantidad de muestras que la mezcla.

### Duraciones estimadas

Rangos calculados con las ejecuciones de 60 s y las canciones completas en Docker sobre el portátil, más la carga del modelo. Para BS-RoFormer-SW se usó el pase de 60 s de Audio Separator y los pases completos de Renacer. Los tiempos se refieren al aislamiento de una pista ya preparada.

| Duración de la canción | BS-RoFormer-SW CUDA | Becruily CUDA | HTDemucs CUDA | HTDemucs CPU, 4 hilos |
|---|---:|---:|---:|---:|
| 1 min | 22–28 s | 8–12 s | 8–19 s | 0:26–0:36 |
| 3 min | 40–50 s | 15–24 s | 16–42 s | 1:13–1:43 |
| 5 min | 60–72 s | 22–36 s | 24–65 s | 2:00–2:50 |
| 6 min | 69–83 s | 26–42 s | 28–77 s | 2:24–3:24 |
| 10 min | 108–128 s | 40–68 s | 43–124 s | 3:59–5:38 |

## Calidad de la guitarra y de la tablatura

Se mezclaron 16 s de guitarra eléctrica anotada de EGSet12 con 16 s de percusión de *Hit the Streets* de Kevin MacLeod. Se igualó el RMS de los dos componentes y se aplicó la misma ganancia final para conservar la referencia de guitarra. SI-SDR mide la fidelidad a esa referencia en dB. La medición de MuScriptor usa 51 notas, altura exacta y tolerancia de inicio de 50 ms.

| Entrada de MuScriptor | SI-SDR | Notas detectadas | Coincidencias | F1 |
|---|---:|---:|---:|---:|
| Mezcla de referencia sin aislar | −0,01 dB | 76 | 40 | 0,630 |
| Guitarra de HTDemucs | 1,31 dB | 24 | 23 | 0,613 |
| Guitarra de Becruily | 15,11 dB | 51 | 48 | 0,941 |
| Guitarra de BS-RoFormer-SW | 21,74 dB | 50 | 50 | 0,990 |

En una segunda prueba de 12 s con guitarra acústica de GuitarSet y la misma percusión, los valores SI-SDR fueron 11,27 dB con HTDemucs, 16,58 dB con Becruily y 20,85 dB con BS-RoFormer-SW. Sobre 25 notas anotadas, el F1 de MuScriptor fue 0,081 en la mezcla original, 0,962 sobre HTDemucs y 0,980 con Becruily y BS-RoFormer-SW. [GuitarSet](https://zenodo.org/records/3371780)

El perfil de calidad selecciona BS-RoFormer-SW por su resultado en ambas referencias. Becruily queda como opción CUDA más rápida y HTDemucs como motor CPU. Las pruebas anotadas miden recuperación de notas. La exactitud de cuerda, traste y técnica sigue fuera de esa medición. Renacer y *Follow the Road* carecen de pistas originales de referencia independientes. Sus WAV permiten comparar restos de voz, bajo, batería, teclados y efectos del aislamiento al escuchar. Dry Paint Dealer produjo dos WAV completos en 31,7 s más 6,8 s de carga a partir de la guitarra de Becruily. El modelo predijo Lead y obtuvo Rhythm por sustracción. El grado de separación entre dos guitarras sigue sin validación con pistas originales. [EGSet12](https://zenodo.org/records/11406378) · Hit the Streets · [Comparación de digitación](digitacion.md)

La tablatura de Renacer hecha con la pista de Becruily completó el flujo de MuScriptor en 2:16. El editor recibió 4.677 notas y exportó archivos GP7 y MIDI que se volvieron a leer. Los WAV PCM aislados de 16 bits registraron seis muestras al límite en Becruily y ocho en HTDemucs, en 33,5 millones de muestras estéreo. Es un indicador de saturación digital, independiente de otros artefactos de separación.

## VPS y formatos

El perfil CPU limita la aplicación a 4 vCPU y 4 GiB de RAM. Dentro de Docker con esos límites, *Follow the Road* tardó 2:11 más 1,8 s de carga. El separador alcanzó 1.981 MiB de RSS y usó 3,88 núcleos de media. Con dos hilos, un fragmento de Renacer de 60 s tardó 36,6 s y usó 1,92 núcleos. Si hay servicios sensibles a la latencia, se puede configurar `RIFFLY_ISOLATION_THREADS=2` junto con `RIFFLY_ISOLATION_CPUS=2`. La CPU y el grado de compartición del VPS determinan el tiempo final. Estos límites se comprobaron en Docker sobre el portátil.

El checkpoint de Becruily se ejecuta con precisión mixta en CUDA. Su exportación ONNX guarda pesos en FP16 y ejecuta gran parte del cálculo en FP32. Por consumo y velocidad, esta exportación queda fuera del selector habitual. Los gráficos ONNX se procesan con ONNX Runtime. [Ficha técnica de la exportación de Becruily](https://huggingface.co/leejsool/dsmuse-models)

La cuantización dinámica INT8 de `MatMul` y `Gemm` en HTDemucs redujo el archivo de 110,4 a 63,0 MB y el RSS de 1.634 a 1.250 MiB en la mezcla de referencia de 16 s. En el mismo clip pasó de 8,23 a 8,59 s y de 1,31 a 1,34 dB de SI-SDR. El perfil CPU conserva el original verificado en canciones completas. `benchmarks.isolation_quantize` permite repetir la prueba con `onnx` y `onnxruntime` instalados en el entorno de benchmark.

## Modelos y reproducción del benchmark

Python Audio Separator sirvió para ejecutar checkpoints y comparar formatos. UVR es una interfaz para varias arquitecturas y su catálogo no constituye un modelo separado. SCNet se investigó a partir de sus pesos públicos de música general. No se encontró allí un checkpoint equivalente con una salida específica de guitarra. MVSep ofrece modelos para guitarra eléctrica, acústica, solista y rítmica. Se verificó el catálogo y se probaron checkpoints públicos de terceros, sin identificar pesos verificables de las variantes exactas del servicio. [Python Audio Separator](https://github.com/nomadkaraoke/python-audio-separator) · [UVR](https://github.com/Anjok07/ultimatevocalremovergui) · [SCNet](https://github.com/starrytong/SCNet) · [Modelos de separación publicados](https://github.com/ZFTurbo/Music-Source-Separation-Training/blob/main/docs/pretrained_models.md) · [Catálogo de MVSep](https://www.mvsep.com/en/full_api) · [Checkpoints de BS y Dry Paint Dealer](https://huggingface.co/dshdaaf/separation-models)

En un entorno con los modelos y `psutil` instalados, estos comandos escriben WAV y métricas JSONL en `.lab`. La ventana corta de Renacer empieza en el segundo 20. El análisis opcional de notas envía los candidatos a MuScriptor.

```sh
python -m benchmarks.isolation Renacer.wav --models-dir .lab/isolation/models --output .lab/isolation/results --model demucs-6s --device cpu --lengths 15 30 60 full
python -m benchmarks.isolation Renacer.wav --models-dir .lab/isolation/models --output .lab/isolation/results --model mel-guitar-torch --device cuda --lengths 15 30 60 full
python -m benchmarks.isolation_quality guitarra.wav mezcla.wav demucs.wav becruily.wav --note-reference referencia.json
```
