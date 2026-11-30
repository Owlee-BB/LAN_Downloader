# LAN_Downloader

A tiny self-hosted web page for your home network. Paste a YouTube link, press **Download: Video**
(one MP4) or **Download: Audio** (one MP3), and the file downloads. There are no quality, codec or format
menus.

It's built for people who just want the file: grandparents, kids, anyone who'd be confused by the
dozens of options in tools like MeTube or yt-dlp itself. The interface is large, high-contrast and
available in **English and Spanish**, and the files play in the Windows **Media Player** app with no
extra codecs.

> **About this project.** LAN_Downloader was vibe-coded with **Claude Code (Claude Opus 5.5)**. The
> author wanted it built quickly, with minimal oversight, for a family member, and also used it to
> test AI-assisted coding of a web UI and Docker containers. The AI wrote the code and tests from a detailed
> written spec, and verified them with real downloads. The code has had limited human
> review, so read it before trusting it, and expect rough edges. Issues and pull requests are welcome.

## Screenshots

| Light mode | Dark mode |
|---|---|
| ![LAN_Downloader in light mode: link box, two download buttons and Recent downloads](docs/screenshots/light.png) | ![The same page in dark mode](docs/screenshots/dark.png) |

## Features

- **Two buttons, no options.** Video becomes MP4 (H.264 + AAC) and audio becomes MP3 (320 kbps). Both
  are chosen for maximum compatibility.
- **YouTube only:** `youtube.com`, `m.youtube.com`, `music.youtube.com`, `youtu.be`, Shorts and playlists.
  Any other link gets a friendly error.
- **Playlists → ZIP.** Private or deleted entries are skipped, and you're told "10 of 12 downloaded".
- **Mix-safe.** A `watch?v=…&list=…` link downloads just that video, so a song opened from an endless
  YouTube Mix doesn't download hundreds of videos.
- **Every dubbed audio language** goes into the MP4 as a separate track, with the original first, plus
  every manually uploaded subtitle track (off by default).
- **Light and dark mode.** It follows the device's setting, and the sun/moon button switches it.
- **Live progress** and an automatic download when the file is ready.
- **Recent downloads** is one list shared by every device on the LAN, so a closed tab doesn't lose a
  finished file.
- **Fixes itself.** yt-dlp updates on start, on a schedule, and automatically after an extraction
  failure, with one retry.
- **Simple admin page** with versions, an error log and an **Update program** button.
- **One container.** No database and no accounts. It runs on x86-64 and ARM64 Linux.

## Quick start

Requirements: a Linux machine on your network with Docker and Docker Compose.

```bash
git clone https://github.com/Owlee-BB/LAN_Downloader.git
cd LAN_Downloader
cp .env.example .env        # then edit .env and set ADMIN_PASSWORD
docker compose up -d --build
```

Then open `http://<server-ip>:50000` from any device on your network.

> ⚠️ **Change the admin password.** The default login is `admin` / `admin`. Set `ADMIN_PASSWORD` in `.env`
> before you start the container.

### Using the prebuilt image (no build step)

The included workflow (`.github/workflows/docker-publish.yml`) runs the tests and publishes an amd64 + arm64
image to GitHub Container Registry on every push to `main` and on `v*` tags. In `compose.yaml`, delete the
`build: .` line and set:

```yaml
    image: ghcr.io/owlee-bb/lan_downloader:latest
```

Then run `docker compose pull && docker compose up -d`.

### Building for another architecture

If you build on an Apple Silicon Mac for an x86-64 server:
`docker buildx build --platform linux/amd64 -t lan-downloader:latest .`. The Dockerfile builds natively on
both amd64 and arm64.

### Proxmox LXC

Docker inside an unprivileged LXC needs the **nesting** and **keyctl** features:
`pct set <ctid> --features nesting=1,keyctl=1`.

## Configuration

Put any of these in a `.env` file next to `compose.yaml`.

| Variable | Default | Meaning |
|---|---|---|
| `PORT` | `50000` | Port that browsers connect to |
| `ADMIN_USER` | `admin` | Admin login name |
| `ADMIN_PASSWORD` | `admin` | Admin password (**change this**) |
| `FILE_TTL_MINUTES` | `30` | How long finished files are kept, counted from when they're ready |
| `LOG_TTL_HOURS` | `0` | How long error-log entries are kept; `0` = forever (still capped at 200 entries) |
| `YTDLP_CHANNEL` | `stable` | `stable` or `nightly` |
| `UPDATE_INTERVAL_HOURS` | `24` | Automatic yt-dlp update interval (`0` = only on start-up) |
| `DEFAULT_LANGUAGE` | `en` | `en` or `es` on first visit (after that each browser remembers its choice) |
| `HTTPS_DOMAIN` | *(empty)* | HTTPS option only: hostname for the certificate |
| `DNS_API_TOKEN` | *(empty)* | HTTPS option only: Cloudflare or DuckDNS API token |

`./data` holds the error log, settings, the session-signing secret and an optional `cookies.txt`.
Downloads themselves stay inside the container and are deleted after `FILE_TTL_MINUTES`.

### Security notes

- This is meant for a **trusted home LAN**. Don't expose it to the internet. It has no user
  accounts, and anyone who can reach it can download.
- Over plain HTTP, the admin password travels **unencrypted** on your LAN. Use one you don't use anywhere else.
- Five wrong admin passwords in a row lock the login for 5 minutes. A session lasts 8 hours.

## What you get

**Video → MP4.** H.264 video, AAC audio, `mov_text` subtitles and the thumbnail as cover art, with `+faststart`.
- **Video:** 1080p H.264 at the highest frame rate offered, copied without re-encoding. If there's no 1080p H.264,
  it takes the lowest resolution *above* 1080p (e.g. 1440p VP9) and re-encodes it to H.264 at that size
  (`libx264 -preset veryfast -crf 18`). If nothing reaches 1080p, it takes the highest resolution and
  re-encodes only if it isn't already H.264. For vertical videos (Shorts), "1080p" means the short side.
- **Audio:** one track per language YouTube offers. The original language comes first and is the default.
  Each track has an ISO 639-2 language tag and a readable name such as "English (original)" or "Español".
  Opus-only languages are converted to AAC 192 kbps.
- **Subtitles:** manually uploaded subtitles only (never auto-generated captions), in every language, all
  **off** by default.

**Audio → MP3.** The highest-bitrate audio in the original language, encoded with LAME at 320 kbps CBR. Its
ID3 title is the video title, and the thumbnail is the cover art.

**Playlists → ZIP** of MP4s or MP3s, each built exactly like a single download. The ZIP is uncompressed,
because media files don't shrink.

**File names** are the YouTube title, with characters Windows forbids replaced, capped at 150 characters,
and duplicates inside a ZIP numbered ` (2)`, ` (3)` and so on.

## Keeping yt-dlp working

YouTube changes often, and the fix is almost always a newer yt-dlp. The app updates yt-dlp:

- **on container start**, then every `UPDATE_INTERVAL_HOURS`;
- **when Update program is pressed** on the admin page (it also clears the error log);
- **automatically after a failure.** If a download fails with an extraction-type error (not "private" or
  "deleted"), the app updates yt-dlp and retries the job once. Both steps are logged.

Updates wait for any running download to finish, so the page never goes down. Each download runs in a
fresh Python process, so a new yt-dlp applies to the next download without a restart.

- **Channels:** `stable` runs `pip install -U "yt-dlp[default]"`. `nightly` adds `--pre`. Switching from nightly
  back to stable takes effect after recreating the container (`docker compose up -d --force-recreate`).
- **JavaScript runtime:** the image includes **Deno**, which yt-dlp needs for full YouTube support.
- **Cookies:** put a Netscape-format `cookies.txt` in `./data` to help with age-restricted videos. It's
  only used if present, and yt-dlp may rewrite it as cookies refresh.
- **Plugins:** yt-dlp's plugin directories aren't disabled, so you can add a PO-token provider plugin
  without code changes.

**Admin page.** Click `Version: …` in the top-right corner. It shows the yt-dlp, Deno and FFmpeg versions,
the last update check, running and queued jobs, and the error log (newest first, raw yt-dlp details in an
expandable section).

## Optional HTTPS

Chrome doesn't warn about plain HTTP on local IP addresses, so HTTPS is usually unnecessary. If you want it
anyway, `compose.https.yaml` adds a Caddy reverse proxy with a real Let's Encrypt certificate obtained through
a **DNS challenge**. That needs no inbound internet ports and nothing installed on client devices.

1. Get a domain that you manage on **Cloudflare**, or a free **DuckDNS** name (`something.duckdns.org`).
2. Point it at your server's **LAN** IP (an A record such as `192.168.1.50`).
3. Create an API token: a Cloudflare token with *Zone → DNS → Edit*, or your DuckDNS token.
4. Add `HTTPS_DOMAIN=…` and `DNS_API_TOKEN=…` to `.env`.
5. Start it with `docker compose -f compose.yaml -f compose.https.yaml up -d --build`.
6. Open `https://<your-domain>:50000`.

Names ending in `.duckdns.org` use DuckDNS. Anything else uses Cloudflare. Certificates are kept in the
`caddy_data` volume. The override needs Docker Compose v2.24 or newer.

## Development

The tests need Python 3.12, FFmpeg and the app's dependencies, so run them in the image's `test` stage:

```bash
docker build --target test -t lan-downloader:test . && docker run --rm lan-downloader:test
```

The tests make no network calls. They cover URL classification, file naming, format selection, the FFmpeg
command builders, the subtitle-flag fix, the error log, the API, admin lockout and i18n key parity.

```
Dockerfile            base → test (pytest) → runtime stages
compose.yaml          the service (plain HTTP)
compose.https.yaml    optional Caddy HTTPS override; caddy/ holds its Dockerfile and Caddyfile
app/
  main.py             FastAPI routes, SSE progress, admin API, start-up and background tasks
  config.py           environment settings and the persisted session secret
  jobs.py             one-at-a-time queue, job state, worker supervision, auto-retry
  worker.py           per-job subprocess: extract, select, download, mux, zip; JSON-line progress
  selection.py        pure format selection          urls.py        pure URL classification
  naming.py           pure file naming               ffmpeg_mux.py  FFmpeg command builders
  mp4fix.py           clears FFmpeg's forced "enabled" flag on MP4 subtitle tracks
  languages.py        ISO 639-1 → 639-2 codes and native language names
  errors.py           yt-dlp error → i18n key        errorlog.py    JSON error log (cap, TTL, clear)
  updater.py          yt-dlp updates (stable/nightly) admin.py      login, lockout, sessions
  cleanup.py          every-minute expiry and the start-up wipe
static/               index.html, app.js, styles.css, admin.html, flags/, i18n/en.json + es.json
tests/                pytest, no network
```

Adding a language means adding `static/i18n/<code>.json` with the same keys, plus a flag button. A test
checks that the language files have matching keys.

## First-run checklist

- [ ] Open `http://<server IP>:50000` on the device that will use it, download a video and a playlist ZIP, and confirm the browser shows no warning. If it does, consider the HTTPS override.
- [ ] Play an MP4 with two audio languages and subtitles. Confirm the track and subtitle menus work and the original language plays first.
- [ ] Download a playlist containing a private video, and confirm the ZIP name and "x of y downloaded".
- [ ] Switch to Spanish and run one video and one audio download.
- [ ] Close the tab mid-download, reopen it, and fetch the file from Recent downloads. Watch the timer count down and the row expire.
- [ ] Force a failure, and check the error message, the automatic update and retry, and the admin log entry. Then press Update program and confirm the log clears.

**Media player note:** on Windows, use the **Media Player** app in Windows 10/11. It has menus for switching
audio language and subtitles. Legacy Windows Media Player 12 has weak support for multiple audio tracks
and MP4 subtitles.

## Disclaimer

This project is not affiliated with or endorsed by YouTube or Google. It's a thin interface around
[yt-dlp](https://github.com/yt-dlp/yt-dlp) and [FFmpeg](https://ffmpeg.org/). You are responsible for how you
use it. Only download content you have the right to download, and follow YouTube's Terms of Service and the
copyright laws where you live.

## Credits

- [yt-dlp](https://github.com/yt-dlp/yt-dlp) does all the YouTube work (Unlicense).
- [FFmpeg](https://ffmpeg.org/) handles muxing and conversion. It's installed from Debian in the image (LGPL/GPL).
- [Deno](https://deno.com/) is the JavaScript runtime yt-dlp uses.
- [FastAPI](https://fastapi.tiangolo.com/), [Uvicorn](https://www.uvicorn.org/) and [Caddy](https://caddyserver.com/) power the web server and the optional HTTPS proxy.
- MeTube was a reference for how yt-dlp updates and progress reporting work.
- Written with [Claude Code](https://claude.com/claude-code) (Claude Opus 5.5).

## License

[MIT](LICENSE). The licence covers this project's own code. The Docker image also contains third-party
software (FFmpeg, Deno, yt-dlp and others) under their own licences.
