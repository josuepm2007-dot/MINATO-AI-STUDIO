from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QPushButton,
    QTextEdit, QMessageBox, QLineEdit
)

from app.agents.agent_worker import AgentWorker
from app.agents.coder import CodingAgent


class AgentPanel(QWidget):

    def __init__(self, workspace_getter, provider_getter):
        super().__init__()

        self.workspace_getter = workspace_getter
        self.provider_getter = provider_getter
        self.worker = None
        self.pending_change = None

        layout = QVBoxLayout(self)

        layout.addWidget(QLabel("MINATO CODING AGENT"))

        self.task = QTextEdit()
        self.task.setPlaceholderText("Describe qué quieres analizar...")
        self.task.setMaximumHeight(120)
        layout.addWidget(self.task)

        self.output = QTextEdit()
        self.output.setReadOnly(True)
        layout.addWidget(self.output)

        self.run_button = QPushButton("ANALIZAR PROYECTO")
        self.run_button.clicked.connect(self.run_agent)
        layout.addWidget(self.run_button)

        layout.addWidget(QLabel("REVISIÓN DE CAMBIOS"))

        self.file_path = QLineEdit()
        self.file_path.setPlaceholderText("Ruta relativa del archivo")
        layout.addWidget(self.file_path)

        self.new_content = QTextEdit()
        self.new_content.setPlaceholderText("Nuevo contenido del archivo...")
        layout.addWidget(self.new_content)

        self.preview_button = QPushButton("GENERAR DIFF")
        self.preview_button.clicked.connect(self.preview_change)
        layout.addWidget(self.preview_button)

        self.diff_output = QTextEdit()
        self.diff_output.setReadOnly(True)
        layout.addWidget(self.diff_output)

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

        self.worker = AgentWorker(
            workspace, task, self.provider_getter()
        )

        self.worker.completed.connect(self.on_completed)
        self.worker.failed.connect(self.on_failed)
        self.worker.finished.connect(
            lambda: self.run_button.setEnabled(True)
        )

        self.worker.start()

    def preview_change(self):
        workspace = self.workspace_getter()
        relative_path = self.file_path.text().strip()
        content = self.new_content.toPlainText()

        if not workspace or not relative_path:
            QMessageBox.warning(
                self, "MINATO", "Selecciona un proyecto y un archivo."
            )
            return

        try:
            agent = CodingAgent(workspace)

            change = agent.prepare_change(relative_path, content)
            diff = agent.preview_change(change)

            self.pending_change = change

            self.diff_output.setPlainText(
                "".join(diff) if diff else "No hay diferencias."
            )

        except Exception as error:
            self.pending_change = None
            QMessageBox.critical(self, "MINATO", str(error))

    def on_completed(self, result):
        self.output.setPlainText(str(result))

    def on_failed(self, error):
        self.output.setPlainText("ERROR:\n" + error)
