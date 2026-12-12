# Guitarras simultáneas y asignación de notas

El experimento recuperó dos pistas cuando cada guitarra ocupaba una posición estéreo fija. En duetos reales con la misma señal en ambos canales, el modelo Lead/Rhythm dejó ambas guitarras en la misma salida con frecuencia. La interfaz principal incluye ahora un modo multipista opcional para YouTube y archivos. [Uso de los perfiles](precision-musical.md#perfiles-experimentales-integrados-en-riffly). El reproductor experimental está en `.lab/music-precision/players/comparar.html` y funciona sin conexión.

## Qué se midió

Se usaron los primeros diez segundos de cada toma indicada en `benchmarks/players.py`. Las anotaciones por cuerda proceden de GuitarSet y Guitar-TECHS. Se comparó la misma guitarra combinada con sus versiones separadas, siempre con Dettato CUDA, TabCNN GuitarProFX y el digitador eléctrico de Riffly. El tempo común de 120 BPM sirve como rejilla de exportación. La prueba empieza en la pista de guitarras y excluye la separación del resto de la banda. Las tomas ya se habían usado para evaluar transcriptores. GuitarDuets aporta una comprobación independiente del aislamiento. [Análisis anterior](precision-musical.md) · [Guitar-TECHS](https://guitar-techs.github.io/) · [GuitarDuets](https://zenodo.org/records/12802440)

Para las tres mezclas de dos interpretaciones independientes con posición fija se combinaron dos eléctricas, una acústica con una eléctrica y dos eléctricas con saturación añadida a una de ellas. Hubo 386 notas de referencia. El SI-SDR se promedia entre fuentes tras emparejar las pistas por audio con asignación óptima. El F1 agrupa las notas de las salidas y exige altura y ataque a 50 ms, además de cuerda y traste para tablatura. La exactitud de posición y la atribución se calculan sobre notas acertadas. La atribución exige que cada nota se encuentre en la salida de su guitarra. La mezcla original carece de identidad por pista. Los unísonos simultáneos pueden dar lugar a emparejamientos ambiguos.

| Método | SI-SDR | F1 notas | F1 tablatura | Posición correcta | Atribución |
|---|---:|---:|---:|---:|---:|
| Pista combinada | 0,09 dB | 74,19 % | 33,85 % | 45,63 % | Sin separar |
| Dry Paint Dealer Lead/Rhythm | −0,72 dB | 64,88 % | 29,51 % | 45,49 % | 143/266 |
| Máscaras espectrales estéreo | 12,57 dB | 72,84 % | 45,56 % | 62,54 % | 285/291 |
| Inversión de panoramas estimados | 85,61 dB | 79,41 % | 47,64 % | 60,00 % | 292/295 |

La inversión resuelve dos ecuaciones lineales a partir de dos canales. Los 85,61 dB reflejan la construcción de las mezclas con ganancias constantes y panoramas exactos en la rejilla estimada. En seis remezclas de duetos reales con ganancias fuera de la rejilla se obtuvieron 32,3–50,4 dB por fuente. En la mezcla acústica y eléctrica los aciertos de cuerda y traste descendieron de 101 a 84 aunque se recuperaron más alturas. Los resultados abarcan pocos fragmentos y dependen de la producción estéreo.

## Pruebas que limitan la generalización

- **Duetos reales**. Se descargaron las mezclas y pistas originales de demo2, demo3 y demo5 del conjunto Real/test de GuitarDuets. Entre 8 y 18 s, los dos canales de cada mezcla tuvieron correlación 1. El SI-SDR medio fue 0,01 dB en la mezcla y −4,53 dB con Lead/Rhythm. Se aprendieron 24 plantillas espectrales por guitarra mediante NMF con audio aislado de 19 a 36 s. El SI-SDR medio subió a 3,17 dB, con dos pistas todavía bajo cero. Es una prueba asistida que requiere ejemplos individuales. Varias optimizaciones alcanzaron el límite de 150 iteraciones. Las tomas reales carecen de etiquetas de cuerda por evento para calcular F1. [Estudio de GuitarDuets](https://arxiv.org/abs/2507.01172)
- **Octavas, terceras mayores y quintas**. Se transportó una grabación real 12, 4 y 7 semitonos conservando los ataques. La mezcla y la inversión recuperaron 107 de 114 notas, con F1 de notas de 94,27 %. Las 107 se asignaron correctamente tras invertir. La digitación transportada es una hipótesis sintética. Se excluyó de la comparación de posiciones reales. Ninguna regla elimina intervalos.
- **Una o tres guitarras**. El control de una guitarra produjo un panorama. El modelo neuronal devolvió dos salidas y aumentó los falsos positivos de 35 a 83. En el trío se detectaron tres posiciones y la máscara acertó 49 de 55 notas, 41 en la pista correcta, con 42 falsos positivos. Una reflexión cruzada de 33 ms en un dúo creó un tercer pico espurio. Con panoramas muy próximos o centrados se observó uno solo. Los picos miden direcciones aparentes, no personas.
- **Armónicos y efectos**. En las tres mezclas principales se contaron falsos positivos a 12, 19 o 24 semitonos por encima de un ataque anotado. Hubo 3 con la mezcla, 19 con Lead/Rhythm y 2 con la inversión. La coincidencia es compatible con parciales superiores o duplicación entre pistas. No permite atribuir causalidad a la distorsión ni justificar un filtro de octavas.
- **Renacer**. En 13 ventanas de 10 s espaciadas 30 s sobre la salida de BS-RoFormer-SW se observaron de uno a cuatro picos. Sin fuentes individuales de referencia, el número de guitarristas queda indeterminado. La canción se usó únicamente para inspección.

## Alternativas estudiadas

La estimación espacial usa la relación compleja entre diferencia y suma estéreo, selecciona celdas con fase coherente y busca máximos en un histograma ponderado. Con dos máximos se puede invertir la matriz de ganancias. Las máscaras suaves admiten más direcciones y sufren cuando coinciden varios sonidos en una misma celda. DUET incorpora también retardo entre canales. [Yılmaz y Rickard](https://personal.math.ubc.ca/~oyilmaz/preprints/duet_YR.pdf)

El modelo local Dry Paint Dealer estima Lead y obtiene Rhythm por sustracción. Los papeles musicales pueden intercambiarse entre intérpretes. MVSep ofrece una modalidad similar por API. Banquet condiciona la separación con un ejemplo de sonido. Un ejemplo aislado permitiría orientar la selección por timbre, con la dificultad de distinguir dos guitarras similares o un mismo músico cambiando de efecto. [Modelos Lead/Rhythm](https://msst-bible.pages.dev/lead-and-rhythm-guitar) · [MVSep](https://mirror.mvsep.com/en/full_api) · [Banquet y código](https://github.com/kwatcharasupat/query-bandit)

El seguimiento de voces mediante modelos semi-Markov puede combinar continuidad melódica, acordes y ritmo. Suponer melodía monofónica penaliza dobles cuerdas y arpegios. Para entrenar un modelo con asignación invariante a permutación harían falta referencias por interpretación, cambios de panorama y ejemplos de una sola guitarra con efectos. Los tres duetos reservados para evaluación resultan insuficientes para ajustar y validar esa arquitectura. [Transcripción conjunta de solista, bajo y rítmica](https://sts.kuee.kyoto-u.ac.jp/ja/people/k.yoshii/papers/icassp-2019-shibata.pdf) · [MoisesDB](https://archives.ismir.net/ismir2023/paper/000073.pdf)

## Reproducción local

Desde la raíz, en el entorno CUDA de Riffly con modelos en /models, se necesitan las capturas WAV y referencias de la evaluación anterior y las carpetas demo2, demo3 y demo5 con mix.wav, guitar1.wav y guitar2.wav en .lab/music-precision. Usar una carpeta de resultados limpia al cambiar una mezcla, ya que las capturas se reutilizan por nombre.

```sh
python -m benchmarks.players
python -m benchmarks.players_challenge
python -m benchmarks.players_neural
python -m benchmarks.music_capture_local dettato .lab/music-precision/players/inputs --tabcnn /models/tabcnn-gpfx.onnx
python -m benchmarks.players_compare
python -m benchmarks.players_timbre
python -m benchmarks.players_transfer
```

El informe por caso queda en `players/results.json`. Se limita el SI-SDR a ±100 dB en reconstrucciones exactas. Para cada pareja verificada, ejecutar con las dependencias de frontend instaladas y después reconstruir la página de escucha.

```powershell
$dir = '.lab/music-precision/players'
node benchmarks/players_export.cjs "$dir/electric.gp" 10 "$dir/inputs/electric-inverse-0.score.json" "$dir/inputs/electric-inverse-1.score.json"
python -m benchmarks.players_preview
```

Se exportaron y reimportaron con alphaTab seis archivos GP7. Se comprobaron los ataques, cuerdas y trastes frente a la partitura renderizada. La página local incluye audio y tablaturas de esos ejemplos. La prueba de Edge comprobó reproducción, volumen, silencio, solo, selección de pista y descarga. La página no procesa canciones nuevas.
## Confirmación independiente en la aplicación

Se reservaron demo4 y demo8 de Real/test de GuitarDuets. Para cada toma se evaluó el tramo 8–18 s y se usó como consulta el audio aislado de 19–29 s para Banquet. Las plantillas NMF usaron hasta 17 s desde el segundo 19. Las consultas son una ventaja experimental que habitualmente falta en un enlace de YouTube.

| SI-SDR por guitarra en dB | Mezcla publicada | Banquet | NMF con ejemplos |
|---|---:|---:|---:|
| demo4, guitarra 1 | 5,40 | 5,61 | 5,98 |
| demo4, guitarra 2 | −4,83 | −8,47 | −1,24 |
| demo8, guitarra 1 | 3,78 | 3,67 | 3,45 |
| demo8, guitarra 2 | −5,30 | −5,36 | −2,33 |

Se ejecutó Banquet en CUDA con el checkpoint ev-pre-aug, cargando estrictamente los pesos del modelo y de PaSST. La inferencia usó el módulo de separación directamente, un ejemplo por lote y una pasada por objetivo. Las clases de entrenamiento de Lightning y métricas se sustituyeron por clases base para cargar el módulo de inferencia. Los resultados desaconsejan usarlo para atribuir identidad entre acústicas parecidas. Las dos mezclas originales hicieron que el detector espacial se abstuviera. [Banquet, revisión probada](https://github.com/kwatcharasupat/query-bandit/tree/79ed5bb75e5c3a40cd319d9d990cee913fc65c26) · [Checkpoint](https://zenodo.org/records/13694558)

Al volver a mezclar las pistas aisladas con ganancias laterales fijas y panoramas −0,65 y +0,65, el inversor alcanzó cerca de 74,4 dB en las cuatro fuentes. En demo4, al pasar el WAV por la aplicación completa con BS-RoFormer-SW, el SI-SDR fue 59,80 y 62,80 dB. El valor de partida de la guitarra combinada fue 0,24 dB por fuente. En Edge se verificaron la reproducción de la segunda guitarra, el mezclador, solo, silencio y el archivo GP7 reimportado con 25 y 55 ataques. Este resultado corresponde a una remezcla controlada, con dos fuentes y ganancias constantes.

El diagnóstico de seguimiento melódico de `benchmarks/voice_tracking.py` asigna cada ataque por distancia tonal, tiempo desde el último ataque y ocupación de la voz. Recibe notas de referencia perfectas y compara ambas permutaciones de identidad. En las armonizaciones paralelas de tercera, quinta y octava acertó 36 de 38 en cada una. En los cinco dúos independientes del ensayo anterior acertó 341 de 589, frente a 410 al asignar todo a la voz mayoritaria conociendo las etiquetas. Las voces se cruzan y una guitarra puede ejecutar varias notas. El algoritmo se mantiene como diagnóstico.
