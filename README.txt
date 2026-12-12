MangoTube 1.0.2 - experimental MetroTube WP7.5 revival
======================================================
Default phone endpoint: http://crossover.proxy.rlwy.net:42279
The original application assembly identities, ProductID, interface and native
player remain intact. Install the XAP from this package; this final build also
blocks old account authentication calls. Uninstall previous versions first
(this erases local settings and history). Do not enter Google credentials.

RAILWAY UPDATE
1. Replace your existing service's source with the contents of backend/.
   The Dockerfile must be at the root of the deployed service. Redeploy (build
   cache disabled if an outdated yt-dlp version is reused).
2. Retain TCP proxy internal port 8765. Set the following variables:
   PORT=8765
   METROTUBE_PUBLIC_URL=http://crossover.proxy.rlwy.net:42279
   METROTUBE_ALLOW_PUBLIC=1
   METROTUBE_DEMO=1
   METROTUBE_TV_CLIENTS=tv_samsung
   METROTUBE_FALLBACK=1
   METROTUBE_REMUX=1
   METROTUBE_CACHE_MB=96
   METROTUBE_MAX_WORKERS=12
   METROTUBE_MAX_MINUTES=10
   Remove METROTUBE_ACCESS_TOKEN for this public XAP (if previously set).
   If the TCP proxy address changes, the XAP must be repatched. Public mode
   exposes the service to anyone who knows its address; only use for testing
   and monitor Railway usage. Transport from phone to server is plain HTTP.
3. Open http://crossover.proxy.rlwy.net:42279/health on a modern PC. Expected
   JSON contains version 1.0.2, configured true, demo true, node true,
   ffmpeg true and remux true. If it doesn't, check deployment/networking.
4. Open MangoTube, search MangoTube, and play the offline sample. If that
   works, change METROTUBE_DEMO=0 and redeploy. Search a normal public video.
   If it doesn't work, run check_server.py (see below) or send the Railway
   logs and the app error. There is no Google account support.
5. Live videos: TV Samsung extractor first, maintained yt-dlp defaults if
   fallback is needed, non-DRM H.264/AAC only, maximum 30 fps / 720p. Split
   streams are remuxed (not transcoded) using FFmpeg; this can take time.
   Long, large, DRM, age-restricted or otherwise unavailable content may fail.
   Search-backed popular and related feeds are not actual YouTube charts or
   personalized recommendations. Google accounts and write actions disabled.

DIAGNOSTICS
On a PC with Python: python check_server.py
In live mode, optionally specify a public video ID: python check_server.py
--video VIDEO_ID (on a single command line). The check reads health, search
feed, legacy stream map and a two-byte video range. It does not need a key.

TESTING
17 local tests passed (python -m unittest -v test_bridge test_railway test_v102
from backend/). Includes local FFmpeg remux, fallback with mocked provider,
legacy parser contract, range handling and feed schema checks. XAP archive,
DLL metadata layout, user-string references and original asset dimensions
were checked. The XAP has NOT been run in a Windows Phone emulator here.
The Railway host could not be resolved from the build environment. Live
YouTube playback, account-free extraction on Railway and UI rendering on
phone hardware remain unverified. The server can fail if YouTube blocks a
hosting IP or changes its public interfaces. Do not circumvent access controls.

SOURCE
phone/ contains the binary patch and branding scripts. MetroTube.xap is the
original uploaded app. Branding script uses local Noto fonts and Pillow;
fonts are not bundled. It is a maintainer script, not needed for installation.
Backend Docker image includes Node 24, Python and FFmpeg by default. Use
WITH_FFMPEG=0 only together with METROTUBE_REMUX=0 to reduce image size.
