"""CLOUDRUN.01–05: `scripts/cloud-run.sh <cert|prod> -- <command>` gives one command
the API URL and the service-role key of CERT or PROD (plan
budapest-listings-from-screenshots rev 3, Q8 A).

The pipeline opens its database client with SUPABASE_URL and SUPABASE_KEY. On the
computer that holds the local files of a listing (ADR-122) they name LOCAL, and no
service-role key of CERT or PROD is kept there. The script asks the Management API
for the key with the access token of the shared reader (`supabase-token.sh`), and
gives the URL and the key to the one command, in its environment only.

These tests put a stub `curl`, a link to this Python and a stub command on a PATH
that holds nothing else, as test_schema_fingerprint.py does. The stub `curl`
records its command line and its standard input, and gives a fixed answer. So the
tests show what the script sends and what the command gets, with no request.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "cloud-run.sh"
SERVICE_KEY = "SERVICE-ROLE-KEY-VALUE-9f3a"
ANON_KEY = "ANON-KEY-VALUE-1c2d"
DOTENV_TOKEN = "TOKEN-FROM-DOTENV-77aa"
ENV_TOKEN = "TOKEN-FROM-ENVIRONMENT-55bb"
CERT_REF = "certref0123456789ab"
PROD_REF = "prodref0123456789cd"
KEYS = (
    f'[{{"name": "anon", "api_key": "{ANON_KEY}"}}, '
    f'{{"name": "service_role", "api_key": "{SERVICE_KEY}"}}]'
)


def _stub(bin_dir: Path, name: str, body: str) -> None:
    """An executable that uses shell builtins only: the PATH holds nothing else."""
    path = bin_dir / name
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)


def _setup(tmp_path: Path, *, answer: str = KEYS, code: str = "200", exit_code: int = 0) -> Path:
    """The stubs, the .env of the test and the fixed answer of the stub curl."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "curl.answer").write_text(answer, encoding="utf-8")
    _stub(
        bin_dir,
        "curl",
        f'printf "%s\\n" "$*" > "{bin_dir / "curl.args"}"\n'
        f'while IFS= read -r line || [ -n "$line" ]; do printf "%s\\n" "$line" >> "{bin_dir / "curl.stdin"}"; done\n'
        f'while IFS= read -r line || [ -n "$line" ]; do printf "%s" "$line"; done < "{bin_dir / "curl.answer"}"\n'
        f'printf "\\n%s" "{code}"',
    )
    _stub(
        bin_dir,
        "show-env",
        f'printf "%s\\n%s\\n%s\\n" "$SUPABASE_URL" "$SUPABASE_KEY" "$*" > "{bin_dir / "command.seen"}"\n'
        f'echo "the command ran"\nexit {exit_code}',
    )
    (bin_dir / "python3").symlink_to(Path(sys.executable).resolve())
    (tmp_path / "test.env").write_text(f"SUPABASE_ACCESS_TOKEN={DOTENV_TOKEN}\n", encoding="utf-8")
    return bin_dir


def _run(
    tmp_path: Path, *args: str, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    bash = shutil.which("bash")
    assert bash
    base = {
        "PATH": str(tmp_path / "bin"),
        "SUPABASE_TOKEN_ENV_FILE": str(tmp_path / "test.env"),
        "SUPABASE_ACCESS_TOKEN": ENV_TOKEN,
        "SUPABASE_CERT_REF": CERT_REF,
        "SUPABASE_PROD_REF": PROD_REF,
    }
    return subprocess.run(
        [bash, str(SCRIPT), *args],
        env={**base, **(env or {})},
        capture_output=True,
        text=True,
        timeout=30,
    )


def _seen(tmp_path: Path) -> list[str]:
    return (tmp_path / "bin" / "command.seen").read_text(encoding="utf-8").splitlines()


@pytest.mark.parametrize(
    "args",
    [
        ("local", "--", "show-env"),
        ("staging", "--", "show-env"),
        ("", "--", "show-env"),
        ("cert", "show-env"),
        ("cert", "--"),
    ],
)
def test_CLOUDRUN_01_a_target_that_is_not_cert_or_prod_starts_nothing(
    tmp_path: Path, args: tuple[str, ...]
) -> None:
    """CLOUDRUN.01 a target that is not cert or prod, or no command after --, stops
    the script before a request and before the command."""
    _setup(tmp_path)
    run = _run(tmp_path, *args)
    assert run.returncode == 1
    assert "ERROR" in run.stderr
    assert "Usage: scripts/cloud-run.sh <cert|prod> -- <command>" in run.stderr
    assert not (tmp_path / "bin" / "curl.args").exists()
    assert not (tmp_path / "bin" / "command.seen").exists()


@pytest.mark.parametrize(
    ("target", "ref", "name"), [("cert", CERT_REF, "CERT"), ("prod", PROD_REF, "PROD")]
)
def test_CLOUDRUN_02_the_command_gets_the_url_and_the_service_role_key_of_the_project(
    tmp_path: Path, target: str, ref: str, name: str
) -> None:
    """CLOUDRUN.02 the script asks the Management API for the keys of the project,
    and the command gets the API URL of the project, the service-role key of the
    answer (not the anon key) and its own arguments. One line says the project."""
    _setup(tmp_path)
    run = _run(tmp_path, target, "--", "show-env", "--event-code", "PEW3ef-2026-2027")
    assert run.returncode == 0, run.stderr
    assert run.stdout.strip() == "the command ran"
    url, key, arguments = _seen(tmp_path)
    assert url == f"https://{ref}.supabase.co"
    assert key == SERVICE_KEY
    assert arguments == "--event-code PEW3ef-2026-2027"
    curl_args = (tmp_path / "bin" / "curl.args").read_text(encoding="utf-8")
    assert f"https://api.supabase.com/v1/projects/{ref}/api-keys" in curl_args
    assert f"cloud-run: {name} (project {ref[:6]}***)" in run.stderr


def test_CLOUDRUN_03_no_key_and_no_token_is_in_any_output_or_command_line(tmp_path: Path) -> None:
    """CLOUDRUN.03 the key and the token are in no output, also when the command
    fails, and the token is not on the command line of curl: the header goes on
    its standard input. The exit code is the exit code of the command."""
    _setup(tmp_path, exit_code=3)
    run = _run(tmp_path, "cert", "--", "show-env")
    assert run.returncode == 3
    for secret in (SERVICE_KEY, ANON_KEY, DOTENV_TOKEN, ENV_TOKEN):
        assert secret not in run.stdout
        assert secret not in run.stderr
    curl_args = (tmp_path / "bin" / "curl.args").read_text(encoding="utf-8")
    assert DOTENV_TOKEN not in curl_args
    assert "@-" in curl_args
    curl_stdin = (tmp_path / "bin" / "curl.stdin").read_text(encoding="utf-8")
    assert f"Authorization: Bearer {DOTENV_TOKEN}" in curl_stdin


@pytest.mark.parametrize(
    ("answer", "code", "message"),
    [
        ('{"message": "Unauthorized BODY-TEXT-41"}', "401", "HTTP 401"),
        ('{"message": "Forbidden BODY-TEXT-41"}', "403", "HTTP 403"),
        (f'[{{"name": "anon", "api_key": "{ANON_KEY}"}}]', "200", "no service-role key"),
        ("<html>BODY-TEXT-41</html>", "200", "no service-role key"),
    ],
)
def test_CLOUDRUN_04_a_refusal_of_the_management_api_starts_no_command(
    tmp_path: Path, answer: str, code: str, message: str
) -> None:
    """CLOUDRUN.04 a refusal of the Management API, or an answer with no
    service-role key, stops the script before the command. The message gives the
    status and the project, not the body of the answer."""
    _setup(tmp_path, answer=answer, code=code)
    run = _run(tmp_path, "cert", "--", "show-env")
    assert run.returncode == 1
    assert message in run.stderr
    assert "BODY-TEXT-41" not in run.stderr
    assert ANON_KEY not in run.stderr
    assert not (tmp_path / "bin" / "command.seen").exists()


def test_CLOUDRUN_05_the_token_comes_from_the_shared_reader_so_dotenv_wins(tmp_path: Path) -> None:
    """CLOUDRUN.05 the token is the answer of supabase-token.sh: the .env value wins
    over the environment (ENVTOKEN.*). With no token at all, nothing is sent."""
    _setup(tmp_path)
    run = _run(tmp_path, "cert", "--", "show-env")
    assert run.returncode == 0, run.stderr
    curl_stdin = (tmp_path / "bin" / "curl.stdin").read_text(encoding="utf-8")
    assert DOTENV_TOKEN in curl_stdin
    assert ENV_TOKEN not in curl_stdin

    (tmp_path / "bin" / "curl.args").unlink()
    (tmp_path / "bin" / "command.seen").unlink()
    run = _run(
        tmp_path,
        "cert",
        "--",
        "show-env",
        env={"SUPABASE_TOKEN_ENV_FILE": str(tmp_path / "no-such.env"), "SUPABASE_ACCESS_TOKEN": ""},
    )
    assert run.returncode == 1
    assert "SUPABASE_ACCESS_TOKEN not found" in run.stderr
    assert not (tmp_path / "bin" / "curl.args").exists()
    assert not (tmp_path / "bin" / "command.seen").exists()
