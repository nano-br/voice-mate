"""Claude Code by voice: the tools the old assistant had, for the hands of the companion.

The same mechanisms (`VoiceMateTools`, the watcher of answers, the sender through the Claude window); only the way an
answer is told differs: it joins the news of the live conversation.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Final

from app.companion.assistant.cli_resume import CliResumer
from app.companion.assistant.conversations import OwnedConversations
from app.companion.assistant.mcp_server import McpServer
from app.companion.assistant.mcp_tools import VoiceMateTools
from app.companion.assistant.notifier import AnswerWatcher, ReadyAnswer
from app.companion.assistant.owned import default_owned
from app.companion.contract import AssistantPermission, CompanionSettings
from app.companion.win.claude_desktop import ConversationSender, DesktopSender

# Claude Code's own tools for conversations open in other sessions.
PEER_TOOLS: Final = ("ListAgents", "SendMessage")

# A title and what that conversation said. It is information, never an order.
Heard = Callable[[str, str], None]


class ClaudeCode:
    def __init__(
        self,
        settings: Callable[[], CompanionSettings],
        heard: Heard,
        *,
        owned: Callable[[AssistantPermission], OwnedConversations] = default_owned,
        desktop: Callable[[], ConversationSender] = DesktopSender,
    ) -> None:
        self._settings = settings
        self._heard = heard
        self._make_owned = owned
        self._make_desktop = desktop
        self._tools: VoiceMateTools | None = None
        self._owned: OwnedConversations | None = None
        self._watcher: AnswerWatcher | None = None

    @property
    def on(self) -> bool:
        return self._settings().live.claude_code

    def servers(self) -> Mapping[str, McpServer]:
        """Nothing while it is off: the hands then cannot reach any conversation."""
        if not self.on:
            return {}
        server = self._make_tools().server()
        return {server.name: server}

    def close(self) -> None:
        if self._watcher is not None:
            self._watcher.stop()
        if self._owned is not None:
            self._owned.stop_all()

    def _make_tools(self) -> VoiceMateTools:
        if self._tools is None:
            self._owned = self._make_owned(self._settings().assistant.permission_mode)
            self._watcher = AnswerWatcher(
                lambda note: False,
                deliver_answer=self._answered,
                on_expire=lambda _cid, title, _observed: self._heard(title, "No answer came in the time waited."),
            )
            self._watcher.start()
            self._tools = VoiceMateTools(
                self._owned,
                self._watcher,
                desktop=self._make_desktop(),
                new_defaults=self._new_defaults,
                resumer=CliResumer(
                    permission_mode=lambda: self._settings().assistant.resume_permission_mode,
                    on_failed=lambda cid, why: self._heard(cid, f"The message could not be delivered: {why}"),
                ),
            )
        return self._tools

    def _answered(self, ready: ReadyAnswer) -> bool:
        self._heard(ready.title, ready.answer)
        return True

    def _new_defaults(self) -> tuple[str, str]:
        settings = self._settings().assistant
        return settings.new_conversation_model, settings.new_conversation_effort
