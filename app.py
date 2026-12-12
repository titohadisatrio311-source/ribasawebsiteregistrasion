import os
from datetime import date, datetime
from functools import wraps

import psycopg2
from psycopg2.extras import RealDictCursor
from flask import Flask, render_template, request, redirect, url_for, flash, session, abort
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env'))

app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "ganti-dengan-secret-random-yang-panjang")
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.getenv("COOKIE_SECURE", "false").lower() == "true"


def get_db():
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL belum diatur. Isi file .env terlebih dahulu.")
    return psycopg2.connect(database_url, sslmode="require", cursor_factory=RealDictCursor)


def query(sql, params=(), one=False, commit=False):
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            result = cur.fetchone() if one else (cur.fetchall() if cur.description else None)
        if commit:
            conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    statements = [
        """CREATE TABLE IF NOT EXISTS users (
            id BIGSERIAL PRIMARY KEY, name VARCHAR(120) NOT NULL,
            email VARCHAR(160) UNIQUE NOT NULL, phone VARCHAR(30),
            birth_date DATE,
            password_hash TEXT NOT NULL,
            role VARCHAR(20) NOT NULL DEFAULT 'warga' CHECK (role IN ('admin','panitia','warga')),
            is_verified BOOLEAN NOT NULL DEFAULT FALSE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )""",
        """CREATE TABLE IF NOT EXISTS competitions (
            id BIGSERIAL PRIMARY KEY, title VARCHAR(140) NOT NULL,
            description TEXT, category VARCHAR(30) NOT NULL,
            location VARCHAR(160), created_at TIMESTAMPTZ DEFAULT NOW()
        )""",
        """CREATE TABLE IF NOT EXISTS announcements (
            id BIGSERIAL PRIMARY KEY, title VARCHAR(160) NOT NULL,
            content TEXT NOT NULL, author_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
            created_at TIMESTAMPTZ DEFAULT NOW()
        )""",
        """CREATE TABLE IF NOT EXISTS registrations (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            competition_id BIGINT NOT NULL REFERENCES competitions(id) ON DELETE CASCADE,
            participant_name VARCHAR(120) NOT NULL,
            birth_date DATE NOT NULL,
            age_category VARCHAR(30) NOT NULL,
            notes TEXT,
            registered_at TIMESTAMPTZ DEFAULT NOW(),
            UNIQUE(user_id, competition_id)
        )"""
    ]
    conn = get_db()
    try:
        with conn.cursor() as cur:
            for stmt in statements:
                cur.execute(stmt)
            # Migration: add birth_date when upgrading an existing database.
            cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS birth_date DATE")
        conn.commit()
    finally:
        conn.close()


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            flash("Silakan login terlebih dahulu.", "warning")
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper


def roles_required(*roles):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if not session.get("user_id"):
                return redirect(url_for("login"))
            if session.get("role") not in roles:
                abort(403)
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def current_user():
    if not session.get("user_id"):
        return None
    return query("SELECT id,name,email,phone,birth_date,role,is_verified FROM users WHERE id=%s",
                 (session["user_id"],), one=True)


def age_category(birth_date):
    today = date.today()
    age = today.year - birth_date.year - ((today.month, today.day) < (birth_date.month, birth_date.day))
    if age < 3:
        raise ValueError("Usia peserta minimal 3 tahun.")
    if 3 <= age <= 5: return "3–5 tahun"
    if 6 <= age <= 9: return "6–9 tahun"
    if 10 <= age <= 15: return "10–15 tahun"
    if 16 <= age <= 25: return "Remaja 16–25"
    return "Dewasa ≥26"


@app.context_processor
def inject_globals():
    return {"me": current_user(), "year": date.today().year}


@app.route("/")
def index():
    announcements = query("SELECT a.*,u.name AS author FROM announcements a LEFT JOIN users u ON u.id=a.author_id ORDER BY a.created_at DESC LIMIT 4")
    competitions = query("SELECT * FROM competitions ORDER BY created_at DESC LIMIT 6")
    counts = query("""SELECT
        (SELECT COUNT(*) FROM competitions) AS competitions,
        (SELECT COUNT(*) FROM registrations) AS registrations,
        (SELECT COUNT(*) FROM users WHERE role='warga') AS residents""", one=True)
    return render_template("index.html", announcements=announcements, competitions=competitions, counts=counts)


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name, email = request.form.get("name", "").strip(), request.form.get("email", "").strip().lower()
        phone, password = request.form.get("phone", "").strip(), request.form.get("password", "")
        birth_date_raw = request.form.get("birth_date", "").strip()
        if not birth_date_raw:
            flash("Tanggal lahir wajib diisi.", "danger")
        elif len(password) < 8:
            flash("Password minimal 8 karakter.", "danger")
        else:
            try:
                birth_date = date.fromisoformat(birth_date_raw)
                if birth_date >= date.today():
                    raise ValueError("Tanggal lahir harus sebelum hari ini.")
                query("""INSERT INTO users(name,email,phone,birth_date,password_hash,role,is_verified)
                         VALUES(%s,%s,%s,%s,%s,'warga',FALSE)""",
                      (name, email, phone, birth_date, generate_password_hash(password)), commit=True)
                flash("Akun berhasil dibuat. Tunggu verifikasi admin sebelum mendaftar lomba.", "success")
                return redirect(url_for("login"))
            except psycopg2.errors.UniqueViolation:
                flash("Email sudah terdaftar.", "danger")
            except ValueError as exc:
                flash(str(exc), "danger")
    return render_template("auth.html", mode="register")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = query("SELECT * FROM users WHERE email=%s", (email,), one=True)
        if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
            session.clear()
            session["user_id"], session["role"] = user["id"], user["role"]
            flash("Selamat datang kembali!", "success")
            return redirect(url_for("dashboard"))
        flash("Email atau password salah.", "danger")
    return render_template("auth.html", mode="login")


@app.route("/logout")
def logout():
    session.clear()
    flash("Anda telah logout.", "success")
    return redirect(url_for("index"))


@app.route("/dashboard")
@login_required
def dashboard():
    user = current_user()
    if user["role"] == "admin":
        stats = query("""SELECT (SELECT COUNT(*) FROM users) users,
                         (SELECT COUNT(*) FROM users WHERE is_verified=FALSE) pending,
                         (SELECT COUNT(*) FROM competitions) competitions,
                         (SELECT COUNT(*) FROM registrations) registrations""", one=True)
    else:
        stats = query("""SELECT (SELECT COUNT(*) FROM competitions) competitions,
                         (SELECT COUNT(*) FROM registrations WHERE user_id=%s) registrations""",
                      (user["id"],), one=True)
    my_regs = query("""SELECT r.*,c.title AS competition_title FROM registrations r
                       JOIN competitions c ON c.id=r.competition_id
                       WHERE r.user_id=%s ORDER BY r.registered_at DESC LIMIT 8""", (user["id"],))
    return render_template("dashboard.html", stats=stats, my_regs=my_regs)


@app.route("/lomba")
def competitions():
    items = query("""SELECT c.*, (SELECT COUNT(*) FROM registrations r WHERE r.competition_id=c.id) AS total
                     FROM competitions c ORDER BY c.created_at DESC""")
    return render_template("competitions.html", competitions=items)


@app.route("/lomba/tambah", methods=["GET", "POST"])
@roles_required("admin", "panitia")
def add_competition():
    if request.method == "POST":
        query("INSERT INTO competitions(title,description,category,location) VALUES(%s,%s,%s,%s)",
              (request.form["title"], request.form.get("description"), request.form["category"],
               request.form.get("location")), commit=True)
        flash("Lomba berhasil ditambahkan.", "success")
        return redirect(url_for("competitions"))
    return render_template("competition_form.html", item=None)


@app.route("/lomba/<int:competition_id>/edit", methods=["GET", "POST"])
@roles_required("admin", "panitia")
def edit_competition(competition_id):
    item = query("SELECT * FROM competitions WHERE id=%s", (competition_id,), one=True)
    if not item: abort(404)
    if request.method == "POST":
        query("""UPDATE competitions SET title=%s,description=%s,category=%s,location=%s WHERE id=%s""",
              (request.form["title"], request.form.get("description"), request.form["category"],
               request.form.get("location"), competition_id), commit=True)
        flash("Data lomba diperbarui.", "success")
        return redirect(url_for("competitions"))
    return render_template("competition_form.html", item=item)


@app.route("/lomba/<int:competition_id>/hapus", methods=["POST"])
@roles_required("admin")
def delete_competition(competition_id):
    query("DELETE FROM competitions WHERE id=%s", (competition_id,), commit=True)
    flash("Lomba dihapus.", "success")
    return redirect(url_for("competitions"))


@app.route("/lomba/<int:competition_id>/daftar", methods=["GET", "POST"])
@roles_required("warga")
def register_competition(competition_id):
    user = current_user()
    if not user["is_verified"]:
        flash("Akun Anda belum diverifikasi admin. Silakan tunggu verifikasi.", "warning")
        return redirect(url_for("competitions"))
    comp = query("SELECT * FROM competitions WHERE id=%s", (competition_id,), one=True)
    if not comp: abort(404)
    if request.method == "POST":
        try:
            dob = date.fromisoformat(request.form["birth_date"])
            category = age_category(dob)
            query("""INSERT INTO registrations(user_id,competition_id,participant_name,birth_date,age_category,notes)
                     VALUES(%s,%s,%s,%s,%s,%s)""",
                  (user["id"], competition_id, request.form["participant_name"], dob, category,
                   request.form.get("notes")), commit=True)
            flash("Pendaftaran berhasil! Anda langsung tercatat sebagai peserta.", "success")
            return redirect(url_for("dashboard"))
        except ValueError as exc:
            flash(str(exc), "danger")
        except psycopg2.errors.UniqueViolation:
            flash("Anda sudah terdaftar pada lomba ini.", "warning")
    return render_template("registration_form.html", competition=comp, default_birth_date=user.get("birth_date"))


@app.route("/informasi")
def information():
    items = query("SELECT a.*,u.name AS author FROM announcements a LEFT JOIN users u ON u.id=a.author_id ORDER BY a.created_at DESC")
    return render_template("announcements.html", announcements=items)


@app.route("/informasi/tambah", methods=["GET", "POST"])
@roles_required("admin")
def add_announcement():
    if request.method == "POST":
        query("INSERT INTO announcements(title,content,author_id) VALUES(%s,%s,%s)",
              (request.form["title"], request.form["content"], session["user_id"]), commit=True)
        flash("Informasi berhasil dipublikasikan.", "success")
        return redirect(url_for("information"))
    return render_template("announcement_form.html")


@app.route("/informasi/<int:item_id>/hapus", methods=["POST"])
@roles_required("admin")
def delete_announcement(item_id):
    query("DELETE FROM announcements WHERE id=%s", (item_id,), commit=True)
    flash("Informasi dihapus.", "success")
    return redirect(url_for("information"))


@app.route("/admin/pengguna")
@roles_required("admin")
def users():
    people = query("SELECT id,name,email,phone,role,is_verified,created_at FROM users ORDER BY created_at DESC")
    return render_template("users.html", people=people)


@app.route("/admin/pengguna/<int:user_id>/update", methods=["POST"])
@roles_required("admin")
def update_user(user_id):
    role = request.form.get("role")
    verified = request.form.get("is_verified") == "on"
    if role not in ("admin", "panitia", "warga"): abort(400)
    query("UPDATE users SET role=%s,is_verified=%s WHERE id=%s", (role, verified, user_id), commit=True)
    flash("Role dan status verifikasi pengguna diperbarui.", "success")
    return redirect(url_for("users"))


@app.route("/peserta")
@roles_required("admin", "panitia")
def participants():
    competitions = query("""SELECT c.id, c.title, c.category, c.location,
                            COUNT(r.id) AS total
                            FROM competitions c
                            LEFT JOIN registrations r ON r.competition_id=c.id
                            GROUP BY c.id
                            ORDER BY c.title""")
    rows = query("""SELECT r.*,u.email,u.phone,c.title AS competition_title
                    FROM registrations r
                    JOIN users u ON u.id=r.user_id
                    JOIN competitions c ON c.id=r.competition_id
                    ORDER BY c.title, r.age_category, r.participant_name""")
    grouped = {c["id"]: {**dict(c), "age_groups": {}} for c in competitions}
    for row in rows:
        # First group by competition, then split participants by their age category.
        competition_group = grouped[row["competition_id"]]
        age_label = row["age_category"] or "Belum dikategorikan"
        if age_label not in competition_group["age_groups"]:
            competition_group["age_groups"][age_label] = []
        competition_group["age_groups"][age_label].append(row)
    for competition_group in grouped.values():
        competition_group["age_groups"] = [
            {"label": label, "participants": participants}
            for label, participants in competition_group["age_groups"].items()
        ]
    return render_template("participants.html", competition_groups=list(grouped.values()))


@app.route("/peserta/lomba/<int:competition_id>/csv")
@roles_required("admin", "panitia")
def export_competition_csv(competition_id):
    import csv
    import io
    from flask import Response

    competition = query("SELECT id,title FROM competitions WHERE id=%s",
                        (competition_id,), one=True)
    if not competition:
        abort(404)
    rows = query("""SELECT r.participant_name, r.age_category, r.birth_date,
                           r.registered_at, u.phone, u.email, r.notes
                    FROM registrations r
                    JOIN users u ON u.id=r.user_id
                    WHERE r.competition_id=%s
                    ORDER BY r.age_category, r.participant_name""", (competition_id,))
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["No", "Nama Peserta", "Kategori Usia", "Tanggal Lahir",
                     "Tanggal Daftar", "WhatsApp Akun", "Email Akun", "Catatan"])
    for number, row in enumerate(rows, start=1):
        writer.writerow([number, row["participant_name"], row["age_category"],
                         row["birth_date"].strftime("%d-%m-%Y"),
                         row["registered_at"].strftime("%d-%m-%Y %H:%M"),
                         row["phone"] or "", row["email"], row["notes"] or ""])
    filename = f"peserta_lomba_{competition_id}.csv"
    return Response("\\ufeff" + output.getvalue(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename={filename}"} )


@app.route("/peserta/<int:registration_id>/edit", methods=["GET", "POST"])
@roles_required("admin", "panitia")
def edit_participant(registration_id):
    item = query("SELECT * FROM registrations WHERE id=%s", (registration_id,), one=True)
    if not item: abort(404)
    if request.method == "POST":
        dob = date.fromisoformat(request.form["birth_date"])
        query("""UPDATE registrations SET participant_name=%s,birth_date=%s,age_category=%s,notes=%s
                 WHERE id=%s""",
              (request.form["participant_name"], dob, age_category(dob), request.form.get("notes"), registration_id),
              commit=True)
        flash("Data peserta diperbarui.", "success")
        return redirect(url_for("participants"))
    return render_template("participant_form.html", item=item)


@app.route("/peserta/<int:registration_id>/hapus", methods=["POST"])
@roles_required("admin", "panitia")
def delete_participant(registration_id):
    query("DELETE FROM registrations WHERE id=%s", (registration_id,), commit=True)
    flash("Peserta dihapus dari lomba.", "success")
    return redirect(url_for("participants"))


@app.errorhandler(403)
def forbidden(_):
    return render_template("error.html", code=403, message="Anda tidak memiliki izin untuk membuka halaman ini."), 403


@app.errorhandler(404)
def not_found(_):
    return render_template("error.html", code=404, message="Halaman yang Anda cari tidak ditemukan."), 404


if __name__ == "__main__":
    if os.getenv("INIT_DB", "true").lower() == "true":
        init_db()
    app.run(debug=os.getenv("FLASK_DEBUG", "false").lower() == "true")
