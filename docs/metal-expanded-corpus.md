# Corpus ampliado de dos guitarras (v2)

El corpus se crea exclusivamente con material anotado ya presente en el
proyecto local. No descarga canciones, ni completa partituras ausentes.
La asignación del manifiesto anterior se conserva: ninguna fuente de prueba
se incorpora al entrenamiento. Se seleccionan también los fragmentos
originales más largos de grupos de desarrollo ya asignados.

## Contenido verificado

| Partición | Mezclas | Grabaciones fuente distintas | Ataques de guitarra | Duración |
| --- | ---: | ---: | ---: | ---: |
| Entrenamiento | 160 | 98 | 15.207 | 31,68 min |
| Validación | 24 | 18 | 3.843 | 4,80 min |
| Prueba | 40 | 46 | 2.675 | 7,93 min |
| Total | 224 | 162 | 21.725 | 44,40 min |

El corpus anterior de dos guitarras utilizaba 10 grabaciones eléctricas de
entrenamiento. El nuevo corpus conserva las 10 y añade 88 interpretaciones
acústicas reales procesadas con efectos de saturación, ecualización y
reflexiones cortas. No son 98 grabaciones eléctricas originales ni 224 bandas
tocando simultáneamente. El entrenamiento incluye 48 mezclas de dos eléctricas,
80 de eléctrica y acústica procesada, y 32 de acústicas procesadas.
Las transposiciones se realizan con remuestreo racional y se actualizan
exactamente las alturas y tiempos de los eventos ya anotados.

Cada carpeta conserva los dos WAV objetivo, target sumado, acompañamiento
local separado, mezcla completa, objetivo y filtración simulados, JSON de
referencia y MIDI alineado. El acompañamiento real de entrenamiento y prueba
proviene de dos grupos locales distintos; validación usa ruido procedimental.
La posible filtración incidental de guitarra en micrófonos de acompañamiento
no está anotada: las etiquetas describen los dos objetivos suministrados.

La auditoría verifica 162 hashes únicos de fuentes entre particiones y ninguna
intersección por grupo ni por bytes. Verifica la igualdad de las sumas PCM
y los 21.725 ataques MIDI, incluyendo inicio y final con precisión de un tick.
Las notas solapadas de la misma altura se guardan en voces MIDI separadas.
La asignación es por grabación: los intérpretes de una colección pueden
repetirse entre piezas, por lo que las grabaciones comerciales de artistas
reservados siguen siendo una prueba complementaria.

## Aislamiento real

Subconjunto estratificado fijado antes de comparar resultados: 12 mezclas
de entrenamiento, 6 de validación y 10 de prueba. BS-RoFormer de producción
se ejecuta localmente sin red, sin crear trabajos en la biblioteca de usuario.

| Mediana SI-SDR (dB) | Mezcla completa | Filtración simulada | Aislador real |
| --- | ---: | ---: | ---: |
| Entrenamiento | 2,31 | 16,96 | 19,46 |
| Validación | 4,94 | 16,32 | 19,94 |
| Prueba | 3,37 | 18,45 | 17,31 |

La simulación aproxima un nivel de contaminación similar, pero no sustituye
la prueba real del separador. Las etiquetas son ataques de guitarra, no
resultados de la IA.

## Reproducción local

Scripts en `benchmarks/metal_training/`; ejecutar en el mismo contenedor
offline utilizado para los entrenamientos anteriores, con `PYTHONPATH=/app`
y los directorios locales /data (solo lectura) y /work:

1. `multitrack_expanded_pairs.py` genera el corpus y las referencias.
2. `multitrack_expanded_isolation.py` procesa las mezclas preseleccionadas.
3. `multitrack_expanded_quality.py` mide las pistas aisladas.
4. `multitrack_expanded_validate.py --root .lab/metal-detector/expanded-pairs-v2 --source-root .lab`
   realiza la auditoría en Windows o Linux.
5. `multitrack_expanded_train.py` entrena el verificador con replay anterior,
   fija política usando solo validación y evalúa las fuentes reservadas.

No se versionan audios, notas, manifiestos concretos ni checkpoints entrenados.

## Incorporar nuevas grabaciones genuinas

Para ampliar el corpus eléctrico con otros intérpretes es necesario aportar
fuentes locales autorizadas y referencias alineadas de las dos guitarras.
El importador `multitrack_import_bundle.py` admite una carpeta con:

- `guitar1.wav` y `guitar2.wav`: stems aislados con origen temporal común
  y la misma duración.
- `guitar1.mid` y `guitar2.mid`: las notas exactas y alineadas con cada WAV.
  Exportar de la sesión DAW o de la partitura proporcionada, verificando el tempo.
- `backing.wav` opcional: acompañamiento sin las dos guitarras objetivo.

Ejemplo:

```powershell
.venv/Scripts/python.exe benchmarks/metal_training/multitrack_import_bundle.py "C:\ruta\mi-par" --group "interprete-sesion-01" --split test
```

Por defecto se reserva para prueba. El identificador de grupo debe ser el mismo
para todas las tomas de una misma fuente. El importador copia las referencias
originales sin generar notas, verifica duración, rechaza duplicados por hash
y grupos que intenten cruzar particiones, y guarda el paquete listo para
incorporarlo a un siguiente entrenamiento explícito. No modifica los WAV/MIDI
originales. La alineación y cobertura musical de los MIDI siguen dependiendo
del material proporcionado, no se certifican por inferencia.
