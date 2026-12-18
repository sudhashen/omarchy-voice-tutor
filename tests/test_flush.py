"""The voice server must hand a finished line to the voice engine when a paragraph break
follows it (the bridge sends one when Claude starts a step), not hold it until the next
sentence arrives. Drives the server's own sentence loop with a stand-in for the rest."""
import time
from types import SimpleNamespace

from speech_to_speech.LLM import base_openai_compatible_language_model as m

Handler = next(c for c in vars(m).values() if isinstance(c, type) and "_consume_events" in vars(c))
me = SimpleNamespace(
    stream=True, stream_batch_sentences=3,
    _turn_is_cancelled=lambda turn: False, _turn_is_latest=lambda a, b: True,
    _turn_allowed=lambda turn: True, _chunk=lambda turn, state, text=None, **k: text,
)
turn = SimpleNamespace(wants_audio=True, turn_id="t", turn_revision=0)
state = SimpleNamespace(clean_text="", history_items=[], reasoning={}, tools=[])
got = []


def events():
    for piece in ["I'll run the ", "save helper now.", "\n\n"]:
        yield m.TextDelta(text=piece)
    got.append("<step>")          # Claude works here; nothing more arrives for a while
    for piece in ["The token is saved. ", "It works."]:
        yield m.TextDelta(text=piece)


for out in Handler._consume_events(me, events(), state, turn):
    got.append(out)
print(got)
assert got[0] == "I'll run the save helper now." and got[1] == "<step>", got
assert "".join(g for g in got[2:] if g) .replace(" ", "") == "Thetokenissaved.Itworks.", got
print("flush test ok")
