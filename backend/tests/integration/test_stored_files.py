"""Evidence and models on a host whose disk is wiped at every restart (FS_FILE_STORE=database)."""

import shutil

import pytest
from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import tenant_session
from app.ml import inference, training
from tests.integration.test_cases import PDF, upload
from tests.integration.test_ingestion import txn


@pytest.fixture(autouse=True)
def database_store(monkeypatch):
    monkeypatch.setattr(get_settings(), "file_store", "database")


def restart():
    """What such a host does: the files and everything in memory are gone."""
    shutil.rmtree(get_settings().data_dir)
    inference._cache.clear()


async def evidence(api):
    inc = await api.ok("POST", "/incidents", json={"title": "Case"})
    return (await upload(api, inc["id"])).json()["id"]


async def test_evidence_survives_a_restart(sign_in, acme):
    api = await sign_in(acme)
    e = await evidence(api)
    restart()
    assert (await api("GET", f"/evidence/{e}/download")).content == PDF
    assert (await api.ok("POST", f"/evidence/{e}/verify"))["verification_status"] == "verified"


async def test_a_changed_copy_is_not_restored(sign_in, acme, owner):
    api = await sign_in(acme)
    e = await evidence(api)
    restart()
    async with owner() as db:
        db.sync_session.info["org_id"] = acme.org_id
        await db.execute(text("UPDATE stored_files SET content = content || 'x'::bytea"))
        await db.commit()
    assert (await api.ok("POST", f"/evidence/{e}/verify"))["verification_status"] == "missing"
    assert (await api("GET", f"/evidence/{e}/download")).status_code == 409


async def test_a_changed_file_on_disk_is_reported_and_not_replaced(sign_in, acme):
    api = await sign_in(acme)
    e = await evidence(api)
    next(p for p in get_settings().evidence_dir.rglob("*") if p.is_file()).write_bytes(b"tampered")
    assert (await api.ok("POST", f"/evidence/{e}/verify"))["verification_status"] == "mismatch"


async def test_copies_belong_to_one_organization_and_cannot_be_changed_by_the_app(sign_in, acme, rival):
    await evidence(await sign_in(acme))
    async with tenant_session(rival.org_id) as db:
        assert await db.scalar(text("SELECT count(*) FROM stored_files")) == 0
    async with tenant_session(acme.org_id) as db:
        assert await db.scalar(text("SELECT count(*) FROM stored_files")) == 1
        with pytest.raises(Exception, match="permission denied"):
            await db.execute(text("UPDATE stored_files SET signature = ''"))


async def test_an_active_model_survives_a_restart(sign_in, acme, monkeypatch):
    mgr = await sign_in(acme, "security_manager")
    monkeypatch.setattr(training, "MIN_ROWS", 10)
    for i in range(12):
        await mgr.ok("POST", "/transactions", json=txn(acme, f"m{i}", 2000 - i * 90))
    m = await mgr.ok("POST", "/fraud/models/train", json={})
    await mgr.ok("POST", f"/fraud/models/{m['id']}/activate")
    restart()
    out = await mgr.ok("POST", "/transactions", json=txn(acme, "after", 0))
    assert (await mgr.ok("GET", f"/transactions/{out['id']}"))["assessment"]["model_score"] is not None
