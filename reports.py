"""
Экспорт таблиц в Excel и PDF с заголовками столбцов.

PDF строится средствами самого PyQt6 (без reportlab/fpdf), Excel — через
openpyxl; если openpyxl не установлен, сохраняется CSV (открывается в Excel).
"""

import csv
import re
from datetime import datetime

from PyQt6.QtCore import QMarginsF, QRectF, Qt
from PyQt6.QtGui import (QColor, QFont, QPageLayout, QPageSize, QPainter,
                         QPdfWriter, QPen, QTextOption)
from PyQt6.QtWidgets import QFileDialog, QMessageBox

from export_security import protect

# Эмодзи и пиктограммы в PDF вырезаем: цветные шрифты могут ронять PDF-движок Qt.
_EMOJI = re.compile(
    "[\u2190-\u21FF\u2300-\u23FF\u2460-\u27BF\u2900-\u297F\u2B00-\u2BFF"
    "\uFE00-\uFE0F\u200D\U0001F000-\U0001FFFF]"
)


def _pdf_text(value):
  text = str(value if value is not None else "").replace("→", "->")
  return " ".join(_EMOJI.sub("", text).split())


class ReportExporter:

  @staticmethod
  def _extract(table):
    cols = [c for c in range(table.columnCount()) if not table.isColumnHidden(c)]
    headers = []
    for c in cols:
      h = table.horizontalHeaderItem(c)
      headers.append(h.text() if h and h.text() else f"Колонка {c + 1}")
    rows = []
    for r in range(table.rowCount()):
      row = []
      for c in cols:
        it = table.item(r, c)
        row.append(it.text() if it else "")
      rows.append(row)
    return headers, rows

  @staticmethod
  def _ask_path(table, name, ext, flt):
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    path, _ = QFileDialog.getSaveFileName(
        table.window(), "Сохранить отчёт", f"{name}_{stamp}.{ext}", flt
    )
    return path

  @staticmethod
  def to_excel(table, name="Report", title=None, meta=""):
    headers, rows = ReportExporter._extract(table)
    if not headers or not rows:
      QMessageBox.warning(table.window(), "Экспорт", "В таблице нет данных для экспорта.")
      return None
    title = title or name
    path = ReportExporter._ask_path(table, name, "xlsx", "Excel (*.xlsx)")
    if not path:
      return None
    try:
      from openpyxl import Workbook
      from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
      from openpyxl.utils import get_column_letter
    except ImportError:
      csv_path = path.rsplit(".", 1)[0] + ".csv"
      with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow([title])
        if meta:
          w.writerow([meta])
        w.writerow([])
        w.writerow(headers)
        w.writerows(rows)
      QMessageBox.information(
          table.window(), "Экспорт",
          "Пакет openpyxl не установлен, поэтому отчёт сохранён как CSV "
          f"(открывается в Excel):\n{csv_path}",
      )
      return csv_path

    wb = Workbook()
    ws = wb.active
    ws.title = "Отчёт"[:31]
    ncols = len(headers)
    ws.cell(row=1, column=1, value=title).font = Font(size=15, bold=True)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max(ncols, 1))
    if meta:
      ws.cell(row=2, column=1, value=meta).font = Font(size=10, italic=True, color="666666")
      ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=max(ncols, 1))
    head_row = 4
    side = Side(style="thin", color="D0D3E8")
    border = Border(left=side, right=side, top=side, bottom=side)
    for i, h in enumerate(headers, 1):
      c = ws.cell(row=head_row, column=i, value=h)
      c.font = Font(bold=True, color="FFFFFF")
      c.fill = PatternFill("solid", fgColor="5B4BFF")
      c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
      c.border = border
    zebra = PatternFill("solid", fgColor="F3F4FC")
    for ri, row in enumerate(rows, head_row + 1):
      for ci, val in enumerate(row, 1):
        c = ws.cell(row=ri, column=ci, value=val)
        c.alignment = Alignment(vertical="top", wrap_text=True)
        c.border = border
        if ri % 2 == 0:
          c.fill = zebra
    for ci in range(1, ncols + 1):
      longest = max([len(str(headers[ci - 1]))] + [len(str(r[ci - 1])) for r in rows])
      ws.column_dimensions[get_column_letter(ci)].width = min(max(12, longest + 3), 60)
    ws.freeze_panes = ws.cell(row=head_row + 1, column=1)
    ws.auto_filter.ref = f"A{head_row}:{get_column_letter(ncols)}{head_row + len(rows)}"
    try:
      wb.save(path)
    except Exception as e:
      QMessageBox.critical(table.window(), "Экспорт", f"Не удалось сохранить файл:\n{e}")
      return None
    keep, note = protect(path, "xlsx", table.window())
    if not keep:
      QMessageBox.warning(table.window(), "Экспорт", note)
      return None
    QMessageBox.information(table.window(), "Экспорт", f"Отчёт сохранён ({note}):\n{path}")
    return path

  @staticmethod
  def to_pdf(table, name="Report", title=None, meta=""):
    headers, rows = ReportExporter._extract(table)
    if not headers or not rows:
      QMessageBox.warning(table.window(), "Экспорт", "В таблице нет данных для экспорта.")
      return None
    title = title or name
    path = ReportExporter._ask_path(table, name, "pdf", "PDF (*.pdf)")
    if not path:
      return None
    try:
      ReportExporter._draw_pdf(
          path, _pdf_text(title), _pdf_text(meta),
          [_pdf_text(h) for h in headers],
          [[_pdf_text(v) for v in row] for row in rows],
      )
    except Exception as e:
      QMessageBox.critical(table.window(), "Экспорт", f"Не удалось создать PDF:\n{e}")
      return None
    keep, note = protect(path, "pdf", table.window())
    if not keep:
      QMessageBox.warning(table.window(), "Экспорт", note)
      return None
    QMessageBox.information(table.window(), "Экспорт", f"Отчёт сохранён ({note}):\n{path}")
    return path

  @staticmethod
  def _draw_pdf(path, title, meta, headers, rows):
    """Рисует таблицу напрямую через QPainter (без HTML-вёрстки Qt)."""
    writer = QPdfWriter(path)
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageOrientation(QPageLayout.Orientation.Landscape)
    writer.setPageMargins(QMarginsF(10, 10, 10, 10), QPageLayout.Unit.Millimeter)
    writer.setResolution(150)

    painter = QPainter(writer)
    try:
      W, H = writer.width(), writer.height()
      base = QFont("Arial", 8)
      bold = QFont("Arial", 8, QFont.Weight.Bold)
      big = QFont("Arial", 15, QFont.Weight.Bold)
      pad = 6
      n = len(headers)

      painter.setFont(base)
      fm = painter.fontMetrics()
      painter.setFont(bold)
      fmb = painter.fontMetrics()

      # ширины колонок по содержимому (по первым 400 строкам), затем под ширину страницы
      natural = []
      for c in range(n):
        w = fmb.horizontalAdvance(headers[c])
        for r in rows[:400]:
          w = max(w, fm.horizontalAdvance(r[c]))
        natural.append(min(w, int(W * 0.4)) + 2 * pad)
      total = sum(natural) or 1
      widths = [max(50, int(x * W / total)) for x in natural]
      widths[widths.index(max(widths))] += W - sum(widths)

      opt = QTextOption(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
      opt.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)

      def row_height(cells, font):
        painter.setFont(font)
        h = 0
        for c, text in enumerate(cells):
          rect = painter.boundingRect(QRectF(0, 0, widths[c] - 2 * pad, 100000), text, opt)
          h = max(h, rect.height())
        return int(h) + 2 * pad

      grid = QPen(QColor("#d0d3e8"))
      footer_h = fm.height() * 2
      state = {"page": 1, "y": 0}

      def footer():
        painter.setFont(base)
        painter.setPen(QColor("#666666"))
        painter.drawText(
            QRectF(0, H - fm.height(), W, fm.height()),
            f"Стр. {state['page']}",
            QTextOption(Qt.AlignmentFlag.AlignRight),
        )

      def draw_row(cells, y, h, font, fill, text_color):
        painter.fillRect(QRectF(0, y, W, h), fill)
        painter.setFont(font)
        x = 0
        for c, text in enumerate(cells):
          painter.setPen(text_color)
          painter.drawText(
              QRectF(x + pad, y + pad, widths[c] - 2 * pad, h - 2 * pad), text, opt
          )
          x += widths[c]
        painter.setPen(grid)
        painter.drawLine(0, int(y + h), W, int(y + h))
        x = 0
        for c in range(n + 1):
          painter.drawLine(int(x), int(y), int(x), int(y + h))
          if c < n:
            x += widths[c]

      # заголовок отчёта
      y = 0
      painter.setFont(big)
      painter.setPen(QColor("#1c2038"))
      painter.drawText(QRectF(0, y, W, painter.fontMetrics().height() + 4), title)
      y += painter.fontMetrics().height() + 10
      painter.setFont(base)
      painter.setPen(QColor("#666666"))
      for line in [meta, f"Записей: {len(rows)}"]:
        if line:
          painter.drawText(QRectF(0, y, W, fm.height() + 2), line)
          y += fm.height() + 4
      y += 8

      head_fill, head_text = QColor("#5b4bff"), QColor("#ffffff")
      head_h = row_height(headers, bold)
      draw_row(headers, y, head_h, bold, head_fill, head_text)
      y += head_h

      for i, cells in enumerate(rows):
        h = row_height(cells, base)
        if y + h > H - footer_h:
          footer()
          writer.newPage()
          state["page"] += 1
          y = 0
          draw_row(headers, y, head_h, bold, head_fill, head_text)
          y += head_h
        fill = QColor("#f3f4fc") if i % 2 else QColor("#ffffff")
        draw_row(cells, y, h, base, fill, QColor("#1c2038"))
        y += h
      footer()
    finally:
      painter.end()