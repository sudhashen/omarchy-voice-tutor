# Voice tutor: project history

This is the story of why the voice tutor exists and why each change was made. It was put
together on 2026-12-20 from the git history, the backup files next to the code, the
project's memory notes and the saved Claude Code conversations in which the work was done.

Most commits after 2026-12-14 have timestamp-only messages ("Auto-sync ...") because an
automatic sync pushes every change. Their reasons below come from the conversations and
notes. Where no reason could be found, the entry says **reason not recorded**.

Times are local (UTC+2). Commit hashes are short git ids.

---

## Why the tutor was built

The user had a spare Dell laptop running Omarchy (Arch Linux + Hyprland) and set out to
learn Linux and AI on it. On 2026-12-03 they asked for a "learning platform" with a
show-and-tell method: ask to learn something (for example, the Omarchy shortcuts that
matter), get a lesson spoken through the speakers, try it, and **talk back by voice rather
than type**.

Decisions made that evening, with the reasons given in the conversation:

- **Don't reinvent the wheel.** The user asked for existing open-source projects first.
  Tutor platforms had no voice, and voice engines had no tutoring, so the plan was to combine
  them. [huggingface/speech-to-speech](https://github.com/huggingface/speech-to-speech)
  was picked for the voice loop: Apache-2.0, fully local, every stage swappable.
- **Claude as the brain, with no API key.** The user only had a Claude Max subscription.
  Claude Code was already logged in, so a small local bridge (`claude_shim.py`) makes
  headless `claude -p` look like an OpenAI-style chat endpoint the voice server can call.
  A cold start took 2.2-2.7 s per reply. Keeping one Claude process running brought
  follow-ups down to about 0.7 s.
- **Push-to-talk instead of open mic.** The first tests picked up a TV and sent its dialogue
  to Claude. Replies also cut themselves off when the mic heard the tutor's own voice. A
  spoken "over" keyword worked but still mixed in stray speech. The user asked whether a
  button would be better. The answer: no saving in tokens, but fewer interruptions and no
  junk input. So Right Ctrl became tap-to-talk, with an on-screen badge whose presence shows
  the tutor is running.
- **More than a tutor.** After the first working session the user said the point was "not
  just about tutoring, it's about interacting with this computer". That led to
  **approval cards**: every command or file change has to be allowed or denied on screen,
  by key or by voice. Risky actions need a key press.
- **One assistant, not two modes** (2026-12-04 morning): the user asked why tutor and
  assistant should be separate. They were merged. Claude works out from the wording whether
  to teach or to do.
- **Long-term memory without a custom system**: after researching what others use, the tutor
  was set to use Claude Code's built-in memory and transcripts. It shares the `~/claude`
  memory folder with the terminal sessions, and transcripts are kept for years instead of
  30 days.

## Architecture overview

```
mic -> speech-to-speech (VAD, Parakeet STT, Supertonic TTS) -> speakers
            | OpenAI-compatible chat API (port 8080)
            v
      claude_shim.py -> claude -p (one persistent headless Claude Code session)
            |                   | permission requests
      overlay.qml  <---------  approval_mcp.py
```

| Part | Role |
|---|---|
| `overlay.qml` | Quickshell window at the bottom of the screen: status badge (ready / listening / transcribing / thinking / speaking), notes box, status strip, approval card and sudo password card. It reads small files in `$XDG_RUNTIME_DIR/voice-tutor/` and quits when the tutor's heartbeat stops. |
| `claude_shim.py` | The bridge. It serves `/v1/chat/completions`, keeps one `claude -p` stream-json session, limits tools, and strips `<note>` text out of speech into the notes box. It also writes model/context/plan usage to `status.json`, logs tokens to `usage.jsonl`, and handles voice model switching, the Opus helper, the context handoff guard and interrupts. |
| `run_talk.py` | Runs the speech-to-speech talk client, turns its output into badge states, plays beeps and "nothing heard", and restarts the client if the microphone disappears. |
| `voice-server.sh` | Since 2026-12-17: supervisor that runs the speech server on the workstation GPU over one SSH connection (Tailscale), or on the laptop CPU as fallback. It writes `server` (`workstation`/`laptop`). |
| `workstation/` | `session.sh` (runs the server on the workstation and stops it when the heartbeat stops), `install-on-workstation.sh`, `bench.py`. |
| `approval_mcp.py`, `approve` | The MCP permission-prompt tool behind the approval cards, and the command that answers them (Super+Alt+Y / Super+Alt+N). |
| `askpass`, `askpass-reply` | sudo password card (`SUDO_ASKPASS`). |
| `start.sh`, `stop.sh`, `toggle`, `ptt` | Start/stop everything (Super+Alt+V), push-to-talk (Right Ctrl). |
| `activity/`, `systemd/` | Optional activity recorder, summariser and nightly review ("activity coach"). |
| `patches/` | Changes to the vendored speech-to-speech code (push-to-talk client, STT hold, GPU voice, speak-before-step). |
| `tests/` | Offline checks of the push-to-talk flow, plus a few live tests. |
| `collect-logs.sh`, `logs/` | Log bundle for troubleshooting (since 2026-12-18). |
| `autosync.sh`, `autosync-watch.sh` | Commit and push on change (since 2026-12-16). |

---

## Timeline

### 2026-12-03: prototype (no commits yet)

- **What:** the speech-to-speech install, the first `claude_shim.py`, a tutor prompt grounded
  in the user's real Omarchy key bindings. Later the same evening: ready/your-turn beeps, the
  mic muted while the tutor speaks, the "over" keyword, a Hyprland event feed (so the tutor
  can confirm "you opened a terminal"), token logging (`usage.py`, `usage.jsonl`), then
  Right Ctrl push-to-talk with the overlay badge, approval cards, and the activity recorder
  with its nightly review.
- **Why:** see "Why the tutor was built". Some specific reasons:
  - Beeps fired while the voice was still playing, so the beep now waits for playback to end.
  - The mic was muted during speech because the tutor kept interrupting itself on speakers.
  - Keystroke recording was turned down for the tutor itself (it would capture passwords).
    Hyprland window and workspace events were used instead. The separate opt-in recorder logs
    shortcuts and counts only, never typed text.
  - Trimming the tool list cut the base context per turn from about 22.9k to 4.0k tokens,
    about 78% fewer tokens per turn.
  - The voice switched from Kokoro to Supertonic because Kokoro was the main latency
    bottleneck on this CPU.
- **Verified:** live spoken lessons that evening, about 27 turns. Approval card tested
  with a real "no".

### 2026-12-04: one assistant, memory, first public release

- **`1f3591e` 19:41: "Voice tutor for Omarchy: push-to-talk Claude Code companion"** (first
  commit, 25 files: everything listed above plus `patches/speech-to-speech-audio-client.patch`,
  `LICENSE`, `README.md`). Folded in that morning's work:
  - Tutor and assistant prompts merged into one `voice_prompt.md`.
  - Memory and transcript settings (see above).
  - **False "didn't hear anything", first round.** Long (~45 s) questions were transcribed
    again at every pause, and a fixed 8 s timer gave up first. Fix: the speech server uses 4
    CPU threads instead of 1 (benchmarked: 9.6 s down to 5.2 s; 6 threads was slower), and
    live transcription is off.
  - **False "nothing heard", second round.** It played whenever Claude worked silently for a
    while (a 41 s cheat-sheet build). Fix: the shim raises a "Claude is working" signal as soon
    as it has the words, and the badge stays on "thinking".
  - Personal details were removed before publishing. The repo was made public that evening at
    the user's request.
- **`85dbb33` 19:50: README screenshots** (`docs/*.png`). The user asked for screenshots.
- **`eb190bb` 20:28: "Recover automatically when the microphone disappears"** (`run_talk.py`).
  The DJI wireless mic's USB receiver dropped off the bus 5 times in 4 minutes. Each time the
  tutor lost mic and speaker but still showed "Ready". A watchdog now checks every 3 s that
  the client has a PipeWire mic stream and restarts the client if not. Verified by killing
  the audio client. Related: the receiver was moved off a hub port. See the DJI notes below.
- **`e2cc24a` 21:16: Activity recorder logs input devices only when they change**
  (`activity/recorder.py`). After the user joined the `input` group, the recorder wrote a
  "capturing devices" line every 30 s. Now it writes one only on change.
- **`c7ba461` 22:41: Tutor adds newly learned shortcuts to the cheat sheet**
  (`claude_shim.py`, `voice_prompt.md`). The user noticed a new screen-recording shortcut had
  not appeared on the cheat-sheet widget on workspace 5 and asked for a rule. The tutor may now
  edit `~/.local/share/cheatsheet/cheatsheet.txt` without an approval card, and the prompt
  tells it to append every new shortcut learned.
- **Related desktop change:** DJI mic set up (collar placement, no windscreen indoors, slider
  on L, a mono service because the receiver sends only the left channel). Decided from A/B
  recordings the user listened to.

### 2026-12-13: see what it is doing; switch models

- **`691fe0e` 23:12: "Show working notes and plan status on screen; switch models by voice"**
  (`claude_shim.py`, `overlay.qml`, `voice_prompt.md`); **`86ac8ee`** README.
  - **Notes box.** The user wanted to see what the tutor is thinking and referencing, like
    the running commentary in a terminal session, but kept **silent** aloud. Claude now writes
    `<note>` text, which the shim strips from speech and shows (with each file read, search,
    command and edit) in a box above the badge.
  - **Status strip.** The user wanted model, context, and 5-hour/weekly usage with reset times
    without opening a terminal. The figures come from the headless session's own events.
  - **Voice model switch and Opus helper.** The user asked whether the model changes with
    task difficulty, then said "build both". "Switch to Opus" restarts Claude on that model
    and re-seeds the conversation. On Sonnet/Haiku, hard tasks go to an Opus helper that runs
    in the foreground so its answer stays in the turn.
  - **Verified:** against a test copy of the overlay and bridge. Then the live tutor was
    restarted.
- **Standing rule set that day:** make things repeatable with scripts rather than Claude's
  judgment each time.

### 2026-12-14: sudo password card; context handoff guard

- **`c22d665` 05:35: "sudo with a password card on the overlay"** (`askpass`,
  `askpass-reply`, `claude_shim.py`, `overlay.qml`, `voice_prompt.md`, README). The user wanted
  the tutor to make system setting changes and type the sudo password into an on-screen
  prompt. Commands run as `sudo -A`. After the red approval card, a password card appears. The
  password travels through a private FIFO to sudo and is never on a command line, in a file, in
  a log, or visible to Claude. `askpass` refuses to run unless sudo is its parent. Verified
  with a real `sudo -A true`. The user also asked that every finished change be documented,
  committed, pushed and the tutor restarted without asking.
- **Context handoff guard** (`claude_shim.py`, backup `claude_shim.py.bak.20261214`, committed
  later in `3447f09`). The user wanted work saved before a context reset. At 70% and 85%
  context fill the shim adds a hidden instruction asking Claude to save a handoff note to
  memory. Takes effect after a restart. Check `shim.log` for "context N% full". Whether it
  has fired in real use: not recorded.
- **Related system change:** closing the lid now suspends even on external power
  (`/etc/systemd/logind.conf.d/30-lid-external-power.conf`, backup in home). Suspend was
  confirmed working (s2idle only. The sleep LED doesn't blink because the firmware lacks S3).
  This matters later: the workstation link must survive suspend.

### 2026-12-16: one transcription per question; auto-sync

- **`3447f09` 13:44** (`run_talk.py`, `overlay.qml`, `start.sh`, `claude_shim.py`,
  `patches/speech-to-speech-audio-client.patch`, new `patches/speech-to-speech-ptt-hold-stt.patch`,
  new `tests/`, README, `.gitignore`). Backups: `run_talk.py.bak.20261216`,
  `overlay.qml.bak.20261216`, `start.sh.bak.20261216`.
  - **Problem:** the user heard "I didn't hear anything" and then an answer a few seconds
    later, and wanted a clearer sign it was still working. In the logs, a 108 s question took
    111 s end to end. In push-to-talk mode the server still ran its own turn detection, so
    every pause started a full "final" transcription of everything said so far: 11 passes,
    178 s of transcription for one question. The "nothing heard" timer was a guess.
  - **Fix:** the server holds final transcription while the mic file says "open" (one pass
    per question). The client prints real "TRANSCRIPT: done/failed" events. `run_talk.py` gets
    a "transcribing" state, and "nothing heard" now only comes from a real empty or failed
    transcript (the timer becomes a safety net of 60 s + 2x speech length). The overlay shows
    "Transcribing your words..." with a seconds counter. `start.sh` exports the mic file to the
    voice server too. The context guard from 12-14 was included in this commit.
  - **Verified:** offline tests (`tests/run.sh`). Measured 2026-12-17: the wait for STT after
    the mic closes fell from 3.4-6.9 s to 1.3-1.9 s. End to end barely changed, because Claude's
    time plus 6-11 s before the voice starts dominated.
- **`2689433` 13:46: auto-sync watcher** (`autosync-watch.sh`; `autosync.sh` arrived in
  `3447f09`). The user said syncing to GitHub should be automatic and never asked about. The
  first version was a 5-minute timer. The user objected that polling is wasteful when nothing
  changes for long periods, so it was replaced the same day by an inotify watcher (user service
  `tutor-autosync.service`, 30 s debounce). `*.bak.*` files are git-ignored.
- **`f5c00bc` / `51af0ff` 13:47-13:48:** a `# watcher test` line added to and removed from the
  README, to test the watcher.
- **Planned, not started:** letting the tutor drive Chrome via Claude in Chrome.

### 2026-12-17: stuck badge, lost replies, interrupts; speech moves to the workstation GPU

- **TTS latency diagnosis (no code change).** Supertonic ran at about real time on the laptop
  CPU, and a whole 2-3 sentence chunk was synthesised before anything played, giving 6-11 s
  to first audio. Options were offered. The user put changes on hold pending research. The GPU
  move later that day largely made this moot.
- **`07529de` 14:25: badge stuck on "Transcribing"** (`run_talk.py`, backup
  `run_talk.py.bak.20261217`). The user saw "Transcribing" while Claude was researching, two
  false "nothing heard" messages, and replies that never came. A second diagnosis found the
  server holds a turn's transcript events on purpose until Claude's first words arrive, so any
  turn where Claude works for more than about 60 s hit the safety net. Fix: if Claude already
  has the words, show "thinking", and never say "nothing heard" while Claude works. The tutor
  itself made and pushed this change during the incident. It was later reviewed and kept.
- **`8f5d3ae` 14:36 + `03e7edb` 14:38: tapping during work no longer destroys it**
  (`claude_shim.py`, backup `claude_shim.py.bak.20261217`; `run_talk.py`; tests
  `test_interrupt.sh`, `fake_client_retap.sh`). Re-tapping to report the bug had cancelled
  Claude twice (once 2 min 18 s into a job) and restarted it, losing the work and most of the
  context. The user chose to fix the tap first. The shim now sends Claude a stream-json
  interrupt instead of restarting. Claude keeps its context and is told it was talked over and
  should carry on. A restart remains only as a 20 s fallback. A re-tap while a turn is pending
  shows "thinking", not "nothing heard". Verified: offline tests, plus a live test where a code
  word was remembered after talking over a long reply. Known leftover: words spoken over a
  pending turn are merged with that turn's earlier words (harmless now that context is kept).
- **`ebf8e88` 14:56 / `46aabcf` 15:33 / `7ac918d` 15:34 / `c4a6f8a` 15:38 / `220cfe6` 15:41:
  speech server on the workstation GPU.** Files: `workstation/bench.py`,
  `workstation/install-on-workstation.sh`, `workstation/session.sh`, new `voice-server.sh`,
  `patches/speech-to-speech-supertonic-gpu.patch`, `start.sh`, `stop.sh`, `run_talk.py`,
  README. Backups: `start.sh.bak.20261217`, `stop.sh.bak.20261217`.
  - **Why:** the user asked whether their workstation's 8 GB NVIDIA card would help. They had
    noticed their cloud dictation tool was nearly instant. Using it would have meant audio
    leaving the machine, a word cap, and another vendor patch. The card keeps audio on their
    own network. The user already reached the workstation from a Mac over Tailscale and asked
    for the same setup here.
  - **How:** the laptop joined the tailnet and got an SSH key for the workstation. Everything
    on the workstation is user-level in `~/voice-tutor-server` (no sudo; that machine also runs
    other work). `voice-server.sh` opens one SSH connection: `-L 8765` for the speech server,
    `-R 18080` so it can reach the laptop's bridge. It mirrors the mic state and sends a
    heartbeat, and falls back to the laptop if the workstation is unreachable. `session.sh`
    stops the server and frees the card when the heartbeat stops. GPU voice needed
    `onnxruntime-gpu`, `nvidia-curand` and a small patch. `c4a6f8a` made ssh run in the
    foreground so a dropped link is noticed at once, and shows "loading" (not "ready") while the
    client reconnects.
  - **Measured:** a 22 s question was transcribed in 5.35 s on the laptop and 0.05 s on the
    RTX 4060. One sentence was voiced in 3.40 s on the laptop and 0.04 s on the GPU. Start to
    ready went from 45 s to 12-29 s. About 2.2 GB of video memory is used. Fallback was tested
    with `VOICE_SERVER=local`, and reconnecting after a deliberately cut link worked.
  - **Gotcha:** `stop.sh` kills by command-line pattern, so a shell whose command mentions
    those process names is killed too.

### 2026-12-18: wake recovery, logging, speaking before a step

- **`734ffb8` 06:24 + `9ea1ab9` 06:25 + `6a75b4b` 06:29: logging good enough to troubleshoot**
  (`claude_shim.py`, `run_talk.py`, `start.sh`, `voice-server.sh`, `workstation/session.sh`,
  new `collect-logs.sh`, `.gitignore`, README). Backups `*.bak.20261218` and
  `session.sh.bak.20261218`.
  - **Why:** the user asked whether logging was set up well enough. It wasn't. Logs were wiped
    on every start, `shim.log` and `talk.log` had no timestamps, and the error from the
    workstation check was thrown away. Checking them also found a real bug: after an overnight
    suspend the tutor fell back to the laptop, because the first workstation check after waking
    failed and was never retried. It stayed there.
  - **Fix:** every line is timestamped. Badge changes are logged as `STATE: a -> b`. Each start
    moves the previous run's logs to `logs/<start time>/` (newest 10 kept; git-ignored because
    they contain conversations). `collect-logs.sh` bundles logs from both machines. After a
    dropped link, `voice-server.sh` makes 6 tries (about 20 s), then uses the laptop and checks
    once a minute, switching back when the badge is idle. `session.sh` records why each session
    ended.
  - **Verified:** a 9 s sleep (the link survived) and a 2-minute sleep (the workstation stopped
    its server, and the laptop reconnected 30 s after waking). Then five real spoken turns went
    through the workstation cleanly: transcription instant, the badge moved from Transcribing to
    Thinking within a second, the voice started under 1 s after Claude's first words.
- **`242e696` / `dc1dfd1` 06:51 + `b3262b0` 06:52: speak the line said before a step**
  (`claude_shim.py`, `run_talk.py`, new `patches/speech-to-speech-speak-before-step.patch`,
  tests `test_flush.py`, `fake_client_pretool.sh`, `test_pretool.sh`).
  - **Why:** in that spoken test, a line such as "I'll run the save helper now" was heard about
    18 s late. The voice server only releases a sentence when the next one starts, and it groups
    sentences, so the line waited for the command to finish.
  - **Fix:** when Claude starts a tool call, the shim sends a paragraph break. The patched server
    treats that as "speak everything pending now". After that line, the badge returns to
    "thinking" rather than "ready".
  - **Verified:** offline tests, and a live bridge test (break at 2.1 s, answer at 9.8 s).
    By voice: not recorded.

### 2026-12-20: remote test, speech-location label, top-bar plugin

- **Remote speed test (no code change).** From away from home, the user asked whether speech
  through the workstation was as fast as on the LAN. The tutor was on the laptop at the time:
  the link had dropped at about 14:58, and the once-a-minute check had not switched back yet.
  Only the voice-server supervisor was restarted, so the conversation stayed alive, and speech
  moved back to the workstation GPU over Tailscale (direct path, about 30 ms ping). A 5.8 s
  sentence was transcribed in 0.04 s, the same as on the LAN. Why the link dropped: not recorded.
- **`fea2ba1` + `a4e8c3a` 15:04: speech-location label** (`overlay.qml`, backup
  `overlay.qml.bak.20261220`). The user wanted to see whether speech was running on the laptop
  or the workstation. The status strip now starts with green "speech: workstation GPU" or amber
  "speech: laptop", read from the `server` file that `voice-server.sh` writes.
- **Top-bar plugin** (outside this repo: `~/.config/omarchy/plugins/dhashen.voicetutor/`,
  `manifest.json` + `VoiceTutor.qml`). The user felt the bottom badge wasted screen space
  when the Omarchy top bar is always visible. The tutor critiqued it: always-on facts suit the
  bar, but the approval, password and notes cards need space and clicks. The user agreed to
  split them. The new bar widget shows tutor state, GPU/Laptop, model, context, and 5-hour and
  week usage (reset times on hover). A click acts like Right Ctrl. It watches the runtime files
  instead of polling, with one 3 s timer to check the heartbeat is fresh. It was built as a user
  plugin, copying the existing microphone plugin's pattern, so no Omarchy files changed.
- **Bar layout** (`~/.config/omarchy/shell.json`, backup `shell.json.bak.20261220`). The new
  widget overlapped the centre modules, so indicators, weather, world clock and clock moved to
  the left after the workspaces, and the voice-tutor widget sits alone in the centre.
- **Still open from that design:** the agreed second half, where the bottom overlay appears only
  for approvals, passwords and notes and otherwise hides, is not in `overlay.qml` yet. The bottom
  badge and strip still show.
- **Commit messages.** The user pointed out that auto-sync commits say nothing about *why*.
  This history file was written in response, and a script to build meaningful commit messages
  was proposed in the same conversation. As of this writing `autosync.sh` is unchanged.

---

## Open items (as of 2026-12-20)

- Speak-before-step (12-18) has not been confirmed by voice.
- Recovery after a long real suspend works in tests. The 12-20 drop to the laptop was not
  diagnosed.
- The bottom overlay should only appear when needed (agreed 12-20, not built).
- Context handoff guard: no record yet of it firing in real use.
- Words spoken over a pending turn are still merged with that turn's earlier words.
- TTS still synthesises whole chunks. This matters only on the laptop fallback.
- Chrome control for the tutor: planned 2026-12-16, not started.
- Better auto-sync commit messages: proposed 2026-12-20.

## Where to look

- Code backups: `*.bak.YYYYMMDD` next to each file (git-ignored, local only).
- Logs: `shim.log`, `talk.log`, `run_talk.out`, `s2s.log`, `voice-server.log`, older runs in
  `logs/`. Run `./collect-logs.sh` first when something goes wrong.
- Setup and troubleshooting: `README.md`.
