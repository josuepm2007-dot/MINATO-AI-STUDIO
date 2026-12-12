import re
import sys
from pathlib import Path

ROOT_DIR = str(Path(__file__).resolve().parent.parent)
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QKeySequence, QShortcut, QTextCursor
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QTextEdit, QLineEdit, QTabWidget,
    QListWidget, QListWidgetItem, QMessageBox, QFileDialog, QComboBox, QInputDialog,
    QSplitter, QProgressBar, QTreeWidget, QTreeWidgetItem
)

from app.agents.agent_panel import AgentPanel
from app.agents.permissions import AgentPermissions
from app.agents.tools import AgentTools
from app.core.conversations import ConversationManager
from app.core.router import AIRouter
from app.core.settings import PATHS, load_json as load_config_json
from app.providers.provider_manager import ProviderManager
from app.ui.code_editor import CodeEditor
from app.ui.markdown_renderer import extract_code_blocks, markdown_to_html
from app.ui.theme import MINATO_DARK_THEME
from app.workspace.manager import WorkspaceManager
from app.workspace.rollback import RollbackManager

for _folder in (PATHS["config"], PATHS["data"], PATHS["backups"], PATHS["logs"]):
    _folder.mkdir(parents=True, exist_ok=True)

DATABASE = PATHS["data"] / "minato.db"

DEFAULT_PROVIDERS = {
    "OpenAI": {
        "url": "https://api.openai.com/v1/chat/completions",
        "model": "gpt-4o-mini",
        "key": ""
    },
    "DeepSeek": {
        "url": "https://api.deepseek.com/chat/completions",
        "model": "deepseek-chat",
        "key": ""
    },
    "Groq": {
        "url": "https://api.groq.com/openai/v1/chat/completions",
        "model": "llama-3.3-70b-versatile",
        "key": ""
    },
    "OpenRouter": {
        "url": "https://openrouter.ai/api/v1/chat/completions",
        "model": "openai/gpt-4o-mini",
        "key": ""
    }
}


def _load_providers():
    loaded = load_config_json("providers.json", None)
    if isinstance(loaded, dict) and loaded:
        return loaded
    return {k: v.copy() for k, v in DEFAULT_PROVIDERS.items()}


providers = _load_providers()


class AIStreamWorker(QThread):
    started_stream = Signal(int, str, str)
    chunk_received = Signal(int, str)
    finished_response = Signal(int, str, str, str)
    failed = Signal(int, str)

    def __init__(self, conversation_id, provider, messages):
        super().__init__()
        self.conversation_id = conversation_id
        self.provider = provider
        self.messages = messages

    def run(self):
        try:
            router = AIRouter()
            for event in router.ask_stream(self.messages, preferred=self.provider):
                etype = event.get("event")
                if etype == "start":
                    self.started_stream.emit(self.conversation_id, event.get("provider", ""), event.get("model", ""))
                elif etype == "chunk":
                    self.chunk_received.emit(self.conversation_id, event.get("delta", ""))
                elif etype == "done":
                    self.finished_response.emit(self.conversation_id, event.get("response", ""), event.get("provider", ""), event.get("model", ""))
        except Exception as error:
            self.failed.emit(self.conversation_id, str(error))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("MINATO AI STUDIO")
        self.resize(1250, 800)

        self.workspace_manager = WorkspaceManager()
        self.conversations = ConversationManager(DATABASE)
        self.current_conversation_id = self.conversations.ensure_default_conversation()
        self.router = AIRouter()
        self.current_file = None
        self.worker = None
        self._chat_html_blocks = []
        self._streaming_buffer = []
        self._streaming_header = ""
        self.last_code_block = ""

        self.setStyleSheet(MINATO_DARK_THEME)

        self.build_ui()

    def build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)

        main = QVBoxLayout(central)
        main.setContentsMargins(14, 12, 14, 10)
        main.setSpacing(10)

        header = QHBoxLayout()

        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title = QLabel("MINATO AI STUDIO")
        title.setObjectName("headerTitle")
        subtitle = QLabel("MULTI-AGENT INTELLIGENCE ENVIRONMENT")
        subtitle.setObjectName("headerSubtitle")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)

        self.provider_badge = QLabel("IA: comprobando...")
        self.provider_badge.setObjectName("statusBadge")

        self.workspace_badge = QLabel("Proyecto: sin autorizar")
        self.workspace_badge.setObjectName("statusBadge")

        header.addLayout(title_box)
        header.addStretch()
        header.addWidget(self.provider_badge)
        header.addWidget(self.workspace_badge)

        main.addLayout(header)

        self.loading_bar = QProgressBar()
        self.loading_bar.setRange(0, 0)
        self.loading_bar.setVisible(False)
        main.addWidget(self.loading_bar)

        self.tabs = QTabWidget()
        main.addWidget(self.tabs)

        self.build_chat()
        self.tabs.addTab(self.build_agent_tab(), "AGENTE")
        self.build_workspace()
        self.build_providers()
        self.tabs.addTab(self.build_rollback_tab(), "RESTAURACIÓN")
        self.build_settings()

        self.update_status_indicators()

    def update_status_indicators(self):
        if hasattr(self, "provider_badge"):
            available = self.router.available_providers()
            if available:
                self.provider_badge.setText(
                    f"IA: {len(available)} activo(s) · {available[0]}"
                )
            else:
                self.provider_badge.setText("IA: sin proveedores activos")

        if hasattr(self, "workspace_badge"):
            active = self.workspace_manager.get_active_path()
            if active:
                self.workspace_badge.setText(f"Proyecto: {Path(active).name}")
            else:
                self.workspace_badge.setText("Proyecto: sin autorizar")

    # CHAT

    def build_chat(self):
        page = QWidget()
        root = QHBoxLayout(page)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        sidebar_widget = QWidget()
        sidebar = QVBoxLayout(sidebar_widget)
        sidebar.addWidget(QLabel("CONVERSACIONES"))

        self.conversation_list = QListWidget()
        self.conversation_list.setMinimumWidth(220)
        self.conversation_list.setMaximumWidth(270)
        self.conversation_list.itemClicked.connect(self.on_conversation_clicked)
        sidebar.addWidget(self.conversation_list)

        conv_buttons = QHBoxLayout()

        self.new_conv_button = QPushButton("Nueva")
        self.new_conv_button.clicked.connect(self.create_conversation)

        self.rename_conv_button = QPushButton("Renombrar")
        self.rename_conv_button.clicked.connect(self.rename_conversation)

        self.delete_conv_button = QPushButton("Eliminar")
        self.delete_conv_button.setObjectName("dangerButton")
        self.delete_conv_button.clicked.connect(self.delete_conversation)

        conv_buttons.addWidget(self.new_conv_button)
        conv_buttons.addWidget(self.rename_conv_button)
        conv_buttons.addWidget(self.delete_conv_button)
        sidebar.addLayout(conv_buttons)

        chat_widget = QWidget()
        chat_area = QVBoxLayout(chat_widget)

        top = QHBoxLayout()

        self.provider_combo = QComboBox()
        self.refresh_provider_combo()

        self.conversation_title_label = QLabel("CONVERSACIÓN")
        self.conversation_title_label.setStyleSheet(
            "font-weight:bold;color:#a78bfa;"
        )

        self.attach_file_button = QPushButton("ADJUNTAR @ARCHIVO")
        self.attach_file_button.clicked.connect(self.attach_workspace_file)
        self.copy_code_button = QPushButton("COPIAR ÚLTIMO CÓDIGO")
        self.copy_code_button.setEnabled(False)
        self.copy_code_button.clicked.connect(self.copy_last_code_block)
        top.addWidget(self.conversation_title_label)
        top.addStretch()
        top.addWidget(self.attach_file_button)
        top.addWidget(self.copy_code_button)
        top.addWidget(QLabel("Proveedor:"))
        top.addWidget(self.provider_combo)

        chat_area.addLayout(top)

        self.chat_display = QTextEdit()
        self.chat_display.setReadOnly(True)
        chat_area.addWidget(self.chat_display)

        self.input = QTextEdit()
        self.input.setPlaceholderText("Escribe tu mensaje... Usa @ruta/archivo.py para adjuntar contexto (Ctrl+Enter para enviar)")
        self.input.setMaximumHeight(110)
        chat_area.addWidget(self.input)

        self.send_button = QPushButton("ENVIAR MENSAJE (Ctrl+Enter)")
        self.send_button.setObjectName("primaryButton")
        self.send_button.clicked.connect(self.send_message)
        chat_area.addWidget(self.send_button)

        send_shortcut = QShortcut(QKeySequence("Ctrl+Return"), self.input)
        send_shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
        send_shortcut.activated.connect(self.send_message)

        splitter.addWidget(sidebar_widget)
        splitter.addWidget(chat_widget)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)
        root.addWidget(splitter)

        self.tabs.addTab(page, "CHAT IA")

        self.refresh_conversation_list(select_id=self.current_conversation_id)
        self.load_conversation(self.current_conversation_id)

    def _escape_html(self, text):
        return (
            str(text)
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )

    def _set_chat_busy(self, busy):
        enabled = not busy
        if hasattr(self, "loading_bar"):
            self.loading_bar.setVisible(busy)
        self.input.setEnabled(enabled)
        self.send_button.setEnabled(enabled)
        self.provider_combo.setEnabled(enabled)
        self.conversation_list.setEnabled(enabled)
        self.new_conv_button.setEnabled(enabled)
        self.rename_conv_button.setEnabled(enabled)
        self.delete_conv_button.setEnabled(enabled)
        if hasattr(self, "attach_file_button"):
            self.attach_file_button.setEnabled(enabled)

    def refresh_conversation_list(self, select_id=None):
        self.conversation_list.blockSignals(True)
        self.conversation_list.clear()

        conversations = self.conversations.list_conversations()
        target_row = 0

        for index, conv in enumerate(conversations):
            label = f"{conv['title']} ({conv['message_count']})"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, conv["id"])
            self.conversation_list.addItem(item)
            if select_id is not None and conv["id"] == select_id:
                target_row = index

        if self.conversation_list.count() > 0:
            self.conversation_list.setCurrentRow(target_row)

        self.conversation_list.blockSignals(False)

    def on_conversation_clicked(self, item):
        if self.worker and self.worker.isRunning():
            return

        conv_id = item.data(Qt.ItemDataRole.UserRole)
        if conv_id is not None:
            self.load_conversation(conv_id)

    def load_conversation(self, conversation_id):
        conv = self.conversations.get_conversation(conversation_id)
        if not conv:
            conversation_id = self.conversations.ensure_default_conversation()
            conv = self.conversations.get_conversation(conversation_id)

        self.current_conversation_id = conv["id"]
        self.conversation_title_label.setText(conv["title"])
        self._chat_html_blocks = []
        self.last_code_block = ""
        for msg in self.conversations.get_messages(self.current_conversation_id):
            self._chat_html_blocks.append(self._format_message_block(msg["role"], msg["content"], msg.get("provider", ""), msg.get("model", "")))
            if msg["role"] == "assistant":
                blocks = extract_code_blocks(msg["content"])
                if blocks:
                    self.last_code_block = blocks[-1]["code"]
        if hasattr(self, "copy_code_button"):
            self.copy_code_button.setEnabled(bool(self.last_code_block))
        self._render_chat_blocks()

    def create_conversation(self):
        if self.worker and self.worker.isRunning():
            return

        conv = self.conversations.create_conversation()
        self.refresh_conversation_list(select_id=conv["id"])
        self.load_conversation(conv["id"])

    def rename_conversation(self):
        if self.worker and self.worker.isRunning():
            return

        conv = self.conversations.get_conversation(self.current_conversation_id)
        if not conv:
            return

        new_title, ok = QInputDialog.getText(
            self,
            "Renombrar conversación",
            "Nuevo título:",
            text=conv["title"]
        )

        if not ok:
            return

        try:
            self.conversations.rename_conversation(self.current_conversation_id, new_title)
            self.refresh_conversation_list(select_id=self.current_conversation_id)
            self.load_conversation(self.current_conversation_id)
        except ValueError as error:
            QMessageBox.warning(self, "MINATO AI", str(error))

    def delete_conversation(self):
        if self.worker and self.worker.isRunning():
            return

        conv = self.conversations.get_conversation(self.current_conversation_id)
        if not conv:
            return

        answer = QMessageBox.question(
            self,
            "Eliminar conversación",
            f"¿Eliminar la conversación '{conv['title']}' y su historial?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        next_id = self.conversations.delete_conversation(self.current_conversation_id)
        self.refresh_conversation_list(select_id=next_id)
        self.load_conversation(next_id)

    def _render_chat_blocks(self, extra_html=""):
        full_html = "".join(self._chat_html_blocks) + extra_html
        self.chat_display.setHtml(f'<div style="font-family:sans-serif;color:#e2e8f0;">{full_html}</div>')
        cursor = self.chat_display.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self.chat_display.setTextCursor(cursor)

    def _format_message_block(self, role, content, provider="", model=""):
        name = "TÚ" if role == "user" else "MINATO AI"
        color = "#00bfff" if role == "user" else "#a78bfa"
        meta = ""
        if role == "assistant" and (provider or model):
            details = self._escape_html(provider)
            if model:
                details = f"{details} ({self._escape_html(model)})" if details else self._escape_html(model)
            meta = f' <span style="color:#7dd3fc;font-size:11px;">· {details}</span>'
        body = markdown_to_html(content) if role == "assistant" else self._escape_html(content).replace("\n", "<br>")
        return f'<div style="margin-bottom:8px;"><p style="color:{color};margin:4px 0;"><b>{name}</b>{meta}</p><div>{body}</div><hr style="border:0;border-top:1px solid #233056;"></div>'

    def display_message(self, role, content, provider="", model=""):
        self._chat_html_blocks.append(self._format_message_block(role, content, provider, model))
        if role == "assistant":
            blocks = extract_code_blocks(content)
            if blocks:
                self.last_code_block = blocks[-1]["code"]
                if hasattr(self, "copy_code_button"):
                    self.copy_code_button.setEnabled(True)
        self._render_chat_blocks()

    def attach_workspace_file(self):
        base = self.workspace_manager.get_active_path()
        if not base:
            QMessageBox.warning(self, "MINATO AI", "Autoriza primero una carpeta en WORKSPACE.")
            return
        files = [item["path"] for item in self.workspace_manager.list_files(workspace_path=base, max_files=300)]
        if not files:
            QMessageBox.information(self, "MINATO AI", "No se encontraron archivos en el proyecto.")
            return
        selected, ok = QInputDialog.getItem(self, "Adjuntar archivo al chat", "Selecciona un archivo para @:", files, 0, False)
        if ok and selected:
            self.input.textCursor().insertText(f"@{selected} ")
            self.input.setFocus()

    def copy_last_code_block(self):
        if not self.last_code_block:
            return
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(self.last_code_block)
            self.statusBar().showMessage("Último bloque de código copiado al portapapeles.", 4000)

    def _resolve_at_mentions(self, text):
        base = self.workspace_manager.get_active_path()
        if not base:
            return []
        refs, seen = [], set()
        for match in re.finditer(r"@([A-Za-z0-9_./\\-]+)", text):
            rel = match.group(1).strip()
            if not rel or rel in seen:
                continue
            seen.add(rel)
            try:
                content = self.workspace_manager.read_file(rel, workspace_path=base)
            except Exception:
                continue
            if len(content) > 40_000:
                content = content[:40_000] + "\n... [truncado]"
            refs.append((rel, content))
        return refs

    def send_message(self):
        text = self.input.toPlainText().strip()

        if not text:
            return

        if self.worker and self.worker.isRunning():
            return

        available = self.router.available_providers()

        if not available:
            QMessageBox.warning(
                self,
                "MINATO AI",
                "No hay proveedores disponibles.\n\n"
                "Configura una API Key y activa al menos un proveedor."
            )
            return

        preferred = self.provider_combo.currentText()

        if not preferred:
            preferred = available[0]

        conv_id = self.current_conversation_id
        previous_context = self.conversations.get_context_messages(conv_id, limit=20)
        attached_files = self._resolve_at_mentions(text)

        self.input.clear()
        self.display_message("user", text)

        preferred_model = self.router.providers.get(preferred, {}).get("model", "")
        self.conversations.add_message(conv_id, "user", text, preferred, preferred_model)
        self.refresh_conversation_list(select_id=conv_id)

        updated_conv = self.conversations.get_conversation(conv_id)
        if updated_conv:
            self.conversation_title_label.setText(updated_conv["title"])

        messages = [
            {
                "role": "system",
                "content": (
                    "Eres MINATO AI STUDIO, un asistente experto en "
                    "programación, Linux, desarrollo y análisis de software. "
                    "Proporciona respuestas precisas y útiles. "
                    "No afirmes haber ejecutado acciones que no realizaste."
                )
            }
        ]

        prompt_content = text
        if attached_files:
            sections = [f"--- ARCHIVO ADJUNTO: {rel} ---\n{c}" for rel, c in attached_files]
            prompt_content = text + "\n\nARCHIVOS DE CONTEXTO DEL PROYECTO:\n" + "\n\n".join(sections)
        messages.extend(previous_context)
        messages.append({"role": "user", "content": prompt_content})

        self._streaming_buffer = []
        self._streaming_header = ""
        self.worker = AIStreamWorker(conv_id, preferred, messages)
        self.worker.started_stream.connect(self.on_stream_started)
        self.worker.chunk_received.connect(self.on_stream_chunk)
        self.worker.finished_response.connect(self.on_response)
        self.worker.failed.connect(self.on_error)
        self._set_chat_busy(True)
        self.worker.start()

    def on_stream_started(self, conversation_id, provider, model):
        if conversation_id != self.current_conversation_id:
            return
        self._streaming_buffer = []
        details = self._escape_html(provider)
        if model:
            details = f"{details} ({self._escape_html(model)})" if details else self._escape_html(model)
        self._streaming_header = f'<p style="color:#a78bfa;margin:4px 0;"><b>MINATO AI</b> <span style="color:#7dd3fc;font-size:11px;">· {details} · escribiendo...</span></p>'
        self._render_chat_blocks(extra_html=self._streaming_header)

    def on_stream_chunk(self, conversation_id, delta):
        if conversation_id != self.current_conversation_id:
            return
        self._streaming_buffer.append(delta)
        rendered = markdown_to_html("".join(self._streaming_buffer))
        self._render_chat_blocks(extra_html=f"<div>{self._streaming_header}<div>{rendered}</div></div>")

    def on_response(self, conversation_id, response, provider, model):
        self.conversations.add_message(conversation_id, "assistant", response, provider, model)
        if conversation_id == self.current_conversation_id:
            self._streaming_buffer = []
            self._streaming_header = ""
            self.display_message("assistant", response, provider, model)

        self.refresh_conversation_list(select_id=self.current_conversation_id)
        self._set_chat_busy(False)

        info = f"{provider} ({model})" if model else provider
        self.statusBar().showMessage(
            f"Respuesta recibida de {info}",
            8000
        )

    def on_error(self, conversation_id, error):
        self._streaming_buffer = []
        self._streaming_header = ""
        if conversation_id == self.current_conversation_id:
            self._render_chat_blocks()
        QMessageBox.warning(
            self,
            "MINATO AI - ERROR",
            error
        )

        self._set_chat_busy(False)

    # PROVIDERS

    def build_providers(self):
        self.provider_manager = ProviderManager(providers)

        self.provider_manager.config_changed.connect(
            self.refresh_provider_combo
        )

        self.tabs.addTab(
            self.provider_manager,
            "PROVEEDORES"
        )

    def refresh_provider_combo(self):
        if not hasattr(self, "provider_combo"):
            return

        previous = self.provider_combo.currentText()

        available = self.router.available_providers()

        self.provider_combo.blockSignals(True)
        self.provider_combo.clear()
        self.provider_combo.addItems(available)

        if previous in available:
            self.provider_combo.setCurrentText(previous)

        self.provider_combo.blockSignals(False)

        if not available:
            self.provider_combo.setToolTip(
                "Configura una API Key en la pestaña PROVEEDORES."
            )
        else:
            self.provider_combo.setToolTip(
                "Proveedor preferido. MINATO utilizará fallback automático."
            )
        self.update_status_indicators()

    def build_workspace(self):
        page = QWidget()
        layout = QHBoxLayout(page)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        left_widget = QWidget()
        left = QVBoxLayout(left_widget)
        left.addWidget(QLabel("PROYECTOS"))

        self.project_combo = QComboBox()
        self.project_combo.currentIndexChanged.connect(self.on_project_selected)
        left.addWidget(self.project_combo)

        proj_buttons = QHBoxLayout()
        choose = QPushButton("AUTORIZAR CARPETA")
        choose.clicked.connect(self.choose_workspace)
        remove_proj = QPushButton("QUITAR")
        remove_proj.clicked.connect(self.remove_current_project)
        proj_buttons.addWidget(choose)
        proj_buttons.addWidget(remove_proj)
        left.addLayout(proj_buttons)

        self.workspace_label = QLabel(
            self.workspace_manager.get_active_path() or "Ninguna carpeta autorizada"
        )
        self.workspace_label.setWordWrap(True)
        left.addWidget(self.workspace_label)

        self.file_filter = QLineEdit()
        self.file_filter.setPlaceholderText("Filtrar archivos...")
        self.file_filter.textChanged.connect(self.refresh_files)
        left.addWidget(self.file_filter)

        self.file_tree = QTreeWidget()
        self.file_tree.setHeaderHidden(True)
        self.file_tree.itemDoubleClicked.connect(self.open_file)
        left.addWidget(self.file_tree)

        new_file_btn = QPushButton("NUEVO ARCHIVO")
        new_file_btn.clicked.connect(self.create_workspace_file)
        left.addWidget(new_file_btn)

        git_row = QHBoxLayout()
        git_status_btn = QPushButton("GIT STATUS")
        git_status_btn.clicked.connect(lambda: self.run_workspace_git("git status"))
        git_diff_btn = QPushButton("GIT DIFF")
        git_diff_btn.clicked.connect(lambda: self.run_workspace_git("git diff"))
        git_row.addWidget(git_status_btn)
        git_row.addWidget(git_diff_btn)
        left.addLayout(git_row)

        right_widget = QWidget()
        right = QVBoxLayout(right_widget)

        editor_header = QHBoxLayout()
        self.current_file_label = QLabel("Sin archivo abierto")
        self.current_file_label.setStyleSheet("font-weight:bold;color:#7dd3fc;")
        editor_header.addWidget(self.current_file_label)
        editor_header.addStretch()
        send_to_chat_btn = QPushButton("ENVIAR SELECCIÓN AL CHAT")
        send_to_chat_btn.clicked.connect(self.send_editor_selection_to_chat)
        editor_header.addWidget(send_to_chat_btn)
        right.addLayout(editor_header)

        self.editor = CodeEditor()
        self.editor.setPlaceholderText("Selecciona un archivo en el árbol del proyecto...")
        right.addWidget(self.editor, 3)

        save = QPushButton("GUARDAR CAMBIOS")
        save.setObjectName("primaryButton")
        save.clicked.connect(self.save_file)
        right.addWidget(save)

        right.addWidget(QLabel("REGISTRO DE OPERACIONES"))
        self.operations_list = QListWidget()
        self.operations_list.setMaximumHeight(130)
        right.addWidget(self.operations_list, 1)

        splitter.addWidget(left_widget)
        splitter.addWidget(right_widget)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)
        layout.addWidget(splitter)

        self.tabs.addTab(page, "WORKSPACE")

        self.refresh_projects_combo()
        self.refresh_files()
        self.refresh_operations()

    def run_workspace_git(self, cmd):
        base = self.workspace_manager.get_active_path()
        if not base:
            QMessageBox.warning(self, "Git", "Autoriza primero una carpeta.")
            return
        try:
            tools = AgentTools(base, AgentPermissions(read=True, write=False, execute=True))
            result = tools.run_command(cmd, approved=True, timeout=15)
            out = (result.get("stdout") or result.get("stderr") or "(sin cambios)").strip()
            QMessageBox.information(self, cmd, out[:3500])
        except Exception as error:
            QMessageBox.warning(self, "Git", str(error))

    def send_editor_selection_to_chat(self):
        snippet = self.editor.selected_or_all_text().strip()
        if not snippet:
            QMessageBox.information(self, "MINATO", "El editor está vacío.")
            return
        file_ref = self.current_file or "fragmento"
        block = f"Archivo `{file_ref}`:\n```python\n{snippet}\n```\n"
        existing = self.input.toPlainText().strip()
        self.input.setPlainText((existing + "\n\n" + block) if existing else block)
        self.tabs.setCurrentIndex(0)
        self.input.setFocus()

    def refresh_projects_combo(self):
        if not hasattr(self, "project_combo"):
            return

        active = self.workspace_manager.get_active_path()
        projects = self.workspace_manager.list_projects()

        self.project_combo.blockSignals(True)
        self.project_combo.clear()
        target_index = 0
        for idx, proj in enumerate(projects):
            self.project_combo.addItem(f"{proj['name']} — {proj['path']}", proj["path"])
            if proj["path"] == active:
                target_index = idx
        if projects:
            self.project_combo.setCurrentIndex(target_index)
        self.project_combo.blockSignals(False)

        self.workspace_label.setText(active or "Ninguna carpeta autorizada")
        self.update_status_indicators()

    def on_project_selected(self, index):
        if index < 0:
            return
        folder = self.project_combo.itemData(index)
        if not folder or folder == self.workspace_manager.get_active_path():
            return
        try:
            self.workspace_manager.switch_project(folder)
            self.current_file = None
            self.current_file_label.setText("Sin archivo abierto")
            self.editor.clear()
            self.refresh_projects_combo()
            self.refresh_files()
            self.refresh_backups()
            self.refresh_operations()
            self.refresh_operations()
        except Exception as error:
            QMessageBox.warning(self, "Workspace", str(error))

    def remove_current_project(self):
        active = self.workspace_manager.get_active_path()
        if not active:
            return
        self.workspace_manager.remove_project(active)
        self.current_file = None
        self.current_file_label.setText("Sin archivo abierto")
        self.editor.clear()
        self.refresh_projects_combo()
        self.refresh_files()
        self.refresh_backups()
        self.refresh_operations()

    def choose_workspace(self):
        folder = QFileDialog.getExistingDirectory(
            self, "Seleccionar proyecto"
        )

        if not folder:
            return

        try:
            active = self.workspace_manager.authorize_project(folder)
        except Exception as error:
            QMessageBox.warning(self, "Seguridad Workspace", str(error))
            return

        # Proyecto activo gestionado por WorkspaceManager
        self.current_file = None
        self.current_file_label.setText("Sin archivo abierto")
        self.editor.clear()
        self.refresh_projects_combo()
        self.refresh_files()
        self.refresh_backups()
        self.refresh_operations()

    def refresh_operations(self):
        if not hasattr(self, "operations_list"):
            return
        self.operations_list.clear()
        for entry in self.workspace_manager.list_operations(limit=50):
            line = (
                f"{entry.get('timestamp', '')} | "
                f"{entry.get('action', '')} | "
                f"{entry.get('target', '')} | "
                f"{entry.get('detail', '')}"
            )
            self.operations_list.addItem(line)

    def refresh_files(self):
        self.file_tree.clear()
        base = self.workspace_manager.get_active_path()
        if not base or not Path(base).is_dir():
            return
        query = self.file_filter.text() if hasattr(self, "file_filter") else ""
        try:
            entries = self.workspace_manager.list_files(query=query, workspace_path=base)
        except Exception as error:
            QMessageBox.warning(self, "Workspace", str(error))
            return
        dir_nodes = {}
        for item in entries:
            rel_path = item["path"]
            parts = Path(rel_path).parts
            parent = None
            for idx in range(len(parts) - 1):
                key = "/".join(parts[:idx + 1])
                if key not in dir_nodes:
                    node = QTreeWidgetItem([f"📁 {parts[idx]}"])
                    node.setData(0, Qt.ItemDataRole.UserRole, None)
                    if parent is None:
                        self.file_tree.addTopLevelItem(node)
                    else:
                        parent.addChild(node)
                    dir_nodes[key] = node
                parent = dir_nodes[key]
            leaf = QTreeWidgetItem([parts[-1]])
            leaf.setData(0, Qt.ItemDataRole.UserRole, rel_path)
            if parent is None:
                self.file_tree.addTopLevelItem(leaf)
            else:
                parent.addChild(leaf)
        if query.strip():
            self.file_tree.expandAll()

    def open_file(self, item, _column=0):
        rel = item.data(0, Qt.ItemDataRole.UserRole)
        if not rel:
            return
        try:
            content = self.workspace_manager.read_file(rel, workspace_path=self.workspace_manager.get_active_path())
        except Exception as error:
            QMessageBox.warning(self, "Archivo", str(error))
            return

        self.current_file = rel
        self.current_file_label.setText(rel)
        self.editor.setPlainText(content)

    def create_workspace_file(self):
        base = self.workspace_manager.get_active_path()
        if not base:
            QMessageBox.warning(self, "MINATO", "Autoriza primero una carpeta.")
            return

        rel, ok = QInputDialog.getText(
            self, "Nuevo archivo", "Ruta relativa dentro del proyecto:"
        )
        if not ok or not rel.strip():
            return

        rel = rel.strip()
        answer = QMessageBox.question(
            self,
            "Confirmar creación",
            f"¿Crear el archivo?\n\n{rel}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            self.workspace_manager.permissions.grant("write")
            self.workspace_manager.create_file(rel, "", approved=True, workspace_path=base)
            self.current_file = rel
            self.current_file_label.setText(rel)
            self.editor.clear()
            self.refresh_files()
            self.refresh_operations()
        except Exception as error:
            QMessageBox.critical(self, "Error", str(error))

    def save_file(self):
        if not self.current_file:
            return

        base = self.workspace_manager.get_active_path()
        answer = QMessageBox.question(
            self,
            "Confirmar modificación",
            f"¿Crear una copia de seguridad y modificar?\n\n{self.current_file}"
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            self.workspace_manager.permissions.grant("write")
            result = self.workspace_manager.save_file(
                self.current_file,
                self.editor.toPlainText(),
                approved=True,
                workspace_path=base
            )

            QMessageBox.information(
                self, "MINATO", f"Archivo guardado.\nBackup:\n{result['backup']}"
            )

            self.refresh_files()
            self.refresh_backups()
            self.refresh_operations()

        except Exception as error:
            QMessageBox.critical(self, "Error", str(error))

    def _on_agent_workspace_changed(self):
        self.refresh_files()
        self.refresh_backups()
        self.refresh_operations()

    def build_agent_tab(self):
        panel = AgentPanel(
            lambda: self.workspace_manager.get_active_path(),
            lambda: self.provider_combo.currentText(),
            on_workspace_changed=self._on_agent_workspace_changed
        )
        return panel


    # RESTAURACIÓN

    def build_rollback_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)

        layout.addWidget(QLabel("HISTORIAL DE COPIAS DE SEGURIDAD"))

        self.backup_list = QListWidget()
        layout.addWidget(self.backup_list)

        buttons = QHBoxLayout()

        refresh = QPushButton("ACTUALIZAR")
        refresh.clicked.connect(self.refresh_backups)

        restore = QPushButton("RESTAURAR SELECCIONADO")
        restore.clicked.connect(self.restore_selected_backup)

        buttons.addWidget(refresh)
        buttons.addWidget(restore)
        layout.addLayout(buttons)

        self.refresh_backups()
        return page

    def refresh_backups(self):
        self.backup_list.clear()

        base = self.workspace_manager.get_active_path()
        if not base or not Path(base).is_dir():
            return

        manager = RollbackManager(base)

        for record in manager.list_backups():
            timestamp = record["timestamp"]
            if timestamp.startswith("before-restore-") or "_before_restore" in timestamp:
                continue

            self.backup_list.addItem(f"{timestamp}/{record['relative_path']}")

    def restore_selected_backup(self):
        selected = self.backup_list.currentItem()

        if not selected:
            return

        base = self.workspace_manager.get_active_path()
        if not base:
            return

        backup = PATHS["backups"] / selected.text()

        answer = QMessageBox.warning(
            self,
            "Confirmar restauración",
            "Se restaurará esta copia y se guardará la versión actual "
            "como respaldo de seguridad. ¿Continuar?\n\n"
            + selected.text(),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            manager = RollbackManager(base)
            result = manager.restore(backup, approved=True)
            self.workspace_manager.record_operation('restore_backup', target=selected.text(), detail=result['restored'])

            QMessageBox.information(
                self, "MINATO", f"Archivo restaurado:\n{result['restored']}"
            )

            self.refresh_files()
            self.refresh_backups()

        except Exception as error:
            QMessageBox.critical(self, "Error", str(error))

    # SETTINGS

    def build_settings(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(10)

        header = QLabel("CONFIGURACIÓN CENTRALIZADA")
        header.setStyleSheet("font-size:16px;font-weight:bold;color:#38bdf8;")
        layout.addWidget(header)

        layout.addWidget(QLabel(f"Directorio raíz: {PATHS['root']}"))
        layout.addWidget(QLabel(f"Configuración: {PATHS['config']}"))
        layout.addWidget(QLabel(f"Base de datos: {DATABASE}"))
        layout.addWidget(QLabel(f"Backups: {PATHS['backups']}"))
        layout.addWidget(QLabel(f"Logs: {PATHS['logs']}"))

        actions = QHBoxLayout()
        refresh_files_btn = QPushButton("ACTUALIZAR EXPLORADOR")
        refresh_files_btn.clicked.connect(self.refresh_files)
        refresh_providers_btn = QPushButton("REFRESCAR PROVEEDORES")
        refresh_providers_btn.clicked.connect(self.refresh_provider_combo)
        refresh_backups_btn = QPushButton("REFRESCAR BACKUPS")
        refresh_backups_btn.clicked.connect(self.refresh_backups)

        actions.addWidget(refresh_files_btn)
        actions.addWidget(refresh_providers_btn)
        actions.addWidget(refresh_backups_btn)
        layout.addLayout(actions)
        layout.addStretch()

        self.tabs.addTab(page, "CONFIGURACIÓN")


if __name__ == "__main__":
    ConversationManager(DATABASE).init_database()

    app = QApplication(sys.argv)
    app.setApplicationName("MINATO AI STUDIO")

    window = MainWindow()
    window.show()

    sys.exit(app.exec())
