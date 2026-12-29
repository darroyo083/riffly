# Selección contextual de ataques y corpus eléctrico P1

## Objetivo

La prioridad es reducir falsas notas sin perder ataques rápidos. El F1 se
calcula mediante correspondencia uno a uno por altura e inicio (±50 ms),
con cardinalidad máxima; no se confunde F1 de nota con digitación. Los
experimentos anteriores con emparejamiento codicioso quedan reproducibles.

La búsqueda emplea únicamente candidatos acústicos ya detectados por Riffly.
No se usan canción, artista, escala de referencia ni condición de mezcla
como características de inferencia. Las referencias sirven para entrenar y
medir, nunca para insertar notas durante inferencia.

### Diagnóstico del cuello de botella

El límite ideal de selección (oráculo) cuenta cuántas notas anotadas pueden
emparejarse con algún candidato existente, suponiendo que fuese posible
conservar solo los candidatos correctos. No es el rendimiento de un modelo.

| Validación de desarrollo | Mejor perfil existente | Límite ideal de candidatos |
| --- | ---: | ---: |
| Mezcla limpia | 85,35 % | 94,91 % |
| Aislador real | 76,43 % | 91,64 % |
| Contaminación moderada | 79,32 % | 92,10 % |
| Contaminación fuerte | 74,34 % | 89,83 % |
| Artista real reservado A | 71,27 % | 87,73 % |
| Artista real reservado B | 72,48 % | 93,65 % |

Hay margen para mejorar la selección; también hay ataques que no llegan
al conjunto de candidatos. El oráculo usa las referencias y no es una
política utilizable. Las referencias de grabaciones reales siguen teniendo
limitaciones de cobertura.

### Selector contextual

`contextual_event_ranker.py` transforma las 187 características acústicas
existentes en 319 entradas: contraste local con ataques del mismo pitch,
armónicos y otras alturas, fuerza relativa a la distribución de la toma,
densidad de eventos y distancias temporales. Las etiquetas se calculan de
nuevo con el emparejamiento óptimo para no penalizar parejas rápidas que
el método greedy podía perder.

Se comparan selección conservadora (Metal estándar o Metal robusto),
programación dinámica de intervalos incompatibles y selección de
perfil por F1 esperado según las probabilidades, incluso por ventanas de
8 s. Las posiciones absolutas y los metadatos de contenido no son entradas.
Se limita el peso de muestras repetidas del mismo origen. Las políticas se
eligen por validación, exigiendo al menos 1 punto porcentual de mejora
ponderada, ninguna degradación superior a 1,5 puntos por categoría y
retención de al menos 97 % de verdaderos positivos, sin deterioro por
artista real de validación. Solo si se supera esa barrera se abre el
conjunto diagnóstico reaprovechado. No sustituye una prueba prospectiva
con grabaciones de artistas nuevos.

El primer intento (sin P1 ni anclaje robusto) entrenó con 81.232 candidatos y
validó con 18.400. La mejor política admisible perdió 0,716 puntos ponderados
respecto al mejor perfil existente por categoría. No se abrió la prueba.

Los nuevos datos y el protocolo de procedencia se describen en [corpus eléctrico P1](metal-p1-corpus.md).
## Resultado de la comparación contextual ampliada

El entrenamiento ampliado puede utilizar 91.517 candidatos, incluidos
10.285 candidatos de las nuevas vistas P1. La validación permanece en
18.400 candidatos, dos artistas reales y 30 vistas controladas independientes.
Las variantes con P1 limitan su peso al 12 % del objetivo. Se comparó además
regresión logística regularizada, para comprobar si un modelo sencillo
generaliza mejor que los árboles.

| Modelo y ajuste | Variación ponderada sobre el mejor perfil por categoría |
| --- | ---: |
| Árboles, anclaje robusto, sin P1 | -0,030 puntos |
| Árboles, anclaje robusto, con P1 | -0,062 puntos |
| Lineal, anclaje robusto, sin P1 | +0,117 puntos |
| Lineal, anclaje robusto, con P1 | -0,051 puntos |

El modelo lineal sin P1 mejoró los casos de salida del aislador real de
76,43 % a 77,76 % y las mezclas moderadas de 79,32 % a 80,64 %, pero bajó el
F1 de los dos artistas reales de validación (71,27 → 70,38 y 72,48 → 71,38).
Los árboles con P1 redujeron parcialmente la degradación real, pero no la
eliminaron. Ningún modelo satisface el criterio exigente: la diferencia
positiva más pequeña no es suficiente y no justifica sustituir un perfil
activo. No se abrió la partición de prueba ni se exportó un peso candidato.

La conclusión útil es que los controles con notas aisladas de otro
intérprete sí permiten estudiar intermodulación y ataques rápidos, pero
no sustituyen grabaciones de guitarra eléctrica a tempo real con todas las
pistas anotadas. Se conserva el corpus para futuras adaptaciones de la
cabeza de detección y se mantienen los perfiles activos sin cambios.

## Ajuste neuronal directo de la cabeza residual

`p1_residual_head.py` entrena una copia del perfil robusto, sin sustituir sus
pesos. Las nuevas activaciones proceden de 24 ejercicios densos, seis
mezclas realmente aisladas y seis fragmentos originales P1. Se suavizan
solo las etiquetas temporales vecinas del MIDI debido a la latencia del
pickup. El ajuste incluye 95.250 celdas nuevas, 136.000 de replay de
entrenamiento anterior y 25.600 de validación anterior, sin artistas
reservados en replay. El selectivo replay y una penalización de distilación
limitan el olvido del modelo robusto congelado.

La pérdida de validación anterior fue 0,34761; el mejor punto del ajuste
fue 0,34696 (época 1 de 6). Se midió luego la candidata en las mismas 32
vistas de validación nuevas (dos grabaciones reales y 30 controles). La
mejor política fue prácticamente una identidad del perfil robusto en los
controles: avance ponderado de **-0,191 puntos** contra el mejor perfil
existente por categoría. Los artistas reales perdieron 0,192 y 0,656
puntos. No se abrió la prueba, no se instaló ningún checkpoint en Riffly.

El archivo privado `candidate.pt` queda guardado solo como experimento.
`check_p1_residual_head.py` verifica etiquetas suaves y selección de ataques
con dos fixtures sintéticos en el contenedor Linux. En conjunto, el nuevo
corpus, el modelo contextual de árboles y el lineal, y el ajuste directo
aportan un diagnóstico más completo, no un salto de F1 demostrado. La
siguiente evidencia necesaria son nuevas grabaciones eléctricas de más
intérpretes, con notas y ambas guitarras anotadas; los archivos de P2
existentes en el proyecto incluyen audio pero no se localizaron MIDI de
referencia asociados.
