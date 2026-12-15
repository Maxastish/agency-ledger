"""API: вход, токены и разграничение ролей admin / accountant."""

from __future__ import annotations


def test_login_success_and_me(app_client, make_user):
    creds = make_user("admin")
    resp = app_client.post("/api/auth/login", data={"username": creds["email"], "password": creds["password"]})
    assert resp.status_code == 200
    body = resp.json()
    assert body["role"] == "admin" and body["access_token"] and body["refresh_token"]

    me = app_client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200 and me.json()["email"] == creds["email"]


def test_login_wrong_password_is_401(app_client, make_user):
    creds = make_user("admin")
    resp = app_client.post("/api/auth/login", data={"username": creds["email"], "password": "неверный"})
    assert resp.status_code == 401


def test_inactive_user_cannot_login(app_client, make_user, sync_engine):
    from sqlalchemy import text

    creds = make_user("accountant")
    with sync_engine.begin() as conn:
        conn.execute(text("update users set is_active = false where email = :e"), {"e": creds["email"]})
    resp = app_client.post("/api/auth/login", data={"username": creds["email"], "password": creds["password"]})
    assert resp.status_code == 401


def test_refresh_token_issues_new_pair(app_client, make_user):
    creds = make_user("admin")
    tokens = app_client.post(
        "/api/auth/login", data={"username": creds["email"], "password": creds["password"]}
    ).json()
    resp = app_client.post("/api/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert resp.status_code == 200 and resp.json()["access_token"]
    # access-токен как refresh не принимается
    bad = app_client.post("/api/auth/refresh", json={"refresh_token": tokens["access_token"]})
    assert bad.status_code in (400, 401)


def test_requests_without_token_are_rejected(app_client):
    for path in ("/api/employees/", "/api/payroll-entries/?period=2026-08-01", "/api/invoices/summary"):
        assert app_client.get(path).status_code in (401, 403), path


def test_accountant_cannot_use_admin_endpoints(app_client, accountant_headers):
    # управление пользователями, налоговыми ставками и запуск синхронизации — только admin
    assert app_client.get("/api/users/", headers=accountant_headers).status_code == 403
    assert app_client.post(
        "/api/tax-rules/", json={"employment_type": "ip", "tax_rate_pct": 6}, headers=accountant_headers
    ).status_code == 403
    assert app_client.post("/api/jira-sync/run", headers=accountant_headers).status_code == 403
    assert app_client.put(
        "/api/sync-settings/jira_hours", json={"auto_enabled": True}, headers=accountant_headers
    ).status_code == 403
    assert app_client.post("/api/invoices/sync", json={"full": False}, headers=accountant_headers).status_code == 403


def test_accountant_can_read_but_not_change_tax_rules(app_client, accountant_headers):
    assert app_client.get("/api/tax-rules/", headers=accountant_headers).status_code == 200


def test_admin_manages_users(app_client, admin_headers):
    created = app_client.post(
        "/api/users/",
        json={"email": "new.user@example.com", "full_name": "Новый", "role": "accountant", "password": "pass-12345"},
        headers=admin_headers,
    )
    assert created.status_code in (200, 201), created.text
    listing = app_client.get("/api/users/", headers=admin_headers).json()
    assert any(u["email"] == "new.user@example.com" for u in listing)
