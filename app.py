import base64
import calendar
import io
import json
import os
import secrets
import threading
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from functools import wraps
from pathlib import Path

from flask import (
    Flask,
    abort,
    flash,
    redirect,
    render_template_string,
    request,
    send_file,
    session,
    url_for,
)


app = Flask(__name__)
deployment_mode = os.environ.get("ZAARAH_ENV") == "production"
secret_key = os.environ.get("ZAARAH_SECRET_KEY")
if deployment_mode and not secret_key:
    raise RuntimeError("Set ZAARAH_SECRET_KEY before running in production.")
app.secret_key = secret_key or secrets.token_hex(32)
login_username = os.environ.get("ZAARAH_USERNAME")
login_password = os.environ.get("ZAARAH_PASSWORD")
if not login_username or not login_password:
    raise RuntimeError("Set ZAARAH_USERNAME and ZAARAH_PASSWORD before starting the app.")
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=deployment_mode,
    MAX_CONTENT_LENGTH=9 * 1024 * 1024,
)

STORE_PATH = Path(__file__).with_name("zaarah_journal.json")
STORE_LOCK = threading.RLock()


def _read_store():
    if not STORE_PATH.exists():
        return {"calendar_days": {}, "vision_board": None, "transactions": []}
    try:
        with STORE_PATH.open("r", encoding="utf-8") as store_file:
            store = json.load(store_file)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"Journal data file is not valid JSON: {STORE_PATH}") from error
    if (
        not isinstance(store, dict)
        or not isinstance(store.get("calendar_days"), dict)
        or "vision_board" not in store
    ):
        raise RuntimeError(f"Journal data file has an invalid structure: {STORE_PATH}")
    store.setdefault("transactions", [])
    if not isinstance(store["transactions"], list):
        raise RuntimeError(
            f"Money records in the journal data file are invalid: {STORE_PATH}"
        )
    return store


def _write_store(store):
    temporary_path = STORE_PATH.with_name(
        f"{STORE_PATH.name}.{secrets.token_hex(8)}.tmp"
    )
    with temporary_path.open("w", encoding="utf-8") as store_file:
        json.dump(store, store_file, ensure_ascii=False, separators=(",", ":"))
        store_file.flush()
        os.fsync(store_file.fileno())
    os.replace(temporary_path, STORE_PATH)


def read_store():
    with STORE_LOCK:
        return _read_store()


def update_store(update):
    with STORE_LOCK:
        store = _read_store()
        result = update(store)
        _write_store(store)
        return result


def initialize_store():
    with STORE_LOCK:
        if not STORE_PATH.exists():
            _write_store(
                {"calendar_days": {}, "vision_board": None, "transactions": []}
            )


initialize_store()


@app.before_request
def prepare_csrf_token():
    session.setdefault("csrf_token", secrets.token_urlsafe(32))


@app.context_processor
def inject_csrf_token():
    return {"csrf_token": session.get("csrf_token", "")}


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("logged_in"):
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def check_csrf():
    supplied = request.form.get("csrf_token", "")
    expected = session.get("csrf_token", "")
    if not expected or not secrets.compare_digest(supplied, expected):
        abort(400, description="The form expired. Please reload the page and try again.")


BASE = """
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="theme-color" content="#f6efe5">
  <title>{{ title }} · Zaarah's Little Progress Space</title>
  <style>
    :root {
      color-scheme: light;
      --cream: #f7f1e8;
      --paper: #fffaf2;
      --paper-deep: #efe3d2;
      --coffee: #735744;
      --chocolate: #493529;
      --rose: #d7a89d;
      --peach: #f0d7c3;
      --sage: #dce8d8;
      --sage-ink: #50694f;
      --ink: #493d34;
      --muted: #88796c;
      --line: #e7d8c6;
      --shadow: 0 12px 30px rgba(83, 61, 43, .09);
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      color: var(--ink);
      background: var(--cream);
      font: 16px/1.6 "Segoe UI", Arial, sans-serif;
    }
    a { color: inherit; }
    button, input, textarea { font: inherit; }
    .site-header {
      position: relative; z-index: 2;
      display: flex; align-items: center; justify-content: space-between;
      gap: 18px; padding: 14px clamp(18px, 5vw, 68px);
      background: rgba(255, 250, 242, .93);
      border-bottom: 1px solid var(--line);
    }
    .brand {
      color: var(--chocolate); text-decoration: none; font-weight: 700;
      letter-spacing: .02em; white-space: nowrap;
    }
    .nav { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
    .nav a, .nav button {
      display: inline-block; padding: 8px 13px; border: 0; border-radius: 999px;
      background: transparent; color: var(--coffee); text-decoration: none;
      font-size: .9rem; font-weight: 700; cursor: pointer;
    }
    .nav a:hover, .nav a.active { background: var(--paper-deep); }
    .nav form { margin: 0; }
    .nav button:hover { background: #f2e7dc; }
    .page { width: min(1120px, calc(100% - 36px)); margin: 38px auto 70px; }
    .narrow { width: min(760px, calc(100% - 36px)); }
    .hero { text-align: center; margin: 10px auto 28px; }
    h1, h2, h3, .script {
      color: var(--chocolate); font-family: "Segoe Print", "Bradley Hand",
      "Comic Sans MS", Georgia, cursive;
      font-weight: 600; line-height: 1.25;
    }
    h1 { margin: 0 0 10px; font-size: clamp(2rem, 5vw, 3.2rem); }
    h2 { font-size: 1.7rem; }
    .hero p { margin: 0; color: var(--muted); }
    .eyebrow {
      color: var(--coffee); text-transform: uppercase; letter-spacing: .18em;
      font-size: .76rem; font-weight: 700;
    }
    .paper, .summary-card, .month-card {
      background: rgba(255, 250, 242, .94);
      border: 1px solid rgba(231, 216, 198, .9);
      border-radius: 20px; box-shadow: var(--shadow);
    }
    .paper { padding: clamp(20px, 4vw, 34px); }
    .flash-list { display: grid; gap: 8px; margin: 0 auto 18px; }
    .flash { padding: 10px 15px; border-radius: 12px; background: #f3e5d7; color: var(--coffee); }
    .flash.success { background: var(--sage); color: var(--sage-ink); }
    .flash.error { background: #f4dfdc; color: #804b43; }
    .button {
      display: inline-block; border: 0; border-radius: 999px; padding: 11px 20px;
      background: var(--coffee); color: white; text-decoration: none;
      font-weight: 700; cursor: pointer; transition: background .15s ease;
    }
    .button:hover { background: var(--chocolate); }
    .button.secondary { background: var(--paper-deep); color: var(--chocolate); }
    .button.secondary:hover { background: #e8d7c4; }
    .button.small { padding: 8px 15px; font-size: .9rem; }
    .field { display: grid; gap: 7px; margin: 15px 0; }
    .field label, .section-label { color: var(--coffee); font-weight: 700; }
    input[type="text"], input[type="password"], input[type="date"], input[type="number"], textarea {
      width: 100%; padding: 12px 14px; border: 1px solid var(--line);
      border-radius: 12px; background: rgba(255,255,255,.75); color: var(--ink);
    }
    textarea { min-height: 92px; resize: vertical; }
    input:focus, textarea:focus { outline: 2px solid #c9a58b; outline-offset: 1px; }
    .login-wrap { min-height: 100vh; display: grid; place-items: center; padding: 24px; }
    .login-card { width: min(440px, 100%); padding: 38px; text-align: center; }
    .login-card .heart { color: var(--rose); font-size: 1.5rem; }
    .login-card h1 { font-size: 2rem; }
    .login-card .field { text-align: left; }
    .progress-track { height: 11px; overflow: hidden; border-radius: 99px; background: #e9dfd3; }
    .progress-fill { height: 100%; border-radius: inherit; background: #8ca388; }
    input[type="checkbox"] { width: 18px; height: 18px; flex: 0 0 auto; margin: 3px 0 0; accent-color: #708b6b; }
    .calendar-progress { display: flex; justify-content: space-between; gap: 12px; align-items: baseline; margin: 25px 0 9px; }
    .calendar-progress strong { font-size: 1.2rem; color: var(--chocolate); }
    .calendar-backdrop {
      position: relative; isolation: isolate; padding: 1px 0 34px;
      background-color: var(--cream);
      {% if has_vision %}
      background-image: url("{{ url_for('vision_board_image') }}");
      background-size: 100% auto; background-position: center top; background-repeat: no-repeat;
      {% endif %}
    }
    .calendar-backdrop::before {
      content: ""; position: absolute; z-index: -1; inset: 0;
      background: rgba(247, 241, 232, .48); pointer-events: none;
    }
    .calendar-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 18px; }
    .month-card { padding: 17px 13px 15px; background: rgba(255,250,242,.89); }
    .month-card h2 { margin: 0 0 12px; text-align: center; font-size: 1.4rem; }
    .month-weekdays, .month-days { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 4px; }
    .weekday { text-align: center; color: var(--muted); font-size: .68rem; font-weight: 700; padding: 4px 0; }
    .date-cell { min-width: 0; aspect-ratio: 1; }
    .date-cell.empty { pointer-events: none; }
    .date-link {
      display: flex; flex-direction: column; align-items: center; justify-content: center;
      width: 100%; height: 100%; border-radius: 11px; text-decoration: none;
      color: var(--ink); background: rgba(255,255,255,.5); font-size: .85rem;
    }
    .date-link:hover { background: var(--peach); }
    .date-link.complete { background: var(--sage); color: var(--sage-ink); font-weight: 700; }
    .checkmark { min-height: 13px; font-size: .68rem; line-height: 1; }
    .gallery-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 18px; }
    .gallery-card { overflow: hidden; background: rgba(255,250,242,.92); }
    .gallery-card a { display: block; text-decoration: none; }
    .gallery-photo { display: block; width: 100%; aspect-ratio: 4 / 5; object-fit: cover; background: var(--paper-deep); }
    .gallery-date { margin: 0; padding: 12px 15px; color: var(--chocolate); font-weight: 700; }
    .gallery-empty { padding: 30px; text-align: center; }
    .money-totals { display: grid; grid-template-columns: repeat(3, 1fr); gap: 13px; margin: 24px 0; }
    .money-total { padding: 18px; text-align: center; }
    .money-total strong { display: block; color: var(--chocolate); font-size: 1.45rem; }
    .money-total span { color: var(--muted); font-size: .9rem; }
    .money-forms { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
    .money-form-card { padding: 22px; }
    .money-form-card h2 { margin-top: 0; font-size: 1.4rem; }
    .piggy-display { display: grid; justify-items: center; margin: 8px 0 25px; padding: 15px; }
    .piggy-stage {
      position: relative; display: grid; place-items: center; width: min(100%, 440px);
      min-height: 165px; overflow: hidden; border-radius: 20px;
      background: linear-gradient(135deg, #fff8eb, #f8e6d5);
    }
    .piggy { font-size: 7rem; line-height: 1; filter: drop-shadow(0 8px 7px rgba(83, 61, 43, .14)); }
    .piggy-coin {
      position: absolute; top: 16px; left: calc(50% + 24px); display: grid;
      place-items: center; width: 38px; height: 38px; border: 2px solid #c58f34;
      border-radius: 50%; background: #f7d879; color: #704b16; font-weight: 800;
      opacity: 0; transform: translateY(-45px);
    }
    .piggy-stage.celebrating .piggy { animation: piggy-bounce .8s ease-in-out 2; }
    .piggy-stage.celebrating .piggy-coin { animation: coin-drop .8s ease-in 1; }
    @keyframes piggy-bounce {
      0%, 100% { transform: translateY(0) rotate(0); }
      35% { transform: translateY(-14px) rotate(-5deg); }
      70% { transform: translateY(0) rotate(5deg); }
    }
    @keyframes coin-drop {
      0% { opacity: 0; transform: translateY(-45px) rotate(0); }
      20% { opacity: 1; }
      75% { opacity: 1; transform: translateY(75px) rotate(200deg); }
      100% { opacity: 0; transform: translateY(92px) rotate(260deg); }
    }
    .piggy-caption { margin: 12px 0 0; text-align: center; color: var(--coffee); font-weight: 700; }
    .money-history { display: grid; gap: 10px; margin-top: 25px; }
    .money-row { display: flex; align-items: center; justify-content: space-between; gap: 14px; padding: 14px 16px; }
    .money-description { overflow-wrap: anywhere; color: var(--chocolate); font-weight: 700; }
    .money-meta { color: var(--muted); font-size: .85rem; }
    .money-amount { white-space: nowrap; font-weight: 800; }
    .money-amount.saving { color: var(--sage-ink); }
    .money-amount.expense { color: #a75151; }
    .money-row-end { display: flex; align-items: center; gap: 12px; }
    .money-delete { padding: 6px 9px; }
    .money-empty { padding: 24px; text-align: center; }
    @media (prefers-reduced-motion: reduce) {
      .piggy-stage.celebrating .piggy, .piggy-stage.celebrating .piggy-coin { animation: none; }
    }
    .journal-header { display: flex; align-items: center; justify-content: space-between; gap: 15px; flex-wrap: wrap; }
    .journal-header h1 { font-size: clamp(1.7rem, 4vw, 2.5rem); }
    .journal-form { margin-top: 22px; }
    .completed-toggle { display: flex; align-items: center; gap: 10px; padding: 14px; border-radius: 13px; background: var(--sage); color: var(--sage-ink); font-weight: 700; }
    .daily-photo { display: block; width: min(100%, 560px); max-height: 620px; margin: 18px auto; border: 1px solid var(--line); border-radius: 16px; object-fit: contain; background: var(--paper-deep); }
    .photo-actions { display: flex; justify-content: center; margin: 0 0 20px; }
    .journal-form .field { margin: 20px 0; }
    .vision-upload { margin: 18px 0 23px; padding: 16px 18px; background: rgba(255,250,242,.88); border: 1px dashed #cdb8a2; border-radius: 15px; }
    .vision-upload form { display: flex; align-items: end; flex-wrap: wrap; gap: 10px; margin-top: 9px; }
    .vision-upload .field { flex: 1; min-width: 210px; margin: 0; }
    .muted { color: var(--muted); font-size: .9rem; }
    .footer-note { margin: 30px 0 0; text-align: center; color: var(--muted); font-size: .85rem; }
    @media (max-width: 850px) {
      .site-header { align-items: flex-start; flex-direction: column; gap: 8px; }
      .nav { width: 100%; }
      .calendar-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .gallery-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .money-forms { grid-template-columns: 1fr; }
    }
    @media (max-width: 560px) {
      .site-header { padding: 13px 14px; }
      .nav { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; }
      .nav a, .nav button { display: block; min-height: 42px; padding: 9px 7px; text-align: center; font-size: .76rem; line-height: 1.25; }
      .nav form { grid-column: 1 / -1; }
      .nav form button { width: 100%; }
      .page { width: calc(100% - 24px); margin-top: 25px; }
      .narrow { width: calc(100% - 24px); }
      .hero { margin-bottom: 20px; }
      h1 { font-size: clamp(1.7rem, 8vw, 2.4rem); }
      .calendar-progress { align-items: flex-start; flex-direction: column; gap: 4px; }
      .calendar-grid { grid-template-columns: 1fr; }
      .gallery-grid { grid-template-columns: 1fr; }
      .money-totals { grid-template-columns: 1fr; gap: 8px; }
      .money-total { padding: 12px; }
      .money-form-card { padding: 18px; }
      .money-row { align-items: flex-start; }
      .money-row-end { align-items: flex-end; flex-direction: column; gap: 6px; }
      .piggy { font-size: 6rem; }
      .month-card { padding: 17px; }
      .date-link { font-size: .95rem; }
      .login-card { padding: 28px 22px; }
    }
    @media (max-width: 360px) {
      .page, .narrow { width: calc(100% - 20px); }
      .money-row { gap: 8px; padding: 11px; }
      .money-amount { font-size: .9rem; }
    }
  </style>
</head>
<body>
{% if logged_in %}
  <header class="site-header">
    <a class="brand" href="{{ url_for('calendar_page') }}">Zaarah's Little Progress Space ♡</a>
    <nav class="nav" aria-label="Main navigation">
      <a href="{{ url_for('calendar_page') }}" class="{{ 'active' if active == 'calendar' else '' }}">2027 — 365 DAYS CALENDAR</a>
      <a href="{{ url_for('gallery_page') }}" class="{{ 'active' if active == 'gallery' else '' }}">PHOTO GALLERY</a>
      <a href="{{ url_for('money_page') }}" class="{{ 'active' if active == 'money' else '' }}">SAVINGS &amp; EXPENSES</a>
      <form method="post" action="{{ url_for('logout') }}">
        <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
        <button type="submit">Log out</button>
      </form>
    </nav>
  </header>
{% endif %}
{% with messages = get_flashed_messages(with_categories=true) %}
  {% if messages %}
    <div class="page flash-list" role="status">
      {% for category, message in messages %}<div class="flash {{ category }}">{{ message }}</div>{% endfor %}
    </div>
  {% endif %}
{% endwith %}
{{ content|safe }}
</body>
</html>
"""

LOGIN_CONTENT = """
<main class="login-wrap">
  <section class="paper login-card">
    <div class="heart">♡</div>
    <p class="eyebrow">a little space just for you</p>
    <h1>Zaarah's Little<br>Progress Space</h1>
    <p class="muted">Come in gently. Your next chapter is waiting.</p>
    <form method="post" action="{{ url_for('login') }}">
      <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
      <div class="field"><label for="username">Username</label><input id="username" name="username" type="text" autocomplete="username" required></div>
      <div class="field"><label for="password">Password</label><input id="password" name="password" type="password" autocomplete="current-password" required></div>
      <button class="button" type="submit">Enter my space ♡</button>
    </form>
  </section>
</main>
"""

CALENDAR_CONTENT = """
<div class="calendar-backdrop">
  <main class="page">
    <section class="hero">
      <p class="eyebrow">your year, one day at a time</p>
      <h1>365 Days of Becoming Her ♡</h1>
      <p>A year to grow, learn, heal, achieve and become stronger.</p>
    </section>
    <div class="calendar-progress"><span class="muted">A little progress adds up</span><strong>{{ completed_count }} / 365 days · {{ percent }}%</strong></div>
    <div class="progress-track" aria-label="Calendar progress {{ percent }} percent"><div class="progress-fill" style="width: {{ percent }}%"></div></div>
    <section class="vision-upload" aria-label="Vision board image">
      <strong class="script">A little inspiration for your year ♡</strong>
      {% if has_vision %}
        <p class="muted">Your vision board is saved privately in this journal and shown behind this calendar.</p>
      {% else %}
        <p class="muted">Add your original vision-board image here to place it softly behind the calendar. No image was included with the project files.</p>
      {% endif %}
      <form method="post" action="{{ url_for('upload_vision_board') }}" enctype="multipart/form-data">
        <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
        <div class="field"><label for="vision-image">Choose a PNG, JPEG, or WebP image (up to 8 MB)</label><input id="vision-image" type="file" name="vision_image" accept="image/png,image/jpeg,image/webp" required></div>
        <button class="button secondary small" type="submit">{{ 'Replace image' if has_vision else 'Save vision board' }}</button>
      </form>
    </section>
    <section class="calendar-grid" aria-label="2027 calendar">
      {% for month in months %}
      <article class="month-card">
        <h2>{{ month.name }}</h2>
        <div class="month-weekdays">{% for weekday in weekdays %}<span class="weekday">{{ weekday }}</span>{% endfor %}</div>
        <div class="month-days">
          {% for week in month.weeks %}
            {% for number in week %}
              {% if number %}
                {% set day_key = month.year|string + '-' + '%02d'|format(month.number) + '-' + '%02d'|format(number) %}
                <div class="date-cell"><a class="date-link {{ 'complete' if day_key in completed_dates else '' }}" href="{{ url_for('calendar_day', day_text=day_key) }}" aria-label="{{ month.name }} {{ number }}{% if day_key in completed_dates %}, completed{% endif %}"><span>{{ number }}</span><span class="checkmark">{% if day_key in completed_dates %}✓{% endif %}</span></a></div>
              {% else %}<div class="date-cell empty"></div>{% endif %}
            {% endfor %}
          {% endfor %}
        </div>
      </article>
      {% endfor %}
    </section>
    <p class="footer-note">Click any date to write a little note to your future self ♡</p>
  </main>
</div>
"""

GALLERY_CONTENT = """
<main class="page">
  <section class="hero">
    <p class="eyebrow">little moments, kept close</p>
    <h1>My 2027 Photo Gallery ♡</h1>
    <p>Every daily photo, saved with its date.</p>
  </section>
  {% if photos %}
    <section class="gallery-grid" aria-label="Daily photo gallery">
      {% for photo in photos %}
      <article class="paper gallery-card">
        <a href="{{ url_for('calendar_day', day_text=photo.day) }}" aria-label="View journal entry for {{ photo.date_label }}">
          <img class="gallery-photo" src="{{ url_for('calendar_day_photo', day_text=photo.day) }}" alt="Daily photo from {{ photo.date_label }}" loading="lazy">
          <p class="gallery-date">{{ photo.date_label }}</p>
        </a>
      </article>
      {% endfor %}
    </section>
  {% else %}
    <section class="paper gallery-empty">
      <p class="script">Your gallery is waiting for its first memory ♡</p>
      <p class="muted">Add a photo from any day in the calendar and it will appear here with its date.</p>
      <a class="button" href="{{ url_for('calendar_page') }}">Open 2027 Calendar</a>
    </section>
  {% endif %}
</main>
"""

MONEY_CONTENT = """
<main class="page">
  <section class="hero">
    <p class="eyebrow">little steps toward big dreams</p>
    <h1>My Savings &amp; Expenses ♡</h1>
    <p>Keep track of every rupee you save and spend.</p>
  </section>
  <section class="money-totals" aria-label="Money summary">
    <div class="paper money-total"><strong>{{ savings_total }}</strong><span>Total saved</span></div>
    <div class="paper money-total"><strong>{{ expenses_total }}</strong><span>Total expenses</span></div>
    <div class="paper money-total"><strong>{{ balance }}</strong><span>Balance in my piggy bank</span></div>
  </section>
  <section class="paper piggy-display" aria-live="polite">
    <div class="piggy-stage {{ 'celebrating' if added_message else '' }}">
      <span class="piggy" role="img" aria-label="Piggy bank">🐷</span>
      {% if added_message %}<span class="piggy-coin" aria-hidden="true">₹</span>{% endif %}
    </div>
    <p class="piggy-caption">
      {% if added_message %}{{ added_message }} added to your piggy bank! ♡
      {% else %}Every little saving helps your dreams grow ♡{% endif %}
    </p>
  </section>
  <section class="money-forms" aria-label="Record savings or expenses">
    <form class="paper money-form-card" method="post" action="{{ url_for('add_saving') }}">
      <h2>Add to savings</h2>
      <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
      <div class="field"><label for="saving-amount">Amount (₹)</label><input id="saving-amount" name="amount" type="number" min="0.01" step="0.01" placeholder="0.00" required></div>
      <div class="field"><label for="saving-description">Note (optional)</label><input id="saving-description" name="description" type="text" maxlength="160" placeholder="e.g. Pocket money"></div>
      <div class="field"><label for="saving-date">Date</label><input id="saving-date" name="entry_date" type="date" value="{{ today }}" required></div>
      <button class="button" type="submit">Add money to my piggy ♡</button>
    </form>
    <form class="paper money-form-card" method="post" action="{{ url_for('add_expense') }}">
      <h2>Record an expense</h2>
      <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
      <div class="field"><label for="expense-amount">Amount (₹)</label><input id="expense-amount" name="amount" type="number" min="0.01" step="0.01" placeholder="0.00" required></div>
      <div class="field"><label for="expense-description">What did you spend on?</label><input id="expense-description" name="description" type="text" maxlength="160" required placeholder="e.g. Lunch"></div>
      <div class="field"><label for="expense-date">Date</label><input id="expense-date" name="entry_date" type="date" value="{{ today }}" required></div>
      <button class="button secondary" type="submit">Save expense</button>
    </form>
  </section>
  <section class="money-history" aria-label="Money history">
    <h2>Money history</h2>
    {% if transactions %}
      {% for transaction in transactions %}
      <article class="paper money-row">
        <div>
          <div class="money-description">{{ transaction.description }}</div>
          <div class="money-meta">{{ transaction.date }} · {{ 'Savings' if transaction.kind == 'saving' else 'Expense' }}</div>
        </div>
        <div class="money-row-end">
          <span class="money-amount {{ 'saving' if transaction.kind == 'saving' else 'expense' }}">{{ '+' if transaction.kind == 'saving' else '−' }}{{ transaction.display_amount }}</span>
          <form method="post" action="{{ url_for('delete_money_transaction', transaction_id=transaction.id) }}" onsubmit="return confirm('Delete this money record?');">
            <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
            <button class="button secondary small money-delete" type="submit">Delete</button>
          </form>
        </div>
      </article>
      {% endfor %}
    {% else %}
      <div class="paper money-empty muted">No savings or expenses recorded yet. Add your first entry above ♡</div>
    {% endif %}
  </section>
</main>
"""

JOURNAL_CONTENT = """
<main class="page narrow">
  <section class="paper">
    <div class="journal-header">
      <div><p class="eyebrow">your 2027 journal</p><h1>{{ full_date }}</h1></div>
      <a class="button secondary small" href="{{ url_for('calendar_page') }}">← Back to Calendar</a>
    </div>
    {% if entry and entry.photo_mime_type %}
      <img class="daily-photo" src="{{ url_for('calendar_day_photo', day_text=day_text) }}" alt="Your photo for {{ full_date }}">
      <form class="photo-actions" method="post" action="{{ url_for('delete_calendar_day_photo', day_text=day_text) }}" onsubmit="return confirm('Delete this photo? Your journal notes will stay saved.');">
        <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
        <button class="button secondary small" type="submit">Delete photo</button>
      </form>
    {% endif %}
    <form class="journal-form" method="post" action="{{ url_for('save_calendar_day', day_text=day_text) }}" enctype="multipart/form-data">
      <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
      <label class="completed-toggle"><input type="checkbox" name="completed" {% if entry and entry.completed %}checked{% endif %}><span>I completed this day.</span></label>
      <div class="field"><label for="daily-photo">A photo of me today ♡</label><input id="daily-photo" type="file" name="daily_photo" accept="image/png,image/jpeg,image/webp"><span class="muted">Optional · PNG, JPEG, or WebP up to 8 MB. Uploading another photo replaces this day's photo.</span></div>
      <div class="field"><label for="happened">What happened today?</label><textarea id="happened" name="happened">{{ entry.happened if entry else '' }}</textarea></div>
      <div class="field"><label for="grateful">What am I grateful for?</label><textarea id="grateful" name="grateful">{{ entry.grateful if entry else '' }}</textarea></div>
      <div class="field"><label for="learned">What did I learn?</label><textarea id="learned" name="learned">{{ entry.learned if entry else '' }}</textarea></div>
      <button class="button" type="submit">Save this day ♡</button>
    </form>
  </section>
  <p class="footer-note">You are allowed to grow at your own pace.</p>
</main>
"""


def render_page(title, content, **context):
    inner = render_template_string(content, **context)
    page_context = dict(context)
    page_context.update(
        title=title,
        content=inner,
        logged_in=bool(session.get("logged_in")),
        active=context.get("active", ""),
        has_vision=context.get("has_vision", False),
    )
    return render_template_string(BASE, **page_context)


@app.route("/", methods=["GET"])
def home():
    if session.get("logged_in"):
        return redirect(url_for("calendar_page"))
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("logged_in"):
        return redirect(url_for("calendar_page"))
    if request.method == "POST":
        check_csrf()
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        if secrets.compare_digest(username, login_username) and secrets.compare_digest(password, login_password):
            session.clear()
            session["logged_in"] = True
            session["csrf_token"] = secrets.token_urlsafe(32)
            return redirect(url_for("calendar_page"))
        flash("That username or password doesn't look right. Please try again.", "error")
    return render_page("Login", LOGIN_CONTENT)


@app.route("/logout", methods=["POST"])
@login_required
def logout():
    check_csrf()
    session.clear()
    return redirect(url_for("login"))


@app.route("/challenge")
@app.route("/challenge/<path:_subpath>")
@login_required
def legacy_challenge(_subpath=None):
    return redirect(url_for("calendar_page"))


@app.route("/calendar")
@login_required
def calendar_page():
    store = read_store()
    calendar_days = store["calendar_days"]
    completed_dates = {
        day for day, entry in calendar_days.items() if entry.get("completed")
    }
    months = []
    for month_number in range(1, 13):
        months.append(
            {
                "number": month_number,
                "year": 2027,
                "name": calendar.month_name[month_number],
                "weeks": calendar.Calendar(firstweekday=calendar.SUNDAY).monthdayscalendar(
                    2027, month_number
                ),
            }
        )
    has_vision = store["vision_board"] is not None
    completed_count = len(completed_dates)
    return render_page(
        "2027 Calendar",
        CALENDAR_CONTENT,
        active="calendar",
        months=months,
        weekdays=["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"],
        completed_dates=completed_dates,
        completed_count=completed_count,
        percent=round(completed_count / 365 * 100, 1),
        has_vision=has_vision,
    )


@app.route("/gallery")
@login_required
def gallery_page():
    calendar_days = read_store()["calendar_days"]
    photos = []
    for day_text in sorted(calendar_days, reverse=True):
        entry = calendar_days[day_text]
        if not entry.get("photo") or not entry.get("photo_mime_type"):
            continue
        selected_date = parse_calendar_date(day_text)
        photos.append(
            {
                "day": day_text,
                "date_label": (
                    f"{selected_date.strftime('%B')} {selected_date.day}, "
                    f"{selected_date.year}"
                ),
            }
        )
    return render_page(
        "Photo Gallery",
        GALLERY_CONTENT,
        active="gallery",
        photos=photos,
    )


def parse_rupees(raw_amount):
    try:
        amount = Decimal(raw_amount)
        if (
            not amount.is_finite()
            or amount <= 0
            or amount != amount.quantize(Decimal("0.01"))
        ):
            raise ValueError
        return int(amount * 100)
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(
            "Enter an amount greater than zero with no more than two decimal places."
        )


def format_rupees(amount_paise):
    rupees, paise = divmod(abs(amount_paise), 100)
    rupee_text = str(rupees)
    if len(rupee_text) > 3:
        leading, final_group = rupee_text[:-3], rupee_text[-3:]
        groups = []
        while leading:
            groups.insert(0, leading[-2:])
            leading = leading[:-2]
        rupee_text = ",".join(groups + [final_group])
    sign = "−" if amount_paise < 0 else ""
    return f"{sign}₹{rupee_text}.{paise:02d}"


@app.route("/money")
@login_required
def money_page():
    store = read_store()
    transactions = store["transactions"]
    savings_paise = sum(
        transaction["amount_paise"]
        for transaction in transactions
        if transaction["kind"] == "saving"
    )
    expenses_paise = sum(
        transaction["amount_paise"]
        for transaction in transactions
        if transaction["kind"] == "expense"
    )
    history = [
        {
            **transaction,
            "display_amount": format_rupees(transaction["amount_paise"]),
        }
        for transaction in sorted(
            transactions,
            key=lambda item: (item["date"], item["created_at"]),
            reverse=True,
        )
    ]
    return render_page(
        "Savings & Expenses",
        MONEY_CONTENT,
        active="money",
        today=date.today().isoformat(),
        savings_total=format_rupees(savings_paise),
        expenses_total=format_rupees(expenses_paise),
        balance=format_rupees(savings_paise - expenses_paise),
        transactions=history,
        added_message=session.pop("piggy_added_message", ""),
    )


def record_money_transaction(kind):
    check_csrf()
    try:
        amount_paise = parse_rupees(request.form.get("amount", ""))
    except ValueError as error:
        flash(str(error), "error")
        return redirect(url_for("money_page"))

    entry_date = request.form.get("entry_date", "")
    try:
        parsed_date = date.fromisoformat(entry_date)
    except ValueError:
        flash("Choose a valid date for this money record.", "error")
        return redirect(url_for("money_page"))
    if parsed_date.isoformat() != entry_date:
        flash("Choose a valid date for this money record.", "error")
        return redirect(url_for("money_page"))

    description = request.form.get("description", "").strip()
    if kind == "expense" and not description:
        flash("Write what the expense was for.", "error")
        return redirect(url_for("money_page"))
    if len(description) > 160:
        flash("Keep the description to 160 characters or fewer.", "error")
        return redirect(url_for("money_page"))
    if not description:
        description = "Savings"

    transaction = {
        "id": secrets.token_urlsafe(12),
        "kind": kind,
        "amount_paise": amount_paise,
        "description": description,
        "date": entry_date,
        "created_at": datetime.now().isoformat(timespec="microseconds"),
    }

    def append_transaction(store):
        store["transactions"].append(transaction)

    update_store(append_transaction)
    if kind == "saving":
        session["piggy_added_message"] = format_rupees(amount_paise)
    return redirect(url_for("money_page"))


@app.route("/money/saving", methods=["POST"])
@login_required
def add_saving():
    return record_money_transaction("saving")


@app.route("/money/expense", methods=["POST"])
@login_required
def add_expense():
    return record_money_transaction("expense")


@app.route("/money/transaction/<transaction_id>/delete", methods=["POST"])
@login_required
def delete_money_transaction(transaction_id):
    check_csrf()

    def remove_transaction(store):
        transactions = store["transactions"]
        matching_index = next(
            (
                index
                for index, transaction in enumerate(transactions)
                if transaction["id"] == transaction_id
            ),
            None,
        )
        if matching_index is None:
            abort(404)
        transactions.pop(matching_index)

    update_store(remove_transaction)
    flash("Money record deleted.", "success")
    return redirect(url_for("money_page"))


def parse_calendar_date(day_text):
    try:
        parsed = date.fromisoformat(day_text)
    except (TypeError, ValueError):
        abort(404)
    if parsed.year != 2027 or parsed.isoformat() != day_text:
        abort(404)
    return parsed


@app.route("/calendar/<day_text>")
@login_required
def calendar_day(day_text):
    selected_date = parse_calendar_date(day_text)
    entry = read_store()["calendar_days"].get(day_text)
    full_date = (
        f"{selected_date.strftime('%A, %B')} {selected_date.day}, {selected_date.year}"
    )
    return render_page(
        "Daily Journal",
        JOURNAL_CONTENT,
        active="calendar",
        day_text=day_text,
        full_date=full_date,
        entry=entry,
    )


@app.route("/calendar/<day_text>/save", methods=["POST"])
@login_required
def save_calendar_day(day_text):
    parse_calendar_date(day_text)
    check_csrf()
    try:
        uploaded_photo = read_uploaded_image(request.files.get("daily_photo"), "photo")
    except ValueError as error:
        flash(str(error), "error")
        return redirect(url_for("calendar_day", day_text=day_text))
    completed = int(request.form.get("completed") == "on")
    def save_entry(store):
        entry = store["calendar_days"].setdefault(
            day_text,
            {
                "completed": False,
                "happened": "",
                "grateful": "",
                "learned": "",
                "photo": None,
                "photo_mime_type": None,
            },
        )
        entry.update(
            completed=bool(completed),
            happened=request.form.get("happened", ""),
            grateful=request.form.get("grateful", ""),
            learned=request.form.get("learned", ""),
        )
        if uploaded_photo:
            entry["photo"] = base64.b64encode(uploaded_photo[0]).decode("ascii")
            entry["photo_mime_type"] = uploaded_photo[1]

    update_store(save_entry)
    flash("Your day is tucked safely into your journal ♡", "success")
    return redirect(url_for("calendar_day", day_text=day_text))


@app.route("/calendar/<day_text>/photo/delete", methods=["POST"])
@login_required
def delete_calendar_day_photo(day_text):
    parse_calendar_date(day_text)
    check_csrf()
    def delete_photo(store):
        entry = store["calendar_days"].get(day_text)
        if entry is None or not entry.get("photo") and not entry.get("photo_mime_type"):
            abort(404)
        entry["photo"] = None
        entry["photo_mime_type"] = None

    update_store(delete_photo)
    flash("Your photo has been deleted. Your journal entry is still saved.", "success")
    return redirect(url_for("calendar_day", day_text=day_text))


@app.route("/vision-board/upload", methods=["POST"])
@login_required
def upload_vision_board():
    check_csrf()
    image = request.files.get("vision_image")
    if image is None or not image.filename:
        flash("Choose an image before saving your vision board.", "error")
        return redirect(url_for("calendar_page"))
    data = image.stream.read(8 * 1024 * 1024 + 1)
    signatures = [
        (b"\x89PNG\r\n\x1a\n", "image/png"),
        (b"\xff\xd8\xff", "image/jpeg"),
    ]
    mime_type = next((mime for signature, mime in signatures if data.startswith(signature)), None)
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        mime_type = "image/webp"
    if len(data) > 8 * 1024 * 1024 or mime_type is None:
        flash("Please choose a valid PNG, JPEG, or WebP image under 8 MB.", "error")
        return redirect(url_for("calendar_page"))
    def save_vision_board(store):
        store["vision_board"] = {
            "image": base64.b64encode(data).decode("ascii"),
            "mime_type": mime_type,
        }

    update_store(save_vision_board)
    flash("Your vision board is saved and now appears behind the 2027 calendar ♡", "success")
    return redirect(url_for("calendar_page"))


def read_uploaded_image(upload, field_label):
    if upload is None or not upload.filename:
        return None
    data = upload.stream.read(8 * 1024 * 1024 + 1)
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        mime_type = "image/png"
    elif data.startswith(b"\xff\xd8\xff"):
        mime_type = "image/jpeg"
    elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        mime_type = "image/webp"
    else:
        mime_type = None
    if len(data) > 8 * 1024 * 1024 or mime_type is None:
        raise ValueError(f"Please choose a valid PNG, JPEG, or WebP {field_label} under 8 MB.")
    return data, mime_type


@app.route("/calendar/<day_text>/photo")
@login_required
def calendar_day_photo(day_text):
    parse_calendar_date(day_text)
    entry = read_store()["calendar_days"].get(day_text)
    if entry is None or not entry.get("photo") or not entry.get("photo_mime_type"):
        abort(404)
    response = send_file(
        io.BytesIO(base64.b64decode(entry["photo"], validate=True)),
        mimetype=entry["photo_mime_type"],
        download_name="daily-photo",
        conditional=False,
        max_age=0,
    )
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.route("/vision-board")
@login_required
def vision_board_image():
    vision_board = read_store()["vision_board"]
    if vision_board is None:
        abort(404)
    response = send_file(
        io.BytesIO(base64.b64decode(vision_board["image"], validate=True)),
        mimetype=vision_board["mime_type"],
        download_name="vision-board",
        conditional=False,
        max_age=0,
    )
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


if __name__ == "__main__":
    app.run(debug=False)
