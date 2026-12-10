# Benchmark reproducible de separación y transcripción

**No se ha gastado dinero ni enviado a terceros la canción Renacer.** Se midieron Demucs
`htdemucs_6s` en CPU, Basic Pitch 0.4.0 en ONNX y seis llamadas a MuScriptor sobre
una mezcla generada por Riffly. Los recortes de GuitarSet se usaron **solo localmente**.
Los tiempos de este equipo no son los de una API GPU ni expresan disponibilidad futura.

## Reproducción

Python 3.12; Demucs 4.0.1, PyTorch/torchaudio 2.5.1 CPU, Basic Pitch 0.4.0 y ONNX Runtime.
Basic Pitch declara TensorFlow como dependencia aunque no es necesario para ejecutar
su fichero ONNX en Linux: en Python 3.12 se puede instalar el paquete con `--no-deps`
y añadir las dependencias de inferencia explícitas al entorno. Ejemplo en un venv:

```bash
pip install 'numpy<2' scipy soundfile pretty-midi 'httpx[socks]' 'pydantic>=2' librosa resampy mir_eval onnxruntime pytest
pip install --no-deps basic-pitch==0.4.0
pip install torch==2.5.1 torchaudio==2.5.1 --index-url https://download.pytorch.org/whl/cpu
pip install demucs==4.0.1
python -m pytest -q benchmarks/test_provider_benchmark.py
python -m benchmarks.guitarset .lab/guitarset
python -m benchmarks.provider_benchmark --guitarset .lab/guitarset > .lab/resultados.jsonl
python -m benchmarks.provider_benchmark --case clean --minutes 3 5 --core 30 --context 1 > .lab/largas.jsonl
# Opcional: envía únicamente las muestras sintetizadas al endpoint público de Kyutai.
python -m benchmarks.provider_benchmark --transcriber muscriptor --case distorted > .lab/muscriptor.jsonl
```

La primera ejecución descarga los pesos públicos de Demucs (≈52,4 MiB), no
sube audio. Se puede ejecutar con `--separator none` para transcripción directa
y control aislado, sin PyTorch. El programa imprime JSONL y no necesita claves.
Para reproducibilidad en CPU fija `RIFFLY_BENCH_THREADS=2` o `4`, `OMP_NUM_THREADS`
y `OPENBLAS_NUM_THREADS`. Los tiempos incluyen la E/S y el cálculo de las
métricas en `elapsed_sec`, y desglosan inferencia por fase en `separation_sec`
y `transcription_sec`. Los primeros resultados sufren arranque en frío de librosa/ONNX.

## Datos y criterios

- Casos procedurales del proyecto: solista con distorsión y bends, guitarra
  limpia polifónica, bajo, batería y dos guitarras juntas. Las pistas y las
  etiquetas de nota se generan por separado; sirven para regresión, no para
  generalizar a canciones comerciales. `isolated_reference` es un control
  con el objetivo conocido, **no un proveedor**.
- Dos recortes de 10 s de [GuitarSet](https://doi.org/10.5281/zenodo.1422265)
  (Xi et al., CC BY-NC 4.0 según el registro original), extraídos del
  [espejo de Hugging Face](https://huggingface.co/datasets/jhartquist/guitarset)
  y mezclados con acompañamiento sintético. Uso local de investigación, no
  se redistribuyen ni se incorporan a producto comercial. Se conserva
  la tablatura de referencia de la guitarra acústica. No se incluyen sus
  audios en el repositorio. La referencia de cada caso se identifica con
  `track_id` en los resultados.
- Las pruebas de 3 y 5 minutos repiten una mezcla procedimental, no son
  canciones distintas ni sustituyen a una validación con canciones completas
  multitrack. Casos adecuados para ampliar: [Slakh2100](https://www.slakh.com/)
  (mezclas multitrack sintéticas de longitud completa) y
  [Guitar-TECHS](https://zenodo.org/records/14963133) (guitarra eléctrica y técnicas).
- Para aislamiento, SDR = 10·log10(energía de la referencia / energía del
  error) sin ajuste de ganancia. SI-SDR usa la proyección escalar sobre la
  referencia, previa eliminación de DC. No es BSS Eval SDR. Las señales deben
  tener iguales muestras en el tiempo; no se corrigen desplomes mediante
  desplazamiento, cambio de duración o alineación posterior.
- F1 notas: emparejamiento uno a uno por pitch y onset ±50 ms antes de asignar
  digitación. F1 tablatura requiere también cuerda y traste exactos. La
  digitación se mide en las notas colocadas y emparejadas por pitch; varias
  digitaciones válidas pueden tocar el mismo pitch, de modo que no coincidir
  con la referencia no equivale siempre a tocar mal. Acordes incompletos
  se cuentan si falta algún pitch de los grupos de tres o más notas.
  Las duraciones se comparan por separado y Basic Pitch se evaluó sin
  conversión de curvas de pitch bend ni inferencia de BPM.
- Comparación por fragmentos: ventanas con contexto solapado, fundido lineal
  y suma normalizada en posiciones de muestra originales; después
  **una sola transcripción y digitación globales**. Así no se concatenan
  notas ni se reinicia el tempo entre cortes. El modelo puede de todos modos
  perder un ataque o un sustain; una prueba con identidad confirma alineación,
  no equivalencia musical. El troceado queda fuera del flujo por defecto.

## Límites de la validación

El benchmark de Demucs en CPU es del modelo, no de fal, Replicate ni de otro
hosting de Demucs. No se ejecutaron APIs de pago ni se extrapola su tasa de
fallo, latencia o factura. El acceso a Kyutai fue una prueba de su demo
pública, no una dependencia recomendada para producción. La separación
generalista de guitarra no puede asumir acústica/eléctrica ni solista/rítmica
por separado: las métricas de los casos etiquetados con roles miden ese límite.

## Resultados observados · 10 de diciembre de 2026

F1 de notas / F1 de tablatura (un valor más alto es mejor). «Entero» es una
sola invocación a Demucs, que aplica su segmentación interna. «Fragmentos»
añade una división exterior de 4 s con 0,65 s de contexto a cada extremo.

| Mezcla y modelo de transcripción | Sin separar | Demucs entero | Demucs en fragmentos | Objetivo aislado de referencia |
|---|---:|---:|---:|---:|
| Solista distorsionada + rítmica + bajo + batería, Basic Pitch | .235 / .238 | .095 / .111 | .267 / .250 | .757 / .486 |
| Acordes limpios + bajo + batería, Basic Pitch | .609 / .796 | .355 / .373 | .206 / .237 | .966 / 1.000 |
| Bajo + dos guitarras + batería, Basic Pitch | .210 / .075 | .459 / .211 | .400 / .151 | .561 / .281 |
| GuitarSet acústica comp + eléctrica + bajo + batería, Basic Pitch | .373 / .233 | .568 / .302 | .570 / .366 | .688 / .382 |
| GuitarSet acústica solo + eléctrica + bajo + batería, Basic Pitch | .380 / .061 | .600 / .182 | .619 / .229 | .721 / .424 |
| Solista distorsionada + rítmica + bajo + batería, MuScriptor | .274 / .268 | .000 / .000 | .231 / .167 | .966 / .621¹ |

¹ Una primera llamada de MuScriptor al objetivo aislado funcionó; la segunda
devolvió no disponible. El ensayo constó de **5/6 llamadas exitosas**,
contando ambas llamadas a mezcla original y ambas al objetivo aislado.
No es una estimación estadística de uptime. Las dos transcripciones de la
mezcla original obtuvieron el mismo F1; la latencia total varió de 7,1 a
15,0 s. Los puntos de Demucs + MuScriptor se obtuvieron de Demucs local
y el transcriptor remoto, con un único caso.

El SI-SDR de Demucs completo pasó de −6,54 a 11,44 dB para la acústica
de acompañamiento, y de −7,48 a −1,58 dB para bajo. Bajó de 2,35 a
−23,24 dB para la solista con otra guitarra presente. La referencia de esa
prueba contiene únicamente la solista, mientras Demucs devuelve todas las
guitarras que reconoce. En acordes limpios, el Demucs local perdió parte
de los **8/8 acordes** (original: **0/8 incompletos**).
La digitación de la acústica solista, condicionada a notas colocadas y
acertadas en pitch, pasó de 13,8% directa a 30,0% entera y 36,7%
fragmentada, aún por debajo de 58,1% al transcribir el objetivo aislado.
Los demás SDR, errores de duración, acordes y digitación detallados están
en [los datos JSONL](../benchmarks/results/provider-benchmark-2026-12-10.jsonl).

Por HTTP real, **Demucs Visualizer** respondió 200 a `POST /api/separate`
sobre una mezcla sintética de 8,5 s: 27,68 s y seis pistas. Descargar
la guitarra en `GET /api/track/{job}/guitar` tardó 9,81 s, devolvió un
WAV estéreo de 44,1 kHz y mantuvo 8,5 s exactos. El F1 de notas/tablatura
con Basic Pitch fue .286/.276 y SI-SDR −6,50 dB, frente a .609/.796
y 1,45 dB en la mezcla original. El coste facturado fue 0 USD en este
ensayo; no prueba que una canción larga funcione ni que la demo sea apta
para producción. El host Politrees devolvió su configuración de Gradio;
no fue una medición de separación.

**Decisión:** mantener el modo directo disponible, no activar fragmentación
ni asumir que una señal separada que produce notas es mejor. Para elegir
entre separadores especializados, evaluar archivos con derechos claros y
pistas de referencia comparables, y reportar por separado coste, precisión
y disponibilidad. No se ejecutó Renacer ni hay un ranking empírico de
las APIs comerciales.

### Pruebas a escala de 3 y 5 minutos

- **180 s**, Basic Pitch directo: F1 de notas .610, F1 tab .817, 9,20 s
  de ejecución total. El control aislado logró .964/.992 en 6,15 s.
- **300 s**, Basic Pitch directo: .611/.818 en 8,99 s; control .965/.991
  en 9,40 s. Los tiempos se tomaron en ejecuciones diferentes y no
  permiten inferir que 300 s es más rápido que 180 s.
- Una primera ejecución de Demucs de 180 s junto con otros trabajos
  terminó con código 137 (SIGKILL; no se diagnosticó la causa).
  Esto no cuenta como error de un proveedor remoto.
