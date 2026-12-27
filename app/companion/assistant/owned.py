"""The conversations VoiceMate owns, one object for the whole program: the assistant and the live conversation
read and write the same file of them."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Final

from app.companion import paths
from app.companion.assistant.conversations import OwnedConversations
from app.companion.contract import AssistantPermission

_lock: Final = threading.Lock()
_made: dict[Path, OwnedConversations] = {}


def default_owned(permission_mode: AssistantPermission) -> OwnedConversations:
    root = paths.assistant_conversations_dir()
    with _lock:
        if root not in _made:
            _made[root] = OwnedConversations(root, permission_mode=permission_mode)
        return _made[root]
