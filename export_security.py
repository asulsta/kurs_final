"""
Защита файлов экспорта (PDF и Excel) паролем.

Пароль берётся только из переменной окружения LIB_EXPORT_PASSWORD.
Если пароль или необходимый криптографический пакет отсутствует, экспорт
не оставляет незашифрованный файл. Слабые алгоритмы не используются.

Нужные пакеты: pip install pypdf cryptography msoffcrypto-tool
"""

import os
import shutil
import sys

from PyQt6.QtWidgets import QMessageBox


def get_password():
  return os.environ.get("LIB_EXPORT_PASSWORD", "").strip()


class _Missing(Exception):
  pass


def _protect_pdf(path, pwd):
  try:
    from pypdf import PdfReader, PdfWriter
    import cryptography  # noqa: F401
  except ImportError as e:
    raise _Missing(f"pypdf/cryptography ({e})") from e

  writer = PdfWriter(clone_from=PdfReader(path))
  writer.encrypt(
      user_password=pwd,
      owner_password=pwd + "#owner",
      algorithm="AES-256",
  )
  tmp = path + ".tmp"
  try:
    with open(tmp, "wb") as f:
      writer.write(f)
    shutil.move(tmp, path)
  finally:
    if os.path.exists(tmp):
      os.remove(tmp)
  return "AES-256"


def _protect_xlsx(path, pwd):
  try:
    from msoffcrypto.format.ooxml import OOXMLFile
  except ImportError as e:
    raise _Missing(f"msoffcrypto-tool ({e})") from e

  tmp = path + ".tmp"
  try:
    with open(path, "rb") as src, open(tmp, "wb") as dst:
      OOXMLFile(src).encrypt(pwd, dst)
    shutil.move(tmp, path)
  finally:
    if os.path.exists(tmp):
      os.remove(tmp)
  return "шифрование Office"


def protect(path, kind, parent=None):
  """Защищает PDF/XLSX. При невозможности шифрования удаляет открытый файл."""
  pwd = get_password()
  if not pwd:
    reason = "Не задана переменная окружения LIB_EXPORT_PASSWORD."
  else:
    try:
      algo = _protect_pdf(path, pwd) if kind == "pdf" else _protect_xlsx(path, pwd)
      return True, f"защищён паролем ({algo})"
    except _Missing as e:
      reason = (
          f"Не найден криптографический пакет: {e}\n\n"
          f"Используемый Python: {sys.executable}\n"
          "Установите зависимости из requirements.txt."
      )
    except Exception as e:
      reason = f"Ошибка шифрования: {e}"

  # Fail closed: не оставляем конфиденциальный отчёт в открытом виде.
  try:
    if os.path.exists(path):
      os.remove(path)
  except OSError:
    pass

  QMessageBox.warning(
      parent,
      "Экспорт отменён",
      "Файл не сохранён, поскольку не удалось применить шифрование.\n\n"
      + reason,
  )
  return False, "файл не сохранён: защита не применена"
