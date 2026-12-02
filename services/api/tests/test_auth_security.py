from conftest import API


def test_register_login_refresh_rotation_and_reuse_detection(client, register):
    s = register(email="rot@example.com")
    r = client.post(f"{API}/auth/login", json={"email": "rot@example.com", "password": "Passw0rdSecure"})
    assert r.status_code == 200
    refresh1 = r.json()["refresh_token"]
    r2 = client.post(f"{API}/auth/refresh", json={"refresh_token": refresh1})
    assert r2.status_code == 200
    # re-using the rotated token is treated as theft: rejected and all sessions revoked
    assert client.post(f"{API}/auth/refresh", json={"refresh_token": refresh1}).status_code == 401
    assert client.post(f"{API}/auth/refresh", json={"refresh_token": r2.json()["refresh_token"]}).status_code == 401
    assert s.get("/auth/me").status_code == 200  # access token still valid until expiry


def test_password_policy_and_duplicate(client, register):
    weak = client.post(f"{API}/auth/register", json={"email": "weak@example.com", "password": "alllowercase1",
                                                     "accept_terms": True})
    assert weak.status_code == 422
    register(email="dup@example.com")
    dup = client.post(f"{API}/auth/register", json={"email": "dup@example.com", "password": "Passw0rdSecure",
                                                    "accept_terms": True})
    assert dup.status_code == 409
    no_terms = client.post(f"{API}/auth/register", json={"email": "t@example.com", "password": "Passw0rdSecure",
                                                         "accept_terms": False})
    assert no_terms.status_code == 422


def test_lockout_after_failed_logins(client, register):
    register(email="lock@example.com")
    for _ in range(5):
        assert client.post(f"{API}/auth/login", json={"email": "lock@example.com", "password": "wrong"}).status_code == 401
    r = client.post(f"{API}/auth/login", json={"email": "lock@example.com", "password": "Passw0rdSecure"})
    assert r.status_code == 429


def test_mfa_totp_flow(client, register):
    from app.core import totp

    s = register(email="mfa@example.com")
    setup = s.post("/auth/mfa/setup").json()
    assert setup["otpauth_uri"].startswith("otpauth://totp/")
    assert s.post("/auth/mfa/enable", json={"code": "000000"}).status_code == 400
    assert s.post("/auth/mfa/enable", json={"code": totp.now_code(setup["secret"])}).status_code == 200
    r = client.post(f"{API}/auth/login", json={"email": "mfa@example.com", "password": "Passw0rdSecure"})
    assert r.status_code == 401 and r.json()["detail"]["error"] == "mfa_required"
    r = client.post(f"{API}/auth/login", json={"email": "mfa@example.com", "password": "Passw0rdSecure",
                                                "mfa_code": totp.now_code(setup["secret"])})
    assert r.status_code == 200


def test_unauthenticated_and_bad_token(client):
    assert client.get(f"{API}/models").status_code == 401
    assert client.get(f"{API}/models", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_api_key_auth(user, client):
    k = user.post("/api-keys", json={"name": "ci"}).json()
    assert k["key"].startswith("ims_")
    r = client.get(f"{API}/models", headers={"Authorization": f"Bearer {k['key']}"})
    assert r.status_code == 200
    user.delete(f"/api-keys/{k['id']}")
    assert client.get(f"{API}/models", headers={"Authorization": f"Bearer {k['key']}"}).status_code == 401


def test_security_headers(client):
    r = client.get("/health")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"


def test_upload_validation_rejects_non_images(user):
    r = user.post("/assets/uploads/image", files={"file": ("x.png", b"<?php echo 1; ?>", "image/png")},
                  data={"purpose": "edit"})
    assert r.status_code == 400
    gif = b"GIF89a\x01\x00\x01\x00\x00\x00\x00;"
    assert user.post("/assets/uploads/image", files={"file": ("x.gif", gif, "image/gif")},
                     data={"purpose": "edit"}).status_code in (400, 415)


def test_signed_file_urls(user, client):
    from conftest import png_bytes

    up = user.post("/assets/uploads/image", files={"file": ("a.png", png_bytes(), "image/png")},
                   data={"purpose": "edit"}).json()
    assert client.get(up["url"]).status_code == 200
    tampered = up["url"].replace("sig=", "sig=0")
    assert client.get(tampered).status_code == 403


def test_field_level_encryption_at_rest(user):
    from conftest import png_bytes
    from sqlalchemy import text

    from app.core.db import engine

    r = user.post("/identity/consents", data={"subject_name": "Jane Model", "subject_is_adult": "true",
                                              "scope": "Use of likeness for fashion catalogue imagery"},
                  files={"document": ("release.png", png_bytes(), "image/png")})
    assert r.status_code == 201
    with engine.connect() as c:
        raw = c.execute(text("SELECT subject_name FROM consent_records WHERE id = :i"),
                        {"i": r.json()["id"].replace("-", "")}).scalar()
    assert raw and "Jane" not in raw  # stored encrypted
    assert r.json()["subject_name"] == "Jane Model"
