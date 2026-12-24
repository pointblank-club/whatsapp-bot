"""Regression tests for the 2026-12-22 reconnect spam.

After a ~23h outage the bot replayed the whole offline backlog as live
commands: the startup freshness check compared Neonize's millisecond
timestamps with seconds, and every overflowing message triggered a
"bot is busy" reply.
"""

import pytest

from bot import _is_fresh_inbound, _message_epoch_seconds
from features.neonize_policy import (
    OutboundRateLimitError,
    OutboundRateLimiter,
    install_outbound_policy,
)

CONNECTED_AT = 1_766_439_645.0  # 2026-12-22 21:40:45 UTC


def test_neonize_millisecond_timestamps_are_converted_to_seconds():
    # Neonize encodes MessageInfo.Timestamp with Go's UnixMilli().
    assert _message_epoch_seconds(1_766_439_650_123) == pytest.approx(1_766_439_650.123)
    assert _message_epoch_seconds(1_766_439_650) == 1_766_439_650
    assert _message_epoch_seconds(None) == 0.0
    assert _message_epoch_seconds("garbage") == 0.0


def test_offline_backlog_in_milliseconds_is_not_treated_as_fresh():
    # A message from the outage, as Neonize really delivers it.
    sent_during_outage = _message_epoch_seconds(1_766_353_000_000)
    assert not _is_fresh_inbound(sent_during_outage, connected_at=CONNECTED_AT, now=CONNECTED_AT + 15)


def test_messages_sent_before_the_current_connection_are_dropped():
    assert not _is_fresh_inbound(CONNECTED_AT - 1, connected_at=CONNECTED_AT, now=CONNECTED_AT + 15)


def test_nothing_is_accepted_before_the_first_connect():
    assert not _is_fresh_inbound(CONNECTED_AT, connected_at=float("inf"), now=CONNECTED_AT)


def test_stale_messages_are_dropped_even_on_a_long_lived_connection():
    assert not _is_fresh_inbound(CONNECTED_AT + 10, connected_at=CONNECTED_AT, now=CONNECTED_AT + 10 + 121)


def test_missing_timestamp_fails_closed():
    assert not _is_fresh_inbound(0, connected_at=CONNECTED_AT, now=CONNECTED_AT + 15)


def test_new_message_on_the_current_connection_is_accepted():
    assert _is_fresh_inbound(CONNECTED_AT + 12, connected_at=CONNECTED_AT, now=CONNECTED_AT + 13)


class _Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def _limiter(clock, *, per_chat=None, total=None, **kwargs):
    return OutboundRateLimiter(
        per_chat=per_chat or {60: 2, 3600: 5},
        total=total or {60: 10, 3600: 50},
        clock=clock,
        **kwargs,
    )


def test_rate_limiter_caps_each_chat_and_frees_up_after_the_window():
    clock = _Clock()
    limiter = _limiter(clock)
    assert limiter.acquire(["a@g.us"]) is None
    assert limiter.acquire(["a@g.us"]) is None
    assert limiter.acquire(["a@g.us"])  # refused
    assert limiter.acquire(["b@g.us"]) is None  # other chats unaffected
    clock.now = 61
    assert limiter.acquire(["a@g.us"]) is None


def test_rate_limiter_caps_total_sends_across_chats():
    clock = _Clock()
    limiter = _limiter(clock, per_chat={60: 5}, total={60: 3})
    for chat in ("a@g.us", "b@g.us", "c@g.us"):
        assert limiter.acquire([chat]) is None
    assert limiter.acquire(["d@g.us"])


def test_hourly_volume_cap_holds_even_when_sends_are_spread_out():
    clock = _Clock()
    limiter = _limiter(clock, trip_after=100)
    sent = 0
    for minute in range(60):
        clock.now = minute * 60
        if limiter.acquire(["a@g.us"]) is None:
            sent += 1
    assert sent == 5


def test_daily_total_cap():
    clock = _Clock()
    limiter = _limiter(clock, per_chat={60: 100}, total={86400: 4}, trip_after=100)
    results = []
    for hour in range(24):
        clock.now = hour * 3600
        results.append(limiter.acquire([f"{hour}@g.us"]) is None)
    assert results.count(True) == 4


def test_refused_sends_do_not_consume_budget():
    clock = _Clock()
    limiter = _limiter(clock, per_chat={60: 1}, trip_after=100)
    assert limiter.acquire(["a@g.us"]) is None
    for _ in range(5):
        assert limiter.acquire(["a@g.us"])
    clock.now = 61
    assert limiter.acquire(["a@g.us"]) is None


def test_circuit_breaker_mutes_everything_after_repeated_refusals():
    clock = _Clock()
    limiter = _limiter(clock, per_chat={60: 1}, trip_after=3, trip_window=600, mute_seconds=1800)
    assert limiter.acquire(["a@g.us"]) is None
    for _ in range(3):
        assert limiter.acquire(["a@g.us"])  # third refusal trips the breaker
    clock.now = 120  # per-chat window is clear again, but the bot stays muted
    assert "circuit breaker" in limiter.acquire(["b@g.us"])
    clock.now = 1801
    assert limiter.acquire(["b@g.us"]) is None


def test_occasional_refusals_do_not_trip_the_breaker():
    clock = _Clock()
    limiter = _limiter(clock, per_chat={60: 1}, total={60: 10}, trip_after=3, trip_window=600)
    for step in range(6):
        clock.now = step * 700  # refusals far apart
        assert limiter.acquire(["a@g.us"]) is None
        assert limiter.acquire(["a@g.us"])
    assert limiter.acquire(["b@g.us"]) is None


def test_outbound_policy_refuses_sends_beyond_the_limit_without_delivering():
    class Client:
        def __init__(self):
            self.calls = []

        def send_message(self, destination, text):
            self.calls.append((destination, text))

    client = Client()
    limiter = _limiter(_Clock(), per_chat={60: 3})
    install_outbound_policy(client, {"12345@g.us"}, rate_limiter=limiter)

    for index in range(3):
        client.send_message("12345@g.us", f"reply {index}")
    with pytest.raises(OutboundRateLimitError):
        client.send_message("12345@g.us", "one too many")

    assert len(client.calls) == 3


def test_default_limits_are_strict():
    from features.neonize_policy import default_outbound_rate_limiter

    limiter = default_outbound_rate_limiter()
    # A burst of task commands in one chat (2026-12-24) must fit, a runaway loop must not.
    assert limiter.per_chat[60] >= 10 and limiter.total[60] <= 30
    assert limiter.total[3600] <= 300 and limiter.total[86400] <= 2000
    assert limiter.trip_after >= 20 and limiter.mute_seconds <= 600


def test_queue_overflow_never_replies_to_the_chat():
    from pathlib import Path

    source = Path(__file__).resolve().parents[1].joinpath("bot.py").read_text(encoding="utf-8")
    overflow = source.split("except queue.Full:", 1)[1].split("\n\n", 1)[0]
    assert "send_" not in overflow
