# Changelog

All notable changes to VoiceMate are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- **Live conversation.** Talk with VoiceMate like with a person: no key to hold and no turn to wait
  for. Speak over it and it lowers its voice at once, then stops. It takes notes while you are still
  talking, and rewrites a note when you change your mind in the middle of a sentence. It runs on your
  own Claude Code plan, and the hearing and the voice run on your processor: no graphics card, and
  no sound leaves the computer. Open it with `Ctrl+Alt+M`, from the tray menu, or with your phrase.
- **It knows VoiceMate and adjusts itself.** Ask who it is, what it can do or which shortcut calls
  it, and it answers about VoiceMate, with the user's manual at hand for the rest. Ask it to talk
  slower, to stop cutting you off, to change its voice or its name: it changes the setting at once,
  shows a notice with Undo, and "put it back" undoes it by voice. It never changes shortcuts,
  permissions or folders.
- **Claude Code by voice.** One setting, off by default: turned on (on screen or by asking), your
  companion finds, reads, messages, starts and follows your Claude Code conversations, the same way the
  assistant does, and tells you when one answers. "From now on..." rules are kept and listed in the
  settings, where you can delete them.
- **The VoiceMate signature** on the conversation window: the mark of the logo and the name, before
  the name of your companion.
- **A companion with a face.** A small plush red fox, with real fur, that leans in to listen to you,
  thinks, writes its notes and speaks with its jaw, cheeks and paws in time with the words. What it
  says shows on its face: it can be happy, curious, surprised, proud, calm or sorry. It turns its head
  to a note, a task or a question that appears beside it, and back to you. It is a whole little animal,
  not a picture: drag it to see it from the side or from behind. It lives in a window of any size, up
  to the full screen, and in a small floating version that stays over your work. On a computer without
  a graphics card it draws less by itself.
- **A phrase that wakes it up.** Record any phrase, in any language, three to five times with your own
  microphone. VoiceMate compares what it hears with those recordings, on this computer: there is
  nothing to train and nothing is sent anywhere.
- **No headset needed.** What the computer plays (the companion, a video, a call) is taken out of the
  microphone before anything listens to it, so it is not transcribed and does not interrupt.
- **Work in the background.** Ask for something that takes time (find a file, read a project, look
  something up) and the conversation goes on while Claude Code does it. When a step needs your
  permission, the companion asks you out loud.
- **Dictation without a graphics card and without WSL.** New installations on Windows dictate with
  the light engine that comes with the app. The first run downloads the speech models it needs, with
  a progress bar and a check of each file. Who already uses the engine in WSL keeps it.
- **Your words while you dictate.** A strip at the bottom of the screen shows what is being
  understood while you speak, with the fox looking over its edge. It never takes the focus, and can
  show only the words or be turned off.
- **English names sound right in Portuguese.** "GitHub", "Claude" or "pull request" in the middle of
  a sentence are said the way people say them. When it says your name wrong, write it the way it
  sounds, beside the name in the settings, and hear it again.
- **Its personality, your notes and earlier conversations.** The companion can take the personality
  you gave the assistant, keep notes in the folder you choose, and remember your last conversations on
  this computer. Ask it to forget them, or use the button in the settings.
- **Straight to a conversation.** Ask to talk straight to one of your Claude Code conversations and
  what you say goes to it until you ask for your companion back. You can also ask it to watch one, or
  to hold answers until you ask for them.
- **A first meeting** that leads you one step at a time: the downloads, Claude, the microphone, the
  voice and the phrase. You can leave at any step and come back to it.
- **Nothing changes by itself for who already uses VoiceMate.** The engine, the shortcuts and the
  window that opens from the tray stay as they were. One notice, shown once, says that you can now
  talk with VoiceMate, and the first meeting offers the new shortcut and the strip.

### Changed

- **The fox and the voices have a license of their own.** The code of VoiceMate stays open source, under
  the MIT license. The fox and the characters to come, and the voices, recordings and voice techniques that
  carry that license, are there to be used in VoiceMate, seen and studied, and they stay in it:
  see [the license](app/companion/assets/LICENSE.md).
- **The language of the interface changes at once.** Pick another one in the settings and every open
  window, the tray menu and the notices are in it, with no restart.
- **VoiceMate closes in a second or two.** The engine, the assistant and the conversations stop at the
  same time, and an idle conversation no longer holds the program open while it says goodbye to your
  MCP servers. One that is still working gets the time to write down what it did, as before.
- The documentation now presents VoiceMate as what it is today: a personal voice assistant for
  Claude Code and Claude Desktop that finds, reads, sends to, watches and starts your conversations
  and answers out loud, with local dictation as its simplest use. The README opening, the "Why
  VoiceMate" story, the feature list and the introductions of the usage, assistant, architecture
  and installation guides say so in every language. Nothing in the app changed.
- The guides describe how you start an action as "one press" (a hotkey, a macro key or mouse
  button bound to it, the tray menu, the **Talk** button) instead of tying everything to the
  keyboard shortcut. The installation guide treats the voice assistant as its fifth step, no
  longer as an optional extra.

## [0.6.0] - 2026-11-26

### Added

- VoiceMate tells you when the assistant's Claude sign-in expires, instead of going silent. The tray
  icon shows an attention badge, its tooltip and menu say "Sign in to Claude again...", and one
  notification appears. Clicking any of them opens a window with plain steps, the location of the
  `claude` program it uses, a button that copies the sign-in command, and a link to the guide in
  your language. The assistant also says it once, and the conversation shows the same advice in
  place of the raw English error. It all clears on the next answer that goes through.
- A guide page just for signing in again, in every language of the docs
  ([docs/sign-in-again.md](docs/sign-in-again.md)): what happened, the steps with pictures of the
  window and of the tray badge, which `claude` to sign in with, and what to try when the assistant
  still does not answer. The window's "Open the guide" link opens it.

### Changed

- An expired sign-in no longer puts the assistant in an error state: you can type again as soon as
  you sign in.

### Fixed

- Sending to a Claude Desktop conversation works again with Desktop 6.28899. That version turned the
  conversations of the sidebar from buttons into links, so VoiceMate found none of them and every
  send failed with "conversation missing". The Desktop profile (version 2) now looks for links.
  Installed copies pick it up on their next profile check, without a new release.
  A Desktop older than 6.28899 no longer matches this profile; the Desktop updates itself, so update
  it if sending stops working.
- The assistant knows which conversations are the latest. They are now ordered by the time of their
  last message, not by when the file last changed: the new Claude Desktop writes bookkeeping lines
  into every conversation it loads, which made old conversations look new.
- The assistant finds a conversation by any part of its title, ignoring accents and case, however
  old it is and wherever it sits in the Desktop sidebar (pinned, in a project folder or nested), and
  can send to a conversation older than the newest 100 (skill version 9).
- The runs of Desktop scheduled tasks and the one-prompt runs that other conversations start no
  longer crowd the list of conversations.

## [0.5.3] - 2026-11-16

### Fixed

- A conversation the assistant is waiting for no longer stops in silence. When its turn dies on an
  error, the assistant is told and tells you at once, even when answers are held for later. When it
  writes nothing for 10 minutes in the middle of a turn, or summarizes its context three times in
  the same turn, the assistant is told once, reads it and reports (skill version 8).
- A turn that ends on an error counts as ended. It used to look like a turn still running.
- A conversation the assistant opened comes back after VoiceMate restarts while it was working.
  The process that was just closed could still be listed as its owner, and the conversation came
  back as a new, empty one. When a conversation does continue under a new id, what the assistant
  waits for follows it.
- An assistant that writes its actions without the `version` envelope is told once to read its skill
  again, and an empty actions object is no longer logged as a problem.

## [0.5.2] - 2026-11-16

### Changed

- The assistant says one short line as soon as it gets a request that needs work ("Got it, sending it
  now"), VoiceMate speaks that line when it is written instead of at the end of the turn, and the
  result is spoken when the work is done (skill version 6).
- With VoiceMate's own conversation, an answer held for "Hear what's ready" gets its summary written
  while nobody waits: asking to hear it speaks the summary at once, with no turn of the model.
- `read_conversation` tells the assistant where a conversation is (working, finished, or quiet for a
  long time) next to its last messages, and the skill has it read and report when you ask for news
  instead of asking whether to read (skill version 7).

### Fixed

- The answer to a message sent while a conversation was in the middle of a turn is reported. Claude
  Code hands such a message to the running turn without starting a new one, and VoiceMate kept
  waiting for a turn that never began, so the assistant was never told.
- A conversation that had just been summarized no longer looks stopped: its last messages are read
  across the summary. The assistant used to see one line and say the conversation was stuck.
- Actions the assistant writes without the `version` envelope are applied instead of dropped, so a
  wait it asked for is not lost.
- Finding the Claude Desktop window no longer waits for every other window on the screen: only the
  windows of the Claude app are asked for their accessibility tree. With a program that answers
  slowly, each message to a Desktop conversation used to take many seconds longer.

## [0.5.1] - 2026-11-15

### Fixed

- A message for a Claude Desktop conversation that was pasted but not sent is typed again, up to three
  times, and VoiceMate checks that the prompt box is empty after Enter.
- A reply of the assistant without a `<voice>` block is spoken (the start of its plain text) instead
  of only shown, its actions are carried out, and the raw `<actions>` JSON is no longer displayed. A
  bare list of actions and `conversation_id` in place of `session_id` are accepted.
- Starting a conversation when four are already running no longer fails while one of them is idle:
  the one unused the longest is parked (its next message resumes it with its history). When all are
  busy, the error names them, and the skill (version 5) tells the assistant to send the request to
  one of them instead of stopping.
- A spoken line waits for an engine that is loading for up to 4 minutes (it was 90 seconds), also
  when the engine is there but too busy loading to answer in time.
- A recording longer than an external STT provider's `max_seconds` is sent in parts instead of going
  to the built-in engine, and a provider that answers `busy` is asked again for a few seconds.
- The assistant window keeps its messages when the central conversation summarizes its context; it
  used to be emptied, which looked like a restart.

## [0.5.0] - 2026-11-11

### Added

- External STT provider: VoiceMate can transcribe with a speech-to-text service you run yourself,
  through the `voicemate-stt` protocol (docs/stt-provider-protocol.md), the transcription sibling of
  the TTS provider protocol. Engine flags `--stt-engine external`, `--stt-url`, `--stt-options` and
  `--no-stt-fallback`; saved keys `stt_engine`, `stt_external_url`, `stt_external_options`,
  `stt_external_token` and `stt_fallback`; the token comes from `VOICEMATE_STT_TOKEN` and an optional
  start command from `VOICEMATE_STT_START_COMMAND`. When the provider cannot be used, the recording is
  transcribed by the built-in engine, unless `--no-stt-fallback` is given. `make stt-provider-check`
  checks a provider and `make stt-provider-example` runs a reference one.
- The assistant takes initiative: it finds the conversation you mean, reads it, asks it what it needs
  and tells you the answer, asking you only for real decisions (deleting, spending, publishing,
  matters of taste). See [docs/assistant.md](docs/assistant.md), also in Portuguese, Spanish, Russian
  and Simplified Chinese.
- Watches: "keep an eye on X" reports every turn a conversation finishes until you say stop (up to
  12 hours without a new turn), grouping turns that end close together. The "Waiting for" list is
  saved in `assistant-waiting.json` with how far each transcript was read, so a turn that ended while
  VoiceMate was closed is still reported, and an entry whose time ran out leaves with a note.
- Standing instructions: a rule you give the assistant ("from now on...") is kept in
  `assistant-instructions.json` (40 rules, 300 characters each) and followed in every session. Only a
  reply to your own words can add or remove one.
- Closed terminal, IDE and Remote Control sessions can receive a message: VoiceMate resumes the
  session in the background in its own folder, and the answer comes back like any other. It passes
  no permission mode unless you set `[assistant] resume_permission_mode` (`default`, `acceptEdits` or
  `plan`; `bypassPermissions` is refused). A message that was not delivered is reported. A session
  in use stays read only, reachable through the client's own session tools when the central has them.

### Changed

- The HTTP transport of the TTS provider client moved to `app/protocol/provider_http.py`, shared with
  the STT provider client. No behavior change.
- The assistant reads your notes vault whenever the notes help answer you, without asking first. The
  settings tab suggests the vaults Obsidian already knows.
- `assistant.json` carries `instructions`, `permission_mode` and `resume_permission_mode`, and each
  `pending` entry carries `watch` and `until`.

### Fixed

- When the assistant answers outside its reply model (it can lose the model when its conversation is
  summarized), VoiceMate tells it once, so the answer is said again and spoken instead of only shown.
  Only a reply that arrived in the current run is checked, and once.
- Starting a new turn no longer speaks or acts on the previous reply.

## [0.4.0] - 2026-11-03

### Added

- Settings > Voice > "Start command:" (`tts_start_command`): the command line that starts your custom
  voice provider. The engine runs it whenever nothing listens at the provider's address, at startup and
  again if it goes down (at most once a minute, never while the last one it started is still running),
  so the provider comes up with VoiceMate, and VoiceMate can open with Windows. A provider that is only
  slow to answer is not started again. The command runs through the shell on the engine's side (inside
  WSL when the engine runs there), without the engine's virtual environment and GPU tuning, detached
  from it;
  VoiceMate never stops the provider. It travels in `VOICEMATE_TTS_START_COMMAND`, is not logged and
  must be a single line. See [docs/tts-provider-protocol.md](docs/tts-provider-protocol.md#starting-the-provider-with-voicemate).

### Changed

- With "Voice source:" set to "The engine's voice", a sentence that finds the engine still loading its
  voice now waits for it (up to 90 seconds, trying every 5, once per outage) instead of being lost,
  and the short notices no longer fall to Windows speech: they stay on screen. "Automatic" is
  unchanged where a local voice exists; with none (outside Windows) it waits the same way.

### Fixed

- A custom voice provider that was down when the engine started no longer turned the engine's voice off
  until the engine was restarted. The voice now comes back on its own when the provider does: with a
  start command the assistant's voice waits for it, and without one it says the provider is down.

## [0.3.0] - 2026-10-29

### Added

- [docs/voice-assistant.md](docs/voice-assistant.md): the whole voice assistant flow with Claude in one
  guide, with diagrams (the two modes, how it conducts other conversations, how answers come back,
  direct mode, the voice and safety). The README section is now a short summary that links to it.
- The assistant speaks out of the box on Windows: with no voice set up in the engine, it uses the
  voices Windows already has (every language installed under Settings, Time and language, Speech),
  with nothing to download or configure. Settings > Assistant > Voice source picks "Automatic" (the
  engine's voice when it can speak, Windows' voices otherwise; the default), "The engine's voice" or
  "The voices of Windows", and Load voices and Test follow the source picked.
- A microphone button in the assistant window does what the talk hotkey does: one click records, the
  next stops and sends the text to the assistant. The line beside it shows VoiceMate's state with the
  same badge and words as the status window (recording with the elapsed time, transcribing), also for
  a recording started with the hotkey.
- [docs/install-guide.md](docs/install-guide.md): a step-by-step guide from a clean Windows PC to the
  first dictation (WSL2 and Ubuntu, the engine, the installer page by page with screenshots, the first
  run, the voice assistant, updating and uninstalling), in English, Portuguese, Spanish, Russian and
  Simplified Chinese.
- A demonstration video of the personal assistant, in Brazilian Portuguese for now, linked from the
  READMEs.

### Changed

- Nothing in VoiceMate is labeled experimental any more: the READMEs and the docs say what is tested
  and on what (Windows with an NVIDIA card, and AMD through WSL2 and ROCm 7.2 on a Radeon RX 9070 XT),
  and open with the personal voice assistant.

- The assistant's voice never speaks over a recording: whatever it has to say while VoiceMate
  records the microphone (a reply, an answer from another conversation, a short notice) waits and
  is said once the recording ends. A recording started while it speaks cuts the sentence being
  heard and says it again from its start afterwards, unless the recording is a new prompt to the
  assistant, which still silences it. Sentences already waiting in the audio device behind it are
  said again too, in order, and the voice also waits while the recording is transcribed.

### Fixed

- The voice assistant said "Claude Code was not found" when VoiceMate started at sign-in: the
  `claude` command was installed in `~/.local/bin` (or `%APPDATA%/npm`), which only a shell profile
  adds to PATH. VoiceMate now also looks in the installers' own folders. A start that failed this way
  now says "The assistant could not start" instead of asking to try again in a moment.
- The CTranslate2-ROCm build (faster-whisper on AMD GPUs) failed on a fresh machine with ROCm 7:
  CMake picked gcc for the HIP sources ("language hip not recognized"), the fork's sources predate
  ROCm 7 (rocThrust headers, hipBLAS `_v2` names), its python wrapper needs pybind11 before pip
  builds it, and the library did not find ROCm's `libomp.so`. The setup now builds with ROCm's clang,
  adapts the sources to ROCm 7 (ROCm 6 builds as before), starts over from a build folder configured
  with another compiler, embeds the path of `libomp.so` and installs the wrapper without upgrading
  numpy past what openai-whisper's numba accepts. It also builds with MIOpen now: without it the
  library installed, but every transcription on the GPU stopped at Whisper's first convolution
  ("Conv1D on GPU currently requires the cuDNN library").
- The setup now names a missing MIOpen (`miopen-hip-dev`) before it builds CTranslate2-ROCm, in the
  list of missing tools with the `apt` command that installs it, instead of failing deep inside CMake.
- The assistant says again the lines a recording cut in the order they were first heard, also with two
  recordings in a row during one reply (the third line could come back before the first two).
- A line stopped while the audio device was opening (a new question, "stop talking" or Test) is
  forgotten: it no longer comes back after the next recording.
- The voice of Windows reads the reply as plain text: a reply that begins with `<` (a tag or a
  comparison) is no longer parsed as XML, read wrong or not read at all.

## [0.2.0] - 2026-10-29

### Added

- Voice assistant (experimental, off by default): one Claude conversation, the central one, that
  conducts your other conversations. Two modes in Settings > Assistant: "VoiceMate's own
  conversation" (a Claude Code process VoiceMate starts with the `voicemate-assistant` skill and the
  `voicemate` tools to list, read and send to conversations, start one in the background, set the
  model of one it started and stop it; shown in Claude Desktop and on the phone through Remote
  Control) and "A Claude Desktop conversation" (a conversation you already have, written by a
  brief UI Automation typing that takes the foreground for about 2 seconds, read from its transcript;
  needs the Desktop open and the screen unlocked, and clears any draft in that prompt; Windows only).
  A tray entry and a window with the last 30 messages and a message box. Needs the `claude`
  command and a Claude login on this machine.
- Assistant hotkeys, in the Hotkeys tab: "Talk to the assistant" (`Ctrl+Alt+S`, the recording goes to the
  assistant instead of the clipboard), "Open the assistant window" (`Ctrl+Alt+W`), "Hear what's ready"
  (`Ctrl+Alt+R`), "Switch the assistant mode" and "Back to the assistant" (no default).
- Direct mode and voice commands in English, Portuguese and Spanish: read the last answer, go to a
  conversation, send to a conversation, talk directly to a conversation, back to the assistant, stop
  talking. No AI decides them.
- Answers from other conversations: "Answers from other conversations" is "Tell me the answer as soon
  as it arrives", "Say a short notice and keep the answer for later" (default), "Only play a sound and
  keep the answer" or "Just keep it". Held answers wait in an inbox (50 at most, kept across restarts)
  shown in the assistant window under "Answers waiting", with a blue badge and "Answers waiting: N" on
  the tray icon, an "Answer ready" sound cue, and "Hear what's ready" (tray menu, hotkey or by asking)
  for a single spoken summary of them all.
- Conversations the assistant starts (at most 4 at once, Remote Control on, remembered across restarts)
  with "New conversations use" and "With the effort" as their model and effort, and "Permissions"
  (`default`, `acceptEdits`, or `bypassPermissions`, which gives them full access to the computer).
- Settings by voice: the assistant can change a fixed catalog of settings (assistant mode, model,
  effort, permissions, answer delivery, new conversation model and effort, Desktop conversation, voice,
  voice commands, expression tags, name, personality source, Desktop profile update, skill language,
  sound and answer sound switches and volumes, dictation language, transcription mode, notifications).
  Hotkeys, files and folders, the voice engine and the engine settings are left out on purpose.
- Personality: none, a Markdown file (for example a note in an Obsidian vault) or a text you write in
  the tab. "Vault folder" tells the assistant where your notes are; it reads them only when asked.
- The skill comes in English and Brazilian Portuguese ("Skill language"), and "Custom skill" replaces
  it with a folder of your own that holds a `SKILL.md`. It still works by itself in any Claude Code
  conversation (`app/companion/assistant/skill/{en,pt-BR}/voicemate-assistant`).
- Claude Desktop profile ([docs/desktop-profile.md](docs/desktop-profile.md)): a JSON file that tells the
  driver where the Desktop's controls are, so a Desktop update is fixed by a new profile and not a
  release. VoiceMate checks the repository for a newer one when the assistant starts (switchable), and
  Settings > Assistant can check now, import, export or go back to the default. Guards in code stay:
  only the Claude Desktop process, five keys, and only while it owns the foreground.
- The assistant's docs: usage, configuration, the companion contract and the architecture diagram
  (`docs/architecture.md`, section 6.1) cover both modes, the inbox and the voice path.
- Two speech-to-text modes, switchable from the tray menu ("Transcription") or the
  settings window: CPU (faster-whisper int8 with VAD, leaves the GPU free for other work)
  and GPU (the fastest). Each mode keeps its own Whisper model. A mode that is not
  installed is installed by the companion after asking, with the download size, inside the
  engine's own environment only. `make stt-check` and `make stt-install MODE=cpu|gpu` do
  the same by hand, and `make setup` and `make configure` ask for the default mode.
- `make docs-screenshots` also renders the Assistant settings tab and the assistant window,
  and the README, `docs/usage.md`, `docs/configuration.md`, `docs/architecture.md` and
  `docs/troubleshooting.md` describe the transcription modes and the voice assistant.
- External TTS provider: a generic "Custom provider (HTTP)" voice engine for any service that follows the new
  `voicemate-tts` protocol (docs/tts-provider-protocol.md). Engine flags `--tts-engine external`,
  `--tts-url`, `--tts-external-voice` and `--tts-options`; the token comes from `VOICEMATE_TTS_TOKEN`.
  The companion has a Voice tab with the address, a voice picker loaded from the provider, a masked
  token and a Test voice button. `make tts-provider-check URL=...` checks a provider, and
  `make tts-provider-example` runs a test-tone reference provider.
- The assistant speaks: the companion sends the `<voice>` block of each reply, sentence by sentence, to the
  engine's new `/tts` endpoint (the `voicemate-tts` protocol, served by the engine with its own voice engine:
  Kokoro, or the custom provider it relays) and plays the audio while the rest is synthesized. Settings >
  Assistant has "Speak the replies" and an "Assistant voice" picker loaded from the engine, with a Test button
  (`speak_replies` and `voice` in `[assistant]`, also changeable by voice). "Stop talking", a new prompt, a
  dictation hotkey and a mode change silence it at once. When the engine cannot speak, the replies stay text
  only with one "No voice available" notice, and the short notices use the Windows voice.
- The voice pickers (Voice and Assistant tabs) are sorted by name with the default first, and typing part of a
  name filters them, for providers with hundreds of voices.
- Engine flags `--stt-mode {auto,cpu,gpu}` and `--cpu-threads`. `/health` reports where
  the engine transcribes (`stt`), and the status window shows it.

### Changed

- A microphone open that the audio system refuses is tried again by itself (3 attempts, 0.4 s
  apart) before "Microphone unavailable" shows. On WSLg the first open sometimes fails at once
  and the next one works, which used to cost a second key press.
- The status window has an "Assistant" button, shown even while the assistant is off (its window
  then says how to turn it on), with the window hotkey in its tooltip: people could not tell the
  assistant existed.
- The CPU path decodes greedily with a VAD filter, and the `gpu` mode decodes greedily:
  in the benchmark (docs/configuration.md) beam search cost time for little or no
  accuracy. `auto` keeps the configured beam.
- AMD in WSL2 goes straight to openai-whisper (ROCm): the whisper.cpp build there runs on
  the CPU. An explicit `--stt-strategy whispercpp` still uses it.
- The Claude flow now defaults to `claude-haiku-5-5` (it was `claude-haiku-4-5`), and the
  suggested larger model is `claude-sonnet-5-5`. Haiku 5.5 accepts the `effort` level, so the
  runtime now sends it.
- Models that reject disabled thinking (Sonnet 5.5, Opus 5.5, Fable, and Haiku 5.5 or Opus 5 at
  effort `xhigh` or `max`) keep thinking on instead of failing at startup, so
  `--claude-model claude-sonnet-5-5` works. Short aliases (`haiku`, `sonnet`, `opus`, `fable`)
  follow the rules of the current generation.

## [0.1.0] - 2026-10-02

First public release. It bundles everything built since the first working
transcription in March 2026: the dictation engine, the experimental Linux, WSL2 and
AMD support, the Windows tray companion with its installer, five languages and the
experimental voice conversation with Claude.

### Added

#### Dictation engine

- Toggle hotkey dictation: press `Ctrl+Alt+V`, speak, press it again, and the
  transcription lands on the clipboard, ready to paste anywhere.
- Local speech-to-text with Whisper, no cloud service involved. The default model is
  `large-v3-turbo`; `--model` picks another one (`make run-large`, `make run-turbo`).
- Pinned transcription language (`--transcription-language`: `auto`, `pt`, `en`,
  `es`, `fr`, `de`, `it`, `ja`, `ru`, `zh`), derived from `--output-lang` by default,
  so short utterances are not misdetected as another language.
- The microphone opens only while recording, on a background thread: a missing or
  stuck microphone is reported ("microphone unavailable") within about 6 seconds and
  the session returns to idle instead of blocking the hotkey.
- Sound cues for start, time-limit warning, transcription done and error, generated
  in code so they work on every platform.
- Maximum recording length with a warning at 80% (default 10 minutes,
  `--max-recording-seconds`) and a watchdog that restarts a hung process
  (`--no-watchdog`, `--watchdog-timeout`).
- Mouse side-button trigger as an alternative to the keyboard (`--input-method mouse`,
  `--mouse-button`).
- The engine can run as a headless daemon for the companion app (`make run-engine`,
  `--supervised`, `--api`, `--api-token`): a local HTTP API (version 2) that binds
  before the model loads, streams recording phases and results, and keeps each result
  until a client confirms it.

#### Platforms and GPUs

- Platform layer that detects Windows, Linux X11, Linux Wayland and WSL2 and picks the
  matching hotkey trigger and clipboard (`--platform`, `--trigger`, `--daemon-port`,
  default port 47821). The original Windows path is unchanged.
- **Experimental:** native Linux support (X11 through `pynput`, Wayland through `evdev`,
  which needs the user in the `input` group) and WSL2 support, where the engine runs
  entirely inside WSL and Windows triggers it through the local daemon.
- **Experimental:** AMD GPU support. Validated on a single card (Radeon RX 9070 XT)
  under WSL2 with ROCm 7.2. NVIDIA on WSL2 has not been tested.
- `make setup` and `make configure` detect NVIDIA, AMD or CPU, install the matching
  PyTorch build (CUDA `cu128`, AMD's ROCm wheels from `repo.radeon.com` on Linux/WSL2,
  or CPU), ask which modules to install and remember the choices in
  `~/.config/voicemate/config.toml`.
- Three speech-to-text backends: `faster-whisper` (NVIDIA and CPU), `whisper.cpp` with
  Vulkan (kept warm as a server by default, with Silero VAD) and `openai-whisper` on
  ROCm PyTorch (extra `whisper-gpu`). On AMD a layered chain uses the first backend that
  works: CTranslate2-ROCm (opt-in build), whisper.cpp, openai-whisper, then CPU. On WSL2
  openai-whisper comes before whisper.cpp, because Vulkan there only reaches a software
  renderer. Flags: `--gpu-backend`, `--whisper-backend`, `--stt-strategy`,
  `--whispercpp-mode`.
- A warning when a transcription takes more than 3 times the length of the audio (and
  at least 5 seconds), which points at a silent fallback to the CPU.
- `make doctor`: environment diagnostics (WSLg microphone and audio, `input` group,
  whisper.cpp, Vulkan device, PyTorch GPU, Claude CLI, clipboard) with a suggested fix
  for each failed check.
- Windows hotkey scripts for the WSL2 daemon (PowerShell, recommended, and AutoHotkey
  v2), with the Windows clipboard written on the Windows side and Windows
  notifications for important warnings.
- systemd user unit (`scripts/systemd/voicemate.service`) to start the engine with WSL;
  `make setup` offers to install it.

#### Companion app (Windows tray)

- Tray app (PySide6) that starts and supervises the engine inside WSL2, or attaches to
  one that is already running (for example the systemd service). It replaces the
  PowerShell and AutoHotkey scripts on Windows.
- Global hotkeys registered by the companion, changeable in Settings > **Hotkeys**; a
  chord taken by another program shows "Used by another app".
- Verified clipboard delivery: every transcription is written to the Windows
  clipboard, checked and confirmed to the engine. A transcription that could not be
  copied stays in the **Not copied** list (tray menu and status window), which
  survives restarts and crashes until you copy it or clear the list.
- Tray icon with a small corner badge for recording, transcribing and ready; a status
  window; recent results; mute sounds; engine restart and logs; **Restart WSL...**;
  **Quit VoiceMate**.
- Sound cues from built-in presets or your own WAV files, with volume control
  (Settings > **Sounds**).
- **Dictation language** (Settings > **General**): **Same as the interface** (the
  default), **Detect automatically** or one of Portuguese, English, Spanish, Russian,
  Chinese, French, German, Italian and Japanese. For the engine VoiceMate starts, it
  sets `--transcription-language` and `--output-lang` (so also the language of Claude's
  spoken answers, except with **Detect automatically**, where Claude keeps answering in
  the interface language) and restarts the engine. An engine VoiceMate only connects to
  keeps its own flags.
- Automatic recovery: the engine is restarted with backoff after a crash, and WSL is
  restarted when WSLg audio stops, following the **Restart WSL when audio fails**
  setting (**Automatically**, **Ask first** or **Never**).
- Start at sign-in, single instance, Windows taskbar identity with a jump list, the tray
  icon kept visible on the Windows 11 taskbar unless you hid it in Windows, a one-time
  tip on how to pin VoiceMate to the taskbar, and `VoiceMate.exe --command quit`.
- Optional companion on Linux (`poetry install --extras ui`, `make run-tray`): the
  engine keeps its own hotkeys, and the status window is the main window when there is
  no system tray.
- VoiceMate mark: a figure with raised arms drawn as a voice wave and a coral head;
  the tray glyph is minimal and the state shows only as a badge.

#### Installer

- Per-user Windows installer, `VoiceMate-Setup-<version>.exe` (Inno Setup): no
  administrator prompt, installs into `%LOCALAPPDATA%\Programs\VoiceMate`, adds a Start
  menu entry, and offers a desktop shortcut and start at sign-in (the latter on the first
  install only). The installer needs Windows 10 version 1809 or newer, 64-bit; the
  engine it drives needs WSL2 with WSLg (Windows 10 build 19044 or newer, or Windows 11).
- Upgrading closes a running VoiceMate, and the engine it started, before installing.
- Uninstalling removes the logs, the rendered sounds and the Not copied list, and keeps
  the settings.

#### Languages

- Engine, companion, Windows hotkey script and installer in English, Portuguese
  (Brazil), Spanish, Russian and Simplified Chinese (gettext catalogs `en`, `pt_BR`,
  `es`, `ru`, `zh_CN`).
- The engine follows `VOICEMATE_LANG` (default `pt-BR`); the companion follows its
  **Language** setting or the Windows display language, and offers to restart when the
  language changes.
- README in the same five languages.

#### Voice conversation with Claude and TTS (experimental)

- Second hotkey, `Ctrl+Alt+A`: your speech goes to Claude through the Claude Agent SDK
  and the locally installed, signed-in Claude Code CLI. The transcription is copied
  first and the answer next, so the Windows clipboard history (`Win+V`) shows both.
- Multi-turn conversation while the engine runs; the hotkey that stops the recording
  decides where the text goes; pressing a hotkey while Claude answers or speaks cancels
  and starts a new recording, keeping the conversation.
- Spoken answers through a pluggable text-to-speech layer, streamed sentence by
  sentence: Kokoro (light, runs on the CPU, extra `kokoro`), OmniVoice (the engine used
  when none is saved, extra `tts`) and VoxCPM2 (voice designed from a text description,
  extra `voxcpm`). `make setup` lets you pick Kokoro or OmniVoice.
- `--output-lang` sets the language Claude answers in (default `pt-BR`); further flags
  for the model, effort, thinking, timeout, system prompt and TTS voice
  (`make run ARGS="--help"` lists them).

#### Developer tooling

- Poetry project pinned to Python 3.12, with optional extras (`claude`, `tts`, `kokoro`,
  `voxcpm`, `whisper-gpu`, `linux`, `ui`, `all`).
- Makefile for every workflow: setup, `format`, `lint` (Ruff and strict Mypy), `test`
  (pytest), `all`, the run targets, `i18n-*` and `companion-*` (venv, lint, test, build,
  installer), `docs-screenshots` (the README images) and `release-check` (release
  consistency before tagging).
- `make stt-eval`: word error rate and split-word gate per speech-to-text backend
  against local samples, with a saved baseline.
- `.gitattributes` enforces LF line endings.
- Documentation: installation, usage, configuration, troubleshooting and architecture
  guides, `docs/wsl2.md`, `docs/companion-app.md` (architecture and API v2 protocol),
  `docs/brand.md`, `docs/releasing.md` and `CONTRIBUTING.md`.
- README overhaul in five languages, with real screenshots and diagrams.
- GitHub Actions workflows: continuous integration (companion lint and tests on
  Windows, engine lint and tests on Ubuntu), and a release workflow that builds the
  Windows installer on `windows-latest` from a version tag and attaches it with its
  SHA-256 checksum (`VoiceMate-Setup-<version>.exe.sha256`) and the release notes in
  five languages (`VoiceMate-<version>-release-notes.<lang>.md`).

### Changed

Changes made during development that matter to anyone who ran VoiceMate from an older
checkout of `main`:

- Default text-to-speech engine: OmniVoice instead of VoxCPM2 (VoxCPM2 moved to the
  `voxcpm` extra). The engine chosen in `make setup` wins over the default.
- Default voice seed mode for TTS: `off` (a fixed voice from the description) instead
  of `auto`.
- Default Claude model: `claude-haiku-4-5` instead of `claude-sonnet-4-6`, for a faster
  first answer.
- whisper.cpp runs as a warm server by default (`--whispercpp-mode server`).
- Source code and messages are English; Portuguese and the other languages come only
  from the translation catalogs.
- The engine runs one transcription at a time, and the first transcription waits for
  the background warmup.
- Code layout: `app/core/` (always installed) and `app/features/` (opt-in), with the
  command line in `app/cli/`; Claude and TTS are optional extras.

### Fixed

Bugs found while building this release; they only affected earlier checkouts of
`main`:

- Global hotkeys that stopped working under heavy CPU load, because Windows silently
  removes slow low-level hooks: the listeners are now reinstalled every 60 seconds
  (`--listener-refresh-seconds`, `--no-listener-refresh`).
- TTS quality that degraded after a few answers, and the voice description being read
  aloud in voice cloning mode.
- A Claude timeout now cancels the request and returns to idle.
- WSL2: a deadlock when stopping a recording, a missing `clip.exe` when Windows paths
  are off in `/etc/wsl.conf`, unusably slow transcription when Vulkan fell back to
  software, crackling TTS over WSLg, a slow first transcription, and words split in two
  in whisper.cpp output.
- Fresh clones always printed English because the translation catalogs were never
  compiled; `make setup`, every run target and the systemd unit now compile them.
- The engine stops cleanly on SIGTERM, also while the model is loading, and never hangs
  on stop when its API is gone.
- The Windows hotkey script recovers from daemon restarts, tells an offline daemon from
  a busy or failed one, and retries clipboard delivery instead of dropping a
  transcription.

### Security

- The local HTTP API listens on loopback only and rejects requests with an `Origin`
  header, a non-loopback `Host` header, and `GET /trigger`, so a web page cannot trigger
  a recording through the port WSL2 forwards to Windows.
- With `--api-token` (the companion's mode) every route except `/health` requires a
  bearer token stored in `~/.config/voicemate/api-token`, created with mode 0600.
- `make setup` checks the whisper.cpp binary, model and VAD downloads against pinned
  SHA-256 hashes.

### Notes for people upgrading from a source checkout

- `poetry install` alone no longer installs a GPU build of PyTorch: run `make setup`
  once (or `make configure` to change the choices), which installs the right build for
  your GPU.
- The engine needs Python 3.12 (`>=3.12,<3.13`, because AMD's ROCm wheels are cp312
  only); recreate the virtual environment if it was built on 3.13.
- Claude and TTS are optional extras: a bare `poetry install` gives dictation only.
  `make setup` installs what you pick; the `ui` extra (companion) is not part of `all`.
- Imports from `app.services` no longer exist; the code lives in `app.core` and
  `app.features`.
- The default TTS engine is now OmniVoice and the default voice seed mode is `off`: use
  `poetry install --extras voxcpm` and `--tts-engine voxcpm`, and
  `--tts-voice-seed-mode auto`, for the old behavior.
- The default Claude model is now `claude-haiku-4-5`, which ignores `--claude-effort`:
  pass `--claude-model claude-sonnet-4-6` to keep the previous model.
- The legacy PowerShell and AutoHotkey scripts only work with an engine started without
  a token (`make run`), not with `make run-engine`. With the companion on Windows, close
  them and remove their shortcuts from `shell:startup`: the companion owns `Ctrl+Alt+V`
  and `Ctrl+Alt+A`.
- If the companion reports "The engine is older than this app", update the checkout in
  WSL (`git pull`) and use **Restart engine**.

### Project history before 0.1.0

Development happened on `main` and in seven pull requests before this first release:

- [#1](https://github.com/nano-br/voice-mate/pull/1): reinstall the hotkey listeners
  periodically (Windows hook removal).
- [#2](https://github.com/nano-br/voice-mate/pull/2): MIT license, package metadata,
  English and Portuguese READMEs.
- [#3](https://github.com/nano-br/voice-mate/pull/3): voice to Claude flow
  (`Ctrl+Alt+A`).
- [#4](https://github.com/nano-br/voice-mate/pull/4): core/features modules, pluggable
  TTS with VoxCPM2, first i18n.
- [#5](https://github.com/nano-br/voice-mate/pull/5): experimental Linux, WSL2 and AMD
  support.
- [#6](https://github.com/nano-br/voice-mate/pull/6): Windows tray companion, installer,
  Russian and Simplified Chinese.
- [#7](https://github.com/nano-br/voice-mate/pull/7): choose the dictation language in
  the companion.

[Unreleased]: https://github.com/nano-br/voice-mate/compare/v0.6.0...HEAD
[0.6.0]: https://github.com/nano-br/voice-mate/compare/v0.5.3...v0.6.0
[0.5.3]: https://github.com/nano-br/voice-mate/compare/v0.5.2...v0.5.3
[0.5.2]: https://github.com/nano-br/voice-mate/compare/v0.5.1...v0.5.2
[0.5.1]: https://github.com/nano-br/voice-mate/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/nano-br/voice-mate/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/nano-br/voice-mate/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/nano-br/voice-mate/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/nano-br/voice-mate/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/nano-br/voice-mate/releases/tag/v0.1.0
