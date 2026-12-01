"""
Современная тема оформления для PyQt6-приложения (QSS).

Подключение — одна строка в main.py после создания QApplication:

    from theme import apply_theme
    app = QApplication(sys.argv)
    apply_theme(app, "dark")      # или "light"

Дополнительно (необязательно), без изменения логики:
    button.setProperty("role", "danger")      # красная кнопка (удалить, уволить)
    button.setProperty("role", "secondary")   # спокойная кнопка (отмена, экспорт)
    label.setProperty("role", "title")        # крупный заголовок
    label.setProperty("role", "muted")        # приглушённый текст
После смены property вызовите widget.style().unpolish(widget); widget.style().polish(widget).
"""

from PyQt6.QtCore import QEvent, QObject, Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QComboBox,
                             QLineEdit, QPushButton, QTableView, QTabWidget)

PALETTES = {
    "dark": {
        "bg": "#0f1220",
        "surface": "#171b2e",
        "surface2": "#1f2440",
        "border": "#2c3355",
        "text": "#e8eaf6",
        "muted": "#8d94b8",
        "accent": "#7c6cff",
        "accent_hover": "#9084ff",
        "accent_press": "#6657e6",
        "on_accent": "#ffffff",
        "danger": "#ff5c7a",
        "danger_hover": "#ff7b93",
        "row_alt": "#1a1f36",
        "select": "#2a2f57",
    },
    "light": {
        "bg": "#f4f5fb",
        "surface": "#ffffff",
        "surface2": "#eef0fa",
        "border": "#d9dcef",
        "text": "#1c2038",
        "muted": "#6b7194",
        "accent": "#5b4bff",
        "accent_hover": "#7466ff",
        "accent_press": "#4a3ce0",
        "on_accent": "#ffffff",
        "danger": "#e5384f",
        "danger_hover": "#f05a6e",
        "row_alt": "#f7f8fd",
        "select": "#e3e0ff",
    },
}

_QSS = """
* {{
    font-family: "Segoe UI", "Inter", "Roboto", "Helvetica Neue", sans-serif;
    font-size: 13px;
    outline: none;
}}

QMainWindow, QDialog, QWidget#centralwidget {{
    background: {bg};
}}
QWidget {{
    color: {text};
}}
QDialog, QMessageBox, QInputDialog {{
    background: {bg};
}}

/* ---------- Текст ---------- */
QLabel {{
    background: transparent;
}}
QLabel[role="title"] {{
    font-size: 22px;
    font-weight: 700;
}}
QLabel[role="muted"] {{
    color: {muted};
}}

/* ---------- Вкладки ---------- */
QTabWidget::pane {{
    border: 1px solid {border};
    border-radius: 14px;
    background: {surface};
    top: -1px;
}}
QTabBar {{
    background: transparent;
}}
QTabBar::tab {{
    background: transparent;
    color: {muted};
    padding: 10px 20px;
    margin-right: 4px;
    border: none;
    border-top-left-radius: 10px;
    border-top-right-radius: 10px;
    font-weight: 600;
}}
QTabBar::tab:hover {{
    color: {text};
    background: {surface2};
}}
QTabBar::tab:selected {{
    color: {accent};
    background: {surface};
    border-bottom: 3px solid {accent};
}}
/* Боковое меню (вкладки слева) */
QTabWidget[sidebar="true"]::pane {{
    border-top-left-radius: 0px;
    border-bottom-left-radius: 0px;
}}
QTabWidget[sidebar="true"] > QTabBar::tab {{
    min-width: 170px;
    padding: 13px 20px;
    margin: 3px 10px 3px 0px;
    text-align: left;
    border-radius: 10px;
    border-bottom: none;
}}
QTabWidget[sidebar="true"] > QTabBar::tab:selected {{
    background: {accent};
    color: {on_accent};
    border-bottom: none;
}}
QTabWidget[sidebar="true"] > QTabBar::tab:hover:!selected {{
    background: {surface2};
    color: {text};
}}

/* ---------- Кнопки ---------- */
QPushButton {{
    background: {accent};
    color: {on_accent};
    border: none;
    border-radius: 10px;
    padding: 9px 18px;
    font-weight: 600;
    min-height: 20px;
}}
QPushButton:hover {{ background: {accent_hover}; }}
QPushButton:pressed {{ background: {accent_press}; }}
QPushButton:disabled {{
    background: {surface2};
    color: {muted};
}}
QPushButton[role="secondary"] {{
    background: {surface2};
    color: {text};
    border: 1px solid {border};
}}
QPushButton[role="secondary"]:hover {{
    border-color: {accent};
    color: {accent};
}}
QPushButton[role="danger"] {{
    background: {danger};
}}
QPushButton[role="danger"]:hover {{ background: {danger_hover}; }}

/* ---------- Поля ввода ---------- */
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox,
QDateEdit, QDateTimeEdit, QComboBox {{
    background: {surface2};
    border: 1px solid {border};
    border-radius: 10px;
    padding: 8px 12px;
    selection-background-color: {accent};
    selection-color: {on_accent};
    min-height: 20px;
}}
QLineEdit:hover, QTextEdit:hover, QComboBox:hover,
QSpinBox:hover, QDateEdit:hover {{
    border-color: {muted};
}}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QSpinBox:focus,
QDoubleSpinBox:focus, QDateEdit:focus, QDateTimeEdit:focus, QComboBox:focus {{
    border: 1px solid {accent};
}}
QLineEdit:disabled, QComboBox:disabled {{
    color: {muted};
}}
QComboBox::drop-down {{
    border: none;
    width: 28px;
}}
QComboBox QAbstractItemView {{
    background: {surface};
    border: 1px solid {border};
    border-radius: 8px;
    padding: 4px;
    selection-background-color: {select};
    selection-color: {text};
}}

/* ---------- Таблицы ---------- */
QTableView, QTableWidget, QTreeView, QListView, QListWidget {{
    background: {surface};
    alternate-background-color: {row_alt};
    border: 1px solid {border};
    border-radius: 12px;
    gridline-color: transparent;
    selection-background-color: {select};
    selection-color: {text};
}}
QTableView::item, QTableWidget::item, QListWidget::item {{
    padding: 6px 8px;
    border: none;
}}
QTableView::item:hover, QTableWidget::item:hover, QListWidget::item:hover {{
    background: {surface2};
}}
QTableView::item:selected, QTableWidget::item:selected, QListWidget::item:selected {{
    background: {select};
    color: {text};
}}
QHeaderView {{
    background: transparent;
}}
QHeaderView::section {{
    background: {surface2};
    color: {muted};
    padding: 10px 8px;
    border: none;
    border-bottom: 1px solid {border};
    font-weight: 700;
    font-size: 12px;
    text-transform: uppercase;
}}
QTableCornerButton::section {{
    background: {surface2};
    border: none;
}}

/* ---------- Группы, рамки ---------- */
QGroupBox {{
    background: {surface};
    border: 1px solid {border};
    border-radius: 14px;
    margin-top: 16px;
    padding: 18px 14px 14px 14px;
    font-weight: 700;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 16px;
    padding: 0 8px;
    color: {accent};
    background: {bg};
}}
QFrame[frameShape="4"], QFrame[frameShape="5"] {{
    color: {border};
}}

/* ---------- Чекбоксы и радио ---------- */
QCheckBox, QRadioButton {{
    spacing: 8px;
    background: transparent;
}}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 18px;
    height: 18px;
    border: 2px solid {border};
    background: {surface2};
}}
QCheckBox::indicator {{ border-radius: 6px; }}
QRadioButton::indicator {{ border-radius: 10px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{
    border-color: {accent};
}}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {{
    background: {accent};
    border-color: {accent};
}}

/* ---------- Прокрутка ---------- */
QScrollBar:vertical {{
    background: transparent;
    width: 12px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {border};
    border-radius: 4px;
    min-height: 32px;
}}
QScrollBar::handle:vertical:hover {{ background: {muted}; }}
QScrollBar:horizontal {{
    background: transparent;
    height: 12px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: {border};
    border-radius: 4px;
    min-width: 32px;
}}
QScrollBar::handle:horizontal:hover {{ background: {muted}; }}
QScrollBar::add-line, QScrollBar::sub-line,
QScrollBar::add-page, QScrollBar::sub-page {{
    background: none;
    border: none;
    width: 0;
    height: 0;
}}

/* ---------- Карточки главного окна ---------- */
QFrame#HeaderCard {{
    background: {surface};
    border: 1px solid {border};
    border-radius: 14px;
}}
QLabel#RoleBadge {{
    background: {select};
    color: {accent};
    border-radius: 10px;
    padding: 4px 12px;
    font-weight: 700;
}}
QFrame#EmptyCard {{
    background: {surface};
    border: 2px dashed {border};
    border-radius: 14px;
}}
QFrame#EmptyCard QLabel {{
    background: transparent;
}}

/* ---------- Прочее ---------- */
QProgressBar {{
    background: {surface2};
    border: none;
    border-radius: 8px;
    text-align: center;
    height: 16px;
}}
QProgressBar::chunk {{
    background: {accent};
    border-radius: 8px;
}}
QToolTip {{
    background: {surface2};
    color: {text};
    border: 1px solid {border};
    border-radius: 8px;
    padding: 6px 10px;
}}
QMenuBar {{
    background: {surface};
    border-bottom: 1px solid {border};
}}
QMenuBar::item:selected {{ background: {select}; border-radius: 6px; }}
QMenu {{
    background: {surface};
    border: 1px solid {border};
    border-radius: 10px;
    padding: 6px;
}}
QMenu::item {{ padding: 8px 22px; border-radius: 6px; }}
QMenu::item:selected {{ background: {select}; }}

/* ---------- Календарь (выбор даты) ---------- */
QCalendarWidget {{ background: {surface}; border: none; }}
QCalendarWidget QWidget#qt_calendar_navigationbar {{
    background: {surface2};
    border-radius: 8px;
}}
QCalendarWidget QToolButton {{
    background: transparent;
    color: {text};
    border: none;
    border-radius: 6px;
    padding: 6px 10px;
    font-weight: 600;
    min-height: 0;
}}
QCalendarWidget QToolButton:hover {{ background: {select}; }}
QCalendarWidget QToolButton::menu-indicator {{ image: none; }}
QCalendarWidget QSpinBox {{ min-height: 0; padding: 2px 6px; }}
QCalendarWidget QAbstractItemView:enabled {{
    background: {surface};
    color: {text};
    selection-background-color: {accent};
    selection-color: {on_accent};
    outline: 0;
    font-size: 13px;
}}
QCalendarWidget QAbstractItemView:disabled {{ color: {muted}; }}
QStatusBar {{
    background: {surface};
    color: {muted};
    border-top: 1px solid {border};
}}
QSplitter::handle {{ background: {border}; }}
"""


def build_stylesheet(mode: str = "dark") -> str:
    """Возвращает готовую QSS-строку для выбранной палитры."""
    return _QSS.format(**PALETTES.get(mode, PALETTES["dark"]))


_current_mode = "dark"


def get_current_theme() -> str:
    """Возвращает текущий режим: "dark" или "light"."""
    return _current_mode


_DANGER_WORDS = ("удал", "уволи", "delete", "drop", "remove")
_SECONDARY_WORDS = ("отмен", "закры", "cancel", "close", "назад", "экспорт",
                    "обнов", "refresh", "excel", "pdf")


def _repolish(w):
    w.style().unpolish(w)
    w.style().polish(w)


class _AutoPolisher(QObject):
    """Перехватывает показ виджетов и приводит их к современному виду
    автоматически — код окон менять не нужно."""

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Show and not obj.property("_polished"):
            try:
                self._polish(obj)
            except Exception:
                pass  # оформление никогда не должно ломать приложение
        return False

    def _polish(self, obj):
        if isinstance(obj, QPushButton):
            obj.setProperty("_polished", True)
            obj.setCursor(Qt.CursorShape.PointingHandCursor)
            if not obj.property("role"):
                t = obj.text().lower()
                if any(w in t for w in _DANGER_WORDS):
                    obj.setProperty("role", "danger")
                elif any(w in t for w in _SECONDARY_WORDS):
                    obj.setProperty("role", "secondary")
                _repolish(obj)

        elif isinstance(obj, QTabWidget):
            obj.setProperty("_polished", True)
            # только самый верхний набор вкладок превращаем в боковое меню
            p = obj.parentWidget()
            while p is not None:
                if isinstance(p, QTabWidget):
                    return
                p = p.parentWidget()
            # вкладки всегда горизонтальные, подписи не обрезаются
            obj.setTabPosition(QTabWidget.TabPosition.North)
            obj.setElideMode(Qt.TextElideMode.ElideNone)
            obj.tabBar().setExpanding(False)

        elif isinstance(obj, QTableView):  # включает QTableWidget
            obj.setProperty("_polished", True)
            obj.setAlternatingRowColors(True)
            obj.setShowGrid(False)
            obj.verticalHeader().setVisible(False)
            obj.verticalHeader().setDefaultSectionSize(38)
            hh = obj.horizontalHeader()
            hh.setStretchLastSection(True)
            hh.setHighlightSections(False)
            obj.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            obj.setWordWrap(False)

        elif isinstance(obj, QLineEdit):
            obj.setProperty("_polished", True)
            obj.setMinimumHeight(38)

        elif isinstance(obj, QComboBox):
            obj.setProperty("_polished", True)
            obj.setMinimumHeight(38)


_polisher = None


def apply_theme(app: QApplication, mode: str = "dark", auto_polish: bool = True) -> None:
    """Применяет тему ко всему приложению.

    auto_polish=True — дополнительно автоматически: горизонтальные вкладки,
    аккуратные таблицы, цвета кнопок по их тексту.
    """
    global _polisher, _current_mode
    _current_mode = mode if mode in PALETTES else "dark"
    app.setStyle("Fusion")  # единая основа на всех ОС
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(build_stylesheet(mode))
    if auto_polish and _polisher is None:
        _polisher = _AutoPolisher(app)
        app.installEventFilter(_polisher)