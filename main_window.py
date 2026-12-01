import os
import re
import secrets
import string
import time
from collections import Counter
from datetime import date, datetime, timedelta

import pyodbc
from PyQt6.QtCore import QDate, Qt, QTimer
from PyQt6.QtGui import QBrush, QColor
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from action_log import (RISK_COLORS, RISK_NAMES, ActionLog, exec_autocommit,
                        audit_action_ru, humanize_details, install_db_logging,
                        rows_text)
from day_picker import PeriodPicker
from password_dialog import ChangePasswordDialog
from reports import ReportExporter
from theme import apply_theme, get_current_theme

# Пути для аудита и резервной копии — при переносе на другой ПК меняются здесь.
AUDIT_PATH = r"E:\GREAT LOCK IN\администрирование бд\SQL_Audit\*"
# Полный аудит (скрипт sql/03_server_audit.sql): действия из SSMS и любых клиентов
SERVER_AUDIT_PATH = r"E:\GREAT LOCK IN\администрирование бд\SQL_Audit_Full\*"
BACKUP_PATH = r"E:\GREAT LOCK IN\администрирование бд\library_full.bak"

LOGIN_RE = re.compile(r"^[A-Za-z0-9_.\-]{3,50}$")
LOGIN_HINT = "Логин: 3–50 символов, только латиница, цифры, _ . -"

ROLE_NAMES = {
    "Role_Reader": "Читатель",
    "Role_Librarian": "Библиотекарь",
    "Role_Head": "Заведующий библиотекой",
    "Role_DBA": "Администратор БД",
}


class MainWindow(QMainWindow):

  def __init__(self, db_manager, auth_window):
    super().__init__()
    self.db = db_manager
    self.auth_window = auth_window
    self.action_log = ActionLog()
    self.table_titles = {}
    self.fired_logins = {}
    install_db_logging(self.db, self.action_log)
    self.action_log.prune_db(90)
    self.action_log.prune_audit(180)
    self._fired_loaded_at = 0.0
    self.setWindowTitle(f"АИС «Библиотека» — {self.db.user_login}")
    self.resize(1320, 880)

    # Инициализация всех таблиц
    self.table_cat = QTableWidget()
    self.table_prof = QTableWidget()
    self.table_adm = QTableWidget()
    self.table_staff = QTableWidget()
    self.table_dba = QTableWidget()
    self.table_readers = QTableWidget()
    self.table_log = QTableWidget()

    self.central = QWidget()
    self.setCentralWidget(self.central)
    self.main_layout = QVBoxLayout(self.central)
    self.main_layout.setContentsMargins(16, 14, 16, 16)
    self.main_layout.setSpacing(12)

    # --- ВЕРХНЯЯ КАРТОЧКА ПРОФИЛЯ ---
    header_card = QFrame()
    header_card.setObjectName("HeaderCard")
    top_bar = QHBoxLayout(header_card)
    top_bar.setContentsMargins(18, 12, 18, 12)

    title_lbl = QLabel("📚 Библиотечная система")
    title_lbl.setProperty("role", "title")

    user_lbl = QLabel(f"  •  <b>{self.db.user_login}</b>")

    role_human = ROLE_NAMES.get(
        self.db.current_role, str(self.db.current_role)
    )
    role_badge = QLabel(role_human)
    role_badge.setObjectName("RoleBadge")

    self.btn_theme = QPushButton(
        "☀️ Светлая тема"
        if get_current_theme() == "dark"
        else "🌙 Тёмная тема"
    )
    self.btn_theme.setProperty("role", "secondary")
    self.btn_theme.clicked.connect(self.toggle_theme)

    btn_logout = QPushButton("🚪 Сменить пользователя")
    btn_logout.setProperty("role", "secondary")
    btn_logout.clicked.connect(self.logout)

    btn_pwd = QPushButton("🔑 Сменить пароль")
    btn_pwd.setProperty("role", "secondary")
    btn_pwd.clicked.connect(self.change_password)

    top_bar.addWidget(title_lbl)
    top_bar.addWidget(user_lbl)
    top_bar.addSpacing(8)
    top_bar.addWidget(role_badge)
    top_bar.addStretch()
    top_bar.addWidget(self.btn_theme)
    top_bar.addWidget(btn_pwd)
    top_bar.addWidget(btn_logout)
    self.main_layout.addWidget(header_card)

    self.tabs = QTabWidget()
    self.main_layout.addWidget(self.tabs)

    # --- РАСПРЕДЕЛЕНИЕ ВКЛАДОК ПО РОЛЯМ ---
    if self.db.current_role in ["Role_Reader", "Role_Librarian", "Role_Head"]:
      self.setup_cat_tab()

    if self.db.current_role in ["Role_Reader", "Role_Librarian"]:
      self.setup_prof_tab()

    if self.db.current_role in ["Role_Librarian", "Role_Head"]:
      self.setup_adm_tab()

    if self.db.current_role == "Role_Head":
      self.setup_staff_tab()

    if self.db.current_role in ["Role_Librarian", "Role_Head"]:
      self.setup_readers_management_tab()

    if self.db.current_role == "Role_DBA":
      self.setup_dba_maintenance_tab()

    if self.db.current_role in ["Role_Librarian", "Role_Head", "Role_DBA"]:
      self.setup_log_tab()

    self.log_action("Вход в систему", "Открыто главное окно")
    self.refresh()

  def toggle_theme(self):
    app = QApplication.instance()
    new_mode = "light" if get_current_theme() == "dark" else "dark"
    apply_theme(app, new_mode)
    self.btn_theme.setText(
        "☀️ Светлая тема" if new_mode == "dark" else "🌙 Тёмная тема"
    )

  def logout(self):
    self.auth_window.show()
    self.close()

  def setup_cat_tab(self):
    tab = QWidget()
    lay = QVBoxLayout(tab)
    lay.setContentsMargins(16, 16, 16, 16)
    lay.setSpacing(14)

    # Панель поиска
    search_lay = QHBoxLayout()
    self.s = QLineEdit()
    self.s.setClearButtonEnabled(True)
    self.s.setPlaceholderText(
        "🔎  Поиск по названию книги, году, инв. номеру, залу или стеллажу..."
    )

    self.search_timer = QTimer(self)
    self.search_timer.setSingleShot(True)
    self.search_timer.setInterval(250)
    self.search_timer.timeout.connect(self.do_search)
    self.s.textChanged.connect(self.search_timer.start)

    btn_author_q = QPushButton("✍ Найти по автору")
    btn_author_q.setToolTip(
        "Выполнить поиск книг по ФИО автора (хранимая процедура)"
    )
    btn_author_q.clicked.connect(self.query_books_by_author)

    btn_clear = QPushButton("Очистить")
    btn_clear.setProperty("role", "secondary")
    btn_clear.clicked.connect(self.clear_cat_search)

    search_lay.addWidget(self.s, stretch=1)
    search_lay.addWidget(btn_author_q)
    search_lay.addWidget(btn_clear)
    lay.addLayout(search_lay)

    # Красивая карточка-заглушка (видна, пока поиск пуст или ничего не найдено)
    self.cat_empty_card = QFrame()
    self.cat_empty_card.setObjectName("EmptyCard")
    empty_lay = QVBoxLayout(self.cat_empty_card)
    empty_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
    empty_lay.setSpacing(8)

    self.cat_empty_icon = QLabel("📖")
    self.cat_empty_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
    self.cat_empty_icon.setStyleSheet("font-size: 38px;")

    self.cat_empty_title = QLabel("Начните поиск по фонду библиотеки")
    self.cat_empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
    self.cat_empty_title.setProperty("role", "title")

    self.cat_empty_sub = QLabel(
        "Введите название книги, год издания, зал или номер стеллажа в строку"
        " выше"
    )
    self.cat_empty_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
    self.cat_empty_sub.setProperty("role", "muted")

    empty_lay.addWidget(self.cat_empty_icon)
    empty_lay.addWidget(self.cat_empty_title)
    empty_lay.addWidget(self.cat_empty_sub)
    lay.addWidget(self.cat_empty_card, stretch=1)

    # Таблица скрыта до получения реальных результатов
    self.table_cat.hide()
    lay.addWidget(self.table_cat, stretch=1)

    self.tabs.addTab(tab, "📚  Каталог")

  def _show_cat_placeholder(
      self,
      icon="📖",
      title="Начните поиск по фонду библиотеки",
      sub=(
          "Введите название книги, год издания, зал или номер стеллажа в"
          " строку выше"
      ),
  ):
    self.table_cat.setRowCount(0)
    self.table_cat.setColumnCount(0)
    self.table_cat.hide()
    self.cat_empty_icon.setText(icon)
    self.cat_empty_title.setText(title)
    self.cat_empty_sub.setText(sub)
    self.cat_empty_card.show()

  def clear_cat_search(self):
    """Сбрасывает поиск и скрывает таблицу каталога"""
    if hasattr(self, "s"):
      self.s.clear()
    self._show_cat_placeholder()

  def setup_prof_tab(self):
    tab = QWidget()
    lay = QVBoxLayout(tab)
    lay.setContentsMargins(16, 16, 16, 16)
    lay.setSpacing(12)

    lbl = QLabel("👤 Личная карточка пользователя")
    lbl.setProperty("role", "title")
    lay.addWidget(lbl)
    lay.addWidget(self.table_prof)

    if self.db.current_role == "Role_Reader":
      be = QPushButton("📝 Редактировать профиль")
      be.clicked.connect(self.edit_prof)
      lay.addWidget(be, alignment=Qt.AlignmentFlag.AlignLeft)

    self.tabs.addTab(tab, "👤  Профиль")

  def setup_adm_tab(self):
    tab = QWidget()
    lay = QVBoxLayout(tab)
    lay.setContentsMargins(16, 16, 16, 16)
    lay.setSpacing(10)

    # --- БЛОК 1: АНАЛИТИКА И ОТЧЕТЫ ---
    lay.addWidget(QLabel("<b>📊 Аналитика и сводные отчёты:</b>"))
    ana_lay = QHBoxLayout()

    btn_debtors = QPushButton("🚩 Книги на руках")
    btn_debtors.clicked.connect(
        lambda: self.load_data(
            self.table_adm, "SELECT * FROM View_Books_On_Hands"
        )
    )

    btn_minor = QPushButton("👶 Несовершеннолетние")
    btn_minor.clicked.connect(self.query_minors)

    btn_finance = QPushButton("💰 Стоимость по стеллажу")
    btn_finance.clicked.connect(self.proc_financial_report)

    btn_movement = QPushButton("📦 Движение фонда")
    btn_movement.clicked.connect(
        lambda: self.load_data(
            self.table_adm, "SELECT * FROM LibrarianMovementReport"
        )
    )

    btn_new = QPushButton("🆕 Новые поступления")
    btn_new.clicked.connect(
        lambda: self.load_data(
            self.table_adm, "SELECT * FROM Books_Received_Current_Year_View"
        )
    )

    for b in [btn_debtors, btn_minor, btn_finance, btn_movement, btn_new]:
      ana_lay.addWidget(b)
    lay.addLayout(ana_lay)

    # --- БЛОК 2: ЭКСПОРТ И СПЕЦ. ПРОЦЕДУРЫ ---
    lay.addWidget(QLabel("<b>🛠 Справочники и экспорт:</b>"))
    act_lay = QHBoxLayout()

    b_xls = QPushButton("📗 Экспорт Excel")
    b_xls.clicked.connect(
        lambda: self.export_report("excel", self.table_adm)
    )

    b_pdf = QPushButton("📕 Экспорт PDF")
    b_pdf.clicked.connect(
        lambda: self.export_report("pdf", self.table_adm)
    )

    btn_mass_auth = QPushButton("✍ Добавить пакет авторов")
    btn_mass_auth.clicked.connect(self.proc_mass_authors)

    btn_check_auth = QPushButton("📋 Все авторы")
    btn_check_auth.clicked.connect(self.view_all_authors)

    btn_upd_book = QPushButton("🆙 Изменить книгу")
    btn_upd_book.clicked.connect(self.proc_update_book_info)

    for b in [b_xls, b_pdf, btn_mass_auth, btn_check_auth, btn_upd_book]:
      act_lay.addWidget(b)
    lay.addLayout(act_lay)

    lay.addWidget(self.table_adm)

    # --- БЛОК 3: УПРАВЛЕНИЕ ВЫДАЧЕЙ ---
    lay.addWidget(QLabel("<b>📖 Операции с фондом:</b>"))
    btns = QHBoxLayout()

    bi = QPushButton("📖 Выдать книгу")
    bi.clicked.connect(self.form_issue)

    ba = QPushButton("✍ Добавить автора")
    ba.clicked.connect(self.form_author)

    bb = QPushButton("📚 Создать книгу")
    bb.clicked.connect(self.form_add_book_to_author)

    bd = QPushButton("🗑 Удалить выдачу")
    bd.setProperty("role", "danger")
    bd.clicked.connect(self.do_del)

    for b in [bi, ba, bb, bd]:
      btns.addWidget(b)
    lay.addLayout(btns)

    self.tabs.addTab(tab, "🛠  Управление")

  def setup_staff_tab(self):
    tab = QWidget()
    lay = QVBoxLayout(tab)
    lay.setContentsMargins(16, 16, 16, 16)
    lay.setSpacing(12)

    lbl = QLabel("👔 Штат сотрудников библиотеки")
    lbl.setProperty("role", "title")
    lay.addWidget(lbl)
    lay.addWidget(self.table_staff)

    btns = QHBoxLayout()
    btn_add = QPushButton("👤 Нанять библиотекаря")
    btn_add.clicked.connect(self.form_add_librarian)

    btn_acc = QPushButton("🔑 Создать доступ")
    btn_acc.setToolTip(
        "Создать логин для выбранного сотрудника, если у него ещё нет доступа "
        "в систему (временный пароль 123)"
    )
    btn_acc.setProperty("role", "secondary")
    btn_acc.clicked.connect(self.create_access_for_librarian)

    btn_del = QPushButton("❌ Уволить сотрудника")
    btn_del.setProperty("role", "danger")
    btn_del.clicked.connect(self.do_fire_librarian)

    btns.addWidget(btn_add)
    btns.addWidget(btn_acc)
    btns.addWidget(btn_del)
    btns.addStretch()
    lay.addLayout(btns)

    self.tabs.addTab(tab, "👔  Персонал")

  # =========================
  # ВАЛИДАЦИЯ ДАННЫХ
  # =========================

  def validate_name(self, text):
    pattern = r"^[А-Яа-яЁёA-Za-z\s\-]+$"
    return bool(re.fullmatch(pattern, text.strip()))

  def validate_phone(self, phone):
    pattern = r"^\d{5,15}$"
    return bool(re.fullmatch(pattern, phone.strip()))

  def validate_text_required(self, text):
    return bool(text.strip())

  def validate_book_name(self, text):
    return len(text.strip()) >= 2

  # =========================
  # ОБНОВЛЕНИЕ И ПОИСК
  # =========================

  def refresh(self):
    """Обновление данных с проверкой прав доступа по ролям"""
    if self.db.current_role != "Role_DBA":
      if hasattr(self, "s") and self.s.text().strip():
        self.do_search()
      else:
        self._show_cat_placeholder()

    if self.db.current_role == "Role_Reader":
      self.load_data(self.table_prof, "SELECT * FROM v_MyProfile_Reader")
    elif self.db.current_role == "Role_Librarian":
      self.load_data(self.table_prof, "SELECT * FROM v_MyProfile_Librarian")

    if self.db.current_role in ["Role_Librarian", "Role_Head"]:
      self.load_data(self.table_adm, "SELECT * FROM Book_Issuance")

    if self.db.current_role == "Role_Head":
      self.refresh_staff()

    if hasattr(self, "table_log"):
      self.refresh_log()

  def load_data(self, table, query, params=None):
    self.db.last_report = None
    cols, rows = self.db.get_data(query, params)
    self.table_titles[id(table)] = getattr(self.db, "last_report", None)
    if not cols:
      return 0
    table.setColumnCount(len(cols))
    table.setHorizontalHeaderLabels(cols)
    table.setRowCount(len(rows))
    for r, row in enumerate(rows):
      for c, val in enumerate(row):
        table.setItem(
            r, c, QTableWidgetItem(str(val if val is not None else ""))
        )
    table.resizeColumnsToContents()
    return len(rows)

  def do_search(self):
    """Поиск по базе: таблица и заголовки столбцов появляются только если есть совпадения"""
    txt = self.s.text().strip()
    if not txt:
      self._show_cat_placeholder()
      return

    pattern = f"%{txt}%"
    sql = """
            SELECT *
            FROM Full_Book_Info_View
            WHERE [Название книги] LIKE ?
               OR CAST([Год] AS NVARCHAR(20)) LIKE ?
               OR CAST([Инв №] AS NVARCHAR(20)) LIKE ?
               OR [Зал] LIKE ?
               OR [Стеллаж] LIKE ?
            ORDER BY [Название книги] ASC
        """
    count = self.load_data(
        self.table_cat, sql, [pattern, pattern, pattern, pattern, pattern]
    )
    if count == 0:
      self._show_cat_placeholder(
          icon="🔍",
          title=f"По запросу «{txt}» ничего не найдено",
          sub=(
              "Попробуйте изменить формулировку или воспользоваться поиском по"
              " автору"
          ),
      )
    else:
      self.cat_empty_card.hide()
      self.table_cat.show()

  # =========================
  # ОПЕРАЦИИ С ДАННЫМИ
  # =========================

  def edit_prof(self):
    d = QDialog(self)
    d.setWindowTitle("Редактирование профиля")
    d.setMinimumWidth(420)
    f = QFormLayout(d)

    n_in = QLineEdit()
    a_in = QLineEdit()
    p_in = QLineEdit()
    w_in = QLineEdit()
    pr_in = QLineEdit()

    f.addRow("Новое ФИО:", n_in)
    f.addRow("Новый адрес:", a_in)
    f.addRow("Новый телефон:", p_in)
    f.addRow("Новое место работы:", w_in)
    f.addRow("Новая профессия:", pr_in)

    btn = QPushButton("💾 Применить и обновить")
    btn.clicked.connect(d.accept)
    f.addRow(btn)

    if d.exec():
      v_n = n_in.text().strip()
      v_a = a_in.text().strip()
      v_p = p_in.text().strip()
      v_w = w_in.text().strip()
      v_pr = pr_in.text().strip()

      if v_n and not self.validate_name(v_n):
        QMessageBox.warning(
            self, "Ошибка ввода", "ФИО должно содержать только буквы!"
        )
        return

      if v_p and not self.validate_phone(v_p):
        QMessageBox.warning(
            self, "Ошибка ввода", "Телефон должен содержать от 5 до 15 цифр!"
        )
        return

      sql = """
                UPDATE Readers
                SET name          = CASE WHEN ? = '' THEN name ELSE ? END,
                    adress        = CASE WHEN ? = '' THEN adress ELSE ? END,
                    phone         = CASE WHEN ? = '' THEN phone ELSE ? END,
                    place_of_work = CASE WHEN ? = '' THEN place_of_work ELSE ? END,
                    profession    = CASE WHEN ? = '' THEN profession ELSE ? END
                WHERE name = (SELECT TOP 1 name FROM v_MyProfile_Reader)
            """
      params = [v_n, v_n, v_a, v_a, v_p, v_p, v_w, v_w, v_pr, v_pr]

      ok, msg = self.db.execute_query(sql, params)
      if ok:
        self.refresh()
        QMessageBox.information(self, "ОК", "Данные обновлены!")
      else:
        QMessageBox.critical(self, "Ошибка БД", msg)

  def form_add_book_to_author(self):
    try:
      next_book_id = self.db.get_next_id("Book", "id")
      next_inv_id = self.db.get_next_id("Inventory_Numbers", "id")

      authors = self.db.get_list("SELECT authorID, name FROM Authors_Name")
      classes = self.db.get_list("SELECT id, name FROM Classifier")
      racks = self.db.get_list(
          "SELECT id, name + ' (' + location_of_rack + ')' FROM"
          " Storage_Location"
      )

      d = QDialog(self)
      d.setWindowTitle("Добавление новой книги в фонд")
      d.setMinimumWidth(440)
      f = QFormLayout(d)

      name_in = QLineEdit()
      year_in = QSpinBox()
      year_in.setRange(1000, 2026)
      year_in.setValue(2026)

      price_in = QSpinBox()
      price_in.setRange(0, 100000)
      price_in.setSingleStep(100)

      cb_auth = QComboBox()
      for r in authors:
        cb_auth.addItem(str(r[1]), r[0])

      cb_class = QComboBox()
      for r in classes:
        cb_class.addItem(str(r[1]), r[0])

      cb_rack = QComboBox()
      for r in racks:
        cb_rack.addItem(str(r[1]), r[0])

      f.addRow(
          QLabel(f"<b>ID книги:</b> {next_book_id} | <b>Инв №:</b> {next_inv_id}")
      )
      f.addRow("Название книги:", name_in)
      f.addRow("Год издания:", year_in)
      f.addRow("Сумма залога (тг):", price_in)
      f.addRow("Дисциплина:", cb_class)
      f.addRow("Автор:", cb_auth)
      f.addRow("Место хранения:", cb_rack)

      btn = QPushButton("💾 Сохранить в базу")
      btn.clicked.connect(d.accept)
      f.addRow(btn)

      if d.exec():
        book_title = name_in.text().strip()
        if not self.validate_book_name(book_title):
          QMessageBox.warning(
              self, "Ошибка", "Введите корректное название книги!"
          )
          return

        ok1, msg1 = self.db.execute_query(
            "INSERT INTO Book (id, name, classifierID) VALUES (?, ?, ?)",
            [next_book_id, book_title, cb_class.currentData()],
        )
        if not ok1:
          raise Exception(msg1)

        ok2, msg2 = self.db.execute_query(
            "UPDATE Authors_Name SET bookID = ? WHERE authorID = ?",
            [next_book_id, cb_auth.currentData()],
        )
        if not ok2:
          raise Exception(msg2)

        ok3, msg3 = self.db.execute_query(
            "INSERT INTO Publications (bookID, year_of_public) VALUES (?, ?)",
            [next_book_id, year_in.value()],
        )
        if not ok3:
          raise Exception(msg3)

        ok4, msg4 = self.db.execute_query(
            """
                    INSERT INTO Inventory_Numbers (id, bookID, date_of_receipt, deposit_amount, storageRackID)
                    VALUES (?, ?, GETDATE(), ?, ?)
                    """,
            [next_inv_id, next_book_id, price_in.value(), cb_rack.currentData()],
        )
        if not ok4:
          raise Exception(msg4)

        self.refresh()
        QMessageBox.information(
            self, "Успех", "Книга успешно добавлена в фонд!"
        )

    except Exception as e:
      QMessageBox.critical(
          self, "Ошибка при создании", f"Проверьте правильность данных:\n{e}"
      )

  def form_issue(self):
    try:
      lib_row = self.db.fetch_one(
          "SELECT id FROM Librarian WHERE SystemLogin = ?",
          (self.db.user_login,),
      )
      lib_id = lib_row[0] if lib_row else None

      books = self.db.get_list("SELECT id, name FROM Book")
      readers = self.db.get_list("SELECT id, name FROM Readers")
      next_inv = self.db.get_next_id("Inventory_Numbers", "id")

      d = QDialog(self)
      f = QFormLayout(d)
      d.setWindowTitle("Выдача книги")
      d.setMinimumWidth(420)

      cb_b = QComboBox()
      cb_r = QComboBox()
      days = QSpinBox()
      price = QSpinBox()
      days.setRange(1, 365)
      days.setValue(14)
      price.setRange(0, 100000)

      for r in books:
        cb_b.addItem(str(r[1]), r[0])
      for r in readers:
        cb_r.addItem(str(r[1]), r[0])

      f.addRow("Книга:", cb_b)
      f.addRow("Читатель:", cb_r)
      f.addRow("Срок (дней):", days)
      f.addRow("Залог (тг):", price)

      btn = QPushButton("✅ Оформить")
      btn.clicked.connect(d.accept)
      f.addRow(btn)

      if d.exec():
        self.db.execute_query(
            "INSERT INTO Inventory_Numbers (id, bookID, date_of_receipt,"
            " deposit_amount) VALUES (?, ?, GETDATE(), ?)",
            [next_inv, cb_b.currentData(), price.value()],
        )
        self.db.execute_query(
            "DISABLE TRIGGER trg_BookIssuance_Insert ON Book_Issuance"
        )
        try:
          sql = """
                        INSERT INTO Book_Issuance (invNum, reader, date_of_delivery, how_long, date_of_return, librarian)
                        VALUES (?, ?, GETDATE(), ?, DATEADD(day, ?, GETDATE()), ?)
                    """
          ok, msg = self.db.execute_query(
              sql,
              [
                  next_inv,
                  cb_r.currentData(),
                  days.value(),
                  days.value(),
                  lib_id,
              ],
          )
          if not ok:
            raise Exception(msg)
        finally:
          self.db.execute_query(
              "ENABLE TRIGGER trg_BookIssuance_Insert ON Book_Issuance"
          )

        self.refresh()
        QMessageBox.information(self, "ОК", "Выдача успешно оформлена!")
    except Exception as e:
      QMessageBox.critical(self, "Ошибка", str(e))

  def query_books_by_author(self):
    name, ok = QInputDialog.getText(
        self, "Поиск по автору", "Введите ФИО автора:"
    )
    if ok and name.strip():
      count = self.load_data(
          self.table_cat,
          "EXEC Get_BooksByAuthorName @AuthorName = ?",
          [name.strip()],
      )
      if count == 0:
        self._show_cat_placeholder(
            icon="✍",
            title=f"Книги автора «{name.strip()}» не найдены",
            sub="Проверьте правильность написания фамилии или имени автора",
        )
      else:
        self.cat_empty_card.hide()
        self.table_cat.show()

  def form_add_librarian(self):
    try:
      next_id = self.db.get_next_id("Librarian", "id")
      n, ok1 = QInputDialog.getText(self, "Найм сотрудника", "ФИО:")
      if not ok1 or not self.validate_name(n):
        if ok1:
          QMessageBox.warning(
              self, "Ошибка", "ФИО должно содержать только буквы!"
          )
        return

      l, ok2 = QInputDialog.getText(
          self, "Найм сотрудника", "Логин для входа (латиница, цифры, _ . -):"
      )
      if ok2 and l.strip():
        login = l.strip()
        if not LOGIN_RE.match(login):
          QMessageBox.warning(self, "Ошибка", LOGIN_HINT)
          return

        # 1) создаём SQL-учётную запись с индивидуальным временным паролем
        ok, msg, temporary_password = self.create_db_account(login, "Role_Librarian")
        if not ok:
          QMessageBox.critical(self, "Ошибка БД", msg)
          return

        # 2) добавляем строку сотрудника; при неудаче убираем созданный логин
        ok, msg = self.db.execute_query(
            "INSERT INTO Librarian (id, name, SystemLogin) VALUES (?, ?, ?)",
            [next_id, n.strip(), login],
        )
        if ok:
          self.refresh()
          QMessageBox.information(
              self, "Сотрудник нанят",
              f"Сотрудник «{n.strip()}» добавлен.\n\n"
              f"Логин: {login}\nВременный пароль: {temporary_password}\n\n"
              "Передайте пароль пользователю безопасным способом. "
              "При первом входе потребуется его сменить.",
          )
        else:
          self.db.execute_query(
              "EXEC dbo.sp_DropNewAccount @LoginName = ?", [login]
          )
          QMessageBox.critical(self, "Ошибка БД", msg)
    except Exception as e:
      QMessageBox.critical(self, "Ошибка", str(e))

  def do_fire_librarian(self):
    curr = self.table_staff.currentRow()
    if curr < 0:
      QMessageBox.warning(self, "Внимание", "Выберите сотрудника в таблице!")
      return
    sid = self.table_staff.item(curr, 0).text()
    name = self.table_staff.item(curr, 1).text()
    login = self.table_staff.item(curr, 2).text()
    status = (
        self.table_staff.item(curr, 3).text()
        if self.table_staff.columnCount() > 3 else ""
    )
    if status == "Уволен":
      QMessageBox.information(self, "Инфо", "Этот сотрудник уже уволен.")
      return
    if login.strip().lower() == str(self.db.user_login).strip().lower():
      QMessageBox.warning(self, "Внимание", "Нельзя уволить самого себя.")
      return
    if (
        QMessageBox.question(
            self, "Подтверждение",
            f"Уволить сотрудника «{name}» (логин {login})?\n\n"
            "Он будет убран из всех ролей, а доступ к базе данных закрыт. "
            "История его действий сохранится.",
        )
        != QMessageBox.StandardButton.Yes
    ):
      return
    ok, msg = self.db.execute_query(
        "EXEC dbo.sp_FireLibrarian @LibrarianID = ?", [sid]
    )
    if ok:
      self.log_action(
          "Увольнение сотрудника",
          f"{name} (логин {login}, ID {sid}); роли сняты, доступ к БД закрыт",
      )
      self._fired_loaded_at = 0.0
      self.refresh()
      QMessageBox.information(
          self, "Готово", f"Сотрудник «{name}» уволен, доступ закрыт."
      )
    else:
      QMessageBox.critical(self, "Ошибка БД", msg)

  def form_author(self):
    next_id = self.db.get_next_id("Authors_Name", "authorID")
    name, ok = QInputDialog.getText(self, "Новый автор", "ФИО автора:")
    if ok and name.strip():
      if not self.validate_name(name):
        QMessageBox.warning(
            self, "Ошибка", "ФИО автора должно содержать только буквы!"
        )
        return
      ok_q, msg = self.db.execute_query(
          "INSERT INTO Authors_Name (authorID, name) VALUES (?, ?)",
          [next_id, name.strip()],
      )
      if ok_q:
        self.refresh()
      else:
        QMessageBox.critical(self, "Ошибка БД", msg)

  def do_del(self):
    curr = self.table_adm.currentRow()
    if curr < 0:
      QMessageBox.warning(self, "Внимание", "Выберите строку выдачи в таблице!")
      return
    if (
        QMessageBox.question(self, "Подтверждение", "Удалить выбранную выдачу?")
        != QMessageBox.StandardButton.Yes
    ):
      return
    if curr >= 0:
      val = self.table_adm.item(curr, 0).text()
      ok, msg = self.db.execute_query(
          "DELETE FROM Book_Issuance WHERE invNum = ?", [val]
      )
      if ok:
        self.refresh()
      else:
        QMessageBox.critical(self, "Ошибка БД", msg)

  def proc_financial_report(self):
    rack_id, ok = QInputDialog.getInt(
        self, "Стоимость фонда", "Введите ID стеллажа (RackID):", 1, 0, 1000
    )
    if ok:
      self.load_data(
          self.table_adm, "EXEC Get_DepositSum_ByRack @RackID = ?", [rack_id]
      )

  def query_minors(self):
    self.load_data(self.table_adm, "SELECT * FROM View_MinorReaders")

  def proc_mass_authors(self):
    if (
        QMessageBox.question(
            self,
            "Подтверждение",
            "Запустить процедуру массовой вставки трех авторов?",
        )
        == QMessageBox.StandardButton.Yes
    ):
      ok, msg = self.db.execute_query("EXEC Insert_ThreeAuthors")
      if ok:
        QMessageBox.information(self, "ОК", "Процедура выполнена успешно.")
        self.refresh()
      else:
        QMessageBox.critical(self, "Ошибка БД", msg)

  def proc_update_book_info(self):
    curr = self.table_adm.currentRow()
    if curr < 0:
      QMessageBox.warning(self, "Внимание", "Выберите строку в таблице!")
      return

    inv_num = self.table_adm.item(curr, 0).text()
    res = self.db.fetch_one(
        "SELECT bookID FROM Inventory_Numbers WHERE id = ?", (inv_num,)
    )
    if not res:
      return

    book_id = int(res[0])

    new_name, ok1 = QInputDialog.getText(
        self, "Шаг 1", f"Новое название для ID {book_id}:"
    )
    if not ok1 or not new_name.strip():
      return

    new_class_id, ok2 = QInputDialog.getInt(
        self, "Шаг 2", "ID новой дисциплины (Classifier):", 1, 1, 1000
    )
    if not ok2:
      return

    sql = "EXEC Proc_UpdateBookData @BookID = ?, @NewName = ?, @NewClassID = ?"
    ok_q, msg = self.db.execute_query(
        sql, [book_id, new_name.strip(), new_class_id]
    )

    if ok_q:
      self.refresh()
      QMessageBox.information(self, "ОК", "Данные книги обновлены!")
    else:
      QMessageBox.critical(
          self,
          "Ошибка БД",
          f"Убедитесь, что ID {new_class_id} существует в Classifier!\n{msg}",
      )

  # =========================
  # БЛОК АДМИНИСТРАТОРА БАЗ ДАННЫХ (DBA)
  # =========================

  def setup_dba_maintenance_tab(self):
    tab = QWidget()
    lay = QVBoxLayout(tab)
    lay.setContentsMargins(16, 16, 16, 16)
    lay.setSpacing(10)

    lay.addWidget(QLabel("<b>🛡 Протоколирование событий и Инциденты ИБ:</b>"))
    mon_lay = QHBoxLayout()

    btn_audit = QPushButton("📂 Читать системный аудит")
    btn_audit.clicked.connect(self.dba_view_server_audit)

    btn_sessions = QPushButton("🖥 Мониторинг сессий")
    btn_sessions.clicked.connect(
        lambda: self.load_data(
            self.table_dba,
            "SELECT session_id, login_name, status, cpu_time,"
            " last_request_end_time FROM sys.dm_exec_sessions WHERE"
            " database_id = DB_ID()",
        )
    )

    btn_threats = QPushButton("🚨 Поиск угроз (DELETE/DROP)")
    btn_threats.clicked.connect(self.dba_find_threats)

    mon_lay.addWidget(btn_audit)
    mon_lay.addWidget(btn_sessions)
    mon_lay.addWidget(btn_threats)
    lay.addLayout(mon_lay)

    lay.addWidget(QLabel("<b>⚙ Оптимизация и Жизненный цикл данных:</b>"))
    opt_lay = QHBoxLayout()

    btn_reindex = QPushButton("🚀 Оптимизация индексов")
    btn_reindex.clicked.connect(self.dba_optimize_db)

    btn_stats = QPushButton("📊 Статистика таблиц")
    btn_stats.clicked.connect(
        lambda: self.load_data(
            self.table_dba,
            "SELECT OBJECT_NAME(object_id) AS [Table], row_count FROM"
            " sys.dm_db_partition_stats WHERE index_id < 2",
        )
    )

    opt_lay.addWidget(btn_reindex)
    opt_lay.addWidget(btn_stats)
    lay.addLayout(opt_lay)

    lay.addWidget(self.table_dba)
    self.tabs.addTab(tab, "🛡  Панель DBA")

    lay.addWidget(QLabel("<b>📦 Экспорт технических отчетов:</b>"))
    dba_report_lay = QHBoxLayout()

    btn_export_xls = QPushButton("📗 Экспорт Excel")
    btn_export_xls.clicked.connect(
        lambda: self.export_report("excel", self.table_dba, default="Технический отчёт DBA")
    )

    btn_export_pdf = QPushButton("📕 Экспорт PDF")
    btn_export_pdf.clicked.connect(
        lambda: self.export_report("pdf", self.table_dba, default="Технический отчёт DBA")
    )

    dba_report_lay.addWidget(btn_export_xls)
    dba_report_lay.addWidget(btn_export_pdf)
    lay.addLayout(dba_report_lay)

    lay.addWidget(QLabel("<b>💾 Резервное копирование и Восстановление:</b>"))
    bak_lay = QHBoxLayout()

    btn_backup = QPushButton("📦 Создать Full-Backup")
    btn_backup.clicked.connect(self.dba_make_backup)

    btn_restore = QPushButton("🔄 Восстановить базу")
    btn_restore.clicked.connect(self.dba_call_restore_proc)

    bak_lay.addWidget(btn_backup)
    bak_lay.addWidget(btn_restore)
    lay.addLayout(bak_lay)

  def dba_view_server_audit(self):
    audit_path = AUDIT_PATH
    query = f"""
            SELECT TOP 200
                event_time AS [Время],
                action_id AS [Действие],
                session_server_principal_name AS [Кто],
                object_name AS [Объект],
                statement AS [Текст запроса]
            FROM sys.fn_get_audit_file('{audit_path}', DEFAULT, DEFAULT)
            ORDER BY event_time DESC
        """
    self.load_data(self.table_dba, query)

  def dba_find_threats(self):
    audit_path = AUDIT_PATH
    query = f"""
            SELECT event_time, session_server_principal_name, statement
            FROM sys.fn_get_audit_file('{audit_path}', DEFAULT, DEFAULT)
            WHERE statement LIKE '%DELETE%' OR statement LIKE '%DROP%'
            ORDER BY event_time DESC
        """
    self.load_data(self.table_dba, query)

  def dba_optimize_db(self):
    if (
        QMessageBox.question(
            self, "DBA", "Запустить оптимизацию индексов всех таблиц?"
        )
        == QMessageBox.StandardButton.Yes
    ):
      ok, msg = self.db.execute_query(
          "EXEC sp_MSforeachtable 'ALTER INDEX ALL ON ? REORGANIZE'"
      )
      if ok:
        QMessageBox.information(
            self, "ОК", "Индексы оптимизированы. Скорость запросов повышена."
        )
      else:
        QMessageBox.critical(self, "Ошибка БД", msg)

  def view_all_authors(self):
    query = (
        "SELECT authorID AS [ID], name AS [ФИО автора] FROM Authors_Name ORDER"
        " BY authorID DESC"
    )
    self.load_data(self.table_adm, query)
    QMessageBox.information(
        self, "Инфо", "Список авторов обновлен. Проверьте последние записи."
    )

  def _get_admin_conn_str(self):
    return (
        "DRIVER={ODBC Driver 17 for SQL Server};"
        f"SERVER={self.db.server};"
        f"DATABASE={self.db.database};"
        "Trusted_Connection=yes;"
        "Encrypt=yes;"
        "TrustServerCertificate=yes;"
    )

  def dba_make_backup(self):
    try:
      path = BACKUP_PATH
      with pyodbc.connect(
          self._get_admin_conn_str(), autocommit=True
      ) as temp_conn:
        cursor = temp_conn.cursor()
        sql = f"BACKUP DATABASE [{self.db.database}] TO DISK = ? WITH FORMAT"
        cursor.execute(sql, (path,))
        while cursor.nextset():
          pass

      self.log_action("DBA: резервная копия базы", path)
      QMessageBox.information(
          self, "ОК", f"Резервная копия успешно создана в:\n{path}"
      )
    except Exception as e:
      self.log_action("DBA: резервная копия базы", str(e)[:200], False)
      QMessageBox.critical(
          self, "Ошибка бэкапа", f"Не удалось создать копию:\n{e}"
      )

  def dba_call_restore_proc(self):
    if (
        QMessageBox.question(
            self, "Подтверждение", "Восстановить базу данных из резервной копии?"
        )
        == QMessageBox.StandardButton.Yes
    ):
      try:
        with pyodbc.connect(
            self._get_admin_conn_str(), autocommit=True
        ) as temp_conn:
          temp_conn.cursor().execute("EXEC sp_DBA_RestoreDatabase")
        self.log_action("DBA: восстановление базы", "sp_DBA_RestoreDatabase")
        QMessageBox.information(self, "ОК", "База данных восстановлена!")
        self.refresh()
      except Exception as e:
        self.log_action("DBA: восстановление базы", str(e)[:200], False)
        QMessageBox.critical(self, "Ошибка восстановления", str(e))

  # =========================
  # УПРАВЛЕНИЕ ЧИТАТЕЛЯМИ
  # =========================

  def setup_readers_management_tab(self):
    self.readers_tab = QWidget()
    lay = QVBoxLayout(self.readers_tab)
    lay.setContentsMargins(16, 16, 16, 16)
    lay.setSpacing(12)

    btns = QHBoxLayout()
    lbl = QLabel("👥 База читателей")
    lbl.setProperty("role", "title")

    btn_add = QPushButton("➕ Новый читатель")
    btn_add.clicked.connect(self.form_add_new_reader)

    btn_acc = QPushButton("🔑 Создать доступ")
    btn_acc.setToolTip(
        "Создать логин для выбранного читателя (временный пароль 123)"
    )
    btn_acc.setProperty("role", "secondary")
    btn_acc.clicked.connect(self.create_access_for_reader)

    btn_refresh = QPushButton("🔄 Обновить")
    btn_refresh.clicked.connect(self.refresh_readers_list)

    btns.addWidget(lbl)
    btns.addStretch()
    btns.addWidget(btn_add)
    btns.addWidget(btn_acc)
    btns.addWidget(btn_refresh)

    lay.addLayout(btns)
    lay.addWidget(self.table_readers)

    self.tabs.addTab(self.readers_tab, "👥  Читатели")
    self.refresh_readers_list()

  def refresh_readers_list(self):
    sql = """
            SELECT id       AS [ID],
                   name     AS [ФИО],
                   adress   AS [Адрес],
                   phone    AS [Телефон],
                   birthday AS [Дата рождения],
                   gender   AS [Пол]
            FROM Readers
        """
    self.load_data(self.table_readers, sql)

  def form_add_new_reader(self):
    try:
      next_id = self.db.get_next_id("Readers", "id")

      d = QDialog(self)
      d.setWindowTitle("Регистрация нового читателя")
      d.setMinimumWidth(420)
      f = QFormLayout(d)

      name_in = QLineEdit()
      login_in = QLineEdit()
      login_in.setPlaceholderText("латиница, цифры, _ . -")
      adress_in = QLineEdit()
      phone_in = QLineEdit()
      date_in = QDateEdit()
      date_in.setCalendarPopup(True)
      date_in.setDate(QDate.currentDate().addYears(-20))

      gender_in = QComboBox()
      gender_in.addItems(["M", "F"])

      f.addRow("ID читателя:", QLabel(str(next_id)))
      f.addRow("ФИО:", name_in)
      f.addRow("Логин для входа:", login_in)
      f.addRow("Адрес:", adress_in)
      f.addRow("Телефон:", phone_in)
      f.addRow("Дата рождения:", date_in)
      f.addRow("Пол (M/F):", gender_in)

      btn = QPushButton("💾 Сохранить")
      btn.clicked.connect(d.accept)
      f.addRow(btn)

      if d.exec():
        name = name_in.text().strip()
        adress = adress_in.text().strip()
        phone = phone_in.text().strip()
        login = login_in.text().strip()

        if not self.validate_text_required(name):
          raise Exception("Введите ФИО!")

        if not LOGIN_RE.match(login):
          raise Exception(LOGIN_HINT)

        if not self.validate_text_required(adress):
          raise Exception("Введите адрес!")

        if not self.validate_name(name):
          raise Exception("ФИО должно содержать только буквы!")

        if phone and not self.validate_phone(phone):
          raise Exception("Телефон должен содержать от 5 до 15 цифр!")

        sql = """
                    INSERT INTO Readers (id, name, adress, phone, birthday, gender, SystemLogin)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """
        params = [
            next_id,
            name,
            adress,
            phone,
            date_in.date().toString("yyyy-MM-dd"),
            gender_in.currentText(),
            login,
        ]

        # 1) логин + пользователь + роль Role_Reader с уникальным временным паролем
        ok, msg, temporary_password = self.create_db_account(login, "Role_Reader")
        if not ok:
          raise Exception(msg)

        # 2) строка читателя; при неудаче убираем созданный логин
        ok, msg = self.db.execute_query(sql, params)
        if ok:
          QMessageBox.information(
              self, "Читатель зарегистрирован",
              f"Читатель «{name}» добавлен.\n\n"
              f"Логин: {login}\nВременный пароль: {temporary_password}\n\n"
              "Передайте пароль пользователю безопасным способом. "
              "При первом входе потребуется его сменить.",
          )
          self.refresh_readers_list()
        else:
          self.db.execute_query(
              "EXEC dbo.sp_DropNewAccount @LoginName = ?", [login]
          )
          raise Exception(msg)

    except Exception as e:
      QMessageBox.critical(self, "Ошибка", str(e))

  # =========================
  # ЖУРНАЛ ДЕЙСТВИЙ И ЭКСПОРТ
  # =========================

  def closeEvent(self, event):
    if not getattr(self, "_close_logged", False):
      self._close_logged = True
      self.log_action("Выход из системы", "Главное окно закрыто")
    super().closeEvent(event)

  def log_action(self, action, details="", success=True):
    try:
      self.action_log.log(
          self.db.user_login, self.db.current_role, action, details, success
      )
    except Exception:
      pass

  def export_report(self, kind, table, title=None, default="Отчёт библиотеки"):
    title = title or self.table_titles.get(id(table)) or default
    role_h = ROLE_NAMES.get(self.db.current_role, str(self.db.current_role))
    meta = (
        f"Сформировал: {self.db.user_login} ({role_h}) · "
        f"{datetime.now():%d.%m.%Y %H:%M}"
    )
    safe = re.sub(r"[^\w\-]+", "_", title).strip("_") or "report"
    if kind == "excel":
      path = ReportExporter.to_excel(table, safe, title=title, meta=meta)
      label = "Excel"
    else:
      path = ReportExporter.to_pdf(table, safe, title=title, meta=meta)
      label = "PDF"
    if path:
      self.log_action(f"Экспорт в {label}", f"{title} → {os.path.basename(path)}")
      if hasattr(self, "table_log"):
        self.refresh_log()

  def setup_log_tab(self):
    own_only = self.db.current_role == "Role_Librarian"
    tab = QWidget()
    lay = QVBoxLayout(tab)
    lay.setContentsMargins(16, 16, 16, 16)
    lay.setSpacing(12)

    lbl = QLabel(
        "📜 Журнал моих действий" if own_only
        else "📜 Журнал действий пользователей"
    )
    lbl.setProperty("role", "title")
    lay.addWidget(lbl)
    self.log_title = lbl
    sub = QLabel(
        "Кто, что и когда делал в программе. Колонка «Когда» показывает, "
        "сегодня это было, вчера или раньше."
    )
    sub.setProperty("role", "muted")
    lay.addWidget(sub)
    self.log_sub = sub

    flt = QHBoxLayout()
    self.log_role = QComboBox()
    self.log_role.addItem("Все роли", None)
    for code, name in ROLE_NAMES.items():
      self.log_role.addItem(name, code)
    self.log_user = QComboBox()
    self.log_user.addItem("Все пользователи", None)
    self.log_period = PeriodPicker()
    self.log_search = QLineEdit()
    self.log_search.setClearButtonEnabled(True)
    self.log_search.setPlaceholderText("🔎  Поиск по действию, подробностям, логину…")
    self.log_search.setMinimumHeight(38)
    self.log_risk = QComboBox()
    for text, val in [
        ("⚠ Любой риск", 0), ("Средний и выше", 2),
        ("Высокий и выше", 3), ("Только критический", 4),
    ]:
      self.log_risk.addItem(text, val)
    self.log_risk.setToolTip(
        "Оценка риска: низкий, средний, высокий, критический. Критические "
        "события — например, подбор пароля или вход под уволенной учётной записью."
    )
    self.log_errors = QCheckBox("Только ошибки")
    self.log_fired = QCheckBox("Только уволенные")
    self.log_srv_cb = QCheckBox("🛡 Аудит сервера")
    self.log_srv_cb.setStyleSheet("font-weight: 700;")
    self.log_srv_cb.setToolTip(
        "Все действия на SQL Server — из программы, SSMS и любых других "
        "клиентов: кто вошёл, от чьего имени (EXECUTE AS), что и откуда"
    )
    self.log_outside = QCheckBox("Только вне программы")
    self.log_outside.setToolTip("Показать только действия не из этой программы (SSMS и др.)")
    self.log_outside.setVisible(False)
    self.btn_sync = QPushButton("🔄 Обновить аудит")
    self.btn_sync.setProperty("role", "secondary")
    self.btn_sync.setToolTip("Подтянуть новые события из аудита SQL Server")
    self.btn_sync.setVisible(False)
    self.btn_sync.clicked.connect(self._sync_and_refresh_audit)
    self.log_db_cb = QCheckBox("🗄 Логи БД")
    self.log_db_cb.setStyleSheet("font-weight: 700;")
    self.log_db_cb.setToolTip(
        "Показать журнал запросов к базе данных: от какого пользователя, "
        "что и когда выполнялось"
    )

    btn_x = QPushButton("📗 Excel")
    btn_x.setProperty("role", "secondary")
    btn_x.clicked.connect(
        lambda: self.export_report("excel", self.table_log, self._log_export_title())
    )
    btn_p = QPushButton("📕 PDF")
    btn_p.setProperty("role", "secondary")
    btn_p.clicked.connect(
        lambda: self.export_report("pdf", self.table_log, self._log_export_title())
    )

    # строка 1: поиск, режим журнала, экспорт
    top = QHBoxLayout()
    top.setSpacing(10)
    top.addWidget(self.log_search, stretch=1)
    if not own_only:               # у библиотекаря только журнал своих действий
      top.addWidget(self.log_db_cb)
      top.addWidget(self.log_srv_cb)
    top.addWidget(btn_x)
    top.addWidget(btn_p)
    lay.addLayout(top)

    # строка 2: фильтры
    flt.setSpacing(10)
    if not own_only:
      self.log_role.setMinimumWidth(160)
      self.log_user.setMinimumWidth(200)
      flt.addWidget(self.log_role)
      flt.addWidget(self.log_user)
    self.log_risk.setMinimumWidth(190)
    flt.addWidget(self.log_period)
    flt.addWidget(self.log_risk)
    flt.addSpacing(8)
    flt.addWidget(self.log_errors)
    if not own_only:
      flt.addWidget(self.log_fired)
    flt.addWidget(self.log_outside)
    flt.addStretch()
    flt.addWidget(self.btn_sync)
    lay.addLayout(flt)

    self.log_summary = QLabel("")
    self.log_summary.setProperty("role", "muted")
    lay.addWidget(self.log_summary)
    lay.addWidget(self.table_log)

    self.log_role.currentIndexChanged.connect(self.refresh_log)
    self.log_user.currentIndexChanged.connect(self.refresh_log)
    self.log_period.currentIndexChanged.connect(self.refresh_log)
    self.log_risk.currentIndexChanged.connect(self.refresh_log)
    self.log_errors.stateChanged.connect(self.refresh_log)
    self.log_fired.stateChanged.connect(self.refresh_log)
    self.log_db_cb.stateChanged.connect(self._on_log_mode_changed)
    self.log_srv_cb.stateChanged.connect(self._on_log_mode_changed)
    self.log_outside.stateChanged.connect(self.refresh_log)
    self.log_search.textChanged.connect(self.refresh_log)

    self.tabs.addTab(tab, "📜  Журнал")

  @staticmethod
  def _day_label(ts, today):
    d = datetime.strptime(ts[:10], "%Y-%m-%d").date()
    n = (today - d).days
    if n <= 0:
      return "Сегодня", 0
    if n == 1:
      return "Вчера", 1
    return f"{n} дн. назад", 2

  def refresh_log(self):
    # вкладка журнала есть не у всех ролей (у читателя её нет)
    if not hasattr(self, "table_log") or not hasattr(self, "log_user"):
      return
    own_only = self.db.current_role == "Role_Librarian"

    self._load_fired()

    # список пользователей обновляем без лишних сигналов
    current = self.log_user.currentData()
    self.log_user.blockSignals(True)
    self.log_user.clear()
    self.log_user.addItem("Все пользователи", None)
    logged = self.action_log.users()
    for u in sorted(set(logged) | set(self.fired_logins), key=str.lower):
      label = u
      if u in self.fired_logins:
        label = f"{u}  ⛔ уволен {self._fmt_date(self.fired_logins[u])}"
      self.log_user.addItem(label, u)
    idx = self.log_user.findData(current) if current else 0
    self.log_user.setCurrentIndex(idx if idx >= 0 else 0)
    self.log_user.blockSignals(False)

    if own_only:                    # технические журналы — не для библиотекаря
      for cb in (self.log_db_cb, self.log_srv_cb):
        cb.blockSignals(True)
        cb.setChecked(False)
        cb.blockSignals(False)
    if self.log_srv_cb.isChecked():
      self._refresh_audit_log()
      return
    if self.log_db_cb.isChecked():
      self._refresh_db_log()
      return

    role = self.log_role.currentData()
    user = self.log_user.currentData()
    if own_only:
      role, user = None, self.db.user_login

    today = date.today()
    d_from, d_to = self._log_date_range(today)

    rows = self.action_log.fetch(
        role=role, login=user, date_from=d_from, date_to=d_to,
        text=self.log_search.text().strip() or None,
        only_errors=self.log_errors.isChecked(),
        min_risk=self.log_risk.currentData() or 0,
    )
    if self.log_fired.isChecked() and not own_only:
      rows = [x for x in rows if x[1] in self.fired_logins]

    headers = ["Дата", "Время", "Когда", "Пользователь", "Роль",
               "Действие", "Результат", "Риск", "Пояснение риска", "Подробности"]
    t = self.table_log
    t.setColumnCount(len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.setRowCount(len(rows))
    colors = {0: "#2ecc71", 1: "#f5a524", 2: "#8d94b8"}
    ro = ~Qt.ItemFlag.ItemIsEditable
    for r, (ts, login, rl, action, details, ok, risk, rnote) in enumerate(rows):
      when, level = self._day_label(ts, today)
      vals = [
          f"{ts[8:10]}.{ts[5:7]}.{ts[0:4]}", ts[11:16], when,
          login + ("  ⛔ уволен" if login in self.fired_logins else ""),
          ROLE_NAMES.get(rl, rl), action,
          "✔ Успешно" if ok else "✖ Ошибка",
          RISK_NAMES.get(risk, "—") if risk else "—", rnote or "",
          humanize_details(details),
      ]
      for c, v in enumerate(vals):
        it = QTableWidgetItem(v)
        it.setFlags(it.flags() & ro)
        if c == 2:
          it.setForeground(QBrush(QColor(colors[level])))
        elif c == 6:
          it.setForeground(QBrush(QColor("#2ecc71" if ok else "#ff5c7a")))
        elif c == 7:
          it.setForeground(QBrush(QColor(RISK_COLORS.get(risk, "#8d94b8"))))
          if risk >= 3:
            font = it.font()
            font.setBold(True)
            it.setFont(font)
        elif c == 8 and rnote:
          it.setToolTip(rnote)
        t.setItem(r, c, it)
    t.resizeColumnsToContents()
    if t.columnWidth(8) > 360:
      t.setColumnWidth(8, 360)

    per_role = Counter(ROLE_NAMES.get(x[2], x[2]) for x in rows)
    parts = " · ".join(f"{k}: {v}" for k, v in per_role.items())
    self.log_summary.setText(
        f"Записей: {len(rows)}"
        + self._risk_summary([x[6] for x in rows])
        + (f"   |   по ролям — {parts}" if parts else "")
    )

  # =========================
  # ПЕРСОНАЛ: СТАТУС И УВОЛЕННЫЕ
  # =========================

  @staticmethod
  def _fmt_date(v):
    try:
      return f"{v:%d.%m.%Y}"
    except Exception:
      return str(v)[:10] if v else ""

  def _load_fired(self):
    """Логины уволенных сотрудников: их история в журнале остаётся доступной."""
    if time.time() - self._fired_loaded_at < 30:
      return
    self._fired_loaded_at = time.time()
    self.fired_logins = dict(self.action_log.fired())
    try:
      cols, rows = self.db.get_data(
          "SELECT SystemLogin, FiredAt FROM Librarian WHERE IsActive = 0"
      )
      for r in rows:
        self.fired_logins[str(r[0])] = r[1]
    except Exception:
      pass

  def refresh_staff(self):
    sql = (
        "SELECT id AS [ID], name AS [ФИО], SystemLogin AS [Логин], "
        "CASE WHEN IsActive = 1 THEN N'Работает' ELSE N'Уволен' END AS [Статус], "
        "FiredAt AS [Дата увольнения] FROM Librarian ORDER BY IsActive DESC, id"
    )
    self.load_data(self.table_staff, sql)
    t = self.table_staff
    if t.columnCount() > 3:
      gray = QBrush(QColor("#8d94b8"))
      for r in range(t.rowCount()):
        it = t.item(r, 3)
        if it and it.text() == "Уволен":
          for c in range(t.columnCount()):
            cell = t.item(r, c)
            if cell:
              cell.setForeground(gray)

  # =========================
  # УЧЁТНЫЕ ЗАПИСИ И ПАРОЛИ
  # =========================

  @staticmethod
  def _generate_temporary_password(length=20):
    """Генерирует индивидуальный временный пароль для новой учётной записи."""
    alphabet = string.ascii_letters + string.digits + "!@#$%*-_"
    while True:
      password = "".join(secrets.choice(alphabet) for _ in range(length))
      if (
          any(c.islower() for c in password)
          and any(c.isupper() for c in password)
          and any(c.isdigit() for c in password)
          and any(c in "!@#$%*-_" for c in password)
      ):
        return password

  def create_db_account(self, login, role):
    """Создаёт учётную запись с индивидуальным временным паролем.
    Возвращает (успех, сообщение, временный пароль)."""
    temporary_password = self._generate_temporary_password()
    ok, message = exec_autocommit(
        self.db,
        "EXEC dbo.sp_CreateUserAccount @LoginName = ?, @RoleName = ?, @TemporaryPassword = ?",
        [login, role, temporary_password],
    )
    return ok, message, temporary_password if ok else None

  def change_password(self):
    ChangePasswordDialog(self.db, forced=False, parent=self).exec()

  # =========================
  # ЛОГИ БАЗЫ ДАННЫХ
  # =========================

  def _log_export_title(self):
    if getattr(self, "log_srv_cb", None) is not None and self.log_srv_cb.isChecked():
      return "Аудит сервера SQL Server"
    if getattr(self, "log_db_cb", None) is not None and self.log_db_cb.isChecked():
      return "Журнал запросов к БД"
    return "Журнал действий пользователей"

  def _on_log_mode_changed(self, *args):
    """Режимы журнала: действия в программе · 🗄 запросы к БД · 🛡 аудит сервера."""
    sender = self.sender()
    if sender is self.log_srv_cb and self.log_srv_cb.isChecked():
      self.log_db_cb.blockSignals(True)
      self.log_db_cb.setChecked(False)
      self.log_db_cb.blockSignals(False)
    elif sender is self.log_db_cb and self.log_db_cb.isChecked():
      self.log_srv_cb.blockSignals(True)
      self.log_srv_cb.setChecked(False)
      self.log_srv_cb.blockSignals(False)
    srv_mode = self.log_srv_cb.isChecked()
    db_mode = self.log_db_cb.isChecked()
    own_only = self.db.current_role == "Role_Librarian"
    if srv_mode:
      self.log_title.setText("🛡 Аудит сервера SQL Server")
      self.log_sub.setText(
          "Все действия на сервере — из программы, SSMS и других клиентов. "
          "«Кто вошёл» — настоящий логин, «От чьего имени» — под кем выполнен "
          "запрос (ему соответствует EXECUTE AS)."
      )
      self.log_search.setPlaceholderText(
          "🔎  Поиск по логину, компьютеру, действию, объекту, запросу…"
      )
    elif db_mode:
      self.log_title.setText(
          "🗄 Логи моих запросов к БД" if own_only else "🗄 Логи базы данных"
      )
      self.log_sub.setText(
          "Какие запросы выполнялись в базе данных: от какого пользователя, "
          "что именно, когда и с каким результатом. Пароли в параметрах "
          "скрываются."
      )
      self.log_search.setPlaceholderText(
          "🔎  Поиск по запросу, таблице, описанию, пользователю…"
      )
    else:
      self.log_title.setText(
          "📜 Журнал моих действий" if own_only
          else "📜 Журнал действий пользователей"
      )
      self.log_sub.setText(
          "Кто, что и когда делал в программе. Колонка «Когда» показывает, "
          "сегодня это было, вчера или раньше."
      )
      self.log_search.setPlaceholderText(
          "🔎  Поиск по действию, подробностям, логину…"
      )
    self.log_outside.setVisible(srv_mode)
    self.btn_sync.setVisible(srv_mode)
    self.log_role.setEnabled(not srv_mode)
    if not own_only:
      self.log_fired.setVisible(not (db_mode or srv_mode))
    if srv_mode:
      self.sync_server_audit(show_errors=True)
    self.refresh_log()

  def _sync_and_refresh_audit(self):
    self.sync_server_audit(show_errors=True)
    self.refresh_log()

  def sync_server_audit(self, show_errors=False):
    """Подтягивает новые события SQL Server Audit в локальный журнал.
    Читает файлы аудита под Windows-входом (нужны права администратора сервера).
    Возвращает (новых_записей, текст_ошибки_или_None)."""
    last = self.action_log.audit_last_ts()
    since = last or (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
    path = SERVER_AUDIT_PATH.replace("'", "''")
    local = "DATEADD(SECOND, DATEDIFF(SECOND, GETUTCDATE(), GETDATE()), f.event_time)"
    core = (
        "f.sequence_number, f.action_id, f.succeeded, f.session_id, "
        "f.session_server_principal_name, f.server_principal_name, "
        "f.database_principal_name, "
        "COALESCE(NULLIF(f.target_database_principal_name, N''), "
        "NULLIF(f.target_server_principal_name, N'')) AS target, "
        "f.schema_name, f.object_name, f.statement, f.additional_information"
    )
    variants = [
        core + ", f.application_name, f.host_name, f.client_ip, "
        "CASE WHEN f.affected_rows > 0 THEN f.affected_rows ELSE f.response_rows END",
        core + ", f.application_name, f.host_name, f.client_ip, NULL",
        core + ", NULL, NULL, NULL, NULL",
    ]
    total, error = 0, None
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
      with pyodbc.connect(self._get_admin_conn_str(), autocommit=True) as conn:
        for cols in variants:
          sql = (
              f"SELECT TOP (50000) {local} AS local_time, a.name AS action_name, {cols} "
              f"FROM sys.fn_get_audit_file(N'{path}', DEFAULT, DEFAULT) f "
              "LEFT JOIN sys.dm_audit_class_type_map m ON m.class_type = f.class_type "
              "LEFT JOIN sys.dm_audit_actions a ON a.action_id = f.action_id "
              "AND a.class_desc = m.securable_class_desc "
              f"WHERE {local} >= CONVERT(datetime2(0), ?, 120) "
              "ORDER BY f.event_time, f.sequence_number"
          )
          try:
            cur = conn.cursor()
            cur.execute(sql, since)
            rows = cur.fetchall()
          except pyodbc.Error as e:
            if "Invalid column name" in str(e) or "Недопустимое имя столбца" in str(e):
              continue          # старая версия SQL Server: пробуем набор поменьше
            raise
          events = []
          for r in rows:
            obj = ".".join(x for x in (r[10], r[11]) if x)
            n_rows = r[17]
            events.append({
                "ts": r[0].strftime("%Y-%m-%d %H:%M:%S"), "action_name": r[1],
                "seq": r[2], "action_id": (r[3] or "").strip(),
                "succeeded": bool(r[4]), "session_id": r[5],
                "login": r[6] or r[7], "eff_server": r[7], "db_user": r[8],
                "target": r[9], "object": obj, "statement": r[12], "info": r[13],
                "app": r[14], "host": r[15], "ip": r[16],
                "rows": n_rows if isinstance(n_rows, int) and n_rows >= 0 else None,
            })
          total = self.action_log.import_audit(events)
          break
    except Exception as e:
      error = str(e)
    finally:
      QApplication.restoreOverrideCursor()
    if error and show_errors:
      low = error.lower()
      if "fn_get_audit_file" in low or "cannot bulk load" in low or "file" in low:
        hint = ("Не удалось прочитать файлы аудита. Выполните sql/03_server_audit.sql "
                f"и проверьте папку:\n{SERVER_AUDIT_PATH}")
      elif "permission" in low or "denied" in low or "прав" in low:
        hint = ("Нужны права администратора сервера: запустите программу под "
                "Windows-учётной записью администратора SQL Server.")
      else:
        hint = "Проверьте подключение к SQL Server."
      QMessageBox.warning(self, "Аудит сервера", f"{hint}\n\n{error[:300]}")
    return total, error

  def _refresh_audit_log(self):
    today = date.today()
    d_from, d_to = self._log_date_range(today)
    rows = self.action_log.fetch_audit(
        login=self.log_user.currentData(), date_from=d_from, date_to=d_to,
        text=self.log_search.text().strip() or None,
        only_errors=self.log_errors.isChecked(),
        only_outside=self.log_outside.isChecked(),
        min_risk=self.log_risk.currentData() or 0,
    )
    headers = ["Дата", "Время", "Когда", "Кто вошёл", "От чьего имени", "Источник",
               "Компьютер", "Действие", "Объект", "Объём данных", "Результат",
               "Риск", "Пояснение риска", "SQL-запрос"]
    t = self.table_log
    t.setColumnCount(len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.setRowCount(len(rows))
    when_colors = {0: "#2ecc71", 1: "#f5a524", 2: "#8d94b8"}
    ro = ~Qt.ItemFlag.ItemIsEditable
    rows_ops = (("SELECT", "SELECT"), ("INSERT", "INSERT"), ("UPDATE", "UPDATE"),
                ("DELETE", "DELETE"), ("EXECUTE", "EXEC"))
    for r, (ts, login, db_user, eff, imp, src, host, ip, name, obj, ok, risk,
            rnote, stmt, nrows, app, target) in enumerate(rows):
      when, level = self._day_label(ts, today)
      who = db_user or eff or login
      acting = f"⇄ {who}  (EXECUTE AS)" if imp else who
      action = audit_action_ru(name)
      if "IMPERSONAT" in str(name).upper() and target:
        action += f" → {target}"
      op = next((o for k, o in rows_ops if k in str(name).upper()), None)
      volume = rows_text(op, nrows, True, stmt) if op else ""
      vals = [
          f"{ts[8:10]}.{ts[5:7]}.{ts[0:4]}", ts[11:19], when, login, acting, src,
          f"{host} ({ip})" if host and ip else (host or ip or ""), action,
          obj or "", volume, "✔ Успешно" if ok else "✖ Отказано",
          RISK_NAMES.get(risk, "—") if risk else "—", rnote or "",
          (stmt[:500] + "…") if stmt and len(stmt) > 500 else (stmt or ""),
      ]
      for c, v in enumerate(vals):
        it = QTableWidgetItem(v)
        it.setFlags(it.flags() & ro)
        if c == 2:
          it.setForeground(QBrush(QColor(when_colors[level])))
        elif c == 4 and imp:
          it.setForeground(QBrush(QColor("#ff7a45")))
          font = it.font()
          font.setBold(True)
          it.setFont(font)
        elif c == 5:
          color = "#2ecc71" if src == "Программа" else (
              "#ff7a45" if src == "SSMS" else "#f5a524")
          it.setForeground(QBrush(QColor(color)))
        elif c == 10:
          it.setForeground(QBrush(QColor("#2ecc71" if ok else "#ff5c7a")))
        elif c == 11:
          it.setForeground(QBrush(QColor(RISK_COLORS.get(risk, "#8d94b8"))))
          if risk >= 3:
            font = it.font()
            font.setBold(True)
            it.setFont(font)
        elif c in (12, 13) and v:
          it.setToolTip(rnote if c == 12 else (stmt or v))   # в подсказке — полный текст
        t.setItem(r, c, it)
    t.resizeColumnsToContents()
    for c, limit in ((4, 240), (7, 260), (8, 200), (12, 360), (13, 460)):
      if t.columnWidth(c) > limit:
        t.setColumnWidth(c, limit)

    outside = sum(1 for x in rows if x[5] != "Программа")
    impersonated = sum(1 for x in rows if x[4])
    failed = sum(1 for x in rows if not x[10])
    if not rows:
      self.log_summary.setText(
          "Событий нет. Выполните sql/03_server_audit.sql и нажмите «🔄 Обновить аудит»."
      )
      return
    self.log_summary.setText(
        f"Событий: {len(rows)}"
        + f"   |   вне программы: {outside}"
        + (f"   |   под чужим именем (EXECUTE AS): {impersonated}" if impersonated else "")
        + (f"   |   отказов: {failed}" if failed else "")
        + self._risk_summary([x[11] for x in rows])
    )

  def _log_date_range(self, today):
    """(с, по) для выборки журнала: период или конкретный день."""
    return self.log_period.date_range(today)

  @staticmethod
  def _risk_summary(levels):
    """Фрагмент строки-сводки: сколько событий каждого уровня риска."""
    cnt = Counter(levels)
    parts = [f"{RISK_NAMES[l].lower()}: {cnt[l]}" for l in (4, 3, 2, 1) if cnt.get(l)]
    if not parts:
      return ""
    alarm = "🚨 " if cnt.get(4) else ("⚠ " if cnt.get(3) else "")
    return f"   |   {alarm}риски — " + " · ".join(parts)

  def _refresh_db_log(self):
    own_only = self.db.current_role == "Role_Librarian"
    role = self.log_role.currentData()
    user = self.log_user.currentData()
    if own_only:
      role, user = None, self.db.user_login

    today = date.today()
    d_from, d_to = self._log_date_range(today)

    rows = self.action_log.fetch_db(
        role=role, login=user, date_from=d_from, date_to=d_to,
        text=self.log_search.text().strip() or None,
        only_errors=self.log_errors.isChecked(),
        min_risk=self.log_risk.currentData() or 0,
    )

    headers = ["Дата", "Время", "Когда", "Пользователь БД", "Роль", "Операция",
               "Объект", "Что делалось", "Объём данных", "Результат", "Риск",
               "Пояснение риска", "SQL-запрос", "Параметры"]
    t = self.table_log
    t.setColumnCount(len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.setRowCount(len(rows))
    when_colors = {0: "#2ecc71", 1: "#f5a524", 2: "#8d94b8"}
    op_colors = {
        "SELECT": "#8d94b8", "INSERT": "#2ecc71", "UPDATE": "#f5a524",
        "DELETE": "#ff5c7a", "EXEC": "#7c6cff",
    }
    ro = ~Qt.ItemFlag.ItemIsEditable
    for r, (ts, login, rl, op, obj, desc, stmt, params, nrows, ok, err, ms,
            risk, rnote) in enumerate(rows):
      when, level = self._day_label(ts, today)
      result = "✔ Успешно" if ok else ("✖ Ошибка: " + (err or "")[:120])
      vals = [
          f"{ts[8:10]}.{ts[5:7]}.{ts[0:4]}", ts[11:19], when, login,
          ROLE_NAMES.get(rl, rl), op, obj or "", desc or "",
          rows_text(op, nrows, ok, stmt), result,
          RISK_NAMES.get(risk, "—") if risk else "—", rnote or "",
          stmt or "", params or "",
      ]
      for c, v in enumerate(vals):
        it = QTableWidgetItem(v)
        it.setFlags(it.flags() & ro)
        if c == 2:
          it.setForeground(QBrush(QColor(when_colors[level])))
        elif c == 5 and op in op_colors:
          it.setForeground(QBrush(QColor(op_colors[op])))
        elif c == 9:
          it.setForeground(QBrush(QColor("#2ecc71" if ok else "#ff5c7a")))
        elif c == 10:
          it.setForeground(QBrush(QColor(RISK_COLORS.get(risk, "#8d94b8"))))
          if risk >= 3:
            font = it.font()
            font.setBold(True)
            it.setFont(font)
        elif c in (11, 12, 13) and v:
          it.setToolTip(v)
        t.setItem(r, c, it)
    t.resizeColumnsToContents()
    for c, limit in ((7, 320), (9, 320), (11, 320), (12, 460), (13, 280)):
      if t.columnWidth(c) > limit:
        t.setColumnWidth(c, limit)

    per_op = Counter(x[3] for x in rows)
    errors = sum(1 for x in rows if not x[9])
    parts = " · ".join(f"{k}: {v}" for k, v in per_op.most_common())
    self.log_summary.setText(
        f"Запросов: {len(rows)}"
        + self._risk_summary([x[12] for x in rows])
        + (f"   |   ошибок: {errors}" if errors else "")
        + (f"   |   по операциям — {parts}" if parts else "")
    )

  def _access_created_message(self, who, login, temporary_password):
    QMessageBox.information(
        self, "Доступ создан",
        f"Для «{who}» создан доступ в систему.\n\n"
        f"Логин: {login}\nВременный пароль: {temporary_password}\n\n"
        "Передайте пароль пользователю безопасным способом. "
        "При первом входе потребуется его сменить. Пароль показывается один раз.",
    )

  def create_access_for_librarian(self):
    """Создаёт логин + пользователя + роль для УЖЕ существующего сотрудника."""
    curr = self.table_staff.currentRow()
    if curr < 0:
      QMessageBox.warning(self, "Внимание", "Выберите сотрудника в таблице!")
      return
    name = self.table_staff.item(curr, 1).text()
    login = self.table_staff.item(curr, 2).text().strip()
    status = (
        self.table_staff.item(curr, 3).text()
        if self.table_staff.columnCount() > 3 else ""
    )
    if status == "Уволен":
      QMessageBox.information(self, "Инфо", "Этот сотрудник уволен.")
      return
    if not LOGIN_RE.match(login):
      QMessageBox.warning(
          self, "Некорректный логин",
          f"У сотрудника логин «{login}». {LOGIN_HINT}\n"
          "Уволите его и наймите заново с правильным логином.",
      )
      return
    if (
        QMessageBox.question(
            self, "Создать доступ",
            f"Создать доступ в систему для «{name}»?\n\n"
            f"Логин: {login}\nБудет сгенерирован индивидуальный временный пароль.",
        )
        != QMessageBox.StandardButton.Yes
    ):
      return
    ok, msg, temporary_password = self.create_db_account(login, "Role_Librarian")
    if ok:
      self._access_created_message(name, login, temporary_password)
    else:
      QMessageBox.critical(self, "Ошибка БД", msg)

  def create_access_for_reader(self):
    """Создаёт логин для уже зарегистрированного читателя и привязывает его."""
    curr = self.table_readers.currentRow()
    if curr < 0:
      QMessageBox.warning(self, "Внимание", "Выберите читателя в таблице!")
      return
    rid = self.table_readers.item(curr, 0).text()
    name = self.table_readers.item(curr, 1).text()
    login, ok = QInputDialog.getText(
        self, "Доступ читателя",
        f"Логин для входа читателя «{name}»\n(латиница, цифры, _ . -):",
    )
    if not ok or not login.strip():
      return
    login = login.strip()
    if not LOGIN_RE.match(login):
      QMessageBox.warning(self, "Ошибка", LOGIN_HINT)
      return
    ok, msg, temporary_password = self.create_db_account(login, "Role_Reader")
    if not ok:
      QMessageBox.critical(self, "Ошибка БД", msg)
      return
    ok2, msg2 = self.db.execute_query(
        "UPDATE Readers SET SystemLogin = ? WHERE id = ?", [login, rid]
    )
    if not ok2:
      self.db.execute_query(
          "EXEC dbo.sp_DropNewAccount @LoginName = ?", [login]
      )
      QMessageBox.critical(self, "Ошибка БД", msg2)
      return
    self._access_created_message(name, login, temporary_password)