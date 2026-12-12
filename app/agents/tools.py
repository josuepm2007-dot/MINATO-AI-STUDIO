import ast
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

from app.agents.permissions import AgentPermissions
from app.core.logger import get_logger


SHELL_METACHARS = (";", "&&", "||", "|", "`", "$(", ">", "<", "\n", "\r")
ALLOWED_COMMANDS = {
    "python",
    "python3",
    "pytest",
    "git",
    "ls",
    "cat",
    "head",
    "tail",
    "wc",
    "ruff",
    "flake8",
    "mypy",
}
ALLOWED_GIT_SUBCOMMANDS = {"status", "diff", "log", "branch", "show"}
BLOCKED_PYTHON_FLAGS = {"-c"}
PACKAGE_PATTERN = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}(?:(?:==|>=|<=|~=|!=|>|<)[A-Za-z0-9._*-]+)?$"
)
IGNORED_DIRS = {
    ".git", ".venv", "__pycache__", "node_modules",
    "dist", "build", ".pytest_cache", ".mypy_cache"
}


class AgentTools:

    def __init__(self, workspace, permissions=None):
        self.workspace = Path(workspace).resolve()
        if not self.workspace.is_dir():
            raise ValueError("El proyecto no existe.")
        self.permissions = permissions or AgentPermissions()
        self.logger = get_logger("AgentTools")

    def _resolve_python(self):
        venv_python = self.workspace / ".venv" / "bin" / "python"
        if venv_python.is_file() and not venv_python.is_symlink():
            return str(venv_python)
        return sys.executable

    def _resolve_pytest(self):
        venv_pytest = self.workspace / ".venv" / "bin" / "pytest"
        if venv_pytest.is_file() and not venv_pytest.is_symlink():
            return [str(venv_pytest)]
        return [self._resolve_python(), "-m", "pytest"]

    def validate_command(self, command):
        raw = (command or "").strip()
        if not raw:
            raise ValueError("El comando está vacío.")

        for meta in SHELL_METACHARS:
            if meta in raw:
                raise PermissionError(f"Operador de shell no permitido: {meta}")

        tokens = shlex.split(raw)
        if not tokens:
            raise ValueError("El comando está vacío.")

        exe = Path(tokens[0]).name
        if exe not in ALLOWED_COMMANDS:
            raise PermissionError(f"Comando no permitido: {exe}")

        if exe == "git":
            if len(tokens) < 2 or tokens[1] not in ALLOWED_GIT_SUBCOMMANDS:
                sub = tokens[1] if len(tokens) > 1 else ""
                raise PermissionError(f"Subcomando git no permitido: {sub}")

        if exe in ("python", "python3"):
            if any(flag in BLOCKED_PYTHON_FLAGS for flag in tokens[1:]):
                raise PermissionError("La bandera -c no está permitida en terminal controlada.")
            tokens[0] = self._resolve_python()
        elif exe == "pytest":
            tokens = self._resolve_pytest() + tokens[1:]

        return tokens

    def run_command(self, command, approved=False, timeout=60):
        self.permissions.check("execute")
        if not approved:
            raise PermissionError("La ejecución de comandos requiere aprobación explícita.")

        tokens = self.validate_command(command)
        started = time.monotonic()

        run_env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        completed = subprocess.run(
            tokens,
            cwd=str(self.workspace),
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,
            env=run_env,
        )
        duration_ms = int((time.monotonic() - started) * 1000)

        self.logger.info(
            "Comando ejecutado (%s) -> rc=%d (%d ms)",
            tokens[0],
            completed.returncode,
            duration_ms,
        )

        return {
            "command": command,
            "returncode": completed.returncode,
            "stdout": completed.stdout,
            "stderr": completed.stderr,
            "duration_ms": duration_ms,
            "ok": completed.returncode == 0,
        }

    def run_tests(self, approved=False, target=None, timeout=120):
        self.permissions.check("execute")
        if not approved:
            raise PermissionError("Ejecutar pruebas requiere aprobación explícita.")

        if target:
            rel = Path(target)
            if rel.is_absolute() or ".." in rel.parts:
                raise PermissionError("Ruta de pruebas no permitida.")
            cmd = f"python -m unittest {shlex.quote(str(rel))} -v"
        elif (self.workspace / "tests").is_dir():
            cmd = "python -m unittest discover -s tests -v"
        else:
            cmd = "pytest -q"

        return self.run_command(cmd, approved=True, timeout=timeout)

    def analyze_code(self):
        self.permissions.check("read")
        issues = []
        checked = 0

        for path in sorted(self.workspace.rglob("*.py")):
            try:
                relative = path.relative_to(self.workspace)
            except ValueError:
                continue

            if any(part in IGNORED_DIRS for part in relative.parts):
                continue

            if path.is_symlink() or not path.is_file():
                continue

            checked += 1
            try:
                source = path.read_text(encoding="utf-8")
                ast.parse(source, filename=str(relative))
            except SyntaxError as error:
                issues.append({
                    "file": str(relative),
                    "line": error.lineno or 0,
                    "offset": error.offset or 0,
                    "message": error.msg,
                })
            except (UnicodeDecodeError, OSError) as error:
                issues.append({
                    "file": str(relative),
                    "line": 0,
                    "offset": 0,
                    "message": str(error),
                })

        self.logger.info("Análisis estático: %d archivos, %d problemas", checked, len(issues))
        return {
            "checked_files": checked,
            "issues": issues,
            "ok": len(issues) == 0,
        }

    def install_package(self, package_spec, approved=False, timeout=120):
        self.permissions.check("execute")
        if not approved:
            raise PermissionError("La instalación de dependencias requiere aprobación explícita.")

        spec = (package_spec or "").strip()
        if not spec or spec.startswith("-") or not PACKAGE_PATTERN.match(spec):
            raise ValueError(f"Especificación de paquete inválida o insegura: {spec}")

        python_bin = self._resolve_python()
        tokens = [python_bin, "-m", "pip", "install", spec]
        started = time.monotonic()

        completed = subprocess.run(
            tokens,
            cwd=str(self.workspace),
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,
        )
        duration_ms = int((time.monotonic() - started) * 1000)
        self.logger.info("pip install %s -> rc=%d", spec, completed.returncode)

        return {
            "command": f"pip install {spec}",
            "package": spec,
            "returncode": completed.returncode,
            "stdout": completed.stdout,
            "stderr": completed.stderr,
            "duration_ms": duration_ms,
            "ok": completed.returncode == 0,
        }
