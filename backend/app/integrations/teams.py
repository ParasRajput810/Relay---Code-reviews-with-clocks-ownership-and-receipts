from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx

log = logging.getLogger(__name__)

# Hosts that identify a legitimate Teams-bound webhook. Classic Incoming Webhook
# connectors use webhook.office.com; Workflows/Power Automate now issue URLs on
# powerplatform.com (and older Logic Apps flows on logic.azure.com).
TEAMS_WEBHOOK_HOSTS = (
    "webhook.office.com",
    "logic.azure.com",
    "powerplatform.com",
)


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


def sla_breach_reassign(
    story_key: str, slot: int, reviewer: str, url: str
) -> Message:
    return Message(
        template="sla_breach_reassign",
        title=f"⏰ SLA breached — PR Review {slot} on {story_key}",
        text=(
            f"PR Review {slot} on {story_key} (currently with {reviewer}) has passed "
            "its SLA window. Please reassign this PR review to another team member."
        ),
        private=False,
        facts={
            "Story": story_key,
            "Review": f"PR Review {slot}",
            "Held by": reviewer,
            "Action needed": "Reassign the review",
        },
        action_url=url,
        action_label="Reassign in Relay",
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


def test_ping(app_url: str) -> Message:
    return Message(
        template="test_ping",
        title="✅ Relay is connected",
        text=(
            "This is a test message from Relay. If you can see this card in your "
            "Teams channel, your webhook is configured correctly."
        ),
        private=False,
        facts={"Source": "Relay admin", "Status": "Connected"},
        action_url=app_url,
        action_label="Open Relay",
    )


# --------------------------------------------------------------------------
# Delivery
# --------------------------------------------------------------------------
def _host_ok(url: str) -> bool:
    try:
        from urllib.parse import urlparse

        host = (urlparse(url).hostname or "").lower()
    except Exception:  # noqa: BLE001
        return False
    return any(host == h or host.endswith("." + h) or host.endswith(h) for h in TEAMS_WEBHOOK_HOSTS)


def validate_webhook(url: str | None) -> tuple[bool, str | None]:
    u = (url or "").strip()
    if not u:
        return False, "No webhook URL provided"
    if not u.startswith("https://"):
        return False, "A Teams webhook URL must start with https://"
    if not _host_ok(u):
        return False, (
            "That does not look like a Teams webhook. It should be an Incoming "
            "Webhook (webhook.office.com) or a Workflows / Power Automate URL "
            "(powerplatform.com or logic.azure.com)."
        )
    return True, None


async def _post(url: str, payload: dict) -> tuple[bool, str | None]:
    if not url:
        log.info(
            "[teams no-webhook] message not sent: %s",
            payload["attachments"][0]["content"]["body"][0]["text"],
        )
        return False, "No webhook configured"
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
        return True, None
    except Exception as exc:  # noqa: BLE001 - delivery failure must not break the engine
        log.warning("Teams delivery failed: %s", exc)
        return False, str(exc)


async def send_direct(user_webhook: str | None, message: Message) -> tuple[bool, str | None]:
    if not user_webhook:
        log.info("[teams] no personal webhook for a %s notice — skipped", message.template)
        return False, "No personal webhook"
    return await _post(user_webhook, message.to_adaptive_card())


async def send_channel(message: Message, webhook: str | None = None) -> tuple[bool, str | None]:
    """Deliver to the shared sprint channel. Refuses private templates."""
    if message.private:
        raise ValueError(
            f"Template '{message.template}' is private and must not be sent to a channel"
        )
    if not webhook:
        log.info("[teams] no channel webhook for a %s message — skipped", message.template)
        return False, "No channel webhook"
    return await _post(webhook, message.to_adaptive_card())


async def send_to(webhook: str, message: Message) -> tuple[bool, str | None]:
    """Send to an explicit webhook after validating it. Used by the test button."""
    ok, err = validate_webhook(webhook)
    if not ok:
        return False, err
    return await _post(webhook.strip(), message.to_adaptive_card())