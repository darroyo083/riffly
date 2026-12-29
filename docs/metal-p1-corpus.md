# Corpus eléctrico P1 de técnicas aisladas

## Material eléctrico adicional localizado

El archivo **local** preexistente `.lab/techniques/P1.zip` incluye cinco
técnicas y sus MIDI de Guitar-TECHS. Se utilizaron solo dos técnicas de
notas aisladas: Palm Mute y Vibrato. Las restantes se excluyen por posibles
ambigüedades de altura durante armónicos y bends. Se comprobó que la
subida de energía del ataque estaba dentro de ±50 ms de la marca MIDI;
además se rechazaron solapamientos, bordes y segmentos sin suficiente
señal. Esto no sustituye una anotación manual de inicio a nivel de muestra.

| Técnica | Notas anotadas en origen | Plucks aceptados |
| --- | ---: | ---: |
| Palm Mute | 148 | 128 |
| Vibrato | 141 | 100 |
| Total | 289 | 228 |

| Vista de entrenamiento | Casos | Ataques de referencia | Duración |
| --- | ---: | ---: | ---: |
| Ejercicios de notas aisladas | 36 | 2.622 | 6 min |
| Repeticiones rápidas y acordes básicos saturados | 24 | 6.044 | 4 min |
| Recortes contiguos originales, sin reordenar | 12 | 36 | 2,4 min |
| Mezclas con acompañamiento y aislamiento BS-RoFormer real | 12 | 840 | 2 min |
| Total | 84 | 9.542 | 14,4 min |

No son 9.542 interpretaciones originales ni 84 bandas reales. Los controles
utilizan notas aisladas del mismo intérprete; las últimas 12 vistas reutilizan
parte de las mezclas precedentes. Los recortes contiguos son tomas reales.
El conjunto completo se usa solo para entrenamiento. Sus fuentes originales
no se modifican. Las alturas de eventos remontados se compararon con las
notas MIDI originales por índice y técnica; los límites temporales y las
sumas PCM de las mezclas se comprobaron. La duración de cada nota se limita
si la muestra termina antes; las notas cortadas no son offsets exactos.

El conjunto denso es material de estrés útil: el perfil estable obtiene
70,35 % F1, Metal estándar 69,40 % y Metal robusto 62,15 % **en estas vistas de
entrenamiento**, con un oráculo del 86,62 %. No son métricas de generalización.
Las vistas simples tienen F1 estable 96,77 %, por lo que añadir solo
muestras fáciles no sería suficiente.

### Partición y créditos

P1 ya tiene grabaciones de acordes en el conjunto diagnóstico anterior.
Para evitar una fuga por intérprete, no se incorporan esos archivos de
acordes al entrenamiento y se excluye cualquier mezcla diagnóstica que
contenga grupos `p1_*` o `guitar-techs-p1*` del protocolo con P1. No se abre
el diagnóstico para calibrar parámetros. El resto de los grupos de origen
y artistas conserva su partición previa.

Fuente del material ya presente en el proyecto: Pedroza, Abreu, Corey y
Roman, [Guitar-TECHS (ICASSP 2025)](https://arxiv.org/abs/2501.03720),
[descripción y licencia CC BY 4.0](https://guitar-techs.github.io/).
El artículo señala una mejora de 8,1 puntos en la métrica de desambiguación
de cuerda/traste sobre EGSet12, pero no una mejora comparable en el F1
de alturas de GuitarSet. No extrapolamos ese resultado a Riffly. No se han
descargado nuevos audios ni scores externos ni se publican grabaciones,
referencias, pesos o archivos de caché.

## Reproducción

El script `p1_technique_pairs.py` trabaja sobre la copia local del ZIP con
`--archive` y `--out`. `--dense` genera el estrés, `--raw` los fragmentos
contiguos, `--backed` junto con `--expanded` crea las mezclas con fondos
exclusivamente de entrenamiento, `--isolate` ejecuta BS-RoFormer y
`--capture` usa Dettato y las dos cabezas congeladas. `--audit` verifica
identidad del archivo, partición y PCM. El último paso de captura se ejecuta
con la caché local de Dettato en solo lectura, `HF_HUB_OFFLINE=1` y el
contenedor sin acceso de red. Los artefactos permanecen en `.lab`.

El ranker admite varios argumentos `--technique-root`, cada uno apuntando
a uno de estos corpus locales completos. Los casos con ese intérprete se
omiten de las particiones de evaluación antes de abrir sus cachés.
