# BUILD NOTE — LONG-FORM MODE (2026-12-08)

Long-form STARTED in the SAME 3 automated channels (Loss Leader, Chat
Stories / Group Chat TV, Relationship Stories / It Happened To Me).
No new account, no new channel. One long-form per channel per day max.
Built ON TOP of the POV raw-footage update (muse_bot.py 232,267 bytes)
— the POV style (pov_style flag, photorealistic image_style,
REL_JSON_SPEC, phone overlay, narrator voice selection, Hook/Quote
overlays) is preserved untouched.

## What was added

### 1. Long-form mode (`src/bot_part1.py`)
- `LONG_FORM_MAX_S = 600` — 10-min first-test cap for every long-form
  channel. Loss Leader wants 10-15 min eventually; 12-15 min only
  after the first 10-min test proves the GitHub CPU runtime fits the
  90-min job timeout.
- Detection: `LONG_FORM = (os.environ["LONG_FORM"] == "1") or
  (DURATION_S >= 180)`. Runs longer than the cap are clamped to 600s
  with a loud log line (never silently shortened).
- In long-form mode the profile is shallow-copied with
  `kind = "longform"`, `_long_form = True`, `max_shot_s = 12.0`,
  `min_shot_s = 3.0`, and `publish_et` overridden to the long-form
  evening slot.
- Per-channel long-form config (in the profiles):
  - Loss Leader: `longform_n_scenes: 20` (~1 scene / 30s),
    `longform_publish_et: "19:00"`.
  - Chat Stories: `longform_max_msgs: 160` (~1 msg / 3.5s),
    `longform_publish_et: "21:00"`.
  - Relationship Stories: `longform_n_scenes: 20`,
    `longform_captions: True` (long-form KEEPS burned captions +
    POV hook block + bottom quote), `longform_publish_et: "20:00"`.
- `longform_structure` text per channel (chapters/acts, re-hook every
  ~2 min, one big mid-video twist/reveal, debate + tease, FRESH
  DISTINCT story — never the same topic/script as a Short, never a
  stretched-out Short). The Forgotten Version keeps its existing
  long-form structure (fallback when a profile has no
  `longform_structure`).

### 2. Hook formula — locked into ALL long-form scripts
`HOOK_FORMULA` (user direction, 2026-12-08): the hook is DIRECT
(sidha, no warmup), a STRONG statement, BREAKING/shocking, and
something that sounds VERY STRANGE/WEIRD to hear ("sunne me boht
ajeeb lage") — the viewer must stop and think "what?!". NO
introduction, NO title card before the hook — the video starts
directly with the hook line. The formula is injected into the Groq
prompt of every long-form script (chat + non-chat + POV), with
examples ("MY STEPMOM CHECKED INTO A LUXURY HOTEL... SO I CHECKED
INTO THE ROOM ACROSS THE HALLWAY" / "MY FIANCE TRIED TO FLEE THE
COUNTRY WITH MY TRUST FUND...").

### 3. Script generation (`generate_script`)
- Chat long-form: ~160 messages, ~1360 words (word target adjusted
  for the 0.35s typing gap per message), max_tokens 12000 (was 4000),
  acts structure (problem explodes -> escalation -> big twist ->
  climax + fallout).
- Non-chat long-form: `nscenes = prof.get("longform_n_scenes", 12)`
  (20 for LL/Relationship, 12 for Forgotten Version). POV profiles
  use REL_JSON_SPEC in long-form too (two-part hook, quote, Part 1,
  narrator gender, evidence chat, per-scene phone flag) and the
  existing POV normalization still applies.
- Shorts branches unchanged.

### 4. Voice (long-form)
- `_synth_kokoro_per_scene()` (new): synthesizes EACH scene
  separately with Kokoro (~30s audio per call) and concats — a
  10-minute narration as one call is slow and a single failure would
  kill the whole voice. Per-scene calls bound failure to one scene
  and give exact per-scene word timings. Narrator-aware (male/female).
- `synth_voice()`: in long-form mode, Kokoro per-scene is tried
  FIRST (Edge TTS is IP-blocked from GitHub runners — proven — and a
  10-minute SSML is fragile). If it fails, the standard chain
  (Edge -> Kokoro -> gTTS) still runs.
- `_synth_gtts()`: chunks text >4000 chars at sentence boundaries
  and concats (gTTS rejects very long text). Shorts never hit this.
- Chat long-form voice is unchanged (per-message Kokoro, already
  chunked by design).

### 5. Shot planning (`src/bot_part3.py`, `plan_shots`)
- Long-form scenes now split into ~`max_shot_s` chunks (a 50s scene
  becomes ~5x10s shots, alternating full/detail crops) — previously
  exactly 2 chunks at the midpoint, so a 50s scene held one visual
  for 25s. This also improves the Forgotten Version ("never hold one
  visual too long"). Verified by self-test sim: 50s scene -> 5 shots
  of exactly 10.0s.
- Chat render: held micro-states use 0.90s chunks in long-form
  (was 0.30s) — ~150 messages would otherwise create ~2000 states.

### 6. Captions / overlays
- Loss Leader long-form: NO burned captions (standing rule) — only
  2-3 gold serif overlays (`build_overlays_ass`), like Forgotten
  Version.
- Relationship long-form: KEEPS burned word-by-word karaoke captions
  + POV hook block + bottom quote (`build_ass`, via new
  `longform_captions` flag). QC caption checks (jammed words,
  >=80% coverage, fit frame width) now also apply to Relationship
  long-form.
- Chat long-form: no captions (chat text IS the visual), as before.

### 7. Watermark — blended own-logo ONLY (user rule)
- `WATERMARK` centre text (64pt, white@0.35, centre) is GONE from
  both mux paths.
- New default: the channel's OWN display name, small (26pt), low
  opacity (0.20), bottom-right corner — recognisable but never
  intrusive. `LOSS LEADER` / `GROUP CHAT TV` / `IT HAPPENED TO ME`
  (upper-cased display name). Chat videos use bottom margin 140 so
  the mark sits ABOVE the input bar (y 1800-1890), not on it.
- `WATERMARK` env still overrides the text; `WATERMARK=none/off`
  disables it. This is the default for Shorts too (user: "koi
  watermark nhi hona chahiye sirf mere channel ka").
- Notebook CONFIG comments updated to match ("" = blended own
  channel name; "none" = no watermark).

### 8. Clean / safe (no spam, no deletion, no demonetization risk)
- 1 long-form per channel per day MAX (schedule-enforced).
- Used-topic buckets are SEPARATE: long-form topics live under
  `"channel:long"`, Shorts under `"channel"` — a long-form topic
  never repeats a Shorts topic (and vice versa). Research asks for
  long-form topics explicitly (`research_topic(..., long_form=True)`).
- Long-form scripts must be FRESH, DISTINCT stories — the prompt
  forbids reusing a Short's topic/script and forbids stretching a
  Short. Original Groq-researched scripts; Loss Leader facts only
  from SEC filings / reputable press (never fabricated).
- No mass-upload bursts: long-form runs are spaced 2h apart and the
  concurrency group queues them; no auto-upload anywhere (manual
  upload only, unchanged).

### 9. Schedule (`run_github.py` + `.github/workflows/bot.yml`)
- Separate long-form cron (does NOT touch the 9-run Shorts cron):
  `- cron: "0 15,17,19 * * *"`:
  - 15:00 UTC -> Loss Leader long-form (10:00 ET / 20:30 IST)
  - 17:00 UTC -> Chat Stories long-form (12:00 ET / 22:30 IST)
  - 19:00 UTC -> Relationship long-form (14:00 ET / 00:30 IST next day)
- `run_github.py`: `LONG_FORM_HOURS`, `LONG_FORM_DURATIONS` (all
  600s), `LONG_FORM_MAX_S = 600`, `channel_for_long_form_hour()`.
  Scheduled runs pick long-form by hour; manual dispatch has a new
  `long_form` input (0/1) and DURATION_S >= 180 also triggers
  long-form mode.
- Same job (`make-short`, display name now "Make one video"),
  same 90-min timeout, same artifact upload.
- Orientation: long-form keeps each channel's NATIVE orientation
  (vertical 1080x1920 for all three). This reuses the proven render
  paths; landscape Loss Leader long-form is a possible future step,
  not done here.

## Verification
- `py_compile`: ALL OK (part1, part2, part3, run_github.py).
- `python3 run_github.py --self-test`: **ALL PASS** (2026-12-08),
  including new §13 (13 long-form checks: hour map, durations/cap,
  mode detection, hook formula, profile keys, voice, topic buckets,
  watermark helper, captions, chat holds, workflow cron, plan_shots
  sim 50s -> 5x10s, watermark filter + WATERMARK=none + chat margin).
- Stubbed-Groq simulation (no network): LL long-form -> 20 scenes,
  prompt contains HOOK FORMULA + chapters + re-hook + distinct-content
  rule, max_tokens 12000; Relationship long-form -> 20 scenes,
  narrator female, hook_top set, twist at scene 10, POV phone rule;
  Chat long-form -> 160 messages / 160 pseudo-scenes, HOOK FORMULA,
  max_tokens 12000; used-topic buckets separate
  (`loss-leader:long` vs `loss-leader`).
- POV preserved: 20 POV markers in rebuilt muse_bot.py (was 10
  before this change — the count grew because the POV spec text is
  referenced by the new long-form branch too); hook/quote/phone
  overlay code untouched.
- Rebuilt: muse_bot.py 248,934 bytes (was 232,267),
  muse-bot-single.ipynb 305 KB (4 cells),
  muse-quality-bot.ipynb 309 KB (8 cells).

## Expected GitHub runtime (estimates, NOT measured)
- Loss Leader 10-min: script ~2 min + voice (Kokoro per-scene,
  ~600s audio) ~5-10 min + images 20 scenes ~2-3 min + CLIP ~1 min
  + render (~40 shots zoompan) ~10-15 min + concat/mux/QC ~3 min
  = **~25-35 min**. Fits the 90-min timeout.
- Chat Stories 10-min: script ~2 min + voice (~150 Kokoro calls)
  ~6-10 min + render (~1500 states) ~8-12 min + mux/QC ~2 min
  = **~20-30 min**.
- Relationship 10-min: like Loss Leader, **~25-35 min**.
- These are honest estimates from the Shorts timings (a 30s Short
  takes ~10-21 min on the runner, mostly setup + images + render).
  The FIRST long-form test run is the real proof — if any channel
  exceeds ~60 min, the cap stays at 600s and the render must be
  optimized (fewer states / fewer shots) before 12-15 min is tried.

## NOT proven (be blunt)
- NO live long-form run has happened yet — no GitHub run, no video.
  The 10-min runtime, the Groq 20-scene JSON reliability, the Kokoro
  per-scene voice over 600s, and the chat render with ~150 messages
  are all proven only in simulation/static checks. The first live
  test run (one channel, manual dispatch, long_form=1) is required
  before the schedule can be trusted.
- Groq 20-scene JSON (LL/Relationship) and 160-message JSON (Chat)
  are bigger than anything generated live so far (10 scenes / 12
  messages). The repair pass + fail-loud rule apply, but a
  truncation mid-JSON is more likely than in Shorts — the first
  live run will show whether max_tokens 12000 is enough.
- Chat long-form render (~1500 micro-states, ~1500 ffmpeg calls)
  is the least-proven piece; if it is too slow, the held-chunk
  duration (0.90s) can be raised or the slide-in states reduced.
- Long-form orientation is vertical (native). If the user wants
  landscape Loss Leader long-form, that is a separate profile change.
- The 12-15 min Loss Leader duration is NOT enabled (cap 600s).
