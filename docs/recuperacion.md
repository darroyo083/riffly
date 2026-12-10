# Recuperar transcripciones y gestionar el historial

Cuando un separador deja de responder, Riffly prueba los siguientes servicios compatibles. Si el aislamiento sigue sin estar disponible, MuScriptor transcribe la mezcla original y el editor muestra un aviso. El resultado conserva la reproducción sincronizada. El selector de audio aislado aparece cuando Riffly ha recibido y validado esa pista.

La pantalla de progreso muestra la etapa, el proveedor activo, el intento y el tiempo desde que empezó el trabajo. **Reintentar transcripción** vuelve a poner en cola el mismo trabajo. Si Riffly ya descargó el vídeo, usa el audio local. Los trabajos anteriores a este cambio pueden necesitar una descarga si la versión antigua ya borró su audio. **Eliminar** retira del historial un trabajo listo o fallido y borra sus archivos del volumen local.

## Proveedores externos

| Proveedor | Instrumentos | Comportamiento |
|---|---|---|
| Demucs Visualizer | Guitarra y bajo | Primer intento predeterminado. Demo pública sin credenciales obligatorias. |
| Retro 6stems | Guitarra y bajo | API pública con cola y descarga por pista. Riffly solicita la limpieza remota después de descargar el resultado. |
| HT-Demucs/Spleeter | Bajo | Space público con API Gradio. Su contrato de cuatro pistas de Demucs no ofrece guitarra separada. |
| Separador Gradio propio | Guitarra y bajo | Disponible con `remote-stem` si el operador ya dispone de un endpoint HTTPS compatible. |

Las demos públicas pueden compartir capacidad con otros usuarios, suspenderse o aplicar cuotas. Se revisó Politrees Audio Separator UVR. Su interfaz pública no publica un endpoint de separación con nombre y contrato estable. StemSplit ofrece un servicio alojado con prueba y API con clave. La instalación predeterminada usa las demos públicas y no requiere contratar servicios. [Demucs Visualizer](https://huggingface.co/spaces/ShuaiBiRen/demucs-visualizer) · [Retro 6stems](https://huggingface.co/spaces/ArtelTaleb/retro-6stems) · [HT-Demucs/Spleeter](https://huggingface.co/spaces/Eziamachukwu/Spleeter-HT-Demucs-Stem-Separation-2025) · [Politrees UVR](https://huggingface.co/spaces/Politrees/audio-separator_UVR) · [StemSplit](https://github.com/StemSplit)

## Configuración en Docker

| Variable en `.env` | Predeterminado | Controla |
|---|---|---|
| `RIFFLY_SEPARATOR` | `demucs-six` | Primer separador. `none` deshabilita el aislamiento. |
| `RIFFLY_SEPARATOR_FALLBACKS` | `retro-six,demucs-space` | Alternativas en orden. Una cadena vacía conserva solo el primer separador. |
| `RIFFLY_SEPARATOR_TIMEOUT` | 95 s | Tiempo máximo por intento, incluida la subida, la espera y la descarga de la pista. |
| `RIFFLY_SEPARATOR_BUDGET` | 210 s | Presupuesto de espera total de separación. Incluye la pausa de reintento y el tiempo disponible para proveedores alternativos. La detección y la preparación local tienen sus propios plazos. |
| `RIFFLY_SEPARATOR_ATTEMPTS` | 2 | Máximo de intentos por separador. Solo se repiten fallos transitorios. |
| `RIFFLY_SEPARATOR_RETRY_DELAY` | 2 s | Pausa antes de la siguiente ronda de intentos. |
| `RIFFLY_RETRO_URL` | Space público de Retro 6stems | Endpoint compatible alternativo. |

Después de editar `.env`, vuelve a crear el servicio con `docker compose up -d`. Riffly prueba cada proveedor compatible antes de reintentar uno que dio un fallo transitorio. Los errores de cuota, credenciales y formato pasan directamente al siguiente proveedor. El archivo de reproducción queda en WAV. Para archivos WAV de más de 16 MiB, FFmpeg prepara un MP3 temporal de 192 kb/s para reducir las subidas a servicios remotos.

## Validación

Pasaron 45 pruebas de backend y 7 de Playwright en Docker. Las pruebas controladas verifican el tiempo límite aunque la conexión siga abierta, el orden de los intentos, el rechazo de una pista inválida, la recuperación con MuScriptor, la reutilización del audio tras un fallo y la eliminación. En el navegador se comprobó también la selección de la pista aislada y la reproducción sincronizada.

| Mezcla completa | Resultado | Tiempo de proceso |
|---|---|---:|
| *Airplane Mode*, Josh Woodward (4:01) | Demucs Visualizer agotó dos plazos y Retro 6stems estaba ocupado. MuScriptor produjo 3.952 notas de guitarra con la mezcla original. | 279 s |
| *Cool Rock*, Kevin MacLeod (3:29) | Los tres separadores agotaron su tiempo disponible. MuScriptor produjo 1.004 notas de bajo con la mezcla original. | 258 s |
| *Renacer*, Glorius Band (6:20) | El reintento conservó el ID del trabajo fallido. Los separadores no entregaron la guitarra aislada. MuScriptor produjo 6.552 notas de guitarra con la mezcla original. | 400 s |

El recuento refleja la salida de la aplicación. Estas pruebas miden recuperación y disponibilidad. Retro 6stems respondió a la consulta de salud, pero durante las pruebas públicas rechazó trabajos por ocupación o agotó el plazo. Su contrato de descarga se comprobó también con un caso de integración controlado. El contenedor de validación registró un pico de 555 MiB para las dos mezclas. Airplane Mode, vídeo del autor · Cool Rock, descarga y atribución
