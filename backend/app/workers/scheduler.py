"""Background loop: SLA sweeps and Jira polling.

Runs inside the API process. If you scale the API past one replica, run this
as its own service instead - otherwise every replica sweeps and a single
missed window fires N reassignments and N notifications.
"""

from __future__ import annotations

import asyncio
import logging

from app.core.config import JIRA_POLL_SECONDS, SLA_TICK_SECONDS
from app.models.entities import Role, User
from app.services import notifier
from app.services import review_engine as engine

log = logging.getLogger(__name__)


async def tick() -> int:
    try:
        results = await engine.sweep()
        for result in results:
            await notifier.dispatch(result)
        if results:
            log.info("SLA sweep moved %d review(s)", len(results))
        return len(results)
    except Exception:
        log.exception("SLA sweep failed")
        return 0


async def jira_tick() -> dict | None:
    """Poll Jira as whichever admin has a usable session.

    Background work has no signed-in user, so it borrows an admin's tokens.
    An admin with Bitbucket connected is preferred, since without it no pull
    requests can be linked and no clocks can start.
    """
    from app.integrations import bitbucket as bb
    from app.integrations.jira import JiraError, client_for_user
    from app.services import jira_sync

    try:
        admins = await User.find(
            User.role == Role.ADMIN,
            User.is_active == True,  # noqa: E712
            {"tokens.access": {"$ne": ""}},
        ).to_list()
        if not admins:
            return None

        admin = next((a for a in admins if bb.is_connected(a)), admins[0])

        jira = await client_for_user(admin)
        client = bb.for_user(admin) if bb.is_connected(admin) else None
        report = await jira_sync.sync_active(jira, client)
        if report.clocks_started or report.reviews_completed or report.stories_created:
            log.info(
                "Jira sync: %d created, %d clock(s) started, %d completed",
                report.stories_created, report.clocks_started, report.reviews_completed,
            )
        return report.as_dict()
    except JiraError as exc:
        log.warning("Jira sync skipped: %s", exc)
        return None
    except Exception:
        log.exception("Jira sync failed")
        return None


async def run_forever() -> None:
    log.info("Scheduler started (SLA %ss, Jira %ss)", SLA_TICK_SECONDS, JIRA_POLL_SECONDS)
    elapsed = 0
    while True:
        await tick()
        elapsed += SLA_TICK_SECONDS
        if elapsed >= JIRA_POLL_SECONDS:
            elapsed = 0
            await jira_tick()
        await asyncio.sleep(SLA_TICK_SECONDS)


def main() -> None:
    import asyncio as aio

    from app.core.logging import configure
    from app.db.mongo import connect

    configure()

    async def boot():
        await connect()
        await run_forever()

    aio.run(boot())


if __name__ == "__main__":
    main()