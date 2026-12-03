from datetime import datetime, timedelta, timezone

import pytest
from duplocloud.errors import DuploExpiredCache
from duplo_resource.helpdesk_jit import (
    cached_credential, utc_expiry, without_token)

_NOW = datetime(2026, 12, 2, 10, 0, 0, tzinfo=timezone.utc)


@pytest.mark.unit
class TestUtcExpiry:
    def test_dotnet_seven_digit_z(self):
        assert utc_expiry("2026-12-02T10:00:00.1234567Z") == (
            "2026-12-02T10:00:00+00:00")

    def test_naive_is_utc(self):
        assert utc_expiry("2026-12-02T10:00:00") == (
            "2026-12-02T10:00:00+00:00")

    def test_offset_converted_to_utc(self):
        assert utc_expiry("2026-12-02T12:00:00+02:00") == (
            "2026-12-02T10:00:00+00:00")

    def test_none_defaults_five_minutes(self):
        assert utc_expiry(None, now=_NOW) == "2026-12-02T10:05:00+00:00"

    def test_empty_defaults_five_minutes(self):
        assert utc_expiry("", now=_NOW) == "2026-12-02T10:05:00+00:00"


def _stamp(seconds):
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)
            ).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def _duplo(mocker, cached=None, nocache=False):
    duplo = mocker.MagicMock()
    duplo.nocache = nocache
    cache = duplo.load.return_value
    if cached is None:
        cache.get.side_effect = DuploExpiredCache("k")
    else:
        cache.get.return_value = cached
    return duplo, cache


@pytest.mark.unit
class TestCachedCredential:
    def test_uses_fresh_cache(self, mocker):
        fresh = {"v": "old", "exp": _stamp(3600)}
        duplo, _ = _duplo(mocker, cached=fresh)
        mint = mocker.MagicMock()
        assert cached_credential(duplo, "k", mint, lambda c: c["exp"]) == fresh
        mint.assert_not_called()

    def test_mints_on_expired(self, mocker):
        duplo, cache = _duplo(mocker, cached={"v": "old", "exp": _stamp(-5)})
        new = {"v": "new", "exp": _stamp(3600)}
        mint = mocker.MagicMock(return_value=new)
        assert cached_credential(
            duplo, "k", mint, lambda c: c["exp"])["v"] == "new"
        cache.set.assert_called_once_with("k", new)

    def test_mints_on_miss(self, mocker):
        duplo, cache = _duplo(mocker)
        mint = mocker.MagicMock(return_value={"v": "new", "exp": "f"})
        assert cached_credential(
            duplo, "k", mint, lambda c: c["exp"])["v"] == "new"
        cache.set.assert_called_once()

    def test_mints_on_unreadable_expiry(self, mocker):
        duplo, _ = _duplo(mocker, cached={"v": "old", "exp": "garbage"})
        mint = mocker.MagicMock(return_value={"v": "new", "exp": "f"})
        assert cached_credential(
            duplo, "k", mint, lambda c: c["exp"])["v"] == "new"

    def test_nocache_skips_cache(self, mocker):
        duplo, cache = _duplo(mocker, nocache=True)
        mint = mocker.MagicMock(return_value={"v": "new", "exp": "f"})
        assert cached_credential(
            duplo, "k", mint, lambda c: c["exp"])["v"] == "new"
        cache.get.assert_not_called()
        cache.set.assert_not_called()


@pytest.mark.unit
class TestRefreshMargin:
    def test_mints_when_inside_margin(self, mocker):
        duplo, _ = _duplo(mocker, cached={"v": "old", "exp": _stamp(30)})
        mint = mocker.MagicMock(return_value={"v": "new", "exp": "f"})
        assert cached_credential(
            duplo, "k", mint, lambda c: c["exp"])["v"] == "new"
        mint.assert_called_once()


@pytest.mark.unit
class TestWithoutToken:
    def test_drops_token_pair(self):
        assert without_token(["x", "--host", "h", "--token", "t", "--admin"]) \
            == ["x", "--host", "h", "--admin"]

    def test_leaves_command_without_token(self):
        assert without_token(["x", "--interactive"]) == ["x", "--interactive"]
