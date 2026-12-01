"""
Выбор периода для журнала одним списком:

    За всё время · Сегодня · Вчера · 7 дней · 30 дней · 📅 Выбрать день…

«Выбрать день…» открывает окно с календарём; выбранный день остаётся в списке
(например, «📅 28 ноября 2026, сб») и фильтрует журнал по этой дате.
"""

from datetime import date, timedelta

from PyQt6.QtCore import QDate, QLocale, Qt
from PyQt6.QtWidgets import (QCalendarWidget, QComboBox, QDialog, QHBoxLayout,
                             QLabel, QPushButton, QVBoxLayout)

_MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля",
           "августа", "сентября", "октября", "ноября", "декабря"]
_WEEKDAYS = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]
_PICK = "__pick__"
_DAY = "day:"   # данные пункта с выбранным днём: «day:2026-11-28» (строка надёжнее объекта date)


def _day_of(data):
  """date из данных пункта или None."""
  if isinstance(data, str) and data.startswith(_DAY):
    try:
      return date.fromisoformat(data[len(_DAY):])
    except ValueError:
      return None
  return None

_PRESETS = [
    ("За всё время", (None, None)),
    ("Сегодня", (0, 0)),
    ("Вчера", (1, 1)),
    ("Последние 7 дней", (6, 0)),
    ("Последние 30 дней", (29, 0)),
]


def day_title(d):
  base = f"{d.day} {_MONTHS[d.month - 1]} {d.year}, {_WEEKDAYS[d.weekday()]}"
  today = date.today()
  if d == today:
    return f"Сегодня, {d.day} {_MONTHS[d.month - 1]}"
  if d == today - timedelta(days=1):
    return f"Вчера, {d.day} {_MONTHS[d.month - 1]}"
  return base


class DayDialog(QDialog):
  """Окно выбора дня: календарь + быстрые кнопки."""

  def __init__(self, parent=None, current=None):
    super().__init__(parent)
    self.setWindowTitle("Выбор дня")
    self.setModal(True)

    lay = QVBoxLayout(self)
    lay.setContentsMargins(18, 16, 18, 16)
    lay.setSpacing(12)

    title = QLabel("📅 Показать действия за день")
    title.setProperty("role", "title")
    lay.addWidget(title)

    self.cal = QCalendarWidget()
    self.cal.setLocale(QLocale(QLocale.Language.Russian))
    self.cal.setFirstDayOfWeek(Qt.DayOfWeek.Monday)
    self.cal.setGridVisible(False)
    self.cal.setVerticalHeaderFormat(
        QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
    self.cal.setMaximumDate(QDate.currentDate())
    self.cal.setMinimumSize(360, 270)
    d = current or date.today()
    self.cal.setSelectedDate(QDate(d.year, d.month, d.day))
    self.cal.activated.connect(lambda _d: self.accept())   # двойной клик / Enter
    lay.addWidget(self.cal)

    quick = QHBoxLayout()
    quick.setSpacing(8)
    for text, days in (("Сегодня", 0), ("Вчера", 1), ("Позавчера", 2)):
      b = QPushButton(text)
      b.setProperty("role", "secondary")
      b.clicked.connect(lambda _=False, n=days: self._pick(n))
      quick.addWidget(b)
    lay.addLayout(quick)

    hint = QLabel("Двойной клик по дате — сразу показать.")
    hint.setProperty("role", "muted")
    lay.addWidget(hint)

    row = QHBoxLayout()
    row.addStretch()
    cancel = QPushButton("Отмена")
    cancel.setProperty("role", "secondary")
    cancel.clicked.connect(self.reject)
    ok = QPushButton("Показать")
    ok.setDefault(True)
    ok.clicked.connect(self.accept)
    row.addWidget(cancel)
    row.addWidget(ok)
    lay.addLayout(row)

  def _pick(self, days_ago):
    d = date.today() - timedelta(days=days_ago)
    self.cal.setSelectedDate(QDate(d.year, d.month, d.day))
    self.accept()

  def selected(self):
    return self.cal.selectedDate().toPyDate()


class PeriodPicker(QComboBox):
  """Список периодов + выбор конкретного дня. Использовать как обычный QComboBox:
  сигнал currentIndexChanged срабатывает при любой смене периода,
  а границы дат даёт date_range(today)."""

  def __init__(self, parent=None):
    super().__init__(parent)
    for text, val in _PRESETS:
      self.addItem(text, val)
    self.addItem("📅  Выбрать день…", _PICK)
    self._last = 0
    self.setMinimumWidth(210)
    self.setToolTip("Период журнала или конкретный день")
    self.activated.connect(self._on_activated)

  def _on_activated(self, index):
    if self.itemData(index) == _PICK:
      dlg = DayDialog(self.window(), _day_of(self.itemData(self._last)))
      if dlg.exec() == QDialog.DialogCode.Accepted:
        self.set_day(dlg.selected())
      else:
        self.blockSignals(True)
        self.setCurrentIndex(self._last)
        self.blockSignals(False)
        self.currentIndexChanged.emit(self._last)
    else:
      self._last = index

  def set_day(self, d):
    """Выбрать конкретный день (datetime.date)."""
    self.blockSignals(True)
    for i in reversed(range(self.count())):
      if _day_of(self.itemData(i)):
        self.removeItem(i)
    pos = self.count() - 1                  # перед пунктом «Выбрать день…»
    self.insertItem(pos, "📅  " + day_title(d), _DAY + d.isoformat())
    self.setCurrentIndex(pos)
    self._last = pos
    self.blockSignals(False)
    self.currentIndexChanged.emit(pos)

  def date_range(self, today):
    """(с, по) для выборки: даты или None, если ограничения нет."""
    data = self.currentData()
    if data == _PICK:
      data = self.itemData(self._last)
    day = _day_of(data)
    if day:
      return day, day
    start, end = data if isinstance(data, tuple) else (None, None)
    return (
        today - timedelta(days=start) if start is not None else None,
        today - timedelta(days=end) if end is not None else None,
    )