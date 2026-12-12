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
from app.agents.agent_panel import AgentPanel
from app.workspace.rollback import RollbackManager
from app.providers.provider_manager import ProviderManager
from app.core.router import AIRouter
from app.core.conversations import ConversationManager

from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QTextEdit, QLineEdit, QTabWidget,
    QListWidget, QListWidgetItem, QMessageBox, QFileDialog, QComboBox, QInputDialog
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

        self.conversations = ConversationManager(DATABASE)
        self.current_conversation_id = self.conversations.ensure_default_conversation()
        self.router = AIRouter()
        self.current_file = None
        self.worker = None

        self.setStyleSheet("""
            QWidget {
                background-color: #10121c;
                color: #e8eaff;
                font-family: 'Inter';
                font-size: 13px;
            }
            QPushButton {
                background: #24283c;
                border: 1px solid #393e5d;
                border-radius: 9px;
                padding: 10px;
            }
            QPushButton:hover {
                background: #343b5c;
                border-color: #00bfff;
            }
            QTextEdit, QLineEdit, QListWidget, QComboBox {
                background: #181b29;
                border: 1px solid #343952;
                border-radius: 9px;
                padding: 9px;
                selection-background-color: #704cff;
            }
            QTabWidget::pane {
                border: 1px solid #292e45;
                border-radius: 10px;
            }
            QTabBar::tab {
                background: #181b29;
                padding: 12px 22px;
                margin: 3px;
                border-radius: 7px;
            }
            QTabBar::tab:selected {
                background: #5141a8;
            }
        """)

        self.build_ui()

    def build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)

        main = QVBoxLayout(central)

        header = QHBoxLayout()

        title = QLabel("MINATO AI STUDIO")
        title.setStyleSheet(
            "font-size:25px;font-weight:bold;color:#00bfff;"
        )

        subtitle = QLabel("MULTI-AGENT INTELLIGENCE ENVIRONMENT")

        header.addWidget(title)
        header.addStretch()
        header.addWidget(subtitle)

        main.addLayout(header)

        self.tabs = QTabWidget()
        main.addWidget(self.tabs)

        self.build_chat()
        self.build_providers()
        self.build_workspace()
        self.build_settings()
        self.tabs.addTab(self.build_agent_tab(), "AGENTE")
        self.tabs.addTab(self.build_rollback_tab(), "RESTAURACIÓN")

    # CHAT

    def build_chat(self):
        page = QWidget()
        root = QHBoxLayout(page)

        sidebar = QVBoxLayout()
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
        self.delete_conv_button.clicked.connect(self.delete_conversation)

        conv_buttons.addWidget(self.new_conv_button)
        conv_buttons.addWidget(self.rename_conv_button)
        conv_buttons.addWidget(self.delete_conv_button)
        sidebar.addLayout(conv_buttons)

        chat_area = QVBoxLayout()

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

        self.send_button = QPushButton("ENVIAR MENSAJE")
        self.send_button.clicked.connect(self.send_message)
        chat_area.addWidget(self.send_button)

        root.addLayout(sidebar, 1)
        root.addLayout(chat_area, 3)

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

    def build_workspace(self):
        page = QWidget()
        layout = QHBoxLayout(page)

        left = QVBoxLayout()

        self.workspace_label = QLabel(
            workspace.get("path") or "Ninguna carpeta autorizada"
        )
        self.workspace_label.setWordWrap(True)

        choose = QPushButton("AUTORIZAR CARPETA")
        choose.clicked.connect(self.choose_workspace)

        self.file_list = QListWidget()
        self.file_list.itemDoubleClicked.connect(self.open_file)

        left.addWidget(self.workspace_label)
        left.addWidget(choose)
        left.addWidget(self.file_list)

        right = QVBoxLayout()

        self.editor = QTextEdit()
        self.editor.setPlaceholderText("Selecciona un archivo...")
        right.addWidget(self.editor)

        save = QPushButton("GUARDAR CAMBIOS")
        save.clicked.connect(self.save_file)
        right.addWidget(save)

        layout.addLayout(left, 1)
        layout.addLayout(right, 3)

        self.tabs.addTab(page, "WORKSPACE")

        self.refresh_files()

    def choose_workspace(self):
        folder = QFileDialog.getExistingDirectory(
            self, "Seleccionar proyecto"
        )

        if not folder:
            return

        workspace["path"] = str(Path(folder).resolve())
        save_json(WORKSPACE_FILE, workspace)

        self.workspace_label.setText(folder)
        self.current_file = None
        self.editor.clear()
        self.refresh_files()
        self.refresh_backups()

    def refresh_files(self):
        self.file_list.clear()

        base = workspace.get("path")

        if not base or not Path(base).is_dir():
            return

        ignored = {".git", ".venv", "__pycache__", "node_modules"}

        for path in Path(base).rglob("*"):
            if any(part in ignored for part in path.parts):
                continue

            if path.is_file():
                try:
                    relative = path.relative_to(base)
                    self.file_list.addItem(str(relative))
                except ValueError:
                    pass

    def open_file(self, item):
        base = Path(workspace["path"]).resolve()
        target = (base / item.text()).resolve()

        if not target.is_relative_to(base):
            QMessageBox.warning(self, "Seguridad", "Ruta no autorizada.")
            return

        if target.stat().st_size > 2_000_000:
            QMessageBox.warning(
                self, "Archivo grande", "Límite de lectura: 2 MB."
            )
            return

        try:
            content = target.read_text(encoding="utf-8")
        except Exception as error:
            QMessageBox.warning(self, "Archivo", str(error))
            return

        self.current_file = target
        self.editor.setPlainText(content)

    def save_file(self):
        if not self.current_file:
            return

        base = Path(workspace["path"]).resolve()
        target = self.current_file.resolve()

        if not target.is_relative_to(base):
            QMessageBox.warning(self, "Seguridad", "Ruta no autorizada.")
            return

        answer = QMessageBox.question(
            self,
            "Confirmar modificación",
            f"¿Crear una copia de seguridad y modificar?\n\n{target}"
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            relative = target.relative_to(base)

            backup = BACKUPS / timestamp / relative
            backup.parent.mkdir(parents=True, exist_ok=True)

            shutil.copy2(target, backup)

            target.write_text(
                self.editor.toPlainText(),
                encoding="utf-8"
            )

            QMessageBox.information(
                self, "MINATO", f"Archivo guardado.\nBackup:\n{backup}"
            )

            self.refresh_files()

        except Exception as error:
            QMessageBox.critical(self, "Error", str(error))

    def _on_agent_workspace_changed(self):
        self.refresh_files()
        self.refresh_backups()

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

        layout.addWidget(QLabel("MINATO AI STUDIO"))
        layout.addWidget(QLabel("Configuración local"))
        layout.addWidget(QLabel(f"Directorio: {ROOT}"))
        layout.addWidget(QLabel(f"Base de datos: {DATABASE}"))
        layout.addWidget(QLabel(f"Backups: {BACKUPS}"))

        refresh = QPushButton("ACTUALIZAR EXPLORADOR")
        refresh.clicked.connect(self.refresh_files)

        layout.addWidget(refresh)
        layout.addStretch()

        self.tabs.addTab(page, "CONFIGURACIÓN")


if __name__ == "__main__":
    init_database()

    app = QApplication(sys.argv)
    app.setApplicationName("MINATO AI STUDIO")

    window = MainWindow()
    window.show()

    sys.exit(app.exec())
