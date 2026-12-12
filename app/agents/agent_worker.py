from PySide6.QtCore import QThread, Signal
from app.agents.coder import CodingAgent


class AgentWorker(QThread):
    completed = Signal(str)
    proposed = Signal(dict)
    failed = Signal(str)

    def __init__(self, workspace, task, provider, mode="analyze"):
        super().__init__()
        self.workspace = workspace
        self.task = task
        self.provider = provider
        self.mode = mode

    def run(self):
        try:
            agent = CodingAgent(self.workspace)
            if self.mode == "propose":
                result = agent.propose_changes(self.task, self.provider)
                self.proposed.emit(result)
            else:
                result = agent.analyze(self.task, self.provider)
                self.completed.emit(result["response"])
        except Exception as error:
            self.failed.emit(str(error))
