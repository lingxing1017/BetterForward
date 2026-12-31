"""Optional Teleguard text moderation, after BetterForward's keyword detector.

Failures and skipped decisions are deliberately fail-open. Only explicit
``isAd: true`` on a non-skipped, successful response is treated as spam.
"""

import os

import httpx

from src.config import logger
from src.utils.spam_detector_base import SpamDetectorBase


class TeleguardSpamDetector(SpamDetectorBase):
    def __init__(self, api_key=None, api_url=None, timeout=None, enabled=None, client=None):
        self.api_key = api_key if api_key is not None else os.getenv("TELEGUARD_API_KEY", "")
        self.api_url = (api_url if api_url is not None else os.getenv(
            "TELEGUARD_API_URL", "https://dash.teleguard.cc"
        )).rstrip("/")
        raw_timeout = timeout if timeout is not None else os.getenv("TELEGUARD_TIMEOUT", "8")
        try:
            self.timeout = float(raw_timeout)
        except (ValueError, TypeError):
            self.timeout = 8.0
        self.timeout = max(0.5, min(30.0, self.timeout))
        if enabled is None:
            enabled = os.getenv("TELEGUARD_ENABLED", "false").lower() in ("true", "1", "yes", "on")
        self.enabled = bool(enabled) and bool(self.api_key.strip())
        self.client = client  # injectable transport; httpx.post used if unset
        if enabled and not self.api_key.strip():
            logger.warning("Teleguard enabled but API key is missing; AI moderation disabled")
        if self.enabled and not self.api_url.startswith("https://"):
            logger.warning("Teleguard API URL must use HTTPS; AI moderation disabled")
            self.enabled = False

    def get_name(self):
        return "Teleguard AI Detector"

    def is_enabled(self):
        return self.enabled

    def detect(self, message):
        if not self.enabled:
            return False, None
        # Images WITHOUT a caption, and other non-text media, aren't sent for review.
        # Captions on images/videos/documents are handled as text, not image analysis.
        text = (getattr(message, "text", None) or getattr(message, "caption", None) or "").strip()
        if not text:
            return False, None

        url = f"{self.api_url}/api/v1/classify"
        request = self.client.post if self.client is not None else httpx.post
        try:
            response = request(
                url,
                headers={"Authorization": f"Bearer {self.api_key}",
                         "Content-Type": "application/json"},
                json={"text": text, "source": "betterforward"},
                timeout=self.timeout,
            )
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, dict):
                logger.warning("Teleguard returned an invalid JSON response; allowing message")
                return False, None
            if data.get("skipped") is True:
                logger.warning("Teleguard skipped review (reason=%s); allowing message",
                               str(data.get("reason", "unknown"))[:80])
                return False, None
            if data.get("isAd") is True:
                return True, {"method": "teleguard", "detector": self.get_name(),
                              "matched": "Teleguard AI"}
            if data.get("isAd") is not False:
                logger.warning("Teleguard response has no boolean isAd; allowing message")
            return False, None
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            # Do not log response body or user text: private messages may be sensitive.
            if isinstance(exc, httpx.HTTPStatusError):
                logger.warning("Teleguard HTTP status %s; allowing message",
                               exc.response.status_code)
            else:
                logger.warning("Teleguard request failed (%s); allowing message",
                               type(exc).__name__)
            return False, None
