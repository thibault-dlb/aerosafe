import importlib.util
import re
from pathlib import Path
from types import ModuleType

import pytest

from services.auth.service import hasher

VERSIONS = Path(__file__).resolve().parents[2] / "database" / "migrations" / "versions"


def load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"migration_{name[:4]}", VERSIONS / name)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def migration() -> ModuleType:
    return load("0063_require_default_administrator_password_change.py")


def sent(module: ModuleType, direction: str, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    statements: list[str] = []
    monkeypatch.setattr(module.op, "execute", lambda statement: statements.append(str(statement)))
    getattr(module, direction)()
    return statements


def test_the_hash_is_the_one_the_seed_migration_stores(migration: ModuleType) -> None:
    seed = load("0046_insert_default_administrator.py")
    stored = re.search(r"'(\$argon2id\$[^']+)'", seed.upgrade.__code__.co_consts[1])

    assert stored is not None
    assert migration.SEED_HASH == stored.group(1)
    assert hasher.verify(migration.SEED_HASH, "admin")


def test_only_the_account_that_still_has_the_published_password_is_flagged(
    migration: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    (statement,) = sent(migration, "upgrade", monkeypatch)

    assert '"BL_MOT_DE_PASSE_PROVISOIRE" = true' in statement
    assert "\"LN_EMAIL\" = 'admin@aerosafe.com'" in statement
    # An administrator who chose their own password has another hash: nothing happens.
    assert f"\"LB_HASH_MOT_DE_PASSE\" = '{migration.SEED_HASH}'" in statement


def test_the_downgrade_lifts_the_flag_on_the_same_account_only(
    migration: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    (statement,) = sent(migration, "downgrade", monkeypatch)

    assert '"BL_MOT_DE_PASSE_PROVISOIRE" = false' in statement
    assert f"\"LB_HASH_MOT_DE_PASSE\" = '{migration.SEED_HASH}'" in statement
