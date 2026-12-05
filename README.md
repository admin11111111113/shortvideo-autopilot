# shortvideo-autopilot

A daily, unattended pipeline that writes, builds, quality-checks and schedules short vertical videos
(YouTube Shorts, TikTok, VK Clips, Facebook Reels, with an optional Yandex Dzen path) for one brand's own channels.

**Context.** I run this for my own SaaS product, [VideoRils](https://videorils.com), an AI app that turns a topic
into a finished short video. The autopilot is its dogfooding channel: every video it publishes is built by the product
itself, and the closing line says so. It drives **only the owner's own accounts**, logged in by hand in a dedicated
Chrome profile. It does not create accounts, buy engagement or touch anyone else's content.

> **Not included:** the video-building engine (*VideoRils Lite*: stock-clip search, TTS voice, animated subtitles,
> promo badge) is a separate commercial desktop app. `generate.py` loads it from `lite_dir` and calls its Python API.
> Without it, the build stage won't run. The scheduling, QA and publishing code is all here.

Code comments are in Russian (the channel is Russian-language). Identifiers and this README are in English.

---

## What it does every day

1. **Top up the queue.** If fewer than `keep_ahead_items` unpublished videos are left, an LLM (Gemini, called through
   the engine) invents a new topic plus a 6–7 scene script in the configured niche. It avoids the last 150 topics.
2. **Edit the script.** An optional "script lab" reviewer flags a weak hook, AI clichés and overlong sentences.
   The LLM gets one rewrite pass, and the rewrite is kept only if it has fewer issues than the draft.
3. **Build the video** with the engine: stock footage per scene, TTS voice-over, subtitles and a promo badge.
   The badge is held back for the first 3 s so the opening doesn't read as an ad.
4. **QA gate.** Whisper transcribes the finished video and compares the words with the script. If the voice garbled
   words, the video is rebuilt once with a plain voice (no stress-mark dictionary). If it fails again, it's dropped.
5. **Burn a hook caption** (ASS subtitles via ffmpeg) over the first 3 seconds. The visual style rotates.
6. **Assign a slot** (for example 13:00 / 19:00 MSK) and save the item to `state.json`.
7. **Schedule it everywhere** through browser automation over the Chrome DevTools Protocol, using each platform's
   native "schedule for later" feature. Each platform gets its own planning window.
8. **Self-check and alert.** Anything not scheduled for the next 2 days, or a queue that is running dry, triggers a
   Windows message box and an optional Telegram message.

## Architecture

```
                 Windows Task Scheduler (daily + at logon)
                                 |
                                 v
  run.bat --> autopilot.py  [single-instance lock | watchdog | once-a-day guard]
                 |
     +-----------+----------------------------------------------+
     | build                                                    | post
     v                                                          v
  generate.py                                               common.ensure_chrome()
   |  Gemini (via engine) --> script JSON                   Chrome, logged-in profile,
   |  script_lab review --> 1 rewrite pass                  off-screen + muted (winpos.py)
   |  hookfx: hook move / look / subtitle style rotation             |
   v                                                         Playwright connect_over_cdp
  VideoRils Lite engine (external)                                   |
   |  stock clips + TTS + subtitles + promo badge         +------+---+---+------+--------+
   v                                                      v      v       v      v        v
  qa.py  -- Groq Whisper --> diff vs script            yt.py  tt.py   vk.py  fb.py   dzen.py
   |  fail --> rebuild with clean voice --> fail --> drop  Studio  Studio  Clips  Reels  (publish
   v                                                     (schedule for later)          at slot time)
  hookfx.burn  (ASS caption, first 3 s)
   |
   v
  state.json queue  <------------------- mark(platform) after each confirmed upload
```

## Modules

| File | Role |
|---|---|
| `autopilot.py` | Entry point and orchestrator: `all` / `auto` / `build N` / `post` / `status` / `pin`. Handles retries, the lock, the watchdog and the final check. |
| `common.py` | Config, queue (`state.json`, atomic writes), logging, slot allocation, Chrome lifecycle, CDP connect, alerts, large-file upload. |
| `generate.py` | LLM script writing, script review pass, engine build, QA gate, auto-remake, history log. `remake <ids>` rebuilds broken items in place. |
| `qa.py` | Speech QA: Whisper transcript vs script (`difflib`), with tolerance for numbers, inflections and short words. Can also be run standalone over the queue. |
| `hookfx.py` | Hook techniques for the first line and on-screen hook styles. Picks without repeating recent videos. Burns the ASS overlay. |
| `yt.py` | YouTube Studio upload, Russian-locale date picker, daily-limit detection, recovery of stuck drafts, optional pinned comment. |
| `tt.py` | TikTok Studio upload. Supports both the old and new date/time picker UIs, sets the AI-generated label and verifies the date and time it set. |
| `vk.py` | VK Clips upload into a community, calendar navigation, verifies the scheduled time from the summary line. |
| `fb.py` | Facebook Reels upload, AI label, handles both the old and new scheduling dialogs and dismisses notices. |
| `dzen.py`, `dzen_article.py` | Yandex Dzen has no scheduling for videos, so videos go out at slot time. Also writes a long-form article per video. **Disabled by default** (captcha; never bypassed). |
| `loops.py` | Experiment: 7–10 s seamless loop videos, where the last phrase flows grammatically into the first. Uses silence detection and an `xfade` back to frame 0. |
| `content_plan.py` | Optional topic plan built from audience pain points, with weighted round-robin and LLM top-up. Renders an HTML overview. |
| `winpos.py` | Keeps automation Chrome windows off-screen (not minimized, because Chrome throttles minimized windows) and muted. Brings a window forward only when a human has to log in. |
| `worktab.py` | Monkey-patches `BrowserContext.new_page` so each script reuses one work tab instead of piling up tabs. |
| `style.json` | Promo-badge phrase sets and a TTS stress dictionary. |

## Notable engineering

**Planning windows that match each platform's limits.**

| Platform | Schedules ahead | Other limits handled |
|---|---|---|
| YouTube Shorts | 14 days | ≤10 uploads per run; ≤1 regular Short per day (posting more hurt reach); detects the daily upload limit and stops |
| TikTok | 9.8 days | TikTok refuses more than 10 days ahead |
| VK Clips | 30 days | Waits up to 15 min for server-side processing |
| Facebook Reels | 25 days | Handles both the old and new scheduling dialogs |
| Dzen | publishes at slot time | Hourly `pin` run; a captcha pauses Dzen for 24 h instead of being bypassed |

**Idempotent retries without duplicates.** Each upload gets 3 attempts with a growing pause (45 s, then 90 s),
each in a fresh tab. Each uploader calls `submitting()` right before the final "Schedule" click. If something fails
after that point, the item isn't retried, so it can't be published twice, and it's flagged for a manual check.
After two failed videos in a row on one platform, the run moves on to the next platform. Stuck YouTube drafts are
found on the next run and scheduled.

**Rate limits and flaky backends.** If the LLM is overloaded (503), the run waits with exponential backoff
(60 s × 2ⁿ, 5 tries). If the LLM returns an invalid script (wrong scene count, too short, a repeated topic, keywords
instead of sentences), it's asked again. Whisper rotates through several API keys. Pinned comments are capped per run
with pauses between them, and they're off by default because identical link comments looked like spam.

**Speech quality gate with auto-remake.** A TTS stress dictionary fixes many words, but it broke some. For example,
an acute accent before the Russian soft sign made the voice read the sign's name aloud. `qa.py` hears what the viewer
hears. It accepts number words ("30" vs "тридцать"), near-identical inflections and dropped short words. It fails on
spelled-out signs, an overall match below 80%, or 3+ mismatches. A failed video is rebuilt once with a plain voice
before it's rejected.

**Variety without repetition.** The hook technique, hook caption style and subtitle style are each picked so they
don't repeat recent videos. If an external daily analytics JSON names a best-performing option, it's used 2 times
out of 3, and the third pick stays exploratory.

**Off-screen browser.** The automation Chrome runs at `-32000,-32000` with background throttling disabled and audio
muted (a launch flag plus an injected `HTMLMediaElement.play` patch). It never steals focus while the owner is
working. A hold file lets the owner bring the windows on-screen for an hour to log in.

**Large uploads over CDP.** Playwright can't pass files over 50 MB to a browser it connected to over CDP. `set_file`
tags the `<input type=file>` (searching shadow roots too) and calls `DOM.setFileInputFiles` with the local path.

**Robust page loads.** The code waits for `domcontentloaded` plus a specific selector, never for `load`, because
trackers on TikTok and VK delay it for minutes. A hung page gets up to 3 reloads. If Chrome's port answers but CDP
doesn't, Chrome is killed and relaunched, and the logins survive because they're stored in the profile.

**No double runs.** An `msvcrt` byte-range lock on `autopilot.lock` is released by the OS when the process dies.
`auto` mode runs at most once per calendar day (`last_run.txt`). A watchdog thread exits the process after
`run_max_min` (default 240) so a hung browser or LLM call can't hold the lock forever.

**Honest labelling.** The uploaders set each platform's "AI-generated / altered content" flag on YouTube, TikTok and
Facebook. The videos' own closing line says they were made with VideoRils.

## Running it

Requirements: Windows (it uses `msvcrt`, `ctypes.windll`, PowerShell for alerts), Python 3.11+, Chrome, and
ffmpeg/ffprobe on PATH. The build stage also needs the VideoRils Lite engine, which isn't included.

```bat
pip install -r requirements.txt
copy config.example.json config.json   & rem then fill in paths, channel IDs, API keys

rem one-time: start Chrome with the profile and log in to each platform by hand
python winpos.py show

python autopilot.py status        & rem what is queued / scheduled where
python autopilot.py build 2       & rem build 2 new videos only
python autopilot.py post          & rem schedule already-built videos only
python autopilot.py               & rem everything
python autopilot.py auto          & rem everything, at most once per day (for Task Scheduler)
python qa.py                      & rem re-check speech of every queued video
python generate.py remake 41 42   & rem rebuild specific items, keeping topic and slot
```

Schedule `run.bat auto` in Windows Task Scheduler to run daily and at logon.

### Configuration (`config.json`)

| Key | Meaning |
|---|---|
| `slots_msk` | Publication times (Moscow time) |
| `keep_ahead_items` / `keep_ahead_days` / `max_builds_per_run` | How large a buffer of built videos to keep |
| `platforms`, `*_ahead_days`, `youtube_max_per_run`, `youtube_per_day` | Which platforms to use and their planning windows |
| `youtube_channel`, `youtube_handle`, `vk_group_name`, `dzen_channel` | The owner's own channel identifiers |
| `niche` | Topic area passed to the LLM |
| `lite_dir`, `video_dir`, `history`, `fonts_dir` | Engine location, output folder, Markdown history log, hook-caption fonts |
| `chrome`, `chrome_profile`, `cdp_port` | Automation browser |
| `groq_api_keys` | Whisper keys for the QA gate (the `GROQ_API_KEY` env var also works) |
| `telegram_bot_token`, `telegram_chat_id` | Optional alert channel |
| `analysis_json`, `stats_json`, `script_lab_dir`, `tabs_module_dir` | Optional hooks into a separate analytics/editor toolkit. Leave them empty to disable. |
| `yt_pin_off`, `dzen_off`, `content_plan` | Feature switches |

`config.json`, `state.json`, logs, screenshots and rendered videos are git-ignored.

## Disclaimer

Platform UIs change often, so the selectors here are a snapshot of late 2026 and are written for the Russian-language
interface. Automating your own accounts can still conflict with a platform's terms. Read them, and use this as a
reference implementation rather than a turnkey tool.
