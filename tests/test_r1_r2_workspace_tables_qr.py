"""R1 & R2 integration tests: multi-restaurant workspace, profile, tables, permanent QR, and analytics."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import io
import os
from pathlib import Path
import subprocess
import uuid
import zipfile

from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives.asymmetric import rsa
from dotenv import dotenv_values
from fastapi.testclient import TestClient
import fitz
import jwt
from PIL import Image
import pytest

from backend.app.api.main import create_app
from backend.app.auth.jwt_verifier import AuthenticationError, VerifiedTokenClaims
from backend.app.core.config import Settings
from backend.app.db.session import create_db_engine, create_session_factory
from backend.app.storage import LocalObjectStorage

_DOTENV = dotenv_values(".env") if os.path.exists(".env") else {}
TEST_DB_URL = os.getenv("TEST_DATABASE_URL") or _DOTENV.get("TEST_DATABASE_URL", "")
if TEST_DB_URL and "localhost" not in TEST_DB_URL and "127.0.0.1" not in TEST_DB_URL:
    if os.getenv("ALLOW_HOSTED_TEST_DB") != "1":
        raise RuntimeError(
            "Refusing to run integration tests against non-local database without ALLOW_HOSTED_TEST_DB=1."
        )

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL.startswith("postgresql"),
    reason="PostgreSQL TEST_DATABASE_URL not configured; skipping R1/R2 integration tests.",
)


class _TestVerifier:
    def __init__(self, public_key) -> None:
        self.public_key = public_key

    def verify(self, token: str) -> VerifiedTokenClaims:
        try:
            payload = jwt.decode(
                token,
                self.public_key,
                algorithms=["RS256"],
                audience="authenticated",
                issuer="https://test.supabase.co/auth/v1",
                options={"require": ["exp", "sub", "aud", "iss"]},
            )
        except jwt.InvalidTokenError as exc:
            raise AuthenticationError(str(exc)) from exc
        return VerifiedTokenClaims(
            user_id=uuid.UUID(payload["sub"]),
            email=payload.get("email"),
            role="authenticated",
            raw_claims=payload,
        )


def _mint(private_key, user_id: uuid.UUID, email: str) -> str:
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": str(user_id),
            "email": email,
            "role": "authenticated",
            "aud": "authenticated",
            "iss": "https://test.supabase.co/auth/v1",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(hours=1)).timestamp()),
        },
        private_key,
        algorithm="RS256",
    )


def _make_png_bytes(color: tuple[int, int, int] = (20, 90, 200)) -> bytes:
    img = Image.new("RGB", (64, 64), color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _decode_qr_with_jsqr(png_bytes: bytes, tmp_path: Path) -> str:
    qr_file = tmp_path / "qr_check.png"
    qr_file.write_bytes(png_bytes)
    script = (
        "const fs=require('fs'), {PNG}=require('pngjs'), jsQR=require('jsqr');"
        f"const png=PNG.sync.read(fs.readFileSync({str(qr_file)!r}));"
        "const code=jsQR(new Uint8ClampedArray(png.data), png.width, png.height);"
        "if(!code){process.exit(2);} process.stdout.write(code.data);"
    )
    proc = subprocess.run(
        ["node", "-e", script],
        cwd=str(Path("frontend").resolve()),
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout


@pytest.fixture(scope="module")
def r1_r2_env(tmp_path_factory):
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", TEST_DB_URL)
    command.upgrade(cfg, "head")

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    verifier = _TestVerifier(private_key.public_key())
    storage = LocalObjectStorage(root_dir=tmp_path_factory.mktemp("storage"))
    settings = Settings(database_url=TEST_DB_URL, palate_env="local", palate_enable_dev_auth=False)
    engine = create_db_engine(settings)
    session_factory = create_session_factory(engine)
    app = create_app(
        settings=settings,
        token_verifier=verifier,
        object_storage=storage,
        session_factory=session_factory,
    )
    with TestClient(app) as client:
        yield client, private_key
    engine.dispose()


def test_multi_restaurant_profile_assets_and_isolation(r1_r2_env):
    client, key = r1_r2_env
    owner_a_id = uuid.uuid4()
    owner_b_id = uuid.uuid4()
    tok_a = _mint(key, owner_a_id, f"owner-a-{owner_a_id.hex[:6]}@example.com")
    tok_b = _mint(key, owner_b_id, f"owner-b-{owner_b_id.hex[:6]}@example.com")
    hdr_a = {"Authorization": f"Bearer {tok_a}"}
    hdr_b = {"Authorization": f"Bearer {tok_b}"}

    slug1 = f"spice-garden-{uuid.uuid4().hex[:6]}"
    slug2 = f"coastal-bistro-{uuid.uuid4().hex[:6]}"

    r1 = client.post(
        "/api/v1/restaurants",
        headers=hdr_a,
        json={"name": "Spice Garden", "slug": slug1, "currency": "INR", "city": "Bengaluru", "country": "India"},
    )
    assert r1.status_code == 201
    rest1_id = r1.json()["id"]

    # Upgrade Owner A from Starter (1 restaurant) to Professional (5 restaurants) before adding a 2nd outlet.
    sub_a = client.get("/api/v1/subscription", headers=hdr_a).json()
    upg_a = client.patch(
        "/api/v1/subscription/plan",
        headers=hdr_a,
        json={"plan_code": "professional", "expected_version": sub_a["version"]},
    )
    assert upg_a.status_code == 200

    r2 = client.post(
        "/api/v1/restaurants",
        headers=hdr_a,
        json={"name": "Coastal Bistro", "slug": slug2, "currency": "INR", "city": "Mumbai"},
    )
    assert r2.status_code == 201

    # Owner A sees both restaurants with summary counts
    mine = client.get("/api/v1/restaurants", headers=hdr_a)
    assert mine.status_code == 200
    slugs = [x["slug"] for x in mine.json()]
    assert slug1 in slugs and slug2 in slugs

    # Update profile fields & upload logo
    upd = client.patch(
        f"/api/v1/restaurants/{rest1_id}",
        headers=hdr_a,
        json={
            "description": "Seasonal South Indian plates",
            "cuisine_types": ["South Indian", "Filter Coffee"],
            "operating_hours": {"Monday": "08:00 - 22:00"},
            "branding_metadata": {"primary_color": "#112233", "internal_note": "do-not-expose"},
        },
    )
    assert upd.status_code == 200
    assert upd.json()["cuisine_types"] == ["South Indian", "Filter Coffee"]

    # Public profile exposes only allowlisted branding keys
    pub_prof = client.get(f"/api/v1/public/restaurants/{slug1}")
    assert pub_prof.status_code == 200
    assert pub_prof.json()["branding_metadata"] == {"primary_color": "#112233"}
    assert "internal_note" not in pub_prof.json()["branding_metadata"]

    logo_up = client.post(
        f"/api/v1/restaurants/{rest1_id}/assets/logo",
        headers=hdr_a,
        files={"file": ("logo.png", _make_png_bytes(), "image/png")},
    )
    assert logo_up.status_code == 200
    assert logo_up.json()["logo_url"] == f"/api/v1/public/restaurants/{slug1}/assets/logo"

    # Public logo endpoint serves uploaded bytes
    pub_logo = client.get(f"/api/v1/public/restaurants/{slug1}/assets/logo")
    assert pub_logo.status_code == 200
    assert pub_logo.headers["content-type"] == "image/png"

    # Cross-tenant owner B is rejected
    assert client.get(f"/api/v1/restaurants/{rest1_id}", headers=hdr_b).status_code == 403
    assert client.get(f"/api/v1/restaurants/{rest1_id}/tables", headers=hdr_b).status_code == 403
    assert client.get(f"/api/v1/restaurants/{rest1_id}/analytics/summary", headers=hdr_b).status_code == 403


def test_tables_bulk_concurrency_qr_decoding_and_analytics(r1_r2_env, tmp_path):
    client, key = r1_r2_env
    owner_id = uuid.uuid4()
    tok = _mint(key, owner_id, f"qr-owner-{owner_id.hex[:6]}@example.com")
    hdr = {"Authorization": f"Bearer {tok}"}

    slug = f"qr-bistro-{uuid.uuid4().hex[:6]}"
    rest = client.post(
        "/api/v1/restaurants",
        headers=hdr,
        json={"name": "QR Bistro", "slug": slug, "currency": "INR"},
    ).json()
    rest_id = rest["id"]

    # Bulk create Table 01 .. Table 05
    bulk = client.post(
        f"/api/v1/restaurants/{rest_id}/tables/bulk",
        headers=hdr,
        json={"count": 5, "prefix": "Table", "starting_number": 1, "section": "Indoor", "capacity": 4},
    )
    assert bulk.status_code == 201
    tables = bulk.json()
    assert [t["name"] for t in tables] == ["Table 01", "Table 02", "Table 03", "Table 04", "Table 05"]
    t1 = tables[0]
    original_code = t1["public_code"]

    # Duplicate bulk range fails with 409
    dup_bulk = client.post(
        f"/api/v1/restaurants/{rest_id}/tables/bulk",
        headers=hdr,
        json={"count": 2, "prefix": "Table", "starting_number": 4, "section": "Indoor"},
    )
    assert dup_bulk.status_code == 409

    # Concurrent duplicate creation on same name: only 1 succeeds, other gets 409
    def _create_vip():
        return client.post(
            f"/api/v1/restaurants/{rest_id}/tables",
            headers=hdr,
            json={"name": "VIP 1", "section": "Rooftop"},
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(lambda _: _create_vip(), range(2)))
    assert sorted(statuses) == [201, 409]

    # Rename Table 01 -> Window 01: public_code remains immutable!
    renamed = client.patch(
        f"/api/v1/restaurants/{rest_id}/tables/{t1['id']}",
        headers=hdr,
        json={"name": "Window 01"},
    )
    assert renamed.status_code == 200
    assert renamed.json()["public_code"] == original_code

    # QR PNG generation + automated jsQR decoding verification
    base_url = "https://palate-staging.nayaklabs-ai.workers.dev"
    png_resp = client.get(
        f"/api/v1/restaurants/{rest_id}/qr/tables/{t1['id']}",
        headers=hdr,
        params={"format": "png", "base_url": base_url},
    )
    assert png_resp.status_code == 200
    assert png_resp.headers["content-type"] == "image/png"
    decoded = _decode_qr_with_jsqr(png_resp.content, tmp_path)
    assert decoded == f"{base_url}/m/{slug}?t={original_code}"

    # SVG generation
    svg_resp = client.get(
        f"/api/v1/restaurants/{rest_id}/qr/general",
        headers=hdr,
        params={"format": "svg", "base_url": base_url},
    )
    assert svg_resp.status_code == 200
    assert b"<svg" in svg_resp.content

    # Low-contrast QR rejected with 422
    bad_contrast = client.get(
        f"/api/v1/restaurants/{rest_id}/qr/general",
        headers=hdr,
        params={"format": "png", "fg_color": "#CCCCCC", "bg_color": "#FFFFFF"},
    )
    assert bad_contrast.status_code == 422

    # Bulk ZIP export
    zip_resp = client.post(
        f"/api/v1/restaurants/{rest_id}/qr/export-zip",
        headers=hdr,
        json={"include_general": True, "format": "png", "base_url": base_url},
    )
    assert zip_resp.status_code == 200
    with zipfile.ZipFile(io.BytesIO(zip_resp.content)) as zf:
        names = zf.namelist()
        assert len(names) >= 6  # general + 5 tables + VIP 1

    # Printable PDF table cards
    pdf_resp = client.post(
        f"/api/v1/restaurants/{rest_id}/qr/printable-pdf",
        headers=hdr,
        json={"include_general": True, "format": "pdf", "base_url": base_url},
    )
    assert pdf_resp.status_code == 200
    pdf_doc = fitz.open(stream=pdf_resp.content, filetype="pdf")
    assert pdf_doc.page_count >= 2
    pdf_doc.close()

    # Public table resolution & analytics attribution
    res_active = client.get(f"/api/v1/public/restaurants/{slug}/tables/{original_code}")
    assert res_active.status_code == 200
    assert res_active.json()["status"] == "active"
    assert res_active.json()["table_name"] == "Window 01"

    res_invalid = client.get(f"/api/v1/public/restaurants/{slug}/tables/tbl_doesnotexist")
    assert res_invalid.status_code == 200
    assert res_invalid.json()["status"] == "invalid"

    # Reject foreign/non-existent menu_id in analytics events
    bad_menu_ev = client.post(
        f"/api/v1/public/restaurants/{slug}/events",
        json={
            "event_type": "menu_view",
            "anonymous_session_id": "sess_alpha_1234",
            "menu_id": str(uuid.uuid4()),
        },
    )
    assert bad_menu_ev.status_code == 400

    # Record QR landings: duplicate same-session event is deduplicated server-side
    ev1 = client.post(
        f"/api/v1/public/restaurants/{slug}/events",
        json={"event_type": "qr_landing", "anonymous_session_id": "sess_alpha_1234", "table_public_code": original_code},
    )
    assert ev1.status_code == 201 and ev1.json()["recorded"] is True

    ev1_dup = client.post(
        f"/api/v1/public/restaurants/{slug}/events",
        json={"event_type": "qr_landing", "anonymous_session_id": "sess_alpha_1234", "table_public_code": original_code},
    )
    assert ev1_dup.status_code == 201 and ev1_dup.json()["recorded"] is False

    ev2 = client.post(
        f"/api/v1/public/restaurants/{slug}/events",
        json={"event_type": "qr_landing", "anonymous_session_id": "sess_beta_5678", "table_public_code": original_code},
    )
    assert ev2.status_code == 201 and ev2.json()["recorded"] is True

    # Archive Window 01 -> resolves archived, historical analytics preserved, new scans do NOT attribute to archived table!
    arch = client.post(f"/api/v1/restaurants/{rest_id}/tables/{t1['id']}/archive", headers=hdr)
    assert arch.status_code == 200
    assert arch.json()["is_archived"] is True

    res_arch = client.get(f"/api/v1/public/restaurants/{slug}/tables/{original_code}")
    assert res_arch.json()["status"] == "archived"

    ev_after_arch = client.post(
        f"/api/v1/public/restaurants/{slug}/events",
        json={"event_type": "qr_landing", "anonymous_session_id": "sess_gamma_9999", "table_public_code": original_code},
    )
    assert ev_after_arch.status_code == 201

    analytics = client.get(f"/api/v1/restaurants/{rest_id}/analytics/summary", headers=hdr)
    assert analytics.status_code == 200
    adata = analytics.json()
    assert adata["total_qr_visits"] == 3  # 2 attributed + 1 post-archive general
    assert adata["unique_sessions"] == 3
    win_row = next(r for r in adata["table_breakdown"] if r["table_public_code"] == original_code)
    assert win_row["is_archived"] is True
    assert win_row["qr_visits"] == 2
    assert win_row["unique_sessions"] == 2
