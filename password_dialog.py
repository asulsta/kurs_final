"""
Окно смены пароля.

forced=True  — окно показывается сразу после входа пользователю с временным
               паролем; закрыть его, не сменив пароль, нельзя (можно только
               выйти обратно на окно входа).
forced=False — добровольная смена пароля из главного окна.

Пароль меняется в самой базе SQL Server (sp_password) — пользователь меняет
свой пароль, указав текущий; после этого сбрасывается признак «нужно сменить».
"""

import re

import pyodbc
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from action_log import ActionLog

MIN_LENGTH = 12

def validate_new_password(old, new, confirm, login=""):
  """Возвращает текст ошибки или None, если пароль подходит."""
  if not old:
    return "Введите текущий пароль."
  if len(new) < MIN_LENGTH:
    return f"Новый пароль должен быть не короче {MIN_LENGTH} символов."
  if len(new) > 128:
    return "Новый пароль слишком длинный (максимум 128 символов)."
  if not re.search(r"[A-Z]", new):
    return "Добавьте хотя бы одну заглавную латинскую букву."
  if not re.search(r"[a-z]", new):
    return "Добавьте хотя бы одну строчную латинскую букву."
  if not re.search(r"\d", new):
    return "Добавьте хотя бы одну цифру."
  if not re.search(r"[^A-Za-z0-9]", new):
    return "Добавьте хотя бы один специальный символ."
  if new == old:
    return "Новый пароль должен отличаться от текущего."
  if login and login.lower() in new.lower():
    return "Пароль не должен содержать ваш логин."
  if new != confirm:
    return "Новый пароль и подтверждение не совпадают."
  return None


class ChangePasswordDialog(QDialog):

  def __init__(self, db, forced=False, parent=None):
    super().__init__(parent)
    self.db = db
    self.forced = forced
    self.setWindowTitle("Смена пароля")
    self.setModal(True)
    self.setMinimumWidth(460)

    lay = QVBoxLayout(self)
    lay.setSpacing(12)

    title = QLabel("🔑 Смена пароля")
    title.setProperty("role", "title")
    lay.addWidget(title)

    info = QLabel(
        "Вы вошли с временным паролем. Придумайте свой собственный пароль, "
        "чтобы продолжить работу."
        if forced
        else "Введите текущий пароль и придумайте новый."
    )
    info.setWordWrap(True)
    info.setProperty("role", "muted")
    lay.addWidget(info)

    form = QFormLayout()
    self.old_in = QLineEdit()
    self.new_in = QLineEdit()
    self.conf_in = QLineEdit()
    for w in (self.old_in, self.new_in, self.conf_in):
      w.setEchoMode(QLineEdit.EchoMode.Password)
    form.addRow("Текущий пароль:", self.old_in)
    form.addRow("Новый пароль:", self.new_in)
    form.addRow("Повторите новый:", self.conf_in)
    lay.addLayout(form)

    hint = QLabel(
        "Не короче 12 символов; заглавные и строчные латинские буквы, "
        "цифры и специальный символ; не совпадает с текущим и не содержит логин."
    )
    hint.setWordWrap(True)
    hint.setProperty("role", "muted")
    lay.addWidget(hint)

    self.show_cb = QCheckBox("Показывать пароли")
    self.show_cb.toggled.connect(self._toggle_echo)
    lay.addWidget(self.show_cb)

    self.err = QLabel("")
    self.err.setWordWrap(True)
    self.err.setStyleSheet("color: #ff5c7a; font-weight: 600;")
    lay.addWidget(self.err)

    btns = QHBoxLayout()
    btns.addStretch()
    btn_cancel = QPushButton("Выйти" if forced else "Отмена")
    btn_cancel.setProperty("role", "secondary")
    btn_cancel.clicked.connect(self.reject)
    self.btn_ok = QPushButton("💾 Сохранить пароль")
    self.btn_ok.setDefault(True)
    self.btn_ok.clicked.connect(self._save)
    btns.addWidget(btn_cancel)
    btns.addWidget(self.btn_ok)
    lay.addLayout(btns)

    if forced:
      self.new_in.setFocus()
    else:
      self.old_in.setFocus()

  def _toggle_echo(self, checked):
    mode = (
        QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
    )
    for w in (self.old_in, self.new_in, self.conf_in):
      w.setEchoMode(mode)

  def _exec_sp_password_autocommit(self, old: str, new: str):
    """Выполняет sp_password вне открытой транзакции (autocommit=True)."""
    conn_str = (
        getattr(self.db, "conn_str", None)
        or getattr(self.db, "connection_string", None)
        or getattr(self.db, "_conn_str", None)
    )
    raw_conn = (
        getattr(self.db, "conn", None)
        or getattr(self.db, "connection", None)
        or getattr(self.db, "_conn", None)
    )

    if conn_str:
      try:
        with pyodbc.connect(conn_str, autocommit=True) as ac_conn:
          cur = ac_conn.cursor()
          cur.execute("EXEC sp_password @old = ?, @new = ?", [old, new])
          while cur.nextset():
            pass
        return True, ""
      except Exception as e:
        return False, str(e)

    if raw_conn is not None and hasattr(raw_conn, "autocommit"):
      prev_auto = raw_conn.autocommit
      try:
        if not prev_auto:
          raw_conn.rollback()
        raw_conn.autocommit = True
        cur = raw_conn.cursor()
        cur.execute("EXEC sp_password @old = ?, @new = ?", [old, new])
        while cur.nextset():
          pass
        return True, ""
      except Exception as e:
        return False, str(e)
      finally:
        try:
          raw_conn.autocommit = prev_auto
        except Exception:
          pass

    return self.db.execute_query(
        "EXEC sp_password @old = ?, @new = ?", [old, new]
    )

  def _save(self):
    old = self.old_in.text()
    new = self.new_in.text()
    err = validate_new_password(
        old, new, self.conf_in.text(), str(self.db.user_login or "")
    )
    if err:
      self.err.setText(err)
      return

    # Пароль меняется именно в SQL Server: пользователь меняет СВОЙ пароль,
    # подтверждая его текущим значением (вне транзакции).
    ok, msg = self._exec_sp_password_autocommit(old, new)
    if not ok:
      self.err.setText(
          "Не удалось сменить пароль. Проверьте, что текущий пароль указан "
          f"верно.\n({str(msg)[:160]})"
      )
      return

    # снимаем признак «нужно сменить пароль»
    ok2, msg2 = self.db.execute_query("EXEC dbo.sp_ClearMustChange")
    try:
      ActionLog().log(
          self.db.user_login,
          self.db.current_role,
          "Смена пароля",
          "пользователь сменил пароль",
          True,
      )
    except Exception:
      pass
    if not ok2:
      QMessageBox.warning(
          self,
          "Пароль изменён",
          "Пароль изменён, но признак смены не сброшен — при следующем входе "
          f"программа может попросить сменить пароль ещё раз.\n{msg2}",
      )
    else:
      QMessageBox.information(self, "Готово", "Пароль успешно изменён.")
    self.accept()