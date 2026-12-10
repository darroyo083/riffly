# Informe de digitación

En 21 fragmentos reales transcritos por MuScriptor, la coincidencia exacta de cuerda y traste pasó del 59,59 % al 72,00 %. En los 11 fragmentos acústicos de GuitarSet pasó del 49,61 % al 72,91 %. Regenerar una tablatura hace cero llamadas de inferencia.

## Diseño

El asignador anterior priorizaba posiciones cercanas a un ancla y resolvía cada grupo según la elección previa. Podía acortar notas y producir acordes que sobrepasaban el alcance modelado. El nuevo asignador conserva varias rutas para la frase y recupera la de menor coste acumulado. Cada estado conserva la posición de la mano y las cuerdas ocupadas por notas que siguen sonando. El coste combina distancia en cuerdas y trastes, tiempo para desplazar la mano, apertura física, cuerdas al aire, digitaciones típicas de acordes y un contexto tonal estimado.

Las escalas mayor, menor natural, las dos pentatónicas y blues aportan una preferencia suave. Cada nota conserva su altura y duración, incluidas las cromáticas. Si una afinación o una combinación simultánea impide asignar una nota, Riffly cuenta la omisión y conserva la detección para que puedas cambiar de afinación o editar el borrador. El modelo adapta el alcance a guitarra eléctrica, acústica y bajo, y admite afinaciones personalizadas.

| Modo | Qué favorece |
|---|---|
| Auto | Equilibrio entre desplazamientos, agarres de acordes y posiciones habituales. |
| Beginner | Trastes bajos, cuerdas al aire y menor apertura de la mano. |
| Authentic | Patrón de posiciones y continuidad plausibles con las señales disponibles. |
| Solo | Continuidad melódica y cambios de cuerda contenidos durante pasajes rápidos. |
| Rhythm | Formas de acordes y transiciones cómodas de acompañamiento. |

Puedes regenerar desde las notas originales o desde el borrador, que incluye las notas que hayas editado. La regeneración devuelve una vista previa. Guardar usa el control de revisiones del editor. La época de grabación, el instrumento y la altura por sí solos dejan varias digitaciones posibles.

### Algoritmos investigados

- Hori et al. usan un HMM con Viterbi para equilibrar estados de digitación y transiciones. El enfoque minimax reduce las transiciones más difíciles de forma explícita. Una búsqueda exhaustiva sobre acordes y notas sostenidas hace crecer el número de estados. Riffly usa búsqueda en haz para limitar el trabajo por ataque. [HMM y Viterbi](https://www.jstage.jst.go.jp/article/imt/8/2/8_477/_article) · [Viterbi minimax](https://bpb-us-e1.wpmucdn.com/wp.nyu.edu/dist/2/2294/files/2016/07/285_Paper.pdf)
- El trabajo de Bontempi et al. combina criterios de ejecución con tablatura enriquecida. TabGen ofrece código MIT para convertir MIDI en Guitar Pro. Fretting Transformer aprende posiciones con datos de transcripción. Se implementó un algoritmo propio que funciona en CPU y admite restricciones físicas y técnicas sin inferencia local. [Bontempi et al.](https://iris.unibs.it/retrieve/handle/11379/624785/354614/2024_From_MIDI_to_tablature%20-%20Bontempi%20et%20al%20-%20SMC2024.pdf) · [TabGen](https://github.com/aguilasa/tabgen) · [Fretting Transformer](https://arxiv.org/abs/2506.14223)
- Los agarres CAGED motivan los patrones trasladables de acordes en afinación estándar. En otras afinaciones se mantiene la evaluación de alcance, simultaneidad y movimiento con sus cuerdas reales. [Sistema CAGED](https://www.daddario.com/en-eu/blogs/guitar/guitarists-guide-to-the-caged-system)

## Evaluación reproducible

Se usaron 36 fragmentos CC BY de grabaciones de guitarra con referencia por cuerda. El ajuste usó 12 fragmentos de GuitarSet de los intérpretes 00–02. La prueba reservó 12 de los intérpretes 03–05 y 12 de EGSet12. Algunos temas de GuitarSet se repiten con distintos intérpretes. Los fragmentos acústicos duran hasta 12 s y los eléctricos hasta 16 s. Las variantes recibieron exactamente las mismas notas y duraciones. La condición «referencia» elimina los errores del transcriptor para medir el asignador. En la condición «audio» se usaron las 21 respuestas disponibles del proveedor, 11 de GuitarSet y 10 de EGSet12. Las otras tres no entran en la comparación de audio por fallos del servicio durante la captura. [GuitarSet](https://zenodo.org/records/3371780) · [EGSet12](https://zenodo.org/records/11406378)

| Métrica en datos reservados | Anterior | Auto |
|---|---:|---:|
| Audio, F1 de notas detectadas | 0,8033 | 0,8033 |
| Audio, F1 de tablatura | 0,4787 | 0,5786 |
| Audio, cuerda y traste entre notas emparejadas | 730/1.225 (59,59 %) | 882/1.225 (72,00 %) |
| Audio, desplazamiento total en trastes | 632 | 696 |
| Audio, cambios de más de tres trastes | 23 | 20 |
| Audio, acordes con todas las alturas correctas | 155/233 | 155/233 |
| Audio, acordes con digitación de referencia | 82/233 | 118/233 |
| Referencia, F1 de tablatura | 0,6283 | 0,6975 |
| Referencia, cuerda y traste entre notas emparejadas | 63,09 % | 69,93 % |
| Referencia, notas escritas de 1.571 | 1.558 | 1.563 |
| Referencia, notas con altura e intervalo intactos | 1.527 | 1.563 |
| Referencia, casos físicamente inviables según el modelo | 3 | 0 |
| Referencia, cambios de más de tres trastes | 34 | 30 |
| Referencia, acordes con todas las alturas correctas | 237/249 | 245/249 |
| Referencia, acordes con digitación de referencia | 147/249 | 169/249 |

El F1 de notas compara altura e inicio dentro de 50 ms y el F1 de tablatura exige además cuerda y traste. Los cambios de más de tres trastes son un indicador de desplazamiento, no una calificación de la intención de un guitarrista. Con audio real, EGSet12 pasó del 70,34 % al 71,02 % de coincidencia. Con notas de referencia, el mismo conjunto eléctrico bajó del 75,69 % al 74,28 %. El mayor avance se midió en GuitarSet acústico. En audio real, el recorrido total subió en EGSet12 de 251 a 320 trastes y bajó en GuitarSet de 381 a 376.

En la prueba reservada de referencia, conservar una sola ruta obtuvo un F1 de 0,4363. Eliminar el contexto armónico con ocho rutas redujo el F1 a 0,6688 y el recorrido a 837 trastes. Ampliar el haz de 8 a 24 elevó el F1 a 0,7069 con 0,557 s de cómputo total frente a 0,214 s. En el conjunto de ajuste, 8 y 24 rutas obtuvieron el mismo F1 de 0,6358, con 0,130 s y 0,384 s respectivamente. Se conservó el haz de 8. En los datos reservados, el motor anterior tardó 0,464 s. El tiempo de CPU fue 0,469 s antes y 0,203 s después. En una pasada aparte, el pico de asignaciones Python medido con `tracemalloc` fue 265 KiB antes y 526 KiB después. Las cifras excluyen red, FFmpeg y el resto del servidor.

```sh
python -m benchmarks.fingering_data --dataset guitarset
python -m benchmarks.fingering_data --dataset egset
python -m benchmarks.fingering_compare --split development --source reference --variants legacy beam8 beam24 no-harmony
python -m benchmarks.fingering_compare --split holdout --source reference --variants legacy beam8 beam24 no-harmony
python -m benchmarks.fingering_compare --split holdout --source reference --variants legacy beam8 --memory
# Añade --remote al preparar ambos datasets para volver a consultar MuScriptor.
python -m benchmarks.fingering_compare --split holdout --source remote --variants legacy beam8
```

## Técnicas y Mistral

El editor conserva bends, vibrato, palm mute, slides, hammer-ons y pull-offs, incluidos ligados consecutivos. Los ligados y slides se validan sobre la siguiente nota de la misma cuerda. Las pruebas reabren un GP7 exportado con Drop D y verifican los efectos. MIDI conserva las notas y el pitch bend cuando está representado. Las indicaciones de articulación de Guitar Pro pueden perderse en MIDI y las notas muy próximas pueden coincidir al pasar por la rejilla.

El adaptador MuScriptor recibe tiempos, alturas y tempo. Dettato puede conservar el pitch bend del MIDI cuando se puede atribuir a una nota. Clasificar vibrato, slides y ligados requiere señales como la trayectoria de altura y los transitorios. El palm mute también exige evidencia de ataque y amortiguación. TART y EG-Solo aportan trabajo específico sobre articulaciones y tablatura, sin un servicio externo utilizable que se haya validado aquí. Guitar-TECHS aportó etiquetas para una prueba de clasificación remota. [TART](https://arxiv.org/abs/2609.11904) · [EG-Solo](https://bryanyu1997.github.io/EG-Solo_demo/) · [Guitar-TECHS](https://zenodo.org/records/14963133)

La clave de Mistral se verificó con una consulta de modelos y una inferencia. Las pruebas simbólicas enviaron seis frases de 16 notas con tiempos y alturas de referencia, tres de guitarra acústica y tres de eléctrica. Se pidieron exclusivamente posiciones compatibles. El motor de Riffly obtuvo 44/96 coincidencias y cero infracciones físicas en ese subconjunto.

| Prueba externa | Coincidencia o cobertura | Infracciones físicas | Mediana por llamada | Coste estimado |
|---|---:|---:|---:|---:|
| Mistral Small 4, seis frases | 45/96 | 11 | 0,68 s | 0,0006 USD |
| Mistral Medium 3.5, seis frases | 56/96 | 7 | 0,59 s | 0,0068 USD |
| Mistral Large 4, seis frases, 180 tokens | 0/6 respuestas JSON válidas | Sin datos | 2,97 s | 0,0041 USD |
| Mistral Large 4, seis frases, 1.200 tokens | 0/6 respuestas JSON válidas | Sin datos | 11,05 s | 0,0170 USD |
| Voxtral Small, cuatro audios y cuatro reintentos | 0/8 respuestas JSON válidas | Sin datos | 5,77 / 7,84 s | 0,0058 USD |
| Voxtral Small, nueve ventanas de técnica | 0/9 etiquetas válidas | Sin datos | 0,70 s | 0,0025 USD |

Estimación calculada con los tokens y segundos facturables devueltos por la API y las tarifas de referencia. El total aproximado fue de 0,033 USD, con una consulta de verificación adicional de coste inferior a 0,001 USD. El saldo efectivo en euros es una cifra de facturación de Mistral. La configuración de facturación quedó intacta. La muestra limitada favorece a Medium en coincidencia simbólica, con infracciones que requieren validación. Riffly usa el asignador determinista y mantiene los proveedores de transcripción configurables e independientes de Mistral. [Tarifas de Mistral](https://docs.mistral.ai/inference/pricing) · [Referencia de Voxtral](https://aclanthology.org/2026.eacl-short.18.pdf#page=9)

Los scripts `benchmarks/mistral_fingering.py` y `benchmarks/technique_audio.py` ejecutan consultas reales y acotadas con `MISTRAL_API_KEY`. Los benchmarks de digitación y exportación funcionan sin la clave. Los resultados de la prueba de técnicas miden la cobertura del formato solicitado y carecen de etiquetas válidas para calcular precisión por clase.
