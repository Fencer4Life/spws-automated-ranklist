"""SQLBODY.01–08 (NFR-18): a script sends SQL to the Management API in a body file, never in a
command-line argument (plan deploy-sends-sql-in-a-file-plan-2026-12-20, E1 A).

Release run 50663428025 stopped in deploy-cert on a data migration of 614 KB:
`apply-migrations.sh` gave the SQL to `jq --arg` and the body to `curl -d`, each as
one argument, and Linux limits one argument to 128 KB. Five shell scripts send SQL
to `/database/query`. Each now has jq read a file (`--rawfile`), write the body into
a temporary file, and curl send that file (`--data-binary @file`). A trap removes
the temporary files.

These tests run a copy of the scripts in a temporary folder. A stub `curl` on the
front of the PATH writes its arguments and the file that `--data-binary @...` names,
and gives a fixed answer. A stub `jq` writes its arguments and starts the real jq.
No test sends a request. The large SQL has 1,300,000 bytes: above the Linux limit of
one argument (128 KB) and above the macOS limit of all arguments (1 MiB), so the old
scripts fail on both.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = (
    "apply-migrations.sh",
    "check-new-migrations.sh",
    "supabase-token.sh",
    "cloud-sql.sh",
    "seed-remote.sh",
    "schema-fingerprint.sh",
    "check-security-posture.sh",
)
MARKER = "-- SQLBODY-MARKER-7f3a9c-only-once"
TOKEN = "TOKEN-OF-THE-TEST-41aa"
CERT_REF = "certref0123456789ab"
PROD_REF = "prodref0123456789cd"
LARGE = 1_300_000
FINGERPRINT = "0123456789abcdef0123456789abcdef"
POSTURE_OK = json.dumps(
    [
        {
            "posture": {
                "rls_off": 0,
                "anon_write_tables": 0,
                "anon_alias_view": 0,
                "anon_default_acl": 0,
                "anon_extra_functions": "",
            }
        }
    ]
)

STUB_CURL = """\
import json, os, pathlib, sys
log = pathlib.Path(os.environ["STUB_DIR"])
n = len(list(log.glob("call-*.args.json")))
args = sys.argv[1:]
(log / f"call-{n}.args.json").write_text(json.dumps(args), encoding="utf-8")
for i, a in enumerate(args[:-1]):
    v = args[i + 1]
    if a == "--data-binary" and v.startswith("@"):
        (log / f"call-{n}.body").write_bytes(pathlib.Path(v[1:]).read_bytes())
        (log / f"call-{n}.bodypath").write_text(v[1:], encoding="utf-8")
    elif a in ("-d", "--data", "--data-raw", "--data-binary"):
        (log / f"call-{n}.body").write_text(v, encoding="utf-8")
code = "\\n" + os.environ.get("STUB_CODE", "200") if "-w" in args else ""
sys.stdout.write(os.environ.get("STUB_ANSWER", "[]") + code)
"""

STUB_JQ = """\
import json, os, pathlib, sys
with open(pathlib.Path(os.environ["STUB_DIR"]) / "jq.args.jsonl", "a", encoding="utf-8") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
os.execv({real!r}, [{real!r}] + sys.argv[1:])
"""


def _large_sql(first_line: str = "SELECT 1;", *, size: int = LARGE) -> str:
    """SQL of `size` characters or more: Polish letters, quotes, backslashes, `$`,
    line breaks, and the marker line once. It ends without a line break."""
    row = (
        "INSERT INTO t VALUES ('Klub Szermierczy „Łódź” – O''Brien', "
        "'C:\\\\ścieżka\\\\', '$1 \"cudzysłów\"', E'tab\\t');\n"
    )
    body = row * (size // len(row) + 1)
    return f"{first_line}\n{MARKER}\n{body}SELECT 2;"


def _tree(tmp_path: Path) -> Path:
    """A copy of the scripts, the stubs, a TMPDIR and an empty stub folder."""
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    (repo / "supabase" / "migrations").mkdir(parents=True)
    for name in SCRIPTS:
        shutil.copy2(ROOT / "scripts" / name, repo / "scripts" / name)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    real_jq = shutil.which("jq")
    assert real_jq, "the tests need jq"
    for name, text in (("curl", STUB_CURL), ("jq", STUB_JQ.format(real=real_jq))):
        path = bin_dir / name
        path.write_text(f"#!{sys.executable}\n{text}", encoding="utf-8")
        path.chmod(0o755)
    (tmp_path / "stub").mkdir()
    (tmp_path / "tmpdir").mkdir()
    return repo


def _run(
    tmp_path: Path,
    script: str,
    *args: str,
    stdin: str | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    bash = shutil.which("bash")
    assert bash
    base = {
        "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "TMPDIR": str(tmp_path / "tmpdir"),
        "STUB_DIR": str(tmp_path / "stub"),
        "SUPABASE_TOKEN_ENV_FILE": str(tmp_path / "no-such.env"),
        "SUPABASE_ACCESS_TOKEN": TOKEN,
        "SUPABASE_CERT_REF": CERT_REF,
        "SUPABASE_PROD_REF": PROD_REF,
        "SUPABASE_REF": CERT_REF,
    }
    repo = tmp_path / "repo"
    return subprocess.run(
        [bash, str(repo / "scripts" / script), *args],
        cwd=repo,
        env={**base, **(env or {})},
        input=stdin,
        capture_output=True,
        text=True,
        timeout=120,
    )


def _calls(tmp_path: Path) -> list[list[str]]:
    stub = tmp_path / "stub"
    count = len(list(stub.glob("call-*.args.json")))
    return [
        json.loads((stub / f"call-{n}.args.json").read_text(encoding="utf-8")) for n in range(count)
    ]


def _body_query(tmp_path: Path, n: int) -> str:
    """The `query` of the body that curl call `n` sent ("" when it sent none)."""
    path = tmp_path / "stub" / f"call-{n}.body"
    assert path.exists(), f"curl call {n} sent no body"
    text = path.read_text(encoding="utf-8")
    assert text.strip(), f"curl call {n} sent an empty body"
    query = json.loads(text).get("query")
    assert isinstance(query, str), f"curl call {n} sent a body with no query"
    return query


def _no_argument_holds(tmp_path: Path, needle: str) -> None:
    """No argument of a curl call and no argument of a jq call holds `needle`."""
    for args in _calls(tmp_path):
        assert not any(needle in a for a in args), "a curl argument holds the SQL"
    jq_log = tmp_path / "stub" / "jq.args.jsonl"
    if jq_log.exists():
        for line in jq_log.read_text(encoding="utf-8").splitlines():
            args: list[str] = json.loads(line)
            assert not any(needle in a for a in args), "a jq argument holds the SQL"


def _sends_the_body_file(tmp_path: Path, n: int) -> None:
    args = _calls(tmp_path)[n]
    assert "--data-binary" in args, f"curl call {n} got no --data-binary"
    value = args[args.index("--data-binary") + 1]
    assert value.startswith("@"), f"curl call {n} got the body itself, not a file"
    assert not any(a in ("-d", "--data", "--data-raw") for a in args)


def _migration(tmp_path: Path, sql: str) -> Path:
    repo = tmp_path / "repo"
    path = repo / "supabase" / "migrations" / "20990101000001_large_data.sql"
    path.write_text(sql + "\n", encoding="utf-8")
    (repo / "deployed_migrations.json").write_text(
        json.dumps({"cert": {"applied": []}, "prod": {"applied": []}}), encoding="utf-8"
    )
    stub_fp = repo / "scripts" / "schema-fingerprint.sh"
    stub_fp.write_text(f"#!/usr/bin/env bash\necho {FINGERPRINT}\n", encoding="utf-8")
    stub_fp.chmod(0o755)
    return path


def test_SQLBODY_01_apply_migrations_sends_a_large_migration_byte_for_byte(
    tmp_path: Path,
) -> None:
    """SQLBODY.01 with a migration of 1,300,000 bytes, the body that curl sends is
    JSON, and its query is the migration file byte for byte. The script exits 0 and
    names the migration in applied_migrations."""
    _tree(tmp_path)
    migration = _migration(tmp_path, _large_sql())
    run = _run(tmp_path, "apply-migrations.sh", "cert", FINGERPRINT)
    assert run.returncode == 0, run.stderr[-2000:]
    assert _body_query(tmp_path, 0) == migration.read_text(encoding="utf-8")
    assert 'applied_migrations=["20990101000001_large_data.sql"]' in run.stdout


def test_SQLBODY_02_apply_migrations_puts_no_sql_in_an_argument(tmp_path: Path) -> None:
    """SQLBODY.02 no argument of curl and no argument of jq holds the SQL. curl gets
    --data-binary @<file>."""
    _tree(tmp_path)
    _migration(tmp_path, _large_sql())
    run = _run(tmp_path, "apply-migrations.sh", "cert", FINGERPRINT)
    assert run.returncode == 0, run.stderr[-2000:]
    _no_argument_holds(tmp_path, MARKER)
    _sends_the_body_file(tmp_path, 0)


@pytest.mark.parametrize(("code", "exit_code"), [("200", 0), ("400", 1)])
def test_SQLBODY_03_apply_migrations_removes_its_body_file(
    tmp_path: Path, code: str, exit_code: int
) -> None:
    """SQLBODY.03 the body file that curl names is in TMPDIR, and it does not exist
    after the run: after exit 0 and after exit 1 (HTTP 400). After exit 1 the script
    names the migrations that it applied before."""
    _tree(tmp_path)
    _migration(tmp_path, _large_sql())
    run = _run(tmp_path, "apply-migrations.sh", "cert", FINGERPRINT, env={"STUB_CODE": code})
    assert run.returncode == exit_code, run.stderr[-2000:]
    body_path = Path((tmp_path / "stub" / "call-0.bodypath").read_text(encoding="utf-8"))
    assert body_path.resolve().parent == (tmp_path / "tmpdir").resolve()
    assert not body_path.exists()
    assert list((tmp_path / "tmpdir").iterdir()) == []
    if exit_code:
        assert "Applied before failure: none" in run.stderr


def test_SQLBODY_04_cloud_sql_sends_a_large_sql_from_stdin(tmp_path: Path) -> None:
    """SQLBODY.04 with 1,300,000 bytes of SQL on stdin, the body query is the SQL.
    No argument holds the SQL, and TMPDIR is empty after the run."""
    _tree(tmp_path)
    sql = _large_sql("SELECT 'stdin' AS a;")
    run = _run(tmp_path, "cloud-sql.sh", "cert", stdin=sql)
    assert run.returncode == 0, run.stderr[-2000:]
    assert _body_query(tmp_path, 0) == sql
    _no_argument_holds(tmp_path, MARKER)
    _sends_the_body_file(tmp_path, 0)
    assert list((tmp_path / "tmpdir").iterdir()) == []


def test_SQLBODY_05_cloud_sql_sends_the_sql_of_its_argument_and_keeps_its_gate(
    tmp_path: Path,
) -> None:
    """SQLBODY.05 a short SQL in $2 goes into the body file. A statement that is not
    a SELECT still stops at the confirmation gate (exit 2), and curl does not start."""
    _tree(tmp_path)
    sql = "SELECT count(*) FROM tbl_registration WHERE txt_name = 'Łódź \"x\" $1';"
    run = _run(tmp_path, "cloud-sql.sh", "prod", sql)
    assert run.returncode == 0, run.stderr[-2000:]
    assert _body_query(tmp_path, 0) == sql
    _sends_the_body_file(tmp_path, 0)
    assert f"/v1/projects/{PROD_REF}/database/query" in " ".join(_calls(tmp_path)[0])

    gate = tmp_path / "gate"
    gate.mkdir()
    _tree(gate)
    run = _run(gate, "cloud-sql.sh", "cert", "DELETE FROM tbl_registration WHERE id = 0;")
    assert run.returncode == 2
    assert "CLOUD_SQL_CONFIRM=yes" in run.stderr
    assert _calls(gate) == []


def test_SQLBODY_06_seed_remote_sends_a_large_seed_file_byte_for_byte(
    tmp_path: Path,
) -> None:
    """SQLBODY.06 with a seed file of 1,300,000 bytes, the second body (after the
    TRUNCATE) is the seed file byte for byte, and no argument holds the SQL."""
    repo = _tree(tmp_path)
    seed = repo / "supabase" / "seed_prod_latest.sql"
    seed.write_text(_large_sql("BEGIN;") + "\n", encoding="utf-8")
    run = _run(tmp_path, "seed-remote.sh", env={"SUPABASE_REF": CERT_REF})
    assert run.returncode == 0, run.stderr[-2000:]
    assert "TRUNCATE TABLE" in _body_query(tmp_path, 0)
    assert _body_query(tmp_path, 1) == seed.read_text(encoding="utf-8")
    _no_argument_holds(tmp_path, MARKER)
    for n in range(len(_calls(tmp_path))):
        _sends_the_body_file(tmp_path, n)
    assert list((tmp_path / "tmpdir").iterdir()) == []


@pytest.mark.parametrize(
    ("script", "args", "answer", "in_query", "in_output"),
    [
        (
            "schema-fingerprint.sh",
            ("cloud", CERT_REF),
            json.dumps([{"schema_fingerprint": FINGERPRINT}]),
            "AS schema_fingerprint",
            FINGERPRINT,
        ),
        (
            "check-security-posture.sh",
            (CERT_REF, "CERT"),
            POSTURE_OK,
            "AS posture",
            "Security posture OK",
        ),
    ],
)
def test_SQLBODY_07_the_scripts_with_fixed_sql_send_a_body_file(
    tmp_path: Path,
    script: str,
    args: tuple[str, ...],
    answer: str,
    in_query: str,
    in_output: str,
) -> None:
    """SQLBODY.07 the fingerprint script (cloud mode) and the posture script send
    their fixed SQL in a body file, and read the fixed answer as before."""
    _tree(tmp_path)
    run = _run(tmp_path, script, *args, env={"STUB_ANSWER": answer})
    assert run.returncode == 0, run.stdout[-2000:] + run.stderr[-2000:]
    assert in_query in _body_query(tmp_path, 0)
    _sends_the_body_file(tmp_path, 0)
    assert in_output in run.stdout
    assert list((tmp_path / "tmpdir").iterdir()) == []


def test_SQLBODY_08_no_script_puts_sql_for_the_management_api_in_an_argument() -> None:
    """SQLBODY.08 no script in scripts/ that names database/query gives jq the SQL
    with --arg q, or gives curl the body with -d "$..." or --data "$...". A new
    script with the old pattern fails here."""
    pattern = re.compile(r'--arg q\b|(?:^|\s)-d "\$|--data(?:-raw|-binary)? "\$')
    offenders: list[str] = []
    for path in sorted((ROOT / "scripts").rglob("*.sh")):
        text = path.read_text(encoding="utf-8")
        if "database/query" not in text:
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            if pattern.search(line):
                offenders.append(f"{path.relative_to(ROOT)}:{number}: {line.strip()}")
    assert offenders == [], "\n".join(offenders)
