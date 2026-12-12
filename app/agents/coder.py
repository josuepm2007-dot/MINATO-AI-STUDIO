import hashlib
import json
import shutil

from datetime import datetime
from pathlib import Path

from app.core.router import AIRouter
from app.agents.permissions import AgentPermissions
from app.agents.change_preview import ChangePreview


ROOT = Path(__file__).resolve().parents[2]
BACKUPS = ROOT / "backups"


class CodingAgent:

    def __init__(self, workspace, permissions=None):
        self.workspace = Path(workspace).resolve()
        self.router = AIRouter()
        self.permissions = permissions or AgentPermissions()

        if not self.workspace.is_dir():
            raise ValueError("El proyecto no existe.")

    def safe_path(self, relative):
        relative = Path(relative)

        if relative.is_absolute():
            raise PermissionError("No se permiten rutas absolutas.")

        candidate = self.workspace / relative

        current = self.workspace
        for part in relative.parts:
            if part in ("", ".", ".."):
                if part == "..":
                    raise PermissionError("No se permiten rutas relativas ascendentes.")
                continue

            current = current / part

            if current.is_symlink():
                raise PermissionError("No se permiten enlaces simbólicos.")

        target = candidate.resolve()

        if not target.is_relative_to(self.workspace):
            raise PermissionError("Ruta fuera del proyecto.")

        return target

    def read_project(self, max_files=40):
        self.permissions.check('read')
        files = []
        ignored = {
            ".git", ".venv", "__pycache__",
            "node_modules", "dist", "build"
        }

        for path in self.workspace.rglob("*"):

            if any(part in ignored for part in path.relative_to(
                self.workspace
            ).parts):
                continue

            if not path.is_file():
                continue

            if len(files) >= max_files:
                break

            if path.stat().st_size > 100_000:
                continue

            try:
                content = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue

            files.append({
                "path": str(path.relative_to(self.workspace)),
                "content": content
            })

        return files

    def analyze(self, task, provider=None):
        files = self.read_project()

        context = json.dumps(
            files,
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

ARCHIVOS DEL PROYECTO:
{context}
"""
            }
        ]

        return self.router.ask(messages, preferred=provider)

    def prepare_change(self, relative_path, new_content):
        target = self.safe_path(relative_path)

        if not target.is_file():
            raise FileNotFoundError("El archivo no existe.")

        if target.stat().st_size > 2_000_000:
            raise ValueError("Archivo demasiado grande.")

        original = target.read_bytes()

        return {
            "path": str(relative_path),
            "original_hash": hashlib.sha256(original).hexdigest(),
            "new_content": new_content
        }

    def preview_change(self, change):
        self.permissions.check("read")
        target = self.safe_path(change["path"])

        if not target.is_file():
            raise FileNotFoundError("Archivo inexistente.")

        original = target.read_bytes()
        current_hash = hashlib.sha256(original).hexdigest()

        if current_hash != change["original_hash"]:
            raise RuntimeError("El archivo cambió desde que se preparó.")

        new_content = change["new_content"]
        if not isinstance(new_content, str):
            raise TypeError("El nuevo contenido debe ser texto.")

        return ChangePreview.generate(
            original.decode("utf-8"),
            new_content,
            target.name
        )

    def apply_change(self, change, approved=False):
        self.permissions.check('write')

        if not approved:
            raise PermissionError(
                "Se necesita autorización explícita."
            )

        target = self.safe_path(change["path"])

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

        return {
            "modified": str(target),
            "backup": str(backup)
        }
