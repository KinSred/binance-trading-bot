"""Non-blocking outbound webhook alert notifier with secret redaction."""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx

from app.config.settings import Settings, get_settings

logger = logging.getLogger(__name__)

_DISCORD_TOKEN_RE = re.compile(r"(/api/webhooks/\d+/)([^/?#]+)")
_TELEGRAM_TOKEN_RE = re.compile(r"(/bot)([^/?#]+)(/)")


def redact_webhook_url(url: str) -> str:
    """Redact credentials, bot tokens, and query strings before logging any webhook URL."""
    if not url:
        return ""
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        if parsed.port:
            host = f"{host}:{parsed.port}"
        path = _DISCORD_TOKEN_RE.sub(r"\1***", parsed.path)
        path = _TELEGRAM_TOKEN_RE.sub(r"\1***\3", path)
        query = "***" if parsed.query else ""
        return urlunsplit((parsed.scheme, host, path, query, ""))
    except Exception:
        return "<redacted-url>"


def _severity_color(severity: str) -> int:
    lvl = severity.upper()
    if lvl == "CRITICAL":
        return 0xEF4444
    if lvl == "WARNING":
        return 0xF59E0B
    return 0x10B981


class WebhookNotifier:
    """
    Async non-blocking alert notifier supporting:
    - Telegram Bot API (`TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID`)
    - Discord Webhook (`DISCORD_WEBHOOK_URL`)
    - Generic JSON Webhook (`WEBHOOK_URL`)

    All deliveries enforce a strict 5-second default timeout, redact secrets in logs,
    and never raise unhandled exceptions into trading or API control paths.
    """

    def __init__(
        self,
        webhook_url: str = "",
        discord_webhook_url: str = "",
        telegram_bot_token: str = "",
        telegram_chat_id: str = "",
        timeout_seconds: float = 5.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.webhook_url = webhook_url.strip()
        self.discord_webhook_url = discord_webhook_url.strip()
        self.telegram_bot_token = telegram_bot_token.strip()
        self.telegram_chat_id = telegram_chat_id.strip()
        self.timeout_seconds = timeout_seconds
        self._external_client = client
        self._pending_tasks: set[asyncio.Task[dict[str, bool]]] = set()

    @classmethod
    def from_settings(cls, cfg: Settings | None = None) -> WebhookNotifier:
        s = cfg or get_settings()
        return cls(
            webhook_url=s.webhook_url.get_secret_value(),
            discord_webhook_url=s.discord_webhook_url.get_secret_value(),
            telegram_bot_token=s.telegram_bot_token.get_secret_value(),
            telegram_chat_id=s.telegram_chat_id,
            timeout_seconds=s.webhook_timeout_seconds,
        )

    @property
    def is_configured(self) -> bool:
        has_telegram = bool(self.telegram_bot_token and self.telegram_chat_id)
        return bool(self.webhook_url or self.discord_webhook_url or has_telegram)

    async def notify(
        self,
        event_type: str,
        title: str,
        message: str,
        severity: str = "INFO",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, bool]:
        """Deliver alert to all configured channels concurrently; returns per-channel status."""
        if not self.is_configured:
            return {}

        timestamp = datetime.now(UTC).isoformat()
        meta = metadata or {}

        channels: list[tuple[str, str, dict[str, Any]]] = []
        if self.webhook_url:
            channels.append(
                (
                    "generic",
                    self.webhook_url,
                    {
                        "event_type": event_type,
                        "severity": severity.upper(),
                        "title": title,
                        "message": message,
                        "metadata": meta,
                        "timestamp": timestamp,
                    },
                )
            )

        if self.discord_webhook_url:
            fields = [
                {"name": str(k), "value": str(v), "inline": True}
                for k, v in list(meta.items())[:8]
            ]
            channels.append(
                (
                    "discord",
                    self.discord_webhook_url,
                    {
                        "content": f"[{severity.upper()}] {title}",
                        "embeds": [
                            {
                                "title": title,
                                "description": message,
                                "color": _severity_color(severity),
                                "fields": fields,
                                "timestamp": timestamp,
                            }
                        ],
                    },
                )
            )

        if self.telegram_bot_token and self.telegram_chat_id:
            meta_suffix = (
                "\n" + "\n".join(f"- {k}: {v}" for k, v in list(meta.items())[:8])
                if meta
                else ""
            )
            text = f"[{severity.upper()}] {title}\n{message}{meta_suffix}"
            channels.append(
                (
                    "telegram",
                    f"https://api.telegram.org/bot{self.telegram_bot_token}/sendMessage",
                    {
                        "chat_id": self.telegram_chat_id,
                        "text": text,
                        "disable_web_page_preview": True,
                    },
                )
            )

        async def _post_one(
            http_client: httpx.AsyncClient,
            channel_name: str,
            url: str,
            payload: dict[str, Any],
        ) -> tuple[str, bool]:
            try:
                resp = await http_client.post(url, json=payload, timeout=self.timeout_seconds)
                if 200 <= resp.status_code < 300:
                    return (channel_name, True)
                logger.warning(
                    "Webhook delivery failed (%s -> %s): HTTP %s",
                    channel_name,
                    redact_webhook_url(url),
                    resp.status_code,
                )
                return (channel_name, False)
            except Exception as exc:
                logger.warning(
                    "Webhook delivery error (%s -> %s): %s",
                    channel_name,
                    redact_webhook_url(url),
                    exc.__class__.__name__,
                )
                return (channel_name, False)

        if self._external_client is not None:
            pairs = await asyncio.gather(
                *(_post_one(self._external_client, name, url, payload) for name, url, payload in channels)
            )
        else:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as http_client:
                pairs = await asyncio.gather(
                    *(_post_one(http_client, name, url, payload) for name, url, payload in channels)
                )

        return dict(pairs)

    def dispatch_background(
        self,
        event_type: str,
        title: str,
        message: str,
        severity: str = "INFO",
        metadata: dict[str, Any] | None = None,
    ) -> asyncio.Task[dict[str, bool]] | None:
        """Schedule non-blocking notification on the running event loop if configured."""
        if not self.is_configured:
            return None
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return None

        task = loop.create_task(
            self.notify(
                event_type=event_type,
                title=title,
                message=message,
                severity=severity,
                metadata=metadata,
            )
        )
        self._pending_tasks.add(task)
        task.add_done_callback(self._pending_tasks.discard)
        return task


def get_webhook_notifier() -> WebhookNotifier:
    return WebhookNotifier.from_settings()
