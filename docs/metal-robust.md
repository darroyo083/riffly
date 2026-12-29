# Perfil Metal robusto (experimental)

El nuevo adaptador es opcional; no sustituye Metal v1 ni el perfil estable.
Se selecciona desde la variante de Metal para archivos de audio locales y
conserva la detección original de Dettato. Puede añadir y omitir ataques. No
se permite usarlo con importaciones de vídeo.

## Evaluación

A partir de 64 mezclas controladas de dos registros eléctricos anotados se
crearon 128 variantes con atenuaciones espectrales, fluctuaciones de nivel y
señales de interferencia procedurales. Las fuentes de prueba no aparecen en
el entrenamiento. La selección de pesos y umbrales considera solo las
particiones de validación real y controlada.

| Modelo | F1 macro (32 mezclas de estrés) | Precisión micro | Recall micro |
| --- | ---: | ---: | ---: |
| Estable | 49,59 % | 42,81 % | 66,97 % |
| Metal v1 | 51,35 % | 45,03 % | 67,67 % |
| Metal robusto | 58,32 % | 53,46 % | 69,54 % |

Son mezclas de prueba con degradaciones simuladas. El nuevo adaptador no
ha mejorado consistentemente las grabaciones comerciales de diagnóstico;
por ello no se activa de forma automática. Una nueva adaptación de dominio
real con etiquetas parciales y consenso de audio también permaneció cerca
del perfil anterior y no se promueve.

## Instalación local

Cada variante de Metal usa pesos y un descriptor JSON separados, verificados
por SHA-256. `metal-adapter-robust.pt` y `metal-adapter-robust.json` requieren
un modelo entrenado localmente; no se distribuyen en el repositorio. La
variante no aparece sin un paquete válido. Los scripts reproducibles de
entrenamiento están en `benchmarks/metal_training/multitrack_stress_teacher.py`
y `multitrack_real_consistency.py`. Las grabaciones y las anotaciones se
conservan únicamente en los directorios locales ignorados por Git.

CLI: seleccionar `--profile metal-robust` con un archivo local. La
transcripción normal y el adaptador Metal estándar conservan su comportamiento.
