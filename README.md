# 🤖 homelab-ai v2

Local AI stack for Linux + AMD ROCm (tested on Fedora 45, Radeon RX 9070 XT 16 GB, ROCm via `llama.cpp` & PyTorch ROCm 7.2, **Podman Quadlets**, and a functional Python CLI).
Split into **GPU modes**; only one GPU mode runs at a time and gets the whole GPU.

| Mode | What for | Status |
|---|---|---|
| `local` | OpenCode agent (Qwen4 64K), Open WebUI, voice (TTS/STT), SearXNG, vision, Obsidian RAG | ✅ |
| `media` | image / video / audio generation (ComfyUI ROCm 7.2, `:8188`) | ✅ |

## 🚀 CLI

```bash
homelab-ai local | media            # switch GPU mode (keeps Podman CPU containers up for ~1s switches)
homelab-ai switch                   # interactive mode selector (fzf / menu)
homelab-ai restart                  # restart active GPU service (reload llama-swap or ComfyUI)
homelab-ai off [--all] [-q]         # free GPU (fast-path no-op if already off; Steam: `homelab-ai off -q && %command%`)
homelab-ai unload                   # unload active model from VRAM without stopping local mode
homelab-ai status                   # mode, VRAM / GTT / RAM, loaded model, Quadlet containers, versions
homelab-ai top                      # live Rich VRAM / GTT / RAM & loaded model monitor
homelab-ai open                     # open Web UI of active mode in browser
homelab-ai logs [-f]                # journalctl logs for the active mode
homelab-ai key                      # print API key (and copy to Wayland clipboard)
homelab-ai bench [model]            # live EN coding + PL benchmark (prefill/decode tok/s + VRAM/GTT)
homelab-ai doctor                   # offline health check (binaries, models, Quadlets, secrets, disk)
homelab-ai models list              # table of catalog vs installed LLM & ComfyUI models
homelab-ai models add <id>          # download LLM or ComfyUI profile from models.yaml & sync configs
homelab-ai models new <hf-repo>     # interactive HuggingFace GGUF wizard -> models.yaml + download + sync
homelab-ai models remove <id>       # safe delete (ref-counts shared ComfyUI files!) & sync configs
homelab-ai models sync              # regenerate llama-swap.yaml, opencode.json, extra_model_paths.yaml
homelab-ai models prune             # remove orphaned model files & stale .part downloads
homelab-ai update [component]       # update llama-swap, llamacpp, comfyui, containers (podman auto-update)
homelab-ai secrets [status|pull|push] # sync .env & opencode key with OpenBao
homelab-ai obsidian sync            # sync Obsidian wiki into Open WebUI RAG & Notes
homelab-ai backup [--list]          # online SQLite + vector_db backup (rotates last 14)
homelab-ai tts clean [-y] [-d DAYS] # clean cached TTS audio files from Open WebUI Podman volume
homelab-ai init                     # idempotent setup: runtime dirs, Podman Quadlets, systemd, zsh completion
homelab-ai --dry-run <cmd>          # preview any mutating command without executing it
```

---

## 📂 Architecture (v2: clean Git vs runtime split)

The Git repository contains **only code and declarative config** (~1 MB); all binaries, models, ComfyUI checkout/venv, outputs, and `.env` live outside Git under `host.data_dir` (default `/data/homelab-ai-data`, configurable in `stack.yaml` copied from [stack.example.yaml](stack.example.yaml)):

```text
homelab-ai/                         # Git repo (code + declarative config only)
├── stack.example.yaml              # host template — copy to stack.yaml (gitignored) and customize
├── models.yaml                     # single source of truth for ALL LLM & ComfyUI models
├── stacks/
│   ├── searxng/settings.yml        # SearXNG config (mounted :Z into searxng.container)
│   └── tts/config/                 # Piper / XTTS voice map (mounted :Z into openedai-speech.container)
└── cli/                            # functional Python CLI (uv + typer + rich + httpx + pyyaml, no OOP)
    ├── pyproject.toml
    ├── tests/test_core.py          # pytest suite (offline, zero GPU)
    └── homelab_ai/
        ├── cli.py                  # entrypoint (add new feature = 1 file in commands/ + 1 line here)
        ├── core/                   # paths, config, shell, gpu, secrets, hf, render
        └── commands/               # modes, status, models, update, secrets, ops, bench, doctor, init
```

Runtime data (default `/data/homelab-ai-data`, e.g. dedicated Btrfs subvolume):
```text
homelab-ai-data/
├── .env                            # LLAMA_SWAP_API_KEY, OPENAI_API_KEY, SEARXNG_SECRET (600)
├── bin/                            # llama-swap (v280), llamacpp-rocm (b1404)
├── comfyui/                        # repo/, .venv/ (PyTorch ROCm 7.2), input/, output/, user/
├── tts/voices/                     # Piper ONNX PL/EN voices + XTTS moj_glos
├── generated/                      # generated llama-swap.yaml, opencode.json, extra_model_paths.yaml
└── models/
    ├── llm/<model-id>/             # one dedicated folder per LLM (base GGUF + PLE + LoRA + mmproj)
    └── comfyui/                    # shared ComfyUI model directories (ref-counted by `models remove`)
```

Containers run as native **Podman Quadlets** (`~/.config/containers/systemd/`):
- `local-ai.network`, `openedai-speech.container` (`:8000`), `searxng.container` (`:8888`), `open-webui.container` (`:3000`, mounts existing volume `open-webui_open-webui-data` with `AutoUpdate=registry`).
- Managed by `local-ai-containers.target` — stays up across `local` ↔ `media` switches; stopped by `homelab-ai off --all`.

---

## 🧠 LLM Models (`local` mode)

Managed declaratively in [models.yaml](models.yaml) (RX 9070 XT 16 GB, `llamacpp-rocm b1404`):

| llama-swap ID | Quant / Files | Context | Notes |
|---|---|---|---|
| `qwen4-35b-a3b` *(OpenCode default)* | `ISTA-DASLab GSQ-RCO IQ3_XXS` + `ngram-Q8_0` (PLE on NVMe) + `LPFchan v3.2` PL LoRA | 64K | ~53–63 tok/s, Dec 7 `draft-mtp`, `reasoning_effort=high`, `-np 1 -ncmoe 3` |
| `qwen4-35b-a3b-fast` | same files, `--reasoning off` | 64K | fast non-thinking mode with MTP & PL fix |
| `qwen4-35b-a3b-vision` | same files + `mmproj-Qwen4-35B-A3B-BF16.gguf` (no MTP) | 32K | native vision (screenshots / images) |
| `qwen3.8-27b` | `Qwen3.8-27B-UD-IQ4_XS.gguf` | 24K | ~34 tok/s, dense 27B 4-bit |
| `gemma-4-26b-a4b` (+ vision) | `gemma-4-26B-A4B-it-UD-IQ4_XS.gguf` + `mmproj-F16` | 16K | ~80 tok/s, Google family + vision |
| `bielik-11b-v3.2` | `Bielik-11B-v3.2-Instruct.Q6_K.gguf` | 32K | ~49 tok/s, Polish specialist (Q6_K) |
| `gpt-oss-20b` | `gpt-oss-20b-MXFP4.gguf` | 32K | ~132 tok/s, native MXFP4 |

> `homelab-ai models sync` merges **only** `providers.local.models` into `~/.config/opencode/opencode.json` (preserving symlinks and any `cloud` or other providers).

---

## 🎨 Media Models (`media` mode — ComfyUI ROCm)

All profiles are declared in [models.yaml](models.yaml) and match ComfyUI 0.48+ built-in templates 1:1 (zero custom nodes):
- **Images:** `z-image-turbo`, `flux3-klein` *(gated HF)*, `ideogram-4.6` *(gated HF)*, `qwen-image`, `krea2`
- **Upscalers:** `upscaler` (RealESRGAN x4plus), `seedvr2` (3B INT8)
- **Video:** `wan2.2-5b`, `hunyuan1.5-i2v`, `hunyuan1.5-t2v`
- **Audio / Music:** `ace-step-1.5`, `minimax-music-3`

Install or safely remove any profile with `homelab-ai models add <id>` / `homelab-ai models remove <id>` (shared files like `qwen3vl_8b_int8_convrot` and `flux2-vae` are reference-counted automatically).

---

## ⚠️ Gotchas (already handled in config)

- **Gaming / CS2:** VRAM is heavily utilized during inference. Run `homelab-ai off` before gaming — or set Steam launch options to `homelab-ai off -q && %command%`.
- **Qwen4 PLE (`mmap`) vs older MoE (`-lm none`):** Qwen4 streams its 20.5B n-gram table on demand from NVMe via `-lm mmap -lzm on -ot per_layer_token_embd=CPU`, while Gemma 4 keeps `-lm none`.
- **Cgroup RAM guards:** GPU services set `MemoryHigh=22G`, `MemoryMax=25G`, `MemorySwapMax=0`, `OOMScoreAdjust=500` so model loading never freezes GNOME/SSH or thrashes zram0.
- **Secrets:** OpenBao (configured via `secrets.openbao_addr` / `secrets.openbao_path` in `stack.yaml`) is the source of truth; `homelab-ai secrets pull` writes `data_dir/.env` (600, including `OPENAI_API_KEY` for the Open WebUI Quadlet) so local AI runs 100% offline.

---

## 🚀 From scratch

```bash
cp stack.example.yaml stack.yaml    # edit host, data_dir, LAN URL & OpenBao settings
uv tool install --editable ./cli
homelab-ai secrets pull
homelab-ai update all
homelab-ai init
homelab-ai doctor
homelab-ai default local && homelab-ai local
```

Run tests:
```bash
uv run --with pytest --directory cli pytest -v
```

---

## 📄 License

[MIT](LICENSE)

## 🧑 Author

WhoAmI (Paweł Owczarczyk)
