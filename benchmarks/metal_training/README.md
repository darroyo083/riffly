# Entrenamiento experimental en metal (no productivo)

Estos scripts reproducen el detector compacto de ataques/actividad y una cabeza residual de Dettato. Los modelos y archivos de audio, manifiestos, referencias y predicciones permanecen en `.lab/metal-detector`, fuera de Git. No hay descargas externas ni dependencia de servicios remotos. Se necesita un conjunto local autorizado de grabaciones y anotaciones exactas, y el modelo Dettato ya instalado si se usa `transfer.py`.

## Reproducir en el entorno CUDA existente de Riffly

Desde el repositorio en Windows (ajusta las rutas si cambias de plataforma):

```powershell
New-Item -ItemType Directory -Force .lab/metal-detector | Out-Null
Copy-Item benchmarks/metal_training/*.py .lab/metal-detector/
.venv/Scripts/python.exe .lab/metal-detector/manifest.py
$work=(Resolve-Path .lab/metal-detector).Path
$data=(Resolve-Path .lab).Path

docker run --rm --network none --gpus all --cpus 4 --memory 6g `
  --mount "type=bind,source=$data,target=/data,readonly" `
  --mount "type=bind,source=$work,target=/work" `
  --entrypoint python riffly-validation-riffly /work/pitchnet.py --epochs 10
```

Continuación de entrenamiento: el mismo comando con `--epochs 20 --continue-training`; se preserva el mejor checkpoint por validación. Los datos se precargan en RAM (1,82 GiB en el conjunto usado) para evitar lecturas aleatorias lentas en Windows. `--resume-eval` solo decodifica el modelo congelado. Los resultados incluyen histórico, checkpoint `state_dict` sin objetos serializados y umbrales de validación.

Para el ajuste residual, ejecuta `transfer.py` en el mismo contenedor, añadiendo el volumen existente de modelos **solo lectura** y modo offline:

```powershell
docker run --rm --network none --gpus all --cpus 4 --memory 6g `
  --mount "type=bind,source=$data,target=/data,readonly" `
  --mount "type=bind,source=$work,target=/work" `
  --mount "type=volume,source=riffly-validation_riffly-data,target=/cache,readonly" `
  -e HF_HOME=/cache/dettato-cache -e HF_HUB_OFFLINE=1 `
  --entrypoint python riffly-validation-riffly /work/transfer.py
```

`transfer.py --metal-only` infiere sobre pistas de evaluación local previamente autorizadas, nunca entrena con ellas. Para PitchNet, `infer_metal.py` hace lo mismo. Los archivos `*.stem.wav` de evaluación se proporcionan explícitamente en `.lab/multi-metal`.

Evaluación comparativa: desde el repositorio, `python .lab/metal-detector/ensemble_eval.py` (usa solamente validación para congelar el consenso), `--prefix transfer-` para el adaptador y `agreement.py` para comprobar acuerdo entre ambos. No seleccionar un modelo o umbral en las grabaciones de prueba. Los resultados experimentales se mantienen en el directorio local de trabajo.

No se instala ni se activa ningún candidato en el backend estable por defecto. Los conjuntos deben mantener grabaciones de entrenamiento, validación y prueba disjuntas; comprueba identidades y hashes antes de entrenar. La inferencia se ejecuta en contenedores temporales con red deshabilitada. No ejecutes entrenamientos GPU mientras Riffly esté transcribiendo otros trabajos.

## Corpus controlado de dos guitarras

`multitrack_pairs.py` toma exclusivamente el manifiesto local autorizado,
conserva sus grupos de fuente disjuntos y crea ejemplos estéreo con guitarra 1,
guitarra 2, mezcla PCM exacta y referencia MIDI/JSON. Las interpretaciones
son reales, pero las mezclas son controladas; no son nuevas grabaciones de
una banda tocando simultáneamente. No se descargan grabaciones externas.

Ejecutar en el contenedor existente con `/work` y `/data` montados como en los
comandos de arriba. `multitrack_teacher.py` usa las pistas separadas como
supervisión auxiliar; el estudiante solo recibe la mezcla. Los pesos nunca
se activan automáticamente. `multitrack_spatial.py` y
`multitrack_spatial_notes.py` evalúan la separación opcional y la precisión
final. `multitrack_dual_domain.py` calibra con validación controlada y real.

Para contrastar grabaciones reales hay que aportar un manifiesto local
`expanded/real-manifest-calibrated.json` con un objeto por grabación: `split`,
`artist` y `regions` (cada región contiene `start`, `end` y `reference`).
Los eventos, pistas y referencias se conservan en el directorio ignorado
por Git. No se incluyen los manifiestos concretos, identificadores de trabajo,
archivos musicales ni checkpoints de la evaluación privada.

Resultado de la prueba controlada con 16 mezclas de fuentes reservadas:
F1 de notas 77,56 % (estable), 78,88 % (Metal v1), 80,70 % (profesor calibrado).
El adaptador no mostró una mejora consistente en las grabaciones reales,
por lo que permanece experimental. La separación opcional de dos posiciones
pasó de 9 a 12 casos aceptados, sin aceptar cuatro mezclas centradas.

## Robustez ante artefactos de aislamiento

`multitrack_stress_teacher.py` genera dos degradaciones por mezcla existente,
sin cambiar la referencia de guitarra. `multitrack_real_consistency.py`
usa un manifiesto local privado de fuentes de entrenamiento y detecciones
preexistentes con etiquetas parciales; no contiene identificadores concretos.
Consulta [resultados y límites del perfil robusto](../../docs/metal-robust.md).

## Investigación contextual y nuevos ejemplos eléctricos

Consulta [corpus P1 y auditoría](../../docs/metal-p1-corpus.md) y
[selección contextual de ataques](../../docs/metal-contextual-ranker.md).
Los datos de entrenamiento se conservan fuera de Git; las pruebas excluyen
el mismo intérprete antes de cargar las referencias diagnósticas.
