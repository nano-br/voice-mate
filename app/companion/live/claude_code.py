"""Claude Code by voice: the tools the old assistant had, for the hands of the companion.

The same mechanisms (`VoiceMateTools`, the watcher of answers, the sender through the Claude window); only the way an
answer is told differs: it joins the news of the live conversation.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Mapping
from typing import Final

from app.companion.assistant.cli_resume import CliResumer
from app.companion.assistant.conversations import OwnedConversations
from app.companion.assistant.mcp_server import JsonObject, McpServer, Tool, ToolError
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
        self._held: list[tuple[str, str]] = []  # answers that wait to be asked for

    @property
    def on(self) -> bool:
        return self._settings().live.claude_code

    def servers(self) -> Mapping[str, McpServer]:
        """Nothing while it is off: the hands then cannot reach any conversation."""
        if not self.on:
            return {}
        server = self._make_tools().server()
        more = [
            Tool(
                "watch_conversation",
                "Watch a conversation and tell the person when it answers.",
                {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]},
                self._watch,
            ),
            Tool(
                "ready_answers",
                "The answers that arrived and were not announced, and how many conversations are still waited for. "
                'For "what is ready?": say all of it in one short summary.',
                {"type": "object", "properties": {}},
                self._ready,
            ),
        ]
        return {server.name: McpServer(server.name, [*self._make_tools().tools(), *more])}

    def titles(self) -> list[tuple[str, str]]:
        listed = json.loads(self._handler("list_conversations")({"limit": 100, "query": ""}))
        return [(str(entry["id"]), str(entry["title"])) for entry in listed if entry.get("title")]

    def send(self, conversation: str, title: str, text: str) -> None:
        """On its own thread: writing through the Claude window takes a while."""

        def deliver() -> None:
            try:
                self._handler("send_to_conversation")({"id": conversation, "text": text})
            except ToolError as error:
                self._heard(title, f"The message could not be delivered: {error}")

        threading.Thread(target=deliver, name="direct-send", daemon=True).start()

    def _handler(self, name: str) -> Callable[[JsonObject], str]:
        return next(tool.handler for tool in self._make_tools().tools() if tool.name == name)

    def _watch(self, args: JsonObject) -> str:
        conversation = str(args["id"])
        title = dict(self.titles()).get(conversation)
        if title is None:
            raise ToolError(f"no conversation on this computer has the id {conversation}")
        assert self._watcher is not None
        self._watcher.watch(conversation, title)
        return "watching"

    def _ready(self, _args: JsonObject) -> str:
        ready, self._held = self._held, []
        return json.dumps(
            {"answers": [{"title": title, "answer": answer} for title, answer in ready],
             "still_waiting_for": len(self._watcher.watching()) if self._watcher else 0},
            ensure_ascii=False,
        )  # fmt: skip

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
        if self._settings().assistant.answer_delivery in ("sound", "silent"):  # they asked not to be told
            self._held.append((ready.title, ready.answer))
        else:
            self._heard(ready.title, ready.answer)
        return True

    def _new_defaults(self) -> tuple[str, str]:
        settings = self._settings().assistant
        return settings.new_conversation_model, settings.new_conversation_effort
