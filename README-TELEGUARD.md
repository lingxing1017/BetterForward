# BetterForward + Teleguard text moderation patch

Target: `SideCloudGroup/BetterForward` main branch as inspected on 2026-12-31.

## Behavior

- Native keyword filter first (including media captions on current BetterForward).
- Text-only Teleguard `POST https://dash.teleguard.cc/api/v1/classify` next, with `source=betterforward`.
- No calls to `/api/v1/classify-image`. Photos without captions do not consume API quota.
- Only an explicit `isAd: true` response with `skipped != true` is treated as spam.
- API outage, non-2xx, timeouts, malformed/skipped replies: **fail open**.
- Existing BetterForward spam-topic routing and album logic are preserved.
- Messages sent for AI review leave your server; enable only if this is acceptable.

## Installation into a clone of BetterForward

1. Clone the upstream repository on a network-enabled machine and checkout the desired version.
2. From the BetterForward root: `git apply /path/to/betterforward-teleguard.patch`.
3. Copy `docker-compose.teleguard.yml` into the BetterForward root (included in the patch as well).
4. Create a `.env` file in the BetterForward directory (mode 600):

   `TELEGUARD_API_KEY=your_actual_api_key`

5. Keep upstream `docker-compose.yml` configured with real `TOKEN` and `GROUP_ID`. If you currently run the stock `ghcr.io/sidecloudgroup/betterforward:latest` image, it **cannot** load source changes by itself; this override builds a custom image.
6. Run: `docker compose -f docker-compose.yml -f docker-compose.teleguard.yml up -d --build`.
7. Check logs: `docker compose -f docker-compose.yml -f docker-compose.teleguard.yml logs -f betterforward`.
8. Test with a controlled normal message, a local-keyword match, and an AI-detectable test ad. Verify only spam goes to the spam topic. The first keyword hit should not call Teleguard.

## Tests

From the BetterForward repository root, after installing dependencies and pytest:

`python -m pytest tests/test_teleguard_detector.py`

## Rollback

`docker compose -f docker-compose.yml -f docker-compose.teleguard.yml down`

`docker compose -f docker-compose.yml up -d`

This restores the upstream image. Existing `./data` is not removed. Back up `./data` before upgrading.

## Limitations

- Teleguard text API length limits may reject very long messages; with fail-open policy those messages are forwarded.
- Without image AI, text inside image pixels is not reviewed. Captions ARE reviewed as text.
- The synchronous HTTP call can tie up an existing message worker for up to the configured timeout; the default is 8 seconds.
- BetterForward caches album decisions; all album items may be isolated if an item is classified as spam.
- Sensitive private message text is transmitted to the Teleguard service; no bio, username, image bytes, or photo URL are submitted.
- Use `TELEGUARD_ENABLED=false` to disable integration while retaining local keywords. Keep `TELEGUARD_API_KEY` secret.
