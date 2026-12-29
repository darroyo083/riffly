# Verificador de ataques Metal (experimental)

Perfil adicional para archivos locales. Contrasta cada ataque detectado por
Dettato con dos cabezas congeladas, 187 características de contexto temporal,
contraste armónico y energía espectral. Un modelo de árboles aprendido
decide si conservar o añadir el candidato; no usa una tablatura de referencia
durante la inferencia. El modo estable y los adaptadores anteriores permanecen
intactos. Se puede recuperar la detección original.

Entrenamiento: 120 variantes controladas de 40 mezclas (20.973 candidatos;
los mismos ataques aparecen bajo diferentes degradaciones) y seis grabaciones
locales anotadas. Validación con otros grupos de fuente y un artista reservado.
Se congelaron el modelo, la ponderación de datos reales (35 %) y los umbrales
(0,15 y 0,35) antes de evaluar las fuentes de prueba. Se verificó de nuevo la
política congelada usando siempre el adaptador estándar como punto de partida,
sin ninguna etiqueta de dificultad durante la inferencia.

| Prueba, F1 macro (%) | Estable | Metal estándar | Metal robusto | Verificador |
| --- | ---: | ---: | ---: | ---: |
| 16 mezclas limpias | 77,56 | 78,88 | 80,80 | 79,02 |
| 16 mezclas, estrés moderado | 50,96 | 53,68 | 64,22 | 76,00 |
| 16 mezclas, estrés fuerte | 48,23 | 49,03 | 52,42 | 74,26 |
| 3 grabaciones comerciales de diagnóstico | 61,85 | 62,20 | 61,82 | 60,65 |

El salto de 21,84 puntos frente al robusto en estrés fuerte es real en este
banco controlado. Las variantes comparten las fuentes musicales subyacentes;
no son 48 interpretaciones de bandas independientes. En música comercial
la referencia puede tener cobertura parcial y el verificador no demuestra
mejor generalización. Por eso se mantiene opcional, con advertencia explícita.
No se modifica el modelo predeterminado ni se reemplazan trabajos anteriores.

Los scripts locales reproducibles son `multitrack_event_verifier.py` y
`multitrack_event_fixed.py` en `benchmarks/metal_training/`. Utilizan el mismo
contenedor offline y directorios de trabajo de los otros experimentos (incluye
`-e PYTHONPATH=/app`). Los materiales y resultados detallados se mantienen
fuera de Git. El paquete local verifica el SHA-256 de los árboles JSON y de
ambas cabezas neuronales; no carga objetos ejecutables serializados.

En la interfaz: activa **Metal adaptado**, elige **Verificador de ataques**.
En CLI, `--profile metal-verified`. Solo para audio local facilitado; no para
importación de vídeo. El perfil aparece únicamente si el paquete es válido.
