# Transcripción de guitarra con aislamiento local

El perfil CUDA usa BS-RoFormer-SW para separar, Dettato para detectar notas y TabCNN GuitarProFX para orientar la digitación. Dettato ganó en recuperación de notas sobre referencias eléctricas y acústicas. TabCNN aportó evidencia sobre cuerdas y trastes sin añadir ataques a los de Dettato.

## Uso

```sh
python -m benchmarks.isolation_weights --cuda --quality
docker compose -f compose.yaml -f compose.isolation.yaml -f compose.isolation.gpu.yaml up --build -d
```

1. Pega el enlace de YouTube. Elige el instrumento y, si conviene, un fragmento.
2. Deja **BS-RoFormer-SW** para priorizar calidad. Elige **Becruily** si prefieres rapidez o **HTDemucs CPU** para aislar sin usar CUDA.
3. Pulsa **Crear tablatura**. El progreso muestra la etapa activa y una estimación del tiempo restante. El editor ofrece las dos pistas con el mismo origen temporal.

Riffly reutiliza una mezcla de YouTube con el mismo vídeo y tramo. La cola de aislamiento comparte una caché por audio, modelo y pesos con la pantalla **Aislamiento local**. Un fallo de separación o una pista local sin notas dejan el trabajo en estado fallido. Los perfiles CUDA y CPU pueden usar MuScriptor como transcriptor externo. El perfil CUDA descarga los pesos gratuitos de Dettato al usarlo por primera vez y los conserva en el volumen de datos. Las pistas y detecciones se conservan localmente.

Con Dettato, los ataques, alturas y duraciones se extraen del WAV aislado. El tempo automático se estima sobre la mezcla, donde batería y bajo ayudan a identificar el pulso. Puedes fijar el tempo antes de crear la tablatura.

## Qué ocurrió en Renacer

Estos resultados corresponden a la primera versión con Dettato. La revisión posterior con digitación en mi bemol y una vista rítmica más legible está en el [informe de práctica](practica.md).

Se usó el WAV de BS-RoFormer-SW de **379,993 s** que ya estaba guardado. La prueba recuperó su mezcla de YouTube y su aislamiento del historial. El WAV y la mezcla tienen la misma duración y el cambio de pista mantiene la posición del reproductor. La canción carece de pistas y tablatura originales de referencia. Los recuentos del tema describen el flujo de Riffly y el acuerdo entre detectores.

| Etapa | Hallazgo |
|---|---|
| Salida original de MuScriptor | 3.295 ataques y 3.295 cierres. |
| Validación de MuScriptor | 3.280 notas tras exigir al menos 25 ms. Trece tenían duración cero y dos quedaron recortadas por el final del archivo. |
| Filtro por papel | «Guitarra completa» conservó las 3.280. La opción anterior «Principal» redujo a 2.527 según la regla de 65 ms. En la separación local, Principal y Rítmica conservan las notas y eligen un modo de digitación. |
| Ataques entre 4:11 y 4:12 | MuScriptor emitió siete eventos con cierres en el mismo instante y también emitió eventos válidos cercanos para esas alturas. La tablatura anterior dio 100 ms a cada una. Dettato y Basic Pitch detectaron las siete alturas dentro de 50 ms. En la nueva exportación duran entre 49 y 111 ms. |
| Digitación anterior y alphaTab | 3.235 de las 3.280 notas llegaron a la tablatura. alphaTab y la reapertura del GP7 conservaron las 3.235. |
| Transcripción nueva | El pase final con Dettato y TabCNN colocó 3.369 notas. alphaTab y el GP7 conservaron las 3.369. El error mediano al redondear el inicio del borrador pasó de 5,0 a 3,0 ms. |

La agrupación anterior de 45 ms afectaba al coste de tratar notas como una misma postura. Los tiempos originales se conservaban en el borrador y alphaTab podía agrupar ataques al redondearlos. Ahora la ventana de postura es de hasta 18 ms, adaptada al tempo. Se puede acortar un sobrante de hasta 45 ms cuando la misma cuerda recibe un nuevo ataque. Las demás cuerdas siguen sonando. La notación aumenta la resolución si una rejilla confunde ataques cercanos. El audio mantiene sus tiempos originales y las continuaciones se escriben como ligaduras de duración. [Documentación de duraciones de alphaTab](https://www.alphatab.net/docs/alphatex/document-structure)

## Comparación con referencias

Se separaron 12 fragmentos de desarrollo acústico y 24 de evaluación de GuitarSet y EGSet12, que incluyen ejecución solista y de acompañamiento. Las métricas de los tres detectores principales usan solo los clips con respuesta de todos ellos, 10 eléctricos y 11 acústicos. El emparejamiento exige la misma altura y una diferencia de ataque de hasta 50 ms. El F1 con final de nota exige además un error de final menor de 50 ms o del 20 % de la duración, lo que sea mayor. [GuitarSet](https://zenodo.org/records/3371780) · [EGSet12](https://zenodo.org/records/11406378)

| Detector | Eléctrica, precisión / recall / F1 | Acústica, precisión / recall / F1 | F1 con final, eléctrica / acústica |
|---|---:|---:|---:|
| MuScriptor | 84,8 / 79,9 / 82,3 % | 69,6 / 90,3 / 78,6 % | 65,3 / 38,5 % |
| Basic Pitch ONNX | 65,5 / 76,2 / 70,4 % | 62,7 / 87,3 / 73,0 % | 52,5 / 48,3 % |
| Dettato local | 86,8 / 87,3 / **87,0 %** | 76,9 / 93,0 / **84,2 %** | **79,6 / 54,0 %** |

Dettato redujo las notas sin pareja de 148 a 94 en eléctrica y de 68 a 49 en acústica. El error mediano eléctrico pasó de 10,0 a 8,2 ms en el ataque y de 30,0 a 14,6 ms en el final. En acústica, el ataque pasó de 9,3 a 9,4 ms y el final de 59,2 a 48,0 ms. Basic Pitch tardó menos por fragmento y recuperó algunos ataques del tema completo, con más falsos positivos en los clips comparables. La demo pública de Dettato devolvió un error de cuota. La comparación usa su modelo CUDA 2.0.1, que procesó el WAV completo de Renacer en 61,7 s en el benchmark del detector. [MuScriptor](https://arxiv.org/abs/2607.08168) · [Basic Pitch](https://github.com/spotify/basic-pitch) · [Dettato](https://github.com/kobimusic/dettato)

También se probaron cuatro interpretaciones con técnicas y notas conocidas. La guitarra clásica de *Romanza* aporta arpegios y notas sostenidas. El MIDI de GAPS da sus alturas e inicios, con la posición de cuerda fuera de esa referencia. Las anotaciones de IDMT identifican como fingerstyle eléctrico *Nocturne* y *Pathétique*. *Promenade* es un solo eléctrico con púa. [GAPS, `036_SN1wc`](https://huggingface.co/datasets/xavriley/GAPS) · [IDMT-SMT-Guitar, subconjunto 3](https://www.idmt.fraunhofer.de/en/publications/datasets/guitar.html)

| Interpretación | MuScriptor | Basic Pitch | Dettato con digitación asistida |
|---|---:|---:|---:|
| *Romanza*, acústica | 90,0 % | 54,9 % | **94,3 %** |
| *Nocturne*, eléctrica | **87,2 %** | 52,3 % | 75,6 % |
| *Pathétique* polifónica, eléctrica | **71,4 %** | 53,6 % | 68,2 % |
| *Promenade* monofónica, eléctrica | **100 %** | 89,7 % | **100 %** |

En los 24 clips de evaluación, TabCNN solo obtuvo F1 de notas del 46,7 % en eléctrica y 80,9 % en acústica. Como pista para el digitador de Dettato, elevó la coincidencia exacta de cuerda y traste aproximadamente del 75 al 80 % en eléctrica y del 58 al 91 % en acústica, sobre las notas emparejadas. Solo se usa una sugerencia si coincide en altura y ataque. La digitación puede elegir otra posición cuando la afinación o las notas sostenidas lo requieren. Se evaluaron FretNet y otras propuestas especializadas por documentación. Las cifras de este informe proceden de los modelos ejecutados. [TabCNN GuitarProFX, CC BY 4.0](https://huggingface.co/cstr/tabcnn-onnx) · [FretNet](https://github.com/cwitkowitz/guitar-transcription-continuous)

La corrección mediante flujo espectral mantuvo el F1 eléctrico de MuScriptor y redujo el acústico del 78,6 al 78,1 %. Añadir a Dettato notas avaladas por los otros dos detectores subió del 87,0 al 87,7 % en eléctrica y bajó del 84,2 al 83,8 % en acústica. Ambos métodos quedan como experimentos reproducibles. La notación usa un tempo global y subdivisiones binarias. La separación de guitarras superpuestas, los cambios locales de tempo y las técnicas especiales siguen dependiendo de la evidencia disponible en cada grabación.

## Verificación del flujo completo

Playwright completó Renacer en **1:44** reutilizando su aislamiento y *Follow the Road* de Josh Woodward en **2:27** desde la descarga hasta el borrador. Ambos trabajos usaron el perfil CUDA. La prueba pulsó el botón de creación una vez y comprobó que el cambio de pista mantuviera la reproducción y el cursor. Un fragmento de 12 s de *Carefree* completó el flujo de aislamiento con HTDemucs CPU en 23,4 s, con Dettato CUDA para la transcripción. Grabación de Josh Woodward · Carefree

## Reproducir

`benchmarks.transcription_capture` guarda las detecciones por proveedor. Para Basic Pitch y TabCNN se utilizó un entorno de Python 3.10 con `basic-pitch[onnx]==0.4.0`. El benchmark de Dettato usa PyTorch CUDA y `dettato==2.0.1`. `benchmarks.transcription_compare` mide detección, flujo espectral, combinaciones y digitación sobre las referencias. `benchmarks/export_transcription.cjs` crea GP7, MIDI, AlphaTex y un inventario de notas antes y después, con comprobación de reapertura en alphaTab. Los WAV, pesos y tablaturas de comparación quedan en `.lab`. [Herramientas de captura](../benchmarks/transcription_capture.py) · [Mediciones](../benchmarks/transcription_compare.py) · [Exportación](../benchmarks/export_transcription.cjs)
