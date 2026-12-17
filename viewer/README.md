# Visor privado de tablaturas

El VPS sirve una copia estática en https://viewer.example.org con HTTPS y autenticación básica. Solo necesita Nginx y el proxy de la máquina. No utiliza túneles, credenciales del portátil, inferencia ni rutas de escritura. Cada navegador autorizado recibe las notas de toda la biblioteca. Usa una ventana privada en equipos compartidos y ciérrala al terminar para descartar la autenticación.

Sustituye el dominio de ejemplo en compose.yaml y nginx.conf, y ajusta la ruta de despliegue en refresh.ps1. Para probar con --live define VIEWER_URL (HTTPS), VIEWER_USER y VIEWER_PASSWORD_FILE fuera del repositorio.

## Actualizar las canciones

Con Riffly abierto en el puerto local 8087, ejecuta desde la raíz en PowerShell:

~~~powershell
./viewer/refresh.ps1 -Server viewer-server
~~~

El script sustituye la instantánea del VPS por las transcripciones guardadas de al menos 60 segundos. Incluye las versiones anteriores y omite los fragmentos cortos. Solo copia títulos, duración, instrumento, tempo, afinación y datos de las notas y pistas. El portátil inicia la subida por SSH. Las modificaciones o eliminaciones locales se reflejan al volver a ejecutarlo.

## Actualizar el visor

Con las dependencias de frontend instaladas, ejecuta desde la raíz:

~~~powershell
node frontend/build-viewer.mjs
scp -r .lab/viewer/dist/assets .lab/viewer/dist/alphatab viewer-server:/srv/viewer/site/
ssh viewer-server 'cd /srv/viewer/site && chmod 755 assets alphatab alphatab/font'
scp .lab/viewer/dist/index.html viewer-server:/srv/viewer/site/index.html
./viewer/refresh.ps1 -Server viewer-server
~~~

La instalación usa compose.yaml y nginx.conf de este directorio en /srv/viewer del VPS, con directorio padre de modo 700. El archivo account contiene una única línea en formato htpasswd con bcrypt. Nunca guardes la contraseña ni el archivo de autenticación en Git. La red Docker externa nginx-proxy y su servicio de certificados deben existir. El proxy envía el nombre de host y la cabecera X-Forwarded-Proto. El contenedor no publica puertos en el host.

## Lectura y reproducción

La vista Lectura reparte cada compás en las líneas necesarias para mantener separados los trastes. El número de compás se repite al continuar en otra línea. Los números superiores indican pulsos. Los ataques de cuerdas distintas en un intervalo de hasta 20 ms se agrupan visualmente. Para consultar figuras rítmicas y técnicas usa Partitura, que permite desplazamiento horizontal.

Toca una columna para situarte en ella. Reproducir comienza poco antes de la primera nota si el cursor está al inicio. El navegador sintetiza los eventos con la afinación y los tiempos guardados. Es una guía de práctica que aproxima el timbre, las duraciones y los bends. No reproduce la grabación original ni modela todos los efectos. El seguimiento del cursor está disponible en Lectura. Al ocultar la página se pausa el sonido.

Con Playwright instalado, ejecuta `node viewer/mobile-test.cjs` después de construir el visor y generar scores.json para comprobar las copias locales. La variante `--live` verifica el dominio mediante la clave privada local de esta instalación. El WebKit de Windows permite comprobar la lectura y los gestos. Las pruebas de sonido requieren un navegador con Web Audio.

## Practicar una voz en frases rápidas

**Tab completa** conserva la interpretación publicada. En canciones con pasajes candidatos puedes seleccionar **Línea grave** o **Línea aguda** en el reproductor. El botón Frase salta al siguiente pasaje. El contador indica cuántas notas se omiten en la frase actual. Para pasajes sin armonías paralelas el visor puede ofrecer solo **Una línea**. Se mantiene la posición al alternar y se vuelve a programar la síntesis. Los cambios se calculan en el navegador y no se guardan en la canción.

Se buscan secuencias rápidas de al menos cuatro pares en movimiento con intervalos próximos, ataques cercanos y duraciones compatibles. El registro grave o agudo se elige por altura, independientemente de la cuerda. Un segundo paso de programación dinámica compara posiciones en carreras de al menos seis ataques. Considera el movimiento de la mano, los saltos de cuerda, el contorno melódico y la continuidad de las voces. En carreras mixtas sin paralelismo suficiente elige la trayectoria más cómoda en ambos modos. Se conservan altura e inicio de cada nota elegida. Las colas que se solapan ligeramente pueden acortarse. El sistema excluye el modo rítmico y el bajo. No identifica intérpretes ni puede distinguir de forma concluyente un armonizador de una segunda guitarra o una doble cuerda real.

Los enlaces de práctica usan un fragmento con tab, bar (primer compás = 1), voice (lower o upper) y speed. El identificador se calcula a partir del título y el número de notas. Si cambia uno de ellos, el enlace puede dejar de identificar la toma. El enlace no inicia la reproducción automáticamente.

### Comprobaciones

Con Node 24, ejecuta `node --test viewer/solo.test.mjs` para los casos de regresión y `node benchmarks/solo_pass.mjs` si dispones de las capturas locales. En 47 anotaciones de control de GuitarSet y Guitar-TECHS, la práctica de la línea grave dejó intactas 46, pero omitió cuatro notas legítimas de P3 06. Se conserva la versión completa por defecto.

En tres mezclas controladas de la misma frase doblada a 4, 7 y 12 semitonos, se reprodujeron a doble tempo los eventos previamente detectados para probar el posprocesado. Se comparó cada línea con las 19 notas de su referencia por altura e inicio. El F1 frente a una sola voz pasó de 60,71–64,29 % a 85–90 %. Es un ensayo de selección de voz con marcas de tiempo aceleradas, sin nueva inferencia sobre el audio. No mide la precisión global ni prueba quién tocó las notas de las canciones reales.
