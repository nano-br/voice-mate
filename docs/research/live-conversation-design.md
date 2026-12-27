# Live conversation: design

A real time voice conversation with an animated companion on screen: it listens while it talks, can be interrupted at any moment, takes notes while the person is still speaking, wakes up with a phrase the person recorded, ignores what the computer itself is playing, and runs on an ordinary machine with no graphics card. Back to the [README](../../README.md).

This file is the source of truth for the work on the `feat/live-conversation` branch: decisions, measured numbers and what is left.

## 1. What people get

| Feature | What it means |
|---|---|
| Live conversation | Talk normally. No key to hold, no turn to wait for. |
| Interrupt at any time | Speaking over the assistant lowers its voice at once and stops it when it was a real interruption. A "hum" or "right" does not stop it. |
| Notes while you speak | Finished sentences reach the assistant before the turn ends. It writes what it understood on screen and rewrites a note when the person corrects themselves. |
| Wake phrase | Any phrase, in any language, recorded three to five times with the person's own microphone. A comparison, not a training. |
| No headset needed | What the computer plays (the assistant, a video, a call) is removed from the microphone before anything listens to it. |
| A character | A small plush creature with a body, ears, a notepad and lip sync. Full window, compact panel or a small floating view. |
| Runs on the processor | Speech recognition, voice, wake phrase and echo removal use the CPU only. The conversation itself is the person's own Claude Code. |
| Guided first run | Downloads, microphone, echo check, Claude sign-in and wake phrase, one step at a time. |

## 2. Processes

```mermaid
flowchart LR
    subgraph comp["Companion (VoiceMate.exe)"]
        ui["Live views<br/>QML, character"]
        orch["Conversation<br/>state machine"]
        brain["Talker<br/>Claude Code, Haiku"]
        work["Tasks<br/>Claude Code, background"]
        store["Model store<br/>download, verify"]
    end
    subgraph eng["Light engine (VoiceMateEngine.exe)"]
        io["Microphone, loopback, playback"]
        aec["Echo removal, noise, VAD"]
        stt["Rolling recognition"]
        turn["End of turn, interruption"]
        tts["Voice, lip sync"]
        wake["Wake phrase"]
        dict["Dictation"]
    end
    io --> aec --> stt --> turn
    aec --> wake
    aec --> dict
    tts --> io
    orch <-->|"JSON lines on stdin and stdout"| eng
    orch <--> brain
    orch --> work
    orch --> ui
    store -.->|"files"| eng
```

- The **light engine** is a child process of the companion. It is the only one that loads onnxruntime, sherpa-onnx and the audio libraries: the companion keeps its import boundary (`tests/test_import_boundary.py`), and takes numpy for the fur of the fox alone.
- Live messages travel as JSON lines on stdin and stdout (`app/protocol/live.py`): no port is open, and the end of stdin ends the engine.
- With `engine_mode = "light"`, the default of a new installation on Windows, the same process also dictates. The controller of the companion does not know the difference: `LightDaemon` (`app/companion/live/light_daemon.py`) answers the calls of the WSL engine's API v2 inside the companion, with the same event journal and the same rules of delivery, so the clipboard, the hotkeys, the retries and the list of what was not copied are the ones that already existed. No port is open.
- With the WSL or an external engine the light one runs the live conversation only.
- One microphone owner and one copy of each model: dictation and conversation share them. While the person dictates, the conversation hears nothing.
- What is not needed is not in memory: the voice is loaded when somebody is going to talk and everything leaves ten minutes after the last use. A person who only dictates never loads the voice.

## 3. Audio path

1. Microphone and loopback of the default output, both turned into 16 kHz blocks of 10 ms (`audio/resample.py`: one matrix product per block, any device rate).
2. The microphone is held 30 ms so that the reference is never late (`audio/aligner.py`). WASAPI loopback sends nothing while nothing plays: a missing reference is silence.
3. WebRTC audio processing: echo canceller 3, noise suppression, high pass filter. About 10 ms of CPU per second.
4. Silero VAD on windows of 32 ms.

Measured (loudspeaker simulation, delays of 5 to 400 ms): false speech on echo alone 82 % to 0 %; word error rate while talking over the assistant 87 % to 14 % (5 % without echo).

## 4. Hearing

- **Recognition** is offline models decoded again and again over the open segment, every 400 to 600 ms (never more than a third of the time spent decoding). 96 ms of silence are already a reason to look, because it may be the end. A sentence is *committed* when its final punctuation was there in two passes and something follows it. A segment longer than 6 s is cut at its last committed sentence, and one longer than 14 s at its longest breath, so decoding it again stays cheap.
- **End of turn**: Smart Turn v3.2 (33 ms) plus text cues. The model alone sees only 29 % of the unfinished sentences, so a connector, a comma or an unfinished list also ask for patience. A finished sentence ends the turn after 0.7 s of silence, an unfinished one after 1.7 s. Somebody who has already said several sentences gets up to half a second more, and so does somebody we cut off before. Waiting costs almost nothing, because of the next point.
- **Speculation**: 220 ms of silence are told to the companion as a pause. The answer starts to be written there, its first sentence becomes sound, and it is only played when the turn is confirmed. If the person goes on, it is thrown away and the text is merged.
- **Interruption**: 120 to 160 ms of voice lowers the assistant by 15 dB; about half a second with real words, or a single "wait" or "no", stops it. A grunt ("hum", "right") does not. The assistant is told which words were heard before it stopped.
- **Wake phrase**: speech embeddings every 80 ms, compared with the recorded takes by subsequence DTW (18 ms of processor per second, and only while somebody speaks). The sound alone found 35 of 36 phrases with one false alarm in 23 minutes of phrase times speech; a rhyme can fool it, so the recognizer then reads those two seconds and the words have to match what it understood when the phrase was recorded. A request said in the same breath is kept: the turn begins at the phrase and the phrase is taken out of the text.
- **Dictation** is one text from the start to the end of the recording, however long the pauses. The recognizer gets the time without the long silences (0.6 s of each is kept), because the models lose what is said after a long pause inside the same clip. The words that will not change any more and the ones that still may travel to the strip at the bottom of the screen while the person speaks. Word error rate live: 4.6 % in Brazilian Portuguese, 4.5 % in English.

## 5. Models

| Pack | Content | Download | Memory | Use |
|---|---|---|---|---|
| `core` | Silero VAD, Smart Turn, speech embeddings, lip sync | 13 MB | 60 MB | always |
| `stt-pt-light` | FastConformer Portuguese, int8 | 135 MB | 185 MB | Portuguese, light tier (WER 12.9 %) |
| `stt-eu-light` | FastConformer, ten European languages, int8 | 107 MB (138 MB on disk) | 185 MB | English, Spanish, Russian, light tier |
| `stt-quality` | Parakeet TDT 0.6b v3, int8 | 672 MB | 725 MB | 25 languages, quality tier (WER 4.4 % in Brazilian Portuguese) |
| `stt-zh` | SenseVoice small, int8 | 237 MB | 250 MB | Chinese |
| `voice` | Supertonic 3, int8, ten voices | 146 MB | 420 MB | speech in 31 languages, not Chinese |
| `voice-pt` | Kitten TTS 2 Mini, int8, one person in three manners | 92 MB | 230 MB | speech in Portuguese, as in Brazil |

Neither of the voices speaks Chinese yet. The first run picks the quality tier when the machine has 7 GB of memory and four logical processors or more, and a light one otherwise. Portuguese takes the quality tier on every machine: its only light pack, `stt-pt-light`, is licensed for non-commercial use only (CC BY-NC 4.0) and is never picked automatically: the person chooses it knowing that. Every licence is shown before the download.

Windows throttles background processes (EcoQoS): the engine asks for full speed (`SetProcessInformation`, `ProcessPowerThrottling`), otherwise the voice is several times slower (2597 ms instead of 693 ms for the same sentence in the slowest case that was measured, on an i5-13400F).

### The voice from Brazil

The voice of the thirty-one languages learned its Portuguese in Lisbon. In Portuguese another model speaks (`app/light/speaking/kitten.py`): Kitten TTS 2 Mini, which learned with people from Brazil, reads sounds instead of letters and makes them in one step. What was missing around it:

- **From letters to sounds** (`app/light/speaking/portuguese/`). The usual program for that is under the GPL, which this one cannot carry, so the rules are written here: where the stress falls, open, closed and nasal vowels, what two words do to each other when they meet; numbers, hours, dates, money and units in words; and the English words of an office the way a Brazilian says them.
- **The model is cut in two** (`app/light/speaking/graph.py`). Before there is any sound it has already decided how long, how high and how strong each one will be. The file is cut at that point, in memory, and the engine works on those numbers.
- **Manner and moods.** Sure of itself and close to the ear, never thin or childish: the hissing sounds are weaker, the ends of the sentences linger a little, and what is hard between 2 and 5 kHz is lowered. Each mood of the face moves the same numbers a little, so the voice and the face agree.
- **One person in three manners.** Of the people that the model brings for Portuguese, one has a clean voice; the others leave noise or half breaths between the phrases and are not offered, and mixed into hers they made it thin and foreign. So the choice is between manners of her as she is: the usual one, a calm one and a lively one.
- **Without the hiss.** The network leaves a broad noise over every vowel, above 3 kHz. It does not come from the eight-bit weights (the full ones do the same) nor from the random numbers inside the model (nothing changes without them), so it is cleaned after each bit of sound: a comb that knows the pitch averages each turn of the voice with its neighbours, and what is above 4.3 kHz is lowered by 5 dB while a vowel lasts. The consonants stay as they are. A voice is only offered when at least 95.6 % of its voiced sound is harmonic and the bands of 2.5 to 5, 5 to 9 and 9 to 16 kHz stay 34, 37 and 44 dB under the loudest moments, which is where the measure agreed with a careful ear.
- **A bit at a time.** The first half takes about 60 ms for a whole sentence. The second one makes half a second of sound, and then longer and longer stretches while the previous ones are heard. They end where the voice is weakest and share a few frames with the next, whose wave begins in the phase where this one was. The first sound is there after 0.3 s on three threads, however long the sentence is; it was 0.5 to 1.5 s when the sentence was made at once, which is still what happens on a processor that could not keep up. An interruption stops the work between two bits.

### The accent and the names

The other voice, in Portuguese, says the s that closes a syllable ("espera", "dois") as in Lisbon in more than half of the cases. Other spellings only help sometimes, so the sound itself is mended (`app/light/speaking/accent.py`): the network of the lips and the spectrum find each noise, the letters say whose it is, and a "sh" where an s closes a syllable becomes an s with the timbre measured in that voice. It costs 1.5 % of real time and touches nothing else.

English words inside another language ("GitHub", "Claude", "server") are written for the voice the way they sound (`app/light/speaking/pronounce.py`); the captions keep the word. The spellings were chosen by measure: the voice says each one in four sentences and the recognizer has to understand it. The person can also teach how a name sounds, beside the names in the settings.

## 6. The talker and the tasks

- One persistent `claude -p` child in `stream-json` mode, Haiku unless the person chooses another model, low effort, no thinking, no tools, its own system prompt. First token in 490 to 640 ms, a note in 0.6 to 0.7 s, an interrupt in 2 to 68 ms. It uses the person's Claude Code sign-in.
- Every message to it begins with a tag, and `app/companion/live/prompts.py` is where they are defined:

  | Tag | Meaning |
  |---|---|
  | `[listening]` | What was said since the last message, while the person is still speaking. The answer is only notes: `+ text` adds one, `=2 text` rewrites the second, `-2` removes it, `.` when there is nothing to note. So "ten, no, eleven" rewrites the same note. |
  | `[go 14:05]`, `[go again 14:05]` | The whole turn and the time on the person's clock: answer. "Again" when they went on before hearing the answer, which is forgotten. |
  | `[cut]` | It was interrupted; these are the last words that were heard. |
  | `[result 1]` | What came back from a task. |
  | `[ask 1]` | A task needs a permission. It comes alone: the talker asks that and nothing else, and writes `<allow 1>` or `<deny 1>` when the person answers. |
  | `[notes]` | The person changed the notes by hand. |

- In its answers, `<task>` starts one, `<note>` keeps something of this turn, `<bye>` ends the conversation and a single dot is silence. `<happy>`, `<curious>`, `<surprised>`, `<sorry>`, `<proud>` and `<calm>` go to the voice and to the face. None of it reaches the captions.
- What a task brought counts as told when it was heard, not when it was written: whoever interrupts it, or closes the window, hears it at the next pause.
- The talker has no tools. When something has to be done it writes a task tag; the companion runs it in a background Claude Code process with the person's permission mode and gives the result back. The conversation goes on meanwhile, and a finished task *raises the hand*: it waits for a pause instead of cutting the person.
- A task follows the permission mode the person chose for the assistant (at first it may edit files and has to ask for the rest) and runs on Sonnet unless they choose another model, two at a time at most. Searching and reading the web are never asked about. When a step needs permission, the question is asked by voice, and nothing that comes inside a result or a request is taken as an order.
- A "yes" allows only what the person heard being asked. A question goes to the talker alone, one at a time, and counts as asked when most of it was heard; the next one waits for the answer. When a result is told before they answer, the question is asked again after it. A "no" is always accepted, and the window shows every question with its own buttons.

## 7. The character

A plush red fox that has to look like a real toy, strand by strand, from wherever it is seen. No real time renderer draws fur like that on an ordinary laptop, so the light is computed once, in the workshop, and what the application carries is what was learned from it.

- **One solid animal, made of soft tufts.** The fox is a cloud of about 120 thousand small blots of colour, long where a hair is long and soft where it ends (a posed 3D Gaussian splatting). There is no photograph in it and nothing is swapped for anything else, so it can be turned all the way around with the hand while it talks, and every movement is the movement of one body.
- **Learned from photographs.** The fox is sculpted, groomed with hundreds of thousands of strands and path traced, in some seventy poses and from all around: standing still, waving, with its paws on the belly, on the heart and at the chin, with its head to every side, speaking, laughing, half asleep. A program then moves, turns, sizes and paints the tufts until their pictures are the photographs, also in poses and from places it was never shown. Each tuft keeps how its colour changes with the side it is seen from and with where the light comes from, and how much the rest of the body shades it: a lifted arm leaves no shade behind on the belly.
- **What bends is a sum.** Nineteen bones carry the body, the head, the ears, the arms and the tail. The fur around the mouth, the lids and the arms bend in ways bones cannot tell, so all their places were worked out beforehand and reduced to the shapes that explain them best: 24 for the mouth, 26 for the lids of each eye, 10 and 12 for the arms (`fox/fur.py`, `fox/lids.py`). Where a tuft is now is the middle shape and some of each of the others. The processor only finds out how much of each: the graphics card adds them up, lays the lids on the balls of the eyes and moves the fur of the face with the small expressions (`shaders/settle.frag`).
- **Only what can be seen is painted.** Soft tufts lie many layers deep, and most of what they cost is what nobody sees: the other side of the fox, and what is under the fur. From which of 128 sides each tuft shows was found out in the workshop, by looking at the fox from everywhere in three thousand poses. From the front a quarter of them, and from elsewhere more than a third, are neither sorted nor painted, and nobody can tell the pictures apart.
- **How a picture is drawn** (`fox/brush.py`, through `QQuickRhiItem`, LGPL, no Qt Quick 3D). First each tuft finds out where it is and in which light, one pixel of a small table for each; what is close to the floor gets the shade of it. What is solid inside of an open mouth gets a small smooth picture of its own, and its shape goes once more, without colour, to where the fur is painted, so each hides what is behind it. Then the tufts are painted one over the other, from the farthest to the nearest, and the balls of the eyes hide those behind them: a tuft that goes into a ball fades there, or the edge of the eye would be a saw. Last the fur goes over its shadow on the floor and over the room, and the eyes are painted where the lids leave them open. The order from far to near is kept while nothing has moved enough to change it.
- **The film belongs to the finished point.** The photographs give an orange no blue until it is quite light, and then a lot, and never let it become a pure red. A tuft cannot learn that, for its colour is a plain sum, so the last step does it (`shaders/fur.glsl`). Then a dye turns the hue of the point to that of a red fox and leaves its light alone, for a gain on the three colours would have made mustard of it. The light from behind, which takes the colour of the state, comes last: before, it turned the orange into neon. It is soft, as light between hairs is: one small copy of the finished picture tells what the fox covers, another how much light comes out around it, and each point of the fur reads that one once.
- **The eyes are balls, lit like those of an animated film.** Each pixel of them follows the light through a clear cornea to an iris that lies right behind it. The iris is lit from across: brown strands that are brightest on the side away from the window, a soft dark ring around them, and a pupil that opens and narrows but leaves most of them to be seen. One small light is reflected and nothing else, for with a whole room on the wet surface they were the glass eyes of a stuffed animal. It goes along with most of a turn of the head and keeps clear of the lids, so there is a light in every look.
- **The lids are fur, and they keep still.** An open eye shows all of its iris, with nothing around it but a thin edge of dark skin, and the fur of the face goes right up to that. The corners of an eye are fixed and no lid ever turns around the ball. A word moves neither of them, and only a happy mood lifts the lower one, up to a third of the eye. A lid that comes down wears the coat of the forehead as far as it is shut, while the fur of the brow above it stays where it is. Halfway its edge is level, or it would look mean, and shut it is a line of short lashes under a light, puffy lid. The program follows the tufts along these edges, so the painted eye ends exactly where the fur is. Who looks at an eye from the side sees less of it than who looks into it, with a fox as with a person: the farther round one stands, the nearer both lids come to each other, and what they leave open is half an almond with its point to the back.
- **What it costs** (26 December 2026, i5-13400F, a window of 1280 by 800 at 60 pictures a second, with other work on the computer): 16 to 34 % of one logical processor with a graphics card while they talk, 17 to 23 % while it sleeps, and 335 to 341 MB for the whole program; the small window takes 16 to 21 %, asleep 11 %, and 270 MB. The graphics card (RX 9070 XT) is done with a picture of the fox in 0.15 ms. An integrated chip has not been measured: on paper it takes some of the 16 ms there are for each picture, and whoever does not make it in time is spared.
- **A computer that cannot keep up is spared** (`pace.py`). When most pictures come late it gets half of them, with the lights of the room drawn from a few points: 11 to 16 % here. If that is not enough, the fox is also drawn smaller, and with fifteen pictures a second. Where there is no graphics card and the processor has to draw, it is so from the start, with another fox made out of the first one (`fur-thin.npz`): neighbours that look and move alike became one tuft, down to 40 thousand, with a mouth of a quarter of the triangles at most that opens in the same place, and then it posed next to the first fox until their pictures were as good as the same, with a price on every point it paints: 110 to 125 % of one logical processor while they talk, 74 to 82 % while it sleeps, and 225 to 232 MB. The better pictures are tried again after a minute, and ever less often if they do not last: the computer may only have been busy. Qt asks for every picture a second time when an item draws by itself, so there each step of the clock is worth one.
- **It looks at whoever talks with it.** Aside it looks when it thinks or when a note, a task or a question appears beside it, and while nobody talks also after the pointer, and now and then just to see what is there.
- **A mouth has weight, and this one is a fox's.** It opens along the whole muzzle, and the lower jaw is one straight bone: seen from the side its edge is a straight line in every shape of the mouth and in every mood, for no expression stretches what sits on it. Shut, only a little of a small round chin shows under the upper lip, whose soft edge hangs over it. Speech is in the jaw, the cheeks and the tongue, never in lips that push out: a muzzle has none, and faking them is what makes such a face uncanny. For an "o" the corners come forward, as those of a dog that howls, and from the side it is an open mouth like any other. Each part follows the sounds at a speed of its own and sets off that much earlier, so one shape runs into the next instead of taking its place from one frame to the other. A vowel opens the mouth wide, what lies between two of them nearly shuts it, and the sounds made with it shut (m, b, p) shut it within two or three frames, however short they are. The cheeks come after the jaw, swing past it and fill while the mouth is shut; a broad sound pushes them up, and the nose rises a little with every mouth that opens.
- **The inside of the mouth is solid, and it was worked out from a skull** (`fox/jaws.py`, `mouth.npz`). Where each tooth stands, how far it leans and how much room there is for the tongue come from the measures of the skull of a red fox, fitted to this muzzle. What shows of it follows photographs of foxes: from the front hardly a tooth, stout lower canines that lean outwards, a little pink gum, a lower lip that covers most of it, and a dark that begins right behind the front of the tongue. That dark is painted, for nothing in a small mouth is worth computing where light goes. The opening between the lips is a window: the program knows both edges in every shape of the mouth, opens the fur between them, and keeps it shut where they touch. From the side one looks through the front of the mouth at what is behind it, dimmed by its dark. And nothing appears under the jaw when it goes down: the fur of the neck goes on upwards inside of the head, and gives way to it.
- The rig and the animator are plain Python with springs (0.3 ms per frame). What is left to sum for the tufts and to sort takes numpy about two milliseconds more while it speaks. Only the fox needs numpy: it is loaded beside the interface, and the companion starts without it.
- Lip sync comes from the audio (a 48 unit network, 12 mouth shapes, 100 frames per second) and word times from aligning the text to it. The voice from Brazil knows which sound comes when before it makes any, so there the mouth and the words come from its plan. Both processes share the performance counter, so the mouth and the captions follow the sample that is playing.
- States are behaviours: it leans in with its ears up while it listens, holds a paw at its chin while it thinks, yawns and nods off before it waits for the wake phrase, starts when it is interrupted, waves when somebody arrives. While it speaks, every strong word takes the head to another place and the hips the other way, and the paw that tells something goes up on one word and down on the next, to the end of the sentence: whoever stops moving halfway looks switched off. The mood of the answer adds its own face, ears, gestures and mouth: who is sorry speaks with a small one, its corners down in every word. A surprise is told in two moments: it ducks with its eyes shut for less than a tenth of a second, and then everything flies up and the eyes grow, ball and lids together, the fur around them giving way. Its paws shake for a moment, and it smiles only once it knows what it was. Out of joy they shake one after the other, now and then, while it tells you about it.
- Reduced motion is respected.
- The proportions of its head and the way its mouth opens follow [Fox](https://sketchfab.com/3d-models/39f97fe58f0b47ce80b6e02814001dd7) by pxltiger, a model under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The sculpture, the fur, the eyes and the animation are our own.

## 8. Privacy

- Audio never leaves the machine and is never written to disk. Wake phrase takes are kept as embeddings, not as sound.
- Only text goes to Claude, through the person's own Claude Code.
- While it waits for the wake phrase, sounds are only compared with the recorded takes. When one of them seems to be the phrase, those two seconds are transcribed on this computer to confirm it, and thrown away when they are not.
- Uninstalling removes the models and the recorded phrases.

## 9. State of the work

| Part | State |
|---|---|
| Market research, model and echo benchmarks, wake phrase, talker latency | Done |
| `app/protocol/live.py`, `app/modelstore`, `app/light` (hearing, speaking, wake phrase, echo removal, dictation, accent) | Done, tested with a simulated room |
| Companion core (`app/companion/live`), talker, tasks, spoken permission | Done, tested with a scripted engine and with the real Claude Code |
| Character, live windows, first meeting, settings, dictation strip, tray, hotkeys | Done, seen off screen in five languages |
| Second program in the installer | Done |
| Measuring what the fox costs on an integrated graphics chip | Next |
| First use with a real microphone, loudspeaker and room | Next |
| A Chinese voice | Later |
| Guides for the people who use it, in five languages | Next |
