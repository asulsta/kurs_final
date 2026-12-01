import faulthandler
import os
import re
import sys
import traceback

from PyQt6.QtWidgets import QApplication, QDialog, QMessageBox

from action_log import ActionLog, install_login_watch
from auth_window import AuthWindow
from database import DatabaseManager
from main_window import MainWindow
from password_dialog import ChangePasswordDialog
from theme import apply_theme
from two_facthor_window import TwoFactorWindow


_BASE = os.path.dirname(os.path.abspath(__file__))
# Падения самого Qt («вылет без ошибки») пишутся в crash.log рядом с программой
_crash_log = open(os.path.join(_BASE, "crash.log"), "a", encoding="utf-8")
faulthandler.enable(file=_crash_log)


def _excepthook(exc_type, exc, tb):
  """Любая необработанная ошибка — в error.log и в окно, а не молчаливый вылет."""
  text = "".join(traceback.format_exception(exc_type, exc, tb))
  try:
    with open(os.path.join(_BASE, "error.log"), "a", encoding="utf-8") as f:
      f.write(text + "\n")
  except Exception:
    pass
  print(text, file=sys.stderr)
  try:
    QMessageBox.critical(None, "Ошибка программы", text[-1500:])
  except Exception:
    pass


sys.excepthook = _excepthook

# Неудачные входы (подбор пароля, вход уволенного) попадают в журнал с оценкой риска
try:
  install_login_watch(ActionLog())
except Exception:
  pass


def _telegram_error_text(msg):
  """Текст ошибки 2FA без секретов: токен бота из адреса запроса скрывается."""
  text = str(msg)
  text = re.sub(r"bot\d+:[A-Za-z0-9_\-]+", "bot***", text)
  text = re.sub(r"https?://\S+", "<адрес скрыт>", text)
  hint = ""
  if any(k in text for k in ("getaddrinfo", "resolve", "Max retries", "timed out")):
    hint = (
        "\n\nНет связи с Telegram. Проверьте интернет, DNS (например, "
        "8.8.8.8) или VPN: сайт api.telegram.org должен открываться."
    )
  return f"Не удалось отправить код в Telegram:\n{text[:300]}{hint}"


class LibraryApp:

  def __init__(self):
    self.app = QApplication(sys.argv)
    apply_theme(self.app, "dark")  # тема до показа любых окон
    self.db = DatabaseManager()
    self.auth_win = None
    self.tfa_win = None
    self.main_win = None

  def run(self):
    self.auth_win = AuthWindow(self.db)
    self.auth_win.login_success.connect(self.handle_login_success)
    self.auth_win.show()
    return self.app.exec()

  def handle_login_success(self):
    self.auth_win.hide()

    # Для библиотекарей отправляем код в Telegram.
    # Для читателей (Role_Reader) код не отправляется — будет вызов Google.
    if self.db.current_role != "Role_Reader":
      ok, msg = self.db.send_2fa_code()
      if not ok:
        QMessageBox.critical(
            None, "Ошибка 2FA", _telegram_error_text(msg)
        )
        self.auth_win.show()
        return

    # Открываем окно 2FA
    self.tfa_win = TwoFactorWindow(self.db)
    self.tfa_win.verification_success.connect(self.show_main)
    self.tfa_win.show()

  def _must_change_password(self):
    """True, если пользователю выдан временный пароль и его надо сменить."""
    try:
      rows = self.db.get_list("EXEC dbo.sp_PasswordStatus")
      return bool(rows and rows[0][0])
    except Exception:
      return False

  def show_main(self):
    """Переход в главное окно после успешной проверки 2FA"""
    try:
      # Для новой учётной записи требуем сменить индивидуальный временный пароль.
      if self._must_change_password():
        dlg = ChangePasswordDialog(self.db, forced=True)
        if dlg.exec() != QDialog.DialogCode.Accepted:
          # отказался менять пароль — возвращаем на окно входа
          self.auth_win.show()
          if self.tfa_win is not None:
            self.tfa_win.close()
            self.tfa_win = None
          return

      self.main_win = MainWindow(self.db, self.auth_win)
      self.main_win.show()
      # Окно 2FA закрываем только после показа главного,
      # иначе Qt может завершить приложение (нет видимых окон).
      if self.tfa_win is not None:
        self.tfa_win.close()
        self.tfa_win = None
    except Exception as e:
      QMessageBox.critical(
          None,
          "Ошибка запуска",
          f"Не удалось открыть главное окно:\n{str(e)}",
      )


if __name__ == "__main__":
  client_app = LibraryApp()
  sys.exit(client_app.run())