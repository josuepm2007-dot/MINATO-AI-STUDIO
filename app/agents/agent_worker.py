from PySide6.QtCore import QThread, Signal

from app.agents.coder import CodingAgent
from app.agents.permissions import AgentPermissions
from app.agents.tools import AgentTools


class AgentWorker(QThread):
    completed = Signal(str)
    proposed = Signal(dict)
    tool_finished = Signal(dict)
    autonomous_finished = Signal(dict)
    failed = Signal(str)

    def __init__(self, workspace, task, provider, mode="analyze", payload=None, approved=False):
        super().__init__()
        self.workspace = workspace
        self.task = task
        self.provider = provider
        self.mode = mode
        self.payload = payload or {}
        self.approved = approved

    def run(self):
        try:
            if self.mode == "propose":
                agent = CodingAgent(self.workspace)
                result = agent.propose_changes(self.task, self.provider)
                self.proposed.emit(result)
            elif self.mode == "diagnose":
                agent = CodingAgent(self.workspace)
                result = agent.diagnose_and_fix(
                    self.payload.get("error_output", ""),
                    task=self.task,
                    provider=self.provider,
                )
                self.proposed.emit(result)
            elif self.mode == "autonomous":
                perms = AgentPermissions(read=True, write=self.approved, execute=self.approved)
                agent = CodingAgent(self.workspace, perms)
                result = agent.run_autonomous_cycle(
                    task=self.task,
                    provider=self.provider,
                    max_iterations=int(self.payload.get("max_iterations", 2)),
                    approved_write=self.approved,
                    approved_exec=self.approved,
                )
                self.autonomous_finished.emit(result)
            elif self.mode == "run_tests":
                perms = AgentPermissions(read=True, write=False, execute=self.approved)
                tools = AgentTools(self.workspace, perms)
                self.tool_finished.emit(tools.run_tests(approved=self.approved))
            elif self.mode == "run_command":
                perms = AgentPermissions(read=True, write=False, execute=self.approved)
                tools = AgentTools(self.workspace, perms)
                self.tool_finished.emit(
                    tools.run_command(self.payload.get("command", ""), approved=self.approved)
                )
            elif self.mode == "install_package":
                perms = AgentPermissions(read=True, write=False, execute=self.approved)
                tools = AgentTools(self.workspace, perms)
                self.tool_finished.emit(
                    tools.install_package(self.payload.get("package", ""), approved=self.approved)
                )
            else:
                agent = CodingAgent(self.workspace)
                result = agent.analyze(self.task, self.provider)
                self.completed.emit(result["response"])
        except Exception as error:
            self.failed.emit(str(error))
