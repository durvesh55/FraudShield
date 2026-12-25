import pytest

from scripts import manage
from tests.conftest import PASSWORD, Api
from tests.integration.test_ingestion import txn


async def test_a_new_organization_can_sign_in_import_accounts_and_ingest(owner, http, acme, tmp_path):
    async with owner() as db:
        await manage.create_org(db, name="Example Bank", slug="example", timezone="Asia/Kolkata",
                                email="head@bank.example", full_name="Head Admin", password=PASSWORD)
    r = await http.post("/api/v1/auth/login", json={"email": "head@bank.example", "password": PASSWORD})
    assert r.status_code == 200 and r.json()["user"]["role"] == "org_admin"

    csv = tmp_path / "accounts.csv"
    csv.write_text("account_ref,holder_name,last4\nEX-1,First Holder,1234\nEX-2,Second Holder,9876\n")
    for expected in ((2, 0), (0, 2)):  # running it twice adds nothing
        async with owner() as db:
            assert await manage.import_accounts(db, slug="example", email="head@bank.example",
                                                rows=manage.read_accounts(csv)) == expected
    api = Api(http, r.json()["access_token"])
    acme.account_ref = "EX-1"
    out = await api.ok("POST", "/transactions", json=txn(acme, beneficiary_id=None))
    assert out["risk_level"] == "LOW"
    assert (await api.ok("GET", "/transactions/accounts"))["total"] == 2
    assert (await api.ok("GET", "/audit-logs/verify-chain"))["valid"] is True


async def test_accounts_go_only_to_an_organization_the_email_belongs_to(owner, acme, rival):
    async with owner() as db:
        with pytest.raises(SystemExit):
            await manage.import_accounts(db, slug="rival", email=acme.email("org_admin"), rows=[])


@pytest.mark.parametrize("line", ["EX-1,Name,12", "EX-1,,1234", ",Name,1234", "EX-1,Name,1234\nEX-1,Name,1234"])
def test_a_bad_row_stops_the_import(tmp_path, line):
    csv = tmp_path / "a.csv"
    csv.write_text(f"account_ref,holder_name,last4\n{line}\n")
    with pytest.raises(SystemExit):
        manage.read_accounts(csv)
