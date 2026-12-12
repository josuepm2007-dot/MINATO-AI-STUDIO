import shutil
from pathlib import Path
from datetime import datetime


ROOT = Path(__file__).resolve().parents[2]
BACKUPS = ROOT / "backups"


class RollbackManager:

    def __init__(self, workspace):
        self.workspace = Path(workspace).resolve()

    def list_backups(self):
        if not BACKUPS.exists():
            return []

        return sorted(
            [p for p in BACKUPS.rglob("*") if p.is_file()],
            key=lambda p: p.stat().st_mtime,
            reverse=True
        )

    def restore(self, backup, approved=False):
        backup = Path(backup).resolve()

        if not approved:
            raise PermissionError("Restauración no autorizada.")

        if not backup.is_relative_to(BACKUPS.resolve()):
            raise PermissionError("Backup no autorizado.")

        if not backup.is_file():
            raise FileNotFoundError("Backup inexistente.")

        relative = backup.relative_to(BACKUPS)
        parts = relative.parts

        if len(parts) < 2 or parts[0] == "_before_restore":
            raise ValueError("Ruta de backup inválida.")

        target = (self.workspace / Path(*parts[1:])).resolve()

        if not target.is_relative_to(self.workspace):
            raise PermissionError("Destino fuera del proyecto.")

        target.parent.mkdir(parents=True, exist_ok=True)

        if target.exists():
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            safety = BACKUPS / "_before_restore" / timestamp / Path(*parts[1:])
            safety.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, safety)

        temporary = target.with_name(target.name + ".restore-tmp")

        try:
            shutil.copy2(backup, temporary)
            temporary.replace(target)
        except Exception:
            temporary.unlink(missing_ok=True)
            raise

        return str(target)
