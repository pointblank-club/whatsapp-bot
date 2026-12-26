"""Runtime feature registration and message dispatch."""

from __future__ import annotations

import copy
import logging
import re
from types import SimpleNamespace
from typing import Callable

from neonize.events import MessageEv
from features.sih import register as register_sih
from features.subgroups import _get_text, _unwrap_message

log = logging.getLogger(__name__)


MAX_COMMANDS = 5
COMMAND_LINE = re.compile(r"^\s*![a-z][\w-]*(?=\s|$)", re.IGNORECASE)


def split_commands(body: str) -> list[str]:
    """A line starting with !word begins a new command; other lines stay with it."""
    if not body.startswith("!"):
        return [body]
    blocks: list[list[str]] = []
    for line in body.splitlines():
        if not blocks or COMMAND_LINE.match(line):
            blocks.append([line.strip()])
        else:
            blocks[-1].append(line)
    return ["\n".join(block).strip() for block in blocks]


def _single_command(message, command: str):
    """Copy of the message holding one command and only that command's mentions."""
    clone = SimpleNamespace(Info=message.Info, Message=copy.deepcopy(message.Message))
    msg = _unwrap_message(clone)
    if msg.HasField("extendedTextMessage"):
        part = msg.extendedTextMessage
        part.text = command
    elif msg.HasField("imageMessage"):
        part = msg.imageMessage
        part.caption = command
    else:
        msg.conversation = command
        return clone
    mentioned = part.contextInfo.mentionedJID
    kept = [j for j in mentioned if re.search(rf"@{j.split('@')[0]}(?!\d)", command)]
    del mentioned[:]
    mentioned.extend(kept)
    return clone


def register_features(client, config: dict) -> Callable:
    """Register features in the existing order and return the dispatcher."""
    from features.natural_language import register as register_natural_language
    from features.media import register as register_media
    from features.cards import register as register_cards
    from features.community_tag import register as register_community_tag
    from features.subgroups import register as register_subgroups
    from features.incidents import register as register_incidents
    from features.admin import register as register_admin
    from features.help import register as register_help
    from features.work import register as register_work
    from features.reminders import register as register_reminders
    from features.reports import register as register_reports
    from features.labels import register as register_labels
    from features.registration_stats import register as register_registration_stats

    work_handler = register_work(client, config)
    natural_language_handler = register_natural_language(client, config)

    handlers = [
        register_admin(client, config),
        register_help(client, config),
        register_media(client, config),
        register_cards(client, config),
        register_community_tag(client, config),
        register_subgroups(client, config),
        register_reminders(client, config),
        register_reports(client, config),
        register_labels(client, config),
        register_sih(client, config),
        register_registration_stats(client, config),
    ]
    # The incident feature owns its Flask listener and is not a MessageEv
    # handler, so start it after the four existing message features.
    register_incidents(client, config)

    def dispatch(message: MessageEv, session_factory=None, client_override=None) -> None:
        # Natural-language messages are translated into a normal command and
        # re-enter this dispatcher. This keeps all existing command ownership,
        # authorization, validation, and auditing in one path.
        active_client = client_override or client
        commands = split_commands(_get_text(message))
        if len(commands) > 1:
            if len(commands) > MAX_COMMANDS:
                active_client.send_message(
                    message.Info.MessageSource.Chat,
                    f"⚠️ Send at most {MAX_COMMANDS} commands in one message.",
                )
                return
            for command in commands:
                dispatch(_single_command(message, command), session_factory, client_override)
            return
        if session_factory is not None:
            try:
                message._pbbot_session_factory = session_factory
            except (AttributeError, TypeError):
                pass
        try:
            if natural_language_handler and natural_language_handler(active_client, message, dispatch):
                return
        except Exception:
            log.exception("natural-language handler failed")
            return
        # Workload commands have one owner. Returning here is the central
        # collision guard for the historical events/tasks handlers.
        try:
            if work_handler and work_handler(active_client, message):
                if session_factory is not None and getattr(session_factory, "failed", False):
                    return
                return
        except Exception:
            if session_factory is not None and hasattr(session_factory, "mark_failed"):
                session_factory.mark_failed()
            log.exception("work handler failed")
        for handler in handlers:
            if not handler:
                continue
            # One failing feature must not silence the features registered
            # after it, and the failure has to be visible in the logs.
            try:
                handler(active_client, message)
            except Exception:
                if session_factory is not None and hasattr(session_factory, "mark_failed"):
                    session_factory.mark_failed()
                log.exception("feature handler %s failed",
                              getattr(handler, "__module__", handler))

    return dispatch
