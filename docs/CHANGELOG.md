# Changelog

Every change with the reason behind it, newest last. See HISTORY.md for the story.

## 2026-12-20 15:18
- (no reason recorded)
  Files: autosync.sh docs/HISTORY.md 

## 2026-12-20 15:18
- Show why each change was made: commit messages now carry the reason, plus a changelog and a project history
- Overlay status line shows whether speech runs on the workstation GPU or the laptop, so a silent fallback is visible
- New top-bar widget (dhashen.voicetutor, in ~/.config/omarchy/plugins) shows tutor state, speech server, model, context and usage; frees the bottom of the screen
  Files:  

## 2026-12-20 15:19
- Fix autosync listing zero files when only docs change
  Files: autosync.sh 

## 2026-12-20 15:20
- (no reason recorded)
  Files: overlay.qml 

## 2026-12-20 15:21
- Bottom overlay now shows only for approvals, password prompts and working notes; pill and status line moved to the top bar (showPill=true restores them)
  Files: overlay.qml 

## 2026-12-20 15:24
- Fix: approval card never appeared after the 15:21 change, so the tutor sat on "thinking" waiting for an Allow nobody could see. The window's visibility was tied to its own cards' visibility, which is always false while the window is hidden; it is now tied to the data (pending approval, password prompt, notes). Fixed from a Claude Code session; backup overlay.qml.bak.20261220.
  Files: overlay.qml 

## 2026-12-20 15:25
- Record the reason for the overlay visibility fix in the changelog
- The 15:24 sync had no reason; the approval card could not appear because the window visibility depended on its own hidden cards.
  Files: docs/CHANGELOG.md docs/WHY-PENDING.txt 

## 2026-12-20 15:30
- New rules file that sorts each action into runs freely / asks / key press only (first part of the approval change the user approved on 2026-12-20) (reason added afterwards: the sync ran before the reason was written)
  Files: policy.py 

## 2026-12-20 15:31
- Approval server now applies those rules: free actions run with a backup, a notice and a log line; tests for the rules (reason added afterwards: the sync ran before the reason was written)
  Files: approval_mcp.py tests/test_policy.py 

## 2026-12-20 15:32
- Approval card leads with the plain-language reason; new "Doing this now" card for actions that run without asking (reason added afterwards: the sync ran before the reason was written)
  Files: overlay.qml 

## 2026-12-20 15:33
- Most actions now run without asking: only deletes, secrets, anything leaving the machine, software installs and session-ending commands ask, and sudo / recursive delete / disk tools need a key press (user decision 2026-12-20: approving every command was friction without safety)
- Approval card now leads with the plain-language reason and shows the command as small print; a "doing this now" card shows free actions; changed files are backed up automatically and every action is logged (./actions)
  Files: README.md claude_shim.py collect-logs.sh tests/run.sh voice_prompt.md actions 

## 2026-12-20 15:34
- Live test for the approval rules (a harmless command must run without asking, an rm must ask); second sync corrected the test itself (reason added afterwards: the sync ran before the reason was written)
  Files: tests/test_policy_live.sh 

## 2026-12-20 15:35
- Live test for the approval rules (a harmless command must run without asking, an rm must ask); second sync corrected the test itself (reason added afterwards: the sync ran before the reason was written)
  Files: tests/test_policy_live.sh 

## 2026-12-20 15:44
- Bar widget said "Tutor off" after every tutor restart: its file watches did not survive the run folder being deleted and recreated, so it now re-reads while the heartbeat is stale. Also fixed two errors in it (colours from the theme palette; a function named "left" clashed with a built-in). A copy of the plugin is now kept in bar-plugin/.
  Files: bar-plugin/ 

## 2026-12-20 15:49
- Bar lost the context / 5-hour / week figures after every restart because the status file sat in the run folder that stop.sh deletes: a second copy is now kept in ~/.local/state and written at start. Context always shows (0% on a new session). Apify month-to-date spend added to the bar and tooltip (read at start and after turns, at most every 10 min).
  Files: claude_shim.py 

## 2026-12-20 15:50
- Bar widget: always show context, and add Apify spend (repo copy of the plugin) (reason added afterwards: the sync ran before the reason was written)
  Files: bar-plugin/dhashen.voicetutor/VoiceTutor.qml 

## 2026-12-20 15:56
- Bar: removed the second mic indicator from the centre (the one by the system icons stays). Tutor widget now colours each piece: state (ready green, listening red, transcribing amber, thinking blue, speaking purple) and context / 5-hour / week / Apify by urgency (green under 60%, amber from 60%, red from 85%). Fixed colours, because the current theme defines red and yellow as greens.
  Files: bar-plugin/dhashen.voicetutor/VoiceTutor.qml 

## 2026-12-20 15:58
- Changelog: filled in the reasons for six of my syncs today that went out before I had written the reason
  Files: docs/CHANGELOG.md docs/WHY-PENDING.txt 

## 2026-12-20 16:01
- Reasons are now enforced by the sync itself, for any assistant or person: a change with no reason is held (shown on the bar), an AGENTS.md / CLAUDE.md tells assistants to write the reason first, and after 10 minutes a model writes a reason marked "inferred" so the backup never stalls (user request 2026-12-20)
  Files: docs/WHY-PENDING.txt 

## 2026-12-20 16:03
- Bar shows when a change is being held for lack of a reason; hold marker file now always exists so the bar can watch it; tutor's own expert helper told to use ./why first
  Files: README.md autosync.sh claude_shim.py voice_prompt.md AGENTS.md CLAUDE.md GEMINI.md why 

## 2026-12-20 16:05
- Bar widget copy with the needs-a-reason indicator; and the sync watcher missed changes made while a sync was running (it only listened between runs), so it now listens continuously
  Files: autosync-watch.sh bar-plugin/dhashen.voicetutor/VoiceTutor.qml 

## 2026-12-20 16:15
- Every sync now shows a card with the reason before publishing (user request 2026-12-20): it publishes by itself after 15 s, the user can add to the reason or hold it, and it waits for the user when no reason was given; quiet period before a sync raised to 2 minutes so one job is one card
  Files: autosync-watch.sh autosync.sh sync-answer 

## 2026-12-20 16:16
- On-screen card for every publish to GitHub: shows the reason with a 15 s countdown and Publish now / Add to the reason / Hold buttons; asks for a reason when none was given
- (added by the user) Tested live by Claude through the same path the card buttons use
  Files: overlay.qml 

## 2026-12-20 16:16
- Document the publish card in README and AGENTS.md, and restart the watcher so the 2-minute quiet period applies
  Files: AGENTS.md README.md 

## 2026-12-20 16:28
- Bar shows how many changes were published to GitHub today (even zero), and clicking that number opens the tutor's GitHub history (user request 2026-12-20)
  Files: README.md autosync.sh bar-plugin/dhashen.voicetutor/VoiceTutor.qml 

## 2026-12-20 16:50
- Prompt sound replaced with the user's own chirp clip (user request 2026-12-20). The clip is kept in a git-ignored folder because this repository is public and the clip is not ours to publish; the original beep stays as the default
- User wanted audible confirmation when the microphone opens (Right Ctrl tap) and when speech is sent, so added two short soft ticks; the your-turn chirp is unchanged.
- Changes were never published because the tutor's own log files kept resetting the two-minute quiet timer; the watcher now ignores the logs folder.
  Files: .gitignore README.md approval_mcp.py autosync-watch.sh run_talk.py make_ticks.py tick_open.wav tick_send.wav 

## 2026-12-25 10:27
- Pause Spotify while the user talks to the tutor and resume it when the tutor is done, as the user asked
  Files: run_talk.py 

## 2026-12-25 10:42
- Tell the tutor it can skip Reddit when the user says so by voice (research --web), because a spoken question went to a Reddit brief that was not needed
  Files: voice_prompt.md 

## 2026-12-25 10:53
- Tutor research now always goes on the portal with --auto: it runs at once unless a guess about the user matters, then the tutor asks by voice; Reddit only on the user's word (user asked for every query to be recorded without always stopping)
  Files: voice_prompt.md 
