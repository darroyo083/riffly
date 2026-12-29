# Experimentos de precisión: consenso y ataques individuales

29 de diciembre de 2026. Solo audio y referencias locales autorizados. No se
incluyen grabaciones, tablaturas, pesos, identificadores ni rutas privadas.

## Consenso espacial

La prueba considera mezclas controladas de dos guitarras y variantes con
interferencia común a ambos canales. La señal media de estrés es exactamente
la de la evaluación anterior y la diferencia estéreo procede de la mezcla
original, atenuada. Por tanto no representa una nueva colección independiente
de bandas comerciales. Se estima la dirección usando únicamente el audio de
entrada. La política seleccionada por validación se congela antes de evaluar
16 mezclas de fuente reservada en cada condición. Se aceptaron 23/48
separaciones.

| Condición | Estable | Perfil conjunto existente | Fusión espacial |
| --- | ---: | ---: | ---: |
| Limpia | 77,560 | 78,884 | 77,400 |
| Estrés moderado | 50,958 | 64,218 | 64,158 |
| Estrés fuerte | 48,226 | 52,421 | 52,282 |

La discrepancia entre validación y prueba confirma que no debe sustituirse
la detección conjunta por la unión de pistas separadas. Sin cambios en
producción.

## Recuperación de reataques rápidos

Se permite recuperar ataques de la misma altura a menos de 85 ms únicamente
si sus picos acústicos son distintos y aparece un valle entre ellos.
La política escogida usando solo validación añadió siete candidatos en las
48 mezclas de prueba y no recuperó coincidencias adicionales. F1 limpio
78,884 a 78,521; moderado 64,218 a 64,194; fuerte 52,421 a 52,409.
No se activa.

## Contexto técnico

La investigación reciente coincide en que el timbre, los efectos y las
condiciones de grabación complican la generalización. Dos líneas relevantes
son la diversidad de timbres ([Pedroza et al., DAFx 2024](https://robust-guitar-tabs.github.io/))
y el entrenamiento multifuente y la asignación de digitación condicionada por
audio ([Gupta et al., TART, ISMIR 2026](https://arxiv.org/abs/2609.11904)).
Los resultados en sus bancos de prueba no son directamente comparables con
mezclas metal comerciales. El enfoque local conserva los grupos de origen
separados y exige pruebas con las referencias autorizadas antes de activar
cualquier modificación.

Las pruebas históricas de estos experimentos emplean el emparejamiento voraz
anterior para asegurar comparabilidad. El nuevo comparador CLI/MCP reporta
tanto el emparejamiento óptimo como el F1 legado, sin cambiar la transcripción.
