from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QPushButton,
    QTextEdit, QMessageBox, QLineEdit, QHBoxLayout,
    QListWidget, QListWidgetItem, QInputDialog, QProgressBar
)

from app.agents.agent_worker import AgentWorker
from app.agents.coder import CodingAgent
from app.agents.tools import AgentTools
from app.workspace.rollback import RollbackManager


class AgentPanel(QWidget):

    def __init__(self, workspace_getter, provider_getter, on_workspace_changed=None):
        super().__init__()

        self.workspace_getter = workspace_getter
        self.provider_getter = provider_getter
        self.on_workspace_changed = on_workspace_changed

        self.worker = None
        self.agent = None
        self.pending_change = None
        self.proposed_changes = []
        self.last_tool_output = ""

        self.build_ui()

    def build_ui(self):
        layout = QVBoxLayout(self)

        layout.addWidget(QLabel("MINATO CODING AGENT"))

        self.task = QTextEdit()
        self.task.setPlaceholderText(
            "Describe qué quieres que el agente analice o modifique..."
        )
        self.task.setMaximumHeight(85)
        layout.addWidget(self.task)

        action_buttons = QHBoxLayout()

        self.run_button = QPushButton("ANALIZAR PROYECTO")
        self.run_button.clicked.connect(self.run_agent)
        action_buttons.addWidget(self.run_button)

        self.propose_button = QPushButton("PROPONER CAMBIOS (IA)")
        self.propose_button.setObjectName("primaryButton")
        self.propose_button.clicked.connect(self.propose_changes)
        action_buttons.addWidget(self.propose_button)

        self.diagnose_button = QPushButton("DIAGNOSTICAR Y CORREGIR")
        self.diagnose_button.clicked.connect(self.diagnose_and_fix)
        action_buttons.addWidget(self.diagnose_button)

        self.autonomous_button = QPushButton("CICLO AUTÓNOMO (TEST → FIX)")
        self.autonomous_button.setObjectName("primaryButton")
        self.autonomous_button.clicked.connect(self.run_autonomous_cycle)
        action_buttons.addWidget(self.autonomous_button)

        layout.addLayout(action_buttons)

        self.output = QTextEdit()
        self.output.setReadOnly(True)
        layout.addWidget(self.output)

        layout.addWidget(QLabel("HERRAMIENTAS CONTROLADAS DEL AGENTE"))

        cmd_row = QHBoxLayout()
        self.command_input = QLineEdit()
        self.command_input.setPlaceholderText(
            "Comando permitido (ej: python -m unittest, pytest, git status, ruff check .)"
        )
        cmd_row.addWidget(self.command_input, 3)

        self.exec_button = QPushButton("EJECUTAR")
        self.exec_button.clicked.connect(self.run_controlled_command)
        cmd_row.addWidget(self.exec_button)
        layout.addLayout(cmd_row)

        tools_row = QHBoxLayout()
        self.tests_button = QPushButton("EJECUTAR TESTS")
        self.tests_button.clicked.connect(self.run_project_tests)
        tools_row.addWidget(self.tests_button)

        self.lint_button = QPushButton("ANALIZAR SINTAXIS")
        self.lint_button.clicked.connect(self.analyze_syntax)
        tools_row.addWidget(self.lint_button)

        self.install_button = QPushButton("INSTALAR PAQUETE (.venv)")
        self.install_button.clicked.connect(self.install_dependency)
        tools_row.addWidget(self.install_button)
        layout.addLayout(tools_row)

        self.tool_output = QTextEdit()
        self.tool_output.setReadOnly(True)
        self.tool_output.setMaximumHeight(120)
        self.tool_output.setPlaceholderText("Salida de terminal controlada y pruebas...")
        layout.addWidget(self.tool_output)

        proposals_header = QHBoxLayout()
        proposals_header.addWidget(QLabel("PROPUESTAS GENERADAS POR EL AGENTE"))
        proposals_header.addStretch()
        self.apply_all_button = QPushButton("APROBAR Y APLICAR TODO")
        self.apply_all_button.setObjectName("primaryButton")
        self.apply_all_button.setEnabled(False)
        self.apply_all_button.clicked.connect(self.apply_all_proposals)
        proposals_header.addWidget(self.apply_all_button)
        layout.addLayout(proposals_header)

        self.proposals_list = QListWidget()
        self.proposals_list.setMaximumHeight(95)
        self.proposals_list.itemClicked.connect(self.load_proposal)
        layout.addWidget(self.proposals_list)

        layout.addWidget(QLabel("CAMBIOS DEL PROYECTO"))

        self.file_path = QLineEdit()
        self.file_path.setPlaceholderText(
            "Ruta relativa: app/main.py"
        )
        layout.addWidget(self.file_path)

        self.new_content = QTextEdit()
        self.new_content.setPlaceholderText(
            "Introduce aquí el nuevo contenido completo..."
        )
        layout.addWidget(self.new_content)

        buttons = QHBoxLayout()

        self.preview_button = QPushButton("GENERAR DIFF")
        self.preview_button.clicked.connect(self.preview_change)
        buttons.addWidget(self.preview_button)

        self.apply_button = QPushButton("APROBAR Y APLICAR")
        self.apply_button.setObjectName("primaryButton")
        self.apply_button.setEnabled(False)
        self.apply_button.clicked.connect(self.apply_change)
        buttons.addWidget(self.apply_button)

        layout.addLayout(buttons)

        layout.addWidget(QLabel("VISTA PREVIA DE MODIFICACIONES"))

        self.diff_output = QTextEdit()
        self.diff_output.setReadOnly(True)
        self.diff_output.setLineWrapMode(QTextEdit.NoWrap)
        layout.addWidget(self.diff_output)

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setVisible(False)
        layout.addWidget(self.progress)

        self.status = QLabel("MINATO AI STUDIO | LISTO")
        layout.addWidget(self.status)

        layout.addWidget(QLabel("HISTORIAL DE MODIFICACIONES"))

        history_buttons = QHBoxLayout()

        self.refresh_history_button = QPushButton("ACTUALIZAR HISTORIAL")
        self.refresh_history_button.clicked.connect(self.refresh_history)
        history_buttons.addWidget(self.refresh_history_button)

        self.restore_button = QPushButton("RESTAURAR BACKUP")
        self.restore_button.clicked.connect(self.restore_backup)
        history_buttons.addWidget(self.restore_button)

        layout.addLayout(history_buttons)

        self.history_list = QListWidget()
        layout.addWidget(self.history_list)

    def _set_busy(self, busy):
        enabled = not busy
        if hasattr(self, "progress"):
            self.progress.setVisible(busy)
        self.run_button.setEnabled(enabled)
        self.propose_button.setEnabled(enabled)
        self.diagnose_button.setEnabled(enabled)
        self.autonomous_button.setEnabled(enabled)
        self.exec_button.setEnabled(enabled)
        self.tests_button.setEnabled(enabled)
        self.install_button.setEnabled(enabled)

    def _start_worker(self, mode, payload=None, approved=False):
        if self.worker and self.worker.isRunning():
            return

        workspace = self.workspace_getter()
        task = self.task.toPlainText().strip()

        if not workspace:
            QMessageBox.warning(
                self, "MINATO", "Autoriza primero una carpeta."
            )
            return

        if mode in ("analyze", "propose") and not task:
            return

        self._set_busy(True)

        if mode == "propose":
            self.proposals_list.clear()
            self.proposed_changes = []
            self.apply_all_button.setEnabled(False)
            self.output.setPlainText("Generando propuesta de cambios...")
            self.status.setText("PROPONIENDO CAMBIOS...")
        elif mode == "diagnose":
            self.proposals_list.clear()
            self.proposed_changes = []
            self.apply_all_button.setEnabled(False)
            self.output.setPlainText("Diagnosticando errores y preparando corrección...")
            self.status.setText("DIAGNOSTICANDO...")
        elif mode == "autonomous":
            self.output.setPlainText("Ejecutando ciclo autónomo controlado (pruebas + parches)...")
            self.tool_output.setPlainText("Ciclo autónomo en ejecución...")
            self.status.setText("CICLO AUTÓNOMO EN CURSO...")
        elif mode in ("run_tests", "run_command", "install_package"):
            self.tool_output.setPlainText("Ejecutando en entorno controlado...")
            self.status.setText("EJECUTANDO HERRAMIENTA...")
        else:
            self.output.setPlainText("Analizando proyecto...")
            self.status.setText("ANALIZANDO...")

        self.worker = AgentWorker(
            workspace,
            task,
            self.provider_getter(),
            mode=mode,
            payload=payload,
            approved=approved,
        )

        self.worker.completed.connect(self.on_completed)
        self.worker.proposed.connect(self.on_proposed)
        self.worker.tool_finished.connect(self.on_tool_finished)
        self.worker.autonomous_finished.connect(self.on_autonomous_finished)
        self.worker.failed.connect(self.on_failed)
        self.worker.finished.connect(lambda: self._set_busy(False))

        self.worker.start()

    def run_agent(self):
        self._start_worker("analyze")

    def propose_changes(self):
        self._start_worker("propose")

    def diagnose_and_fix(self):
        err_text = self.last_tool_output.strip() or self.task.toPlainText().strip()
        if not err_text:
            QMessageBox.warning(
                self,
                "MINATO",
                "Ejecuta primero pruebas/análisis o describe el error en la tarea."
            )
            return
        self._start_worker("diagnose", payload={"error_output": err_text})

    def run_project_tests(self):
        workspace = self.workspace_getter()
        if not workspace:
            QMessageBox.warning(self, "MINATO", "Autoriza primero una carpeta.")
            return

        answer = QMessageBox.question(
            self,
            "AUTORIZAR PRUEBAS",
            "¿Ejecutar las pruebas del proyecto dentro del workspace?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes
        )
        if answer == QMessageBox.Yes:
            self._start_worker("run_tests", approved=True)

    def run_autonomous_cycle(self):
        if not self.workspace_getter():
            QMessageBox.warning(self, "MINATO", "Autoriza primero una carpeta.")
            return
        answer = QMessageBox.warning(
            self,
            "Autorizar ciclo autónomo",
            "El agente podrá:\n1. Proponer y aplicar parches atómicos (con backup previo).\n2. Ejecutar la suite de pruebas en entorno controlado.\n3. Reintentar correcciones hasta que pasen (máx. 2 iteraciones).\n\n¿Autorizar este ciclo controlado?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._start_worker("autonomous", payload={"max_iterations": 2}, approved=True)

    def run_controlled_command(self):
        workspace = self.workspace_getter()
        cmd = self.command_input.text().strip()
        if not workspace:
            QMessageBox.warning(self, "MINATO", "Autoriza primero una carpeta.")
            return
        if not cmd:
            return

        answer = QMessageBox.question(
            self,
            "AUTORIZAR COMANDO",
            f"¿Ejecutar comando controlado en el proyecto?\n\n{cmd}",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        if answer == QMessageBox.Yes:
            self._start_worker("run_command", payload={"command": cmd}, approved=True)

    def install_dependency(self):
        workspace = self.workspace_getter()
        if not workspace:
            QMessageBox.warning(self, "MINATO", "Autoriza primero una carpeta.")
            return

        pkg, ok = QInputDialog.getText(
            self,
            "Instalar dependencia (.venv)",
            "Nombre del paquete (ej: requests o pytest==8.3.0):"
        )
        if not ok or not pkg.strip():
            return

        pkg = pkg.strip()
        answer = QMessageBox.question(
            self,
            "AUTORIZAR INSTALACIÓN",
            f"¿Instalar '{pkg}' en el entorno virtual?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        if answer == QMessageBox.Yes:
            self._start_worker("install_package", payload={"package": pkg}, approved=True)

    def analyze_syntax(self):
        workspace = self.workspace_getter()
        if not workspace:
            QMessageBox.warning(self, "MINATO", "Autoriza primero una carpeta.")
            return

        try:
            tools = AgentTools(workspace)
            report = tools.analyze_code()
            if report["ok"]:
                text = f"Análisis sintáctico OK: {report['checked_files']} archivos Python verificados."
                self.status.setText("SINTAXIS OK")
            else:
                lines = [
                    f"Problemas detectados ({len(report['issues'])}/{report['checked_files']} archivos):"
                ]
                for issue in report["issues"]:
                    lines.append(
                        f"- {issue['file']}:{issue['line']}: {issue['message']}"
                    )
                text = "\n".join(lines)
                self.status.setText("ERRORES DE SINTAXIS DETECTADOS")

            self.last_tool_output = text
            self.tool_output.setPlainText(text)
        except Exception as error:
            self.on_failed(str(error))

    def on_tool_finished(self, result):
        rc = result.get("returncode", -1)
        duration = result.get("duration_ms", 0)
        cmd = result.get("command", "")
        stdout = (result.get("stdout") or "").strip()
        stderr = (result.get("stderr") or "").strip()

        parts = [f"$ {cmd} (rc={rc}, {duration} ms)"]
        if stdout:
            parts.append("STDOUT:\n" + stdout)
        if stderr:
            parts.append("STDERR:\n" + stderr)

        text = "\n\n".join(parts)
        self.last_tool_output = text
        self.tool_output.setPlainText(text)
        self.status.setText("HERRAMIENTA OK" if result.get("ok") else f"ERROR EN COMANDO (rc={rc})")

    def on_autonomous_finished(self, result):
        steps = result.get("steps", [])
        applied = result.get("applied", [])
        tests = result.get("final_tests", {})
        lines = [f"CICLO AUTÓNOMO FINALIZADO · TESTS: {'OK' if result.get('ok') else 'CON ERRORES'}"]
        lines.extend(f"- {step}" for step in steps)
        if applied:
            lines.append(f"\nArchivos modificados/creados ({len(applied)}):")
            lines.extend(f"  * {item.get('modified')} (backup: {item.get('backup')})" for item in applied)
        self.output.setPlainText("\n".join(lines))
        test_text = "\n".join(p for p in (tests.get("stdout", "").strip(), tests.get("stderr", "").strip()) if p)
        if test_text:
            self.last_tool_output = test_text
            self.tool_output.setPlainText(test_text)
        self.status.setText("CICLO AUTÓNOMO OK" if result.get("ok") else "CICLO AUTÓNOMO INCOMPLETO")
        if applied and self.on_workspace_changed:
            self.on_workspace_changed()

    def on_completed(self, result):
        self.output.setPlainText(str(result))
        self.status.setText("ANÁLISIS COMPLETADO")

    def on_proposed(self, result):
        summary = result.get("summary") or "Propuesta generada."
        provider = result.get("provider", "")
        model = result.get("model", "")
        changes = result.get("changes", [])

        header = f"[{provider} | {model}]" if model else f"[{provider}]"
        lines = [f"{header} {summary}", ""]

        self.proposals_list.clear()
        self.proposed_changes = list(changes)
        for item_data in changes:
            action = item_data.get("action", "modify").upper()
            path = item_data.get("path", "")
            reason = item_data.get("reason", "")
            mode = item_data.get("mode", "full")
            lines.append(f"- [{action} | {mode}] {path}: {reason}")
            item = QListWidgetItem(f"[{action}] {path} ({mode})")
            item.setData(Qt.ItemDataRole.UserRole, item_data)
            self.proposals_list.addItem(item)

        if not changes:
            lines.append("No se generaron cambios válidos sobre archivos del proyecto.")

        self.output.setPlainText("\n".join(lines))
        self.apply_all_button.setEnabled(bool(changes))
        self.status.setText(f"PROPUESTAS LISTAS: {len(changes)}")

        if changes:
            self.proposals_list.setCurrentRow(0)
            self.load_proposal(self.proposals_list.item(0))

    def load_proposal(self, item):
        if item is None:
            return

        data = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(data, dict):
            return

        self.file_path.setText(data.get("path", ""))
        self.new_content.setPlainText(data.get("content", ""))
        self.preview_change(action=data.get("action", "modify"))

    def apply_all_proposals(self):
        workspace = self.workspace_getter()
        if not workspace or not self.proposed_changes:
            return
        paths_preview = "\n".join(f"- [{c.get('action', 'modify').upper()}] {c.get('path')}" for c in self.proposed_changes)
        answer = QMessageBox.question(
            self,
            "AUTORIZACIÓN MULTI-ARCHIVO",
            f"¿Aplicar los {len(self.proposed_changes)} cambios propuestos?\n\n{paths_preview}\n\nCada modificación creará un backup previo en backups/.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            agent = CodingAgent(workspace)
            agent.permissions.grant("write")
            results = agent.apply_all_changes(self.proposed_changes, approved=True)
            QMessageBox.information(self, "MINATO", f"Se aplicaron correctamente {len(results)} archivo(s).")
            self.proposed_changes = []
            self.apply_all_button.setEnabled(False)
            self.pending_change = None
            self.apply_button.setEnabled(False)
            self.status.setText(f"APLICADOS {len(results)} ARCHIVO(S)")
            if self.on_workspace_changed:
                self.on_workspace_changed()
        except Exception as error:
            QMessageBox.critical(self, "ERROR MULTI-ARCHIVO", str(error))

    def on_failed(self, error):
        self.output.setPlainText("ERROR:\n" + str(error))
        self.tool_output.setPlainText("ERROR:\n" + str(error))
        self.status.setText("ERROR")

    def refresh_history(self):
        workspace = self.workspace_getter()

        self.history_list.clear()

        if not workspace:
            QMessageBox.warning(
                self, "MINATO", "Autoriza primero una carpeta."
            )
            return

        try:
            self.rollback_manager = RollbackManager(workspace)

            for record in self.rollback_manager.list_backups():
                label = (
                    f"{record['timestamp']} | "
                    f"{record['relative_path']} | "
                    f"{record['size']} bytes"
                )
                item = QListWidgetItem(label)
                item.setData(256, record["path"])
                self.history_list.addItem(item)

            self.status.setText(
                f"BACKUPS ENCONTRADOS: {self.history_list.count()}"
            )

        except Exception as error:
            QMessageBox.critical(self, "HISTORIAL", str(error))

    def restore_backup(self):
        item = self.history_list.currentItem()

        if item is None:
            QMessageBox.warning(
                self, "MINATO", "Selecciona un backup."
            )
            return

        workspace = self.workspace_getter()
        if not workspace:
            return

        backup_path = item.data(256)

        answer = QMessageBox.question(
            self,
            "RESTAURAR BACKUP",
            "¿Restaurar esta versión?\n\n"
            "El archivo actual será respaldado antes de restaurarlo.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if answer != QMessageBox.Yes:
            return

        try:
            manager = RollbackManager(workspace)
            result = manager.restore(backup_path, approved=True)

            QMessageBox.information(
                self,
                "MINATO",
                "Restauración completada.\n\n"
                f"Archivo: {result['restored']}\n"
                f"Copia de seguridad: {result['safety_backup']}"
            )

            self.refresh_history()
            if self.on_workspace_changed:
                self.on_workspace_changed()

        except Exception as error:
            QMessageBox.critical(self, "ERROR AL RESTAURAR", str(error))

    def preview_change(self, checked=False, action=None):
        workspace = self.workspace_getter()
        relative_path = self.file_path.text().strip()
        content = self.new_content.toPlainText()

        self.pending_change = None
        self.agent = None
        self.apply_button.setEnabled(False)
        self.diff_output.clear()

        if not workspace or not relative_path:
            QMessageBox.warning(
                self, "MINATO",
                "Selecciona un proyecto y un archivo."
            )
            return

        try:
            self.agent = CodingAgent(workspace)
            target = self.agent.safe_path(relative_path)

            if action == "create" or not target.exists():
                change = self.agent.prepare_creation(relative_path, content)
            else:
                change = self.agent.prepare_change(relative_path, content)

            diff = self.agent.preview_change(change)

            if not diff:
                self.diff_output.setPlainText(
                    "No existen diferencias."
                )
                self.status.setText("SIN CAMBIOS")
                self.pending_change = None
                return

            self.pending_change = change

            self.diff_output.setPlainText("".join(diff))
            self.apply_button.setEnabled(True)

            self.status.setText("CAMBIOS PREPARADOS")

        except Exception as error:
            self.agent = None
            self.pending_change = None

            QMessageBox.critical(
                self, "ERROR AL GENERAR DIFF", str(error)
            )

    def apply_change(self):
        if not self.agent or not self.pending_change:
            return

        relative_path = self.pending_change["path"]
        action = self.pending_change.get("action", "modify")
        action_text = "crear" if action == "create" else "modificar"

        answer = QMessageBox.question(
            self,
            "AUTORIZACIÓN MINATO",
            f"¿Deseas {action_text} este archivo?\n\n"
            f"{relative_path}\n\n"
            "Se aplicará de forma atómica con respaldo previo si existe.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if answer != QMessageBox.Yes:
            return

        self.apply_button.setEnabled(False)

        try:
            self.agent.permissions.grant("write")

            result = self.agent.apply_change(
                self.pending_change,
                approved=True
            )

            backup_line = f"Backup: {result['backup']}" if result.get("backup") else "Archivo nuevo creado."
            QMessageBox.information(
                self,
                "MINATO",
                "Operación aplicada correctamente.\n\n"
                f"Archivo: {result['modified']}\n"
                f"{backup_line}"
            )

            self.status.setText("MODIFICACIÓN APLICADA")
            self.diff_output.append(
                "\n\n--- MODIFICACIÓN APLICADA ---"
            )

            self.pending_change = None
            self.agent = None
            if self.on_workspace_changed:
                self.on_workspace_changed()

        except Exception as error:
            QMessageBox.critical(
                self, "ERROR AL APLICAR", str(error)
            )

            self.status.setText("MODIFICACIÓN RECHAZADA")

            self.apply_button.setEnabled(
                self.pending_change is not None
            )
