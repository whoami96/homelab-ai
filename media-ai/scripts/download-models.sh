#!/usr/bin/env bash
# download-models.sh — download modern ComfyUI (media-ai) models tailored for RX 9070 XT (16 GB VRAM).
# All filenames and folders match ComfyUI 0.47+ built-in workflow templates 1:1.
# Usage:
#   ./download-models.sh z-image-turbo   # Z-Image-Turbo 6B BF16 (8 steps, photorealism, Apache 2.0, ~19.3 GB)
#   ./download-models.sh upscaler        # RealESRGAN_x4plus for Z-Image-Turbo 2K Upscaler (~64 MB)
#   ./download-models.sh seedvr2         # SeedVR2 3B INT8 diffusion image & video upscaler (~4.0 GB)
#   ./download-models.sh flux3-klein     # FLUX.3 Image Klein INT8 (T2I, multi-ref edit, layout, requires HF_TOKEN, ~17.4 GB)
#   ./download-models.sh flux2-klein-9b  # FLUX.2 [klein] 9B FP8 (4 steps, T2I & edit, requires HF_TOKEN, ~17.5 GB)
#   ./download-models.sh qwen-image      # Qwen-Image 2.1 Turbo INT8 (T2I + text rendering + Image Edit, ~26 GB)
#   ./download-models.sh krea2           # Krea 2 Turbo INT8 (fast aesthetic T2I + Darkbrush LoRA, ~19.5 GB)
#   ./download-models.sh ace-step-1.5    # ACE-Step 1.5 Turbo AIO (music + vocals generation, ~10 GB)
#   ./download-models.sh minimax-music-3 # MiniMax Music 3 (music + vocals generation, ~14.3 GB)
#   ./download-models.sh wan2.2-5b       # Wan 2.2 5B TI2V (text/image-to-video for 16 GB VRAM, ~16.9 GB)
#   ./download-models.sh wan2.2-14b      # Wan 2.2 14B T2V FP8 + 4-step LightX2V LoRAs (~29 GB + UMT5)
#   ./download-models.sh wan2.2-14b-i2v  # Wan 2.2 14B I2V FP8 + 4-step LightX2V LoRAs (~29 GB + UMT5)
#   ./download-models.sh hunyuan1.5-i2v  # HunyuanVideo 1.5 720p I2V CFG-distilled FP8 (~20 GB)
#   ./download-models.sh hunyuan1.5-t2v  # HunyuanVideo 1.5 480p T2V CFG-distilled FP8 (~19.5 GB; +8.3 GB with i2v)
#   ./download-models.sh ltx-2.3         # LTX-2.3 22B FP8 (audio + video generation, needs >32 GB RAM)
#   ./download-models.sh ltx-2.5         # LTX-2.5 22B INT8 + Gemma 4 (needs >32 GB RAM, requires HF_TOKEN)
set -euo pipefail

ROOT=$(cd "$(dirname "$(readlink -f "$0")")/../.." && pwd)
BASE="$ROOT/models/comfyui"
mkdir -p "$BASE"/{checkpoints,diffusion_models,clip,clip_vision,text_encoders,vae,loras,upscale_models,latent_upscale_models}

hf_token() {
    if [[ -n "${HF_TOKEN:-}" ]]; then
        printf '%s' "$HF_TOKEN"
    elif [[ -r "${HOME}/.cache/huggingface/token" ]]; then
        tr -d '\r\n' < "${HOME}/.cache/huggingface/token"
    fi
}

dl() {
    local url=$1 dest=$2 tok
    if [[ -f "$dest" ]]; then
        echo "✓ Already exists: $(basename "$dest") ($(du -h "$dest" | cut -f1))"
        return
    fi
    local -a headers=()
    tok=$(hf_token)
    if [[ -n "$tok" && "$url" == https://huggingface.co/* ]]; then
        headers=(-H "Authorization: Bearer $tok")
    fi
    echo "→ Downloading $(basename "$dest")..."
    curl -fL --progress-bar -C - "${headers[@]}" -o "$dest.part" "$url"
    mv "$dest.part" "$dest"
    chmod 644 "$dest"
    ls -lh "$dest"
}

dl_qwen3_4b() {
    # Shared by Z-Image-Turbo and FLUX.2 [klein] 4B (7.5 GB)
    dl "https://huggingface.co/Comfy-Org/z_image_turbo/resolve/main/split_files/text_encoders/qwen_3_4b.safetensors" \
       "$BASE/text_encoders/qwen_3_4b.safetensors"
}

dl_hunyuan15_common() {
    # Shared by HunyuanVideo 1.5 T2V and I2V (~11.5 GB)
    dl "https://huggingface.co/Comfy-Org/HunyuanVideo_1.5_repackaged/resolve/main/split_files/text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors" \
       "$BASE/text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors"
    dl "https://huggingface.co/Comfy-Org/HunyuanVideo_1.5_repackaged/resolve/main/split_files/text_encoders/byt5_small_glyphxl_fp16.safetensors" \
       "$BASE/text_encoders/byt5_small_glyphxl_fp16.safetensors"
    dl "https://huggingface.co/Comfy-Org/HunyuanVideo_1.5_repackaged/resolve/main/split_files/vae/hunyuanvideo15_vae_fp16.safetensors" \
       "$BASE/vae/hunyuanvideo15_vae_fp16.safetensors"
}

case "${1:-help}" in
    z-image-turbo)
        dl_qwen3_4b
        dl "https://huggingface.co/Comfy-Org/z_image_turbo/resolve/main/split_files/vae/ae.safetensors" \
           "$BASE/vae/ae.safetensors"
        dl "https://huggingface.co/Comfy-Org/z_image_turbo/resolve/main/split_files/diffusion_models/z_image_turbo_bf16.safetensors" \
           "$BASE/diffusion_models/z_image_turbo_bf16.safetensors"
        ;;
    upscaler)
        dl "https://huggingface.co/Comfy-Org/Real-ESRGAN_repackaged/resolve/main/RealESRGAN_x4plus.safetensors" \
           "$BASE/upscale_models/RealESRGAN_x4plus.safetensors"
        ;;
    seedvr2)
        dl "https://huggingface.co/Comfy-Org/SeedVR2/resolve/main/diffusion_models/seedvr2_3b_int8_convrot.safetensors" \
           "$BASE/diffusion_models/seedvr2_3b_int8_convrot.safetensors"
        dl "https://huggingface.co/Comfy-Org/SeedVR2/resolve/main/vae/seedvr2_ema_vae_fp16.safetensors" \
           "$BASE/vae/seedvr2_ema_vae_fp16.safetensors"
        ;;
    flux3-klein)
        if [[ -z "$(hf_token)" ]]; then
            echo "ERROR: black-forest-labs/flux-3-image-klein-comfy is a gated repo on HuggingFace." >&2
            echo "1) Accept license at: https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy" >&2
            echo "2) Login with: ~/Projekty/personal/homelab-ai/media-ai/.venv/bin/hf auth login  (or export HF_TOKEN=...)" >&2
            exit 1
        fi
        dl "https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy/resolve/main/diffusion_models/flux3-image-klein-int8-convrot.safetensors" \
           "$BASE/diffusion_models/flux3-image-klein-int8-convrot.safetensors"
        dl "https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy/resolve/main/text_encoders/qwen3vl_4b_int8_convrot.safetensors" \
           "$BASE/text_encoders/qwen3vl_4b_int8_convrot.safetensors"
        dl "https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy/resolve/main/text_encoders/qwen3.5_9b_flux3_prompt_upsampler_w4a8.safetensors" \
           "$BASE/text_encoders/qwen3.5_9b_flux3_prompt_upsampler_w4a8.safetensors"
        dl "https://huggingface.co/Comfy-Org/flux2-dev/resolve/main/split_files/vae/flux2-vae.safetensors" \
           "$BASE/vae/flux2-vae.safetensors"
        ;;
    flux2-klein)
        dl_qwen3_4b
        dl "https://huggingface.co/Comfy-Org/flux2-dev/resolve/main/split_files/vae/flux2-vae.safetensors" \
           "$BASE/vae/flux2-vae.safetensors"
        dl "https://huggingface.co/Comfy-Org/flux2-klein/resolve/main/split_files/diffusion_models/flux-2-klein-4b.safetensors" \
           "$BASE/diffusion_models/flux-2-klein-4b.safetensors"
        ;;
    flux2-klein-9b)
        if [[ -z "$(hf_token)" ]]; then
            echo "ERROR: black-forest-labs/FLUX.2-klein-9b-fp8 is a gated repo on HuggingFace." >&2
            echo "1) Accept license at: https://huggingface.co/black-forest-labs/FLUX.2-klein-9b-fp8" >&2
            echo "2) Login with: ~/Projekty/personal/homelab-ai/media-ai/.venv/bin/hf auth login  (or export HF_TOKEN=...)" >&2
            exit 1
        fi
        dl "https://huggingface.co/Comfy-Org/flux2-klein-9B/resolve/main/split_files/text_encoders/qwen_3_8b_fp8mixed.safetensors" \
           "$BASE/text_encoders/qwen_3_8b_fp8mixed.safetensors"
        dl "https://huggingface.co/Comfy-Org/flux2-dev/resolve/main/split_files/vae/flux2-vae.safetensors" \
           "$BASE/vae/flux2-vae.safetensors"
        dl "https://huggingface.co/black-forest-labs/FLUX.2-small-decoder/resolve/main/full_encoder_small_decoder.safetensors" \
           "$BASE/vae/full_encoder_small_decoder.safetensors"
        dl "https://huggingface.co/black-forest-labs/FLUX.2-klein-9b-fp8/resolve/main/flux-2-klein-9b-fp8.safetensors" \
           "$BASE/diffusion_models/flux-2-klein-9b-fp8.safetensors"
        ;;
    qwen-image)
        dl "https://huggingface.co/Comfy-Org/Qwen-Image-2.1/resolve/main/diffusion_models/qwen_image_2.1_turbo_int8_convrot.safetensors" \
           "$BASE/diffusion_models/qwen_image_2.1_turbo_int8_convrot.safetensors"
        dl "https://huggingface.co/Comfy-Org/Qwen-Image-2.1/resolve/main/text_encoders/qwen3vl_8b_int8_convrot.safetensors" \
           "$BASE/text_encoders/qwen3vl_8b_int8_convrot.safetensors"
        dl "https://huggingface.co/Comfy-Org/Qwen-Image-2.1/resolve/main/text_encoders/qwen3.5_9b_qwen_image_2.1_pe_i2i.int8_convrot.safetensors" \
           "$BASE/text_encoders/qwen3.5_9b_qwen_image_2.1_pe_i2i.int8_convrot.safetensors"
        dl "https://huggingface.co/Comfy-Org/Qwen-Image-2.1/resolve/main/vae/qwen_image_2.1_vae_bf16.safetensors" \
           "$BASE/vae/qwen_image_2.1_vae_bf16.safetensors"
        ;;
    krea2)
        dl "https://huggingface.co/Comfy-Org/Krea-2/resolve/main/diffusion_models/krea2_turbo_int8_convrot.safetensors" \
           "$BASE/diffusion_models/krea2_turbo_int8_convrot.safetensors"
        dl "https://huggingface.co/Comfy-Org/Krea-2/resolve/main/text_encoders/qwen3vl_4b_fp8_scaled.safetensors" \
           "$BASE/text_encoders/qwen3vl_4b_fp8_scaled.safetensors"
        dl "https://huggingface.co/Comfy-Org/Krea-2/resolve/main/vae/qwen_image_vae.safetensors" \
           "$BASE/vae/qwen_image_vae.safetensors"
        dl "https://huggingface.co/Comfy-Org/Krea-2/resolve/main/loras/krea2_darkbrush.safetensors" \
           "$BASE/loras/krea2_darkbrush.safetensors"
        ;;
    ace-step-1.5)
        dl "https://huggingface.co/Comfy-Org/ace_step_1.5_ComfyUI_files/resolve/main/checkpoints/ace_step_1.5_turbo_aio.safetensors" \
           "$BASE/checkpoints/ace_step_1.5_turbo_aio.safetensors"
        ;;
    minimax-music-3)
        dl "https://huggingface.co/Comfy-Org/MiniMax-Music-3/resolve/main/diffusion_models/minimax_music3_dit_fp16.safetensors" \
           "$BASE/diffusion_models/minimax_music3_dit_fp16.safetensors"
        dl "https://huggingface.co/Comfy-Org/MiniMax-Music-3/resolve/main/text_encoders/minimax_music3_text_encoder_pruned_int8_convrot.safetensors" \
           "$BASE/text_encoders/minimax_music3_text_encoder_pruned_int8_convrot.safetensors"
        dl "https://huggingface.co/Comfy-Org/MiniMax-Music-3/resolve/main/vae/minimax_music3_dav.safetensors" \
           "$BASE/vae/minimax_music3_dav.safetensors"
        ;;
    wan2.2-5b)
        dl "https://huggingface.co/Comfy-Org/Wan_2.1_ComfyUI_repackaged/resolve/main/split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors" \
           "$BASE/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors"
        dl "https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/vae/wan2.2_vae.safetensors" \
           "$BASE/vae/wan2.2_vae.safetensors"
        dl "https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/diffusion_models/wan2.2_ti2v_5B_fp16.safetensors" \
           "$BASE/diffusion_models/wan2.2_ti2v_5B_fp16.safetensors"
        ;;
    wan2.2-14b)
        dl "https://huggingface.co/Comfy-Org/Wan_2.1_ComfyUI_repackaged/resolve/main/split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors" \
           "$BASE/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors"
        dl "https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/vae/wan_2.1_vae.safetensors" \
           "$BASE/vae/wan_2.1_vae.safetensors"
        dl "https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/diffusion_models/wan2.2_t2v_high_noise_14B_fp8_scaled.safetensors" \
           "$BASE/diffusion_models/wan2.2_t2v_high_noise_14B_fp8_scaled.safetensors"
        dl "https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/diffusion_models/wan2.2_t2v_low_noise_14B_fp8_scaled.safetensors" \
           "$BASE/diffusion_models/wan2.2_t2v_low_noise_14B_fp8_scaled.safetensors"
        dl "https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/loras/wan2.2_t2v_lightx2v_4steps_lora_v1.1_high_noise.safetensors" \
           "$BASE/loras/wan2.2_t2v_lightx2v_4steps_lora_v1.1_high_noise.safetensors"
        dl "https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/loras/wan2.2_t2v_lightx2v_4steps_lora_v1.1_low_noise.safetensors" \
           "$BASE/loras/wan2.2_t2v_lightx2v_4steps_lora_v1.1_low_noise.safetensors"
        ;;
    wan2.2-14b-i2v)
        dl "https://huggingface.co/Comfy-Org/Wan_2.1_ComfyUI_repackaged/resolve/main/split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors" \
           "$BASE/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors"
        dl "https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/vae/wan_2.1_vae.safetensors" \
           "$BASE/vae/wan_2.1_vae.safetensors"
        dl "https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/diffusion_models/wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors" \
           "$BASE/diffusion_models/wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors"
        dl "https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/diffusion_models/wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors" \
           "$BASE/diffusion_models/wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors"
        dl "https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/loras/wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors" \
           "$BASE/loras/wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors"
        dl "https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/loras/wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors" \
           "$BASE/loras/wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors"
        ;;
    hunyuan1.5-i2v)
        dl_hunyuan15_common
        dl "https://huggingface.co/Comfy-Org/sigclip_vision_384/resolve/main/sigclip_vision_patch14_384.safetensors" \
           "$BASE/clip_vision/sigclip_vision_patch14_384.safetensors"
        dl "https://huggingface.co/Comfy-Org/HunyuanVideo_1.5_repackaged/resolve/main/split_files/diffusion_models/hunyuanvideo1.5_720p_i2v_cfg_distilled_fp8_scaled.safetensors" \
           "$BASE/diffusion_models/hunyuanvideo1.5_720p_i2v_cfg_distilled_fp8_scaled.safetensors"
        ;;
    hunyuan1.5-t2v)
        dl_hunyuan15_common
        dl "https://huggingface.co/Comfy-Org/HunyuanVideo_1.5_repackaged/resolve/main/split_files/diffusion_models/hunyuanvideo1.5_480p_t2v_cfg_distilled_fp8_scaled.safetensors" \
           "$BASE/diffusion_models/hunyuanvideo1.5_480p_t2v_cfg_distilled_fp8_scaled.safetensors"
        ;;
    ltx-2.3)
        dl "https://huggingface.co/Lightricks/LTX-2.3-fp8/resolve/main/ltx-2.3-22b-dev-fp8.safetensors" \
           "$BASE/checkpoints/ltx-2.3-22b-dev-fp8.safetensors"
        dl "https://huggingface.co/Comfy-Org/ltx-2.3/resolve/main/split_files/loras/ltx_2.3_22b_distilled_1.1_lora_dynamic_fro09_avg_rank_111_bf16.safetensors" \
           "$BASE/loras/ltx_2.3_22b_distilled_1.1_lora_dynamic_fro09_avg_rank_111_bf16.safetensors"
        dl "https://huggingface.co/Lightricks/LTX-2.3/resolve/main/ltx-2.3-spatial-upscaler-x2-1.1.safetensors" \
           "$BASE/latent_upscale_models/ltx-2.3-spatial-upscaler-x2-1.1.safetensors"
        dl "https://huggingface.co/Comfy-Org/ltx-2/resolve/main/split_files/text_encoders/gemma_3_12B_it_fp4_mixed.safetensors" \
           "$BASE/text_encoders/gemma_3_12B_it_fp4_mixed.safetensors"
        ;;
    ltx-2.5)
        if [[ -z "$(hf_token)" ]]; then
            echo "ERROR: Lightricks/LTX-2.5 is a gated repo on HuggingFace." >&2
            echo "1) Accept license at: https://huggingface.co/Lightricks/LTX-2.5" >&2
            echo "2) Login with: ~/Projekty/personal/homelab-ai/media-ai/.venv/bin/hf auth login  (or export HF_TOKEN=...)" >&2
            exit 1
        fi
        dl "https://huggingface.co/Lightricks/LTX-2.5/resolve/main/diffusion_models/ltx-2.5-22b-distilled-transformer-comfy-int8-convrot.safetensors" \
           "$BASE/diffusion_models/ltx-2.5-22b-distilled-transformer-comfy-int8-convrot.safetensors"
        dl "https://huggingface.co/Lightricks/LTX-2.5/resolve/main/vae/ltx-2.5-video-vae-bf16.safetensors" \
           "$BASE/vae/ltx-2.5-video-vae-bf16.safetensors"
        dl "https://huggingface.co/Lightricks/LTX-2.5/resolve/main/vae/ltx-2.5-audio-vae-bf16.safetensors" \
           "$BASE/vae/ltx-2.5-audio-vae-bf16.safetensors"
        dl "https://huggingface.co/Lightricks/LTX-2.5/resolve/main/latent_upscale_models/ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors" \
           "$BASE/latent_upscale_models/ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors"
        dl "https://huggingface.co/Lightricks/LTX-2.5/resolve/main/text_encoders/gemma4-12b-with-proj-ltx-2.5-comfy-int8-convrot.safetensors" \
           "$BASE/text_encoders/gemma4-12b-with-proj-ltx-2.5-comfy-int8-convrot.safetensors"
        dl "https://huggingface.co/Comfy-Org/gemma-4/resolve/main/text_encoders/gemma4_e2b_it_int8_convrot.safetensors" \
           "$BASE/text_encoders/gemma4_e2b_it_int8_convrot.safetensors"
        ;;
    juggernaut-xl)
        dl "https://huggingface.co/RunDiffusion/Juggernaut-XL-v9/resolve/main/Juggernaut-XL_v9_RunDiffusionPhoto_v2.safetensors" \
           "$BASE/checkpoints/Juggernaut-XL_v9_RunDiffusionPhoto_v2.safetensors"
        ;;
    *)
        sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'
        ;;
esac
