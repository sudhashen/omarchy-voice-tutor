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
