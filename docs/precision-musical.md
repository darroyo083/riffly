# Evaluación local de la precisión musical

La aplicación de referencia ejecuta Dettato con sugerencias de TabCNN GuitarProFX. Sigue funcionando con el commit `14dd4c0` y la tablatura guardada de Renacer. Esta evaluación usa otros intérpretes y grabaciones con anotaciones, con la RTX 4060 y sin servicios de transcripción remotos.

## Grabaciones y método

| Grupo | Uso | Grabaciones |
|---|---|---|
| Desarrollo | Ajustar el clasificador de consenso, la capa final de SynthTab y decidir el umbral de cobertura | 8 fragmentos de GuitarSet y 6 de EGSet12, usados solo en desarrollo |
| Primera evaluación | Comparar detectores, combinaciones y adaptación de SynthTab | 6 actuaciones completas de GuitarSet, 3 actuaciones completas de Guitar-TECHS P3 y 4 grabaciones de acordes de P1/P2. 1.240 notas anotadas |
| Confirmación | Verificar el selector congelado en grabaciones distintas | 4 actuaciones completas de GuitarSet, 4 actuaciones completas de Guitar-TECHS P3 y 4 grabaciones de acordes de P1/P2. 2.256 notas anotadas |
| Aislamiento | Comparar guitarra limpia, mezcla y dos separadores con las mismas anotaciones | 3 fragmentos de guitarra y percusión de *Hit the Streets* de Kevin MacLeod. 155 notas anotadas |
| Técnicas | Medir transferencia a otro intérprete | Se ajustó con P1 y se evaluó con P2 de Guitar-TECHS. 280 ventanas etiquetadas por grabación de 2 segundos |

El F1 de notas mide altura y ataque dentro de 50 ms. El F1 de tablatura exige además cuerda y traste. Se usa el mismo digitador para las salidas y la evidencia de posición se asigna de nuevo para cada combinación. Las rearticulaciones son ataques anotados de la misma altura con una separación de 25 a 220 ms. Se cuentan como acordes completos los grupos de tres o más alturas dentro de 25 ms que se recuperan enteros. Los arpegios se aproximan mediante ataques separados en cuerdas distintas mientras otra nota sigue sonando. [GuitarSet](https://zenodo.org/records/3371780) · [Guitar-TECHS](https://zenodo.org/records/14963133) · [EGSet12](https://zenodo.org/records/11406378)

La primera evaluación usó GuitarSet 207, 245, 273, 293, 315 y 344, y las tomas P3 02, 05 y 09. La confirmación usó GuitarSet 228, 260, 280 y 350, y las tomas P3 01, 06, 10 y 12. Ambos grupos incluyen tomas diferentes de los mismos intérpretes de P3. Esto permite medir transferencia entre grabaciones, con alcance limitado en intérpretes eléctricos. [Subconjunto de acordes, revisión fija](https://huggingface.co/datasets/ryangowe/guitar-chord-mix/tree/4448053ced18e67a9f66bfab47ac2de3cc0b4521/clips/guitar-techs)

- Acordes de la primera evaluación. `P1_chords_Drop3_Maj7`, `P1_chords_Set1_dim`, `P1_chords_Set2_m7` y `P2_chords_Set1_m7b5`.
- Acordes de confirmación. `P1_chords_Drop3_m7`, `P1_chords_Set1_m7`, `P2_chords_Set1_7` y `P2_chords_Set2_dim`.

## Detectores y ajuste

| Detector en la primera evaluación | F1 de notas | F1 de tablatura | Rearticulaciones | Acordes completos |
|---|---:|---:|---:|---:|
| Riffly, Dettato + sugerencias TabCNN | 81,26 % | 63,96 % | 16/26 | 70/85 |
| Basic Pitch ONNX | 69,94 % | 44,23 % | 19/26 | 56/85 |
| TabCNN GuitarProFX directo | 44,98 % | 35,18 % | 7/26 | 8/85 |
| SynthTab original | 37,71 % | 17,47 % | 8/26 | 12/85 |
| SynthTab con los pesos publicados de EGDB | 34,70 % | 22,44 % | 7/26 | 4/85 |
| SynthTab con la última capa ajustada en Riffly | 35,54 % | 20,15 % | 9/26 | 4/85 |
| Consenso Dettato, Basic Pitch y TabCNN | 81,08 % | 63,33 % | 16/26 | 72/85 |
| Clasificador de notas sobre esos tres detectores | 79,79 % | 61,75 % | 15/26 | 32/85 |
| YourMT3+ con filtro de programas de guitarra | 83,78 % | 71,66 % | 17/26 | 73/85 |
| YourMT3+ con todas las pistas melódicas | 85,92 % | 71,67 % | 17/26 | 73/85 |
| Selector Dettato / YourMT3+ por cobertura | 87,88 % | 75,18 % | 17/26 | 73/85 |
| Selector con ataques de Dettato corroborados por TabCNN | 88,39 % | 75,45 % | 18/26 | 75/85 |

El selector usa YourMT3+ con filtro de guitarra si devuelve al menos el 70 % de la cantidad de notas de Dettato. En otro caso conserva Dettato. El umbral fijo procede de la separación observada en desarrollo y anteriores resultados de la primera evaluación. La variante que además copia ataques de Dettato corroborados por TabCNN se evaluó aparte. No se usa el nombre de la grabación. YourMT3+ con filtro tuvo un F1 de notas del 89,86 % en GuitarSet y del 81,31 % en las actuaciones P3. En los acordes eléctricos de P1/P2 solo obtuvo 34,97 %, frente al 78,38 % de Dettato. La cobertura protege parte de esa pérdida. El checkpoint probado es **YPTF.MoE+Multi (noPS)**, con SHA-256 `ae38e415c79efd5592dcb9b658cdb99ddb11d4c4e1eaa364cab04a052473fc25`. [YourMT3+](https://arxiv.org/abs/2407.04822) · [Implementación de inferencia](https://github.com/openmirlab/mt3-infer) · [Pesos oficiales](https://huggingface.co/spaces/mimbres/YourMT3)

La adaptación de SynthTab congeló el extractor y entrenó solo la capa lineal final durante ocho épocas. La entropía cruzada de entrenamiento bajó de 0,646 a 0,462 y el F1 de tablatura subió de 17,47 % a 20,15 %, mientras el F1 de notas bajó de 37,71 % a 35,54 %. La red publicada predice trastes por fotograma. Descodificar los tramos consecutivos como notas facilita la reproducción, aunque no hay un cabezal que distinga dos ataques de la misma altura sin silencio entre ellos. Los pesos se mantuvieron en el área local de experimentación. [SynthTab, pesos y datos](https://github.com/yongyizang/SynthTab) · [TabCNN GuitarProFX](https://dafx.de/paper-archive/2024/papers/DAFx24_paper_99.pdf)

## Confirmación con grabaciones independientes

| Variante | F1 de notas | F1 de tablatura | F1 de duración | Rearticulaciones | Acordes | Arpegios | Ataques rápidos |
|---|---:|---:|---:|---:|---:|---:|---:|
| Riffly, Dettato + sugerencias TabCNN | 80,19 % | 62,85 % | 55,86 % | 240/321 | 118/172 | 734/999 | 506/766 |
| YourMT3+ con filtro de guitarra | 78,36 % | 63,97 % | 65,22 % | 282/321 | 130/172 | 684/999 | 422/766 |
| YourMT3+ con todas las pistas melódicas | 79,15 % | 64,85 % | 65,08 % | 283/321 | 130/172 | 708/999 | 449/766 |
| Selector por cobertura | 80,46 % | 65,49 % | 66,42 % | 283/321 | 130/172 | 747/999 | 491/766 |
| Selector con ataques corroborados | **82,27 %** | **66,86 %** | **67,64 %** | **284/321** | **137/172** | **771/999** | **509/766** |

El selector con confirmación redujo los falsos positivos de 369 a 327. El F1 de tablatura pasó del 77,68 % al 85,99 % en GuitarSet y del 58,77 % al 60,18 % en acordes de Guitar-TECHS. En las interpretaciones eléctricas de Guitar-TECHS P3 bajó del 41,39 % al 36,93 % y los aciertos en ataques rápidos bajaron de 113 a 73 de 264. La ganancia global depende en buena medida del material acústico, por lo que la combinación queda disponible como experimento local y Dettato sigue como predeterminado en Riffly.

Un bootstrap pareado por grabación, estratificado por colección y con 10.000 réplicas, dio intervalos exploratorios del 95 % de −0,13 a +3,71 puntos para el F1 de notas y −0,27 a +7,93 para tablatura. Con 12 grabaciones, la incertidumbre aún incluye una diferencia nula. El F1 de notas antes de la digitación pasó del 80,59 % al 82,43 %.

## Qué añade y qué pierde el aislamiento

Se mezclaron las guitarras anotadas con percusión al mismo RMS. Las versiones separadas se transcribieron con ambos detectores por separado. El SI-SDR se calculó frente a la guitarra limpia alineada.

| Entrada | SI-SDR aproximado | Dettato F1 de notas / tablatura | YourMT3+ F1 de notas / tablatura |
|---|---:|---:|---:|
| Guitarra limpia | referencia | 84,81 % / 74,05 % | 78,05 % / 61,32 % |
| Mezcla | 0 dB | 84,14 % / 58,90 % | 74,26 % / 36,03 % |
| BS-RoFormer-SW | 16,0–23,4 dB | 83,91 % / 73,82 % | 68,18 % / 60,61 % |
| Mel-Band RoFormer | 13,6–15,7 dB | 83,87 % / 67,74 % | 66,15 % / 54,62 % |

BS-RoFormer mejoró la cifra de tablatura frente a la mezcla, aunque bajó el F1 de notas de YourMT3+. El resultado mide una mezcla controlada con percusión. Harían falta pistas de guitarra de referencia en mezclas reales con teclados, voces y varias guitarras para generalizar la conclusión.

## Técnicas y líneas de investigación

- En Guitar-TECHS, el clasificador de cinco técnicas pasó de un F1 macro de **0,31** con MFCC a **0,60** al añadir trayectoria tonal y envolvente. F1 por técnica en P2, bend **0,66**, vibrato **0,65**, palm mute **0,60**, armónicos **0,73** y armónicos artificiales **0,37**. El resultado clasifica ventanas con etiquetas de grabación. Aún falta medir la detección de técnicas en notas individuales dentro de una canción, especialmente las transiciones de hammer-on, pull-off y slide.
- TART aporta una arquitectura de clasificación de técnicas y asignación del mástil. EG-Solo aporta MIDI con nueve técnicas y referencias de audio. No se reusaron audios de YouTube de ese conjunto en este experimento. [TART](https://arxiv.org/abs/2609.11904) · [EG-Solo](https://bryanyu1997.github.io/EG-Solo_demo/) · [FretNet](https://github.com/cwitkowitz/guitar-transcription-continuous)
- Para ajustar un detector de ataques y finales por cuerda, los datos útiles incluyen pistas reales con articulaciones y ataques alineados, junto con timbres eléctricos amplificados. Un buen núcleo de desarrollo es GuitarSet, Guitar-TECHS y EGSet12. GAPS amplía la guitarra clásica. GOAT aporta grabaciones directas eléctricas junto con tablaturas. Conviene reservar intérpretes y grabaciones enteras antes de ajustar y medir eventos de nota, además de fotogramas. [GAPS](https://zenodo.org/records/17152440) · [GOAT](https://arxiv.org/abs/2509.22655)
- MuScriptor publica código de inferencia local. Sus pesos requieren autenticación y aceptación de las condiciones en Hugging Face. La primera evaluación se hizo sin acceso. La comparación posterior con pesos autorizados aparece al final. [Instrucciones y condiciones de MuScriptor](https://github.com/muscriptor/muscriptor#huggingface-login-required)

## Repetir las mediciones

Los programas de `benchmarks` trabajan con carpetas de WAV y archivos `*.reference.json` de notas alineadas. Las capturas son locales. Los modelos y archivos de audio se guardan bajo `.lab/music-precision`, fuera de Git.

```powershell
python -m benchmarks.music_capture_local dettato <carpeta> --tabcnn <pesos-tabcnn>
python -m benchmarks.music_capture_local yourmt3 <carpeta>
python -m benchmarks.music_routing <carpeta>
python -m benchmarks.music_precision <carpeta>
python -m benchmarks.music_precision <mezclas> --isolation
```

La captura de YourMT3+ usó el repositorio `mt3-infer` en la revisión `2ea7d3ebbce9ea7bb65110a779e59ac357f2d7e4` con Transformers 4.43.4. Las pruebas usaron el contenedor PyTorch/CUDA existente, con los modelos ejecutados de uno en uno. El F1 es de eventos y no corresponde al F1 por fotogramas que publican algunos modelos de tablatura.

En las 12 grabaciones de confirmación, la mediana de captura fue de 6,05 s con Dettato y TabCNN GuitarProFX y de 3,48 s con YourMT3+. Los picos de memoria asignada por PyTorch fueron 1.734 y 1.633 MiB, respectivamente. Son cifras por detector, con el modelo cargado y sin el aislamiento previo. El selector requiere ambas capturas.

[Separación y transcripción de guitarras simultáneas](guitarras-simultaneas.md)

## Perfiles experimentales integrados en Riffly

Con el perfil CUDA, selecciona guitarra y un aislamiento local. Con las dos casillas desmarcadas se usa Dettato y, si está instalado, TabCNN. Las casillas se pueden combinar tanto en YouTube como con MP3 y WAV. Cada combinación crea una entrada de caché distinta y puede reutilizar el audio de un fragmento existente.

- **Máxima precisión** ejecuta primero Dettato y TabCNN. Al liberar la GPU se ejecuta YourMT3+ en un proceso aparte. Se aplica el selector por cobertura y ataques corroborados descrito en la evaluación. El nombre identifica el modo experimental. Los pasajes eléctricos rápidos pueden empeorar.
- **Separación multipista de guitarras** analiza las direcciones estéreo en ventanas de diez segundos. Se requieren dos picos separados al menos 0,20 en la escala lateral de −1 a 1 y consistentes dentro de ±0,075 en el 60 % de las ventanas activas. Con esa evidencia se invierte la matriz de ganancias y se transcribe cada salida por separado. Estas tolerancias son heurísticas. Un panorama estable puede corresponder a un efecto, a varios músicos o a una doble grabación. Con evidencia insuficiente se muestra la incertidumbre y se mantiene el arreglo conjunto.
- En **Pista de tablatura** se puede elegir la mezcla editable, una guitarra o las dos. Las pistas experimentales son de consulta y exportación. La opción de todas las guitarras activa el mezclador con volumen, solo y silencio. El exportador usa la vista seleccionada y el tempo común de las pistas. La reproducción usa dos elementos de audio y corrige derivas superiores a 50 ms.

Los directorios locales de YourMT3+ se montan en modo de lectura al iniciar Compose CUDA. Bajo `.lab/music-precision` se necesitan `mt3-infer` en la revisión indicada arriba, `checkpoints/yourmt3/mc13_256_g4_all_v7_mt3f_sqr_rms_moe_wf4_n8k2_silu_rope_rp_b36_nops/last.ckpt` y `mt3-deps`. En el contenedor Linux con Python 3.11 se instalaron allí mediante pip --target y --no-deps transformers 4.43.4, huggingface-hub 0.25.2, tokenizers 0.19.1, regex 2024.11.6, absl-py 2.5.1, mido 1.3.3 y pretty-midi 0.2.11.post0. Los pesos y dependencias locales quedan fuera de Git. La inferencia desactiva la descarga automática del checkpoint. [Código de inferencia](https://github.com/openmirlab/mt3-infer) · [Pesos](https://huggingface.co/spaces/mimbres/YourMT3)

La prueba del combinador reprodujo los ataques, alturas y finales de las 12 capturas de confirmación. En Edge, el enlace de Carefree entre 2 y 14 s reutilizó audio local, completó ambos perfiles en 90 s con 105 notas y conservó la mezcla. Una segunda petición de YouTube entre 31 y 43 s completó el perfil multipista en 64,75 s. El tiempo incluye carga de modelos y no permite extrapolar linealmente a una canción completa.

MuScriptor requiere iniciar sesión en Hugging Face y aceptar CC BY-NC 4.0 en la página de cada tamaño. El autor indica concesión automática tras la aceptación. Se comprobó el indicador de acceso automático y una respuesta HTTP 401 al solicitar el fichero de pesos mediano sin credenciales. Para la descarga local se requiere una cuenta autorizada con acceso de lectura. [Instrucciones oficiales](https://github.com/muscriptor/muscriptor#huggingface-login-required) · [Pesos medianos](https://huggingface.co/MuScriptor/muscriptor-medium)

## MuScriptor local en la RTX 4060 Laptop de 8 GB

En **Máxima precisión → Verificación de ataques** se puede mantener la mezcla de detectores anterior, pedir consenso estricto o añadir Medium o Large. Archivo y YouTube comparten el perfil. El motor estable sigue disponible. El filtro afecta también a cada pista cuando la separación estéreo resulta viable. El borrador principal conserva las detecciones previas al filtro. Para revisarlas, elige **Notas de partida → Detección original → Regenerar digitación** antes de guardar. La regeneración sustituye las ediciones de la vista previa.

### Instalación privada

Con la sesión de Hugging Face ya abierta en el equipo y las condiciones de ambos repositorios aceptadas, descarga únicamente los ficheros de inferencia desde la raíz de Riffly.

~~~sh
hf download MuScriptor/muscriptor-medium config.json model.safetensors --local-dir .lab/isolation/models/muscriptor-medium
hf download MuScriptor/muscriptor-large config.json model.safetensors --local-dir .lab/isolation/models/muscriptor-large
docker compose -f compose.yaml -f compose.isolation.yaml -f compose.isolation.gpu.yaml up -d --build
~~~

Reutiliza el nombre de proyecto Compose de tu instalación para conservar su volumen. Se requieren los modelos locales del perfil de precisión descritos arriba. Docker monta los pesos en lectura. No necesita las credenciales de Hugging Face ni su caché personal. Las pruebas de captura se ejecutaron con la red de Docker deshabilitada. La descarga de vídeos sí necesita red. Los pesos quedan fuera de Git y de la imagen. Consulta las condiciones CC BY-NC 4.0 de [Medium](https://huggingface.co/MuScriptor/muscriptor-medium) y [Large](https://huggingface.co/MuScriptor/muscriptor-large) y el [código de inferencia](https://github.com/muscriptor/muscriptor).

Se verificaron los SHA-256 de los pesos descargados.

| Modelo | Bytes | SHA-256 |
|---|---:|---|
| Medium | 1228144472 | ac80adbdf85d87231735fd948af7013441c0afced316c4e9067fd5d8a7fb97ec |
| Large | 5465642136 | ac4eb6ea87dfc26b6ca6b954c6b967ab87ad4c7d08e078b25214f13ed051f397 |

La imagen CUDA instala MuScriptor 0.4.0. Cada motor se ejecuta en serie en un proceso separado. Se lee el checkpoint en CPU para evitar duplicar en VRAM los pesos en precisión completa durante la carga. La inferencia utiliza FP16 con las excepciones internas del paquete. Hay que volver a comprobar este adaptador al actualizar la biblioteca.

### Selección y evaluación

El motor anterior usa YourMT3+ si devuelve al menos el 70 % del recuento de Dettato y reincorpora ataques de Dettato respaldados por TabCNN. Por debajo de ese umbral conserva Dettato. El consenso estricto pide coincidencia con Dettato o TabCNN. Medium y Large ofrecen una fuente adicional de confirmación. Se empareja una sola vez cada ataque de la misma altura a ±50 ms por fuente. Se conserva la secuencia previa si el filtro vaciaría la pista. No se suprimen octavas por su intervalo.

En el piloto de 12 grabaciones y 2256 notas, el F1 de notas y tablatura pasó de 82,27 / 66,86 a 82,88 / 68,54 con Medium automático y a 82,96 / 68,66 restringiendo Medium a tres clases de guitarra. El consenso estricto dio 81,76 / 67,10. Se validó la variante automática para evitar depender de la clasificación del timbre.

Evaluación aparte con 1020 notas de ocho interpretaciones completas de GuitarSet (222, 249, 287, 333) y Guitar-TECHS DI (P3 03, 04, 07, 08). Son grabaciones diferentes del piloto. Pueden coincidir intérpretes y material de preentrenamiento. Se aplicó la misma digitación con indicios de posición de TabCNN. El F1 bruto se calcula antes de digitar. Las otras columnas miden la tablatura escrita, con F1 agregado en porcentaje.

| Fuente | F1 bruto | F1 notas | F1 tablatura | Falsos positivos |
|---|---:|---:|---:|---:|
| Dettato | 81,22 | 81,07 | 64,40 | 186 |
| TabCNN | 45,33 | 45,35 | 32,14 | 794 |
| YourMT3+ | 79,16 | 79,09 | 61,14 | 125 |
| Medium | 69,59 | 69,59 | 53,77 | 348 |
| Large | 67,08 | 67,08 | 51,81 | 373 |
| Máxima precisión anterior | 82,02 | 82,04 | 66,23 | 159 |
| Consenso estricto | 82,71 | 82,73 | 67,63 | 121 |
| Consenso con Medium | 82,53 | 82,55 | 67,45 | 131 |
| Consenso con Large | 82,59 | 82,62 | 67,28 | 128 |
| Consenso con ambos | 82,50 | 82,53 | 67,14 | 133 |
| Votación Dettato, Medium y Large | 77,43 | 77,97 | 64,19 | 193 |

El consenso estricto subió el F1 de tablatura de 78,28 a 79,59 en GuitarSet y de 54,20 a 55,86 en Guitar-TECHS. En este último, ambos tamaños por separado alcanzaron 55,95 como verificadores. El estricto redujo los falsos positivos en 38 pero perdió 15 aciertos de 820. Las notas rápidas pasaron de 161 a 156 de 250 y los arpegios de 267 a 264 de 328. Se mantuvieron 14 de 26 repeticiones y 14 de 26 acordes completos. Por eso se conserva la opción sin filtro por defecto. Ocho grabaciones resultan insuficientes para declarar un ganador universal o una mejora en técnicas expresivas.

### Canciones completas sobre las pistas aisladas

| Tema | Duración | Medium, segundos y ataques | Large, segundos y ataques | Escritas / sin posición |
|---|---:|---:|---:|---:|
| Fuerza Oculta | 5:24 | 58,68 / 1880 | 133,39 / 1858 | 1949 / 79 |
| Renacer | 6:20 | 109,55 / 3344 | 230,41 / 3020 | 3367 / 440 |

Son tiempos de inferencia de MuScriptor con el modelo cargado. La carga en frío medida fue de 15,4 y 123,28 s. Los máximos de memoria asignada por PyTorch durante inferencia fueron 878 y 3374 MiB, excluida la carga. En las ocho grabaciones de evaluación se midieron 35,22 y 82,33 s acumulados en caliente. Los tiempos dependen de la densidad musical y excluyen separación, otros detectores y digitación.

Se reutilizaron detecciones de Dettato de las mismas pistas y se procesaron ambas canciones con TabCNN, YourMT3+ y ambos tamaños de MuScriptor. Los 725 y 1004 ataques de guitarra de YourMT3+ quedaron por debajo del umbral de cobertura frente a 2028 y 3807 de Dettato. En este caso el propio Dettato ya respalda toda la secuencia. Los tres filtros produjeron el mismo resultado. Se reimportaron los cuatro Guitar Pro conservando altura, cuerda y traste y se comprobó la cabecera MIDI. Sin anotaciones de referencia para esos temas no se puede medir su F1.

También se ensayó exigir a Dettato confirmación de YourMT3+, TabCNN o MuScriptor cuando la cobertura de YourMT3+ era baja. En cuatro casos del piloto el F1 de notas con Medium pasó de 79,09 a 79,40. En la única toma independiente afectada (P3 08) cayó de 81,43 a 78,37 con Medium y a 77,47 con Large. Se descartó esta variante. Habría retirado 924 ataques de Renacer con Medium sin poder verificar cuántos eran válidos.

### Guitarras simultáneas

Se reutilizaron cuatro mezclas controladas de diez segundos con 424 notas de referencia, dos posiciones estéreo y anotaciones por intérprete. Se comparó cada mezcla con las dos pistas obtenidas por inversión de la matriz de panoramas estimados. Se emparejaron altura y ataque sin conocer el intérprete y después se comprobó su asignación. Los aciertos de pista se calculan sobre notas acertadas. Quedan fuera las notas omitidas y falsas. Estas mezclas son pruebas diagnósticas del [experimento multipista](guitarras-simultaneas.md), independientes de la tabla de ocho grabaciones.

| Detector | F1 mezcla | F1 pistas separadas | Pista correcta entre aciertos |
|---|---:|---:|---:|
| Dettato | 78,31 | 80,68 | 329 / 332 |
| Medium | 60,81 | 70,95 | 311 / 315 |
| Large | 60,44 | 70,70 | 300 / 304 |
| Votación Dettato + Medium + Large | 70,56 | 75,24 | 316 / 319 |
| Votación Dettato + TabCNN + Medium | 75,20 | 79,90 | 317 / 320 |
| Votación Dettato + TabCNN + Large | 75,20 | 80,30 | 316 / 320 |

Incluso asignando cada clase de instrumento de MuScriptor a su intérprete mayoritario con las respuestas conocidas para cada mezcla, solo se atribuyeron 200 de 256 aciertos con Medium y 203 de 262 con Large. En el doblaje a la octava se obtuvieron 18/36 y 17/34. La etiqueta de timbre es insuficiente para separar personas. Se mantiene la decisión espacial anterior y se conserva la mezcla si no hay dos posiciones fiables. Estas pruebas no demuestran una solución para guitarras centradas. No se modificó el separador de audio.

### Repetición de las pruebas

Con el directorio de capturas montado con escritura en el contenedor CUDA y el código de benchmarks disponible como módulo, ejecuta por separado los dos tamaños. Cada captura conserva el tiempo y la memoria asignada por PyTorch. Usa una carpeta nueva si cambias los WAV, ya que el capturador reutiliza los JSON existentes.

~~~sh
python -m benchmarks.muscriptor_capture medium /capturas
python -m benchmarks.muscriptor_capture large /capturas
python -m benchmarks.muscriptor_capture medium /capturas --guitar-only
~~~

En el repositorio, cada WAV de evaluación necesita sus ficheros del mismo nombre base terminados en .reference.json, .dettato.json, .yourmt3.json y .tabcnn.json junto a las capturas anteriores. Para las pruebas de pares se emplean los archivos de players/inputs para Dettato y TabCNN y de ms-poly para MuScriptor (electric, mixed, drive y parallel12, cada uno en mix, inverse-0 e inverse-1).

~~~sh
python -m benchmarks.muscriptor_compare .lab/music-precision/ms-independent
python -m benchmarks.muscriptor_players
~~~

### Verificación de la interfaz en Docker CUDA

Con Edge y Playwright en localhost:8087 se seleccionaron los tres modos de verificación. Se completaron dos trabajos con Medium. El enlace de Carefree (2 a 14 s, audio en caché, perfil combinado) tardó 97,07 s y mantuvo la mezcla al detectar incertidumbre espacial. El editor pasó de 98 a 105 notas al recuperar la detección original. La subida de GuitarSet 222 con BS-RoFormer-SW tardó 120,86 s, con 264 notas escritas y una sin posición. La regeneración recuperó 279 escritas y una sin posición. Estas comprobaciones incluyen la cadena completa y son distintas de las capturas directas de detector. Large se comprobó en la imagen CUDA mediante el capturador y en la selección de la interfaz. No se midió un trabajo completo de Large desde el navegador.
