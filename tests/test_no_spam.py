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


def test_rate_limiter_caps_each_chat_and_frees_up_after_the_window():
    clock = _Clock()
    limiter = OutboundRateLimiter(per_chat=2, total=10, window_seconds=60, clock=clock)
    assert limiter.acquire(["a@g.us"]) is None
    assert limiter.acquire(["a@g.us"]) is None
    assert limiter.acquire(["a@g.us"])  # refused
    assert limiter.acquire(["b@g.us"]) is None  # other chats unaffected
    clock.now = 61
    assert limiter.acquire(["a@g.us"]) is None


def test_rate_limiter_caps_total_sends_across_chats():
    clock = _Clock()
    limiter = OutboundRateLimiter(per_chat=5, total=3, window_seconds=60, clock=clock)
    for chat in ("a@g.us", "b@g.us", "c@g.us"):
        assert limiter.acquire([chat]) is None
    assert limiter.acquire(["d@g.us"])


def test_refused_sends_do_not_consume_budget():
    clock = _Clock()
    limiter = OutboundRateLimiter(per_chat=1, total=10, window_seconds=60, clock=clock)
    assert limiter.acquire(["a@g.us"]) is None
    for _ in range(5):
        assert limiter.acquire(["a@g.us"])
    clock.now = 61
    assert limiter.acquire(["a@g.us"]) is None


def test_outbound_policy_refuses_sends_beyond_the_limit_without_delivering():
    class Client:
        def __init__(self):
            self.calls = []

        def send_message(self, destination, text):
            self.calls.append((destination, text))

    client = Client()
    limiter = OutboundRateLimiter(per_chat=3, total=10, window_seconds=60, clock=_Clock())
    install_outbound_policy(client, {"12345@g.us"}, rate_limiter=limiter)

    for index in range(3):
        client.send_message("12345@g.us", f"reply {index}")
    with pytest.raises(OutboundRateLimitError):
        client.send_message("12345@g.us", "one too many")

    assert len(client.calls) == 3


def test_queue_overflow_never_replies_to_the_chat():
    from pathlib import Path

    source = Path(__file__).resolve().parents[1].joinpath("bot.py").read_text(encoding="utf-8")
    overflow = source.split("except queue.Full:", 1)[1].split("\n\n", 1)[0]
    assert "send_" not in overflow
