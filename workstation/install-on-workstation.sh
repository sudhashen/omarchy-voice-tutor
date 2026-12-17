#!/usr/bin/env bash
# Install (or update) the tutor's voice server on the GPU workstation, from the laptop.
#   ./install-on-workstation.sh [user@host]      default: dhashen@pop-os (over Tailscale)
# Everything lands in ~/voice-tutor-server on the workstation, user-level only (no sudo,
# no system packages, nothing else on that machine is touched). Safe to run again.
# Same upstream commit, same patches and same package versions as the laptop.
set -euo pipefail
HOST="${1:-dhashen@pop-os}"
HERE="$(cd "$(dirname "$0")" && pwd)"
TUTOR="$(dirname "$HERE")"
VENDOR="$TUTOR/../vendor/speech-to-speech/repo"
COMMIT=$(git -C "$VENDOR" rev-parse HEAD)
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
git -C "$VENDOR" diff > "$T/local.patch"
uv pip freeze --python "$TUTOR/.venv/bin/python" | grep -v -E '^(-e|speech-to-speech)' > "$T/constraints.txt"
ssh "$HOST" 'mkdir -p ~/voice-tutor-server'
scp -q "$T/local.patch" "$T/constraints.txt" "$HERE/bench.py" "$HERE/session.sh" "$HOST:voice-tutor-server/"
ssh "$HOST" COMMIT="$COMMIT" bash -s <<'REMOTE'
set -euo pipefail
cd ~/voice-tutor-server
export PATH="$HOME/.local/bin:$PATH"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
[ -d repo/.git ] || git clone -q https://github.com/huggingface/speech-to-speech repo
git -C repo fetch -q origin
git -C repo checkout -q -f "$COMMIT"          # -f: drop the previously applied patch
git -C repo apply ../local.patch
[ -d .venv ] || uv venv -q --python 3.12 .venv
uv pip install -q --python .venv/bin/python -c constraints.txt -e repo pywebrtc-audio supertonic
# GPU build of the voice engine's runtime (installed after, so it overlays the CPU build),
# plus the one CUDA library it needs that PyTorch does not bring along.
ORT=$(uv pip list --python .venv/bin/python 2>/dev/null | awk '$1=="onnxruntime"{print $2}')
uv pip install -q --python .venv/bin/python "onnxruntime-gpu==$ORT" nvidia-curand
chmod +x session.sh
.venv/bin/python -c "import onnxruntime as o; print('onnxruntime', o.__version__, [p for p in o.get_available_providers() if 'CUDA' in p])"
.venv/bin/python -c "import torch; print('torch', torch.__version__, 'cuda', torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else '')"
echo "installed in ~/voice-tutor-server"
REMOTE
