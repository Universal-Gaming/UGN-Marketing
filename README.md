# UGN Marketing — Community Preview 19
**UGN Studios · Create. Promote. Grow.**

A free, Windows-first, local-first marketing workstation combining the original UGN AI Video Generator and Social Media Manager. No UGN account, subscription, hosted server, telemetry, or shared community database. Each ZIP starts with zero communities, zero campaigns and zero credentials. Extract every release into its own writable folder; do not overwrite an earlier release if you want a fresh start.

## Start
1. Extract this entire ZIP, e.g. to `D:\UGN-Marketing-P3`.
2. Double-click **First Run Setup.cmd** for the optional Python 3.12 x64 setup (uses Windows Package Manager if Python is missing; internet required). Alternatively install Python 3.12 from python.org with its launcher.
3. Double-click **Start UGN Marketing.cmd**. The program opens its interface in your browser at a private loopback address selected at startup. No backend to host, domain, port forwarding or account needed. Keep its console open.
4. Create a community profile (name and description; optional website, community link, hashtags and video prompt).
5. Create a campaign from the profile or open Planner. Generate a template, edit it, choose destinations, attach an MP4 if desired, and save a draft. Review & schedule when ready.

The portable Windows ZIP includes Python 3.12 for the basic manager; simply run the launcher. The separate source ZIP requires Python 3.12. Neither is a compiled desktop EXE. Mac/Linux users may try `python3 launch.py --ui-only`; Windows is the target. Every extract has separate storage. You can run manager-only copies independently; the GPU engine uses one fixed local port, so only one video engine can run at a time.

## Marketing tools
- SEO: audit one public HTML page on demand. Checks HTTPS, title, description, heading structure, canonical hint, robots meta, viewport, Open Graph, alt attributes and language. The checklist score is not a search-engine ranking or an indexing report. JavaScript pages are not rendered. History and downloadable JSON reports stay local.
- Campaign link builder: generate UTM-tagged URLs without removing unrelated query parameters or fragments. Existing analytics must be configured separately to measure visits.
- Analytics: record daily campaign/platform measurements or import a CSV using the supplied template. Identical date/platform/campaign records are replaced, so repeated imports do not double-count. Filter, compare impressions, calculate CTR/engagement rate and export CSV. No invented counts and no automatic platform analytics API.
- Graphics Studio: choose landscape, square or vertical PNG artwork; customize text, theme and optional local background. Text/theme settings are stored in the installation. The optional background is session-only; download your PNG before closing. This is a template designer, not AI image generation. Upload artwork directly to your chosen platform.
- **Preview 19:** Workflow Studio with optional local AI step suggestions, reusable ordered workflows, automatic closed-week/month community reports, evidence-linked content recycling, literal brand consistency checks, user-defined audience/content segments, tagged local image/video assets, and three downloadable real branded ad PNGs with optional local AI copy and Image Lab backgrounds. Recurring workflows perform analysis only, while the program is open; latest closed period only. No automatic ad spend or publishing. Pillow is bundled for standalone image rendering.
- **Preview 18:** Command Center with 7/30/90-day assisted strategies, posting-time evidence from actual recorded publications (not automatic platform analytics), two-hook A/B experiments with descriptive uncertainty, saved public-page competitor strategy, approval-gated draft calendar optimization, persistent sequential campaign production and community-scoped dashboards. Local model use is optional; all generated drafts require review.
- **Preview 17:** Optional local Ollama vision understanding from three sampled stills, automatic highlight selection and smoothed edge/motion-based crop (or safe padded fit), actual frame-selected branded thumbnails, three destination-ready formats and caption text, measured optimization experiments, and one-click campaign production (up to 90 manual destination-specific drafts). Source video is optional; a silent kinetic promo is generated when absent. Vision descriptions are estimates, not continuous video understanding. No automatic publishing.
- **Preview 16:** Smart shot plans with brand palette and framing, sequential local Stable Diffusion image → Wan VACE image-conditioned video → silent MP4 assembly, heuristic highlight detection and extraction, animated SRT subtitles with optional approximate word highlighting, reusable brand voice and local-AI copy variants, and 90-day draft campaigns. GPU workflow requires installed checkpoints and VACE weights; CPU highlight detection is not semantic understanding.
- **Preview 15:** One-brief kinetic promo production, optional offline Windows narration, timed captions, animated text and transitions, three-format MP4 ZIP export, English Whisper CPU speech recognition, 30-day draft campaigns, measured-period analytics and approval-controlled local model downloads. GPU footage is still generated separately in Video Lab.
- **Preview 14:** Production Studio: optional local Ollama or offline scene scriptwriting, local AI image batches from scene prompts (installed checkpoint/engine required), Windows offline narrated WAV and sample-timed SRT or optional narrated/captioned MP4, multi-clip timeline with trim/speed/effects/fades/audio mute and reordering, drag/drop draft calendar with accessible date control, and evidence-based seven-day strategies that create manual drafts only. Existing source media remains untouched.
- **Preview 13:** Growth Lab with optional local Ollama assistant and offline marketing guide, topic-based automatic hashtag suggestions, explicit public-page competitor HTML comparison, 2–6 silent template MP4s and matching 1280×720 PNG thumbnails per local creative batch, reusable campaign briefs (manual drafts only), and automated actual-calendar-month reports. No traffic estimates, trending claims, or automatic posting.
- **Preview 12:** Local content ideas from recorded campaign evidence (optional downloaded Ollama model); weekly Monday–Sunday report snapshots and JSON export; community brand kits with custom color palette, logo, tagline and CTA; 1280×720 video thumbnails; six nondestructive video effects; official LinkedIn personal text publishing and Slack text webhook delivery, plus manual Pinterest handoff. LinkedIn needs approved OAuth scopes; Slack requires an owned channel webhook. No actual accounts are linked by default.
- **Preview 11:** Guided first-run checklist, optional media setup and connections, one-click three-draft starter campaign from a saved community. TikTok draft transfer to the authorized inbox after a specific user confirmation, using approved video.upload and user.info.basic scopes; final posting in TikTok is manual and is never reported as published on inbox delivery.
- **Preview 11:** Three more promo styles, four-second branded intro/outro cards with original source audio retained, plus campaign date-window comparisons, daily coverage, per-platform recorded totals and JSON exports. Missing data is not zero.
- **Preview 10:** Facebook Page text and local Reels, Instagram professional-account local Reels via Facebook Login for Business, explicit account verification and AI disclosure. Bring your own authorized Meta tokens; live permissions and eligibility depend on Meta. Videos upload directly to Meta at approved publish time; no hosted backend.
- **Preview 10:** Launch, event and recruitment video templates in vertical, square or landscape format. Local silent 12-second title-card MP4s use FFmpeg; reusable alone or generated alongside a 3–14-day campaign. Optional automatic modes are prepared for compatible connected destinations; scheduling still requires explicit review.
- **Preview 9:** System → Install media tools downloads a pinned SHA-256-verified imageio-ffmpeg Windows x64 wheel (~39 MB) to the portable folder; all video editing uses it without a GPU engine. No administrator access or system PATH edits. The video engine script can install full Python and Git through winget after approval.
- **Preview 9:** Mastodon public text posts (mastodon.social, mastodon.online, mas.to) and Threads text posts using your authorized developer token. Identity is verified, credential fingerprints bind schedules, and uncertain publication is never automatically retried. Media remains manual; Threads requires appropriate app permissions and token renewal when expired.
- **Preview 8:** Non-destructive MP4 trim with optional video/audio edge fades; reuse a finished promo across empty campaign drafts after an exact review. Existing/planned media, incompatible automatic destinations and non-drafts are skipped. No automatic scheduling or publishing.
- **Preview 7:** Telegram owned broadcast channel integration using a BotFather token, administrator post permission verification and exact numeric channel binding. Text or MP4 up to the app’s 20 MiB cap; captions limited to 1024 characters. No direct messages or recipient discovery. Failed/uncertain posts require review.
- **Preview 7:** Windows-installed desktop speech voices generate offline WAV narration or replace the audio in a separate MP4 copy. Requires a compatible installed voice; video mux requires FFmpeg and narration must fit the video. No voice cloning, cloud TTS or added music.
- **Preview 7:** descriptive campaign recommendations from manually entered/imported metrics; compares recorded CTR only with at least two platforms each with 100 measured impressions and consistent counts. No inferred attribution, forecasts, or fake data.
- **Preview 6:** optional local Ollama campaign writing generates distinct daily drafts from a verified brief (requires downloaded model, local-only mode, and user confirmation; review factual claims). Failed/incomplete batches save nothing.
- **Preview 6:** approve remaining grouped drafts together, after reviewing the exact per-destination captions, modes, media and privacy settings. Any changed draft or connected account invalidates the review. Drafts start manual; edit destinations individually before review if automatic publishing is desired.
- **Preview 6:** timed plain-text caption editor exports SRT or burns captions into a new MP4 with FFmpeg/libass; original files remain untouched, source audio is retained where present.
- **Preview 5:** Campaign Studio turns one verified brief into 3–14 daily grouped template drafts. Select destinations; all start manual and unscheduled. Reports count destination states and attach latest matching confirmed YouTube/Bluesky public snapshots without estimating metrics; export JSON. Dates are spaced 24 hours apart, so local clock time can change across daylight-saving transitions.
- **Preview 5:** AI storyboard suggests four editable prompts from a brief or accepts 2–8 scene prompts, queues one Wan draft clip at a time, and automatically joins completed clips into a silent MP4. Requires the installed video engine and FFmpeg; local GPU performance varies. Explicitly start or cancel a project, preserve completed scenes on failure, and attach the completed promo to Planner after review. An interrupted submission or assembly requires a new project.
- **Preview 4:** Windows current-user DPAPI protects saved connections and remembered API keys; older plaintext credentials upgrade when successfully read. Credentials generally cannot move to another PC/account; reconnect there. This does not protect against malware running as your Windows user.
- **Preview 4:** opt-in monitoring for up to 25 fetched YouTube/Bluesky posts, every 1, 6, 12 or 24 hours while running. Pause/resume/remove each watch; failed checks wait for the next interval. Compare latest public counters against the preceding snapshot.
- **Preview 4:** Assemble 2–8 approved local MP4 clips in order, each limited to its first 30 seconds. Output is a new silent 720p-class 24 fps MP4, up to four minutes, with local FFmpeg required. Attach it directly to a campaign or download it.
- **Preview 3:** public YouTube and Bluesky post snapshots (actual public counters, never estimated). Enter a public video ID/URL or Bluesky URL/AT URI; YouTube requires your own API key with YouTube Data API enabled, Bluesky public reads require none. Use the optional remembered key or enter it per lookup. Snapshots are cumulative and kept separate from daily manual metrics. Missing/private counters display unavailable. Fetch on demand or explicitly monitor a fetched post using Preview 4. No artificial engagement.
- **Preview 3:** Image Lab generates with the existing local ComfyUI queue. Add a compatible SD 1.5 or SDXL full .safetensors checkpoint you have rights to use in `engine/ComfyUI/models/checkpoints/` (top-level, not a LoRA), then launch the GPU engine and refresh. Checkpoint is not bundled. Try 512×512 first; speed and memory vary. Download generated PNGs or send them to Graphics Studio as a background.
- **Preview 3:** Bluesky text and linked-caption scheduled posts. Connect with a Bluesky-hosted account handle and an app password created in Settings; verify and save. Use manual posting for media or accounts hosted by another provider. No automated likes, follows, replies or unsolicited messages.

## Local writing and video
- Template copy and weekly draft plans work immediately, offline. They use your supplied profile facts; customize each draft before publishing.
- Optional AI writing: install Ollama from https://ollama.com/, run it locally, download a compatible small local model (for example `ollama pull qwen2.5:3b`), type the installed model name in Planner and click Generate with AI. UGN only calls the loopback Ollama API. Use locally installed models, not cloud-tagged models; Ollama itself is a separate application. The optional model runs on your own hardware; check generated facts and links. There is no bundled model.
- Video: install Git for Windows and a compatible NVIDIA driver, then run **Install Video Engine.cmd**. This downloads ComfyUI, CUDA PyTorch and verified Wan 2.1 model weights (roughly 9.8 GB plus dependencies). Allow at least 30 GB free. Run **Start UGN Marketing with Video.cmd** afterwards. Optional **Install Reference Model.cmd** adds VACE. See VIDEO-LAB.md for short-clip presets and GPU memory guidance. Actual generation speed depends on hardware; start with 17 frames.
- Import MP4 up to 100 MiB, preview or attach clips, reformat for horizontal, vertical or square publishing with FFmpeg (install separately or use the video engine's FFmpeg). Generated clips are silent. No music is added.
- Approved campaigns may queue a short vertical AI clip automatically when the video engine is up, then wait for the resulting render.

## Publishing
| Platform | Prepared post packs and scheduling | Actual auto-publishing |
|---|---|---|
| Discord | Yes | Official channel webhook |
| YouTube | Yes | Official upload API with Desktop OAuth |
| Bluesky | Yes | Official text/link API; manual for media |
| Facebook | Yes | Page text and Reels via authorized Page token |
| Instagram | Yes | Professional account local Reels via Facebook Login for Business token |
| TikTok | Yes | Authorized inbox draft upload; finish posting manually |
| X, Reddit | Yes | Manual composer only |

Each community has its own connection. For Discord create a webhook for a channel you control, open Connections, select the community, and save the secret. Mentions are disabled; media is limited to 8 MiB for automatic Discord uploads. For YouTube create a Desktop app OAuth client in your own Google Cloud project with YouTube Data API enabled, then run **Connect YouTube.cmd**, select the community and supply the downloaded OAuth client JSON. Approve your channel in the browser. Test with a private video; public upload access and quota depend on Google's project approval and terms. Files are limited to 100 MiB. Manual destinations are marked ready at the scheduled time: export, open the platform, post, and confirm manually. No fake posting receipts.

Nothing is published from drafts. Review and explicitly approve each schedule, and choose Auto publish per supported destination. Keep the app running, computer awake and internet connected. Optional Start on Login scripts are opt-in and do not change power settings. If a connection changes or a job is more than 24 hours late, review is required. Interrupted/uncertain uploads are not automatically repeated.

## Storage & privacy
All UGN Marketing settings, campaigns, media and receipts are inside the extracted installation:
- `data/profiles.json`: community profiles
- `data/social.json`: campaigns and local tracking
- `data/marketing.json`: SEO history, analytics measurements, tracking links and design settings
- `data/private/`: local OAuth, webhook, Bluesky app password and optional YouTube API key credentials (Windows DPAPI current-user encryption; non-Windows development uses owner-only plaintext files; keep private)
- `data/social-assets/`, `data/videos/`, `data/exports/`: media and downloadable post packs
- `data/jobs.json`: video history
- `engine/`: optional video engine/model files

No previous version is imported. Back up the entire data folder only if you want to retain history. Do not share it, especially private credentials. The separate Ollama program manages its own model files. Publishing sends approved captions/media to your connected social platforms, and optional engine installation contacts upstream download providers. The app's interface and rendering process bind to loopback only. SEO audit requests contact the public URL you submit. Avoid exposing them to a network. For disposal, close the program and remove its extracted folder; revoke provider credentials separately.

## Preview limitations
Planner metrics count drafts and posting states; the Analytics tab separates manually recorded/imported figures from public post snapshots. Platform-private analytics integrations, site-wide SEO monitoring and cross-promotion directory are future features. No public UGN backend or cloud posting while your computer is off. No paid AI API or per-render charge; hardware, electricity, internet and third-party platform limits still apply. Source licenses/attributions: THIRD_PARTY.md. No blanket public source license has been assigned by UGN Studios; confirm licensing before publicly redistributing modified code.

## Portable Windows build
The GitHub Actions workflow tests the source and builds a separate x64 Windows ZIP with the official Python 3.12 embeddable runtime included. Once that build passes, download the workflow artifact, extract it and run **Start UGN Marketing.cmd** without installing Python for the basic manager. The separately optional GPU engine still needs full Python, Git and its model setup. The source ZIP supplied for initial testing does not include the embedded runtime.

## API references
- Bluesky posting: https://bsky.network/docs/tutorials/creating-a-post/ and https://endpoints.bsky.app/
- YouTube public counters: https://developers.google.com/youtube/data/reference/rest/v3/videos/list
- Local ComfyUI image workflow: https://docs.comfy.org/get_started/first_generation

- Windows DPAPI: https://learn.microsoft.com/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata

- Ollama local-only mode: https://docs.ollama.com/faq
- FFmpeg subtitle filter: https://ffmpeg.org/ffmpeg-filters.html#subtitles

- Telegram Bot API: https://core.telegram.org/bots/api
- Windows speech synthesis: https://learn.microsoft.com/en-us/dotnet/api/system.speech.synthesis.speechsynthesizer
