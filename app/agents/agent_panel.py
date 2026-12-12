from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QPushButton,
    QTextEdit, QMessageBox, QLineEdit, QHBoxLayout,
    QListWidget, QListWidgetItem
)

from app.agents.agent_worker import AgentWorker
from app.agents.coder import CodingAgent
from app.workspace.rollback import RollbackManager


class AgentPanel(QWidget):

    def __init__(self, workspace_getter, provider_getter):
        super().__init__()

        self.workspace_getter = workspace_getter
        self.provider_getter = provider_getter

        self.worker = None
        self.agent = None
        self.pending_change = None

        self.build_ui()

    def build_ui(self):
        layout = QVBoxLayout(self)

        layout.addWidget(QLabel("MINATO CODING AGENT"))

        self.task = QTextEdit()
        self.task.setPlaceholderText(
            "Describe qué quieres que el agente analice..."
        )
        self.task.setMaximumHeight(100)
        layout.addWidget(self.task)

        self.run_button = QPushButton("ANALIZAR PROYECTO")
        self.run_button.clicked.connect(self.run_agent)
        layout.addWidget(self.run_button)

        self.output = QTextEdit()
        self.output.setReadOnly(True)
        layout.addWidget(self.output)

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
        self.apply_button.setEnabled(False)
        self.apply_button.clicked.connect(self.apply_change)
        buttons.addWidget(self.apply_button)

        layout.addLayout(buttons)

        layout.addWidget(QLabel("VISTA PREVIA DE MODIFICACIONES"))

        self.diff_output = QTextEdit()
        self.diff_output.setReadOnly(True)
        self.diff_output.setLineWrapMode(QTextEdit.NoWrap)
        layout.addWidget(self.diff_output)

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

    # ---------------------------------
    # ANALIZAR PROYECTO
    # ---------------------------------

    def run_agent(self):
        workspace = self.workspace_getter()
        task = self.task.toPlainText().strip()

        if not workspace:
            QMessageBox.warning(
                self, "MINATO", "Autoriza primero una carpeta."
            )
            return

        if not task:
            return

        self.run_button.setEnabled(False)
        self.output.setPlainText("Analizando proyecto...")
        self.status.setText("ANALIZANDO...")

        self.worker = AgentWorker(
            workspace,
            task,
            self.provider_getter()
        )

        self.worker.completed.connect(self.on_completed)
        self.worker.failed.connect(self.on_failed)
        self.worker.finished.connect(
            lambda: self.run_button.setEnabled(True)
        )

        self.worker.start()

    def on_completed(self, result):
        self.output.setPlainText(str(result))
        self.status.setText("ANÁLISIS COMPLETADO")

    def on_failed(self, error):
        self.output.setPlainText("ERROR:\n" + str(error))
        self.status.setText("ERROR")

    # ---------------------------------
    # PREPARAR MODIFICACIÓN
    # ---------------------------------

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

        except Exception as error:
            QMessageBox.critical(self, "ERROR AL RESTAURAR", str(error))

    def preview_change(self):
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

            change = self.agent.prepare_change(
                relative_path,
                content
            )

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

    # ---------------------------------
    # APROBAR Y APLICAR
    # ---------------------------------

    def apply_change(self):
        if not self.agent or not self.pending_change:
            return

        relative_path = self.pending_change["path"]

        answer = QMessageBox.question(
            self,
            "AUTORIZACIÓN MINATO",
            f"¿Deseas modificar este archivo?\n\n"
            f"{relative_path}\n\n"
            "Se creará una copia de seguridad antes de modificarlo.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if answer != QMessageBox.Yes:
            return

        self.apply_button.setEnabled(False)

        try:
            # El permiso de escritura se concede
            # únicamente para esta operación.
            self.agent.permissions.grant("write")

            result = self.agent.apply_change(
                self.pending_change,
                approved=True
            )

            QMessageBox.information(
                self,
                "MINATO",
                "Modificación aplicada correctamente.\n\n"
                f"Archivo: {result['modified']}\n"
                f"Backup: {result['backup']}"
            )

            self.status.setText("MODIFICACIÓN APLICADA")
            self.diff_output.append(
                "\n\n--- MODIFICACIÓN APLICADA ---"
            )

            self.pending_change = None
            self.agent = None

        except Exception as error:
            QMessageBox.critical(
                self, "ERROR AL APLICAR", str(error)
            )

            self.status.setText("MODIFICACIÓN RECHAZADA")

            self.apply_button.setEnabled(
                self.pending_change is not None
            )


