# doc_mgmt_full.py
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from datetime import datetime
import pymysql
import pymysql.cursors
import hashlib
import secrets
import os
import random
from PIL import Image, ImageTk
import shutil

# ========== CONFIG DB ==========
DB_CONFIG = {
    'host': 'localhost',
    'user': 'root',
    'password': 'root',
    'port': 3306,
    'db': 'doc_mgmt',
    'charset': 'utf8mb4',
    'cursorclass': pymysql.cursors.DictCursor
}

UPLOAD_DIR = "uploads"
CAPTCHA_DIR = "captcha_parts"
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(CAPTCHA_DIR, exist_ok=True)

def get_conn(use_db=True):
    cfg = DB_CONFIG.copy()
    if not use_db:
        cfg.pop('db', None)
    return pymysql.connect(**cfg)

# ========== DB INIT ==========
def init_db():
    conn = get_conn(use_db=False)
    try:
        with conn.cursor() as cur:
            cur.execute("CREATE DATABASE IF NOT EXISTS doc_mgmt CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
        conn.commit()
    finally:
        conn.close()

    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INT PRIMARY KEY AUTO_INCREMENT,
                login VARCHAR(100) UNIQUE NOT NULL,
                password_hash VARBINARY(255) NOT NULL,
                salt VARBINARY(50) NOT NULL,
                role ENUM('Администратор','Пользователь') NOT NULL,
                failed_attempts INT DEFAULT 0,
                locked BOOLEAN DEFAULT 0
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """)
            cur.execute("""
            CREATE TABLE IF NOT EXISTS request_types (
                id INT PRIMARY KEY AUTO_INCREMENT,
                name VARCHAR(50) UNIQUE NOT NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """)
            cur.execute("""
            CREATE TABLE IF NOT EXISTS requests (
                id INT PRIMARY KEY AUTO_INCREMENT,
                user_id INT NOT NULL,
                type_id INT NOT NULL,
                description TEXT NOT NULL,
                status ENUM('На рассмотрении','В процессе','Требуются дополнительные сведения','Выполнено') DEFAULT 'На рассмотрении',
                answer TEXT,
                created_at DATETIME,
                updated_at DATETIME,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (type_id) REFERENCES request_types(id) ON DELETE RESTRICT
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """)
            cur.execute("""
            CREATE TABLE IF NOT EXISTS admin_logs (
                id INT PRIMARY KEY AUTO_INCREMENT,
                admin_id INT,
                request_id INT,
                action VARCHAR(255),
                timestamp DATETIME,
                FOREIGN KEY (admin_id) REFERENCES users(id) ON DELETE SET NULL,
                FOREIGN KEY (request_id) REFERENCES requests(id) ON DELETE CASCADE
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """)
            cur.execute("""
            CREATE TABLE IF NOT EXISTS comments (
                id INT PRIMARY KEY AUTO_INCREMENT,
                request_id INT,
                user_id INT,
                comment TEXT,
                created_at DATETIME,
                FOREIGN KEY (request_id) REFERENCES requests(id) ON DELETE CASCADE,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """)
            # default request types
            types = ['Подключение интернета','Поломка','Технический вопрос','Другое']
            for t in types:
                try:
                    cur.execute("INSERT IGNORE INTO request_types (name) VALUES (%s)", (t,))
                except Exception:
                    pass
        conn.commit()
    finally:
        conn.close()

# ========== PASSWORD HASH ==========
def hash_password(password: str, salt: bytes):
    return hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, 100000)

# ========== CREATE DEFAULT ADMIN ==========
def create_admin():
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM users WHERE login='admin'")
            if not cur.fetchone():
                salt = secrets.token_bytes(16)
                pwd = hash_password("admin123", salt)
                cur.execute("INSERT INTO users (login, password_hash, salt, role) VALUES (%s,%s,%s,%s)",
                            ("admin", pwd, salt, "Администратор"))
                conn.commit()
    finally:
        conn.close()

# ========== CAPTCHA ==========
class PuzzleCaptcha(tk.Toplevel):
    def __init__(self, master):
        super().__init__(master)
        self.title("Капча")
        self.transient(master)
        self.grab_set()
        self.success = False
        # center on screen
        self.update_idletasks()
        w = 400; h = 500

        x = (self.winfo_screenwidth() - w) // 2
        y = (self.winfo_screenheight() - h) // 2
        self.geometry(f"{w}x{h}+{x}+{y}")
        self.resizable(False, False)

        self.parts_dir = CAPTCHA_DIR
        self.correct = ["1.png","2.png","3.png","4.png"]
        self.use_image = True
        for fn in self.correct:
            if not os.path.exists(os.path.join(self.parts_dir, fn)):
                self.use_image = False
                break

        if self.use_image:
            self._build_image_puzzle()
        else:
            self._build_text_captcha()

    def _build_image_puzzle(self):
        self.configure(bg="#1e1e2f")
        self.current = self.correct[:]
        random.shuffle(self.current)
        self.images=[]
        self.buttons=[]
        self.selected=None
        tk.Label(self, text="Соберите изображение (переставьте части)", bg="#1e1e2f", fg="white",
                 font=("Segoe UI",10,"bold")).pack(pady=6)
        frame=tk.Frame(self,bg="#1e1e2f"); frame.pack(padx=8,pady=6)
        for i,name in enumerate(self.current):
            path=os.path.join(self.parts_dir,name)
            img=Image.open(path).resize((140,140))
            photo=ImageTk.PhotoImage(img)
            self.images.append(photo)
            btn=tk.Button(frame,image=photo,bd=2,relief="raised",command=lambda i=i: self.swap(i))
            btn.grid(row=i//2,column=i%2,padx=6,pady=6)
            self.buttons.append(btn)
        tk.Button(self,text="ПРОВЕРИТЬ",font=("Segoe UI",10,"bold"),
                  bg="#4CAF50",fg="white",width=18,command=self.check).pack(pady=6)

    def swap(self,i):
        if self.selected is None:
            self.selected=i
            self.buttons[i].config(relief="sunken")
        else:
            a,b=self.selected,i
            self.current[a],self.current[b]=self.current[b],self.current[a]
            for idx in (a,b):
                img=Image.open(os.path.join(self.parts_dir,self.current[idx])).resize((140,140))
                self.images[idx]=ImageTk.PhotoImage(img)
                self.buttons[idx].config(image=self.images[idx],relief="raised")
            self.selected=None

    def check(self):
        self.success = (self.current == self.correct)
        if not self.success:
            messagebox.showerror("Капча","Капча не пройдена")
        self.destroy()

    def _build_text_captcha(self):
        self.configure(bg="#222")
        a = random.randint(10,99)
        b = random.randint(1,9)
        self.answer = str(a + b)
        tk.Label(self, text=f"Капча: {a} + {b} = ?", bg="#222", fg="white", font=("Segoe UI",12)).pack(pady=10, padx=10)
        self.entry = tk.Entry(self, font=("Segoe UI",12))
        self.entry.pack(pady=6, padx=10)
        tk.Button(self, text="Проверить", command=self._check_text).pack(pady=8)

    def _check_text(self):
        if self.entry.get().strip() == self.answer:
            self.success = True
            self.destroy()
        else:
            messagebox.showerror("Капча","Неверно")
            self.success = False
            self.destroy()

# ========== MAIN APP ==========
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Система приёма заявок")
        # try to maximize window for different OS
        try:
            self.state('zoomed')  # Windows
        except Exception:
            self.attributes("-fullscreen", True)
        self.configure(bg="#121212")
        self.user = None
        self.build_login_screen()

    # helper
    def clear(self):
        for w in self.winfo_children():
            w.destroy()

    # ---------- LOGIN SCREEN ----------
    def build_login_screen(self):
        self.clear()
        frm = tk.Frame(self, bg="#1c1c1c", padx=20, pady=20)
        frm.place(relx=0.5, rely=0.5, anchor="center")

        tk.Label(frm, text="СИСТЕМА ПРИЁМА ЗАЯВОК", fg="#00e5ff", bg="#1c1c1c",
                 font=("Segoe UI",20,"bold")).pack(pady=10)

        tk.Label(frm, text="Логин:", fg="white", bg="#1c1c1c", anchor="w").pack(fill="x")
        self.login_entry = tk.Entry(frm, font=("Segoe UI",14))
        self.login_entry.pack(pady=6, fill="x")

        tk.Label(frm, text="Пароль:", fg="white", bg="#1c1c1c", anchor="w").pack(fill="x")
        self.pwd_entry = tk.Entry(frm, show="*", font=("Segoe UI",14))
        self.pwd_entry.pack(pady=6, fill="x")

        tk.Button(frm, text="Войти", bg="#2196F3", fg="white", width=20,
                  command=self.on_login).pack(pady=8)
        tk.Button(frm, text="Регистрация", bg="#9c27b0", fg="white", width=20,
                  command=self.on_register).pack(pady=6)
        tk.Button(frm, text="Выход", bg="#ef4444", fg="white", width=20,
                  command=self.destroy).pack(pady=6)

    # ---------- LOGIN ----------
    def on_login(self):
        login = self.login_entry.get().strip()
        password = self.pwd_entry.get().strip()
        if not login or not password:
            messagebox.showerror("Ошибка", "Введите логин и пароль")
            return

        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM users WHERE login=%s", (login,))
                user = cur.fetchone()
            if not user:
                messagebox.showerror("Ошибка", "Неверный логин или пароль")
                return

            # show captcha centered
            cap = PuzzleCaptcha(self)
            self.wait_window(cap)
            if not cap.success:
                return

            if user['locked']:
                messagebox.showerror("Ошибка", "Аккаунт заблокирован")
                return

            pwd_hash = hash_password(password, user['salt'])
            if pwd_hash != user['password_hash']:
                if user['role'] != 'Администратор':
                    with conn.cursor() as cur:
                        attempts = user['failed_attempts'] + 1
                        locked = 1 if attempts >= 3 else 0
                        cur.execute("UPDATE users SET failed_attempts=%s, locked=%s WHERE id=%s",
                                    (attempts, locked, user['id']))
                        conn.commit()
                    if locked:
                        messagebox.showerror("Ошибка", "Аккаунт заблокирован после 3 попыток")
                    else:
                        messagebox.showerror("Ошибка", f"Неверный пароль. Осталось попыток: {3 - attempts}")
                else:
                    messagebox.showerror("Ошибка", "Неверный пароль")
                return

            # success -> reset attempts
            with conn.cursor() as cur:
                cur.execute("UPDATE users SET failed_attempts=0 WHERE id=%s", (user['id'],))
                conn.commit()

            self.user = user
            if user['role'] == 'Администратор':
                self.build_admin_panel()
            else:
                self.build_user_panel()
        finally:
            conn.close()

    # ---------- REGISTRATION ----------
    def on_register(self):
        reg = tk.Toplevel(self)
        reg.title("Регистрация")
        # center and modal
        reg.transient(self); reg.grab_set()
        reg.resizable(False, False)
        w = 420; h = 260
        x = (self.winfo_screenwidth() - w) // 2
        y = (self.winfo_screenheight() - h) // 2
        reg.geometry(f"{w}x{h}+{x}+{y}")

        tk.Label(reg, text="Регистрация", font=("Segoe UI",14)).pack(pady=10)
        tk.Label(reg, text="Логин").pack(anchor="w", padx=20)
        e_login = tk.Entry(reg)
        e_login.pack(fill="x", padx=20, pady=4)
        tk.Label(reg, text="Пароль").pack(anchor="w", padx=20)
        e_pwd = tk.Entry(reg, show="*")
        e_pwd.pack(fill="x", padx=20, pady=4)

        def do_register():
            login = e_login.get().strip()
            pwd = e_pwd.get().strip()
            if not login or not pwd:
                messagebox.showerror("Ошибка", "Заполните все поля")
                return
            salt = secrets.token_bytes(16)
            h = hash_password(pwd, salt)
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    try:
                        cur.execute("INSERT INTO users (login,password_hash,salt,role) VALUES (%s,%s,%s,'Пользователь')",
                                    (login, h, salt))
                        conn.commit()
                        messagebox.showinfo("OK", "Аккаунт создан")
                        reg.destroy()
                    except pymysql.err.IntegrityError:
                        messagebox.showerror("Ошибка", "Логин уже занят")
            finally:
                conn.close()

        tk.Button(reg, text="Создать", command=do_register, bg="#4CAF50", fg="white").pack(pady=10)
        tk.Button(reg, text="Отмена", command=reg.destroy).pack()

    # ---------- USER PANEL ----------
    def build_user_panel(self):
        self.clear()
        top = tk.Frame(self, bg="#020617")
        top.pack(fill="x", padx=6, pady=6)
        tk.Label(top, text=f"Пользователь: {self.user['login']}", fg="#eab308", bg="#020617", font=("Segoe UI",14)).pack(side="left", padx=8)
        tk.Button(top, text="Выйти", bg="#ef4444", command=self.quit_app).pack(side="right", padx=6)
        tk.Button(top, text="Главное меню", bg="#9ca3ff", command=self.build_login_screen).pack(side="right", padx=6)

        body = tk.Frame(self, bg="#031627")
        body.pack(expand=True, fill="both", padx=10, pady=10)

        left = tk.Frame(body, bg="#031627")
        left.pack(side="left", fill="y", padx=6, pady=6)

        tk.Label(left, text="Создать или изменить заявку", fg="white", bg="#031627", font=("Segoe UI",12,"bold")).pack(pady=6)
        tk.Label(left, text="Тип заявки", fg="white", bg="#031627").pack(anchor="w")
        cb_type = ttk.Combobox(left, state="readonly")
        cb_type.pack(fill="x", pady=4)

        tk.Label(left, text="Описание", fg="white", bg="#031627").pack(anchor="w")
        txt_desc = tk.Text(left, height=8)
        txt_desc.pack(fill="x", pady=4)

        attached_label = tk.Label(left, text="Вложений: нет", bg="#031627", fg="white")
        attached_label.pack(anchor="w", padx=4)

        attached_path = {"path": None}

        def attach_file():
            path = filedialog.askopenfilename(title="Выбрать файл")
            if path:
                fname = os.path.basename(path)
                dest = os.path.join(UPLOAD_DIR, f"{datetime.now().strftime('%Y%m%d%H%M%S')}_{fname}")
                try:
                    shutil.copy2(path, dest)
                    attached_path["path"] = dest
                    attached_label.config(text=f"Вложений: {fname}")
                except Exception as e:
                    messagebox.showerror("Ошибка", f"Не удалось сохранить файл: {e}")

        tk.Button(left, text="Прикрепить файл", command=attach_file).pack(pady=4)

        def load_types_to_combobox():
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT * FROM request_types ORDER BY id")
                    types = cur.fetchall()
                cb_type['values'] = [f"{t['id']}: {t['name']}" for t in types]
            finally:
                conn.close()

        load_types_to_combobox()

        def create_request():
            sel = cb_type.get()
            if not sel:
                messagebox.showerror("Ошибка", "Выберите тип")
                return
            type_id = int(sel.split(":")[0])
            desc = txt_desc.get("1.0", "end").strip()
            if not desc:
                messagebox.showerror("Ошибка", "Введите описание")
                return
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute("INSERT INTO requests (user_id,type_id,description,created_at) VALUES (%s,%s,%s,%s)",
                                (self.user['id'], type_id, desc, datetime.now()))
                    req_id = cur.lastrowid
                    # save attachment as comment entry if present
                    if attached_path["path"]:
                        cur.execute("INSERT INTO comments (request_id,user_id,comment,created_at) VALUES (%s,%s,%s,%s)",
                                    (req_id, self.user['id'], f"__FILE__:{attached_path['path']}", datetime.now()))
                    conn.commit()
                messagebox.showinfo("OK", "Заявка создана")
                txt_desc.delete("1.0","end")
                attached_label.config(text="Вложений: нет")
                attached_path["path"] = None
                self.refresh_user_requests(tree)
            finally:
                conn.close()

        tk.Button(left, text="Создать заявку", bg="#4CAF50", fg="white", command=create_request).pack(pady=6)
        tk.Button(left, text="Редактировать выбранную заявку", bg="#60a5fa", command=lambda: self.user_edit_request(tree)).pack(pady=4)

        right = tk.Frame(body, bg="#021224")
        right.pack(side="left", expand=True, fill="both", padx=6, pady=6)

        tk.Label(right, text="Мои заявки", fg="#eab308", bg="#021224", font=("Segoe UI",14,"bold")).pack(anchor="w", padx=6, pady=6)
        cols = ("id","type","description","status","answer","created_at")
        tree = ttk.Treeview(right, columns=cols, show="headings", selectmode="browse")
        for c, h in zip(cols, ["ID","Тип","Описание","Статус","Ответ","Создано"]):
            tree.heading(c, text=h)
            tree.column(c, width=140 if c!="description" else 400, anchor="w")
        tree.pack(expand=True, fill="both", padx=6, pady=6)

        tk.Label(right, text="Фильтр по типу (показать только выбранный):", bg="#021224", fg="white").pack(anchor="w", padx=6)
        cb_filter = ttk.Combobox(right, state="readonly")
        cb_filter.pack(fill="x", padx=6, pady=4)

        def load_filter_types():
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT * FROM request_types ORDER BY id")
                    types = cur.fetchall()
                vals = ["Все типы"] + [f"{t['id']}: {t['name']}" for t in types]
                cb_filter['values'] = vals
                cb_filter.set("Все типы")
            finally:
                conn.close()
        load_filter_types()

        def on_filter_change(_=None):
            sel = cb_filter.get()
            if sel == "Все типы" or not sel:
                self.refresh_user_requests(tree)
            else:
                try:
                    tid = int(sel.split(":")[0])
                    self.refresh_user_requests(tree, type_id=tid)
                except Exception:
                    self.refresh_user_requests(tree)

        cb_filter.bind("<<ComboboxSelected>>", on_filter_change)

        tk.Button(right, text="Обновить", command=lambda: self.refresh_user_requests(tree)).pack(pady=4)
        self.refresh_user_requests(tree)

    def refresh_user_requests(self, tree, type_id: int = None):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                sql = """
                    SELECT r.id, t.name AS type, r.description, r.status, r.answer, r.created_at
                    FROM requests r JOIN request_types t ON r.type_id=t.id
                    WHERE r.user_id=%s
                """
                params = [self.user['id']]
                if type_id:
                    sql += " AND r.type_id=%s"
                    params.append(type_id)
                sql += " ORDER BY (r.status = 'Выполнено') ASC, r.id DESC"
                cur.execute(sql, params)
                rows = cur.fetchall()
            for i in tree.get_children():
                tree.delete(i)
            for r in rows:
                created = r['created_at'].strftime("%Y-%m-%d %H:%M:%S") if r['created_at'] else ""
                iid = tree.insert("", "end",
                values=(r['id'], r['type'], r['description'][:400], r['status'], r['answer'] or "", created))

            if r['status'] == "Выполнено":
                tree.item(iid, tags=("done",))
            else:
                tree.item(iid, tags=("active",))

            tree.tag_configure("done", background="#659965")
            tree.tag_configure("active", background="#9E6D6D")

        finally:
            conn.close()

    def user_edit_request(self, tree):
        sel = tree.selection()
        if not sel:
            messagebox.showinfo("Инфо", "Выберите заявку для редактирования")
            return
        item = tree.item(sel[0])['values']
        rid = item[0]
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("""SELECT r.*, t.name AS type_name FROM requests r JOIN request_types t ON r.type_id=t.id WHERE r.id=%s AND r.user_id=%s""", (rid, self.user['id']))
                rec = cur.fetchone()
            if not rec:
                messagebox.showerror("Ошибка", "Заявка не найдена или не доступна для редактирования")
                return
            if rec['status'] == 'Выполнено':
                messagebox.showinfo("Инфо", "Выполненные заявки редактировать нельзя")
                return
            # dialog
            dlg = tk.Toplevel(self)
            dlg.title(f"Редактирование заявки #{rid}")
            dlg.transient(self); dlg.grab_set()
            w = 640; h = 520
            x = (self.winfo_screenwidth() - w) // 2
            y = (self.winfo_screenheight() - h) // 2
            dlg.geometry(f"{w}x{h}+{x}+{y}")

            tk.Label(dlg, text=f"Тип: {rec['type_name']}").pack(anchor="w", padx=8, pady=6)
            cb = ttk.Combobox(dlg, state="readonly"); cb.pack(fill="x", padx=8)
            conn2 = get_conn()
            try:
                with conn2.cursor() as cur:
                    cur.execute("SELECT * FROM request_types ORDER BY id")
                    types = cur.fetchall()
                cb['values'] = [f"{t['id']}: {t['name']}" for t in types]
                cb.set(f"{rec['type_id']}: {rec['type_name']}")
            finally:
                conn2.close()

            tk.Label(dlg, text="Описание:").pack(anchor="w", padx=8)
            txt = tk.Text(dlg, height=14)
            txt.pack(fill="both", expand=True, padx=8, pady=6)
            txt.insert("1.0", rec['description'])

            def save_edit():
                selv = cb.get()
                if not selv:
                    messagebox.showerror("Ошибка", "Выберите тип")
                    return
                new_type = int(selv.split(":")[0])
                new_desc = txt.get("1.0", "end").strip()
                if not new_desc:
                    messagebox.showerror("Ошибка", "Введите описание")
                    return
                conn3 = get_conn()
                try:
                    with conn3.cursor() as cur:
                        cur.execute("UPDATE requests SET type_id=%s, description=%s, updated_at=%s WHERE id=%s",
                                    (new_type, new_desc, datetime.now(), rid))
                        conn3.commit()
                    messagebox.showinfo("OK", "Заявка обновлена")
                    dlg.destroy()
                    self.refresh_user_requests(tree)
                finally:
                    conn3.close()

            tk.Button(dlg, text="Сохранить", bg="#10b981", fg="white", command=save_edit).pack(side="right", padx=8, pady=8)
            tk.Button(dlg, text="Отмена", command=dlg.destroy).pack(side="right", padx=8, pady=8)
        finally:
            conn.close()

    # ---------- ADMIN PANEL ----------
    def build_admin_panel(self):
        self.clear()
        top = tk.Frame(self, bg="#0f172a")
        top.pack(fill="x", padx=6, pady=6)
        tk.Label(top, text=f"Администратор: {self.user['login']}", fg="#38bdf8", bg="#0f172a", font=("Segoe UI",14)).pack(side="left", padx=8)
        tk.Button(top, text="Выйти", bg="#ef4444", command=self.quit_app).pack(side="right", padx=6)
        tk.Button(top, text="Главное меню", bg="#f59e0b", command=self.build_login_screen).pack(side="right", padx=6)

        body = tk.Frame(self, bg="#081226")
        body.pack(expand=True, fill="both", padx=10, pady=10)

        left_controls = tk.Frame(body, bg="#081226")
        left_controls.pack(side="left", fill="y", padx=6, pady=6)

        tk.Label(left_controls, text="Поиск по описанию", fg="white", bg="#081226").pack(anchor="w")
        e_search = tk.Entry(left_controls)
        e_search.pack(fill="x", pady=4)

        tk.Label(left_controls, text="Фильтр по типу", fg="white", bg="#081226").pack(anchor="w", pady=(8,0))
        cb_type = ttk.Combobox(left_controls, state="readonly")
        cb_type.pack(fill="x", pady=4)

        tk.Label(left_controls, text="Показывать (статус):", fg="white", bg="#081226").pack(anchor="w", pady=(8,0))
        cb_show = ttk.Combobox(left_controls, state="readonly")
        cb_show.pack(fill="x", pady=4)
        cb_show['values'] = ["Все заказы", "Активные", "Выполненные"]
        cb_show.set("Все заказы")

        def load_types():
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT * FROM request_types ORDER BY id")
                    types = cur.fetchall()
                vals = ["Все типы"] + [f"{t['id']}: {t['name']}" for t in types]
                cb_type['values'] = vals
                cb_type.set("Все типы")
                return types
            finally:
                conn.close()

        types_list = load_types()

        tk.Button(left_controls, text="Поиск/Фильтр", bg="#60a5fa",
                  command=lambda: self.refresh_admin_tree(tree, e_search.get(), cb_type.get(), cb_show.get())).pack(pady=6)
        tk.Button(left_controls, text="Сброс", command=lambda: [e_search.delete(0,'end'), cb_type.set('Все типы'), cb_show.set("Все заказы"), self.refresh_admin_tree(tree, "", "Все типы", "Все заказы")]).pack(pady=4)

        tk.Button(left_controls, text="Разблокировать пользователя", bg="#f97316", command=self.admin_unblock_user).pack(fill="x", pady=(12,4))

        right = tk.Frame(body, bg="#021224")
        right.pack(side="left", expand=True, fill="both", padx=6, pady=6)
        cols = ("id","user","type","description","status","answer","created_at")
        tree = ttk.Treeview(right, columns=cols, show="headings", selectmode="browse")
        for c,h in zip(cols, ["ID","Пользователь","Тип","Описание","Статус","Ответ","Создано"]):
            tree.heading(c, text=h)
            tree.column(c, width=120 if c!="description" else 360, anchor="w")
        tree.pack(expand=True, fill="both", padx=6, pady=6)

        btn_frame = tk.Frame(right, bg="#021224")
        btn_frame.pack(fill="x", padx=6, pady=6)
        tk.Button(btn_frame, text="Обновить", command=lambda: self.refresh_admin_tree(tree, e_search.get(), cb_type.get(), cb_show.get())).pack(side="left", padx=6)
        tk.Button(btn_frame, text="Открыть заявку", command=lambda: self.open_request_detail(tree)).pack(side="left", padx=6)
        tk.Button(btn_frame, text="Изменить статус/Ответ", bg="#10b981", fg="white", command=lambda: self.admin_change_status_dialog(tree)).pack(side="left", padx=6)
        tk.Button(btn_frame, text="Сохранить в TXT", bg="#9ca3ff",
          command=lambda: self.save_requests_to_txt(tree)).pack(side="left", padx=6)

        self.refresh_admin_tree(tree, "", "Все типы", "Все заказы")

    def refresh_admin_tree(self, tree, search_text="", type_sel="Все типы", show_sel="Все заказы"):
        
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                sql = """
                    SELECT r.id, u.login AS user, t.name AS type, r.description, r.status, r.answer, r.created_at
                    FROM requests r
                    JOIN users u ON r.user_id=u.id
                    JOIN request_types t ON r.type_id=t.id
                    WHERE 1=1
                """
                params = []
                if search_text:
                    sql += " AND r.description LIKE %s"
                    params.append("%"+search_text+"%")
                if type_sel and type_sel != "Все типы":
                    try:
                        tid = int(type_sel.split(":")[0])
                        sql += " AND r.type_id=%s"
                        params.append(tid)
                    except Exception:
                        pass
                if show_sel == "Активные":
                    sql += " AND r.status <> 'Выполнено'"
                elif show_sel == "Выполненные":
                    sql += " AND r.status = 'Выполнено'"

                sql += " ORDER BY (r.status = 'Выполнено') ASC, r.id DESC"

                cur.execute(sql, params)
                rows = cur.fetchall()
            for i in tree.get_children():
                tree.delete(i)
            for r in rows:
                created = r['created_at'].strftime("%Y-%m-%d %H:%M:%S") if r['created_at'] else ""
                iid = tree.insert("", "end",
                values=(r['id'], r['user'], r['type'], r['description'][:400], r['status'], r['answer'] or "", created))

            if r['status'] == "Выполнено":
                tree.item(iid, tags=("done",))
            else:
                tree.item(iid, tags=("active",))

            tree.tag_configure("done", background="#659965")
            tree.tag_configure("active", background="#9E6D6D")

        finally:
            conn.close()
    def save_requests_to_txt(self, tree):
        path = filedialog.asksaveasfilename(
            title="Сохранить список",
            defaultextension=".txt",
            filetypes=[("Текстовый файл", "*.txt")]
        )
        if not path:
            return

        try:
            with open(path, "w", encoding="utf-8") as f:
                for item in tree.get_children():
                    vals = tree.item(item)["values"]
                    f.write(" | ".join(map(str, vals)) + "\n")

            messagebox.showinfo("OK", "Список сохранён")
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось сохранить файл:\n{e}")

    def open_request_detail(self, tree):
        sel = tree.selection()
        if not sel:
            messagebox.showinfo("Инфо", "Выберите заявку")
            return
        item = tree.item(sel[0])['values']
        rid = item[0]
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT r.*, u.login AS user, t.name AS type_name
                    FROM requests r
                    JOIN users u ON r.user_id=u.id
                    JOIN request_types t ON r.type_id=t.id
                    WHERE r.id=%s
                """, (rid,))
                rec = cur.fetchone()
                cur.execute("SELECT * FROM comments WHERE request_id=%s ORDER BY id", (rid,))
                comments = cur.fetchall()
        finally:
            conn.close()
        if not rec:
            messagebox.showerror("Ошибка", "Заявка не найдена")
            return
        det = tk.Toplevel(self)
        det.title(f"Заявка #{rid}")
        det.transient(self); det.grab_set()
        w = 720; h = 520
        x = (self.winfo_screenwidth() - w) // 2
        y = (self.winfo_screenheight() - h) // 2
        det.geometry(f"{w}x{h}+{x}+{y}")

        tk.Label(det, text=f"Пользователь: {rec['user']}").pack(anchor="w", padx=8, pady=4)
        tk.Label(det, text=f"Тип: {rec['type_name']}").pack(anchor="w", padx=8, pady=4)
        tk.Label(det, text="Описание:").pack(anchor="w", padx=8, pady=2)
        txt = tk.Text(det, height=8)
        txt.pack(fill="both",expand=True,padx=8,pady=4)
        txt.insert("1.0", rec['description'])
        txt.config(state="disabled")
        tk.Label(det, text=f"Статус: {rec['status']}").pack(anchor="w", padx=8, pady=4)
        tk.Label(det, text=f"Ответ: {rec['answer'] or '(нет)'}").pack(anchor="w", padx=8, pady=4)

        tk.Label(det, text="Комментарии / Вложения:", font=("Segoe UI",10,"bold")).pack(anchor="w", padx=8, pady=6)
        listbox = tk.Listbox(det)
        listbox.pack(fill="both", expand=False, padx=8, pady=4)
        for c in comments:
            if c['comment'].startswith("__FILE__:"):
                path = c['comment'][8:]
                fname = os.path.basename(path)
                listbox.insert("end", f"File: {fname}")
            else:
                created = c['created_at'].strftime("%Y-%m-%d %H:%M:%S") if c['created_at'] else ""
                listbox.insert("end", f"{created} - {c['comment']}")

        def open_selected():
            idx = listbox.curselection()
            if not idx:
                return
            val = listbox.get(idx)
            if val.startswith("File: "):
                # try to open file via default app
                # get filename and find path
                fname = val[6:]
                # locate by scanning uploads for fname (unsafe if duplicates, but acceptable here)
                for root, _, files in os.walk(UPLOAD_DIR):
                    for f in files:
                        if f.endswith(fname):
                            full = os.path.join(root, f)
                            try:
                                if os.name == 'nt':
                                    os.startfile(full)
                                else:
                                    import subprocess
                                    subprocess.Popen(['xdg-open', full])
                                return
                            except Exception as e:
                                messagebox.showerror("Ошибка", f"Не удалось открыть файл: {e}")
                                return
                messagebox.showerror("Ошибка", "Файл не найден")
            else:
                messagebox.showinfo("Комментарий", val)

        btn_open = tk.Button(det, text="Открыть выделенное", command=open_selected)
        btn_open.pack(pady=6)

    def admin_unblock_user(self):
        # dialog with list of blocked users to unblock
        dlg = tk.Toplevel(self)
        dlg.title("Разблокировать пользователя")
        dlg.transient(self); dlg.grab_set()
        w = 480; h = 360
        x = (self.winfo_screenwidth() - w) // 2
        y = (self.winfo_screenheight() - h) // 2
        dlg.geometry(f"{w}x{h}+{x}+{y}")

        tk.Label(dlg, text="Заблокированные пользователи:").pack(anchor="w", padx=8, pady=6)
        lb = tk.Listbox(dlg)
        lb.pack(fill="both", expand=True, padx=8, pady=6)

        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT id,login FROM users WHERE locked=1 AND role='Пользователь' ORDER BY login")
                rows = cur.fetchall()
            for r in rows:
                lb.insert("end", f"{r['id']}: {r['login']}")
        finally:
            conn.close()

        def do_unblock():
            sel = lb.curselection()
            if not sel:
                messagebox.showinfo("Инфо", "Выберите пользователя")
                return
            val = lb.get(sel[0])
            uid = int(val.split(":")[0])
            conn2 = get_conn()
            try:
                with conn2.cursor() as cur:
                    cur.execute("UPDATE users SET locked=0, failed_attempts=0 WHERE id=%s", (uid,))
                    conn2.commit()
                messagebox.showinfo("OK", "Пользователь разблокирован")
                dlg.destroy()
            finally:
                conn2.close()

        tk.Button(dlg, text="Разблокировать", bg="#10b981", fg="white", command=do_unblock).pack(pady=6)
        tk.Button(dlg, text="Отмена", command=dlg.destroy).pack()

    def admin_change_status_dialog(self, tree):
        sel = tree.selection()
        if not sel:
            messagebox.showinfo("Инфо", "Выберите заявку для изменения статуса")
            return
        item = tree.item(sel[0])['values']
        rid = item[0]
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT r.*, t.name AS type_name, u.login AS user FROM requests r JOIN request_types t ON r.type_id=t.id JOIN users u ON r.user_id=u.id WHERE r.id=%s", (rid,))
                rec = cur.fetchone()
        finally:
            conn.close()
        if not rec:
            messagebox.showerror("Ошибка","Заявка не найдена")
            return

        dlg = tk.Toplevel(self)
        dlg.title(f"Изменение статуса #{rid}")
        dlg.transient(self); dlg.grab_set()
        w = 560; h = 420
        x = (self.winfo_screenwidth() - w) // 2
        y = (self.winfo_screenheight() - h) // 2
        dlg.geometry(f"{w}x{h}+{x}+{y}")

        tk.Label(dlg, text=f"Заявка #{rid} — {rec['type_name']} от {rec['user']}", font=("Segoe UI",10,"bold")).pack(anchor="w", padx=8, pady=6)
        tk.Label(dlg, text="Выберите новый статус:").pack(anchor="w", padx=8)
        status_cb = ttk.Combobox(dlg, state="readonly", values=["На рассмотрении","В процессе","Требуются дополнительные сведения","Выполнено"])
        status_cb.set(rec['status'])
        status_cb.pack(fill="x", padx=8, pady=6)

        tk.Label(dlg, text="Выберите шаблон ответа (автозаполнение):").pack(anchor="w", padx=8)
        canned = ttk.Combobox(dlg, state="readonly")
        templates = {
            "На рассмотрении": ["Ваша заявка принята к рассмотрению.","Требуется дополнительная информация. Ожидайте ответа."],
            "В процессе": ["Работы начаты. Ожидаем завершения.","Назначен техник, ожидайте связи."],
            "Требуются дополнительные сведения": ["Просим предоставить дополнительные сведения о проблеме (логи, время, фото).","Необходимо уточнить адрес/оборудование."],
            "Выполнено": ["Работа завершена. Проверьте подключение.","Задача выполнена. Свяжитесь с техподдержкой при проблемах."]
        }
        canned['values'] = sum(templates.values(), [])
        if canned['values']:
            canned.set(canned['values'][0])
        canned.pack(fill="x", padx=8, pady=6)

        tk.Label(dlg, text="Или напишите свой ответ вручную:").pack(anchor="w", padx=8)
        txt_ans = tk.Text(dlg, height=8)
        txt_ans.pack(fill="both", expand=True, padx=8, pady=6)

        def apply_template(_=None):
            sel = canned.get()
            if sel:
                txt_ans.delete("1.0","end")
                txt_ans.insert("1.0", sel)

        canned.bind("<<ComboboxSelected>>", apply_template)

        def save_change():
            new_status = status_cb.get()
            answer = txt_ans.get("1.0","end").strip()
            if not new_status:
                messagebox.showerror("Ошибка","Выберите статус")
                return
            conn2 = get_conn()
            try:
                with conn2.cursor() as cur:
                    cur.execute("UPDATE requests SET status=%s, answer=%s, updated_at=%s WHERE id=%s",
                                (new_status, answer if answer else None, datetime.now(), rid))
                    cur.execute("INSERT INTO admin_logs (admin_id, request_id, action, timestamp) VALUES (%s,%s,%s,%s)",
                                (self.user['id'], rid, f"status -> {new_status}", datetime.now()))
                    conn2.commit()
                messagebox.showinfo("OK","Изменено")
                dlg.destroy()
                # refresh with sorting so "Выполнено" goes to bottom
                self.refresh_admin_tree(tree, "", "Все типы", "Все заказы")
            finally:
                conn2.close()

        tk.Button(dlg, text="Сохранить", bg="#10b981", fg="white", command=save_change).pack(side="right", padx=8, pady=8)
        tk.Button(dlg, text="Отмена", command=dlg.destroy).pack(side="right", padx=8, pady=8)

    # ---------- EXIT ----------
    def quit_app(self):
        if messagebox.askyesno("Выход", "Выйти из приложения?"):
            self.destroy()

# ========== RUN ==========
if __name__ == "__main__":
    init_db()
    create_admin()
    app = App()
    app.mainloop()
