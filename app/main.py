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

from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QTextEdit, QLineEdit, QTabWidget,
    QListWidget, QMessageBox, QFileDialog, QComboBox, QInputDialog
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
    with sqlite3.connect(DATABASE) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                role TEXT,
                content TEXT,
                provider TEXT,
                created_at TEXT
            )
        """)


def save_message(role, content, provider=""):
    with sqlite3.connect(DATABASE) as db:
        db.execute(
            "INSERT INTO messages VALUES (NULL, ?, ?, ?, ?)",
            (role, content, provider, datetime.now().isoformat())
        )


def get_history():
    with sqlite3.connect(DATABASE) as db:
        return db.execute(
            "SELECT role, content FROM messages ORDER BY id DESC LIMIT 30"
        ).fetchall()[::-1]


class AIWorker(QThread):
    finished_response = Signal(str)
    failed = Signal(str)

    def __init__(self, provider, messages):
        super().__init__()
        self.provider = provider
        self.messages = messages

    def run(self):
        selected = providers.get(self.provider)

        if not selected:
            self.failed.emit("Proveedor no configurado.")
            return

        key = selected.get("key", "").strip()

        if not key:
            self.failed.emit("Configura primero la API Key del proveedor.")
            return

        payload = {
            "model": selected["model"],
            "messages": self.messages,
            "temperature": 0.7
        }

        request = urllib.request.Request(
            selected["url"],
            data=json.dumps(payload).encode(),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {key}"
            },
            method="POST"
        )

        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                result = json.loads(response.read().decode())

            answer = result["choices"][0]["message"]["content"]
            self.finished_response.emit(answer)

        except urllib.error.HTTPError as error:
            detail = error.read().decode(errors="replace")
            self.failed.emit(f"Error HTTP {error.code}: {detail[:1500]}")

        except Exception as error:
            self.failed.emit(str(error))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("MINATO AI STUDIO")
        self.resize(1250, 800)

        self.history = get_history()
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
        layout = QVBoxLayout(page)

        top = QHBoxLayout()

        self.provider_combo = QComboBox()
        self.provider_combo.addItems(providers.keys())

        top.addWidget(QLabel("Proveedor:"))
        top.addWidget(self.provider_combo)
        top.addStretch()

        clear = QPushButton("Nueva conversación")
        clear.clicked.connect(self.clear_chat)
        top.addWidget(clear)

        layout.addLayout(top)

        self.chat_display = QTextEdit()
        self.chat_display.setReadOnly(True)
        layout.addWidget(self.chat_display)

        self.input = QTextEdit()
        self.input.setPlaceholderText("Escribe tu mensaje...")
        self.input.setMaximumHeight(110)
        layout.addWidget(self.input)

        send = QPushButton("ENVIAR MENSAJE")
        send.clicked.connect(self.send_message)
        layout.addWidget(send)

        self.tabs.addTab(page, "CHAT IA")

        for role, content in self.history:
            self.display_message(role, content)

    def display_message(self, role, content):
        name = "TÚ" if role == "user" else "MINATO AI"
        color = "#00bfff" if role == "user" else "#a78bfa"

        safe = (
            content.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace("\n", "<br>")
        )

        self.chat_display.append(
            f'<p style="color:{color};"><b>{name}</b></p>'
            f'<p>{safe}</p><hr>'
        )

    def send_message(self):
        text = self.input.toPlainText().strip()

        if not text:
            return

        self.input.clear()

        provider = self.provider_combo.currentText()

        self.display_message("user", text)
        save_message("user", text, provider)

        messages = [
            {
                "role": "system",
                "content": (
                    "Eres MINATO AI STUDIO, un asistente experto en "
                    "programación, Linux, desarrollo y análisis de software. "
                    "No afirmes haber ejecutado acciones que no realizaste."
                )
            }
        ]

        messages.extend([
            {"role": role, "content": content}
            for role, content in self.history[-20:]
        ])

        messages.append({"role": "user", "content": text})

        self.history.append(("user", text))

        self.worker = AIWorker(provider, messages)
        self.worker.finished_response.connect(self.on_response)
        self.worker.failed.connect(self.on_error)

        self.input.setEnabled(False)
        self.worker.start()

    def on_response(self, response):
        self.display_message("assistant", response)
        save_message("assistant", response)

        self.history.append(("assistant", response))
        self.input.setEnabled(True)

    def on_error(self, error):
        QMessageBox.warning(self, "MINATO AI", error)
        self.input.setEnabled(True)

    def clear_chat(self):
        answer = QMessageBox.question(
            self,
            "Nueva conversación",
            "¿Limpiar la conversación visible?"
        )

        if answer == QMessageBox.StandardButton.Yes:
            self.chat_display.clear()
            self.history = []

    # PROVIDERS

    def build_providers(self):
        page = QWidget()
        layout = QVBoxLayout(page)

        self.provider_list = QListWidget()
        self.provider_list.addItems(providers.keys())
        layout.addWidget(self.provider_list)

        self.api_key = QLineEdit()
        self.api_key.setPlaceholderText("API Key")
        self.api_key.setEchoMode(QLineEdit.EchoMode.Password)

        self.api_url = QLineEdit()
        self.api_url.setPlaceholderText("URL de la API")

        self.api_model = QLineEdit()
        self.api_model.setPlaceholderText("Nombre del modelo")

        layout.addWidget(QLabel("API Key"))
        layout.addWidget(self.api_key)
        layout.addWidget(QLabel("Endpoint"))
        layout.addWidget(self.api_url)
        layout.addWidget(QLabel("Modelo"))
        layout.addWidget(self.api_model)

        self.provider_list.currentTextChanged.connect(
            self.load_provider
        )

        save = QPushButton("GUARDAR PROVEEDOR")
        save.clicked.connect(self.save_provider)
        layout.addWidget(save)

        add = QPushButton("AÑADIR PROVEEDOR")
        add.clicked.connect(self.add_provider)
        layout.addWidget(add)

        self.tabs.addTab(page, "PROVEEDORES")

        if self.provider_list.count():
            self.provider_list.setCurrentRow(0)

    def load_provider(self, name):
        data = providers.get(name, {})

        self.api_key.setText(data.get("key", ""))
        self.api_url.setText(data.get("url", ""))
        self.api_model.setText(data.get("model", ""))

    def save_provider(self):
        name = self.provider_list.currentItem()

        if not name:
            return

        name = name.text()

        providers[name] = {
            "key": self.api_key.text().strip(),
            "url": self.api_url.text().strip(),
            "model": self.api_model.text().strip()
        }

        save_json(PROVIDERS_FILE, providers)

        self.provider_combo.clear()
        self.provider_combo.addItems(providers.keys())

        QMessageBox.information(
            self, "MINATO", "Proveedor guardado."
        )

    def add_provider(self):
        name, ok = QInputDialog.getText(
            self, "Nuevo proveedor", "Nombre:"
        )

        if not ok or not name.strip():
            return

        name = name.strip()

        if name in providers:
            QMessageBox.warning(self, "MINATO", "Ya existe.")
            return

        providers[name] = {
            "key": "",
            "url": "",
            "model": ""
        }

        save_json(PROVIDERS_FILE, providers)

        self.provider_list.addItem(name)
        self.provider_combo.addItem(name)

    # WORKSPACE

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

    def build_agent_tab(self):
        panel = AgentPanel(
            lambda: workspace.get("path"),
            lambda: self.provider_combo.currentText()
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

        return page

    def refresh_backups(self):
        self.backup_list.clear()

        base = workspace.get("path")
        if not base or not Path(base).is_dir():
            return

        manager = RollbackManager(base)

        for backup in manager.list_backups():
            if "_before_restore" in backup.parts:
                continue

            item = backup.relative_to(BACKUPS)
            self.backup_list.addItem(str(item))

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
            "como respaldo de seguridad. ¿Continuar?\\n\\n"
            + selected.text(),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            manager = RollbackManager(base)
            restored = manager.restore(backup, approved=True)

            QMessageBox.information(
                self, "MINATO", f"Archivo restaurado:\\n{restored}"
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
