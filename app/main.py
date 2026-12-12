import sys
import os
import json
import sqlite3
import urllib.request
import urllib.error
import shutil
from pathlib import Path
from datetime import datetime

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from app.agents.agent_panel import AgentPanel
from app.workspace.rollback import RollbackManager
from app.workspace.manager import WorkspaceManager
from app.providers.provider_manager import ProviderManager
from app.core.router import AIRouter
from app.core.conversations import ConversationManager
from app.core.settings import PATHS
from app.ui.theme import MINATO_DARK_THEME

from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QTextEdit, QLineEdit, QTabWidget,
    QListWidget, QListWidgetItem, QMessageBox, QFileDialog, QComboBox, QInputDialog,
    QSplitter, QProgressBar
)

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
DATA = ROOT / "data"
BACKUPS = ROOT / "backups"

for folder in (CONFIG, DATA, BACKUPS):
    folder.mkdir(parents=True, exist_ok=True)

PROVIDERS_FILE = CONFIG / "providers.json"
WORKSPACE_FILE = CONFIG / "workspace.json"
DATABASE = DATA / "minato.db"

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


def load_json(path, default):
    if path.exists():
        try:
            return json.loads(path.read_text())
        except Exception:
            pass
    return default.copy()


def save_json(path, data):
    path.write_text(json.dumps(data, indent=4, ensure_ascii=False))
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


providers = load_json(PROVIDERS_FILE, DEFAULT_PROVIDERS)
workspace = load_json(WORKSPACE_FILE, {"path": ""})


def init_database():
    ConversationManager(DATABASE).init_database()


class AIWorker(QThread):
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

            result = router.ask(
                self.messages,
                preferred=self.provider
            )

            self.finished_response.emit(
                self.conversation_id,
                result["response"],
                result["provider"],
                result.get("model", "")
            )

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
            active = workspace.get("path")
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

        top.addWidget(self.conversation_title_label)
        top.addStretch()
        top.addWidget(QLabel("Proveedor:"))
        top.addWidget(self.provider_combo)

        chat_area.addLayout(top)

        self.chat_display = QTextEdit()
        self.chat_display.setReadOnly(True)
        chat_area.addWidget(self.chat_display)

        self.input = QTextEdit()
        self.input.setPlaceholderText("Escribe tu mensaje...")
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
        self.chat_display.clear()

        for msg in self.conversations.get_messages(self.current_conversation_id):
            self.display_message(
                msg["role"],
                msg["content"],
                msg.get("provider", ""),
                msg.get("model", "")
            )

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

    def display_message(self, role, content, provider="", model=""):
        name = "TÚ" if role == "user" else "MINATO AI"
        color = "#00bfff" if role == "user" else "#a78bfa"

        meta = ""
        if role == "assistant" and (provider or model):
            details = self._escape_html(provider)
            if model:
                details = f"{details} ({self._escape_html(model)})" if details else self._escape_html(model)
            meta = f' <span style="color:#7dd3fc;font-size:11px;">· {details}</span>'

        safe = self._escape_html(content).replace("\n", "<br>")

        self.chat_display.append(
            f'<p style="color:{color};"><b>{name}</b>{meta}</p>'
            f'<p>{safe}</p><hr>'
        )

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

        # Contexto exclusivo de esta conversación (sin duplicar el mensaje actual).
        messages.extend(previous_context)
        messages.append({
            "role": "user",
            "content": text
        })

        self.worker = AIWorker(conv_id, preferred, messages)

        self.worker.finished_response.connect(
            self.on_response
        )

        self.worker.failed.connect(
            self.on_error
        )

        self._set_chat_busy(True)
        self.worker.start()

    def on_response(self, conversation_id, response, provider, model):
        self.conversations.add_message(
            conversation_id,
            "assistant",
            response,
            provider,
            model
        )

        if conversation_id == self.current_conversation_id:
            self.display_message("assistant", response, provider, model)

        self.refresh_conversation_list(select_id=self.current_conversation_id)
        self._set_chat_busy(False)

        info = f"{provider} ({model})" if model else provider
        self.statusBar().showMessage(
            f"Respuesta recibida de {info}",
            8000
        )

    def on_error(self, conversation_id, error):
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
            workspace.get("path") or "Ninguna carpeta autorizada"
        )
        self.workspace_label.setWordWrap(True)
        left.addWidget(self.workspace_label)

        self.file_filter = QLineEdit()
        self.file_filter.setPlaceholderText("Filtrar archivos...")
        self.file_filter.textChanged.connect(self.refresh_files)
        left.addWidget(self.file_filter)

        self.file_list = QListWidget()
        self.file_list.itemDoubleClicked.connect(self.open_file)
        left.addWidget(self.file_list)

        new_file_btn = QPushButton("NUEVO ARCHIVO")
        new_file_btn.clicked.connect(self.create_workspace_file)
        left.addWidget(new_file_btn)

        right_widget = QWidget()
        right = QVBoxLayout(right_widget)

        self.current_file_label = QLabel("Sin archivo abierto")
        self.current_file_label.setStyleSheet("font-weight:bold;color:#7dd3fc;")
        right.addWidget(self.current_file_label)

        self.editor = QTextEdit()
        self.editor.setPlaceholderText("Selecciona un archivo...")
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

    def refresh_projects_combo(self):
        if not hasattr(self, "project_combo"):
            return

        active = self.workspace_manager.get_active_path()
        workspace["path"] = active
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
        if not folder or folder == workspace.get("path"):
            return
        try:
            active = self.workspace_manager.switch_project(folder)
            workspace["path"] = active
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
        new_active = self.workspace_manager.remove_project(active)
        workspace["path"] = new_active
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

        workspace["path"] = active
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
        self.file_list.clear()

        base = workspace.get("path")
        if not base or not Path(base).is_dir():
            return

        query = self.file_filter.text() if hasattr(self, "file_filter") else ""
        try:
            for item in self.workspace_manager.list_files(query=query, workspace_path=base):
                self.file_list.addItem(item["path"])
        except Exception as error:
            QMessageBox.warning(self, "Workspace", str(error))

    def open_file(self, item):
        rel = item.text()
        try:
            content = self.workspace_manager.read_file(rel, workspace_path=workspace.get("path"))
        except Exception as error:
            QMessageBox.warning(self, "Archivo", str(error))
            return

        self.current_file = rel
        self.current_file_label.setText(rel)
        self.editor.setPlainText(content)

    def create_workspace_file(self):
        base = workspace.get("path")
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

        base = workspace.get("path")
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
            lambda: workspace.get("path"),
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

        base = workspace.get("path")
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

        base = workspace.get("path")
        if not base:
            return

        backup = BACKUPS / selected.text()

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

        layout.addWidget(QLabel(f"Directorio raíz: {ROOT}"))
        layout.addWidget(QLabel(f"Configuración: {PATHS['config']}"))
        layout.addWidget(QLabel(f"Base de datos: {DATABASE}"))
        layout.addWidget(QLabel(f"Backups: {BACKUPS}"))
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
    init_database()

    app = QApplication(sys.argv)
    app.setApplicationName("MINATO AI STUDIO")

    window = MainWindow()
    window.show()

    sys.exit(app.exec())
