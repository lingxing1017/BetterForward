"""Offline unit tests for Teleguard integration.

Run from BetterForward repository root: python -m pytest tests/test_teleguard_detector.py
"""
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from src.utils.spam_detectors.teleguard_detector import TeleguardSpamDetector
from src.utils.spam_detector_manager import SpamDetectorManager
from src.utils.spam_detectors.keyword_detector import KeywordSpamDetector


def msg(text=None, caption=None):
    return SimpleNamespace(text=text, caption=caption)


def detector(payload=None, status=200, error=None):
    transport = Mock()
    if error is not None:
        transport.post.side_effect = error
    else:
        req = httpx.Request("POST", "https://dash.teleguard.cc/api/v1/classify")
        transport.post.return_value = httpx.Response(status, json=payload or {}, request=req)
    return TeleguardSpamDetector(api_key="unit-test-key", enabled=True, client=transport), transport


def test_ad_is_quarantined():
    d, client = detector({"isAd": True, "skipped": False})
    blocked, info = d.detect(msg(text="你好，广告内容"))
    assert blocked and info["method"] == "teleguard"
    kw = client.post.call_args.kwargs
    assert kw["json"] == {"text": "你好，广告内容", "source": "betterforward"}
    assert kw["headers"]["Authorization"] == "Bearer unit-test-key"


def test_clean_is_allowed():
    d, _ = detector({"isAd": False, "skipped": False})
    assert d.detect(msg("正常咨询")) == (False, None)


def test_skipped_is_not_treated_as_clean_verdict_but_passes_fail_open():
    d, _ = detector({"isAd": True, "skipped": True, "reason": "image_quota_exhausted"})
    assert d.detect(msg("广告")) == (False, None)


def test_malformed_is_allowed():
    d, _ = detector({"unexpected": "value"})
    assert d.detect(msg("hello")) == (False, None)


@pytest.mark.parametrize("status", [401, 402, 403, 429, 502])
def test_http_errors_fail_open(status):
    d, _ = detector({"error": "no quota"}, status=status)
    assert d.detect(msg("hello")) == (False, None)


def test_timeout_fail_open():
    d, _ = detector(error=httpx.ReadTimeout("timeout"))
    assert d.detect(msg("hello")) == (False, None)


def test_caption_is_text_checked_but_no_image_request():
    d, client = detector({"isAd": True})
    assert d.detect(msg(caption="图片广告"))[0] is True
    assert client.post.call_args.args[0].endswith("/api/v1/classify")


def test_empty_media_does_not_call_api():
    d, client = detector({"isAd": True})
    assert d.detect(msg()) == (False, None)
    client.post.assert_not_called()


def test_disabled_does_not_call_api():
    d, client = detector({"isAd": True})
    d.enabled = False
    assert d.detect(msg("hello")) == (False, None)
    client.post.assert_not_called()


def test_local_keyword_takes_priority(tmp_path):
    kw = KeywordSpamDetector(str(tmp_path / "keywords.json"))
    kw.add_keyword("本地拦截")
    d, client = detector({"isAd": False})
    manager = SpamDetectorManager()
    manager.register_detector(kw)
    manager.register_detector(d)
    is_spam, info = manager.detect_spam(msg("本地拦截"))
    assert is_spam and info["method"] == "keyword"
    client.post.assert_not_called()
    assert manager.detect_spam(msg("普通内容")) == (False, None)
    assert client.post.call_count == 1
