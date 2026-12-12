import hashlib
import json
import re
import shutil

from datetime import datetime
from pathlib import Path

from app.core.logger import get_logger
from app.core.router import AIRouter
from app.agents.permissions import AgentPermissions
from app.agents.change_preview import ChangePreview
from app.agents.tools import AgentTools


ROOT = Path(__file__).resolve().parents[2]
BACKUPS = ROOT / "backups"
IGNORED_DIRS = {
    ".git", ".venv", "__pycache__",
    "node_modules", "dist", "build", ".pytest_cache", ".mypy_cache"
}
SENSITIVE_FILENAMES = {
    ".env",
    ".env.local",
    ".env.production",
    ".env.development",
    "providers.json",
    "secrets.json",
    "credentials.json",
    "id_rsa",
    "id_ed25519",
}
SENSITIVE_SUFFIXES = (".pem", ".key")


class CodingAgent:

    def __init__(self, workspace, permissions=None):
        self.workspace = Path(workspace).resolve()
        self.router = AIRouter()
        self.permissions = permissions or AgentPermissions()
        self.logger = get_logger("CodingAgent")

        if not self.workspace.is_dir():
            raise ValueError("El proyecto no existe.")

    def safe_path(self, relative):
        relative = Path(relative)

        if relative.is_absolute():
            raise PermissionError("No se permiten rutas absolutas.")
        if not relative.parts:
            raise ValueError("Ruta vacía.")

        candidate = self.workspace / relative

        current = self.workspace
        for part in relative.parts:
            if part in ("", ".", ".."):
                if part == "..":
                    raise PermissionError("No se permiten rutas relativas ascendentes.")
                continue
            if part == ".git":
                raise PermissionError("Acceso restringido al directorio .git.")

            current = current / part

            if current.is_symlink():
                raise PermissionError("No se permiten enlaces simbólicos.")

        target = candidate.resolve()

        if not target.is_relative_to(self.workspace):
            raise PermissionError("Ruta fuera del proyecto.")

        name_lower = target.name.lower()
        if (
            target.name in SENSITIVE_FILENAMES
            or name_lower.startswith(".env.")
            or name_lower.endswith(SENSITIVE_SUFFIXES)
        ):
            raise PermissionError(f"Archivo sensible protegido: {target.name}")

        return target

    def explore_project(self, max_entries=200):
        self.permissions.check("read")
        entries = []

        for path in sorted(self.workspace.rglob("*")):
            try:
                relative = path.relative_to(self.workspace)
            except ValueError:
                continue

            if any(part in IGNORED_DIRS for part in relative.parts):
                continue

            if path.is_symlink() or not path.is_file():
                continue

            try:
                target = self.safe_path(relative)
                size = target.stat().st_size
            except (PermissionError, OSError):
                continue

            entries.append({
                "path": str(relative),
                "size": size,
            })

            if len(entries) >= max_entries:
                break

        return entries

    def select_relevant_files(self, task, max_files=25):
        self.permissions.check("read")
        entries = self.explore_project(max_entries=300)
        tokens = {
            token
            for token in re.findall(r"[a-zA-Z0-9_.-]{3,}", (task or "").lower())
        }

        def score(entry):
            rel = entry["path"]
            rel_lower = rel.lower()
            pts = 0
            for token in tokens:
                if token in rel_lower:
                    pts += 10
            if rel_lower.endswith(".py"):
                pts += 3
            if rel_lower.startswith("app/"):
                pts += 2
            if rel_lower.startswith("tests/"):
                pts += 1
            return (-pts, rel)

        ranked = sorted(entries, key=score)
        files = []

        for entry in ranked:
            if len(files) >= max_files:
                break
            if entry["size"] > 100_000:
                continue
            try:
                target = self.safe_path(entry["path"])
                content = target.read_text(encoding="utf-8")
            except (PermissionError, UnicodeDecodeError, OSError):
                continue

            files.append({
                "path": entry["path"],
                "content": content
            })

        return files

    def read_project(self, max_files=40):
        self.permissions.check("read")
        files = []

        for path in sorted(self.workspace.rglob("*")):
            try:
                relative = path.relative_to(self.workspace)
            except ValueError:
                continue

            if any(part in IGNORED_DIRS for part in relative.parts):
                continue

            if path.is_symlink() or not path.is_file():
                continue

            if len(files) >= max_files:
                break

            try:
                target = self.safe_path(relative)
                if target.stat().st_size > 100_000:
                    continue
                content = target.read_text(encoding="utf-8")
            except (PermissionError, UnicodeDecodeError, OSError):
                continue

            files.append({
                "path": str(relative),
                "content": content
            })

        return files

    def analyze(self, task, provider=None):
        files = self.select_relevant_files(task, max_files=25)
        tree = [entry["path"] for entry in self.explore_project(max_entries=150)]

        context = json.dumps(
            {"tree": tree, "files": files},
            ensure_ascii=False,
            indent=2
        )

        messages = [
            {
                "role": "system",
                "content": """
Eres el agente programador de MINATO AI STUDIO.

Analiza proyectos y propone soluciones técnicas.
No afirmes que ejecutaste pruebas si no las ejecutaste.
No inventes archivos ni funciones.

Devuelve:
1. Diagnóstico.
2. Archivos afectados.
3. Solución propuesta.
4. Riesgos.
5. Código o modificaciones recomendadas.

No realices cambios directamente.
"""
            },
            {
                "role": "user",
                "content": f"""
TAREA:
{task}

PROYECTO:
{context}
"""
            }
        ]

        self.logger.info("Análisis de proyecto solicitado (%d archivos en contexto)", len(files))
        return self.router.ask(messages, preferred=provider)

    @staticmethod
    def _extract_json_block(text):
        raw = (text or "").strip()
        if not raw:
            raise ValueError("El proveedor devolvió una respuesta vacía.")

        if raw.startswith("{"):
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                pass

        fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", raw, re.DOTALL)
        candidate = fenced.group(1) if fenced else raw

        if not candidate.startswith("{"):
            start = candidate.find("{")
            end = candidate.rfind("}")
            if start != -1 and end > start:
                candidate = candidate[start:end + 1]

        return json.loads(candidate)

    def propose_changes(self, task, provider=None):
        files = self.select_relevant_files(task, max_files=20)
        tree = [entry["path"] for entry in self.explore_project(max_entries=150)]

        context = json.dumps(
            {"tree": tree, "files": files},
            ensure_ascii=False,
            indent=2
        )

        messages = [
            {
                "role": "system",
                "content": """
Eres el agente programador autónomo de MINATO AI STUDIO.
Tu tarea es proponer modificaciones concretas y seguras sobre el proyecto.
Responde ÚNICAMENTE con un objeto JSON válido con esta estructura exacta:
{
  "summary": "Resumen breve de los cambios",
  "changes": [
    {
      "path": "ruta/relativa/del/archivo.py",
      "action": "modify",
      "reason": "Por qué se cambia",
      "content": "Contenido completo actualizado del archivo"
    }
  ]
}
Reglas:
- Usa "action": "modify" para archivos existentes o "create" para archivos nuevos.
- Usa únicamente rutas relativas dentro del proyecto (sin '..' ni rutas absolutas).
- Incluye el contenido completo del archivo en "content".
- No afirmes haber ejecutado pruebas ni modificado archivos.
"""
            },
            {
                "role": "user",
                "content": f"""
INSTRUCCIÓN:
{task}

PROYECTO:
{context}
"""
            }
        ]

        result = self.router.ask(messages, preferred=provider)
        parsed = self._extract_json_block(result["response"])

        raw_changes = parsed.get("changes", [])
        if not isinstance(raw_changes, list):
            raise ValueError("La propuesta del agente no contiene una lista válida de cambios.")

        validated = []
        for item in raw_changes:
            if not isinstance(item, dict):
                continue

            rel_path = str(item.get("path", "")).strip()
            action = str(item.get("action", "modify")).strip().lower()
            content = item.get("content")
            reason = str(item.get("reason", "")).strip()

            if not rel_path or not isinstance(content, str):
                continue

            target = self.safe_path(rel_path)

            if action == "create" and not target.exists():
                validated.append({
                    "path": rel_path,
                    "action": "create",
                    "reason": reason,
                    "content": content,
                })
            else:
                if not target.is_file():
                    continue
                validated.append({
                    "path": rel_path,
                    "action": "modify",
                    "reason": reason,
                    "content": content,
                })

        self.logger.info(
            "Propuesta generada por %s (%d cambios válidos)",
            result.get("provider", ""),
            len(validated)
        )

        return {
            "summary": str(parsed.get("summary", "")).strip(),
            "provider": result.get("provider", ""),
            "model": result.get("model", ""),
            "raw_response": result["response"],
            "changes": validated,
        }

    def diagnose_and_fix(self, error_output, task="", provider=None):
        self.permissions.check("read")
        tools = AgentTools(self.workspace, self.permissions)
        static_report = tools.analyze_code()

        hint = f"{task}\n{error_output}"
        files = self.select_relevant_files(hint, max_files=20)
        tree = [entry["path"] for entry in self.explore_project(max_entries=150)]

        context = json.dumps(
            {
                "tree": tree,
                "static_analysis": static_report,
                "files": files,
            },
            ensure_ascii=False,
            indent=2
        )

        messages = [
            {
                "role": "system",
                "content": """
Eres el agente de diagnóstico y corrección de MINATO AI STUDIO.
Analiza el error reportado, el análisis estático y el código fuente del proyecto.
Responde ÚNICAMENTE con un objeto JSON válido con esta estructura exacta:
{
  "summary": "Diagnóstico de la causa raíz y corrección propuesta",
  "changes": [
    {
      "path": "ruta/relativa.py",
      "action": "modify",
      "reason": "Qué corrige este cambio",
      "content": "Contenido completo corregido del archivo"
    }
  ]
}
Reglas:
- No inventes archivos ni funciones.
- Usa únicamente rutas relativas dentro del proyecto.
"""
            },
            {
                "role": "user",
                "content": f"""
ERROR / SALIDA DE PRUEBAS:
{error_output}

OBJETIVO ADICIONAL:
{task}

PROYECTO:
{context}
"""
            }
        ]

        result = self.router.ask(messages, preferred=provider)
        parsed = self._extract_json_block(result["response"])
        raw_changes = parsed.get("changes", [])
        if not isinstance(raw_changes, list):
            raw_changes = []

        validated = []
        for item in raw_changes:
            if not isinstance(item, dict):
                continue
            rel_path = str(item.get("path", "")).strip()
            action = str(item.get("action", "modify")).strip().lower()
            content = item.get("content")
            reason = str(item.get("reason", "")).strip()
            if not rel_path or not isinstance(content, str):
                continue
            target = self.safe_path(rel_path)
            if action == "create" and not target.exists():
                validated.append({
                    "path": rel_path,
                    "action": "create",
                    "reason": reason,
                    "content": content,
                })
            elif target.is_file():
                validated.append({
                    "path": rel_path,
                    "action": "modify",
                    "reason": reason,
                    "content": content,
                })

        self.logger.info("Diagnóstico asistido completado (%d correcciones)", len(validated))
        return {
            "summary": str(parsed.get("summary", "")).strip(),
            "provider": result.get("provider", ""),
            "model": result.get("model", ""),
            "static_analysis": static_report,
            "changes": validated,
        }

    def prepare_change(self, relative_path, new_content):
        target = self.safe_path(relative_path)

        if not target.is_file():
            raise FileNotFoundError("El archivo no existe.")

        if target.stat().st_size > 2_000_000:
            raise ValueError("Archivo demasiado grande.")

        original = target.read_bytes()

        return {
            "path": str(relative_path),
            "action": "modify",
            "original_hash": hashlib.sha256(original).hexdigest(),
            "new_content": new_content
        }

    def prepare_creation(self, relative_path, new_content):
        target = self.safe_path(relative_path)

        if target.exists():
            raise FileExistsError("El archivo ya existe.")

        if not isinstance(new_content, str):
            raise TypeError("El nuevo contenido debe ser texto.")

        return {
            "path": str(relative_path),
            "action": "create",
            "original_hash": None,
            "new_content": new_content
        }

    def preview_change(self, change):
        self.permissions.check("read")
        target = self.safe_path(change["path"])
        action = change.get("action", "modify")

        new_content = change["new_content"]
        if not isinstance(new_content, str):
            raise TypeError("El nuevo contenido debe ser texto.")

        if action == "create":
            if target.exists():
                raise FileExistsError("El archivo ya existe.")
            return ChangePreview.generate("", new_content, target.name)

        if not target.is_file():
            raise FileNotFoundError("Archivo inexistente.")

        original = target.read_bytes()
        current_hash = hashlib.sha256(original).hexdigest()

        if current_hash != change["original_hash"]:
            raise RuntimeError("El archivo cambió desde que se preparó.")

        return ChangePreview.generate(
            original.decode("utf-8"),
            new_content,
            target.name
        )

    def apply_change(self, change, approved=False):
        self.permissions.check("write")

        if not approved:
            raise PermissionError(
                "Se necesita autorización explícita."
            )

        target = self.safe_path(change["path"])
        action = change.get("action", "modify")

        if action == "create":
            if target.exists():
                raise FileExistsError("El archivo ya existe.")
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(target.name + ".minato-tmp")
            try:
                temporary.write_text(change["new_content"], encoding="utf-8")
                temporary.replace(target)
            except Exception:
                temporary.unlink(missing_ok=True)
                raise

            self.logger.info("Archivo creado por agente: %s", change["path"])
            return {
                "modified": str(target),
                "backup": None,
                "action": "create"
            }

        if not target.is_file():
            raise FileNotFoundError("Archivo inexistente.")

        original = target.read_bytes()
        current_hash = hashlib.sha256(original).hexdigest()

        if current_hash != change["original_hash"]:
            raise RuntimeError(
                "El archivo cambió desde que se preparó la modificación."
            )

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")

        backup = (
            BACKUPS / timestamp /
            Path(change["path"])
        )

        backup.parent.mkdir(parents=True, exist_ok=True)

        shutil.copy2(target, backup)

        temporary = target.with_name(target.name + ".minato-tmp")

        try:
            temporary.write_text(
                change["new_content"],
                encoding="utf-8"
            )

            temporary.replace(target)

        except Exception:
            temporary.unlink(missing_ok=True)
            raise

        self.logger.info("Archivo modificado por agente: %s", change["path"])
        return {
            "modified": str(target),
            "backup": str(backup),
            "action": "modify"
        }
