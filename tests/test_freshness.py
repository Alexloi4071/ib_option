from datetime import datetime, timedelta, timezone

from data_layer.freshness import assess_freshness, is_usable_realtime, stamp_payload


def test_dataframe_missing_timestamp_is_treated_as_unavailable():
    pd = __import__("pandas")
    result = assess_freshness(
        source_timestamp=pd.NaT,
        observed_at="2026-10-28T12:00:00+00:00",
        now="2026-10-28T12:01:00+00:00",
        allow_observation_only=True,
    )

    assert result["freshness"] == "observed_recent"
    assert result["freshness_reason"] == "provider_timestamp_unavailable"
    assert result["source_timestamp"] is None


def test_future_provider_timestamp_is_invalid_not_fresh():
    now = datetime(2026, 10, 28, 12, 0, tzinfo=timezone.utc)
    result = assess_freshness(
        source_timestamp=now + timedelta(minutes=1),
        now=now,
    )

    assert result["freshness"] == "invalid"
    assert result["freshness_reason"] == "provider_timestamp_in_future"
    assert not is_usable_realtime(result)


def test_missing_provider_timestamp_is_unknown_for_external_quote():
    result = assess_freshness(
        observed_at="2026-10-28T12:00:00+00:00",
        now="2026-10-28T12:01:00+00:00",
    )

    assert result["freshness"] == "unknown"
    assert not is_usable_realtime(result)


def test_live_ibkr_observation_can_be_used_without_provider_asof():
    result = assess_freshness(
        observed_at="2026-10-28T12:00:00+00:00",
        now="2026-10-28T12:01:00+00:00",
        allow_observation_only=True,
    )

    assert result["freshness"] == "observed_recent"
    assert is_usable_realtime(result, allow_observation_only=True)


def test_stamp_payload_keeps_local_observation_separate():
    now = datetime.now(timezone.utc)
    result = stamp_payload(
        {"current_price": 100.0},
        source_timestamp=(now - timedelta(seconds=1)).isoformat(),
    )

    assert result["source_timestamp"]
    assert result["observed_at"]
    assert result["data_timestamp"] == result["observed_at"]
