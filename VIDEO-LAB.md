# UGN Marketing — Video Lab

A private Windows-first, browser-based desktop creator for Universal Gaming Network. UGN's purple/cyan studio interface drives a **real, local ComfyUI rendering engine** rather than a paid API. This preview is designed around a laptop with an NVIDIA RTX 4050 and 16 GB of system RAM.

## Start here

1. Update/install the [NVIDIA graphics driver](https://www.nvidia.com/Download/index.aspx). Use 64-bit Windows 10/11.
2. Install [Python 3.12 x64](https://www.python.org/downloads/release/python-31210/) (enable the Python launcher) and [Git for Windows](https://git-scm.com/download/win). Reopen Command Prompt after installation. Alternatively use `winget install -e --id Python.Python.3.12` and `winget install -e --id Git.Git`.
3. Extract this ZIP into a short, writable path on your internal SSD or external drive, e.g. `D:\UGNVideo`. Use NTFS when possible; FAT32 cannot store the larger model files. Allow at least **30 GB free** for the base installation (models, Python environment, downloads, and temporary files). A fast SSD is preferred; an external HDD will be slower. Do not run from inside the ZIP.
4. Double-click **Install Video Engine.cmd**. It creates an isolated Python environment, installs CUDA-enabled PyTorch (CUDA 12.8 wheels) and the pinned ComfyUI release, checks your NVIDIA GPU, and downloads ~9.8 GB of Wan model files. No Hugging Face account or API key is required for these public models. Dependencies are additional downloads. It verifies the model files against their published SHA-256 values; rerunning setup resumes incomplete downloads. If curl cannot resume, delete only the named `.part` file and retry.
5. Double-click **Start UGN Marketing with Video.cmd**. Keep the console window open. It starts the local engine (port 8189), then opens the UGN interface in your browser at a private loopback address selected at startup. No port forwarding or server hosting is required.
6. Select Draft, 17 frames, and enter a prompt such as “A floating crystal island in a violet nebula, cinematic dolly shot, soft cyan lighting.” Click Queue video. Start with this one short test before raising quality or duration.
7. When ready, the completed silent MP4 appears in Preview and Gallery. Download it or find it in `data/videos`.

To test the interface alone before downloading the models, double-click **Start UGN Marketing.cmd**. This mode deliberately disables real rendering. Close it before launching the full studio.

## Model choices

| Model | Purpose | Storage | Recommendation |
|---|---|---:|---|
| Wan 2.1 T2V 1.3B FP16 | Text to video | ~9.8 GB with shared encoder/VAE | Start here |
| Wan 2.1 VACE 1.3B FP16 | Create from a reference image and prompt | +4.3 GB | Experimental on 6 GB VRAM; optional |

For reference mode, close the studio and run **Install Reference Model.cmd**. Choose the VACE model in the UI, upload a PNG or JPEG, and enter a movement/scene prompt. VACE uses the image as a visual reference; it does not guarantee the image is the exact first frame. Only upload images you have rights to use.

The two models share a quantized FP8 text encoder and a VAE. The runtime uses local GPU offloading, CPU text encoding/VAE, tiled decoding and one job at a time. These choices prioritize fitting into limited memory, not generation speed. There is no hard per-day or per-month generation quota.

## Presets

- **Draft:** 384×224 landscape (224×384 portrait or 320×320 square), 17 frames by default, 20 denoising steps; best starting point.
- **Balanced:** 512×288 landscape (288×512 portrait or 384×384 square), 33 frames by default, 25 steps.
- **480p:** 832×480 landscape (480×832 portrait or 480×480 square), 33 frames, 30 steps. Higher memory use; may exceed the capacity of your RTX 4050.
- All clips export at 16 FPS. Frames are generated in counts of 4n+1. Draft/Balanced offer 17, 33, 49, 65 and 81 frames (approximately 1.1–5.1 s); VACE and 480p mode cap clips at 33 frames for this laptop profile.
- Use a fixed seed to reproduce settings. Exact determinism can depend on the hardware and dependency versions.
- Clips are silent. Generate scenes separately and combine them in a video editor; exact typography/logos and soundtrack should be added during editing rather than relied on in generative output.

## Performance and troubleshooting

The RTX 4050 laptop typically has 6 GB dedicated VRAM; the actual installed amount is shown in System after startup. **There is no promise of speed, quality, or compatibility on that exact GPU until tested on your laptop.** CPU text encoding and VAE decoding may take a long time. 16 GB RAM is tight, especially with VACE; keep the Windows pagefile system-managed, free plenty of space on the system drive, and quit games/browsers/other GPU-heavy applications. Keep the laptop plugged in and ventilated. If GPU memory fails, start with Draft, 17 frames, 20 steps; close background apps and restart. If that still fails, try lowering Draft steps to 10 (quality may drop). Lower resolution/frames reduces memory more than steps.

- **CUDA unavailable:** check Device Manager, NVIDIA driver and `nvidia-smi`; rerun installation after updating. Python must be 64-bit.
- **Git/curl/Python not found:** install the prerequisites, then reopen the shell. Windows 10/11 normally includes curl.
- **Model integrity failure:** installer reports the exact file. Move the invalid file aside and rerun. Do not download from unofficial mirrors.
- **Port in use:** close other UGN preview or ComfyUI sessions using 7861/8189. Do not expose these ports to other computers.
- **Render failures:** check the UI error and `data/engine.log`. Source PNG frames are preserved in the engine's output directory if MP4 export fails. The studio only removes intermediate PNG frames after a successful export.
- **Interrupted jobs:** already completed outputs persist; queued jobs resume after restarting the full app, jobs interrupted while running are marked failed and can be reused.
- **Memory:** the model may need to use system RAM and pagefile. Closing other programs and using short clips are more effective than asking the model for long videos.
- **Install updates:** do not overwrite the isolated engine with a random ComfyUI installation. Extract each new preview into a separate folder for a clean workspace. The engine release is pinned; transitive Python package versions may change.

## Local storage and privacy

The UGN UI and private engine bind only to 127.0.0.1. Credits, subscriptions, remote generation, custom ComfyUI nodes and paid partner/API nodes are not used. The initial install contacts GitHub, PyPI, PyTorch and Hugging Face; rendering uses downloaded weights. Prompts, job history, generated clips and reference images remain on disk. Do not expose either HTTP server publicly; this is a single-user workstation app, not a hosted multi-user service.

- `data/jobs.json` — prompts and persistent job settings/history
- `data/videos/` — rendered MP4 files and thumbnails
- `data/engine.log` — most recent engine log
- `engine/ComfyUI/models/` — downloaded model files
- `engine/ComfyUI/input/` — local reference files
- `engine/venv/` — isolated Python environment

Back up the data and references. To free space after backing up, remove only unwanted generated files or reference files while application is closed. The application will not automatically delete completed clips.

## What was verified for this preview

The release includes source code, install scripts, browser UI, concrete ComfyUI API graph definitions for two models, persistent queue, progress/error reporting, local cancellation, and MP4 encoding. The supplied tests exercise payload validation, graph construction, mock-render completion and actual FFmpeg video encoding, HTTP access and preview restrictions. **Real Wan model inference, Windows installation and RTX 4050 performance have not yet been run on a physical NVIDIA GPU.** This is Preview 1, not a verified binary release. See TESTING.md for the results.

Developers can run `python -m unittest discover -s tests -v` after installing Pillow and imageio-ffmpeg (or FFmpeg on PATH). `python launch.py --ui-only` runs the non-rendering UI with standard Python.

## Credits

UGN Studios interface and local orchestrator. The AI engines are third party, not UGN-developed models. See THIRD_PARTY.md.
