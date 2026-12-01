"""
Защита файлов экспорта (PDF и Excel) паролем.

Пароль задаётся ЗДЕСЬ, в коде (или переменной окружения LIB_EXPORT_PASSWORD) —
его знают только те, кому разрешено открывать отчёты. Чтобы отключить защиту,
оставьте пароль пустым (не рекомендуется для журналов безопасности).

Нужные пакеты (один раз):  pip install pypdf cryptography msoffcrypto-tool
  • PDF   — pypdf (+ cryptography для шифрования AES-256);
  • Excel — msoffcrypto-tool (настоящий пароль на открытие файла).
Если пакета нет, программа спросит, сохранять ли файл без пароля, —
молча незащищённый файл она не оставляет.
"""

import os
import shutil
import sys

from PyQt6.QtWidgets import QMessageBox


EXPORT_PASSWORD = "Ljrnjh07011969)"



def get_password():
  return os.environ.get("LIB_EXPORT_PASSWORD") or EXPORT_PASSWORD


class _Missing(Exception):
  pass


_PIP = "pip install pypdf cryptography msoffcrypto-tool"


def _protect_pdf(path, pwd):
  try:
    from pypdf import PdfReader, PdfWriter
  except ImportError as e:
    raise _Missing(f"pypdf ({e})") from e
  writer = PdfWriter(clone_from=PdfReader(path))
  try:
    writer.encrypt(user_password=pwd, owner_password=pwd + "#owner",
                   algorithm="AES-256")
    algo = "AES-256"
  except Exception:
    # нет пакета cryptography — шифруем встроенным RC4 (слабее, но пароль нужен)
    writer = PdfWriter(clone_from=PdfReader(path))
    writer.encrypt(user_password=pwd, owner_password=pwd + "#owner",
                   algorithm="RC4-128")
    algo = "RC4-128 (для AES-256 установите пакет cryptography)"
  tmp = path + ".tmp"
  with open(tmp, "wb") as f:
    writer.write(f)
  shutil.move(tmp, path)
  return algo


def _protect_xlsx(path, pwd):
  try:
    import msoffcrypto
    from msoffcrypto.format.ooxml import OOXMLFile
  except ImportError as e:
    raise _Missing(f"msoffcrypto-tool ({e})") from e
  tmp = path + ".tmp"
  with open(path, "rb") as src, open(tmp, "wb") as dst:
    OOXMLFile(src).encrypt(pwd, dst)
  shutil.move(tmp, path)
  return "шифрование Office"


def protect(path, kind, parent=None):
  """Защищает файл паролем. kind: 'pdf' | 'xlsx'.
  Возвращает (сохранить_файл, пояснение). Если защиту применить нельзя и
  пользователь отказался сохранять без пароля — файл удаляется."""
  pwd = get_password()
  if not pwd:
    return True, "без пароля (защита отключена в export_security.py)"
  try:
    algo = _protect_pdf(path, pwd) if kind == "pdf" else _protect_xlsx(path, pwd)
    return True, f"защищён паролем ({algo})"
  except _Missing as e:
    reason = (
        f"Не найден пакет: {e}\n\n"
        f"Программа запущена этим Python:\n{sys.executable}\n\n"
        "Установите пакеты именно в него (PyCharm: Терминал внизу или команда):\n"
        f'"{sys.executable}" -m pip install pypdf cryptography msoffcrypto-tool'
    )
  except Exception as e:
    reason = f"ошибка защиты: {e}"
  box = QMessageBox(parent)
  box.setIcon(QMessageBox.Icon.Warning)
  box.setWindowTitle("Файл не удалось защитить")
  box.setText(f"Не удалось поставить пароль на файл.\n\n{reason}")
  box.setInformativeText("Сохранить файл БЕЗ пароля?")
  btn_yes = box.addButton("Сохранить без пароля", QMessageBox.ButtonRole.DestructiveRole)
  btn_no = box.addButton("Отмена", QMessageBox.ButtonRole.RejectRole)
  box.setDefaultButton(btn_no)
  box.exec()
  if box.clickedButton() is btn_yes:
    return True, "сохранён БЕЗ пароля"
  try:
    os.remove(path)
  except OSError:
    pass
  return False, "файл не сохранён (защита не применена)"