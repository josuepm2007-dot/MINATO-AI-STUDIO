import shutil
from datetime import datetime
from pathlib import Path

from app.core.logger import get_logger


ROOT = Path(__file__).resolve().parents[2]
BACKUPS = ROOT / "backups"


class RollbackManager:

    def __init__(self, workspace):
        self.workspace = Path(workspace).resolve()

        self.logger = get_logger("Rollback")
        if not self.workspace.is_dir():
            raise ValueError("El proyecto no existe.")

    def list_backups(self):
        if not BACKUPS.exists():
            return []

        records = []

        for backup in BACKUPS.rglob("*"):
            if not backup.is_file() or backup.is_symlink():
                continue

            try:
                relative = backup.relative_to(BACKUPS)
                if len(relative.parts) < 2:
                    continue

                records.append({
                    "path": str(backup),
                    "relative_path": str(Path(*relative.parts[1:])),
                    "timestamp": relative.parts[0],
                    "size": backup.stat().st_size
                })
            except OSError:
                continue

        return sorted(
            records,
            key=lambda item: item["timestamp"],
            reverse=True
        )

    def restore(self, backup, approved=False):
        if not approved:
            raise PermissionError("Restauración no autorizada.")

        backup = Path(backup)

        if backup.is_symlink():
            raise PermissionError("Backup no autorizado.")

        backup = backup.resolve()
        backup_root = BACKUPS.resolve()

        if not backup.is_relative_to(backup_root):
            raise PermissionError("Backup fuera del directorio autorizado.")

        if not backup.is_file():
            raise FileNotFoundError("Backup inexistente.")

        relative = backup.relative_to(backup_root)

        if len(relative.parts) < 2:
            raise ValueError("Ruta de backup inválida.")

        relative_target = Path(*relative.parts[1:])

        if relative_target.is_absolute() or ".." in relative_target.parts:
            raise PermissionError("Ruta de destino inválida.")

        target = self.workspace / relative_target

        current = self.workspace
        for part in relative_target.parts:
            current = current / part
            if current.is_symlink():
                raise PermissionError("Destino con enlace simbólico.")

        target = target.resolve()

        if not target.is_relative_to(self.workspace):
            raise PermissionError("Destino fuera del proyecto.")

        if not target.is_file():
            raise FileNotFoundError("El archivo que se restaurará no existe.")

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        safety_backup = (
            BACKUPS / f"before-restore-{timestamp}" / relative_target
        )
        safety_backup.parent.mkdir(parents=True, exist_ok=True)

        temporary = target.with_name(target.name + ".minato-restore-tmp")

        try:
            shutil.copy2(target, safety_backup)
            shutil.copy2(backup, temporary)
            temporary.replace(target)
        except Exception:
            temporary.unlink(missing_ok=True)
            raise

        self.logger.info("Backup restaurado: %s -> %s", backup.name, relative_target)
        return {
            "restored": str(target),
            "safety_backup": str(safety_backup)
        }
