# 🤖 homelab-ai — local AI on ultradev

Local AI stack on the desktop PC **ultradev** (Fedora 45, Radeon RX 9070 XT 16 GB, ROCm via `llama.cpp` & PyTorch ROCm 7.2).
Split into **modes**; only one GPU mode runs at a time and gets the whole GPU.

| Mode | What for | Status |
|---|---|---|
| `local` | chat (Open WebUI), opencode (64K), voice, web search, image input, Obsidian RAG | ✅ |
| `media` | image / video generation (ComfyUI ROCm 7.2, `:8188`) | ✅ |

```bash
homelab-ai local | media            # switch GPU mode (stops the other GPU mode, keeps CPU containers up)
homelab-ai switch                   # interactive mode selector (fzf / menu)
homelab-ai off [--all]              # free the GPU (--all also stops CPU containers)
homelab-ai status                   # mode, loaded models / ComfyUI, VRAM / GTT, containers
homelab-ai top                      # live VRAM / GTT & loaded model monitor
homelab-ai open                     # open Web UI of the active mode in browser
homelab-ai key                      # print API key (and copy to Wayland clipboard)
homelab-ai secrets [status|pull|push] # sync .env & opencode key with OpenBao (source of truth)
homelab-ai update [component]       # update llama-swap, llamacpp-rocm, ComfyUI, and containers
homelab-ai models [list | get ...]  # list GGUF/ComfyUI models or download ComfyUI models
homelab-ai default <mode|off>       # mode started at login/boot (linger is on)
homelab-ai logs [-f]                # logs of the active mode
```

---

## 📂 Layout

```bash
homelab-ai
├── bin/
│   ├── homelab-ai          # mode switcher (-> ~/.local/bin/homelab-ai)
│   ├── _homelab-ai         # zsh tab-completion (-> ~/.oh-my-zsh/completions/_homelab-ai)
│   ├── llama-swap          # not in git: github.com/mostlygeek/llama-swap releases (v278)
│   └── llamacpp-rocm/      # not in git: github.com/lemonade-sdk/llamacpp-rocm (b1395, ubuntu-rocm-gfx120X)
├── models/                 # not in git: GGUF files + comfyui/ checkpoints shared by all modes
├── local-ai/
│   ├── config/llama-swap.yaml      # full-context chat & vision models
│   ├── config/opencode.json        # OpenCode v2 config (-> ~/.config/opencode/opencode.json)
│   ├── open-webui/                 # Open WebUI + SearXNG (compose), .env with secrets (600)
│   ├── tts/                        # openedai-speech (Piper PL voices + XTTS)
│   ├── scripts/                    # start.sh, stop.sh, sync-obsidian.sh, backup-openwebui.sh, clean-tts-cache.sh
│   └── systemd/                    # local-ai.target, services, daily backup timer
└── media-ai/
    ├── config/extra_model_paths.yaml   # points ComfyUI to ~/Projekty/personal/homelab-ai/models/comfyui
    ├── scripts/download-models.sh      # downloads Z-Image-Turbo / FLUX.2-klein / Qwen-Image / Wan 2.2 / LTX-2.3
    ├── systemd/                        # media-ai.target + media-ai-comfyui.service (:8188)
    ├── ComfyUI/                        # not in git: github.com/comfyanonymous/ComfyUI
    └── .venv/                          # not in git: Python 3.12 + PyTorch 2.14.1+rocm7.2
```

---

## 🧠 local

| Service | Port | Notes |
|---|---|---|
| llama-swap | `:8080` (LAN, API key) | loads one model on demand (`${PORT}`), unloads after 5 min (`ttl: 300`) |
| Open WebUI | `:3000` (also `openwebui.homelab.whoaminet.it` via proxy) | STT Whisper `large-v3-turbo` (`pl`), Knowledge `Obsidian wiki` |
| SearXNG | `127.0.0.1:8888`, `searxng:8080` in compose | web search for Open WebUI, JSON API |
| openedai-speech | `127.0.0.1:8000` | TTS (localhost only), voice `gosia` (plus `darkman`, `bass`, `justyna`, `moj_glos`) |

Models in `local` mode (RX 9070 XT, `llama.cpp` ROCm `b1395`):

| llama-swap name | File (`models/`) | Context | Speed |
|---|---|---|---|
| `qwen3.6-35b-a3b` (opencode default) | `Qwen3.6-35B-A3B-UD-IQ3_S.gguf` | 64K | ~90 tok/s, thinks first |
| `qwen3.6-35b-a3b-fast` | same file, `enable_thinking=false` | 64K | ~85 tok/s |
| `flint-v1.1` | `flint-v1.1-UD-Q2_K_XL.gguf` | 64K | 39.8B MoE (2.5B active), coding agents & tool-calling |
| `qwen3.8-27b` | `Qwen3.8-27B-UD-IQ4_XS.gguf` | 24K | ~34 tok/s, dense 27B 4-bit |
| `gemma-4-26b-a4b` (+ vision) | `gemma-4-26B-A4B-it-UD-IQ4_XS.gguf` + `gemma-4-26B-A4B-it-mmproj-F16.gguf` | 16K | ~80 tok/s |
| `bielik-11b-v3.2` | `Bielik-11B-v3.2-Instruct.Q6_K.gguf` | 32K | ~49 tok/s, Polish specialist (Q6_K, reasoning & tools) |
| `gpt-oss-20b` | `gpt-oss-20b-MXFP4.gguf` | 32K | ~132 tok/s, native MXFP4 |

Helper scripts (`local-ai/scripts/`):
- `sync-obsidian.sh`: syncs `/home/whoami/Workdir/obsidian/wiki` into the `Obsidian wiki` knowledge base in Open WebUI (reference in chat via `#Obsidian wiki`).
- `backup-openwebui.sh`: backs up `webui.db` + `vector_db` to `/mnt/Data/backups/open-webui/open-webui-*.tar.zst` (keeps last 14; runs daily via `local-ai-backup.timer`).
- `clean-tts-cache.sh`: clears cached TTS audio files from the Open WebUI data volume.

---

## 🎨 media

Runs **ComfyUI** (`0.0.0.0:8188`) on PyTorch `2.14.1+rocm7.2` with full 16 GB VRAM access:

- Switch to media mode: `homelab-ai media` → open `http://127.0.0.1:8188`.
- Models live in `~/Projekty/personal/homelab-ai/models/comfyui/` (`checkpoints/`, `diffusion_models/`, `text_encoders/`, `clip_vision/`, `vae/`, `loras/`, `upscale_models/`, `latent_upscale_models/`).
- Supported model profiles (matched 1:1 to ComfyUI 0.47+ built-in templates):
  - **Z-Image-Turbo** (`z_image_turbo_bf16` + `qwen_3_4b` + `ae`) — template `image_z_image_turbo` (+ `upscaler` for `utility_z_image_turbo_2k_upscaler.app`)
  - **SeedVR2 3B INT8** (`seedvr2_3b_int8_convrot` + `seedvr2_ema_vae_fp16`) — templates `utility_seedvr2_3b_int8_upscale_image` / `utility_seedvr2_3b_int8_upscale_video`
  - **FLUX.3 Image Klein INT8** (`flux3-image-klein-int8-convrot` + `qwen3vl_4b_int8_convrot` + `qwen3.5_9b_flux3_prompt_upsampler_w4a8` + `flux2-vae`, gated HF) — templates `image_flux3_klein_distilled_t2i` / `image_flux3_klein_distilled_image_edit`
  - **Qwen-Image 2.1 Turbo INT8** (`qwen_image_2.1_turbo_int8_convrot` + `qwen3vl_8b_int8_convrot` + `qwen3.5_9b_qwen_image_2.1_pe_i2i.int8_convrot` + `qwen_image_2.1_vae_bf16`) — templates `image_qwen_image_2_1_turbo_t2i` / `image_qwen_image_2_1_turbo_image_edit`
  - **Krea 2 Turbo INT8** (`krea2_turbo_int8_convrot` + `qwen3vl_4b_fp8_scaled` + `qwen_image_vae` + `krea2_darkbrush`) — template `image_krea2_turbo_t2i_int8`
  - **ACE-Step 1.5 Turbo AIO** (`ace_step_1.5_turbo_aio.safetensors`) — template `audio_ace_step_1_5_checkpoint` (music + vocals)
  - **MiniMax Music 3** (`minimax_music3_dit_fp16` + `minimax_music3_text_encoder_pruned_int8_convrot` + `minimax_music3_dav`) — template `audio_minimax_music_3`
  - **Wan 2.2 14B T2V / I2V** (FP8 high/low noise + 4-step LightX2V LoRAs + `wan_2.1_vae` + `umt5_xxl_fp8`) — templates `video_wan2_2_14B_t2v` / `video_wan2_2_14B_i2v` (set `enable_turbo_mode = true`)
  - **Wan 2.2 5B TI2V** (`wan2.2_ti2v_5B_fp16` + `wan2.2_vae`) — template `video_wan2_2_5B_ti2v`
  - **HunyuanVideo 1.5 I2V (720p) / T2V (480p) FP8** (`hunyuanvideo1.5_*_cfg_distilled_fp8_scaled` + `qwen_2.5_vl_7b_fp8_scaled` + `byt5` + `sigclip_vision` + `hunyuanvideo15_vae_fp16`) — templates `video_hunyuan_video_1.5_720p_i2v` / `video_hunyuan_video_1.5_720p_t2v`
- Download / re-verify models anytime with:
  ```bash
  homelab-ai models get <z-image-turbo|upscaler|seedvr2|flux3-klein|flux2-klein-9b|qwen-image|krea2|ace-step-1.5|minimax-music-3|wan2.2-5b|wan2.2-14b|wan2.2-14b-i2v|hunyuan1.5-i2v|hunyuan1.5-t2v>
  ```
- Generated images/videos are saved to `~/Projekty/personal/homelab-ai/media-ai/output/`.

---

## ⚠️ Gotchas (already handled in config)

- `-lm none`: mmap loading hangs on the MoE models (Qwen3.6, Gemma 4) with ROCm builds.
- VRAM is nearly full (~300–800 MB left). When the desktop or a game needs VRAM, `amdgpu` spills
  into RAM (GTT) and the kernel OOM killer fires: **`homelab-ai off` before gaming**.
- CPU containers (`local-ai-containers.service`: Open WebUI, SearXNG, TTS) stay up when switching
  between `local` and `media` so switching modes takes ~1s. Use `homelab-ai off --all` to stop them too.
- Secrets (`LLAMA_SWAP_API_KEY`, `SEARXNG_SECRET`) are stored in OpenBao (`secret/personal/homelab-ai/ultradev` on `https://bao.homelab.whoaminet.it`) as source of truth and materialized locally (`600`, ignored by git) via `homelab-ai secrets pull` so local AI runs 100% offline.
- On a fresh Open WebUI volume, temporarily set `ENABLE_SIGNUP=true` in `local-ai/open-webui/docker-compose.yml` to create the initial admin account, then flip it back to `false` (already set to `false` on this install).

---

## 🚀 From scratch

```bash
# binaries + models into bin/ and models/ (see Layout / Models)
mkdir -p ~/.local/bin ~/.oh-my-zsh/completions ~/.config/opencode
ln -sf "$PWD/bin/homelab-ai" ~/.local/bin/homelab-ai
ln -sf "$PWD/bin/_homelab-ai" ~/.oh-my-zsh/completions/_homelab-ai
ln -sf "$PWD/local-ai/config/opencode.json" ~/.config/opencode/opencode.json

# pull secrets from OpenBao (or generate new ones and push with `homelab-ai secrets push`)
homelab-ai secrets pull

for u in local-ai/systemd/* media-ai/systemd/*; do systemctl --user link "$PWD/$u"; done
systemctl --user daemon-reload
systemctl --user enable --now local-ai-backup.timer
loginctl enable-linger "$USER"
homelab-ai default local && homelab-ai local
```

---

## 🧑 Author

WhoAmI (Paweł Owczarczyk)
