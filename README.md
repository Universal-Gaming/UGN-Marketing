# UGN Marketing — Preview 26

Self-contained marketing workspace based on the supplied FBNC Social Studio workflow, generalized for any community or small business. No AI generation, paid model, GPU requirement or UGN-hosted backend. The local service handles SQLite, media editing, account sessions and scheduled jobs.

Windows: download the EXE into a writable folder and double-click it. First run extracts a bundled runtime into a sibling folder. The console prints your one-time setup code and opens your browser. Enter your community name, name, username and password. Data remains in the sibling data directory; use Admin → System and backups to export it.

Windows EXE --lan or Linux ./start-linux.sh --lan explicitly allows phones on the same trusted Wi-Fi to use the app while the computer is running. HTTP on LAN is unencrypted: do not expose this port publicly or through port forwarding. Android and iOS support is through a mobile-responsive browser connected to your computer; these are not independent native mobile apps yet.

The calendar supports drafts, review, approval, scheduling, manual post packages, Discord webhooks and Buffer via its official API. Buffer account limits may apply. No live credentials are required to test; do not assume successful mocked integrations prove real publishing access. Video editing uses bundled FFmpeg (import, clip, crop/resize, subtitles, watermarks, optional branded end cards) rather than generation. Ad designs have editable layers, saved templates, local PNG exports and a media library. No FBNC private bookings, partner logos, account information or sample communities are included.

Linux source launch: Python 3.12 and Node installed, run sh start-linux.sh. The Windows package contains its own Python runtime, compiled screens, and FFmpeg. Publishing/scheduled jobs run only while the studio is open.

## Repository layout
The supported app is now in workspace/. Previous previews' generator-era files remain in repository history and at the root for reference only; they are not shipped or invoked by the Preview 26 workflow. Use workspace/launch.py for the new application.

## Public downloads

The GitHub Pages project website lives in `docs/`. Verified Windows previews are published to [GitHub Releases](https://github.com/Universal-Gaming/UGN-Marketing/releases) only after the Windows and Linux verification jobs pass. Download the EXE and checksum from the release. Native Android and iOS packages are planned, not currently released.
