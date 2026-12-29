# Generalización de la detección en grabaciones reales (29/12/2026)

Se evaluaron varias estrategias con audio y tablaturas locales autorizados.
Las políticas se congelaron usando artistas de desarrollo separados y, para
la última capa, los grupos de validación anteriores. Se mantuvo la métrica
histórica de ataques para comparar resultados. No se incluyeron archivos de
música, notas, identificadores privados ni pesos en Git.

## Modelos específicos de grabaciones reales

Siete grabaciones de cinco artistas de desarrollo se emplearon en validación
cruzada, dejando fuera un artista completo por iteración. El conjunto
diagnóstico final contiene tres grabaciones de dos artistas diferentes.

| Estrategia | F1 inicial ±50 ms | F1 nuevo ±50 ms | F1 inicial ±25 ms | F1 nuevo ±25 ms |
| --- | ---: | ---: | ---: | ---: |
| Verificación conservadora | 62,195 | 62,510 | — | — |
| Corrección temporal | 62,195 | 61,927 | 43,337 | 47,545 |
| Intercambio de alturas candidatas | 62,195 | 62,195 | — | — |
| Reponderación de etiquetas y replay exacto | 62,195 | 61,788 | — | — |

La verificación conservadora con probabilidades independientes de mezcla y
pista aislada mejoró el promedio 1,61 puntos en validación cruzada, pero solo
0,315 en diagnóstico y perdió 1,50 puntos en una grabación. La corrección
temporal mejora a una tolerancia más estricta, no el F1 habitual. El modelo
de intercambio se abstuvo en las tres grabaciones. El candidato elegido en
la comparación de etiquetas parciales no utilizó la reponderación de
negativos ambiguos, pues no ganó en desarrollo.

Un par adicional de otra banda, ya usado en diagnósticos de versiones
anteriores pero excluido del ajuste actual, se evaluó con el mismo
alineamiento de referencia (calibrado solo en alturas pares):

| Política | F1 ±50 ms | F1 en alturas impares |
| --- | ---: | ---: |
| Estable | 32,322 | 32,952 |
| Metal v1 | 32,594 | 33,197 |
| Conservadora | 33,814 | 34,392 |
| Corrección temporal | 32,594 | 33,197 |
| Replay exacto + real | 37,055 | 37,376 |

El último resultado es prometedor en ese par, pero no generaliza al conjunto
diagnóstico de tres grabaciones. No se selecciona una política para un
título concreto ni se promocionan esos candidatos a producción.

## Ajuste de la última capa neuronal

Se entrenó una copia del último bloque de refinamiento de Dettato
(552.000 parámetros) y su cabeza, dejando congeladas todas las capas previas.
180 ventanas con activaciones contiguas de tiempo y altura (150 de
entrenamiento, 30 de validación), con muestras exactas controladas y regiones
comparables de audio real. La pérdida de validación bajó de 0,47238 a
0,35618 en cinco épocas. Esa reducción de pérdida no se tradujo en mejoras
de F1: ninguna política cumplió los mínimos de validación de todos los
dominios. Los resultados diagnósticos de una política de referencia fueron:

| Condición | Base | Última capa | Fusión conservadora |
| --- | ---: | ---: | ---: |
| Limpia | 78,884 | 77,376 | 78,953 |
| Estrés moderado | 64,218 | 51,503 | 64,218 |
| Estrés fuerte | 52,421 | 48,377 | 52,421 |
| Real | 62,220 | 61,863 | 62,291 |

La fusión congelada conserva el perfil conjunto y da un incremento
prácticamente marginal. No justifica una doble inferencia en producción.

Los scripts `multitrack_real_conservative.py`, `multitrack_real_onset.py`,
`multitrack_real_pitch_exchange.py`, `multitrack_real_partial.py`,
`multitrack_final_refine.py`, `multitrack_final_refine_fusion.py` y los dos
scripts de diagnóstico adicional se ejecutan sin red en el entorno local
con los directorios de trabajo anteriores. Los artefactos quedan en .lab,
fuera del repositorio. La prioridad siguiente es conseguir mayor diversidad
de interpretaciones reales con referencias completas de todas las guitarras,
no continuar ajustando las mismas canciones reservadas.

## Revisión de diferencias en el editor

El botón «Comparar con la detección original» muestra las notas añadidas,
omitidas y desplazadas de 15 a 50 ms, sin guardar ni modificar la tablatura.
La coincidencia es uno a uno por altura e inicio (±50 ms), no por cuerda y
traste; el mismo sonido con distinta digitación no se marca como error.
Se puede filtrar la lista y saltar al audio con un pequeño margen previo,
incluidas las notas omitidas. El informe se invalida al editar el borrador
o cambiar la revisión de servidor. Es una ayuda para revisar discrepancias,
no una medida de verdad acústica: la afinación y otras ediciones también
pueden producir diferencias. Las correcciones siguen siendo únicamente
referencias locales y no se usan automáticamente para entrenar.
