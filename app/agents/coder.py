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

        fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, re.DOTALL)
        candidate = fenced.group(1) if fenced else raw

        if not candidate.startswith("{"):
            start = candidate.find("{")
            end = candidate.rfind("}")
            if start != -1 and end > start:
                candidate = candidate[start:end + 1]

        return json.loads(candidate)

    @staticmethod
    def apply_edits_to_text(original_text, edits):
        if not isinstance(edits, list) or not edits:
            raise ValueError("La lista de bloques 'edits' está vacía.")
        updated = original_text
        for idx, edit in enumerate(edits):
            if not isinstance(edit, dict):
                raise ValueError(f"Bloque edit #{idx + 1} inválido.")
            search = edit.get("search")
            replace = edit.get("replace")
            if not isinstance(search, str) or not search or not isinstance(replace, str):
                raise ValueError(f"Bloque edit #{idx + 1} requiere 'search' y 'replace' de texto.")
            count = updated.count(search)
            if count == 0:
                raise ValueError(f"Bloque search #{idx + 1} no encontrado en el archivo.")
            if count > 1:
                raise ValueError(f"Bloque search #{idx + 1} es ambiguo ({count} coincidencias).")
            updated = updated.replace(search, replace, 1)
        return updated

    def _validate_proposed_items(self, raw_changes):
        validated = []
        for item in raw_changes:
            if not isinstance(item, dict):
                continue

            rel_path = str(item.get("path", "")).strip()
            action = str(item.get("action", "modify")).strip().lower()
            reason = str(item.get("reason", "")).strip()
            edits = item.get("edits")
            content = item.get("content")

            if not rel_path:
                continue

            target = self.safe_path(rel_path)

            if action == "create" and not target.exists():
                if not isinstance(content, str):
                    continue
                validated.append({
                    "path": rel_path,
                    "action": "create",
                    "reason": reason,
                    "content": content,
                    "mode": "full",
                })
                continue

            if not target.is_file():
                continue

            resolved_content = None
            mode = "full"
            if isinstance(edits, list) and edits:
                try:
                    original_text = target.read_text(encoding="utf-8")
                    resolved_content = self.apply_edits_to_text(original_text, edits)
                    mode = f"patch ({len(edits)} bloque(s))"
                except (ValueError, UnicodeDecodeError, OSError) as err:
                    self.logger.warning("No se pudo aplicar patch en %s: %s", rel_path, err)

            if resolved_content is None and isinstance(content, str):
                resolved_content = content
                mode = "full"

            if resolved_content is None:
                continue

            validated.append({
                "path": rel_path,
                "action": "modify",
                "reason": reason,
                "content": resolved_content,
                "mode": mode,
            })

        return validated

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
      "edits": [
        {
          "search": "fragmento exacto existente y único en el archivo",
          "replace": "fragmento de reemplazo"
        }
      ]
    }
  ]
}
Reglas:
- Para modificar archivos existentes prefiere "edits" (bloques exactos "search"/"replace") en vez de reescribir archivos grandes; también puedes usar "content" completo para archivos nuevos ("action": "create") o pequeños.
- Usa únicamente rutas relativas dentro del proyecto (sin '..' ni rutas absolutas).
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

        validated = self._validate_proposed_items(raw_changes)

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
      "edits": [
        {
          "search": "fragmento exacto existente",
          "replace": "fragmento corregido"
        }
      ]
    }
  ]
}
Reglas:
- No inventes archivos ni funciones.
- Usa únicamente rutas relativas dentro del proyecto.
- Prefiere "edits" precisos o "content" completo si es archivo nuevo o pequeño.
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

        validated = self._validate_proposed_items(raw_changes)

        self.logger.info("Diagnóstico asistido completado (%d correcciones)", len(validated))
        return {
            "summary": str(parsed.get("summary", "")).strip(),
            "provider": result.get("provider", ""),
            "model": result.get("model", ""),
            "static_analysis": static_report,
            "changes": validated,
        }

    def apply_all_changes(self, proposed_changes, approved=False):
        self.permissions.check("write")
        if not approved:
            raise PermissionError("Se necesita autorización explícita para aplicar múltiples cambios.")
        if not isinstance(proposed_changes, list) or not proposed_changes:
            raise ValueError("No hay cambios propuestos para aplicar.")

        prepared = []
        for item in proposed_changes:
            rel_path = item.get("path", "")
            action = item.get("action", "modify")
            content = item.get("content", "")
            if action == "create":
                change = self.prepare_creation(rel_path, content)
            else:
                change = self.prepare_change(rel_path, content)
            diff = self.preview_change(change)
            if diff:
                prepared.append(change)

        results = []
        for change in prepared:
            results.append(self.apply_change(change, approved=True))
        return results

    def run_autonomous_cycle(
        self,
        task="",
        provider=None,
        max_iterations=2,
        approved_write=False,
        approved_exec=False,
    ):
        self.permissions.check("read")
        self.permissions.check("execute")
        self.permissions.check("write")
        if not (approved_write and approved_exec):
            raise PermissionError(
                "El ciclo autónomo requiere aprobación explícita de ejecución y escritura."
            )

        tools = AgentTools(self.workspace, self.permissions)
        steps = []
        applied = []

        if task.strip():
            proposal = self.propose_changes(task, provider=provider)
            steps.append({
                "stage": "propose",
                "summary": proposal.get("summary", ""),
                "changes_count": len(proposal.get("changes", [])),
            })
            if proposal.get("changes"):
                batch = self.apply_all_changes(proposal["changes"], approved=True)
                applied.extend(batch)
                steps.append({"stage": "apply_proposal", "applied": len(batch)})

        test_result = tools.run_tests(approved=True)
        steps.append({
            "stage": "tests",
            "iteration": 0,
            "ok": test_result["ok"],
            "returncode": test_result["returncode"],
        })

        iteration = 0
        while not test_result["ok"] and iteration < max_iterations:
            iteration += 1
            error_blob = (test_result.get("stdout", "") + "\n" + test_result.get("stderr", "")).strip()
            diagnosis = self.diagnose_and_fix(error_blob, task=task, provider=provider)
            steps.append({
                "stage": "diagnose",
                "iteration": iteration,
                "summary": diagnosis.get("summary", ""),
                "changes_count": len(diagnosis.get("changes", [])),
            })
            if not diagnosis.get("changes"):
                break
            batch = self.apply_all_changes(diagnosis["changes"], approved=True)
            applied.extend(batch)
            steps.append({"stage": "apply_fix", "iteration": iteration, "applied": len(batch)})
            test_result = tools.run_tests(approved=True)
            steps.append({
                "stage": "tests",
                "iteration": iteration,
                "ok": test_result["ok"],
                "returncode": test_result["returncode"],
            })

        return {
            "ok": test_result["ok"],
            "steps": steps,
            "applied": applied,
            "final_tests": test_result,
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
