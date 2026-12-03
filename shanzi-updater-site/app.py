"""
سرور Shanzi Assist - Auto Updater
نسخه: 1.0
"""

import os
import json
import hashlib
from datetime import datetime
from pathlib import Path
from flask import (
    Flask, render_template, send_from_directory, request,
    jsonify, redirect, url_for, flash, abort
)
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "shanzi-secret-2026")

# ─── تنظیمات ───
RELEASES_DIR = Path(__file__).parent / "releases"
RELEASES_DIR.mkdir(exist_ok=True)

VERSION_FILE = RELEASES_DIR / "version.json"
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "shanzi2026")

ALLOWED_EXT = {"zip", "exe", "msi", "7z", "rar"}
MAX_CONTENT_MB = 200
app.config["MAX_CONTENT_LENGTH"] = MAX_CONTENT_MB * 1024 * 1024


# ═══════════════════════════════════════════
# 🛠️ توابع کمکی
# ═══════════════════════════════════════════
def load_version() -> dict:
    """خواندن فایل version.json"""
    if not VERSION_FILE.exists():
        return {
            "version": "0.0.0",
            "download_url": "",
            "release_notes": "هنوز نسخه‌ای منتشر نشده",
            "released_at": "",
            "checksum": "",
            "size_mb": 0
        }
    try:
        with open(VERSION_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_version(data: dict):
    """ذخیره فایل version.json"""
    with open(VERSION_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def file_sha256(filepath: Path) -> str:
    """محاسبه checksum فایل"""
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def allowed_file(filename: str) -> bool:
    return "." in filename and \
           filename.rsplit(".", 1)[1].lower() in ALLOWED_EXT


def is_authenticated() -> bool:
    """چک ساده با کوکی"""
    return request.cookies.get("admin_token") == \
           hashlib.sha256(ADMIN_PASSWORD.encode()).hexdigest()[:16]


# ═══════════════════════════════════════════
# 🏠 صفحات عمومی
# ═══════════════════════════════════════════
@app.route("/")
def index():
    version = load_version()
    files = sorted(
        [f for f in RELEASES_DIR.iterdir()
         if f.is_file() and f.name != "version.json"],
        key=lambda x: x.stat().st_mtime,
        reverse=True
    )
    return render_template("index.html",
                           version=version,
                           files=files,
                           now=datetime.now().strftime("%Y-%m-%d %H:%M"))


@app.route("/version.json")
def version_json():
    """
    🔑 این آدرس رو برنامه Shanzi Assist صدا می‌زنه
    URL: https://avanews.onrender.com/shanzi/version.json
    """
    data = load_version()
    response = jsonify(data)
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Access-Control-Allow-Origin"] = "*"
    return response


@app.route("/download/<filename>")
def download(filename):
    """دانلود فایل نصبی"""
    safe = secure_filename(filename)
    filepath = RELEASES_DIR / safe
    if not filepath.exists():
        abort(404)
    return send_from_directory(
        RELEASES_DIR, safe, as_attachment=True
    )


@app.route("/health")
def health():
    """برای بررسی سلامت سرور توسط Render"""
    return jsonify({"status": "ok", "time": datetime.now().isoformat()})


# ═══════════════════════════════════════════
# 🔐 پنل ادمین
# ═══════════════════════════════════════════
@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        password = request.form.get("password", "")
        if password == ADMIN_PASSWORD:
            token = hashlib.sha256(password.encode()).hexdigest()[:16]
            resp = redirect(url_for("admin_panel"))
            resp.set_cookie("admin_token", token, max_age=86400)
            return resp
        flash("رمز اشتباه است", "error")
    return render_template("login.html")


@app.route("/admin/logout")
def admin_logout():
    resp = redirect(url_for("index"))
    resp.delete_cookie("admin_token")
    return resp


@app.route("/admin")
def admin_panel():
    if not is_authenticated():
        return redirect(url_for("admin_login"))

    version = load_version()
    files = sorted(
        [f for f in RELEASES_DIR.iterdir()
         if f.is_file() and f.name != "version.json"],
        key=lambda x: x.stat().st_mtime,
        reverse=True
    )
    return render_template("admin.html", version=version, files=files)


@app.route("/admin/upload", methods=["POST"])
def admin_upload():
    if not is_authenticated():
        return redirect(url_for("admin_login"))

    if "file" not in request.files:
        flash("فایلی انتخاب نشد", "error")
        return redirect(url_for("admin_panel"))

    file = request.files["file"]
    if file.filename == "":
        flash("نام فایل خالی است", "error")
        return redirect(url_for("admin_panel"))

    if not allowed_file(file.filename):
        flash("فرمت مجاز نیست (zip/exe/msi/7z/rar)", "error")
        return redirect(url_for("admin_panel"))

    # ذخیره فایل
    filename = secure_filename(file.filename)
    filepath = RELEASES_DIR / filename
    file.save(filepath)

    # به‌روزرسانی version.json
    version = load_version()
    version["download_url"] = f"/download/{filename}"
    version["released_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    version["checksum"] = file_sha256(filepath)
    version["size_mb"] = round(filepath.stat().st_size / (1024 * 1024), 2)

    save_version(version)
    flash(f"فایل {filename} آپلود شد", "success")
    return redirect(url_for("admin_panel"))


@app.route("/admin/update-version", methods=["POST"])
def admin_update_version():
    if not is_authenticated():
        return redirect(url_for("admin_login"))

    version = load_version()
    new_version = request.form.get("version", "").strip()
    notes = request.form.get("notes", "").strip()

    if new_version:
        version["version"] = new_version
    if notes:
        version["release_notes"] = notes
    version["released_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")

    save_version(version)
    flash(f"نسخه به {version['version']} به‌روزرسانی شد", "success")
    return redirect(url_for("admin_panel"))


@app.route("/admin/delete/<filename>", methods=["POST"])
def admin_delete(filename):
    if not is_authenticated():
        return redirect(url_for("admin_login"))

    safe = secure_filename(filename)
    filepath = RELEASES_DIR / safe
    if filepath.exists():
        filepath.unlink()
        flash(f"فایل {safe} حذف شد", "success")
    return redirect(url_for("admin_panel"))


# ═══════════════════════════════════════════
# 🚀 اجرا
# ═══════════════════════════════════════════
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)