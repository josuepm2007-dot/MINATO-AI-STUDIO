# Changelog

## [1.0.0] - 2026-12-12

### Etapa 1 y 2 — Núcleo multi-proveedor y conversaciones persistentes
- Consolidación de `AIRouter`, `ProviderFactory`, `OpenAICompatibleProvider` y `ProviderManager` con validación HTTPS obligatoria y fallback por prioridades.
- Implementación de `ConversationManager` en SQLite con migración automática de historial previo, contexto aislado y metadatos de proveedor/modelo.

### Etapa 3 — Coding Agent inteligente
- Exploración segura del proyecto, selección contextual de archivos relevantes, propuestas JSON estructuradas, vista previa diff y creación/edición atómica con aprobación explícita.

### Etapa 4 — Workspace avanzado
- `WorkspaceManager` con historial y cambio rápido de proyectos, bloqueo de rutas del sistema y archivos sensibles, filtro de archivos y registro de auditoría en `operations.jsonl`.

### Etapa 5 — Herramientas controladas del agente
- `AgentTools` con terminal controlada (`shell=False`), ejecutor de pruebas unitarias, análisis sintáctico AST, instalación validada de paquetes en `.venv` y diagnóstico asistido `diagnose_and_fix`.

### Etapa 6 — Interfaz gráfica y experiencia de usuario
- Tema `MINATO_DARK_THEME`, barra de estado con badges en vivo, barras de progreso durante tareas en segundo plano, paneles redimensionables (`QSplitter`), atajo `Ctrl+Return` y pestaña `CONFIGURACIÓN`.

### Etapa 7 — Estabilización, seguridad y documentación
- Endurecimiento de `CodingAgent.safe_path` contra `.git` y archivos sensibles (`.env*`, `providers.json`, `*.pem`, `*.key`).
- Limpieza de código legado en `app/main.py` unificando el estado activo en `WorkspaceManager` y rutas en `app.core.settings.PATHS`.
- Adición de `tests/test_security_audit.py`, `README.md` y `CHANGELOG.md`.
