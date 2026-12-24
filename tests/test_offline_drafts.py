"""Offline drafts: account scoping, queueing and shared-device safety."""

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "issues" / "static" / "issues"


def test_draft_storage_logic_in_node():
    script = """
const d = require(process.argv[1]);
const store = {m:{}, getItem(k){return this.m[k] ?? null},
  setItem(k,v){this.m[k]=v}, removeItem(k){delete this.m[k]},
  key(i){return Object.keys(this.m)[i]}, get length(){return Object.keys(this.m).length}};
const assert = require("assert");
assert(d.saveDraft(store, "user-a", {title: "Pothole", key: "k1", pending: true}));
assert.strictEqual(d.loadDraft(store, "user-a").pending, true);
assert.strictEqual(d.loadDraft(store, "user-b"), null, "other account sees nothing");
assert.strictEqual(d.loadDraft(store, ""), null, "signed out sees nothing");
assert.strictEqual(d.loadDraft(store, "user-a", Date.now() + 8*24*3600*1000), null);
d.saveDraft(store, "user-a", {title: "x"});
d.saveDraft(store, "user-b", {title: "y"});
assert.strictEqual(d.clearAllDrafts(store), 2);
assert.strictEqual(d.loadDraft(store, "user-a"), null);
console.log("ok");
"""
    result = subprocess.run(
        ["node", "-e", script, str(STATIC / "drafts.js")],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert "ok" in result.stdout


def test_report_page_wires_autosave_queue_and_logout_clear():
    citizen = (STATIC / "citizen.js").read_text()
    assert "loadDraft(localStorage, accountId)" in citizen
    assert "persistDraft(true)" in citizen  # offline queue marks pending
    assert 'addEventListener("online"' in citizen  # retry on reconnect
    assert '"Idempotency-Key": key' in citizen  # same key, never duplicates
    assert "clearAllDrafts(localStorage)" in citizen  # logout clears drafts
    assert "clearDraft(localStorage, accountId)" in citizen  # success clears


def test_templates_expose_draft_ui_and_account_scope():
    base = (ROOT / "issues/templates/issues/base.html").read_text()
    report = (ROOT / "issues/templates/issues/report.html").read_text()
    assert "data-account" in base
    assert "drafts.js" in base
    assert 'id="draft-notice"' in report
    assert 'id="discard-draft"' in report
    assert 'id="offline-notice"' in report


@pytest.mark.django_db
def test_report_page_includes_draft_assets(client):
    from accounts.models import User

    citizen = User.objects.create_user("resident@example.test")
    client.force_login(citizen)
    page = client.get("/report/")
    assert page.status_code == 200
    assert b"drafts.js" in page.content
    assert b"draft-notice" in page.content
    assert str(citizen.pk).encode() in page.content
