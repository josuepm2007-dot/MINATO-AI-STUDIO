import json
import os
import shutil
from datetime import datetime
from pathlib import Path

from app.agents.permissions import AgentPermissions
from app.core.logger import get_logger
from app.core.settings import PATHS, load_json, save_json


IGNORED_DIRS = {
    ".git", ".venv", "__pycache__", "node_modules",
    "dist", "build", ".pytest_cache", ".mypy_cache"
}

FORBIDDEN_SYSTEM_PATHS = {
    Path("/"),
    Path("/bin"),
    Path("/boot"),
    Path("/dev"),
    Path("/etc"),
    Path("/lib"),
    Path("/lib64"),
    Path("/proc"),
    Path("/root"),
    Path("/run"),
    Path("/sbin"),
    Path("/sys"),
    Path("/usr"),
    Path("/var"),
}

SENSITIVE_FILENAMES = {
    ".env",
    "providers.json",
    "id_rsa",
    "id_ed25519",
}


class WorkspaceManager:

    def __init__(self, config_name="workspace.json", operations_path=None, backups_dir=None):
        self.config_name = config_name
        self.operations_path = (
            Path(operations_path)
            if operations_path
            else (PATHS["data"] / "operations.jsonl")
        )
        self.backups_dir = Path(backups_dir) if backups_dir else PATHS["backups"]
        self.logger = get_logger("Workspace")
        self.permissions = AgentPermissions(read=True, write=False, execute=False)

    def _load_state(self):
        state = load_json(self.config_name, {"path": "", "projects": []})
        if not isinstance(state, dict):
            return {"path": "", "projects": []}
        state.setdefault("path", "")
        state.setdefault("projects", [])
        if state["path"] and not state["projects"]:
            proj = Path(state["path"])
            state["projects"] = [{"name": proj.name or state["path"], "path": state["path"]}]
        return state

    def _save_state(self, state):
        save_json(self.config_name, state)

    def record_operation(self, action, target="", detail="", status="ok", project=""):
        self.operations_path.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "action": action,
            "project": str(project or self.get_active_path()),
            "target": str(target),
            "detail": str(detail),
            "status": status,
        }
        with self.operations_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        try:
            os.chmod(self.operations_path, 0o600)
        except OSError:
            pass
        self.logger.info("%s | %s | %s (%s)", action, target, status, detail)
        return entry

    def list_operations(self, limit=100):
        if not self.operations_path.exists():
            return []
        records = []
        for line in self.operations_path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return list(reversed(records[-limit:]))

    def get_active_path(self):
        return self._load_state().get("path", "")

    def list_projects(self):
        state = self._load_state()
        valid = []
        for item in state.get("projects", []):
            if isinstance(item, dict) and item.get("path"):
                valid.append(item)
            elif isinstance(item, str) and item:
                valid.append({"name": Path(item).name or item, "path": item})
        return valid

    @staticmethod
    def _validate_project_dir(folder_path):
        raw = Path(folder_path)
        if raw.is_symlink():
            raise PermissionError("No se permite autorizar enlaces simbólicos como proyecto.")
        resolved = raw.resolve()
        if not resolved.is_dir():
            raise ValueError("La carpeta seleccionada no existe.")
        if resolved in FORBIDDEN_SYSTEM_PATHS:
            raise PermissionError(f"Ruta de sistema restringida: {resolved}")
        return resolved

    def authorize_project(self, folder_path):
        resolved = self._validate_project_dir(folder_path)
        path_str = str(resolved)

        state = self._load_state()
        projects = [
            p for p in self.list_projects()
            if p.get("path") != path_str
        ]
        projects.insert(0, {"name": resolved.name or path_str, "path": path_str})

        state["path"] = path_str
        state["projects"] = projects[:20]
        self._save_state(state)

        self.record_operation(
            "authorize_project",
            target=path_str,
            detail="Proyecto autorizado",
            project=path_str,
        )
        return path_str

    def switch_project(self, folder_path):
        return self.authorize_project(folder_path)

    def remove_project(self, folder_path):
        target_str = str(Path(folder_path).resolve()) if folder_path else ""
        state = self._load_state()
        projects = [
            p for p in self.list_projects()
            if p.get("path") != target_str
        ]
        state["projects"] = projects
        if state.get("path") == target_str:
            state["path"] = projects[0]["path"] if projects else ""
        self._save_state(state)
        self.record_operation("remove_project", target=target_str, detail="Proyecto quitado de la lista")
        return state["path"]

    def _active_root(self, workspace_path=None):
        base = workspace_path or self.get_active_path()
        if not base:
            raise ValueError("No hay ningún proyecto autorizado.")
        return self._validate_project_dir(base)

    def safe_path(self, relative_path, workspace_path=None, allow_sensitive=False):
        root = self._active_root(workspace_path)
        rel = Path(relative_path)

        if rel.is_absolute():
            raise PermissionError("No se permiten rutas absolutas.")

        if not rel.parts:
            raise ValueError("Ruta vacía.")

        current = root
        for part in rel.parts:
            if part in ("", ".", ".."):
                if part == "..":
                    raise PermissionError("No se permiten rutas ascendentes.")
                continue
            if part == ".git":
                raise PermissionError("Acceso restringido al directorio .git.")
            current = current / part
            if current.is_symlink():
                raise PermissionError("No se permiten enlaces simbólicos.")

        target = (root / rel).resolve()
        if not target.is_relative_to(root):
            raise PermissionError("Ruta fuera del proyecto autorizado.")

        if not allow_sensitive and (
            target.name in SENSITIVE_FILENAMES or target.name.startswith(".env.")
        ):
            raise PermissionError(f"Archivo sensible protegido: {target.name}")

        return target

    def list_files(self, query="", workspace_path=None, max_files=500):
        self.permissions.check("read")
        root = self._active_root(workspace_path)
        needle = (query or "").strip().lower()
        items = []

        for path in sorted(root.rglob("*")):
            try:
                relative = path.relative_to(root)
            except ValueError:
                continue

            if any(part in IGNORED_DIRS for part in relative.parts):
                continue

            if path.is_symlink() or not path.is_file():
                continue

            rel_str = str(relative)
            if needle and needle not in rel_str.lower():
                continue

            try:
                target = self.safe_path(relative, workspace_path=root, allow_sensitive=True)
                size = target.stat().st_size
            except (PermissionError, OSError):
                continue

            items.append({"path": rel_str, "size": size})
            if len(items) >= max_files:
                break

        return items

    def read_file(self, relative_path, workspace_path=None):
        self.permissions.check("read")
        target = self.safe_path(relative_path, workspace_path=workspace_path)

        if not target.is_file():
            raise FileNotFoundError("El archivo no existe.")

        if target.stat().st_size > 2_000_000:
            raise ValueError("Límite de lectura: 2 MB.")

        return target.read_text(encoding="utf-8")

    def create_file(self, relative_path, content="", approved=False, workspace_path=None):
        self.permissions.check("write")
        if not approved:
            raise PermissionError("Creación de archivo requiere aprobación explícita.")

        target = self.safe_path(relative_path, workspace_path=workspace_path)
        if target.exists():
            raise FileExistsError("El archivo ya existe.")

        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(target.name + ".minato-tmp")
        try:
            temporary.write_text(content, encoding="utf-8")
            temporary.replace(target)
        except Exception:
            temporary.unlink(missing_ok=True)
            raise

        self.record_operation("create_file", target=relative_path, detail="Archivo creado")
        return str(target)

    def save_file(self, relative_path, content, approved=False, workspace_path=None):
        self.permissions.check("write")
        if not approved:
            raise PermissionError("Modificación de archivo requiere aprobación explícita.")

        target = self.safe_path(relative_path, workspace_path=workspace_path)
        if not target.is_file():
            raise FileNotFoundError("El archivo no existe.")

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        backup = self.backups_dir / timestamp / Path(relative_path)
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(target, backup)

        temporary = target.with_name(target.name + ".minato-tmp")
        try:
            temporary.write_text(content, encoding="utf-8")
            temporary.replace(target)
        except Exception:
            temporary.unlink(missing_ok=True)
            raise

        self.record_operation(
            "save_file",
            target=relative_path,
            detail=f"Backup: {backup.name}",
        )
        return {"saved": str(target), "backup": str(backup)}
