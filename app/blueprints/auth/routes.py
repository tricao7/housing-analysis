"""Email/password and optional Google OAuth sign-in flows."""

from urllib.parse import urljoin, urlparse

from authlib.integrations.flask_client import OAuth
from flask import current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_user, logout_user

from app.blueprints.auth import bp
from app.blueprints.auth.forms import LoginForm, RegistrationForm
from app.extensions import db
from app.models import OAuthIdentity, User

oauth = OAuth()


def _safe_next_url() -> str | None:
    target = request.values.get("next")
    if not target:
        return None
    host_url = urlparse(request.host_url)
    target_url = urlparse(urljoin(request.host_url, target))
    return target if target_url.scheme == host_url.scheme and target_url.netloc == host_url.netloc else None


@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))
    form = RegistrationForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        if db.session.scalar(db.select(User).where(User.email == email)):
            form.email.errors.append("An account with that email already exists.")
        else:
            user = User(email=email, display_name=form.display_name.data.strip())
            user.set_password(form.password.data)
            db.session.add(user)
            db.session.commit()
            session.clear()
            login_user(user)
            return redirect(url_for("dashboard.index"))
    return render_template("auth/register.html", form=form)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))
    form = LoginForm()
    if form.validate_on_submit():
        user = db.session.scalar(db.select(User).where(User.email == form.email.data.strip().lower()))
        if user is None or not user.check_password(form.password.data):
            form.password.errors.append("Email or password is incorrect.")
        else:
            # Flask signs the whole session into a cookie rather than rotating a server-side
            # session identifier. Clear anonymous state before attaching a private workspace.
            session.clear()
            login_user(user)
            return redirect(_safe_next_url() or url_for("dashboard.index"))
    return render_template("auth/login.html", form=form, google_enabled=_google_enabled())


@bp.post("/logout")
def logout():
    logout_user()
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("auth.login"))


def _google_enabled() -> bool:
    return bool(current_app.config["GOOGLE_CLIENT_ID"] and current_app.config["GOOGLE_CLIENT_SECRET"])


def _google_client():
    if not _google_enabled():
        return None
    return oauth.register(
        name="google",
        client_id=current_app.config["GOOGLE_CLIENT_ID"],
        client_secret=current_app.config["GOOGLE_CLIENT_SECRET"],
        server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
        client_kwargs={"scope": "openid email profile"},
    )


@bp.get("/google")
def google_login():
    client = _google_client()
    if client is None:
        flash("Google sign-in has not been configured.", "error")
        return redirect(url_for("auth.login"))
    return client.authorize_redirect(url_for("auth.google_callback", _external=True))


@bp.get("/google/callback")
def google_callback():
    client = _google_client()
    if client is None:
        return redirect(url_for("auth.login"))
    token = client.authorize_access_token()
    claims = token.get("userinfo") or client.parse_id_token(token)
    if not claims.get("email_verified") or not claims.get("email") or not claims.get("sub"):
        flash("Google did not return a verified email address.", "error")
        return redirect(url_for("auth.login"))
    identity = db.session.scalar(db.select(OAuthIdentity).where(
        OAuthIdentity.provider == "google", OAuthIdentity.provider_user_id == claims["sub"]
    ))
    if identity:
        user = identity.user
    else:
        email = claims["email"].lower()
        user = db.session.scalar(db.select(User).where(User.email == email))
        if user is None:
            user = User(email=email, display_name=claims.get("name"))
            db.session.add(user)
            db.session.flush()
        db.session.add(OAuthIdentity(user_id=user.id, provider="google", provider_user_id=claims["sub"]))
        db.session.commit()
    session.clear()
    login_user(user)
    return redirect(url_for("dashboard.index"))
