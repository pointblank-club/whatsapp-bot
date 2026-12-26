from types import SimpleNamespace

from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import ContextInfo, ExtendedTextMessage, Message

from features.registry import _single_command, split_commands


def test_each_command_line_is_split():
    assert split_commands("!tasks\n!my") == ["!tasks", "!my"]


def test_five_commands_in_one_message():
    message = "!add-task A\n!add-task B\n!tasks\n!my\n!help"

    assert split_commands(message) == [
        "!add-task A",
        "!add-task B",
        "!tasks",
        "!my",
        "!help",
    ]


def test_card_fields_stay_together():
    assert split_commands("!card talk\nAsha\n!my") == ["!card talk\nAsha", "!my"]


def test_normal_chat_is_not_split():
    assert split_commands("hello\n!my") == ["hello\n!my"]


def test_only_mentions_from_that_line_are_kept():
    jids = ["919999999999@s.whatsapp.net", "918888888888@s.whatsapp.net"]
    proto = Message(extendedTextMessage=ExtendedTextMessage(
        text="x", contextInfo=ContextInfo(mentionedJID=jids)))
    message = SimpleNamespace(Info=None, Message=proto)

    clone = _single_command(message, "!assign task 1 | @919999999999")

    assert list(clone.Message.extendedTextMessage.contextInfo.mentionedJID) == jids[:1]
    assert list(proto.extendedTextMessage.contextInfo.mentionedJID) == jids
