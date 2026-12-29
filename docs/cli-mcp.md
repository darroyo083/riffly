# Riffly CLI y MCP (local)

La aplicación y sus trabajos siguen ejecutándose en Docker. Las dos interfaces usan el mismo API local, sin duplicar la inferencia ni cambiar la base de datos. Un trabajo enviado por CLI/MCP aparece también en la biblioteca web.

## Instalar

Desde el repositorio en Windows (Python 3.11+):

```powershell
python -m venv .lab\mcp-venv
.\.lab\mcp-venv\Scripts\python.exe -m pip install -r riffly_control\requirements.txt
.\riffly.cmd health
```

Si `python` apunta a Microsoft Store, usa el Python del entorno `.venv` existente para crear el nuevo entorno. `riffly.cmd` es un lanzador local; no es necesario modificar PATH. En Linux/macOS, usa `python riffly.py ...` desde un entorno virtual con las mismas dependencias. El endpoint predeterminado es `http://127.0.0.1:8087`; configura `RIFFLY_API` o pasa `--api` antes del comando para otro puerto local. No se admiten direcciones de red ni proxies.

## CLI

```powershell
.\riffly.cmd health
.\riffly.cmd capabilities
.\riffly.cmd list --query "nombre" --limit 10
.\riffly.cmd status <UUID-o-enlace-local>
.\riffly.cmd wait <UUID> --seconds 60
.\riffly.cmd submit "C:\ruta\audio.wav" --profile precision-balanced --isolation-model bs-roformer-6s --wait 300
.\riffly.cmd find "https://youtu.be/IDENTIFICADOR"
.\riffly.cmd associate <UUID> "https://youtu.be/IDENTIFICADOR"
.\riffly.cmd benchmark <UUID> "C:\ruta\referencia.gp5" --anchor "0:-0.17"
```

`submit` recibe WAV/MP3 locales (hasta 100 MiB). `--source-link` permite asociar un identificador de vídeo a ese audio local. `find` encuentra trabajos ya importados en Riffly o asociados manualmente. No descarga audio desde URLs. Para un enlace nuevo sin trabajo, proporciona el archivo de audio de tu biblioteca local. `benchmark` devuelve métricas agregadas y no muestra ni copia las notas de referencia. Se pueden repetir `--anchor` y `--track` para alineación y selección de pistas. No se modifica la partitura original.

Los resultados de CLI se imprimen en JSON. Código 0: operación correcta; 1: error o trabajo fallido; 3: tiempo máximo de espera agotado (el trabajo continúa); 130: interrupción. Los errores se envían a stderr. No se reintenta automáticamente un POST: comprueba la lista si hay un error de red durante el envío.

## MCP (stdio)

Servidor estándar MCP utilizando el [SDK oficial](https://github.com/modelcontextprotocol/python-sdk). Se ejecuta como subproceso, no abre puertos y no necesita modificar el contenedor. Configura tu cliente MCP con un bloque equivalente (sustituye las rutas por las de tu checkout):

```json
{
  "mcpServers": {
    "riffly": {
      "command": "C:\\ruta\\Riffly\\.lab\\mcp-venv\\Scripts\\python.exe",
      "args": ["C:\\ruta\\Riffly\\riffly.py", "mcp"],
      "env": {"RIFFLY_API": "http://127.0.0.1:8087"}
    }
  }
}
```

En Codex CLI, el comando equivalente para registrar el servidor (opcional, ejecuta tú si deseas añadirlo a la configuración del cliente) es:

```powershell
codex mcp add riffly --env RIFFLY_API=http://127.0.0.1:8087 -- "$PWD\.lab\mcp-venv\Scripts\python.exe" "$PWD\riffly.py" mcp
```

Herramientas: `riffly_health`, `riffly_capabilities`, `riffly_list_jobs`, `riffly_find_link`, `riffly_status`, `riffly_wait`, `riffly_submit_file`, `riffly_associate_link`, `riffly_benchmark`. Las herramientas de consulta retornan datos estructurados y enlaces locales al editor. `riffly_wait` se limita a 60 s por llamada para mantener el cliente reactivo. El servidor MCP no incluye eliminación, edición destructiva, ejecución genérica de comandos ni descarga de música externa.

MCP limita las lecturas a `Documents/GuitarProTabs`, `Music`, `Downloads` y `.lab` del proyecto. Puedes ampliar o restringir esas carpetas mediante `RIFFLY_MEDIA_ROOTS`, rutas absolutas separadas por `;` en Windows (`:` en POSIX). Se rechazan archivos fuera de las raíces, URLs y rutas UNC, incluyendo destinos de enlaces simbólicos fuera de las raíces. El CLI directo, que se ejecuta por el usuario, acepta rutas absolutas locales. El registro privado de asociaciones se guarda en `.lab/riffly-control/links.sqlite3`, separado del API y excluido de Git.

Aunque la conexión sea local, comprueba los permisos del cliente MCP y no expongas el servidor ni Riffly a Internet. El envío exige un modelo de aislamiento disponible y un transcriptor local activo; evita enviar audios a servicios remotos.

## Verificación

```powershell
.\.lab\mcp-venv\Scripts\python.exe -m pip install pytest
.\.lab\mcp-venv\Scripts\python.exe -m pytest riffly_control/tests -q
.\.lab\mcp-venv\Scripts\python.exe riffly_control/tests/smoke_mcp.py
```

El smoke test requiere Riffly activo. Las pruebas unitarias utilizan transporte simulado, sin descargar contenido y sin iniciar trabajos reales. Los enlaces `/#job=UUID` abren directamente el editor, mantienen el trabajo al refrescar y funcionan en la instancia local.

### Resultado de validación local (28/12/2026)

- 112 pruebas de backend, 25 de CLI/MCP y 10 de regresión frontend pasaron. `pip check` sin dependencias rotas.
- Handshake stdio oficial MCP 2025-11-25; 9 herramientas con respuestas estructuradas, búsqueda por URL existente, benchmark y errores de rutas verificados. Una prueba concurrente demuestra que `health` responde mientras `wait` espera.
- CLI y MCP enviaron por separado mezclas de guitarra locales de 14 s y llegaron a `ready` (81 y 94 notas respectivamente, GPU local BS-RoFormer + Dettato/TabCNN). Una primera captura de prueba sintética sin notas detectadas devolvió correctamente `failed`; se comprobó que la CLI sale con código 1. No es un fallo del protocolo de control.
- El enlace del trabajo existente se resolvió sin acceso a la fuente externa; ambos clientes reprodujeron el mismo benchmark inicial (F1 notas 71,33 %, tablatura 22,27 %). Las tablaturas de usuario no se modificaron.
- El navegador abrió un enlace directo CLI y conservó el editor al refrescar; rutas inválidas o inexistentes muestran un error y permiten volver a la biblioteca.

### Nuevas opciones de evaluación (28/12/2026, noche)

- `--estimate-alignment`: infiere una única transformación temporal global (offset y deriva de tempo) usando solamente las clases de altura pares y reporta F1 separado en las impares. Devuelve anclas reutilizables para todas las variantes. No elimina tramos de distintas versiones ni alinea nota a nota.
- `--reference-tuning --fingering-mode authentic`: crea exclusivamente un borrador de digitación a partir de las detecciones originales y de la afinación de la tablatura de referencia (no utiliza sus notas para generar la transcripción). Rechaza referencias con varias afinaciones incompatibles salvo que se elijan pistas compatibles. No guarda cambios en el trabajo de Riffly.
- Ambas opciones disponibles también en `riffly_benchmark` mediante `estimate_alignment`, `reference_tuning` y `fingering_mode`. En una evaluación comparativa, estima la alineación una vez y usa las anclas fijas para todos los experimentos.

```powershell
.\riffly.cmd benchmark <UUID> "C:\ruta\referencia.gp5" --estimate-alignment
.\riffly.cmd benchmark <UUID> "C:\ruta\referencia.gp5" --anchor "0:-0.61" --reference-tuning --fingering-mode authentic
```

Para reproducir el resultado de digitación sobre el borrador actual (en lugar de las detecciones originales) añade `--fingering-source draft` cuando uses `--reference-tuning`; en MCP, `fingering_source: "draft"`. Se sigue devolviendo un borrador de evaluación sin guardarlo.

### Perfil Metal adaptado (experimental)

Después del entrenamiento local, si `capabilities` devuelve `metal_ready: true`, se puede usar `--profile metal` con un archivo local. También está disponible en MCP (`riffly_submit_file`, `profile: "metal"`) y en el formulario de archivo de audio de Riffly. Es opcional: el modo estable sigue siendo predeterminado. El editor permite recuperar la detección original si el resultado no convence.

### Emparejamiento F1 exacto (29/12/2026)

Los resultados nuevos de CLI y MCP incluyen `matching_algorithm: optimal-onset-v2`.
El algoritmo encuentra el máximo número de coincidencias uno a uno por altura
y tolerancia temporal y, entre esos emparejamientos, minimiza el error acumulado
de inicio. Evita perder dos ataques cercanos porque uno de ellos se asignó
primero al candidato más próximo. No modifica ninguna nota, ni utiliza
la posición de cuerda/traste para decidir la coincidencia.

`legacy_note_f1` y `legacy_tab_f1` conservan la comparación con los resultados
históricos de emparejamiento voraz; `mean_onset_error_ms` mide el error de inicio
de los ataques emparejados. Un aumento por el cambio de métrica no demuestra
una mejora del detector. Las evaluaciones de entrenamiento anteriores conservan
su función histórica y pueden reproducirse sin cambiar el criterio.
