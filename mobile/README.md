# UGN Marketing Mobile Preview 1

Independent local-only mobile planning app. No PC, cloud, AI or hosted backend is required. Features: post drafts, campaign planning, planned dates, brand kit, clipboard and JSON backup import/export. It does not yet include the desktop video editor, ad designer, metrics, background publishing or role permissions. Mobile data is independent of desktop data; backup formats are not interchangeable.

Android APK is a test build signed with a development key; Android users can sideload it if they allow installing from the trusted source. iOS simulator builds run only on a Mac with Xcode Simulator. An iPhone/iPad installable build requires Apple signing/provisioning or TestFlight distribution. Do not distribute the simulator archive as an iPhone installer.

## Installable PWA

The Pages workflow builds the web edition from the same mobile planner through `packaging/build-pwa.py`, adding the manifest, branded application icons, scoped service worker and installation guidance. It runs Chromium and WebKit offline/persistence tests before deploying to `/UGN-Marketing/app/`. No Apple developer signing or cloud data service is used. Open the installed app while online on first launch, and wait for the Offline ready status. Local browser storage is not permanent or encrypted by the app; use JSON backups.
