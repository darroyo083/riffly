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

## Primer entrenamiento y evaluación

Se capturaron 172 entradas de entrenamiento nuevas (160 filtraciones
simuladas y 12 pistas aisladas reales), con 34.349 candidatos y 14.402
coincidencias de candidato con la referencia. Con replay de los datos
anteriores, el entrenamiento y la validación utilizaron 97.492 y 27.702
candidatos respectivamente. Se reservó además un segundo artista de desarrollo
para validar las grabaciones comerciales; no se entrenó con los artistas de
prueba. La mejor política de validación fue todavía inferior a los perfiles
existentes, por lo que este candidato no se publicó.

| Grupo de prueba, F1 macro (%) | Estable | Metal estándar | Metal robusto | Verificador previo | Verificador ampliado |
| --- | ---: | ---: | ---: | ---: | ---: |
| Mezcla con filtración ligera | 81,54 | 82,84 | 84,39 | 84,00 | 83,62 |
| Filtración moderada | 70,36 | 73,39 | 77,61 | 84,08 | 82,67 |
| Filtración fuerte | 54,10 | 56,54 | 57,94 | 72,15 | 66,33 |
| Salida del aislador real | 73,40 | 73,41 | 73,76 | 71,64 | 71,91 |
| Grabaciones comerciales de diagnóstico | 61,85 | 62,20 | 61,82 | 60,65 | 60,80 |

Un corpus más grande no garantiza mejor generalización si su diversidad de
instrumentos no coincide con la de destino. La documentación identifica las
acústicas procesadas explícitamente. Se mantiene la versión anterior hasta
obtener una mejora consistente en la validación y en una prueba reservada.

## Electricidad real, supervisión débil y decisión final

Se añadieron 20 recortes de 12 segundos de dos pistas eléctricas físicamente
separadas de una misma sesión local de entrenamiento, con acompañamiento
alineado. No poseen MIDI de referencia; se excluyeron las tomas de duración
recortada cuya alineación no podía verificarse. Las cabezas congeladas
coincidieron en 1.560 candidatos positivos y 222 negativos suficientemente
fiables; los otros candidatos se ignoraron. Son etiquetas débiles, no 1.782
notas verificadas. Se limitó su peso a 8–15 % del objetivo de entrenamiento.
La otra variante priorizó pares eléctricos sobre acústicos procesados con
pesos fijados 3:1:0,35.

| Grupo de prueba, F1 macro (%) | Verificador previo | Ampliado | Énfasis eléctrico | Supervisión débil (diagnóstico) |
| --- | ---: | ---: | ---: | ---: |
| Filtración ligera | 84,00 | 83,62 | 83,68 | 83,70 |
| Filtración moderada | 84,08 | 82,67 | 83,38 | 82,89 |
| Filtración fuerte | 72,15 | 66,33 | 68,84 | 64,42 |
| Aislador real | 71,64 | 71,91 | 71,55 | 72,27 |
| Grabaciones comerciales | 60,65 | 60,80 | 61,48 | 60,72 |
| Diagnóstico adicional | 34,73 | 34,23 | 34,83 | 33,75 |

En la categoría de dos guitarras eléctricas con salida del aislador real,
Metal robusto conserva 61,18 % frente a 56,88 % del énfasis eléctrico y
57,40 % del verificador previo. Los resultados son diagnósticos de un
conjunto pequeño, y las nuevas políticas tampoco mejoran la validación
global. La supervisión débil no cumplió el criterio de validación.
No se instalan ni sustituyen estos modelos en el perfil activo.

La mejora a preservar es el corpus auditado y la capacidad de incorporar
nuevos pares reales completos. La limitación relevante sigue siendo que
las 98 fuentes de entrenamiento incluyen solo diez grabaciones eléctricas
originales; el resto son interpretaciones acústicas procesadas. Las dos pistas
eléctricas adicionales proceden de una sola sesión sin referencia manual.
Para ampliar la diversidad real hacen falta nuevos intérpretes/tomas
eléctricos con anotaciones independientes de todas las guitarras, no más
variantes de las mismas grabaciones.

La supervisión débil utiliza `multitrack_weak_real_stems.py`,
`multitrack_weak_real_capture.py` y `multitrack_weak_real_train.py`.
La ponderación eléctrica utiliza `multitrack_electric_focus.py`.
Todos se ejecutan solamente con archivos locales autorizados y mantienen
sus artefactos generados fuera de Git.
