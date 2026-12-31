#!/usr/bin/env bash
# Install isolated Apple Silicon (M-series 24GB) AI multimodal engines for Smitharness.
# Never pollutes ~/.smitharness/venv or sibling apps; each heavy model runs in its own ephemeral venv.
set -euo pipefail

export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
STATE_DIR="${SMITHARNESS_STATE_DIR:-$HOME/.smitharness}"
VENDOR_DIR="$STATE_DIR/vendor"
ENVS_DIR="$STATE_DIR/media_envs"
MOTION_DIR="$STATE_DIR/motion_library"

mkdir -p "$VENDOR_DIR" "$ENVS_DIR" "$MOTION_DIR"

echo "=== 1/5 Ensure soundfile (OGG + WAV) in main agent venv ==="
uv pip install --python "$STATE_DIR/venv/bin/python" soundfile

echo "=== 2/5 Install ACE-Step 1.5 (local AI Music BGM) ==="
if [ ! -d "$VENDOR_DIR/ACE-Step-1.5" ]; then
  git clone --depth 1 https://github.com/ACE-Music/ACE-Step-1.5.git "$VENDOR_DIR/ACE-Step-1.5"
fi
uv venv --python 3.12 --clear "$ENVS_DIR/audio-music"
uv pip install --python "$ENVS_DIR/audio-music/bin/python" \
  torch torchaudio torchvision \
  "transformers>=4.51.0,<4.58.0" "diffusers>=0.37.0" \
  scipy soundfile loguru einops accelerate toml \
  numba vector-quantize-pytorch diskcache \
  mlx mlx-lm pywavelets huggingface_hub safetensors
uv pip install --python "$ENVS_DIR/audio-music/bin/python" --no-deps -e "$VENDOR_DIR/ACE-Step-1.5"

echo "=== 3/5 Install TangoFlux 515M (local AI Foley/SFX) ==="
if [ ! -d "$VENDOR_DIR/TangoFlux" ]; then
  git clone --depth 1 https://github.com/declare-lab/TangoFlux.git "$VENDOR_DIR/TangoFlux"
fi
uv venv --python 3.12 --clear "$ENVS_DIR/audio-sfx"
uv pip install --python "$ENVS_DIR/audio-sfx/bin/python" \
  torch torchaudio transformers diffusers accelerate soundfile scipy numpy tqdm huggingface_hub safetensors einops sentencepiece protobuf datasets pyyaml
uv pip install --python "$ENVS_DIR/audio-sfx/bin/python" --no-deps -e "$VENDOR_DIR/TangoFlux"

echo "=== 4/5 Install mflux + Hunyuan3D-2.1-mlx (local MLX Concept + Image-to-3D PBR) ==="
uv venv --python 3.12 --clear "$ENVS_DIR/gen-3d"
uv pip install --python "$ENVS_DIR/gen-3d/bin/python" \
  mflux pillow trimesh numpy scipy huggingface_hub pyyaml \
  mlx-arsenal scikit-image PyMCubes xatlas pymeshlab omegaconf rembg onnxruntime \
  diffusers einops accelerate torchvision opencv-python fast-simplification
if [ ! -d "$VENDOR_DIR/Hunyuan3D-2.1-mlx" ]; then
  HY3D_TMP="$(mktemp -d "${TMPDIR:-/tmp}/sh-hy3d.XXXXXX")"
  trap 'rm -rf "$HY3D_TMP"' EXIT
  curl -fSL --retry 3 https://api.github.com/repos/dgrauet/Hunyuan3D-2.1-mlx/zipball -o "$HY3D_TMP/hy3d.zip"
  mkdir -p "$HY3D_TMP/extract" && unzip -q "$HY3D_TMP/hy3d.zip" -d "$HY3D_TMP/extract"
  mv "$HY3D_TMP/extract"/* "$VENDOR_DIR/Hunyuan3D-2.1-mlx"
  rm -rf "$HY3D_TMP"
  trap - EXIT
fi

echo "=== 5/5 Build local Humanoid Motion Capture BVH Library ==="
SMITHARNESS_MOTION_DIR="$MOTION_DIR" "$STATE_DIR/venv/bin/python" "$STATE_DIR/repo/deploy/setup-motion-library.py"

echo "=== Media Engine Probe ==="
"$STATE_DIR/venv/bin/smitharness-media" status
