import logging
import pytest

from bot import _resolve_log_level


@pytest.mark.parametrize(
    "level_name, expected",
    [
        ("DEBUG", logging.DEBUG),
        ("INFO", logging.INFO),
        ("WARNING", logging.WARNING),
        ("ERROR", logging.ERROR),
        ("CRITICAL", logging.CRITICAL),
    ],
)
def test_resolve_log_level_valid(level_name, expected):
    assert _resolve_log_level(level_name) == expected


@pytest.mark.parametrize(
    "raw, expected",
    [
        (" debug ", logging.DEBUG),
        ("  warning\t", logging.WARNING),
        ("Info", logging.INFO),
        ("\nerror ", logging.ERROR),
    ],
)
def test_resolve_log_level_lowercase_and_padded(raw, expected):
    assert _resolve_log_level(raw) == expected


@pytest.mark.parametrize("raw", [None, "", "   "])
def test_resolve_log_level_missing_or_empty_env(monkeypatch, raw):
    if raw is None:
        monkeypatch.delenv("LOG_LEVEL", raising=False)
    else:
        monkeypatch.setenv("LOG_LEVEL", raw)

    assert _resolve_log_level() == logging.INFO


@pytest.mark.parametrize("raw", ["TRACE", "INVALID", "123", "WARN_ALL"])
def test_resolve_log_level_invalid_defaults_to_info(raw):
    assert _resolve_log_level(raw) == logging.INFO


def test_resolve_log_level_reads_env_when_arg_omitted(monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", " debug ")
    assert _resolve_log_level() == logging.DEBUG