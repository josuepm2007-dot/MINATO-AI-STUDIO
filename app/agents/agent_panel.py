from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QTextEdit, QComboBox, QMessageBox
)

from app.agents.agent_worker import AgentWorker


class AgentPanel(QWidget):

    def __init__(self, workspace_getter, provider_getter):
        super().__init__()

        self.workspace_getter = workspace_getter
        self.provider_getter = provider_getter
        self.worker = None

        layout = QVBoxLayout(self)

        layout.addWidget(QLabel("MINATO CODING AGENT"))

        self.task = QTextEdit()
        self.task.setPlaceholderText(
            "Describe qué quieres que el agente analice..."
        )
        self.task.setMaximumHeight(120)
        layout.addWidget(self.task)

        self.output = QTextEdit()
        self.output.setReadOnly(True)
        layout.addWidget(self.output)

        self.run_button = QPushButton("ANALIZAR PROYECTO")
        self.run_button.clicked.connect(self.run_agent)
        layout.addWidget(self.run_button)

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
        self.output.setPlainText(result)

    def on_failed(self, error):
        self.output.setPlainText("ERROR:\n" + error)
