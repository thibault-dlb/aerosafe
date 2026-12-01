"""The lock that keeps the last Supervisor, with two real connections to PostgreSQL.

The `session` fixture runs everything on one connection, which cannot show two transactions
waiting for each other: this file opens two. Nothing is written, so nothing is left behind.
"""

import asyncio

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from config.database import settings
from core.security import RoleCode
from services.auth.store import UserStore

pytestmark = pytest.mark.integration


async def test_a_second_transaction_waits_for_the_first_to_end_before_counting() -> None:
    engine = create_async_engine(settings.DATABASE_ASYNC_URL, poolclass=NullPool)
    try:
        async with AsyncSession(engine) as first, AsyncSession(engine) as second:
            first_store, second_store = UserStore(first), UserStore(second)
            role = await first_store.get_role(RoleCode.SUPERVISOR)
            # The default administrator, created by the migrations, is an active Supervisor.
            assert await first_store.count_active_in_role(role) >= 1
            await first_store.lock_active_in_role(role)

            waiting = asyncio.create_task(second_store.lock_active_in_role(role))
            try:
                finished, _ = await asyncio.wait({waiting}, timeout=1.5)
                assert not finished, "the second transaction did not wait for the first"
            finally:
                await first.rollback()

            await asyncio.wait_for(waiting, timeout=10)
            await second.rollback()
    finally:
        await engine.dispose()


async def test_accounts_of_other_roles_are_not_locked() -> None:
    engine = create_async_engine(settings.DATABASE_ASYNC_URL, poolclass=NullPool)
    try:
        async with AsyncSession(engine) as first, AsyncSession(engine) as second:
            first_store, second_store = UserStore(first), UserStore(second)
            await first_store.lock_active_in_role(await first_store.get_role(RoleCode.SUPERVISOR))

            # Locking the users of a role that has no active account does not wait for anything.
            users = await second_store.get_role(RoleCode.USER)
            await asyncio.wait_for(second_store.lock_active_in_role(users), timeout=5)

            await first.rollback()
            await second.rollback()
    finally:
        await engine.dispose()
