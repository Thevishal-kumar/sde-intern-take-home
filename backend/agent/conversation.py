"""Simple thread-safe in-memory conversation storage."""

from __future__ import annotations

import threading

from langchain_core.messages import BaseMessage

from .config import CallerIdentity

# Separate conversations by (caller_id, role, conversation_id) so users never mix history.
_MAX_MESSAGES_PER_CONVERSATION = 40
_conversations_lock = threading.RLock()
conversations: dict[tuple[str, str, str], list[BaseMessage]] = {}


def get_history(caller: CallerIdentity, conversation_id: str) -> list[BaseMessage]:
    """Return prior messages for this authenticated user's conversation."""
    key = (caller.caller_id, caller.role, conversation_id)
    with _conversations_lock:
        return list(conversations.get(key, []))


def save_turn(
    caller: CallerIdentity, conversation_id: str, new_messages: list[BaseMessage]
) -> None:
    """Append this turn's messages and keep history bounded."""
    key = (caller.caller_id, caller.role, conversation_id)
    with _conversations_lock:
        history = conversations.setdefault(key, [])
        history.extend(new_messages)
        if len(history) > _MAX_MESSAGES_PER_CONVERSATION:
            del history[: len(history) - _MAX_MESSAGES_PER_CONVERSATION]


def clear_conversations() -> None:
    """Clear all stored conversation history (used by tests)."""
    with _conversations_lock:
        conversations.clear()
