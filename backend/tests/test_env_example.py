"""Every variable the API reads is documented in `.env.example` and cleaned in the tests.

A deployed service (Qovery) is configured from this list, so a setting missing here is a setting
nobody knows to set. Only names and placeholders are checked; no value is ever read from a real
environment.
"""

import re
import typing
from pathlib import Path

from pydantic import AliasChoices, SecretStr

from app.core.config import Settings
from tests.conftest import SETTING_VARS

ENV_EXAMPLE = Path(__file__).parents[2] / ".env.example"

# Read straight from the environment by `screening/`, outside `Settings`: the hosted model
# provider is chosen there, and it reuses the gateway variables rather than adding its own.
SCREENING_VARS = ("SCREENING_MODEL_PROVIDER",)


def env_names(field_name: str) -> tuple[str, ...]:
    alias = Settings.model_fields[field_name].validation_alias
    if isinstance(alias, AliasChoices):
        return tuple(str(choice).upper() for choice in alias.choices)
    return (field_name.upper(),)


def is_secret(field_name: str) -> bool:
    annotation = Settings.model_fields[field_name].annotation
    return SecretStr in (annotation, *typing.get_args(annotation))


def example_lines() -> dict[str, str]:
    """Maps each `NAME=value` line of `.env.example` to its (possibly empty) value."""
    found = {}
    for line in ENV_EXAMPLE.read_text().splitlines():
        match = re.fullmatch(r"([A-Z][A-Z0-9_]*)=(.*)", line.strip())
        if match:
            found[match.group(1)] = match.group(2)
    return found


def test_every_setting_is_cleaned_from_the_environment_by_the_tests():
    names = {name for field in Settings.model_fields for name in env_names(field)}
    assert names <= set(SETTING_VARS), sorted(names - set(SETTING_VARS))


def test_every_setting_is_listed_in_the_env_example():
    names = {name for field in Settings.model_fields for name in env_names(field)}
    missing = names - set(example_lines())
    # COMMIT_ID is only the fallback of BUILD; BUILD is the documented name.
    assert missing <= {"COMMIT_ID"}, sorted(missing)


def test_the_variables_screening_reads_are_listed_in_the_env_example():
    assert set(SCREENING_VARS) <= set(example_lines())


def test_a_secret_is_never_given_a_value_in_the_env_example():
    lines = example_lines()
    for field, info in Settings.model_fields.items():
        if is_secret(field):
            for name in env_names(field):
                assert lines.get(name, "") == "", (name, info.annotation)


def test_the_env_example_as_it_stands_is_a_valid_configuration(monkeypatch):
    # Copying the file to .env and starting the API must not fail on an empty placeholder.
    for name, value in example_lines().items():
        monkeypatch.setenv(name, value)
    settings = Settings()
    assert settings.telegram_dispatch == "dry_run"
    assert settings.internal_api_token is None
    assert settings.telegram_bot_username is None
