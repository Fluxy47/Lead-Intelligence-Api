import pytest
from dotenv import dotenv_values

from scripts import groq_key

KEY = "gsk_" + "a" * 52


@pytest.fixture(autouse=True)
def clean_tables() -> None:
    """Override conftest's DB-truncating fixture: these tests never touch the database."""


@pytest.mark.parametrize(
    "before", ["A=1\nGROQ_API_KEY=old\nB=2\n", "A=1\nGROQ_API_KEY = old\nB=2", "A=1\nB=2"]
)
def test_key_is_saved_even_if_the_line_is_missing(tmp_path, monkeypatch, before):
    env = tmp_path / ".env"
    env.write_text(before, encoding="utf-8")
    monkeypatch.setattr(groq_key, "ENV", env)

    groq_key.save(KEY)

    assert dotenv_values(env) == {"A": "1", "GROQ_API_KEY": KEY, "B": "2"}


def test_repeated_paste_becomes_one_key():
    assert groq_key.clean(KEY * 9) == KEY
    assert groq_key.clean(f" {KEY} \n") == KEY
