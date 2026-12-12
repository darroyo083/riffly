# Visor privado de tablaturas

El VPS sirve una copia estática en https://viewer.example.org con HTTPS y autenticación básica. Solo necesita Nginx y el proxy de la máquina. No utiliza túneles, credenciales del portátil, inferencia ni rutas de escritura. Cada navegador autorizado recibe las notas de toda la biblioteca. Usa una ventana privada en equipos compartidos y ciérrala al terminar para descartar la autenticación.

## Actualizar las canciones

Con Riffly abierto en el puerto local 8087, ejecuta desde la raíz en PowerShell:

~~~powershell
./viewer/refresh.ps1
~~~

El script sustituye la instantánea del VPS por las transcripciones guardadas de al menos 60 segundos. Incluye las versiones anteriores y omite los fragmentos cortos. Solo copia títulos, duración, instrumento, tempo, afinación y datos de las notas y pistas. El portátil inicia la subida por SSH. Las modificaciones o eliminaciones locales se reflejan al volver a ejecutarlo.

## Actualizar el visor

Con las dependencias de frontend instaladas, ejecuta desde la raíz:

~~~powershell
node frontend/build-viewer.mjs
scp -r .lab/viewer/dist/assets .lab/viewer/dist/alphatab viewer-server:/srv/viewer/site/
ssh viewer-server 'cd /srv/viewer/site && chmod 755 assets alphatab alphatab/font'
scp .lab/viewer/dist/index.html viewer-server:/srv/viewer/site/index.html
./viewer/refresh.ps1
~~~

La instalación usa compose.yaml y nginx.conf de este directorio en /srv/viewer del VPS, con directorio padre de modo 700. El archivo account contiene una única línea en formato htpasswd con bcrypt. Nunca guardes la contraseña ni el archivo de autenticación en Git. La red Docker externa nginx-proxy y su servicio de certificados deben existir. El proxy envía el nombre de host y la cabecera X-Forwarded-Proto. El contenedor no publica puertos en el host.
