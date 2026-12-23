"""Tests for DLX Solution website routes."""
import re
import time
from unittest.mock import patch

import pytest

from app import create_app
from app.services.contact_guard import issue_form_token, reset_rate_limits


@pytest.fixture
def app():
    """Create test app."""
    application = create_app()
    application.config["TESTING"] = True
    application.config["CONTACT_RATE_LIMIT"] = 5
    reset_rate_limits()
    yield application
    reset_rate_limits()


@pytest.fixture
def client(app):
    """Create test client."""
    with app.test_client() as test_client:
        yield test_client


def _form_token_from(html):
    match = re.search(r'name="form_token" value="([^"]+)"', html)
    assert match, "contact form token missing"
    return match.group(1)


def _aged_token(app, age_seconds=5):
    with app.app_context():
        return issue_form_token(issued_at=time.time() - age_seconds)


def _valid_payload(app, **overrides):
    data = {
        "email": "visitor@example.com",
        "subject": "Hello",
        "content": "I would like to talk.",
        "form_token": _aged_token(app),
        "website": "",
    }
    data.update(overrides)
    return data


def test_home_page(client):
    """Home page returns 200."""
    rv = client.get("/")
    assert rv.status_code == 200


def test_google_site_verification(client):
    """Google Search Console verification file is served at site root."""
    rv = client.get("/google8d1bdd1d66265dc4.html")
    assert rv.status_code == 200
    assert b"google-site-verification: google8d1bdd1d66265dc4.html" in rv.data


def test_about_page(client):
    """About page returns 200."""
    rv = client.get("/about")
    assert rv.status_code == 200


def test_services_page(client):
    """Services page returns 200."""
    rv = client.get("/services")
    assert rv.status_code == 200


def test_contact_page(client):
    """Contact page returns 200 and includes anti-spam fields."""
    rv = client.get("/contact")
    assert rv.status_code == 200
    html = rv.get_data(as_text=True)
    assert 'name="form_token"' in html
    assert 'name="website"' in html
    _form_token_from(html)


def test_login_page(client):
    """Login page returns 200 and links to Zoho."""
    rv = client.get("/login")
    assert rv.status_code == 200
    data = rv.get_data(as_text=True)
    assert "DLX Mail" in data


def test_language_switch(client):
    """Language query param works."""
    rv = client.get("/?lang=zh")
    assert rv.status_code == 200
    data = rv.get_data(as_text=True)
    assert "使命" in data or "首頁" in data or "我們的" in data


def test_french_language(client):
    """French language works."""
    rv = client.get("/?lang=fr")
    assert rv.status_code == 200
    data = rv.get_data(as_text=True)
    assert "Accueil" in data or "Contact" in data or "À propos" in data


@patch("app.routes.send_contact_email", return_value=True)
def test_contact_submit_success(mock_send, client, app):
    """A normal delayed submit sends the contact email."""
    rv = client.post("/contact", data=_valid_payload(app), follow_redirects=True)
    assert rv.status_code == 200
    mock_send.assert_called_once_with(
        "visitor@example.com", "Hello", "I would like to talk."
    )
    assert "Thank you! Your message has been sent." in rv.get_data(as_text=True)


@patch("app.routes.send_contact_email", return_value=True)
def test_contact_honeypot_blocks_bot(mock_send, client, app):
    """Filled honeypot looks successful but does not send email."""
    rv = client.post(
        "/contact",
        data=_valid_payload(app, website="https://spam.example"),
        follow_redirects=True,
    )
    assert rv.status_code == 200
    mock_send.assert_not_called()
    assert "Thank you! Your message has been sent." in rv.get_data(as_text=True)


@patch("app.routes.send_contact_email", return_value=True)
def test_contact_rejects_instant_submit(mock_send, client):
    """Submits faster than the minimum fill time are rejected."""
    page = client.get("/contact")
    token = _form_token_from(page.get_data(as_text=True))
    rv = client.post(
        "/contact",
        data={
            "email": "visitor@example.com",
            "subject": "Hello",
            "content": "Too fast",
            "form_token": token,
            "website": "",
        },
    )
    assert rv.status_code == 200
    mock_send.assert_not_called()
    assert "Please wait a few seconds" in rv.get_data(as_text=True)


@patch("app.routes.send_contact_email", return_value=True)
def test_contact_rate_limit(mock_send, client, app):
    """Repeated submits from the same client are rate limited."""
    for _ in range(5):
        rv = client.post("/contact", data=_valid_payload(app), follow_redirects=True)
        assert rv.status_code == 200

    rv = client.post("/contact", data=_valid_payload(app))
    assert rv.status_code == 200
    assert mock_send.call_count == 5
    assert "Too many messages were sent" in rv.get_data(as_text=True)
