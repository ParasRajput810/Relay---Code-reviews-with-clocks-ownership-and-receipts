"""Microsoft Teams delivery.

The tone rule from the spec is enforced here rather than left to whoever
writes the next template: breach messages are **private** and factual,
addressed only to the two people involved. Nothing that names someone who
missed a window ever goes to a shared channel.

`send_channel` refuses to send a template that is marked private, so the
rule cannot be broken by accident later.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx

from app.core.config import settings

log = logging.getLogger(__name__)


@dataclass(slots=True)
class Message:
    template: str
    title: str
    text: str
    private: bool
    facts: dict[str, str] | None = None
    action_url: str | None = None
    action_label: str | None = None

    def to_adaptive_card(self) -> dict:
        body: list[dict] = [
            {
                "type": "TextBlock",
                "text": self.title,
                "weight": "Bolder",
                "size": "Medium",
                "wrap": True,
            },
            {"type": "TextBlock", "text": self.text, "wrap": True},
        ]
        if self.facts:
            body.append(
                {
                    "type": "FactSet",
                    "facts": [{"title": k, "value": v} for k, v in self.facts.items()],
                }
            )
        card: dict = {
            "type": "AdaptiveCard",
            "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
            "version": "1.4",
            "body": body,
        }
        if self.action_url:
            card["actions"] = [
                {
                    "type": "Action.OpenUrl",
                    "title": self.action_label or "Open in Relay",
                    "url": self.action_url,
                }
            ]
        return {
            "type": "message",
            "attachments": [
                {
                    "contentType": "application/vnd.microsoft.card.adaptive",
                    "content": card,
                }
            ],
        }


# --------------------------------------------------------------------------
# Templates
# --------------------------------------------------------------------------
def breach_notice_to_reviewer(
    story_key: str, slot: int, new_reviewer: str, url: str
) -> Message:
    return Message(
        template="breach_reviewer",
        title=f"PR Review {slot} on {story_key} has moved on",
        text=(
            f"The review window closed, so {story_key} is now with {new_reviewer}. "
            "Nothing else needed from you on this one."
        ),
        private=True,
        facts={"Story": story_key, "Review": f"PR Review {slot}", "Now with": new_reviewer},
        action_url=url,
        action_label="View story",
    )


def breach_notice_to_author(
    story_key: str, slot: int, new_reviewer: str, url: str
) -> Message:
    return Message(
        template="breach_author",
        title=f"{story_key} has a new reviewer",
        text=(
            f"PR Review {slot} passed its window and has been reassigned to "
            f"{new_reviewer}. The clock has restarted."
        ),
        private=True,
        facts={"Story": story_key, "Now with": new_reviewer},
        action_url=url,
        action_label="View story",
    )


def new_assignment(story_key: str, slot: int, due: str, points: int, url: str) -> Message:
    return Message(
        template="assigned",
        title=f"PR Review {slot} on {story_key} is yours",
        text=f"Worth up to {points} points. Due {due}.",
        private=True,
        facts={"Story": story_key, "Due": due, "Up to": f"{points} pts"},
        action_url=url,
        action_label="Start review",
    )


def escalated(story_key: str, slot: int, url: str) -> Message:
    return Message(
        template="escalated",
        title=f"{story_key} needs a decision",
        text=(
            f"PR Review {slot} has run out of reassignments and is waiting in the "
            "escalation queue."
        ),
        private=True,
        action_url=url,
        action_label="Open queue",
    )


def sprint_champion(sprint_name: str, winner: str, points: int, url: str) -> Message:
    return Message(
        template="champion",
        title=f"{sprint_name} champion: {winner}",
        text=f"{winner} finished the sprint on {points} points. Full standings in Relay.",
        private=False,
        action_url=url,
        action_label="See the recap",
    )


def rescue_shoutout(rescuer: str, story_key: str, url: str) -> Message:
    return Message(
        template="rescue",
        title=f"{rescuer} picked up {story_key}",
        text="A stalled review is moving again.",
        private=False,
        action_url=url,
        action_label="View story",
    )


# --------------------------------------------------------------------------
# Delivery
# --------------------------------------------------------------------------
async def _post(url: str, payload: dict) -> tuple[bool, str | None]:
    if not url:
        log.info("[teams dry-run] %s", payload["attachments"][0]["content"]["body"][0]["text"])
        return True, None
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
        return True, None
    except Exception as exc:  # noqa: BLE001 - delivery failure must not break the engine
        log.warning("Teams delivery failed: %s", exc)
        return False, str(exc)


async def send_direct(user_webhook: str | None, message: Message) -> tuple[bool, str | None]:
    """Deliver to one person. Used for every breach and assignment notice."""
    return await _post(user_webhook or settings.TEAMS_WEBHOOK_URL, message.to_adaptive_card())


async def send_channel(
    message: Message, webhook: str | None = None
) -> tuple[bool, str | None]:
    """Deliver to the shared channel - celebrations only.

    The guard below is the tone rule made structural. If a private template
    ever reaches this function it is a bug, and it fails loudly rather than
    quietly shaming somebody in front of the team.
    """
    if message.private:
        raise ValueError(
            f"Template '{message.template}' is private and must not be sent to a channel"
        )
    return await _post(webhook or settings.TEAMS_WEBHOOK_URL, message.to_adaptive_card())


TEAMS_HOST_HINT = "webhook.office.com"


async def send_to(webhook: str, message: Message) -> tuple[bool, str | None]:
    url = (webhook or "").strip()
    if not url:
        return False, "No webhook URL provided"
    if not url.startswith("https://"):
        return False, "A Teams webhook URL must start with https://"
    if TEAMS_HOST_HINT not in url and "logic.azure.com" not in url:
        return False, (
            "That does not look like a Teams webhook. It should contain "
            f"'{TEAMS_HOST_HINT}' (Connectors) or 'logic.azure.com' (Workflows)."
        )
    return await _post(url, message.to_adaptive_card())