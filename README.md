# Voice tutor for Omarchy

Talk to your Linux desktop instead of typing. A local, push-to-talk voice companion for [Omarchy](https://omarchy.org) (Arch Linux + Hyprland), powered by [Claude Code](https://claude.com/claude-code) on a normal Claude subscription (no API key).

Ask it to **teach** you ("teach me how to move windows between workspaces") and it gives a show-and-tell lesson, has you try it, and checks on screen that you did. Ask it to **do** something ("make a cheat sheet on workspace 5") and it does it, asking your approval for each change. It remembers what you've learned across sessions.

I built this while learning Linux and AI on a spare laptop. It's a personal project, tested on one machine; expect rough edges.

## Screenshots

| Status badge (bottom of screen) | Approval card | Risky action: key press required |
|---|---|---|
| ![Ready badge](docs/ready.png) | ![Approval card](docs/approval.png) | ![Danger approval card](docs/danger.png) |

## Features

- **Push-to-talk:** tap Right Ctrl to talk, tap again to send. An on-screen badge shows listening / transcribing / thinking / speaking, counting seconds while it works; no badge means it's off. Your words are transcribed once, when you tap to send, so long questions don't queue behind wasted passes. Tapping to speak while it is still working interrupts that job without losing it: Claude keeps everything it has done so far, hears your new words, and carries on unless you tell it otherwise.
- **Teach or do, no modes:** it works out from how you ask whether to teach you or act for you.
- **See what it's doing:** while it thinks, a box above the badge shows its working notes ("Checking your bindings for what Super+Shift+2 does") and each step it takes: files read, searches, commands, edits. The notes are never spoken; you only hear the answer.
- **Status strip:** always on screen while it runs: model, how full its context is, and your plan's 5-hour and weekly usage with time until each resets, so you don't need a terminal to keep an eye on limits.
- **sudo with a password box:** when a system setting needs root it runs `sudo -A`; after you approve the command, a password card appears on screen. Your password goes straight to sudo and Claude never sees it. Esc cancels.
- **Switch models by voice:** say "switch to Opus" or "go back to Sonnet" (or Haiku, Fable). It restarts on that model and keeps the conversation.
- **Opus for hard tasks:** on Sonnet or Haiku it hands hard work (diagnosing something broken, multi-file changes, unfamiliar setups) to an Opus helper. The box shows the hand-off and the helper's steps; its commands still need your approval.
- **Approvals:** every command or file change shows an Allow/Deny card. Say "yes"/"no", click, or press Super+Alt+Y / Super+Alt+N. Risky actions (deleting, sudo, installing, network) need a key press; voice can only deny them.
- **Knows your setup:** loads your real key bindings (`omarchy menu keybindings --print`) and watches Hyprland events, so it can confirm "you opened a terminal".
- **Long-term memory:** uses Claude Code's built-in memory and transcripts, so it remembers what you've learned and what it changed.
- **Optional activity coach:** a recorder logs shortcuts, navigation keys and mouse-vs-keyboard use (typed text only as counts; nothing in password prompts or the lock screen), and a nightly review suggests faster ways of working.

## How it works

```
mic ─▶ speech-to-speech (local: Silero VAD, Parakeet STT, Supertonic TTS) ─▶ speakers
                    │  OpenAI-compatible chat API
                    ▼
            claude_shim.py ─▶ claude -p (headless Claude Code, one session)
                    │                 │ permission requests
              overlay.qml  ◀──────  approval_mcp.py (MCP permission-prompt tool)
```

- [huggingface/speech-to-speech](https://github.com/huggingface/speech-to-speech) does all audio locally on CPU. `patches/` adds push-to-talk, playback and transcript events to its client, and makes its server wait for the mic to close before transcribing.
- `claude_shim.py` exposes Claude Code as an OpenAI-style `/v1/chat/completions` endpoint, keeps one persistent session, and logs token use to `usage.jsonl`.
- `approval_mcp.py` is the permission prompt (`--permission-prompt-tool`); `approve` answers it.
- `run_talk.py` runs the client and writes state for `overlay.qml` (Quickshell, which Omarchy ships).
- The shim also reads Claude Code's event stream for the overlay: `<note>` text and tool calls go to `notes`, and model, context and plan usage go to `status.json` (both in `$XDG_RUNTIME_DIR/voice-tutor/`).

| File | Purpose |
|---|---|
| `start.sh` / `stop.sh` / `toggle` | Start, stop, or toggle everything |
| `ptt` | Push-to-talk toggle (bound to Right Ctrl) |
| `askpass` / `askpass-reply` | sudo password prompt on the overlay (`SUDO_ASKPASS`) |
| `voice_prompt.md` | The assistant's instructions |
| `usage.py` | Token use per session |
| `tests/run.sh` | Offline checks of the push-to-talk flow (safe while the tutor runs) |
| `activity/` | Optional recorder, summariser and nightly review |
| `systemd/` | User units for the activity recorder and review timer |

## Requirements

- Omarchy (Hyprland, Quickshell), a microphone, speakers or headphones
- [Claude Code](https://code.claude.com), logged in (`claude`), on a Pro/Max subscription
- Python 3.12 and [uv](https://docs.astral.sh/uv/)
- About 3 GB disk for models and Python packages. Runs on CPU; no GPU needed.

## GPU workstation (optional)

If a machine with an NVIDIA card is reachable over SSH (here: `pop-os` on Tailscale), the tutor runs its voice server there and falls back to this laptop when it is not. Measured 2026-12-17 on an RTX 4060: a 22 s question is transcribed in 0.05 s (laptop 5.4 s), a sentence is voiced in 0.04 s (laptop 3.4 s).

- `workstation/install-on-workstation.sh [user@host]` installs or updates it (user-level, `~/voice-tutor-server`, same commit, patches and package versions as the laptop). `workstation/bench.py` times both engines on either machine.
- `voice-server.sh` (started by `start.sh`) picks workstation or laptop and switches if the link drops. One SSH connection carries everything; nothing listens on the network. The workstation stops its server and frees the card when the tutor stops or the laptop disappears.
- `VOICE_SERVER=local ./start.sh` forces laptop-only. `voice-server.log` says which is in use and why; the server's log is `s2s.log` either way.

## Every change carries its reason

Decided 2026-12-20. This holds for any assistant or person, because the sync enforces it:

- Before editing, run `./why "one line saying why"`. `AGENTS.md` (read by most coding assistants), `CLAUDE.md` and `GEMINI.md` say so.
- `autosync.sh` will not publish a change that has no reason. It holds it, and the top bar shows "N changes need a reason".
- After 10 minutes with no reason, a model reads the change and writes one, marked "(inferred)", so the GitHub backup never stalls. An inferred reason describes what changed and guesses why.
- Reasons become the commit message and a dated entry in `docs/CHANGELOG.md`.
- The top bar shows `git N`: how many changes reached GitHub today. Click it to open the history on GitHub.
- While the tutor is running, every publish first shows a card with the reason. It publishes by itself after 15 seconds; **Publish now**, **Add to the reason** (type, Enter) and **Hold** are on the card. With no reason the card waits for you to type one. The same from a terminal: `./sync-answer ok | hold | add "text"`.
- A publish happens 2 minutes after the last change, so one job is one card.
- When the tutor is not running there is no card: changes with a reason publish directly, changes without one are held as above.

## What runs without asking

Decided 2026-12-20: asking for every command was friction without safety. The line is
"can it be undone, and does it leave this machine?", not "does it need root". Rules: `policy.py`.

| Tier | Examples | What happens |
|---|---|---|
| Runs freely | listing, editing files in your home, running programs, restarting your own services, `gio trash` | Runs at once. A card shows what and why for a few seconds. Files it changes are backed up first. |
| Asks | `rm`, passwords/keys/tokens, `ssh`, sending data to a website, `git push`, discarding uncommitted work, installing software, suspend/reboot | Allow / Deny card; key, click or a spoken yes/no. |
| Key press only | `sudo`, recursive delete, disk tools, piping a download into a shell | Allow / Deny by key or click; voice cannot allow. |

- The card's headline is the reason in plain words; the exact command is the small print.
- `./actions` lists everything the tutor did (`./actions asked` for what needed your OK, `./actions backups` for the undo copies).
- Backups live in `~/.local/state/voice-tutor/backups/<date>/` for 30 days.
- A tap on the mic stops a running job.
- `VOICE_POLICY=ask-all ./start.sh` brings back "ask for everything".
- Limits: rules match on the command text, so a script file can do things the rules cannot see; and backups cover files named in the command, not everything a program may touch.

## Your own prompt sound

Put a WAV at `sounds-local/beep.wav` and the tutor uses it for the "ready" and "approval needed" sound. That folder is not published to GitHub (this repository is public), so the built-in `beep.wav` stays the default for anyone else.

## Logs and troubleshooting

Every log line carries a date and time, and nothing is wiped on restart.

| File | What it records |
|---|---|
| `shim.log` | the bridge to Claude: turns, interruptions, restarts |
| `talk.log` | the voice client's events and every badge change (`STATE: a -> b`) |
| `run_talk.out` | what was said, and client warnings |
| `s2s.log` | the voice server (the workstation's copy streams here too) |
| `voice-server.log` | workstation or laptop, why the link dropped, each retry and its error |

- Each start moves the previous run's logs to `logs/<start time>/`; the newest 10 runs are kept.
- On the workstation, `~/voice-tutor-server/session.log` says when each session started and why it ended; older `server.log` files are in `logs/` there.
- `./collect-logs.sh` gathers all of it from both machines, plus live state, processes, sleep/wake times and Tailscale status, into `logs/bundle-<date-time>/`. Run it right after something goes wrong.
- If the workstation link drops, the tutor retries it for about 20 s, then uses the laptop and checks once a minute, switching back when the tutor is idle.

## Install

Paths below assume `~/claude/tutor`; the key bindings and systemd units use it.

```bash
mkdir -p ~/claude/vendor/speech-to-speech
git clone <this repo> ~/claude/tutor
git clone https://github.com/huggingface/speech-to-speech ~/claude/vendor/speech-to-speech/repo
cd ~/claude/vendor/speech-to-speech/repo
git checkout 728e14b            # version the patches were made against
git apply ~/claude/tutor/patches/*.patch

cd ~/claude/tutor
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e ../vendor/speech-to-speech/repo pywebrtc-audio supertonic
```

Add key bindings to `~/.config/hypr/bindings.lua` (back it up first):

```lua
o.bind("CTRL + Control_R", "Voice tutor: talk / send", "~/claude/tutor/ptt toggle", { release = true, non_consuming = true })
o.bind("SUPER + ALT + V", "Voice tutor: start / stop", "~/claude/tutor/toggle")
o.bind("SUPER + ALT + Y", "Voice tutor: allow action", "~/claude/tutor/approve yes")
o.bind("SUPER + ALT + N", "Voice tutor: deny action", "~/claude/tutor/approve no")
```

Press **Super+Alt+V**. The first start downloads models and takes a few minutes; later starts take under a minute.

### Optional: activity coach

```bash
cp systemd/* ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now activity-recorder.service activity-review.timer
sudo usermod -aG input "$USER"    # needed to read keys; log out and in afterwards
```

Note that the `input` group lets any program you run read your keyboard. Logs stay in `~/.local/share/activity-recorder/` (owner-only, 14 days).

## Settings (environment variables)

| Variable | Default | |
|---|---|---|
| `TUTOR_MODEL` | `sonnet` | Claude model to start on (switch later by voice) |
| `TUTOR_EXPERT_MODEL` | `opus` | Model of the helper that hard tasks are handed to (off when already on it, Opus or Fable) |
| `TALK_MODE` | `ptt` | `ptt` (Right Ctrl) or `over` (hands-free: end each turn by saying "over") |
| `MIC_MODE` | speakers | `headphones` enables echo cancellation instead of muting the mic while it speaks |
| `REVIEW_MODEL` | `sonnet` | Model for the nightly activity review |

## Safety and privacy

- Audio never leaves the machine. Your transcribed words, and whatever Claude reads to answer, go to Anthropic as in any Claude Code session.
- Nothing changes without approval; reading and searching don't ask.
- sudo passwords go from the overlay card through a private FIFO in `$XDG_RUNTIME_DIR` straight to sudo: never on a command line, in a file or a log, and never shown to Claude. `askpass` refuses to run unless its parent is sudo, so a command can't call it to read the password. Each sudo command asks again.
- Logs (`*.log`, `usage.jsonl`) contain your conversations and are git-ignored.
- The notes box shows file names and commands on screen while it works; keep that in mind when sharing your screen.

## Credits

[huggingface/speech-to-speech](https://github.com/huggingface/speech-to-speech) (Apache-2.0), NVIDIA Parakeet, Silero VAD, Supertonic TTS, Smart Turn, Quickshell, Omarchy, and Claude Code.

## License

MIT for this project's code. The patch in `patches/` modifies Apache-2.0 code from speech-to-speech and is offered under the same terms.
