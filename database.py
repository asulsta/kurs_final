from datetime import datetime, timedelta
import os
import secrets
import string

import pyodbc
import requests
from google_auth_oauthlib.flow import InstalledAppFlow


class DatabaseManager:

  def __init__(self):
    # Параметры задаются через переменные окружения.
    # Значения по умолчанию оставлены для совместимости с локальной средой автора.
    self.server = os.environ.get("LIB_DB_SERVER", "alans")
    self.database = os.environ.get("LIB_DB_NAME", "Stud_SultanovAlan")
    self.trust_server_certificate = os.environ.get(
        "LIB_DB_TRUST_SERVER_CERTIFICATE", "yes"
    ).strip().lower() in ("1", "yes", "true")

    self.connection = None
    self.cursor = None
    self.current_role = None
    self.user_login = None

    # Секреты не хранятся в исходном коде или Git.
    self.bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    self.chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()

    self.google_client_secret_file = os.environ.get(
        "GOOGLE_CLIENT_SECRET_FILE",
        "client_secret_448555809630-6moj40g326clnsbmp7u900155cgtjrsh.apps.googleusercontent.com.json",
    )

    self.temp_2fa_code = None
    self.temp_2fa_expires = None

  def _connection_options(self):
    trust = "yes" if self.trust_server_certificate else "no"
    return (
        "DRIVER={ODBC Driver 17 for SQL Server};"
        f"SERVER={self.server};"
        f"DATABASE={self.database};"
        "Encrypt=yes;"
        f"TrustServerCertificate={trust};"
    )

  def connect(self, username, password):
    try:
      conn_str = (
          self._connection_options()
          + f"UID={username};"
          + f"PWD={password};"
      )

      self.connection = pyodbc.connect(conn_str, timeout=10)
      self.cursor = self.connection.cursor()
      self.user_login = username
      self.current_role = None
      self._determine_role()

      if not self.current_role:
        self.connection.close()
        self.connection = None
        self.cursor = None
        self.user_login = None
        return False, "Для пользователя не назначена разрешённая роль приложения."

      return True, "Успешный вход"

    except pyodbc.Error as e:
      error_text = str(e)
      print(error_text)

      if "Login failed for user" in error_text:
        try:
          temp_conn = pyodbc.connect(
              self._connection_options() + "Trusted_Connection=yes;",
              timeout=10,
          )
          try:
            temp_cursor = temp_conn.cursor()
            temp_cursor.execute(
                "SELECT name FROM sys.sql_logins WHERE name = ?", (username,)
            )
            user_exists = temp_cursor.fetchone()
          finally:
            temp_conn.close()

          if user_exists:
            return False, "Неверный пароль"
          return False, "Пользователь не зарегистрирован"
        except Exception as check_error:
          return False, f"Ошибка проверки пользователя: {check_error}"

      return False, f"Ошибка подключения: {error_text}"

    except Exception as e:
      return False, f"Неизвестная ошибка: {str(e)}"

  def _determine_role(self):
    roles = ["Role_Reader", "Role_Librarian", "Role_Head", "Role_DBA"]
    for role in roles:
      try:
        self.cursor.execute("SELECT IS_ROLEMEMBER(?)", (role,))
        row = self.cursor.fetchone()
        if row and row[0] == 1:
          self.current_role = role
          return
      except Exception:
        continue

  def send_2fa_code(self):
    """Отправка кода в Telegram (для сотрудников библиотеки)."""
    if not self.user_login:
      return False, "Пользователь не авторизован"
    if not self.bot_token or not self.chat_id:
      return (
          False,
          "Не настроен Telegram 2FA. Задайте TELEGRAM_BOT_TOKEN и TELEGRAM_CHAT_ID.",
      )

    code = "".join(secrets.choice(string.digits) for _ in range(6))
    expires_at = datetime.now() + timedelta(minutes=2)

    self.temp_2fa_code = code
    self.temp_2fa_expires = expires_at

    try:
      url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
      payload = {
          "chat_id": self.chat_id,
          "text": (
              f"Код для входа пользователя {self.user_login}: "
              f"{code}. Действителен 2 минуты."
          ),
      }

      response = requests.post(url, json=payload, timeout=(5, 10))
      response.raise_for_status()
      result = response.json()
      if result.get("ok") is True:
        return True, "Код отправлен в Telegram!"
      self.temp_2fa_code = None
      self.temp_2fa_expires = None
      return False, "Telegram не подтвердил отправку кода."

    except Exception as e:
      self.temp_2fa_code = None
      self.temp_2fa_expires = None
      return False, f"Ошибка отправки 2FA: {e}"

  def verify_2fa_code(self, entered_code):
    """Проверка Telegram-кода."""
    if not self.user_login:
      return False, "Пользователь не авторизован"

    if not self.temp_2fa_code or not self.temp_2fa_expires:
      return False, "Код подтверждения не запрашивался"

    if datetime.now() > self.temp_2fa_expires:
      self.temp_2fa_code = None
      self.temp_2fa_expires = None
      return False, "Время действия кода истекло (2 минуты)!"

    if secrets.compare_digest(self.temp_2fa_code, str(entered_code).strip()):
      self.temp_2fa_code = None
      self.temp_2fa_expires = None
      return True, "Вход разрешен!"

    return False, "Неверный код!"

  def authenticate_reader_via_google(self):
    """Запуск официального окна авторизации Google."""
    if self.current_role != "Role_Reader":
      return (
          False,
          "Google-аутентификация предназначена только для роли Читатель!",
      )

    try:
      scopes = [
          "https://www.googleapis.com/auth/userinfo.email",
          "openid",
      ]
      flow = InstalledAppFlow.from_client_secrets_file(
          self.google_client_secret_file, scopes
      )
      flow.run_local_server(port=0, prompt="select_account")
      return True, "Успешный вход через Google!"

    except FileNotFoundError:
      return (
          False,
          "Файл конфигурации Google OAuth не найден. "
          "Проверьте GOOGLE_CLIENT_SECRET_FILE.",
      )
    except Exception as e:
      return False, f"Ошибка входа через Google: {str(e)}"

  def get_data(self, query, params=None):
    try:
      if params is not None:
        self.cursor.execute(query, params)
      else:
        self.cursor.execute(query)

      cols = [column[0] for column in self.cursor.description]
      rows = self.cursor.fetchall()
      return cols, rows
    except Exception as e:
      return [f"Ошибка: {e}"], []

  def get_next_id(self, table_name, id_column):
    try:
      self.cursor.execute(
          f"SELECT ISNULL(MAX({id_column}), 0) + 1 FROM {table_name}"
      )
      res = self.cursor.fetchone()
      return int(res[0])
    except Exception:
      return 1

  def get_list(self, query):
    try:
      self.cursor.execute(query)
      return self.cursor.fetchall()
    except Exception:
      return []

  def execute_query(self, query, params=None):
    try:
      if params is not None:
        self.cursor.execute(query, tuple(params))
      else:
        self.cursor.execute(query)
      self.connection.commit()
      return True, "Успешно"
    except Exception as e:
      if self.connection:
        self.connection.rollback()
      return False, str(e)
