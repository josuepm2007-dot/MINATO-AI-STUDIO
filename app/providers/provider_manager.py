import json
from pathlib import Path

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QLineEdit, QListWidget, QComboBox,
    QCheckBox, QSpinBox, QMessageBox, QFormLayout
)

from app.core.secrets import SecretStore
from app.providers.factory import ProviderFactory
from app.providers.url_utils import is_local_loopback_url, validate_endpoint_url

ROOT = Path(__file__).resolve().parents[2]
CONFIG_FILE = ROOT / "config" / "providers.json"


class ProviderTestWorker(QThread):
    completed = Signal(str)
    failed = Signal(str)

    def __init__(self, name, config):
        super().__init__()
        self.name = name
        self.config = config

    def run(self):
        try:
            validate_endpoint_url(self.config.get("url", ""))
            client = ProviderFactory.create(self.name or "custom", self.config)
            answer = client.chat([{"role": "user", "content": "Responde solamente: OK"}])
            self.completed.emit(f"Conexión correcta.\nRespuesta: {answer}")
        except Exception as error:
            self.failed.emit(str(error))


class ProviderManager(QWidget):
    config_changed = Signal()

    PRESETS = {
        "OpenAI": {
            "type": "openai_compatible",
            "url": "https://api.openai.com/v1/chat/completions",
            "model": "gpt-4o-mini",
        },
        "DeepSeek": {
            "type": "openai_compatible",
            "url": "https://api.deepseek.com/chat/completions",
            "model": "deepseek-chat",
        },
        "Groq": {
            "type": "openai_compatible",
            "url": "https://api.groq.com/openai/v1/chat/completions",
            "model": "llama-3.3-70b-versatile",
        },
        "OpenRouter": {
            "type": "openai_compatible",
            "url": "https://openrouter.ai/api/v1/chat/completions",
            "model": "openai/gpt-4o-mini",
        },
        "Gemini": {
            "type": "gemini",
            "url": "https://generativelanguage.googleapis.com/v1beta",
            "model": "gemini-2.5-flash",
        },
        "Anthropic": {
            "type": "anthropic",
            "url": "https://api.anthropic.com/v1/messages",
            "model": "claude-3-7-sonnet-latest",
        },
        "Ollama": {
            "type": "ollama",
            "url": "http://127.0.0.1:11434/api/chat",
            "model": "qwen2.5-coder:7b",
        },
    }

    def __init__(self, providers, secret_store=None):
        super().__init__()

        self.providers = providers
        self.secret_store = secret_store or SecretStore()
        self.worker = None
        self.current_name = None

        self.build_ui()
        self.refresh_list()

    def build_ui(self):
        root = QVBoxLayout(self)

        root.addWidget(QLabel("GESTIÓN DE PROVEEDORES IA (MULTI-API & LOCAL)"))

        preset_row = QHBoxLayout()
        preset_row.addWidget(QLabel("Plantilla rápida:"))
        self.preset_combo = QComboBox()
        self.preset_combo.addItems(list(self.PRESETS.keys()))
        preset_row.addWidget(self.preset_combo)
        self.apply_preset_btn = QPushButton("CARGAR PLANTILLA")
        self.apply_preset_btn.clicked.connect(self.apply_preset)
        preset_row.addWidget(self.apply_preset_btn)
        preset_row.addStretch()
        root.addLayout(preset_row)

        self.provider_list = QListWidget()
        self.provider_list.currentTextChanged.connect(self.load_provider)
        root.addWidget(self.provider_list)

        form = QFormLayout()

        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Nombre del proveedor (ej. Gemini, Anthropic, Ollama)")

        self.type_combo = QComboBox()
        self.type_combo.addItems(["auto", "openai_compatible", "gemini", "anthropic", "ollama"])

        self.key_input = QLineEdit()
        self.key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_input.setPlaceholderText("API Key (no necesaria en Ollama local)")

        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("Endpoint HTTPS o http://127.0.0.1:11434/api/chat")

        self.model_input = QLineEdit()
        self.model_input.setPlaceholderText("Identificador exacto del modelo")

        self.enabled_input = QCheckBox("Proveedor activo")
        self.enabled_input.setChecked(True)

        self.priority_input = QSpinBox()
        self.priority_input.setRange(1, 999)
        self.priority_input.setValue(100)
        self.priority_input.setToolTip(
            "Menor número = mayor prioridad de fallback"
        )

        form.addRow("Nombre:", self.name_input)
        form.addRow("Adaptador:", self.type_combo)
        form.addRow("API Key:", self.key_input)
        form.addRow("Endpoint:", self.url_input)
        form.addRow("Modelo:", self.model_input)
        form.addRow("Estado:", self.enabled_input)
        form.addRow("Prioridad:", self.priority_input)

        root.addLayout(form)

        buttons = QHBoxLayout()

        self.save_button = QPushButton("GUARDAR")
        self.save_button.setObjectName("primaryButton")
        self.save_button.clicked.connect(self.save_provider)

        self.new_button = QPushButton("NUEVO")
        self.new_button.clicked.connect(self.new_provider)

        self.delete_button = QPushButton("ELIMINAR")
        self.delete_button.clicked.connect(self.delete_provider)

        self.test_button = QPushButton("PROBAR CONEXIÓN")
        self.test_button.clicked.connect(self.test_provider)

        buttons.addWidget(self.save_button)
        buttons.addWidget(self.new_button)
        buttons.addWidget(self.delete_button)
        buttons.addWidget(self.test_button)

        root.addLayout(buttons)

        vault_mode = (
            "Llavero del sistema (KWallet / SecretService)"
            if self.secret_store.is_available()
            else "Archivo config/providers.json (permisos 0600)"
        )
        self.status = QLabel(f"GESTOR LISTO · Almacén de claves: {vault_mode}")
        root.addWidget(self.status)

    def apply_preset(self):
        preset_name = self.preset_combo.currentText()
        preset = self.PRESETS.get(preset_name)
        if not preset:
            return
        self.current_name = None
        self.provider_list.clearSelection()
        self.name_input.setText(preset_name)
        self.type_combo.setCurrentText(preset.get("type", "auto"))
        self.url_input.setText(preset.get("url", ""))
        self.model_input.setText(preset.get("model", ""))
        self.key_input.clear()
        self.enabled_input.setChecked(True)
        self.status.setText(f"PLANTILLA CARGADA: {preset_name}")

    def refresh_list(self, select=None):
        self.provider_list.blockSignals(True)
        self.provider_list.clear()

        for name, config in sorted(self.providers.items()):
            state = "ACTIVO" if config.get("enabled", True) else "INACTIVO"
            self.provider_list.addItem(f"{name} [{state}]")

        self.provider_list.blockSignals(False)

        if select:
            for index in range(self.provider_list.count()):
                item = self.provider_list.item(index)
                if item.text().split(" [")[0] == select:
                    self.provider_list.setCurrentRow(index)
                    return

        if self.provider_list.count():
            self.provider_list.setCurrentRow(0)

    def selected_name(self):
        item = self.provider_list.currentItem()
        if not item:
            return None
        return item.text().split(" [")[0]

    def load_provider(self, displayed_name):
        name = displayed_name.split(" [")[0] if displayed_name else None
        self.current_name = name

        if not name or name not in self.providers:
            return

        config = self.providers[name]

        self.name_input.setText(name)
        self.type_combo.setCurrentText(config.get("type", "auto"))
        self.key_input.setText(self.secret_store.get_api_key(name, fallback=config.get("key", "")))
        self.url_input.setText(config.get("url", ""))
        self.model_input.setText(config.get("model", ""))
        self.enabled_input.setChecked(config.get("enabled", True))
        self.priority_input.setValue(config.get("priority", 100))

    def new_provider(self):
        self.current_name = None
        self.provider_list.clearSelection()
        self.name_input.clear()
        self.type_combo.setCurrentText("auto")
        self.key_input.clear()
        self.url_input.clear()
        self.model_input.clear()
        self.enabled_input.setChecked(True)
        self.priority_input.setValue(100)
        self.status.setText("NUEVO PROVEEDOR")

    def save_config(self):
        CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        temporary = CONFIG_FILE.with_suffix(".json.tmp")

        temporary.write_text(
            json.dumps(self.providers, indent=4, ensure_ascii=False),
            encoding="utf-8"
        )
        temporary.chmod(0o600)
        temporary.replace(CONFIG_FILE)

        self.config_changed.emit()

    def save_provider(self):
        name = self.name_input.text().strip()
        ptype = self.type_combo.currentText()
        key = self.key_input.text().strip()
        url = self.url_input.text().strip()
        model = self.model_input.text().strip()

        if not all((name, url, model)):
            QMessageBox.warning(self, "MINATO", "Nombre, endpoint y modelo son obligatorios.")
            return
        try:
            validate_endpoint_url(url)
        except ValueError as error:
            QMessageBox.warning(self, "MINATO", str(error))
            return

        old_name = self.current_name

        if name != old_name and name in self.providers:
            QMessageBox.warning(
                self, "MINATO", "Ya existe un proveedor con ese nombre."
            )
            return

        previous = self.providers.get(old_name, {}) if old_name else {}

        if old_name and old_name != name:
            self.providers.pop(old_name, None)
            self.secret_store.delete_api_key(old_name)
        stored_in_keyring = self.secret_store.set_api_key(name, key)
        self.providers[name] = {
            "type": ptype,
            "key": "" if stored_in_keyring else key,
            "key_in_keyring": bool(stored_in_keyring and key),
            "url": url,
            "model": model,
            "enabled": self.enabled_input.isChecked(),
            "priority": self.priority_input.value(),
            "compatible": True,
        }

        try:
            self.save_config()
        except OSError as error:
            QMessageBox.critical(self, "MINATO", str(error))
            if old_name and old_name != name:
                self.providers.pop(name, None)
                self.providers[old_name] = previous
            return

        self.current_name = name
        self.refresh_list(name)
        self.status.setText(f"PROVEEDOR GUARDADO: {name}")

    def delete_provider(self):
        name = self.selected_name()

        if not name:
            return

        answer = QMessageBox.question(
            self,
            "ELIMINAR PROVEEDOR",
            f"¿Eliminar {name} y su configuración?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if answer != QMessageBox.Yes:
            return

        self.providers.pop(name, None)
        self.secret_store.delete_api_key(name)
        self.save_config()
        self.current_name = None
        self.refresh_list()
        self.status.setText("PROVEEDOR ELIMINADO")

    def test_provider(self):
        name = self.name_input.text().strip() or "custom"
        config = {
            "type": self.type_combo.currentText(),
            "key": self.key_input.text().strip(),
            "url": self.url_input.text().strip(),
            "model": self.model_input.text().strip(),
            "compatible": True,
        }
        if not config["url"] or not config["model"]:
            QMessageBox.warning(self, "MINATO", "Completa endpoint y modelo.")
            return
        try:
            validate_endpoint_url(config["url"])
        except ValueError as error:
            QMessageBox.warning(self, "MINATO", str(error))
            return
        resolved_type = ProviderFactory.resolve_provider_type(name, config)
        if resolved_type != "ollama" and not is_local_loopback_url(config["url"]) and not config["key"]:
            QMessageBox.warning(self, "MINATO", "Completa la API Key para proveedores remotos.")
            return
        self.test_button.setEnabled(False)
        self.status.setText("PROBANDO CONEXIÓN...")
        self.worker = ProviderTestWorker(name, config)
        self.worker.completed.connect(self.test_success)
        self.worker.failed.connect(self.test_failed)
        self.worker.finished.connect(
            lambda: self.test_button.setEnabled(True)
        )
        self.worker.start()

    def test_success(self, message):
        self.status.setText("CONEXIÓN CORRECTA")
        QMessageBox.information(self, "MINATO", message)

    def test_failed(self, error):
        self.status.setText("ERROR DE CONEXIÓN")
        QMessageBox.warning(self, "MINATO", error)
