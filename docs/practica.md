# Practicar con la tablatura de Riffly

Abre una canción del historial y selecciona **Práctica** para leer un ritmo simplificado o **Precisa** para ver los tiempos con la mayor resolución disponible. Pulsa sobre una nota o un compás para reproducir desde ahí. La barra permanece visible al desplazarte y **Seguir cursor** permite que la página acompañe la reproducción. El zoom, la pantalla completa y **Ocultar editor** liberan espacio para tocar.

En pantallas estrechas, los niveles de zoom del 140 % y el 165 % permiten desplazar la partitura horizontalmente para mantener separados los números de un compás denso. El desplazamiento vertical sigue siendo el de la página.

| Tecla | Acción |
|---|---|
| Espacio | Reproducir o pausar |
| ← / → | Saltar cinco segundos |
| ↑ / ↓ | Bajar o subir la velocidad |
| L | Activar o desactivar el bucle |
| F / Escape | Entrar o salir de pantalla completa |

El historial muestra fecha, duración y los modelos registrados. Los trabajos anteriores sin datos de procedencia muestran «Transcriptor sin registrar».

## Renacer

La entrada completa de **6:20** pasó de **3.369 a 3.710 notas** en la revisión 1. Los dos borradores se exportaron y se reabrieron en formato Guitar Pro 7 para verificar sus recuentos. La nueva digitación reutiliza las **3.807 detecciones** almacenadas y conserva la altura y el ataque exactos de cada evento que coloca. Añadió 349 ataques antes omitidos y dejó fuera 8 previamente escritos por conflictos de la nueva digitación. Los 18 conflictos pendientes se mantienen fuera del arreglo para una sola guitarra.

| Configuración evaluada sobre las mismas detecciones | Escritas | Fuera de registro | Conflictos |
|---|---:|---:|---:|
| Versión de partida, afinación estándar | 3.369 | 265 | 173 |
| Motor actualizado, afinación estándar | 3.367 | 265 | 175 |
| Motor actualizado, Drop D | 3.544 | 79 | 184 |
| Motor actualizado, re estándar | 3.707 | 79 | 21 |
| Motor actualizado, Drop Do♯ | 3.710 | 79 | 18 |
| Motor actualizado, mi bemol estándar | 3.710 | 79 | 18 |

**Afinación.** Las 265 detecciones fuera de la afinación estándar incluían 186 re♯2. En la pista aislada aparecen indicios de su fundamental y sus armónicos en varios pasajes. De los 186 eventos, 21 superaron un criterio espectral conservador que exigía una fundamental dominante sobre frecuencias vecinas y dos armónicos al menos 2 dB más fuertes que sus vecinos. Ninguna de las 79 detecciones más graves superó ese mismo criterio. Esto apoya usar **mi bemol estándar (Mi♭–La♭–Re♭–Sol♭–Si♭–Mi♭)** como ajuste de la tablatura. La mezcla no identifica de forma única las cuerdas al aire, un posible capo ni la afinación de cada guitarra. Sol♯ menor, el análisis armónico publicado para el vídeo, describe la tonalidad. Glorius · [Análisis de acordes del vídeo](https://chordify.net/chords/renacer-glorius-band-official-music-video-glorius-band)

**Solapamientos.** En la versión anterior, 112 de las 173 notas dentro del registro encontraban ya ocupadas todas sus cuerdas posibles. En 74 casos había por lo menos una nota iniciada antes del grupo de ataques. El aislador devuelve una pista conjunta de guitarra, que puede contener doblajes, armónicos o fugas. Estos números no permiten atribuir individualmente los conflictos a otra guitarra. La digitación puede terminar hasta 60 ms antes una cola que ya haya sonado al menos la mitad de su duración, siempre que resulte necesario para una postura viable. Los ataques cercanos tratados como un acorde siguen sujetos al límite de una nota por cuerda y al alcance de la mano. En el arreglo guardado, el recorte máximo fue de 55,4 ms y la comprobación de posturas no encontró conflictos físicos según esos límites.

**Tempo.** Ocho ventanas de 40 segundos de la mezcla devolvieron aproximadamente 152 BPM. Riffly conserva un tempo global para este arreglo. En grabaciones con cambios reales, el modo Práctica sigue usando ese tempo global y puede necesitar subdivisiones más finas.

**Comodidad.** Usando la mediana de los trastes pisados en cada grupo de ataques como aproximación de la posición de la mano, los saltos de más de tres trastes bajaron de 55 en la versión anterior a 40 en la guardada. Los ataques con una extensión longitudinal de al menos 10 cm bajaron de 30 a 20. Con la misma afinación y las mismas 3.710 notas, Beginner dio 60 saltos y 22 extensiones, Rhythm 55 y 21, Solo 55 y 21, y Authentic 39 y 19. Auto dio el menor recorrido acumulado en trastes de los cinco modos, con 1.742 frente a 1.801 en Authentic. Estas medidas describen el arreglo y aproximan la dificultad de tocarlo.

## Cuantización adaptativa

La vista Práctica intenta la figura más sencilla que cabe cerca de cada ataque o final. Mantiene el orden, distingue los ataques rápidos y repetidos y conserva las voces que siguen sonando. Usa figuras con puntillo cuando simplifican la duración. El audio, el borrador editable y las exportaciones siguen usando la representación precisa.

| Grabación completa | Ataques conservados | Semifusas o figuras más breves, Precisa → Práctica |
|---|---:|---:|
| Renacer, 6:20 | 3.710 | 5.987 → 221 |
| Follow the Road, 5:31 | 2.828 | 4.822 → 408 |
| Clear Air, 3:04 | 849 | 440 → 122 |

En Renacer, el desplazamiento mediano de un ataque respecto del borrador fue de 3,03 ms en Precisa y 12,33 ms en Práctica. El máximo en Práctica fue de 34,99 ms. Las continuaciones escritas como ligaduras bajaron de 7.817 a 1.546. Ambos modos conservaron 241 compases.

También se probó una rejilla fija de fusas con la misma salvaguarda para ataques rápidos. Conservó los 3.710 ataques, con 3.983 figuras totales y 231 semifusas o figuras más breves. La vista adaptativa usa 3.932 figuras totales y 221 de las más breves, a cambio de un desvío máximo de 35 ms frente a 25 ms con la rejilla fija.

## Validación con referencias

La evaluación usó 307 eventos anotados de seis fragmentos de 12 segundos de GuitarSet de los intérpretes 03, 04 y 05, con índices 201, 222, 266, 281, 307 y 323 en la versión de jhartquist. Se fijaron los clips sin consultar sus resultados y no se usaron para ajustar esta revisión. Se emparejó por altura y ataque dentro de 50 ms, una vez por evento. El F1 de tablatura exige además cuerda y traste correctos. Las notas no emparejadas son falsos positivos u omisiones respecto de la anotación. [GuitarSet](https://guitarset.weebly.com/) · [Distribución usada](https://huggingface.co/datasets/jhartquist/guitarset)

| Configuración | F1 de notas | F1 de tablatura | Cuerda y traste entre notas emparejadas | Falsos positivos | Omisiones |
|---|---:|---:|---:|---:|---:|
| Dettato, detección | 85,4 % | — | — | 69 | 27 |
| Riley GAPS, detección | 84,5 % | — | — | 40 | 53 |
| Basic Pitch ONNX, detección | 75,9 % | — | — | 113 | 50 |
| TabCNN GuitarProFX, detección directa | 62,4 % | 58,5 % | 93,7 % | 149 | 100 |
| Digitación anterior y nueva con evidencia TabCNN | 84,9 % | 67,4 % | 79,3 % | 67 | 31 |
| Dettato con ataques adicionales corroborados por Basic Pitch y TabCNN | 85,6 % | — | — | 74 | 22 |

El híbrido recuperó cinco coincidencias adicionales en detección y produjo cinco falsos positivos adicionales frente a Dettato. La configuración de Riffly conserva Dettato como fuente de ataques y usa TabCNN como indicio de posición. En la tablatura final de GuitarSet, el error mediano fue de 7,9 ms en el ataque y 34,7 ms en el final. Coincidieron todas las alturas de 23 de 30 acordes anotados y todas las posiciones de 20. Se recuperaron 9 de 14 ataques escalonados con otra cuerda aún sonando y una de dos rearticulaciones rápidas. Son subconjuntos pequeños y las etiquetas temporales no identifican la técnica de la mano derecha. La digitación mediana por fragmento fue de 21 ms en CPU frente a 20 ms antes. Renacer tardó aproximadamente 1,3 s en regenerar la digitación desde los eventos guardados.

Riley GAPS se ejecutó en la RTX 4060 con 15,85 s de carga y 0,66 s de inferencia mediana para un clip de 12 s. Dio menos falsas detecciones y finales más alejados de la referencia. Su F1 con final fue de 24,6 %, frente a 64,3 % de Dettato. Se mantuvo Dettato para las partes con notas sostenidas y acordes. La prueba cargó el checkpoint con el CRNN de notas y una lista explícita de tipos NumPy admitidos por PyTorch. [GAPS](https://arxiv.org/abs/2408.08653) · [Checkpoint](https://huggingface.co/xavriley/midi-transcription-models)

## Técnicas y límites de los modelos

- **Dettato** aporta alturas y tiempos. Las 3.807 detecciones de Renacer llegaron sin etiquetas de palm mute, slides, vibrato, hammer-ons, pull-offs ni bends. Riffly conserva los efectos si llegan etiquetados o se añaden en el editor. La prueba de exportación abre de nuevo un GP7 con los efectos y las cadenas de legato. [Dettato](https://github.com/kobimusic/dettato)
- **TabCNN** funciona como indicio de posición cuando la cuerda y el traste predichos son coherentes con la afinación y la altura. La evidencia de un modelo entrenado con afinación estándar tiene cobertura limitada en otras afinaciones.
- **Basic Pitch** obtuvo doce contornos de al menos un semitono en un fragmento etiquetado de bends de Guitar-TECHS, cero en uno con palm mute y uno en uno con vibrato. Son mediciones por fragmento. Los MIDI de esos tramos no incluían curvas de bend de referencia, de modo que no se calcula un F1 de técnica ni se convierten esos contornos en indicaciones de ejecución. [Basic Pitch](https://github.com/spotify/basic-pitch) · [Guitar-TECHS](https://guitar-techs.github.io/)
- **TART** separa transcripción, clasificación de técnicas y asignación del mástil. Es una opción de investigación para técnicas y mezcla ruidosa. Para una segunda guitarra simultánea harían falta pistas independientes o evidencia suficiente de separación entre intérpretes. La altura sola tampoco distingue afinación, cejilla y posición. [TART](https://arxiv.org/abs/2609.11904)

No hay una tablatura oficial alineada con la grabación de Renacer para calcular su precisión absoluta. La validación comprueba que las alturas de la versión guardada provienen de las detecciones, que el orden temporal se conserva y que ninguna posición incumple los límites del motor.

## Confirmación con grabaciones nuevas

Se descartó reforzar por igual todas las sugerencias de TabCNN. En un primer conjunto independiente esa variante elevó el F1 de tablatura acústica de 81,1 % a 82,8 % y redujo el eléctrico de 36,1 % a 27,8 %. La regla final refuerza el indicio solo cuando la nota detectada no se solapa con otra. En pasajes polifónicos aplica el peso anterior. La regla usa tiempos y posiciones compatibles con la afinación y no distingue por canción, género ni artista.

La regla quedó fijada antes de evaluar un segundo conjunto. Incluye cuatro interpretaciones completas de GuitarSet con índices 202, 236, 255 y 330, con funk, jazz y acompañamiento acústico, y cinco fragmentos eléctricos de 24 s de Guitar-TECHS P2. Se usaron `Drop3_m7b5`, `Set1_Maj7`, `Set1_min`, `Set2_7` y `Set2_m7b5` del [subconjunto Guitar-TECHS](https://huggingface.co/datasets/ryangowe/guitar-chord-mix/tree/4448053ced18e67a9f66bfab47ac2de3cc0b4521/clips/guitar-techs). Ambas versiones recibieron las mismas detecciones de Dettato y sugerencias de TabCNN. Ninguna de las nueve grabaciones se usó para ajustar la regla.

| Conjunto | Notas anotadas | F1 de tablatura anterior → nuevo | F1 de notas |
|---|---:|---:|---:|
| GuitarSet completo | 939 | 66,10 % → 66,60 % | 83,02 % |
| Acordes de Guitar-TECHS | 129 | 50,57 % → 50,57 % | 75,10 % |
| Total | 1.068 | 64,30 % → 64,75 % | 82,11 % |

Entre los ataques emparejados, la exactitud de cuerda y traste subió de 78,32 % a 78,86 %. Los cinco aciertos adicionales pertenecen a un solo de funk. Las otras ocho grabaciones quedaron iguales. Hubo 263 falsos positivos y 141 omisiones con ambas versiones. La mejora observada es de colocación y su alcance se limita a estas grabaciones. Renacer conservó exactamente la digitación guardada. El comparador se ejecuta con `python -m benchmarks.position_evidence_compare .lab/generalization-confirmation` sobre los archivos locales de anotaciones y detecciones.

## Comprobación local

Desde `frontend`, ejecuta `npx playwright test notation.spec.ts practice.spec.ts`. Para probar la interfaz con una grabación real, configura `RIFFLY_TEST_URL=http://localhost:8087` y `RIFFLY_PRACTICE_TRACK` con un título del historial. La prueba comprueba zoom, clic para iniciar desde una nota, atajos, foco en formularios, pantalla completa, editor oculto y seguimiento. Guarda capturas a 1440 y 390 píxeles, y a 320 píxeles con zoom al 165 %. El conjunto de Python se ejecuta con `python -m pytest -q backend/tests`.

## Afinación estimada y notas pedal

Las nuevas transcripciones locales con guitarra aislada comparan la afinación estándar con Mi bemol y Re estándar. El motor busca notas graves repartidas por la grabación y una nota corta que se repita entre distintas notas más agudas. Comprueba los armónicos pares e impares en el audio de ambas zonas. Si la evidencia resulta ambigua, conserva la afinación estándar. No identifica todas las afinaciones alternativas, cejillas ni la cuerda física con certeza. La contaminación de otra guitarra o del bajo puede inducir errores.

En Auto y Solo, el motor favorece la cuerda al aire para ese patrón y deja espacio a la melodía. Excluye del patrón los ataques simultáneos, las técnicas anotadas y los solapamientos largos. La preferencia conserva la altura. Puedes corregir la afinación y regenerar la digitación sin repetir la transcripción.

### Evaluación

- Fuerza Oculta completa, 5 min 24 s. Con Mi bemol estimado se asignaron 1999 de 2028 detecciones frente a 1949 en estándar. Coincidieron 1945 ataques por instante y altura, entraron 54 y quedaron fuera 4 antes asignados. En el compás 106 se conservaron los 16 ataques y los nueve Si♭3 pasaron a la segunda cuerda al aire. Sin una referencia anotada, la mayor cobertura no demuestra mayor precisión.
- En 47 grabaciones de control no hubo cambios de afinación. Al digitar 5371 notas de referencia de GuitarSet y Guitar-TECHS, ambas versiones asignaron 5358 y acertaron 3775 posiciones exactas, incluidas 296 al aire.
- Ejecuta `python -m benchmarks.tuning_compare` con las capturas locales de audio, Dettato y referencias en `.lab`. Los pasajes controlados reutilizan ataques de GuitarSet y simulan la transposición por remuestreo con alturas conocidas. Se acertaron 12 de 12 casos de desarrollo y 5 de 6 en dos fuentes reservadas para validación. En la fuente 330, Re se estimó como estándar. Se rechazaron 12 cambios falsos al desplazar las etiquetas sin modificar el audio. Esta prueba evalúa la inferencia de afinación por separado. Faltan grabaciones de guitarras realmente reafinadas con posiciones verificadas para medir la mejora global.

## Posiciones en frases repetidas

En Auto y Solo, si TabCNN no aporta posición para una nota, Riffly busca dos ataques distintos de la misma altura con una posición coincidente. Consulta hasta 24 eventos a cada lado dentro de la frase y a menos de tres segundos. Una discrepancia válida anula la sugerencia. La afinación debe permitir esa posición y la sugerencia tiene un peso limitado. No se propaga a otras notas como observación directa. Se excluyen el bajo, las técnicas anotadas y las notas pedal identificadas.

En el desarrollo se comparó también favorecer la zona central de los trastes cercanos. Con las 21 tomas de holdout y ms-independent, esa variante combinada con una sola observación cercana bajó de 1455 a 1448 aciertos. La opción de una sola observación sin zona mejoró el total pero perdió 21 posiciones en una toma. Se eligieron dos observaciones y un peso máximo de uno para reducir el efecto de errores aislados.

Para reproducir la comparación final, ejecuta `python -m benchmarks.repeated_positions` con las predicciones locales de Dettato y TabCNN. El control desactiva únicamente la nueva preferencia. Se usaron 35 grabaciones para comparar variantes. Se reservaron para esta iteración 12 de confirmation y 5 adicionales de practice-holdout, descartando guitarset-222 repetida. Son datos ya empleados en otras pruebas del proyecto.

| Métrica agregada en las 17 grabaciones | Anterior | Actual |
| --- | ---: | ---: |
| Ataques de referencia | 2500 | 2500 |
| Notas escritas | 2400 | 2400 |
| Aciertos de altura e inicio | 1979 | 1978 |
| Aciertos de cuerda y traste | 1568 | 1590 |
| F1 de tablatura | 64,00 % | 64,90 % |
| F1 de notas | 80,78 % | 80,73 % |

Seis tomas ganaron posiciones correctas, una perdió cuatro y diez empataron. La búsqueda puede cambiar qué notas se quedan sin posición. El detector de alturas sigue siendo el mismo. Al repetir la digitación sobre las detecciones completas de Fuerza Oculta y Renacer en Mi bemol no cambiaron las posiciones. Las pistas de posición en estándar que no producen la altura correcta con la afinación estimada se descartan.

## TabCNN con afinación adaptada

En transcripciones locales nuevas de guitarra con TabCNN se calculan tres representaciones de frecuencia del mismo audio. En Mi bemol y Re estándar el límite inferior de la transformada de Q constante se multiplica por 2 elevado a −1/12 o −2/12, respectivamente. Se conservan las muestras, el salto de análisis y el tiempo. Al decodificar se resta el desplazamiento de la altura base de cada cuerda. Dettato sigue recibiendo el audio original. Las predicciones alternativas solo se emparejan con los ataques después del consenso y se guardan para regeneración. No añaden notas al detector.

Para probarlo en el editor local, elige la afinación y regenera desde Detección original. Desde el borrador se respetan sus notas y se reutilizan las pistas de ataques que coincidan exactamente en tiempo y altura al cambiar de afinación. Los trabajos antiguos no contienen estas pistas y requieren una nueva transcripción para obtenerlas. Los enlaces de YouTube locales tienen una nueva versión de caché. Los audios ya guardados se pueden reutilizar.

El detector conserva la vía de graves y notas pedal. La segunda vía exige apoyo espectral en graves separados al menos un segundo, una predicción coincidente de sexta al aire y otras dos cuerdas al aire distintas en la misma afinación. Ante conflicto se mantiene la estándar. Las afinaciones Drop, cejillas, bajos residuales y capas de guitarra siguen siendo ambiguos.

### Comparación controlada

El conjunto de desarrollo incluyó 14 grabaciones. El conjunto de comparación incluyó 22 grabaciones de GuitarSet y Guitar-TECHS. Se reservaron seis más de GuitarSet para la comprobación final de esta iteración. Se remuestreó cada toma en dos alturas y se escaló el tiempo de las referencias. Dettato se ejecutó en la RTX 4060 sobre las 84 versiones, TabCNN en CPU con ONNX Runtime. La prueba simula una transposición sin reproducir el cambio de tensión o técnica de un instrumento real. TabCNN puede conocer material de GuitarSet. Estos datos no acreditan el mismo resultado en grabaciones comerciales.

F1 de tablatura con la afinación **indicada** en los tres métodos, comparando altura, inicio, cuerda y traste.

| Muestra | Anterior | Desplazar trastes | Adaptar frecuencias |
| --- | ---: | ---: | ---: |
| 22 tomas en Mi bemol | 48,78 % | 64,08 % | 69,97 % |
| 22 tomas en Re | 47,89 % | 56,38 % | 65,83 % |
| 6 finales en Mi bemol | 29,89 % | 63,48 % | 76,43 % |
| 6 finales en Re | 37,60 % | 63,48 % | 75,81 % |

En los primeros 44 casos se acertaron 2199 posiciones frente a 1566. Las posiciones correctas en ataques rápidos subieron de 449 a 541, las repetidas de 102 a 129, las de arpegio de 577 a 688 y las cuerdas al aire de 53 a 57. Los acordes de referencia con todas sus posiciones recuperadas subieron de 102 a 168. Las categorías se solapan. Los aciertos de inicio y altura pasaron de 2654 a 2656. La mejora se concentra en la digitación. En el subconjunto de diez tomas de acordes de Guitar-TECHS se perdieron 18 posiciones exactas entre las dos transposiciones.

En automático solo se reconocieron 4 de 44 y 1 de 12 afinaciones transpuestas. En los demás casos se mantuvo la estándar. No se cambiaron las 47 grabaciones estándar de control. El F1 de posición exacta del primer lote en automático fue 13,28 % en Mi bemol y 12,22 % en Re, frente al 0 % anterior al seleccionar siempre estándar. Al exigir simultáneamente altura, cuerda y traste, una afinación uniformemente equivocada impide cualquier acierto de posición.

En las pistas aisladas completas guardadas de Fuerza Oculta y Renacer, la pasada adicional de Mi bemol tardó 8,57 s y 8,32 s respectivamente, sin contar carga del proceso ni análisis de Re. Se encontraron 1086 y 877 pistas de posición compatibles con Mi bemol frente a cero utilizables en la salida estándar. No hay referencia de la interpretación real. En el trabajo completo nuevo de Fuerza Oculta se mantuvieron 1999 posiciones, con 1997 ataques idénticos en tiempo y altura, de los que 326 cambiaron de cuerda. Dos ataques difirieron en 87 y 57 ms.

### Reproducción local

Con las capturas locales del proyecto y soxr, ejecuta desde la raíz los siguientes comandos.

```sh
python -m benchmarks.tuned_audio prepare .lab/grid
python -m benchmarks.tuned_audio blind .lab/gridblind
python -m benchmarks.tuned_audio controls .lab/controlgrid
```

En la imagen CUDA con los pesos locales, monta o copia esos tres directorios con permiso de escritura y el script benchmarks/tuned_audio.py. Con PYTHONPATH=/app y HF_HUB_OFFLINE=1 ejecuta el script con el argumento infer seguido de la ruta para grid y gridblind por separado. Ejecuta después grids para cada uno de los tres directorios. Copia los resultados a sus rutas originales si no usaste montajes y ejecuta `python -m benchmarks.tuned_positions`. Las grabaciones, pesos y predicciones privadas no se incluyen en Git.

## Elección de afinación sin sexta cuerda y repeticiones rápidas

En las nuevas transcripciones locales se comparan los ataques de Dettato con las tres salidas de TabCNN antes de aplicar el consenso. Se puntúa el F1 de altura e inicio con correspondencia uno a uno a 50 ms. Cada evento pesa en proporción a su duración hasta 160 ms y cada pareja aporta el mínimo de sus dos pesos. Así cuentan tanto las coincidencias como los ataques sin pareja. No se usa el nombre del archivo ni su referencia. El cálculo reutiliza las inferencias locales.

Las evidencias de graves y cuerdas al aire conservan prioridad. Si no resuelven la afinación, se admite otra cuando la puntuación alcanza 0,50, supera en 0,08 a la estándar y en 0,02 a la segunda opción. Se requieren las tres predicciones, 12 ataques de entrada y 10 parejas. Si las dos hipótesis de graves compiten se conserva la estándar. No se activa en bajo ni sustituye una afinación manual. Una misma frase puede tocarse con varias afinaciones, y la coincidencia entre modelos no identifica al intérprete.

En Auto y Solo, un ataque aislado que repite la misma altura entre 40 y 200 ms después puede cerrar la cola anterior al inicio del nuevo ataque. Se limitan los solapamientos a 160 ms y se protege una nota sostenida más de 30 ms después de la segunda. Se excluyen ataques agrupados, técnicas, bends y posiciones distintas respaldadas directamente por el modelo. Se favorece repetir sobre la misma cuerda en pasajes rápidos sin imponerla. La entrada se conserva para regenerar. No se suprimen octavas ni armonías por su intervalo. Se descartó penalizar todos los saltos rápidos de cuerda y traste porque reducía los aciertos de posición en los controles.

### Comparación con 729bd30

Las dos versiones usaron las mismas predicciones locales. Se compararon el recuento de coincidencias, el F1 por ataque, el solapamiento temporal y el F1 ponderado por duración. En desarrollo la variante ponderada reconoció 16 de 28 transposiciones y mantuvo los 47 controles que se usaron para comprobar los umbrales. Las 22 grabaciones adicionales se reservaron para evaluar la elección de afinación en esta iteración, con 16 de GuitarSet y 6 de EGSet12. Cada una aporta una versión estándar y dos transposiciones. No son 66 interpretaciones independientes.

| Muestra | Afinación correcta antes y ahora | F1 de tablatura antes y ahora | F1 de notas antes y ahora |
| --- | --- | --- | --- |
| 56 transposiciones anteriores | 5 → 31 | 13,48 → 55,85 % | 82,46 → 82,60 % |
| 44 transposiciones adicionales | 6 → 32 | 13,98 → 54,05 % | 84,12 → 84,08 % |
| 47 controles estándar | 47 → 47 | 65,41 → 65,52 % | 80,09 → 80,09 % |
| 22 originales estándar adicionales | 22 → 21 | 75,05 → 74,12 % | 85,77 → 85,77 % |

En el primer lote, 22 transposiciones quedaron en estándar y 3 se asignaron al descenso equivocado. En el adicional fueron 11 y 1. Se produjo un falso cambio en una toma eléctrica estándar de EGSet12. Las transposiciones se hicieron por remuestreo con referencias de inicio y altura ajustadas. No sustituyen grabaciones de guitarras físicamente reafinadas. La mejora está en la posición, con escaso cambio en el F1 de notas. Las diferencias de F1 de tablatura son grandes porque con la afinación uniforme equivocada no pueden coincidir altura, cuerda y traste simultáneamente.

Para reproducir el conjunto adicional, ejecuta `python -m benchmarks.tuned_audio validation .lab` con las grabaciones locales de fingering. Ejecuta las fases infer y grids del procedimiento anterior en validation3 y validation4. Desde la raíz, `python -m benchmarks.automatic_positions` evalúa las predicciones de los cinco directorios. Para comparar con 729bd30 usa el mismo script con el backend de ese commit primero en PYTHONPATH y Python con la opción -P. El script separa las etiquetas de evaluación de las entradas del detector.

En el flujo local completo con Fuerza Oculta, el borrador pasó de 1999 a 2004 notas, manteniendo los 1999 pares de inicio y altura anteriores. Las detecciones sin posición bajaron de 29 a 24 y las repeticiones de igual altura en distinta cuerda entre 25 y 180 ms pasaron de 16 a 10. El control de alcance y cuerdas simultáneas no encontró infracciones. Con las detecciones guardadas de Renacer las repeticiones con cambio de cuerda pasaron de 16 a 11, aunque los saltos rápidos de cinco trastes o más entre dos notas pisadas pasaron de 15 a 16. Son medidas de ejecución y cobertura, sin referencia anotada de ninguno de los dos guitarristas.

## Revisión para tocar con una guitarra

En el editor local, abre una tablatura de guitarra en Auto o Solo. El selector Tablatura ofrece la mezcla editable y tres vistas de práctica de solo lectura. Puedes exportar la vista seleccionada a Guitar Pro o MIDI. El audio sigue siendo el de la pista elegida. Cambiar de vista no guarda cambios ni repite la transcripción.

- **Digitación revisada** mantiene las alturas, inicios, finales y técnicas. Busca otra disposición en frases rápidas de al menos cuatro ataques. La programación dinámica compara posiciones de una o dos notas, el alcance, los cruces de cuerdas y los cambios de traste en función del tiempo. Se fijan los extremos de frase, cuerdas al aire, enlaces y técnicas. No se simplifican acordes de tres o más notas.
- **Línea grave y Línea aguda** son arreglos de estudio. En series rápidas de voces paralelas permiten seguir una de las líneas y muestran cuántas notas se omiten. Admiten octavas móviles con ataques algo desfasados. En la línea grave se puede omitir una nota distante sostenida que interrumpe un patrón grave muy rápido. Una guitarra también puede tocar dobles notas. Estas vistas no identifican a intérpretes ni separan audio.

Se midieron las dos últimas partituras de Glorius disponibles en el historial local, incluida la edición guardada de Renacer. El análisis espectral de la pista aislada respaldó varias parejas de alturas en torno a 2:52 de Fuerza Oculta y 4:38 de Renacer. La separación estéreo fue insuficiente para asignar guitarristas. En torno a 5:00 de Renacer se encontraron series de octavas con ataques separados hasta unos 47 ms. Un guitarrista puede ejecutar octavas con un barrido. Se conservan las dos voces en la revisión completa.

| Medida antes y después | Fuerza Oculta | Renacer |
| --- | ---: | ---: |
| Ataques conservados | 2004 de 2004 | 3710 de 3710 |
| Saltos rápidos de al menos cinco trastes | 7 → 4 | 6 → 3 |
| Saltos rápidos de al menos tres cuerdas | 0 → 0 | 10 → 7 |
| Dobles notas con al menos dos cuerdas intermedias | 2 → 1 | 95 → 79 |
| Conflictos detectados de alcance o cuerda | 0 → 0 | 0 → 0 |

Para repetir la medición usa `python -m benchmarks.playability archivo.json` con el objeto score. Los saltos rápidos se cuentan entre ataques individuales separados como máximo 180 ms, agrupando inicios dentro de 35 ms. El salto de traste excluye cuerdas al aire. Son indicadores de esfuerzo, no una valoración de la fidelidad al original. En 6915 notas anotadas de control dentro del límite de 24 trastes, la revisión cambió dos posiciones. La versión revisada es opcional, porque incluso un salto grande puede ser intencionado.

Las pruebas de navegador de practice.spec.ts y review.spec.ts se ejecutaron con cada canción local. Se comprobó la reproducción, las tres vistas, la vuelta al original, los anchos de 320, 390 y 1440 píxeles y el recuento de ataques en los seis archivos Guitar Pro y seis MIDI. No se verificó la interpretación física con un guitarrista.

## Biblioteca y digitación de registro agudo

La biblioteca es la pantalla inicial si hay canciones. Las favoritas se guardan en el navegador y son independientes para cada origen. En local se puede iniciar una transcripción con el botón superior o con la ruta `/#new`. El visor privado solo sirve la biblioteca publicada y los recursos estáticos. Los enlaces a compases siguen usando la clave de la canción, incluso al cambiar de posición una nota.

En trabajos existentes elige **Tablatura → Digitación revisada** para comparar con la mezcla editable. La previsualización no guarda cambios. El visor utiliza las versiones revisadas publicadas. Para las nuevas transcripciones, la fase de colocación protege además los ataques con indicios de posición válidos en la afinación elegida.

En guitarra eléctrica, modos Auto y Solo, una segunda búsqueda por programación dinámica revisa líneas de al menos cinco ataques con tres alturas que alcanzan la primera cuerda y al menos dos posiciones en sus trastes 0 a 6. Estima la región de la mano a partir de hasta ocho notas por lado y compara posiciones equivalentes, con un coste por cambiar la propuesta anterior, saltos y cruces rápidos. Conserva acordes, pedales recurrentes y enlaces de técnicas. Los trastes 10 a 15 son el intervalo del centro preferido para candidatos en estas frases y no un límite del diapasón. Es una heurística de ejecución. No identifica al intérprete ni mide el timbre de cada cuerda.

### Validación del 13 de diciembre de 2026

Se comparó la revisión anterior de movimiento con la misma revisión seguida de la nueva búsqueda. La comparación empareja una sola vez cada nota de igual altura a un máximo de 50 ms, por proximidad temporal. Un acierto exige cuerda y traste correctos. La columna aguda comprende las alturas entre la primera cuerda al aire y seis semitonos por encima. Se validó que no cambian altura, tiempos, confianza, técnicas ni viabilidad de las notas simultáneas. La detección y su F1 permanecen iguales.

| Entrada | Aciertos antes → después / emparejadas | Registro agudo | Posiciones cambiadas |
|---|---:|---:|---:|
| Anotaciones de diez grabaciones | 887 → 893 / 1468 | 152 → 155 / 388 | 6 |
| Dettato | 353 → 353 / 620 | 73 → 73 / 192 | 0 |
| MuScriptor Medium guitarra | 193 → 210 / 486 | 58 → 65 / 140 | 29 |
| YourMT3+ | 197 → 212 / 506 | 32 → 39 / 151 | 18 |
| TabCNN | 193 → 198 / 401 | 20 → 24 / 111 | 20 |
| Combinación routed-confirmed | 251 → 251 / 580 | 41 → 41 / 170 | 0 |

Las capturas de detectores se reutilizaron sobre las mismas cuatro grabaciones Guitar-TECHS P3 01, 06, 10 y 12. La primera fila añade EGSet12 02, 04, 06, 08, 10 y 12. En estas seis muestras, las detecciones guardadas tampoco cambiaron (335/481). Los ajustes iniciales usaron las muestras impares de EGSet12 y P3 02, 05 y 09. La validación se repitió después de corregir una regresión en una prueba de extremos de frase. Las ganancias se concentran en P3 10 y 12. Las filas comparten grabaciones y sus denominadores difieren. Estos resultados no permiten generalizar una mejora a todos los estilos ni comparar directamente la calidad de detección de los modelos.

Para repetir la medición usa `python -m benchmarks.register_compare archivo.reference.json ...` con las anotaciones. Añade `--detector medium-guitar` u otro sufijo de captura para evaluar los eventos del archivo adyacente correspondiente. Los datos y pesos quedan fuera de Git.

En Fuerza Oculta cambiaron 42 de 2004 posiciones frente a la revisión anterior. De las 23 que salieron de los trastes 0 a 6 de la primera cuerda, 12 pasaron a la segunda y 11 a la tercera. En Renacer cambiaron 11 de 3710. Las dos canciones carecen de anotaciones verificadas de cuerda y traste. Estos recuentos miden cambios, no aciertos.

## Revisión por timbre

En el estudio local, abre una guitarra eléctrica con audio aislado y selecciona **Tablatura → Revisada por timbre**. La opción **Revisión clásica** mantiene el cálculo anterior. Las líneas grave y aguda se calculan sobre la nueva revisión. La mezcla editable sigue disponible y el cambio de vista no sobrescribe la transcripción. La revisión usa el WAV de guitarra ya guardado. Sin aislamiento, con otra familia de instrumento o fuera de Auto y Solo, se conserva la revisión anterior.

El endpoint local de práctica admite `?timbre=false` para reproducir la referencia clásica. El visor privado recibe únicamente las posiciones publicadas. El sonido en el visor sigue siendo sintetizado. Las ondas gráficas de la biblioteca se calculan con Bayer y canvas-dither a partir del título. No representan la forma de onda del audio.

### Método

Una regresión ridge local estima el traste a partir de 16 amplitudes armónicas relativas, medidas en ventanas de 60 a 145 ms, y 18 variables de contexto. Entre ellas están las digitaciones próximas, el registro, la polifonía y los indicios de TabCNN disponibles. La estimación guía una búsqueda de hasta 12 estados que conserva las cuerdas ocupadas, los enlaces entre notas, los bends y los pedales al aire. Las alternativas mantienen el tono y la duración. Se evitan cambios que introduzcan saltos de cinco o más trastes entre ataques rápidos o devuelvan una nota a los trastes 0 a 6 de la primera cuerda. Esta última preferencia es conservadora y puede dejar sin corregir una primera cuerda legítima. Cuando el detector propone una alternativa para una primera cuerda baja, se comprueba la zona de la mano antes y después.

Se descartaron un desplazamiento fijo hacia los trastes altos, la aceptación indiscriminada de las posiciones del detector y una primera variante espectral que generaba más saltos. El ajuste final usa 34 coeficientes y regularización 200. No requiere GPU ni servicios externos. La respuesta depende del instrumento, de la pastilla, de la distorsión y de la calidad del aislamiento.

### Medición frente a la revisión clásica

Los coeficientes se ajustaron sobre 6026 observaciones emparejadas de distintas transcripciones y anotaciones de 21 grabaciones de [Guitar-TECHS](https://zenodo.org/records/14963133) y [EGSet12](https://zenodo.org/records/11406378). Cada canción puede aportar varias representaciones de las mismas notas. La evaluación reservó otras diez grabaciones para este ajuste. Se reutilizaron capturas locales de los detectores. Se repitió la evaluación tras introducir las protecciones de ejecución, por lo que la medición final es de validación. La afinación de referencia se mantiene fija. Se mide la posición entre las notas emparejadas por tono y ataque a 50 ms como máximo, sin modificar la detección.

| Entrada | Conjunto | Cuerda y traste antes → ahora | Registro agudo antes → ahora |
|---|---|---:|---:|
| Notas anotadas | Guitar-TECHS P3 03, 04, 07, 08 | 363 → 438 / 543 | 75 → 117 / 157 |
| Notas anotadas | EGSet12 02, 04, 06, 08, 10, 12 | 457 → 468 / 585 | 76 → 78 / 117 |
| Dettato | Guitar-TECHS | 298 → 337 / 393 | 80 → 104 / 126 |
| Dettato | EGSet12 | 426 → 421 / 514 | 75 → 75 / 100 |
| YourMT3+ | Guitar-TECHS | 199 → 231 / 312 | 65 → 82 / 114 |
| TabCNN | Guitar-TECHS | 91 → 105 / 208 | 27 → 34 / 66 |
| MuScriptor Medium auto | Guitar-TECHS | 197 → 226 / 322 | 38 → 54 / 101 |
| MuScriptor Large auto | Guitar-TECHS | 165 → 217 / 311 | 23 → 56 / 102 |

El registro agudo comprende las alturas equivalentes a los trastes 0 a 6 de la primera cuerda. En total, con Dettato, el acierto pasa de 724 a 758 sobre 907. En ese registro concreto pasa de 155 a 179 sobre 226. En EGSet12 hay una regresión con Dettato que también aparece al transponer las mismas grabaciones uno y dos semitonos hacia abajo (372 → 368 / 487 y 336 → 332 / 453). Las versiones transpuestas no cuentan como canciones adicionales. La ganancia se concentra en Guitar-TECHS y en un solo intérprete de ese conjunto. No hay evidencia suficiente para afirmar significación estadística entre estilos o guitarristas. El F1 de notas permanece igual.

Para reproducir el ajuste desde la raíz con las capturas guardadas, ejecutar `python -m benchmarks.timbre_compare --train .lab/music-precision`. Para evaluar, pasar como argumentos los archivos de referencia de las grabaciones reservadas en ms-independent y, por separado, los de EGSet12 terminados en -0.reference.json en validation3. Se necesitan el WAV y los JSON de cada detector, incluida la rejilla TabCNN. El script comprueba la viabilidad física y la conservación exacta de ataques, duraciones, alturas y técnicas. No utiliza los audios personales para ajustar los coeficientes.

### Canciones completas en Docker

| Canción | Notas | Posiciones cambiadas | Saltos rápidos ≥ 5 trastes | Recorrido rápido en trastes | Conflictos físicos |
|---|---:|---:|---:|---:|---:|
| Fuerza Oculta | 2004 | 115 | 4 → 4 | 272 → 282 | 0 |
| Renacer | 3710 | 188 | 3 → 3 | 402 → 389 | 0 |

La revisión completa desde el estudio local tardó aproximadamente 1,1 y 1,8 segundos respectivamente sobre las pistas ya aisladas. Son tiempos de revisión, excluyen la separación y la transcripción. En Fuerza Oculta salieron cuatro notas adicionales de la primera cuerda baja y en Renacer tres. Ninguna entró en esa región. Las canciones no tienen referencia oficial disponible para verificar la cuerda original.

### Revisión contextual de cuerda y traste

En guitarra eléctrica con Auto o Solo, la revisión por timbre compara los armónicos de cada ataque con los de la grabación y los de la misma altura en los 18 ataques anteriores y posteriores a menos de cinco segundos. Usa 124 variables con el mismo conjunto de ajuste de 6026 observaciones. Una cuerda al aire aislada puede pasar a una posición pisada. Las repeticiones de pedal se protegen al encontrar al menos tres ataques de esa altura en el entorno de 900 ms. El buscador penaliza más los saltos de cuerda y traste en secuencias rápidas. Se mantienen los bloqueos por técnicas y las comprobaciones de notas sostenidas.

La referencia de comparación es la revisión por timbre anterior de 34 variables, reproducible con el mismo comando de evaluación. Se comparan aciertos de cuerda y traste entre notas emparejadas por altura e inicio a 50 ms. Las cifras de agudos corresponden a MIDI 64–70, una franja ambigua entre la primera cuerda y posiciones superiores de las demás.

| Entrada | Anterior | Contextual |
|---|---:|---:|
| Dettato, 12 escalas de P2 | 271/457 | 298/457 |
| Dettato, 6 finales de EGSet12 y 5 tomas de P3 | 699/859 | 717/859 |
| Dettato, total | 970/1316 (73,71 %) | 1015/1316 (77,13 %) |
| Agudos de ese total | 224/329 (68,09 %) | 238/329 (72,34 %) |
| Notas anotadas como entrada, mismas pruebas | 1187/1625 (73,05 %) | 1281/1625 (78,83 %) |

Son 23 fragmentos fuera del ajuste de coeficientes. En [Guitar-TECHS](https://zenodo.org/records/14963133) se usaron 24 s de cada escala de P2 con micamp, repartiendo proporcionalmente el inicio desde cero hasta el último inicio posible en orden de archivo. El ajuste ya incluía acordes de P2. Cuatro capturas de P3 (03, 04, 07, 08) comparten interpretación con otra señal de validación. También se incluyó la 11. En [EGSet12](https://zenodo.org/records/11406378) se usó el tramo posterior a 16 s de los índices pares 02–12. Los fragmentos sirvieron para comparar variantes, por lo que queda pendiente una prueba ciega con otros intérpretes. En la validación previa, TabCNN solo bajó de 105 a 104 aciertos sobre 208 y MuScriptor Large automático bajó de 56 a 52 sobre 102 en agudos. El F1 de detección de notas queda intacto.

Sobre los audios aislados de Fuerza Oculta y Renacer la revisión tardó 1,17 y 1,88 s. Cambiaron respectivamente 90/2004 y 106/3710 posiciones frente a la revisión anterior. Ningún conflicto físico según el comprobador. En Renacer los saltos rápidos grandes bajaron de 3 a 2 y los pares muy separados de 65 a 59, aunque el recorrido rápido aumentó de 389 a 402 trastes. En Fuerza Oculta ese recorrido bajó de 282 a 271. Sin anotación de referencia, estos cambios no permiten contar aciertos en las canciones.
