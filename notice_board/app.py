"""Digital College Notice Board Manager  -  Flask + SQLite  (v3)"""
import os, sqlite3, smtplib, threading, uuid
from datetime import date, datetime, timezone
from email.message import EmailMessage
from functools import wraps

from flask import (Flask, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

BASE = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("SECRET_KEY", "change-this-secret-key"),
    DATABASE=os.path.join(BASE, "notices.db"),
    UPLOAD_FOLDER=os.path.join(BASE, "static", "uploads"),
    MAX_CONTENT_LENGTH=60 * 1024 * 1024,          # 60 MB per request (many files)
    SEND_FILE_MAX_AGE_DEFAULT=0,                  # do not cache CSS/JS
    TEMPLATES_AUTO_RELOAD=True,
)
ALLOWED = {"png": "image", "jpg": "image", "jpeg": "image", "gif": "image", "webp": "image",
           "mp4": "video", "webm": "video", "pdf": "pdf"}
DEFAULT_CATEGORIES = ["General", "Exam", "Events", "Placement", "Holiday", "Sports", "Scholarship"]
DEPARTMENTS = ["All", "CSE", "IT", "ECE", "EEE", "Mechanical", "Civil", "MBA"]


# ---------------------------------------------------------------- database
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close_db(_):
    db = g.pop("db", None)
    if db:
        db.close()

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
  email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'faculty');          -- admin | faculty | student
CREATE TABLE IF NOT EXISTS categories(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS notices(
  id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, body TEXT NOT NULL,
  category_id INTEGER REFERENCES categories(id),
  priority TEXT NOT NULL DEFAULT 'normal',      -- normal | important | urgent
  is_pinned INTEGER NOT NULL DEFAULT 0,
  expires_on TEXT, media_path TEXT, media_type TEXT,
  author_id INTEGER REFERENCES users(id),
  created_at TEXT DEFAULT CURRENT_TIMESTAMP, updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS subscribers(
  id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT UNIQUE NOT NULL,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS notice_media(
  id INTEGER PRIMARY KEY AUTOINCREMENT, notice_id INTEGER NOT NULL,
  path TEXT NOT NULL, type TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reads(
  user_id INTEGER NOT NULL, notice_id INTEGER NOT NULL,
  read_at TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(user_id, notice_id));
"""

def add_column(db, table, col, ddl):
    """Tiny migration helper: adds a column to an OLD database if it is missing."""
    cols = [r[1] for r in db.execute(f"PRAGMA table_info({table})")]
    if col not in cols:
        db.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")

def init_db():
    db = sqlite3.connect(app.config["DATABASE"])
    db.executescript(SCHEMA)
    add_column(db, "users", "department", "TEXT DEFAULT 'All'")
    add_column(db, "notices", "department", "TEXT DEFAULT 'All'")
    for c in DEFAULT_CATEGORIES:
        db.execute("INSERT OR IGNORE INTO categories(name) VALUES(?)", (c,))
    if not db.execute("SELECT 1 FROM users").fetchone():
        db.execute("INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,?)",
                   ("Administrator", "admin@college.edu", generate_password_hash("admin123"), "admin"))
    # move old single-file media of existing notices into the new gallery table
    db.execute("""INSERT INTO notice_media(notice_id,path,type)
                  SELECT id,media_path,media_type FROM notices n WHERE media_path IS NOT NULL
                  AND NOT EXISTS (SELECT 1 FROM notice_media m WHERE m.notice_id=n.id)""")
    db.commit(); db.close()


# ---------------------------------------------------------------- auth
def login_required(f):
    @wraps(f)
    def wrapper(*a, **kw):
        if "user_id" not in session:
            flash("Please log in first.", "warn")
            return redirect(url_for("login", next=request.path))
        return f(*a, **kw)
    return wrapper

def staff_required(f):
    """Only faculty / admin. Students are sent back to the home page."""
    @wraps(f)
    def wrapper(*a, **kw):
        if "user_id" not in session:
            flash("Please log in first.", "warn")
            return redirect(url_for("login", next=request.path))
        if session.get("role") not in ("admin", "faculty"):
            flash("Faculty access only.", "error")
            return redirect(url_for("index"))
        return f(*a, **kw)
    return wrapper

def admin_required(f):
    @wraps(f)
    def wrapper(*a, **kw):
        if session.get("role") != "admin":
            flash("Admin access only.", "error")
            return redirect(url_for("dashboard"))
        return f(*a, **kw)
    return wrapper

@app.context_processor
def cache_busting_url_for():
    """Adds ?v=<file time> to static URLs, so the browser always loads the newest CSS / JS."""
    def dated_url_for(endpoint, **values):
        if endpoint == "static" and values.get("filename"):
            path = os.path.join(app.root_path, "static", values["filename"])
            if os.path.exists(path):
                values["v"] = int(os.stat(path).st_mtime)
        return url_for(endpoint, **values)
    return dict(url_for=dated_url_for)

@app.context_processor
def inject_globals():
    role = session.get("role")
    return dict(DEPARTMENTS=DEPARTMENTS, is_staff=role in ("admin", "faculty"), is_student=role == "student")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = get_db().execute("SELECT * FROM users WHERE email=?",
                             (request.form["email"].strip().lower(),)).fetchone()
        if u and check_password_hash(u["password_hash"], request.form["password"]):
            session.clear()
            session.update(user_id=u["id"], name=u["name"], role=u["role"], department=u["department"])
            default = url_for("dashboard") if u["role"] in ("admin", "faculty") else url_for("index")
            return redirect(request.args.get("next") or default)
        flash("Wrong email or password.", "error")
    return render_template("login.html")

@app.route("/register", methods=["GET", "POST"])
def register():
    """Student sign-up."""
    if request.method == "POST":
        f = request.form
        email = f["email"].strip().lower()
        dept = f.get("department") if f.get("department") in DEPARTMENTS else "All"
        if len(f["password"]) < 6:
            flash("Password must be at least 6 characters.", "error")
        else:
            try:
                db = get_db()
                cur = db.execute("INSERT INTO users(name,email,password_hash,role,department) VALUES(?,?,?,?,?)",
                                 (f["name"].strip(), email, generate_password_hash(f["password"]), "student", dept))
                if f.get("alerts"):
                    db.execute("INSERT OR IGNORE INTO subscribers(email) VALUES(?)", (email,))
                db.commit()
                session.clear()
                session.update(user_id=cur.lastrowid, name=f["name"].strip(), role="student", department=dept)
                flash("Account created. Welcome!", "ok")
                return redirect(url_for("index"))
            except sqlite3.IntegrityError:
                flash("That email is already registered.", "error")
    return render_template("register.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


# ---------------------------------------------------------------- helpers
def save_media(file):
    """Save one uploaded file, return (relative_path, type) or (None, None)."""
    if not file or not file.filename:
        return None, None
    ext = file.filename.rsplit(".", 1)[-1].lower()
    if ext not in ALLOWED:
        flash(f"'{file.filename}' skipped: use png/jpg/gif/webp/mp4/webm/pdf.", "error")
        return None, None
    name = f"{uuid.uuid4().hex}_{secure_filename(file.filename)}"
    file.save(os.path.join(app.config["UPLOAD_FOLDER"], name))
    return f"uploads/{name}", ALLOWED[ext]

def save_files(nid):
    """Save every uploaded file of the form into notice_media."""
    db = get_db()
    for f in request.files.getlist("media"):
        path, mtype = save_media(f)
        if path:
            db.execute("INSERT INTO notice_media(notice_id,path,type) VALUES(?,?,?)", (nid, path, mtype))

def refresh_cover(nid):
    """Cover = first image of the notice (used for the card thumbnail)."""
    db = get_db()
    m = db.execute("SELECT path,type FROM notice_media WHERE notice_id=? ORDER BY (type='image') DESC, id LIMIT 1",
                   (nid,)).fetchone()
    db.execute("UPDATE notices SET media_path=?, media_type=? WHERE id=?",
               (m["path"] if m else None, m["type"] if m else None, nid))

def send_email_alert(notice_title, body, emails):
    """Email channel. Works if SMTP_* env vars are set, otherwise prints to console."""
    host = os.environ.get("SMTP_HOST")
    for to in emails:
        msg = EmailMessage()
        msg["Subject"] = f"[College Notice] {notice_title}"
        msg["From"] = os.environ.get("SMTP_USER", "noreply@college.edu")
        msg["To"] = to
        msg.set_content(body)
        if not host:
            print(f"[EMAIL simulated] to={to} subject={msg['Subject']}")
            continue
        try:
            with smtplib.SMTP(host, int(os.environ.get("SMTP_PORT", 587))) as s:
                s.starttls()
                s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASS"])
                s.send_message(msg)
        except Exception as e:
            print("Email failed:", e)

def broadcast(title, body):
    emails = [r["email"] for r in get_db().execute("SELECT email FROM subscribers")]
    if emails:
        threading.Thread(target=send_email_alert, args=(title, body, emails), daemon=True).start()

CAT_ICONS = {"General": "📢", "Exam": "📝", "Events": "🎉", "Placement": "💼",
             "Holiday": "🏖️", "Sports": "⚽", "Scholarship": "🎓"}

def _parse(ts):
    try:
        return datetime.strptime(str(ts)[:19], "%Y-%m-%d %H:%M:%S")
    except Exception:
        return None

@app.template_filter("ago")
def ago(ts):
    dt = _parse(ts)
    if not dt:
        return ""
    s = (datetime.now(timezone.utc).replace(tzinfo=None) - dt).total_seconds()
    if s < 60: return "just now"
    if s < 3600: return f"{int(s // 60)} min ago"
    if s < 86400: return f"{int(s // 3600)} hr ago"
    if s < 604800: return f"{int(s // 86400)} days ago"
    return dt.strftime("%d %b %Y")

@app.template_filter("is_new")
def is_new(ts):
    dt = _parse(ts)
    return bool(dt and (datetime.now(timezone.utc).replace(tzinfo=None) - dt).total_seconds() < 172800)

@app.template_filter("cat_icon")
def cat_icon(name):
    return CAT_ICONS.get(name, "📌")

BASE_QUERY = """SELECT n.*, c.name AS category, u.name AS author,
  (SELECT COUNT(*) FROM reads r WHERE r.notice_id=n.id) AS read_count
  FROM notices n LEFT JOIN categories c ON c.id=n.category_id LEFT JOIN users u ON u.id=n.author_id """
ACTIVE = "(n.expires_on IS NULL OR n.expires_on='' OR n.expires_on >= date('now'))"
ORDER = """ORDER BY n.is_pinned DESC,
  CASE n.priority WHEN 'urgent' THEN 0 WHEN 'important' THEN 1 ELSE 2 END, n.created_at DESC"""


# ---------------------------------------------------------------- public pages
@app.route("/")
def index():
    q = request.args.get("q", "").strip()
    cat = request.args.get("category", "")
    dept = request.args.get("dept", "")
    unread = request.args.get("unread", "")
    uid = session.get("user_id")
    sql, args = BASE_QUERY + "WHERE " + ACTIVE, []
    if q:
        sql += " AND (n.title LIKE ? OR n.body LIKE ?)"; args += [f"%{q}%"] * 2
    if cat:
        sql += " AND n.category_id=?"; args.append(cat)
    if dept:
        sql += " AND (n.department=? OR n.department='All')"; args.append(dept)
    if unread and uid:
        sql += " AND n.id NOT IN (SELECT notice_id FROM reads WHERE user_id=?)"; args.append(uid)
    db = get_db()
    notices = db.execute(sql + " " + ORDER, args).fetchall()
    cats = db.execute("SELECT * FROM categories ORDER BY name").fetchall()
    urgent = db.execute(BASE_QUERY + "WHERE n.priority='urgent' AND " + ACTIVE +
                        " ORDER BY n.created_at DESC LIMIT 3").fetchall()
    gallery = db.execute("""SELECT m.path, n.id AS nid, n.title FROM notice_media m
                            JOIN notices n ON n.id=m.notice_id
                            WHERE m.type='image' AND """ + ACTIVE + " ORDER BY m.id DESC LIMIT 8").fetchall()
    read_ids = set()
    if session.get("role") == "student":
        read_ids = {r["notice_id"] for r in db.execute("SELECT notice_id FROM reads WHERE user_id=?", (uid,))}
    stats = dict(
        total=db.execute("SELECT COUNT(*) c FROM notices n WHERE " + ACTIVE).fetchone()["c"],
        urgent=len(urgent), cats=len(cats),
        subs=db.execute("SELECT COUNT(*) c FROM subscribers").fetchone()["c"])
    return render_template("index.html", notices=notices, cats=cats, urgent=urgent, gallery=gallery,
                           read_ids=read_ids, q=q, cat=cat, dept=dept, unread=unread, stats=stats)

@app.route("/notice/<int:nid>")
def notice(nid):
    db = get_db()
    n = db.execute(BASE_QUERY + "WHERE n.id=?", (nid,)).fetchone()
    if not n:
        return render_template("404.html"), 404
    if session.get("role") == "student":               # read receipt
        db.execute("INSERT OR IGNORE INTO reads(user_id,notice_id) VALUES(?,?)", (session["user_id"], nid))
        db.commit()
    media = db.execute("SELECT * FROM notice_media WHERE notice_id=? ORDER BY id", (nid,)).fetchall()
    related = db.execute(BASE_QUERY + "WHERE n.category_id=? AND n.id!=? AND " + ACTIVE +
                         " ORDER BY n.created_at DESC LIMIT 3", (n["category_id"], nid)).fetchall()
    return render_template("notice.html", n=n, media=media, related=related)

@app.route("/subscribe", methods=["POST"])
def subscribe():
    email = request.form.get("email", "").strip().lower()
    if "@" in email:
        get_db().execute("INSERT OR IGNORE INTO subscribers(email) VALUES(?)", (email,))
        get_db().commit()
        flash("Subscribed! You will receive alerts by email.", "ok")
    else:
        flash("Enter a valid email.", "error")
    return redirect(url_for("index"))

@app.route("/api/latest")
def api_latest():
    since = request.args.get("since", 0, type=int)
    rows = get_db().execute(
        "SELECT id,title,priority FROM notices n WHERE id>? AND " + ACTIVE + " ORDER BY id", (since,)).fetchall()
    top = get_db().execute("SELECT COALESCE(MAX(id),0) m FROM notices").fetchone()["m"]
    return jsonify(latest=top, notices=[dict(r) for r in rows])


# ---------------------------------------------------------------- faculty area
@app.route("/dashboard")
@staff_required
def dashboard():
    db = get_db()
    notices = db.execute(BASE_QUERY + ORDER).fetchall()
    today = str(date.today())
    stats = dict(total=len(notices),
                 urgent=sum(1 for n in notices if n["priority"] == "urgent"),
                 expired=sum(1 for n in notices if n["expires_on"] and n["expires_on"] < today),
                 subs=db.execute("SELECT COUNT(*) c FROM subscribers").fetchone()["c"],
                 students=db.execute("SELECT COUNT(*) c FROM users WHERE role='student'").fetchone()["c"])

    # ---- chart data (pure CSS charts, no library needed)
    rows = db.execute("""SELECT c.name, COUNT(n.id) cnt FROM categories c
                         LEFT JOIN notices n ON n.category_id=c.id GROUP BY c.id
                         HAVING cnt>0 ORDER BY cnt DESC""").fetchall()
    mx = max([r["cnt"] for r in rows], default=1)
    by_cat = [dict(name=r["name"], cnt=r["cnt"], pct=round(r["cnt"] * 100 / mx)) for r in rows]

    total = max(stats["total"], 1)
    counts = {p: sum(1 for n in notices if n["priority"] == p) for p in ("normal", "important", "urgent")}
    a = round(counts["normal"] * 100 / total); b = a + round(counts["important"] * 100 / total)
    donut = (f"conic-gradient(#6366f1 0 {a}%, #f59e0b {a}% {b}%, #ef4444 {b}% 100%)"
             if stats["total"] else "conic-gradient(#334155 0 100%)")
    top_read = sorted(notices, key=lambda n: n["read_count"], reverse=True)[:5]
    return render_template("dashboard.html", notices=notices, stats=stats, today=today,
                           by_cat=by_cat, counts=counts, donut=donut, top_read=top_read)

def read_form():
    f = request.form
    return dict(title=f["title"].strip(), body=f["body"].strip(),
                category_id=f.get("category_id") or None,
                department=f.get("department") if f.get("department") in DEPARTMENTS else "All",
                priority=f.get("priority", "normal"),
                is_pinned=1 if f.get("is_pinned") else 0,
                expires_on=f.get("expires_on") or None)

@app.route("/notice/new", methods=["GET", "POST"])
@staff_required
def notice_new():
    db = get_db()
    if request.method == "POST":
        d = read_form()
        cur = db.execute("""INSERT INTO notices(title,body,category_id,department,priority,is_pinned,expires_on,author_id)
                            VALUES(?,?,?,?,?,?,?,?)""",
                         (d["title"], d["body"], d["category_id"], d["department"], d["priority"],
                          d["is_pinned"], d["expires_on"], session["user_id"]))
        nid = cur.lastrowid
        save_files(nid)
        refresh_cover(nid)
        db.commit()
        if request.form.get("send_alert") or d["priority"] == "urgent":
            broadcast(d["title"], d["body"])
        flash("Notice published.", "ok")
        return redirect(url_for("dashboard"))
    cats = db.execute("SELECT * FROM categories ORDER BY name").fetchall()
    return render_template("form.html", n=None, cats=cats, media=[])

@app.route("/notice/<int:nid>/edit", methods=["GET", "POST"])
@staff_required
def notice_edit(nid):
    db = get_db()
    n = db.execute("SELECT * FROM notices WHERE id=?", (nid,)).fetchone()
    if not n:
        return render_template("404.html"), 404
    if request.method == "POST":
        d = read_form()
        db.execute("""UPDATE notices SET title=?,body=?,category_id=?,department=?,priority=?,is_pinned=?,
                      expires_on=?,updated_at=CURRENT_TIMESTAMP WHERE id=?""",
                   (d["title"], d["body"], d["category_id"], d["department"], d["priority"],
                    d["is_pinned"], d["expires_on"], nid))
        save_files(nid)
        refresh_cover(nid)
        db.commit()
        if request.form.get("send_alert"):
            broadcast("Updated: " + d["title"], d["body"])
        flash("Notice updated.", "ok")
        return redirect(url_for("dashboard"))
    cats = db.execute("SELECT * FROM categories ORDER BY name").fetchall()
    media = db.execute("SELECT * FROM notice_media WHERE notice_id=? ORDER BY id", (nid,)).fetchall()
    return render_template("form.html", n=n, cats=cats, media=media)

@app.route("/media/<int:mid>/delete", methods=["POST"])
@staff_required
def media_delete(mid):
    db = get_db()
    m = db.execute("SELECT * FROM notice_media WHERE id=?", (mid,)).fetchone()
    if m:
        try:
            os.remove(os.path.join(BASE, "static", m["path"]))
        except OSError:
            pass
        db.execute("DELETE FROM notice_media WHERE id=?", (mid,))
        refresh_cover(m["notice_id"])
        db.commit()
        flash("File removed.", "ok")
        return redirect(url_for("notice_edit", nid=m["notice_id"]))
    return redirect(url_for("dashboard"))

@app.route("/notice/<int:nid>/delete", methods=["POST"])
@staff_required
def notice_delete(nid):
    db = get_db()
    db.execute("DELETE FROM notice_media WHERE notice_id=?", (nid,))
    db.execute("DELETE FROM reads WHERE notice_id=?", (nid,))
    db.execute("DELETE FROM notices WHERE id=?", (nid,))
    db.commit()
    flash("Notice deleted.", "ok")
    return redirect(url_for("dashboard"))

@app.route("/faculty/new", methods=["GET", "POST"])
@staff_required
@admin_required
def faculty_new():
    if request.method == "POST":
        try:
            get_db().execute("INSERT INTO users(name,email,password_hash) VALUES(?,?,?)",
                (request.form["name"], request.form["email"].lower(),
                 generate_password_hash(request.form["password"])))
            get_db().commit()
            flash("Faculty account created.", "ok")
        except sqlite3.IntegrityError:
            flash("That email already exists.", "error")
    return render_template("faculty.html")

@app.route("/api/category", methods=["POST"])
@staff_required
def api_category():
    """Called by the '+ Add' button on the notice form (no page reload)."""
    name = request.form.get("name", "").strip()[:30]
    if not name:
        return jsonify(error="Name is empty"), 400
    db = get_db()
    db.execute("INSERT OR IGNORE INTO categories(name) VALUES(?)", (name,))
    db.commit()
    row = db.execute("SELECT * FROM categories WHERE name=?", (name,)).fetchone()
    return jsonify(id=row["id"], name=row["name"])

@app.errorhandler(404)
def nf(_):
    return render_template("404.html"), 404

os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
init_db()
if __name__ == "__main__":
    print("\n>>> Running project from:", BASE, "\n")
    app.run(debug=True)
