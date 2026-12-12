from PySide6.QtCore import QThread, Signal
from app.agents.coder import CodingAgent


class AgentWorker(QThread):
    completed = Signal(str)
    failed = Signal(str)

    def __init__(self, workspace, task, provider):
        super().__init__()
        self.workspace = workspace
        self.task = task
        self.provider = provider

    def run(self):
        try:
            agent = CodingAgent(self.workspace)
            result = agent.analyze(self.task, self.provider)
            self.completed.emit(result["response"])
        except Exception as error:
            self.failed.emit(str(error))
