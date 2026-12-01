"""
Журнал действий пользователей.

Хранится в локальном файле action_log.db (SQLite) рядом с программой —
для этого не нужны права на создание таблиц в SQL Server, поэтому журнал
работает одинаково для всех ролей.

Записываются: вход/выход, выдача и удаление выдач, создание книг и авторов,
найм/увольнение, регистрация и правка читателей, отчёты, экспорт, действия DBA.
Каждая запись: когда, кто (логин + роль), что сделал, подробности, результат.
"""

import os
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timedelta

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "action_log.db")


def _g(p, i, default=""):
  try:
    return p[i]
  except Exception:
    return default


# (шаблон SQL, действие или None = не писать в журнал, функция подробностей, заголовок отчёта)
RULES = [
    # ----- запись -----
    (r"INSERT\s+INTO\s+Book_Issuance", "Выдача книги",
     lambda p: f"инв. № {_g(p, 0)}, читатель ID {_g(p, 1)}, срок {_g(p, 2)} дн., библиотекарь ID {_g(p, 4)}",
     "Выдачи книг"),
    (r"DELETE\s+FROM\s+Book_Issuance", "Удаление выдачи",
     lambda p: f"инв. № {_g(p, 0)}", "Выдачи книг"),
    (r"INSERT\s+INTO\s+Book\s*\(", "Создание книги",
     lambda p: f"ID {_g(p, 0)}, название «{_g(p, 1)}», дисциплина ID {_g(p, 2)}", "Книги"),
    (r"UPDATE\s+Authors_Name\s+SET\s+bookID", None,
     lambda p: f"книга ID {_g(p, 0)}, автор ID {_g(p, 1)}", "Привязка книги к автору"),
    (r"INSERT\s+INTO\s+Publications", None,
     lambda p: f"книга ID {_g(p, 0)}, год {_g(p, 1)}", "Указание года издания"),
    (r"INSERT\s+INTO\s+Inventory_Numbers", None,
     lambda p: f"инв. № {_g(p, 0)}, книга ID {_g(p, 1)}", "Добавление инвентарного номера"),
    (r"INSERT\s+INTO\s+Authors_Name", "Добавление автора",
     lambda p: f"ID {_g(p, 0)}, ФИО «{_g(p, 1)}»", "Авторы"),
    (r"sp_CreateUserAccount", "Создание учётной записи",
     lambda p: f"логин {_g(p, 0)}, роль {_g(p, 1)}; временный пароль, смена при первом входе",
     "Учётные записи"),
    (r"sp_DropNewAccount", None, lambda p: f"логин {_g(p, 0)}", "Откат учётной записи"),
    (r"sp_FireLibrarian", None,
     lambda p: f"ID сотрудника {_g(p, 0)}", "Увольнение сотрудника"),
    (r"INSERT\s+INTO\s+Librarian", "Найм библиотекаря",
     lambda p: f"ФИО «{_g(p, 1)}», логин {_g(p, 2)}", "Штат сотрудников"),
    (r"DELETE\s+FROM\s+Librarian", None,
     lambda p: f"ID сотрудника {_g(p, 0)}", "Штат сотрудников"),
    (r"INSERT\s+INTO\s+Readers", "Регистрация читателя",
     lambda p: f"ID {_g(p, 0)}, ФИО «{_g(p, 1)}»", "База читателей"),
    (r"UPDATE\s+Readers\s+SET\s+SystemLogin", "Привязка логина к читателю",
     lambda p: f"читатель ID {_g(p, 1)}, логин {_g(p, 0)}", "База читателей"),
    (r"UPDATE\s+Readers", "Изменение профиля читателя",
     lambda p: "изменено: " + (", ".join(
         n for n, i in (("ФИО", 0), ("адрес", 2), ("телефон", 4),
                        ("место работы", 6), ("профессия", 8)) if _g(p, i)
     ) or "ничего"), "Профиль"),
    (r"Insert_ThreeAuthors", "Массовое добавление авторов", lambda p: "процедура Insert_ThreeAuthors", "Авторы"),
    (r"Proc_UpdateBookData", "Изменение данных книги",
     lambda p: f"книга ID {_g(p, 0)}, новое название «{_g(p, 1)}», дисциплина ID {_g(p, 2)}", "Книги"),
    (r"sp_MSforeachtable", "DBA: оптимизация индексов", lambda p: "REORGANIZE всех индексов", "DBA"),
    (r"(DISABLE|ENABLE)\s+TRIGGER", None, lambda p: "", "Служебное"),
    # ----- чтение -----
    (r"Get_BooksByAuthorName", "Поиск книг по автору",
     lambda p: f"автор «{_g(p, 0)}»", "Книги автора"),
    (r"Get_DepositSum_ByRack", "Отчёт «Стоимость фонда по стеллажу»",
     lambda p: f"стеллаж ID {_g(p, 0)}", "Стоимость фонда по стеллажу"),
    (r"View_Books_On_Hands", "Отчёт «Книги на руках»", lambda p: "", "Книги на руках"),
    (r"View_MinorReaders", "Отчёт «Несовершеннолетние читатели»", lambda p: "", "Несовершеннолетние читатели"),
    (r"LibrarianMovementReport", "Отчёт «Движение фонда»", lambda p: "", "Движение фонда"),
    (r"Books_Received_Current_Year_View", "Отчёт «Новые поступления»", lambda p: "", "Новые поступления"),
    (r"FROM\s+Authors_Name\s+ORDER", "Просмотр списка авторов", lambda p: "", "Авторы"),
    (r"fn_get_audit_file.*(DELETE|DROP)", "DBA: поиск угроз (DELETE/DROP)", lambda p: "", "Поиск угроз"),
    (r"fn_get_audit_file", "DBA: чтение системного аудита", lambda p: "последние 200 событий", "Системный аудит"),
    (r"sys\.dm_exec_sessions", "DBA: мониторинг сессий", lambda p: "", "Сессии БД"),
    (r"sys\.dm_db_partition_stats", "DBA: статистика таблиц", lambda p: "", "Статистика таблиц"),
    # ----- служебное чтение (не пишем в журнал, только заголовок для экспорта) -----
    (r"FROM\s+Book_Issuance", None, lambda p: "", "Выдачи книг"),
    (r"FROM\s+Librarian", None, lambda p: "", "Штат сотрудников"),
    (r"FROM\s+Readers", None, lambda p: "", "База читателей"),
    (r"Full_Book_Info_View", None, lambda p: "", "Каталог книг"),
    (r"v_MyProfile", None, lambda p: "", "Профиль"),
]
_COMPILED = [(re.compile(rx, re.I | re.S), a, d, t) for rx, a, d, t in RULES]


def match_rule(sql):
  text = " ".join(str(sql).split())
  for rx, action, details, title in _COMPILED:
    if rx.search(text):
      return action, details, title
  return None


_SECRET_HINTS = ("sp_password", "password", "пароль")
_OP_NAMES = {
    "SELECT": "Чтение данных", "INSERT": "Добавление записи",
    "UPDATE": "Изменение записи", "DELETE": "Удаление записи",
    "EXEC": "Вызов процедуры", "DISABLE": "Отключение триггера",
    "ENABLE": "Включение триггера",
}
_OBJ_RX = {
    "SELECT": r"\bFROM\s+([\w\.\[\]]+)",
    "INSERT": r"INSERT\s+INTO\s+([\w\.\[\]]+)",
    "UPDATE": r"UPDATE\s+([\w\.\[\]]+)",
    "DELETE": r"DELETE\s+FROM\s+([\w\.\[\]]+)",
    "EXEC": r"EXEC(?:UTE)?\s+([\w\.\[\]]+)",
    "DISABLE": r"\bON\s+([\w\.\[\]]+)",
    "ENABLE": r"\bON\s+([\w\.\[\]]+)",
}


def classify_sql(sql):
  """(операция, объект): SELECT/INSERT/UPDATE/DELETE/EXEC/..., таблица или процедура."""
  text = " ".join(str(sql).split())
  m = re.match(r"\s*(\w+)", text)
  word = m.group(1).upper() if m else "?"
  op = "EXEC" if word == "EXECUTE" else word
  obj = ""
  rx = _OBJ_RX.get(op)
  if rx:
    mm = re.search(rx, text, re.I)
    if mm:
      obj = mm.group(1).replace("[", "").replace("]", "")
  return op, obj


def describe_sql(sql, op, obj):
  """Описание простыми словами: что делалось в БД."""
  rule = match_rule(sql)
  generic = _OP_NAMES.get(op, op)
  if op in ("DISABLE", "ENABLE"):
    return f"{generic}: {obj}" if obj else generic
  if rule:
    action, _, title = rule
    if action:
      return action
    return f"{generic}: {title}"
  return f"{generic}: {obj}" if obj else generic


def params_text(sql, params):
  if any(h in str(sql).lower() for h in _SECRET_HINTS):
    return "••• скрыто •••"
  if params is None:
    return ""
  try:
    if isinstance(params, (list, tuple)):
      txt = "; ".join(str(p) for p in params)
    else:
      txt = str(params)
  except Exception:
    return ""
  return txt[:300]


# =====================================================================
# ОЦЕНКА РИСКА
# 0 — обычное действие, 1 — низкий, 2 — средний, 3 — высокий, 4 — критический
# =====================================================================
RISK_NAMES = {0: "—", 1: "Низкий", 2: "Средний", 3: "Высокий", 4: "Критический"}
RISK_COLORS = {0: "#8d94b8", 1: "#2ecc71", 2: "#f5a524", 3: "#ff7a45", 4: "#ff3355"}
WORK_FROM, WORK_TO = 6, 22          # рабочие часы: вне них действие считается подозрительным
FAIL_WINDOW_MIN = 15                # окно подсчёта неудачных входов
BURST_WINDOW_MIN = 10               # окно подсчёта серий ошибок и массовых действий
_DENIED_WORDS = ("permission", "denied", "отказано", "нет прав", "запрещ", "(229)", "(230)")
_QUIET_ACTIONS = ("Неудачный вход",)

# действие содержит фразу -> (уровень, пояснение)
_STATIC_RISKS = [
    ("увольнение сотрудника", 3, "кадровое действие: доступ сотрудника закрывается"),
    ("найм библиотекаря", 2, "новый сотрудник получает доступ к данным"),
    ("смена пароля", 1, "изменён пароль учётной записи"),
    ("удаление выдачи", 1, "удаление данных"),
    ("восстановл", 4, "восстановление базы заменяет текущие данные"),
    ("резервн", 2, "создание копии всей базы"),
    ("dba:", 2, "административное действие над базой"),
]


def _ts(dt):
  return dt.strftime("%Y-%m-%d %H:%M:%S")


def _is_denied(text):
  low = str(text or "").lower()
  return any(w in low for w in _DENIED_WORDS)


def _pick(hits):
  """Итоговый уровень = максимальный; пояснение — самые тяжёлые причины."""
  if not hits:
    return 0, ""
  top = max(level for level, _ in hits)
  notes = []
  for level, note in sorted(hits, key=lambda h: -h[0]):
    if note not in notes:
      notes.append(note)
  return top, "; ".join(notes[:3])


def assess_action(c, now, login, role, action, details, success, fired_logins=()):
  """Оценка риска записи журнала действий. c — соединение с action_log.db.
  Возвращает (уровень 0..4, пояснение)."""
  hits = []
  a = str(action or "")
  alow = a.lower()
  dlow = str(details or "").lower()
  login = str(login or "—")

  since_fail = _ts(now - timedelta(minutes=FAIL_WINDOW_MIN))
  since_burst = _ts(now - timedelta(minutes=BURST_WINDOW_MIN))

  def count(since, **eq):
    sql, args = "SELECT COUNT(*) FROM action_log WHERE ts >= ?", [since]
    for k, v in eq.items():
      sql += f" AND {k} = ?"
      args.append(v)
    return c.execute(sql, args).fetchone()[0]

  # --- вход ---
  if a == "Неудачный вход":
    n = count(since_fail, login=login, action=a) + 1
    if n >= 5:
      hits.append((4, f"{n} неудачных входов за {FAIL_WINDOW_MIN} мин — вероятен подбор пароля"))
    elif n >= 3:
      hits.append((3, f"{n} неудачные попытки входа подряд — возможен подбор пароля"))
    elif n == 2:
      hits.append((2, "повторная неудачная попытка входа"))
    else:
      hits.append((1, "неудачная попытка входа"))
    if login in fired_logins:
      hits.append((4, "попытка входа под учётной записью уволенного сотрудника"))
    seen = {r[0] for r in c.execute(
        "SELECT DISTINCT login FROM action_log WHERE ts >= ? AND action = ?",
        (since_fail, a))} | {login}
    if len(seen) >= 5:
      hits.append((4, f"неудачные входы под {len(seen)} разными логинами за {FAIL_WINDOW_MIN} мин — перебор учётных записей"))
    elif len(seen) >= 3:
      hits.append((3, f"неудачные входы под {len(seen)} разными логинами — подозрение на перебор"))
    if "отключ" in dlow:
      hits.append((3, "попытка входа в отключённую учётную запись"))
  elif a == "Вход в систему" and success:
    n = count(since_fail, login=login, action="Неудачный вход")
    if n >= 3:
      hits.append((3, f"успешный вход после {n} неудачных попыток — убедитесь, что это владелец"))
    elif n >= 1:
      hits.append((1, "вход после неудачной попытки"))
    if login in fired_logins:
      hits.append((4, "вход под учётной записью уволенного сотрудника"))
  elif a == "Вход в систему" and not success:
    hits.append((2, "вход не завершён"))

  # --- особые действия ---
  if alow.startswith("создание учётной записи"):
    if "role_librarian" in dlow:
      hits.append((2, "создан доступ сотрудника"))
    else:
      hits.append((1, "создан доступ читателя"))
  for phrase, level, note in _STATIC_RISKS:
    if phrase in alow:
      hits.append((level, note))
      break

  if alow.startswith("экспорт в"):
    if "журнал" in dlow or "аудит" in dlow:
      hits.append((2, "выгрузка журнала безопасности"))
    else:
      hits.append((1, "выгрузка данных из системы"))
    if count(since_burst, login=login, action=a) + 1 >= 5:
      hits.append((3, "много выгрузок подряд — возможна утечка данных"))

  if a == "Удаление выдачи" and count(since_burst, login=login, action=a) + 1 >= 5:
    hits.append((3, "массовое удаление выдач за короткое время"))

  # --- ошибки и отказы в правах ---
  if not success and a not in _QUIET_ACTIONS:
    level, note = _error_category(details)
    hits.append((level, note))
    if _is_denied(details):
      denied = sum(
          1 for (d,) in c.execute(
              "SELECT details FROM action_log WHERE ts >= ? AND login = ? AND success = 0",
              (since_burst, login))
          if _is_denied(d)
      ) + 1
      if denied >= 3:
        hits.append((3, f"{denied} отказов в доступе за {BURST_WINDOW_MIN} мин — попытка обойти права"))
    errors = count(since_burst, login=login, success=0) + 1
    if errors >= 10:
      hits.append((4, f"{errors} ошибок за {BURST_WINDOW_MIN} мин — возможен перебор или атака"))
    elif errors >= 5:
      hits.append((3, f"серия из {errors} ошибок за {BURST_WINDOW_MIN} мин"))

  level, note = _pick(hits)

  # --- время суток: чтение/вход — слабый сигнал, изменения — сильнее ---
  if a != "Выход из системы" and not (WORK_FROM <= now.hour < WORK_TO):
    read_only = alow.startswith(_READ_PREFIXES)
    extra = f"действие в нерабочее время ({now:%H:%M})"
    note = f"{note}; {extra}" if note else extra
    if read_only:
      level = max(level, 1)
    else:
      level = 4 if level >= 3 else max(level, 2)
  return level, note


def _plural(n, one, few, many):
  n = abs(int(n))
  if n % 10 == 1 and n % 100 != 11:
    return one
  if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
    return few
  return many


def rows_text(operation, rows, success=True, statement=""):
  """Читаемая фраза о числе строк: «просмотрено 6 строк», «добавлена 1 запись»."""
  if not success:
    return "—"
  op = str(operation or "").upper()
  st = str(statement or "").upper()
  if rows is None:
    return {"INSERT": "запись добавлена", "UPDATE": "запись изменена",
            "DELETE": "запись удалена", "EXEC": "процедура выполнена",
            "DISABLE": "триггер отключён", "ENABLE": "триггер включён",
            }.get(op, "выполнено")
  n = int(rows)
  if op == "SELECT":
    if "ISNULL(MAX(" in st.replace(" ", ""):
      return "получен следующий номер"
    if n == 0:
      return "ничего не найдено"
    return f"просмотрено {n} {_plural(n, 'строка', 'строки', 'строк')}"
  rec = _plural(n, "запись", "записи", "записей")
  if op == "INSERT":
    return "ничего не добавлено" if n == 0 else (
        f"добавлена {n} {rec}" if n % 10 == 1 and n % 100 != 11 else f"добавлено {n} {rec}")
  if op == "UPDATE":
    return "ничего не изменено" if n == 0 else (
        f"изменена {n} {rec}" if n % 10 == 1 and n % 100 != 11 else f"изменено {n} {rec}")
  if op == "DELETE":
    return "ничего не удалено" if n == 0 else (
        f"удалена {n} {rec}" if n % 10 == 1 and n % 100 != 11 else f"удалено {n} {rec}")
  if op == "EXEC":
    return "процедура выполнена" if n <= 0 else f"затронуто {n} {rec}"
  return f"{n} {_plural(n, 'строка', 'строки', 'строк')}"


def humanize_details(text):
  """В старых записях «строк: 6» -> «просмотрено 6 строк»."""
  return re.sub(r"строк:\s*(\d+)",
                lambda m: rows_text("SELECT", int(m.group(1))), str(text or ""))


# Признаки SQL-инъекции и опасных системных вызовов
_INJECTION_RX = re.compile(
    r"('|\")\s*(or|and)\s+['\"]?\w+['\"]?\s*=\s*['\"]?\w+"      # ' OR 1=1
    r"|;\s*(drop|delete|truncate|insert|update|exec|alter|shutdown)\b"
    r"|\bunion\s+(all\s+)?select\b"
    r"|\bwaitfor\s+delay\b"
    r"|/\*.*\*/|'\s*--",
    re.I | re.S)
_DANGEROUS_RX = re.compile(
    r"\b(xp_cmdshell|sp_configure|openrowset|opendatasource|sp_addsrvrolemember"
    r"|sp_addlinkedserver|bulk\s+insert)\b", re.I)
_SENSITIVE_TABLES = ("readers", "librarian")
_READ_PREFIXES = ("вход", "просмотр", "отчёт", "отчет", "поиск")


def _error_category(error):
  """(уровень, пояснение) для текста ошибки SQL Server; по номеру ошибки."""
  e = str(error or "")
  low = e.lower()
  codes = set(re.findall(r"\((\d{3,5})\)", e))
  if _is_denied(e) or codes & {"229", "230", "262", "297", "300", "33504"}:
    return 2, "отказ в доступе: не хватает прав"
  if codes & {"1205"} or "deadlock" in low:
    return 2, "взаимная блокировка: сбой работы с БД"
  if "timeout" in low or "hyt00" in low or "08s01" in low or "communication link" in low:
    return 2, "таймаут или обрыв связи с БД"
  if codes & {"207", "208", "2812", "4104"}:
    return 2, "обращение к несуществующему объекту или столбцу БД"
  if codes & {"102", "105", "156", "170"}:
    return 1, "синтаксическая ошибка в запросе"
  if codes & {"2627", "2601"}:
    return 1, "нарушение уникальности: такая запись уже есть"
  if codes & {"547"}:
    return 1, "нарушение связей между таблицами"
  if codes & {"515", "8152", "245", "8114", "242"}:
    return 1, "некорректные данные в запросе"
  if "50000" in codes or codes & {"51000"}:
    return 1, "бизнес-правило базы отклонило операцию"
  return 1, "запрос завершился ошибкой"


def assess_db(c, now, login, role, operation, obj, statement, success, error,
              params="", rows=None, ms=0):
  """Оценка риска записи журнала запросов к БД (c — соединение с action_log.db).
  Учитывает: тип операции, объём затронутых данных, чувствительные таблицы,
  признаки инъекции, категорию ошибки, серии ошибок и время суток."""
  hits = []
  text = " ".join(str(statement or "").split())
  up = text.upper()
  op = str(operation or "").upper()
  obj_l = str(obj or "").lower().replace("dbo.", "")
  who = str(login or "—")
  since_burst = _ts(now - timedelta(minutes=BURST_WINDOW_MIN))
  has_where = " WHERE " in f" {up} "
  n = rows if isinstance(rows, int) and rows >= 0 else None

  # --- опасные конструкции ---
  if _DANGEROUS_RX.search(text):
    hits.append((4, "системная команда повышенной опасности"))
  if _INJECTION_RX.search(text) or _INJECTION_RX.search(str(params or "")):
    hits.append((4, "признаки SQL-инъекции в запросе или параметрах"))

  # --- структура БД и права ---
  if op in ("DROP", "TRUNCATE"):
    hits.append((4, "удаление объектов или полная очистка таблицы"))
  elif op in ("ALTER", "CREATE", "GRANT", "REVOKE", "DENY"):
    hits.append((3, "изменение структуры БД или прав доступа"))
  if op == "DISABLE":
    hits.append((3, "отключение триггера защиты данных"))
  elif op == "ENABLE":
    hits.append((1, "включение триггера"))

  # --- изменение данных ---
  if op == "DELETE":
    if not has_where:
      hits.append((4, "удаление без условия WHERE — затронет все строки таблицы"))
    elif n is not None and n >= 100:
      hits.append((4, f"массовое удаление: {n} записей одним запросом"))
    elif n is not None and n >= 20:
      hits.append((3, f"массовое удаление: {n} записей одним запросом"))
    else:
      hits.append((1, "удаление данных"))
  if op == "UPDATE":
    if not has_where:
      hits.append((4, "изменение без условия WHERE — затронет все строки таблицы"))
    elif n is not None and n >= 50:
      hits.append((3, f"массовое изменение: {n} записей одним запросом"))
    if "SYSTEMLOGIN" in up:
      hits.append((2, "изменена привязка учётной записи"))
  if op == "INSERT" and n is not None and n >= 100:
    hits.append((2, f"массовое добавление: {n} записей"))

  # --- чтение: объём и чувствительные данные ---
  if op == "SELECT" and n is not None:
    sensitive = any(t in obj_l for t in _SENSITIVE_TABLES)
    if n >= 500:
      hits.append((2, f"выгрузка большого объёма: {n} строк"))
    if sensitive and n >= 200:
      hits.append((3, f"массовое чтение персональных данных: {n} строк"))
    elif sensitive and n >= 50:
      hits.append((2, f"чтение большого списка персональных данных: {n} строк"))
    if n >= 100:
      big = c.execute(
          "SELECT COUNT(*) FROM db_log WHERE ts >= ? AND login = ? AND operation = 'SELECT'"
          " AND rows >= 100", (since_burst, who)).fetchone()[0] + 1
      if big >= 5:
        hits.append((3, f"{big} крупных выборок за {BURST_WINDOW_MIN} мин — возможна выгрузка данных"))

  # --- служебные процедуры ---
  if "SP_DBA_RESTOREDATABASE" in up or up.startswith("RESTORE "):
    hits.append((4, "восстановление базы заменяет текущие данные"))
  elif up.startswith("BACKUP "):
    hits.append((2, "копирование всей базы"))
  if "SP_FIRELIBRARIAN" in up:
    hits.append((3, "увольнение сотрудника: закрытие доступа"))
  elif "SP_CREATEUSERACCOUNT" in up:
    hits.append((2, "создание учётной записи"))
  if "SP_PASSWORD" in up or "ALTER LOGIN" in up:
    hits.append((1, "смена пароля"))

  # --- ошибки ---
  if not success:
    level, note = _error_category(error)
    hits.append((level, note))
    if level >= 2 and "прав" in note:
      if str(role) == "Role_Reader" and op in ("INSERT", "UPDATE", "DELETE", "EXEC", "DROP", "ALTER"):
        hits.append((3, "читатель пытается изменить данные — вне его роли"))
      denied = c.execute(
          "SELECT COUNT(*) FROM db_log WHERE ts >= ? AND login = ? AND success = 0"
          " AND (error LIKE '%denied%' OR error LIKE '%permission%' OR error LIKE '%отказано%'"
          " OR error LIKE '%(229)%')", (since_burst, who)).fetchone()[0] + 1
      if denied >= 3:
        hits.append((3, f"{denied} отказов в доступе за {BURST_WINDOW_MIN} мин — попытка обойти права"))
    errs = c.execute(
        "SELECT COUNT(*) FROM db_log WHERE ts >= ? AND login = ? AND success = 0",
        (since_burst, who)).fetchone()[0] + 1
    if errs >= 10:
      hits.append((4, f"{errs} ошибочных запросов за {BURST_WINDOW_MIN} мин — возможен перебор или атака"))
    elif errs >= 5:
      hits.append((3, f"серия из {errs} ошибочных запросов за {BURST_WINDOW_MIN} мин"))

  # --- производительность и время суток ---
  if ms and ms >= 5000:
    hits.append((1, f"долгий запрос: {ms / 1000:.1f} с"))
  level, note = _pick(hits)
  if op not in ("SELECT", "") and not (WORK_FROM <= now.hour < WORK_TO):
    note = (note + "; " if note else "") + f"изменение данных в нерабочее время ({now:%H:%M})"
    level = 4 if level >= 3 else max(level, 2)
  return level, note


# =====================================================================
# АУДИТ СЕРВЕРА (SQL Server Audit): действия из SSMS и любых клиентов
# =====================================================================
_AUDIT_FALLBACK = {
    "LGIF": "LOGIN FAILED", "LGIS": "LOGIN SUCCEEDED", "LGO": "LOGOUT",
    "SL": "SELECT", "IN": "INSERT", "UP": "UPDATE", "DL": "DELETE",
    "EX": "EXECUTE", "BA": "BACKUP", "BAL": "BACKUP LOG", "RS": "RESTORE",
}
_AUDIT_RU = [
    ("LOGIN FAILED", "Неудачный вход"), ("LOGIN SUCCEEDED", "Вход"),
    ("LOGOUT", "Выход"), ("IMPERSONAT", "EXECUTE AS (смена пользователя)"),
    ("SELECT", "Чтение данных"), ("INSERT", "Добавление данных"),
    ("UPDATE", "Изменение данных"), ("DELETE", "Удаление данных"),
    ("EXECUTE", "Вызов процедуры"), ("PASSWORD", "Смена пароля"),
    ("ADD MEMBER", "Изменение состава роли"), ("DROP MEMBER", "Изменение состава роли"),
    ("ROLE MEMBER", "Изменение состава роли"), ("AUDIT", "Изменение настроек аудита"),
    ("BACKUP", "Резервная копия"), ("RESTORE", "Восстановление базы"),
    ("GRANT", "Выдача прав"), ("REVOKE", "Отзыв прав"), ("DENY", "Запрет прав"),
    ("PERMISSION", "Изменение прав"), ("CREATE", "Создание объекта"),
    ("ALTER", "Изменение объекта"), ("DROP", "Удаление объекта"),
]
_PROGRAM_APP = "libraryapp"


def audit_source(app):
  """Откуда пришёл запрос по имени программы. Имя клиент задаёт сам, поэтому
  это подсказка, а не доказательство."""
  low = str(app or "").lower()
  if _PROGRAM_APP in low:
    return "Программа"
  if "management studio" in low or "ssms" in low:
    return "SSMS"
  if "azure data studio" in low or "azuredatastudio" in low:
    return "Azure Data Studio"
  if "sqlcmd" in low or "osql" in low:
    return "sqlcmd"
  return "Другое: " + str(app) if app else "Неизвестно"


def audit_action_ru(name):
  up = str(name or "").upper()
  for key, ru in _AUDIT_RU:
    if key in up:
      return ru
  return str(name or "")


def assess_audit(c, r):
  """Оценка риска события серверного аудита. r — словарь полей (см. import_audit)."""
  hits = []
  name = str(r.get("action_name") or "").upper()
  stmt = " ".join(str(r.get("statement") or "").split())
  up = stmt.upper()
  src = r.get("source") or ""
  outside = src != "Программа"
  login = str(r.get("login") or "—")
  windows = "\\" in login
  ok = bool(r.get("succeeded"))
  imp = bool(r.get("impersonated"))
  obj = str(r.get("object") or "").lower()
  ts = r.get("ts")
  try:
    now = datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")
  except Exception:
    now = datetime.now()
  since_fail = _ts(now - timedelta(minutes=FAIL_WINDOW_MIN))
  since_burst = _ts(now - timedelta(minutes=BURST_WINDOW_MIN))

  def count(since, extra="", args=()):
    return c.execute(
        "SELECT COUNT(*) FROM server_audit WHERE ts >= ? AND login = ?" + extra,
        (since, login, *args)).fetchone()[0]

  is_write = any(k in name for k in ("INSERT", "UPDATE", "DELETE"))
  is_ddl = any(k in name for k in ("CREATE", "ALTER", "DROP", "GRANT", "REVOKE", "DENY",
                                    "PERMISSION", "MEMBER", "PRINCIPAL CHANGE"))

  # --- входы ---
  if "LOGIN FAILED" in name:
    n = count(since_fail, " AND action_name LIKE '%LOGIN FAILED%'") + 1
    if n >= 5:
      hits.append((4, f"{n} неудачных входов за {FAIL_WINDOW_MIN} мин — вероятен подбор пароля"))
    elif n >= 3:
      hits.append((3, f"{n} неудачные попытки входа подряд — возможен подбор пароля"))
    elif n == 2:
      hits.append((2, "повторная неудачная попытка входа"))
    else:
      hits.append((1, "неудачная попытка входа"))
    if outside:
      hits.append((2, f"попытка входа не из программы ({src})"))
  elif "LOGIN SUCCEEDED" in name:
    failed = count(since_fail, " AND action_name LIKE '%LOGIN FAILED%'")
    if failed >= 3:
      hits.append((3, f"успешный вход после {failed} неудачных попыток — проверьте, что это владелец"))
    if outside and not windows:
      hits.append((3, f"рабочая учётная запись вошла через {src} в обход программы"))
    elif outside and src == "SSMS":
      hits.append((1, "вход администратора через SSMS"))

  # --- смена пользователя (EXECUTE AS) ---
  if "IMPERSONAT" in name:
    target = r.get("target") or r.get("db_user") or "?"
    hits.append((3, f"EXECUTE AS: «{login}» действует от имени «{target}»"))
  elif imp and ok:
    who = r.get("db_user") or r.get("eff_server") or "?"
    hits.append((2, f"выполнено от имени «{who}» (вошёл «{login}»)"))

  # --- операции над данными ---
  if is_write:
    if outside:
      hits.append((3, f"прямое изменение данных в обход программы ({src})"))
    if ("DELETE" in name or "UPDATE" in name) and stmt and " WHERE " not in f" {up} ":
      hits.append((4, "изменение или удаление без условия WHERE"))
    if imp:
      hits.append((3, "изменение данных под чужим именем (EXECUTE AS)"))
  elif "SELECT" in name and outside:
    if any(t in obj for t in _SENSITIVE_TABLES):
      hits.append((2, f"чтение персональных данных из {src}"))
    else:
      hits.append((1, f"чтение данных из {src}"))
  elif "EXECUTE" in name and outside:
    if any(k in up for k in ("SP_FIRELIBRARIAN", "SP_CREATEUSERACCOUNT", "SP_DROPNEWACCOUNT")):
      hits.append((3, f"служебная процедура вызвана вне программы ({src})"))
    elif "SP_PASSWORD" in up:
      hits.append((2, "смена пароля из " + src))

  # --- структура, права, пароли, бэкапы, аудит ---
  if "AUDIT" in name and "LOGIN" not in name:
    hits.append((4, "изменение настроек аудита — возможна попытка скрыть следы"))
  elif "RESTORE" in name:
    hits.append((4, "восстановление базы заменяет текущие данные"))
  elif "BACKUP" in name:
    hits.append((2, "создание копии базы"))
  elif "PASSWORD" in name:
    target = str(r.get("target") or "")
    other = target and target.lower() != login.lower()
    hits.append((3 if other else 2,
                 "смена пароля другой учётной записи" if other else "смена пароля"))
  elif is_ddl:
    if "DROP" in name or "DROP " in up[:20] or up.startswith("TRUNCATE"):
      hits.append((4, "удаление объектов или учётных записей"))
    else:
      hits.append((3, "изменение структуры БД, прав или состава ролей"))
    if imp:
      hits.append((4, "изменение структуры или прав под чужим именем (EXECUTE AS)"))

  # --- отказы и серии ---
  if not ok and "LOGIN FAILED" not in name:
    hits.append((1, "действие отклонено сервером"))
    denied = count(since_burst, " AND succeeded = 0") + 1
    if denied >= 3:
      hits.append((3, f"{denied} отказов за {BURST_WINDOW_MIN} мин — попытка обойти права"))

  level, note = _pick(hits)
  if (is_write or is_ddl or "EXECUTE" in name) and not (WORK_FROM <= now.hour < WORK_TO):
    extra = f"действие в нерабочее время ({now:%H:%M})"
    note = f"{note}; {extra}" if note else extra
    level = 4 if level >= 3 else max(level, 2)
  return level, note


class ActionLog:

  def __init__(self, path=DB_PATH):
    self.path = path
    with closing(sqlite3.connect(self.path)) as c:
      c.execute(
          """CREATE TABLE IF NOT EXISTS action_log (
                 id      INTEGER PRIMARY KEY AUTOINCREMENT,
                 ts      TEXT NOT NULL,
                 login   TEXT NOT NULL,
                 role    TEXT NOT NULL,
                 action  TEXT NOT NULL,
                 details TEXT,
                 success INTEGER NOT NULL DEFAULT 1
             )"""
      )
      c.execute(
          """CREATE TABLE IF NOT EXISTS db_log (
                 id          INTEGER PRIMARY KEY AUTOINCREMENT,
                 ts          TEXT NOT NULL,
                 login       TEXT NOT NULL,
                 role        TEXT NOT NULL,
                 operation   TEXT,
                 object      TEXT,
                 description TEXT,
                 statement   TEXT,
                 params      TEXT,
                 rows        INTEGER,
                 success     INTEGER NOT NULL DEFAULT 1,
                 error       TEXT,
                 ms          INTEGER
             )"""
      )
      c.execute(
          """CREATE TABLE IF NOT EXISTS server_audit (
                 id          INTEGER PRIMARY KEY AUTOINCREMENT,
                 ts          TEXT NOT NULL,
                 seq         INTEGER,
                 action_id   TEXT,
                 action_name TEXT,
                 succeeded   INTEGER NOT NULL DEFAULT 1,
                 session_id  INTEGER,
                 login       TEXT,
                 eff_server  TEXT,
                 db_user     TEXT,
                 target      TEXT,
                 impersonated INTEGER NOT NULL DEFAULT 0,
                 object      TEXT,
                 statement   TEXT,
                 info        TEXT,
                 app         TEXT,
                 source      TEXT,
                 host        TEXT,
                 ip          TEXT,
                 rows        INTEGER,
                 risk        INTEGER NOT NULL DEFAULT 0,
                 risk_note   TEXT DEFAULT ''
             )"""
      )
      c.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_server_audit"
                " ON server_audit (ts, seq, action_id, session_id)")
      if c.execute("PRAGMA user_version").fetchone()[0] < 1:
        # правила определения EXECUTE AS изменились: события аудита будут
        # заново загружены из файлов аудита SQL Server и оценены по новым правилам
        c.execute("DELETE FROM server_audit")
        c.execute("PRAGMA user_version = 1")
      for table in ("action_log", "db_log"):
        have = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
        if "risk" not in have:
          c.execute(f"ALTER TABLE {table} ADD COLUMN risk INTEGER NOT NULL DEFAULT 0")
        if "risk_note" not in have:
          c.execute(f"ALTER TABLE {table} ADD COLUMN risk_note TEXT DEFAULT ''")
      c.commit()
    self._wconn = None

  # ---------- журнал запросов к БД ----------

  def _writer(self):
    if self._wconn is None:
      self._wconn = sqlite3.connect(self.path, isolation_level=None)
      self._wconn.execute("PRAGMA synchronous = OFF")
    return self._wconn

  def log_db(self, login, role, operation, obj, description, statement,
             params, rows, success, error, ms):
    try:
      now = datetime.now()
      w = self._writer()
      try:
        risk, note = assess_db(w, now, login, role, operation, obj, statement,
                               success, error, params, rows, ms)
      except Exception:
        risk, note = 0, ""
      w.execute(
          "INSERT INTO db_log (ts, login, role, operation, object, description,"
          " statement, params, rows, success, error, ms, risk, risk_note)"
          " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
          (_ts(now), str(login or "—"),
           str(role or ""), operation, obj, description,
           " ".join(str(statement).split())[:2000], params or "", rows,
           1 if success else 0, (error or "")[:300], ms, risk, note),
      )
    except Exception:
      pass  # журнал не должен ронять программу

  def fetch_db(self, role=None, login=None, date_from=None, date_to=None,
               text=None, only_errors=False, limit=5000, min_risk=0):
    """[(ts, login, role, operation, object, description, statement, params,
    rows, success, error, ms, risk, risk_note)], новые сверху."""
    sql = ("SELECT ts, login, role, operation, object, description, statement,"
           " params, rows, success, error, ms, risk, risk_note"
           " FROM db_log WHERE 1=1")
    args = []
    if min_risk:
      sql += " AND risk >= ?"
      args.append(min_risk)
    if role:
      sql += " AND role = ?"
      args.append(role)
    if login:
      sql += " AND login = ?"
      args.append(login)
    if date_from:
      sql += " AND ts >= ?"
      args.append(f"{date_from:%Y-%m-%d} 00:00:00")
    if date_to:
      sql += " AND ts <= ?"
      args.append(f"{date_to:%Y-%m-%d} 23:59:59")
    if only_errors:
      sql += " AND success = 0"
    sql += " ORDER BY id DESC"
    with closing(sqlite3.connect(self.path)) as c:
      rows = c.execute(sql, args).fetchall()
    if text:
      t = text.lower()
      rows = [r for r in rows
              if t in f"{r[1]} {r[3]} {r[4]} {r[5]} {r[6]} {r[7]}".lower()]
    return rows[:limit]

  def prune_db(self, days=90):
    """Удаляет записи журнала запросов старше N дней."""
    try:
      border = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
      self._writer().execute("DELETE FROM db_log WHERE ts < ?", (border,))
    except Exception:
      pass

  def log(self, login, role, action, details="", success=True):
    try:
      now = datetime.now()
      try:
        fired = set(self.fired())
      except Exception:
        fired = set()
      with closing(sqlite3.connect(self.path)) as c:
        try:
          risk, note = assess_action(c, now, login, role, action, details,
                                     success, fired)
        except Exception:
          risk, note = 0, ""
        c.execute(
            "INSERT INTO action_log (ts, login, role, action, details, success,"
            " risk, risk_note) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (_ts(now), str(login or "—"),
             str(role or ""), action, details or "", 1 if success else 0,
             risk, note),
        )
        c.commit()
    except Exception:
      pass  # журнал не должен ронять программу

  # ---------- аудит сервера ----------

  @staticmethod
  def _is_impersonated(c, e, login, eff, db_user):
    """Событие выполнено под чужим именем, если пользователь внутри ТОЙ ЖЕ сессии
    отличается от того, под которым она началась. Простое сравнение с логином
    не годится: учётная запись Windows/Microsoft и её логин SQL Server называются
    по-разному (MicrosoftAccount\\... и alans\\alans) даже без EXECUTE AS."""
    sid = e.get("session_id")
    if sid is not None:
      try:
        lo = (datetime.strptime(e["ts"], "%Y-%m-%d %H:%M:%S")
              - timedelta(hours=12)).strftime("%Y-%m-%d %H:%M:%S")
        first = c.execute(
            "SELECT eff_server FROM server_audit WHERE session_id = ? AND login = ?"
            " AND ts >= ? AND ts <= ? ORDER BY ts, id LIMIT 1",
            (sid, login, lo, e["ts"])).fetchone()
        first_db = c.execute(
            "SELECT db_user FROM server_audit WHERE session_id = ? AND login = ?"
            " AND ts >= ? AND ts <= ? AND db_user <> '' ORDER BY ts, id LIMIT 1",
            (sid, login, lo, e["ts"])).fetchone()
      except Exception:
        first = first_db = None
      if first:
        base_eff = str(first[0] or "").lower()
        base_db = str(first_db[0]).lower() if first_db else ""
        return int(bool(
            (eff and base_eff and eff.lower() != base_eff)
            or (db_user and base_db and db_user.lower() != base_db)
        ))
    # начала сессии в журнале нет: признак — пользователь БД отличается от логина
    low_db = db_user.lower()
    return int(bool(db_user and low_db not in ("dbo", "guest", "public")
                    and low_db != login.lower()
                    and low_db != str(eff or "").lower()))

  def audit_last_ts(self):
    with closing(sqlite3.connect(self.path)) as c:
      return c.execute("SELECT MAX(ts) FROM server_audit").fetchone()[0]

  def import_audit(self, events):
    """Добавляет события серверного аудита (по возрастанию времени).
    Каждое событие — словарь: ts, seq, action_id, action_name, succeeded,
    session_id, login (кто вошёл), eff_server, db_user, target, object,
    statement, info, app, host, ip, rows. Дубликаты пропускаются.
    Возвращает число новых записей."""
    added = 0
    with closing(sqlite3.connect(self.path)) as c:
      for e in events:
        name = e.get("action_name") or _AUDIT_FALLBACK.get(e.get("action_id"), "")
        login = str(e.get("login") or e.get("eff_server") or "—")
        db_user = str(e.get("db_user") or "")
        eff = str(e.get("eff_server") or "")
        low_login, low_db = login.lower(), db_user.lower()
        imp = self._is_impersonated(c, e, login, eff, db_user)
        rec = {
            "ts": e["ts"], "seq": e.get("seq"), "action_id": e.get("action_id"),
            "action_name": name, "succeeded": 1 if e.get("succeeded") else 0,
            "session_id": e.get("session_id"), "login": login, "eff_server": eff,
            "db_user": db_user, "target": e.get("target") or "",
            "impersonated": imp, "object": e.get("object") or "",
            "statement": " ".join(str(e.get("statement") or "").split())[:4000],
            "info": str(e.get("info") or "")[:500], "app": e.get("app") or "",
            "source": audit_source(e.get("app")), "host": e.get("host") or "",
            "ip": e.get("ip") or "", "rows": e.get("rows"),
        }
        exists = c.execute(
            "SELECT 1 FROM server_audit WHERE ts = ? AND seq IS ? AND action_id IS ?"
            " AND session_id IS ?",
            (rec["ts"], rec["seq"], rec["action_id"], rec["session_id"])).fetchone()
        if exists:
          continue
        try:
          rec["risk"], rec["risk_note"] = assess_audit(c, rec)
        except Exception:
          rec["risk"], rec["risk_note"] = 0, ""
        cols = ", ".join(rec)
        c.execute(f"INSERT INTO server_audit ({cols}) VALUES ({', '.join('?' * len(rec))})",
                  list(rec.values()))
        added += 1
      c.commit()
    return added

  def fetch_audit(self, login=None, date_from=None, date_to=None, text=None,
                  only_errors=False, only_outside=False, min_risk=0, limit=5000):
    """[(ts, login, db_user, eff_server, impersonated, source, host, ip,
    action_name, object, succeeded, risk, risk_note, statement, rows, app,
    target)], новые сверху."""
    sql = ("SELECT ts, login, db_user, eff_server, impersonated, source, host, ip,"
           " action_name, object, succeeded, risk, risk_note, statement, rows, app,"
           " target FROM server_audit WHERE 1=1")
    args = []
    if login:
      sql += " AND login = ?"
      args.append(login)
    if date_from:
      sql += " AND ts >= ?"
      args.append(f"{date_from:%Y-%m-%d} 00:00:00")
    if date_to:
      sql += " AND ts <= ?"
      args.append(f"{date_to:%Y-%m-%d} 23:59:59")
    if only_errors:
      sql += " AND succeeded = 0"
    if only_outside:
      sql += " AND source <> 'Программа'"
    if min_risk:
      sql += " AND risk >= ?"
      args.append(min_risk)
    sql += " ORDER BY ts DESC, id DESC"
    with closing(sqlite3.connect(self.path)) as c:
      rows = c.execute(sql, args).fetchall()
    if text:
      t = text.lower()
      rows = [r for r in rows
              if t in f"{r[1]} {r[2]} {r[3]} {r[5]} {r[6]} {r[8]} {r[9]} {r[13]}".lower()]
    return rows[:limit]

  def prune_audit(self, days=180):
    try:
      border = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
      self._writer().execute("DELETE FROM server_audit WHERE ts < ?", (border,))
    except Exception:
      pass

  def fired(self):
    """{логин: дата_увольнения} по записям журнала «Увольнение сотрудника»."""
    res = {}
    with closing(sqlite3.connect(self.path)) as c:
      rows = c.execute(
          "SELECT ts, details FROM action_log WHERE action = ? AND success = 1"
          " ORDER BY id", ("Увольнение сотрудника",),
      ).fetchall()
    for ts, details in rows:
      m = re.search(r"логин ([^,)]+)", details or "")
      if m:
        res[m.group(1).strip()] = ts[:10]
    return res

  def users(self):
    with closing(sqlite3.connect(self.path)) as c:
      return [r[0] for r in c.execute(
          "SELECT login FROM action_log UNION SELECT login FROM db_log"
          " UNION SELECT login FROM server_audit WHERE login IS NOT NULL ORDER BY login"
      )]

  def fetch(self, role=None, login=None, date_from=None, date_to=None,
            text=None, only_errors=False, limit=5000, min_risk=0):
    """Возвращает [(ts, login, role, action, details, success, risk, risk_note)],
    новые сверху."""
    sql = ("SELECT ts, login, role, action, details, success, risk, risk_note"
           " FROM action_log WHERE 1=1")
    args = []
    if min_risk:
      sql += " AND risk >= ?"
      args.append(min_risk)
    if role:
      sql += " AND role = ?"
      args.append(role)
    if login:
      sql += " AND login = ?"
      args.append(login)
    if date_from:
      sql += " AND ts >= ?"
      args.append(f"{date_from:%Y-%m-%d} 00:00:00")
    if date_to:
      sql += " AND ts <= ?"
      args.append(f"{date_to:%Y-%m-%d} 23:59:59")
    if only_errors:
      sql += " AND success = 0"
    sql += " ORDER BY id DESC"
    with closing(sqlite3.connect(self.path)) as c:
      rows = c.execute(sql, args).fetchall()
    if text:  # поиск без учёта регистра (в SQLite для кириллицы он не работает)
      t = text.lower()
      rows = [r for r in rows if t in f"{r[1]} {r[3]} {r[4]}".lower()]
    return rows[:limit]


def install_db_logging(db, log):
  """Оборачивает методы доступа к БД (execute_query, get_data, get_list,
  get_next_id, fetch_one):
    • журнал действий — понятные действия пользователя (выдача, увольнение…);
    • журнал БД — КАЖДЫЙ запрос: от какого пользователя, что за операция,
      объект, SQL, параметры (пароли скрываются), число строк, результат.
  Безопасно вызывать повторно."""
  db._action_logger = log
  if getattr(db, "_action_log_installed", False):
    return
  db._action_log_installed = True
  db.last_report = "Отчёт библиотеки"
  state = {"busy": False}

  def who():
    return getattr(db, "user_login", None), getattr(db, "current_role", None)

  def record_action(sql, params, ok, msg="", extra=""):
    rule = match_rule(sql)
    if not rule:
      return
    action, details_fn, title = rule
    db.last_report = title
    try:
      details = details_fn(params)
    except Exception:
      details = ""
    if extra:
      details = f"{details}, {extra}" if details else extra
    if not ok:
      action = action or title
      details = f"{details} | ошибка: {str(msg)[:200]}"
    elif action is None:
      return
    login, role = who()
    db._action_logger.log(login, role, action, details, ok)

  def record_db(sql, params, ok, msg, rows, ms):
    try:
      op, obj = classify_sql(sql)
      login, role = who()
      db._action_logger.log_db(
          login, role, op, obj, describe_sql(sql, op, obj), sql,
          params_text(sql, params), rows, ok, msg, ms,
      )
    except Exception:
      pass

  def run(call, sql, params, kind):
    nested = state["busy"]          # вложенный вызов — не пишем второй раз
    state["busy"] = True
    t0 = time.perf_counter()
    try:
      result = call()
    except Exception as e:
      state["busy"] = nested
      if not nested:
        ms = int((time.perf_counter() - t0) * 1000)
        record_action(sql, params, False, str(e))
        record_db(sql, params, False, str(e), None, ms)
      raise
    state["busy"] = nested
    if nested:
      return result
    ms = int((time.perf_counter() - t0) * 1000)
    ok, msg, rows = True, "", None
    if kind == "exec":
      if isinstance(result, tuple) and len(result) == 2:
        ok, msg = result
      else:
        ok = bool(result)
      try:
        rc = db.cursor.rowcount
        rows = rc if isinstance(rc, int) and rc >= 0 else None
      except Exception:
        rows = None
      record_action(sql, params, ok, msg)
    elif kind == "get":
      try:
        rows = len(result[1])
      except Exception:
        rows = None
      record_action(sql, params, True, "",
                    rows_text("SELECT", rows) if rows is not None else "")
    elif kind == "list":
      try:
        rows = len(result)
      except Exception:
        rows = None
    elif kind == "one":
      rows = 1 if result else 0
    record_db(sql, params, ok, msg, rows, ms)
    return result

  orig_exec = db.execute_query
  orig_get = db.get_data
  orig_list = getattr(db, "get_list", None)
  orig_next = getattr(db, "get_next_id", None)

  def exec_wrapper(sql, *args, **kwargs):
    params = args[0] if args else kwargs.get("params")
    return run(lambda: orig_exec(sql, *args, **kwargs), sql, params, "exec")

  def get_wrapper(query, *args, **kwargs):
    params = args[0] if args else kwargs.get("params")
    return run(lambda: orig_get(query, *args, **kwargs), query, params, "get")

  db.execute_query = exec_wrapper
  db.get_data = get_wrapper

  if orig_list:
    def list_wrapper(query, *args, **kwargs):
      params = args[0] if args else kwargs.get("params")
      return run(lambda: orig_list(query, *args, **kwargs), query, params, "list")
    db.get_list = list_wrapper

  if orig_next:
    def next_wrapper(table, column, *args, **kwargs):
      sql = f"SELECT ISNULL(MAX({column}), 0) + 1 FROM {table}"
      return run(lambda: orig_next(table, column, *args, **kwargs), sql, None, "list")
    db.get_next_id = next_wrapper

  def fetch_one(sql, params=()):
    """cursor.execute + fetchone с записью в журнал БД."""
    def call():
      db.cursor.execute(sql, params)
      return db.cursor.fetchone()
    return run(call, sql, list(params) if params else None, "one")

  db.fetch_one = fetch_one


def exec_autocommit(db, sql, params=None):
  """Выполняет запрос ВНЕ транзакции (нужно для sp_password и процедур,
  создающих логины). Соединение на время вызова переводится в autocommit."""
  conn = None
  try:
    import pyodbc
    for value in list(vars(db).values()):
      if isinstance(value, pyodbc.Connection):
        conn = value
        break
  except Exception:
    conn = None
  if conn is None:
    return db.execute_query(sql, params)
  old = conn.autocommit
  try:
    try:
      conn.commit()          # закрываем неявную транзакцию, если она открыта
    except Exception:
      pass
    conn.autocommit = True
    return db.execute_query(sql, params)
  finally:
    try:
      conn.autocommit = old
    except Exception:
      pass


def install_login_watch(log):
  """Следит за неудачными входами в SQL Server: перехватывает pyodbc.connect
  и при ошибке 18456 («Login failed») пишет в журнал «Неудачный вход» с оценкой
  риска. Пароль в журнал не попадает. Безопасно вызывать повторно."""
  import pyodbc
  if getattr(pyodbc, "_lib_login_watch", False):
    return
  real_connect = pyodbc.connect

  def watched(*args, **kwargs):
    # Помечаем подключения программы: в аудите сервера видно, что запрос из неё
    if args and isinstance(args[0], str) and not re.search(r"(^|;)\s*APP\s*=", args[0], re.I):
      args = (args[0].rstrip("; ") + ";APP=LibraryApp;",) + tuple(args[1:])
    try:
      return real_connect(*args, **kwargs)
    except pyodbc.Error as e:
      try:
        text = " ".join(str(a) for a in e.args)
        conn = str(args[0]) if args else ""
        extra = ";".join(f"{k}={v}" for k, v in kwargs.items() if k.upper() == "UID")
        m = re.search(r"(?:^|;)\s*UID\s*=\s*([^;]+)", f"{conn};{extra}", re.I)
        if m and ("18456" in text or "28000" in text):
          low = text.lower()
          if "disabled" in low or "18470" in text or "отключ" in low:
            reason = "вход в отключённую учётную запись"
          else:
            reason = "неверный логин или пароль"
          log.log(m.group(1).strip(), "", "Неудачный вход", reason, False)
      except Exception:
        pass
      raise

  pyodbc.connect = watched
  pyodbc._lib_login_watch = True