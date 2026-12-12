# MINATO AI STUDIO

Aplicación de escritorio en **Python + PySide6** diseñada para trabajar con múltiples proveedores de IA, gestionar conversaciones persistentes e interactuar con proyectos locales mediante un agente de programación controlado y seguro.

## Arquitectura del proyecto

```text
app/
├── main.py                       # Ventana principal, pestañas, atajos e indicadores
├── core/
│   ├── settings.py               # Rutas centralizadas y persistencia con permisos 0600
│   ├── logger.py                 # Registro estructurado en logs/minato.log
│   ├── router.py                 # Enrutador multi-proveedor con prioridades y fallback
│   └── conversations.py          # Conversaciones persistentes en SQLite
├── providers/
│   ├── base.py                   # Interfaz base de proveedores
│   ├── factory.py                # Validación HTTPS y creación de clientes
│   ├── openai_compatible.py      # Cliente HTTP para APIs OpenAI-compatibles
│   └── provider_manager.py       # Gestor gráfico de proveedores y prueba de conexión
├── agents/
│   ├── permissions.py            # Control explícito read / write / execute
│   ├── change_preview.py         # Generación de diffs unificados
│   ├── tools.py                  # Terminal controlada (shell=False), tests, AST y pip en .venv
│   ├── coder.py                  # Exploración, propuestas JSON, diagnóstico asistido y parcheo
│   ├── agent_worker.py           # Hilo en segundo plano para tareas del agente
│   └── agent_panel.py            # Panel gráfico del Coding Agent
├── workspace/
│   ├── manager.py                # Gestión multi-proyecto, auditoría y edición segura
│   └── rollback.py               # Historial de backups y restauración con respaldo previo
└── ui/
    └── theme.py                  # Tema oscuro MINATO_DARK_THEME

tests/                            # Suite de pruebas unitarias y de seguridad
```

## Seguridad integrada

- **Rutas autorizadas únicamente:** bloqueo de rutas de sistema (`/`, `/etc`, `/usr`, etc.), path traversal (`..`), rutas absolutas y enlaces simbólicos.
- **Protección de secretos:** `.env`, `.env.*`, `providers.json`, `.git`, claves `*.pem` / `*.key` excluidos de la lectura del workspace y del Coding Agent; configuración y registros con permisos `0600`.
- **HTTPS obligatorio:** `ProviderFactory` y `ProviderTestWorker` rechazan endpoints sin esquema `https://` válido.
- **Ediciones atómicas y aprobación explícita:** ningún archivo se crea, modifica o restaura sin aprobación explícita, generando copia de seguridad previa en `backups/`.
- **Terminal controlada:** ejecución sin `shell=True`, bloqueo de metacaracteres shell (`;`, `&&`, `|`, backticks, redirecciones), lista blanca de comandos y bloqueo de `python -c`.

## Requisitos y ejecución (Linux / Kubuntu)

```bash
source .venv/bin/activate
./start-minato-ai.sh
```

Atajos útiles:
- `Ctrl+Enter` en el cuadro de chat: envía el mensaje al proveedor seleccionado (con fallback automático si falla).

## Pruebas automatizadas

```bash
source .venv/bin/activate
python -m compileall -q app tests
python -m unittest discover -s tests -v
```
