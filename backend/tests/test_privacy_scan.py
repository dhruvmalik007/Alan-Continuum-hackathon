"""A scripted privacy scan, replayed by CI with the rest of the suite.

It replaces a manual grep: no speech, chat identity, credential or clinical free text may be
added to the database, the logs or the repository without a test failing and a person deciding.
The expected sets below are the current, reviewed answer; to change one, say why in the pull
request.
"""

import ast
import os
import re
from pathlib import Path

from sqlalchemy import Text

from app.core.logging import EXTRA_FIELDS
from app.models import Base

REPO = Path(__file__).parents[2]
APP = REPO / "backend" / "app"

# --- database -----------------------------------------------------------------------------

# Nothing here may be a column name or contain one as a fragment.
FORBIDDEN_COLUMN_FRAGMENTS = (
    "transcript",
    "utterance",
    "audio",
    "speech",
    "prompt",
    "password",
    "secret",
    "api_key",
    "bot_token",
    "access_token",
    "raw_",
)

# Chat identifiers: the dispatcher's binding, and the invitation that records which chat used it.
CHAT_IDENTIFIER_COLUMNS = {
    ("telegram_chat_bindings", "chat_id"),
    ("telegram_invitations", "used_by_chat_id"),
}

# Free text and JSON payload columns. The two notes tables only hold invented text (a CHECK on
# `intake_notes.synthetic`), the policy is not about a person, and the handoff is a reviewed
# structure (see `docs/ARCHITECTURE.md`).
FREE_TEXT_COLUMNS = {
    ("intake_notes", "text"),
    ("note_passages", "text"),
    ("policy_passages", "text"),
    ("voice_handoffs", "payload"),
    ("medications", "strength_text"),
}
FREE_TEXT_NAMES = ("text", "body", "content", "message", "note", "payload", "comment")


def all_columns():
    for table in Base.metadata.sorted_tables:
        for column in table.columns:
            yield table.name, column


# A quality label of the speech-to-text step (a CHECK restricts it to a short list of values),
# not the speech itself.
QUALITY_LABELS = {("voice_events", "transcription_quality")}


def test_no_column_is_named_for_speech_prompts_or_credentials():
    found = [
        (table, column.name)
        for table, column in all_columns()
        if any(fragment in column.name for fragment in FORBIDDEN_COLUMN_FRAGMENTS)
        and (table, column.name) not in QUALITY_LABELS
    ]
    assert found == []


def test_a_token_is_only_ever_stored_as_a_hash():
    found = [
        (table, column.name)
        for table, column in all_columns()
        if "token" in column.name and not column.name.endswith("_hash")
    ]
    assert found == []


def test_chat_identifiers_live_in_exactly_the_reviewed_columns():
    found = {
        (table, column.name)
        for table, column in all_columns()
        if "chat_id" in column.name or column.name == "telegram_id"
    }
    assert found == CHAT_IDENTIFIER_COLUMNS


def test_free_text_columns_are_exactly_the_reviewed_ones():
    found = {
        (table, column.name)
        for table, column in all_columns()
        if isinstance(column.type, Text)
        or any(name == column.name or column.name.endswith(f"_{name}") for name in FREE_TEXT_NAMES)
    }
    # A Text column may be an identifier or a key (`dedupe_key`): only free-text names count.
    found = {
        pair
        for pair in found
        if any(pair[1] == name or pair[1].endswith(f"_{name}") for name in FREE_TEXT_NAMES)
    }
    assert found == FREE_TEXT_COLUMNS


def test_the_notes_tables_can_only_hold_invented_text():
    notes = Base.metadata.tables["intake_notes"]
    assert any(
        "synthetic" in str(constraint.sqltext)
        for constraint in notes.constraints
        if hasattr(constraint, "sqltext")
    )


# --- logs ---------------------------------------------------------------------------------

LOGGER_NAMES = {"log", "logger"}
LOG_METHODS = {"debug", "info", "warning", "error", "critical", "exception", "log"}


def is_exception_type_name(node: ast.AST) -> bool:
    """`type(exc).__name__`: the class of an exception, never its message."""
    return (
        isinstance(node, ast.Attribute)
        and node.attr == "__name__"
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Name)
        and node.value.func.id == "type"
    )


def log_calls():
    for path in sorted(APP.rglob("*.py")):
        tree = ast.parse(path.read_text(), filename=str(path))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id in LOGGER_NAMES
                and node.func.attr in LOG_METHODS
            ):
                yield path.relative_to(REPO), node


def log_problems(path: Path, call: ast.Call) -> list[str]:
    where = f"{path}:{call.lineno}"
    problems = []
    if call.func.attr == "exception":
        problems.append(f"{where}: log.exception writes the exception message and a traceback")
    message_at = 1 if call.func.attr == "log" else 0
    message = call.args[message_at] if len(call.args) > message_at else None
    if not (isinstance(message, ast.Constant) and isinstance(message.value, str)):
        problems.append(f"{where}: the message must be a literal string, not built from data")
    for argument in call.args[message_at + 1 :]:
        if not is_exception_type_name(argument):
            problems.append(f"{where}: only type(exc).__name__ may be a log argument")
    for keyword in call.keywords:
        if keyword.arg != "extra":
            problems.append(f"{where}: unexpected log keyword {keyword.arg!r}")
        elif not isinstance(keyword.value, ast.Dict):
            problems.append(f"{where}: extra must be a literal dict")
        else:
            for key, value in zip(keyword.value.keys, keyword.value.values, strict=True):
                if not (isinstance(key, ast.Constant) and key.value in EXTRA_FIELDS):
                    problems.append(f"{where}: extra key outside EXTRA_FIELDS")
                elif key.value == "error" and not (
                    is_exception_type_name(value) or isinstance(value, ast.Constant)
                ):
                    problems.append(f"{where}: the error field holds a type name or a code")
    return problems


def test_the_scan_finds_the_log_calls_it_is_meant_to_check():
    assert sum(1 for _ in log_calls()) >= 8


def test_every_log_call_is_a_literal_message_with_only_safe_fields():
    problems = [problem for path, call in log_calls() for problem in log_problems(path, call)]
    assert problems == []


def test_a_log_call_that_quotes_data_is_caught():
    for source in (
        'log.info(f"sent to {chat}")',
        'log.warning("failed: %s", str(exc))',
        'log.error("bad", extra={"body": body})',
        'log.exception("boom")',
        'log.info("x", exc_info=True)',
    ):
        call = ast.parse(source).body[0].value
        assert log_problems(Path("x.py"), call), source


def test_the_app_never_prints():
    printing = [
        f"{path.relative_to(REPO)}:{node.lineno}"
        for path in sorted(APP.rglob("*.py"))
        for node in ast.walk(ast.parse(path.read_text()))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "print"
    ]
    assert printing == []


# --- repository ---------------------------------------------------------------------------

SKIPPED_DIRECTORIES = {
    ".git",
    ".claude",
    ".idea",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".expo",
    "dist",
    "build",
}
SKIPPED_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".zip", ".lock", ".woff2"}
SECRET_SHAPES = {
    "a Telegram bot token": re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b"),
    "an AWS access key id": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "an API key": re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    "a private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "a database URL with a real-looking password": re.compile(
        # `hunter2` is the made-up password of the tests that check a URL is never echoed.
        r"postgres(?:ql)?(?:\+\w+)?://[^:/\s'\"]+:(?!test\b|test-only\b|password\b|hunter2\b"
        r"|\*|<|\$|\{|%)[^@\s'\"]{6,}@(?!localhost\b|127\.0\.0\.1)"
    ),
}


def repository_files():
    for directory, names, files in os.walk(REPO):
        names[:] = [name for name in names if name not in SKIPPED_DIRECTORIES]
        for file in files:
            path = Path(directory) / file
            # `*.local.md` notes are not versioned (see .gitignore).
            if path.suffix in SKIPPED_SUFFIXES or file.endswith(".local.md"):
                continue
            if path.stat().st_size < 2_000_000:
                yield path


def secret_hits(text: str) -> list[str]:
    return [label for label, shape in SECRET_SHAPES.items() if shape.search(text)]


def test_no_secret_shaped_string_is_committed():
    hits = [
        f"{path.relative_to(REPO)}: {label}"
        for path in repository_files()
        for label in secret_hits(path.read_text(errors="ignore"))
    ]
    assert hits == []


def test_the_secret_shapes_do_catch_a_leaked_value():
    assert secret_hits("TELEGRAM_BOT_TOKEN=" + "1234567890:" + "A" * 35)
    assert secret_hits("key AKIA" + "ABCDEFGHIJKLMNOP")
    assert secret_hits("postgresql://app:" + "S3cr3tValue99" + "@db.example.com/continuum")
    assert not secret_hits("postgresql+psycopg://postgres:test@127.0.0.1:5432/enrollment_test")
