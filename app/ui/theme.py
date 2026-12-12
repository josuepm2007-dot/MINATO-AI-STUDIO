MINATO_DARK_THEME = """
QMainWindow, QWidget {
    background-color: #0d101b;
    color: #e6ebff;
    font-family: 'Inter', 'Noto Sans', sans-serif;
    font-size: 13px;
}
QLabel {
    background: transparent;
    color: #dbe3ff;
}
QLabel#headerTitle {
    font-size: 22px;
    font-weight: 700;
    color: #38bdf8;
    letter-spacing: 1px;
}
QLabel#headerSubtitle {
    font-size: 11px;
    font-weight: 600;
    color: #a78bfa;
    letter-spacing: 1.5px;
}
QLabel#statusBadge {
    background-color: #161b2e;
    border: 1px solid #30395c;
    border-radius: 6px;
    padding: 5px 10px;
    color: #93c5fd;
    font-size: 12px;
    font-weight: 600;
}
QPushButton {
    background-color: #1b2036;
    color: #e6ebff;
    border: 1px solid #343d63;
    border-radius: 8px;
    padding: 8px 14px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #262e4d;
    border-color: #38bdf8;
}
QPushButton:pressed {
    background-color: #313b63;
}
QPushButton:disabled {
    background-color: #141726;
    color: #6b7394;
    border-color: #232842;
}
QPushButton#primaryButton {
    background-color: #5b3fd9;
    border: 1px solid #7c5cff;
    color: #ffffff;
}
QPushButton#primaryButton:hover {
    background-color: #6d50eb;
    border-color: #38bdf8;
}
QPushButton#dangerButton {
    background-color: #351a2b;
    border: 1px solid #7f294c;
    color: #fecdd3;
}
QPushButton#dangerButton:hover {
    background-color: #4c223b;
    border-color: #fb7185;
}
QTextEdit, QPlainTextEdit, QLineEdit, QListWidget, QTreeWidget, QComboBox, QSpinBox {
    background-color: #131726;
    color: #eef2ff;
    border: 1px solid #2b3354;
    border-radius: 8px;
    padding: 8px;
    selection-background-color: #6d4aff;
}
QTextEdit:focus, QPlainTextEdit:focus, QLineEdit:focus, QComboBox:focus, QListWidget:focus, QTreeWidget:focus {
    border-color: #38bdf8;
}
QListWidget::item, QTreeWidget::item {
    padding: 6px 8px;
    border-radius: 5px;
}
QListWidget::item:selected, QTreeWidget::item:selected {
    background-color: #4c3a9e;
    color: #ffffff;
}
QTabWidget::pane {
    border: 1px solid #262d4a;
    border-radius: 10px;
    background-color: #0f1320;
    padding: 4px;
}
QTabBar::tab {
    background-color: #15192b;
    color: #9ca8d4;
    border: 1px solid #242b47;
    padding: 10px 18px;
    margin: 3px 4px 0px 0px;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    font-weight: 600;
}
QTabBar::tab:hover {
    color: #e6ebff;
    border-color: #38bdf8;
}
QTabBar::tab:selected {
    background-color: #4f3ab8;
    color: #ffffff;
    border-color: #7c5cff;
}
QSplitter::handle {
    background-color: #232945;
    width: 3px;
    height: 3px;
}
QSplitter::handle:hover {
    background-color: #38bdf8;
}
QProgressBar {
    background-color: #141829;
    border: 1px solid #283050;
    border-radius: 4px;
    max-height: 6px;
}
QProgressBar::chunk {
    background-color: #38bdf8;
    border-radius: 3px;
}
QStatusBar {
    background-color: #0b0e18;
    color: #93c5fd;
    border-top: 1px solid #1f2540;
}
QScrollBar:vertical {
    background: #0f1320;
    width: 10px;
    border-radius: 5px;
}
QScrollBar::handle:vertical {
    background: #2b3354;
    border-radius: 5px;
    min-height: 24px;
}
QScrollBar::handle:vertical:hover {
    background: #5b3fd9;
}
"""
