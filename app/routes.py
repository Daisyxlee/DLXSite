"""Route handlers for DLX Solution website."""
import re
from pathlib import Path

from flask import Blueprint, current_app, flash, redirect, render_template, request, send_from_directory, url_for

from app.config import DEFAULT_LANG, SUPPORTED_LANGS
from app.services.contact_guard import (
    TOKEN_FIELD,
    check_form_timing,
    honeypot_triggered,
    is_rate_limited,
    issue_form_token,
    record_submission,
)
from app.services.email import send_contact_email

bp = Blueprint("main", __name__, template_folder="templates")

EMAIL_RE = re.compile(r"^[^@]+@[^@]+\.[^@]+$")
ROOT_DIR = Path(__file__).resolve().parent.parent
GOOGLE_SITE_VERIFICATION_FILE = "google8d1bdd1d66265dc4.html"


def get_lang():
    """Current language from query param or cookie."""
    return request.args.get("lang") or request.cookies.get("lang", DEFAULT_LANG)


def render_contact():
    """Render the contact page with a fresh anti-spam form token."""
    return render_template(
        "contact.html",
        active_page="contact",
        form_token=issue_form_token(),
    )


@bp.before_request
def before_request():
    """Set language before each request."""
    lang = get_lang()
    if lang not in SUPPORTED_LANGS:
        lang = DEFAULT_LANG
    current_app._current_lang = lang


@bp.after_request
def set_lang_cookie(response):
    """Persist language preference in cookie when set via query param."""
    lang = request.args.get("lang")
    if lang and lang in SUPPORTED_LANGS:
        response.set_cookie("lang", lang, max_age=60 * 60 * 24 * 365)
    return response


@bp.route("/")
def home():
    return render_template("home.html", active_page="home")


@bp.route(f"/{GOOGLE_SITE_VERIFICATION_FILE}")
def google_site_verification():
    """Serve Google Search Console HTML verification file at site root."""
    verification_path = ROOT_DIR / GOOGLE_SITE_VERIFICATION_FILE
    if verification_path.is_file():
        return send_from_directory(ROOT_DIR, GOOGLE_SITE_VERIFICATION_FILE)
    # Fallback so deploy still works if the file wasn't packaged onto the host.
    return current_app.response_class(
        "google-site-verification: google8d1bdd1d66265dc4.html\n",
        mimetype="text/html",
    )


@bp.route("/about")
def about():
    return render_template("about.html", active_page="about")


@bp.route("/services")
def services():
    return render_template("services.html", active_page="services")


@bp.route("/login")
def login():
    return render_template("login.html", active_page="login")


@bp.route("/contact", methods=["GET", "POST"])
def contact():
    if request.method == "POST":
        if is_rate_limited():
            flash("rate_limit")
            return render_contact()

        record_submission()

        # Hidden field filled in: treat as a bot and do not send mail.
        if honeypot_triggered(request.form):
            flash("success")
            return redirect(url_for("main.contact"))

        timing = check_form_timing(request.form.get(TOKEN_FIELD))
        if timing == "too_fast":
            flash("too_fast")
            return render_contact()
        if timing != "ok":
            flash("error")
            return render_contact()

        email = (request.form.get("email") or "").strip()
        subject = (request.form.get("subject") or "").strip()
        content = (request.form.get("content") or "").strip()

        if not email or not subject or not content:
            flash("error")
            return render_contact()

        if not EMAIL_RE.match(email):
            flash("error")
            return render_contact()

        try:
            sent = send_contact_email(email, subject, content)
        except Exception:
            current_app.logger.exception("Failed to send contact form email")
            sent = False

        flash("success" if sent else "send_error")
        return redirect(url_for("main.contact"))

    return render_contact()


@bp.route("/whatsapp")
def whatsapp():
    """Redirect to DLX Solution on WhatsApp."""
    return redirect("https://wa.me/16268724711", code=302)

