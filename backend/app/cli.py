"""Small operational commands.

    python -m app.cli tick             run one SLA sweep
    python -m app.cli sync             pull from Jira and Bitbucket now
    python -m app.cli admin <email>    promote someone to admin
"""

from __future__ import annotations

import asyncio
import sys

from app.core.logging import configure
from app.db.mongo import connect, disconnect


async def _tick() -> None:
    from app.workers.scheduler import tick

    print(f"{await tick()} review(s) moved")


async def _sync() -> None:
    from app.workers.scheduler import jira_tick

    report = await jira_tick()
    if report is None:
        print("Nothing synced. Sign in with Atlassian as an admin first.")
        return
    for key, value in report.items():
        if key not in ("skipped", "notes") and value:
            print(f"  {key}: {value}")
    for note in report.get("notes", []):
        print(f"  note: {note}")
    for skip in report.get("skipped", [])[:10]:
        print(f"  skipped: {skip}")


async def _admin(email: str) -> None:
    from app.models.entities import Role, User

    user = await User.find_one(User.email == email)
    if user is None:
        print(f"No user with email {email}. They need to sign in once first.")
        return
    user.role = Role.ADMIN
    await user.save()
    print(f"{user.display_name} is now an admin.")


async def main() -> None:
    configure()
    await connect()
    try:
        command = sys.argv[1] if len(sys.argv) > 1 else "tick"
        if command == "tick":
            await _tick()
        elif command == "sync":
            await _sync()
        elif command == "admin":
            await _admin(sys.argv[2])
        else:
            print(__doc__)
    finally:
        await disconnect()


if __name__ == "__main__":
    asyncio.run(main())
