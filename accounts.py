"""User accounts: sign up, log in, password, export and deletion."""
import hashlib
import hmac
import os
import re
import secrets
import threading
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import (Blueprint, abort, current_app, flash, g, jsonify, redirect, render_template, request, session,
                   url_for)
from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy import delete, insert, select, update
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

import mail
from database import password_resets, users, users_engine, users_metadata

bp = Blueprint('accounts', __name__)

MIN_PASSWORD = 10
MAX_PASSWORD = 200
MAX_FAILED_LOGINS = 10
LOCK_TIME = timedelta(minutes=10)
HASH_METHOD = 'scrypt'
RESET_LIFETIME = timedelta(hours=1)
RESET_INTERVAL = timedelta(minutes=5)
# Checked when the email is unknown, so that both cases take the same time
UNKNOWN_USER_HASH = generate_password_hash(secrets.token_hex(16), HASH_METHOD)


def demo_mode():
    return os.environ.get('DEMO_MODE') == '1'


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------------------
# Session and form protection
# ---------------------------------------------------------------------------

def session_key(user):
    """Changes with the password: other sessions are then logged out."""
    return hashlib.sha256(user['password_hash'].encode()).hexdigest()[:32]


@bp.before_app_request
def load_user():
    g.user = None
    if request.endpoint == 'static':
        return
    if 'user_id' in session:
        with users_engine.connect() as connection:
            user = connection.execute(
                select(users).where(users.c.id == session['user_id'])).mappings().first()
        if user and hmac.compare_digest(session.get('key', ''), session_key(user)):
            g.user = user
        else:
            session.clear()
    if request.method == 'POST':
        sent = request.form.get('csrf', '')
        if not hmac.compare_digest(sent.encode(), session.get('csrf', secrets.token_hex()).encode()):
            abort(400, "Ce formulaire a expiré. Revenez en arrière, rechargez la page et réessayez.")


@bp.app_template_global()
def csrf_token():
    if 'csrf' not in session:
        session['csrf'] = secrets.token_hex(16)
    return session['csrf']


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            back = request.full_path.rstrip('?') if request.method == 'GET' else None
            return redirect(url_for('demo.start' if demo_mode() else 'accounts.login', suite=back))
        return view(*args, **kwargs)
    return wrapped


def not_in_demo(view):
    """In demo mode there are no e-mails or passwords."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if demo_mode():
            return redirect(url_for('demo.start', suite=request.values.get('suite') or None))
        return view(*args, **kwargs)
    return wrapped


def start_session(user):
    session.clear()
    session.permanent = True
    session['user_id'] = user['id']
    session['key'] = session_key(user)


def next_page():
    """Page asked for before logging in, only if it is on this site."""
    target = request.values.get('suite', '')
    if re.fullmatch(r'/(?![/\\])[^\\\x00-\x20]*', target):
        return target
    return url_for('space.home')


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------

def check_new_password(password):
    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise ValueError(f"Choisissez un mot de passe d'au moins {MIN_PASSWORD} caractères.")


@bp.route('/inscription', methods=['GET', 'POST'])
@not_in_demo
def signup():
    if g.user:
        return redirect(url_for('space.home'))
    if request.method == 'GET':
        return render_template('signup.html', email='')

    email = request.form.get('email', '').strip().lower()
    password = request.form.get('password', '')
    try:
        if len(email) > 254 or not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email):
            raise ValueError("Entrez une adresse e-mail valide.")
        check_new_password(password)
        if request.form.get('consent') != '1':
            raise ValueError("Votre accord est nécessaire pour enregistrer vos données.")
        try:
            with users_engine.begin() as connection:
                connection.execute(insert(users).values(
                    email=email, password_hash=generate_password_hash(password, HASH_METHOD), created_at=now()))
                user = connection.execute(select(users).where(users.c.email == email)).mappings().one()
        except IntegrityError:
            raise ValueError("Un compte existe déjà avec cette adresse. Connectez-vous.") from None
    except ValueError as error:
        return render_template('signup.html', email=email, error=str(error)), 400
    start_session(user)
    flash("Votre compte est créé.")
    return redirect(next_page())


@bp.route('/connexion', methods=['GET', 'POST'])
@not_in_demo
def login():
    if g.user:
        return redirect(url_for('space.home'))
    if request.method == 'GET':
        return render_template('login.html', email='')

    email = request.form.get('email', '').strip().lower()
    password = request.form.get('password', '')[:MAX_PASSWORD]
    with users_engine.connect() as connection:
        user = connection.execute(select(users).where(users.c.email == email)).mappings().first()

    if user and user['locked_until'] and user['locked_until'] > now():
        return render_template(
            'login.html', email=email,
            error="Trop d'essais. Réessayez dans une dizaine de minutes."), 429

    valid = check_password_hash(user['password_hash'] if user else UNKNOWN_USER_HASH, password)
    if not user or not valid:
        if user:
            record_failure(user)
        return render_template('login.html', email=email,
                               error="Adresse e-mail ou mot de passe incorrect."), 401
    with users_engine.begin() as connection:
        connection.execute(update(users).where(users.c.id == user['id'])
                           .values(failed_logins=0, locked_until=None))
    start_session(user)
    return redirect(next_page())


def record_failure(user):
    with users_engine.begin() as connection:
        connection.execute(update(users).where(users.c.id == user['id'])
                           .values(failed_logins=users.c.failed_logins + 1))
        connection.execute(
            update(users).where(users.c.id == user['id'], users.c.failed_logins >= MAX_FAILED_LOGINS)
            .values(failed_logins=0, locked_until=now() + LOCK_TIME))


# ---------------------------------------------------------------------------
# Forgotten password
# ---------------------------------------------------------------------------

@bp.app_template_global()
def can_send_mail():
    return mail.configured()


def reset_serializer():
    return URLSafeTimedSerializer(current_app.secret_key, salt='password-reset')


def reset_token(user):
    """Contains the session key, so it stops working once the password has changed."""
    return reset_serializer().dumps([user['id'], session_key(user)])


def user_from_token(token):
    try:
        user_id, key = reset_serializer().loads(token, max_age=RESET_LIFETIME.total_seconds())
    except BadSignature:  # also raised when expired
        return None
    with users_engine.connect() as connection:
        user = connection.execute(select(users).where(users.c.id == user_id)).mappings().first()
    return user if user and hmac.compare_digest(key, session_key(user)) else None


def may_send_reset(user):
    """At most one e-mail every RESET_INTERVAL for each account."""
    with users_engine.begin() as connection:
        last = connection.execute(select(password_resets.c.sent_at).where(
            password_resets.c.user_id == user['id'])).scalar()
        if last and last > now() - RESET_INTERVAL:
            return False
        connection.execute(delete(password_resets).where(password_resets.c.user_id == user['id']))
        connection.execute(insert(password_resets).values(user_id=user['id'], sent_at=now()))
    return True


def send_reset(user):
    link = mail.site_link(url_for('accounts.reset_password', token=reset_token(user)))
    text = (
        "Bonjour,\n\n"
        "Pour choisir un nouveau mot de passe Foody, ouvrez ce lien dans l'heure :\n\n"
        f"{link}\n\n"
        "Si vous n'avez rien demandé, ignorez ce message : votre mot de passe ne change pas.\n"
    )
    logger = current_app.logger

    def deliver():
        try:
            mail.send(user['email'], "Votre nouveau mot de passe Foody", text)
        except Exception:
            logger.exception("Password reset e-mail not sent")

    # In the background: the answer takes the same time whether or not the account exists
    threading.Thread(target=deliver).start()


@bp.route('/mot-de-passe-oublie', methods=['GET', 'POST'])
@not_in_demo
def forgot_password():
    if not mail.configured():
        abort(404)
    if request.method == 'GET':
        return render_template('forgot.html')
    email = request.form.get('email', '').strip().lower()
    with users_engine.connect() as connection:
        user = connection.execute(select(users).where(users.c.email == email)).mappings().first()
    if user and may_send_reset(user):
        send_reset(user)
    return render_template('forgot.html', sent=True)


@bp.route('/nouveau-mot-de-passe/<token>', methods=['GET', 'POST'])
@not_in_demo
def reset_password(token):
    user = user_from_token(token)
    if user is None:
        abort(400, "Ce lien a expiré ou a déjà servi. Demandez-en un nouveau.")
    if request.method == 'GET':
        return render_template('reset.html')
    password = request.form.get('password', '')
    try:
        check_new_password(password)
    except ValueError as error:
        return render_template('reset.html', error=str(error)), 400
    password_hash = generate_password_hash(password, HASH_METHOD)
    with users_engine.begin() as connection:
        connection.execute(update(users).where(users.c.id == user['id']).values(
            password_hash=password_hash, failed_logins=0, locked_until=None))
    start_session({'id': user['id'], 'password_hash': password_hash})
    flash("Mot de passe modifié. Vos autres appareils ont été déconnectés.")
    return redirect(url_for('space.home'))


@bp.route('/deconnexion', methods=['POST'])
def logout():
    session.clear()
    return redirect(url_for('home'))


@bp.route('/compte')
@login_required
def settings():
    return render_template('account.html')


def password_is_right():
    return check_password_hash(g.user['password_hash'], request.form.get('password', '')[:MAX_PASSWORD])


@bp.route('/compte/mot-de-passe', methods=['POST'])
@login_required
@not_in_demo
def change_password():
    new_password = request.form.get('new_password', '')
    try:
        if not password_is_right():
            raise ValueError("Le mot de passe actuel est incorrect.")
        check_new_password(new_password)
    except ValueError as error:
        return render_template('account.html', password_error=str(error)), 400
    password_hash = generate_password_hash(new_password, HASH_METHOD)
    with users_engine.begin() as connection:
        connection.execute(update(users).where(users.c.id == g.user['id'])
                           .values(password_hash=password_hash))
    start_session({'id': g.user['id'], 'password_hash': password_hash})
    flash("Mot de passe modifié. Vos autres appareils ont été déconnectés.")
    return redirect(url_for('accounts.settings'))


@bp.route('/compte/donnees')
@login_required
def export():
    """Everything stored about the user."""
    hidden = {'is_demo', 'password_hash', 'failed_logins', 'locked_until', 'user_id', 'id'}
    result = {}
    with users_engine.connect() as connection:
        for table in users_metadata.sorted_tables:
            owner = table.c.id if table is users else table.c.user_id
            rows = connection.execute(select(table).where(owner == g.user['id'])).mappings()
            result[table.name] = [
                {name: value.isoformat() if hasattr(value, 'isoformat') else value
                 for name, value in row.items() if name not in hidden} for row in rows]
    response = jsonify(result)
    response.headers['Content-Disposition'] = 'attachment; filename=foody-mes-donnees.json'
    return response


@bp.route('/compte/supprimer', methods=['POST'])
@login_required
def delete_account():
    if not g.user['is_demo'] and not password_is_right():
        return render_template('account.html', delete_error="Le mot de passe est incorrect."), 400
    with users_engine.begin() as connection:
        connection.execute(delete(users).where(users.c.id == g.user['id']))
    session.clear()
    flash("Votre espace et toutes ses données ont été supprimés.")
    return redirect(url_for('home'))
