# Third-party components

This archive contains UGN Studios application source and workflow definitions. It does not redistribute model weights, ComfyUI, PyTorch or FFmpeg binaries; the local installer retrieves upstream components. Their licenses remain in effect. Do not remove upstream attributions or license files when distributing installations.

- **Wan 2.1 T2V and VACE** — Wan-AI / Wan-Video; Apache-2.0 model repositories. Source: https://github.com/Wan-Video/Wan2.1 and https://huggingface.co/Wan-AI/Wan2.1-VACE-1.3B . ComfyUI repackaged weights: https://huggingface.co/Comfy-Org/Wan-2.1 . Published file hashes checked during download.
- **ComfyUI** — Comfy Org and contributors; GPL-3.0, see https://github.com/Comfy-Org/ComfyUI/blob/master/LICENSE . Separate local subprocess, communicates via its public local HTTP API. Pinned to v0.50.0.
- **ComfyUI workflow examples** — https://comfyanonymous.github.io/ComfyUI_examples/wan/ . The application constructs API graphs using supported built-in nodes.
- **PyTorch** — BSD-style license, source https://github.com/pytorch/pytorch . CUDA wheel distribution may include NVIDIA components with their own terms; use on the workstation per upstream terms.
- **Pillow** — HPND license; bundled portable Windows wheel and its included notices in Preview 19; https://github.com/python-pillow/Pillow .
- **websocket-client** — Apache-2.0; https://github.com/websocket-client/websocket-client .
- **imageio-ffmpeg / FFmpeg** — imageio-ffmpeg wrapper BSD-2-Clause; https://github.com/imageio/imageio-ffmpeg . FFmpeg binaries depend on their build configuration (LGPL/GPL and codec components); https://ffmpeg.org/legal.html . Install retains upstream license terms. System FFmpeg is used when available.

No permission is implied to reproduce third-party trademarks, copyrighted visuals, or other protected media in generated output. UGN name and branding belong to their respective owner. No additional public source license is asserted for UGN application code without the owner's choice.

## Social manager integration

The social manager uses Python's standard HTTP/TLS implementation to communicate with official Discord webhooks and YouTube's authenticated upload API. Those services remain subject to their own developer terms, quotas, and user consent requirements. UGN Studios does not own or redistribute these services and is not endorsed by their providers. No social credentials or third-party SDK binaries are included in the ZIP.

## Preview 15 optional model downloads
- whisper.cpp (MIT): https://github.com/ggml-org/whisper.cpp — Windows CPU runtime and base.en weights (OpenAI Whisper MIT: https://github.com/openai/whisper).
- Stable Diffusion 1.5 checkpoint (CreativeML Open RAIL-M): https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5 — review model use restrictions.
- Qwen2.5 3B via local Ollama: https://ollama.com/library/qwen2.5:3b — review Qwen model license before installation.
Download approval is required; separate model storage remains under the selected portable installation (Ollama manages its own local files).

## Preview 17 optional vision model
- Qwen2.5-VL 3B via local Ollama: https://ollama.com/library/qwen2.5vl:3b — review model license and system requirements before installation. The tool sends sampled images only to the local loopback API when explicitly approved.
