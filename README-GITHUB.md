# 🤖 Muse Bot on GitHub Actions — FREE, automatic, you do nothing

This runs the Muse-Quality Bot **3 times a day, all by itself**, on
GitHub's free computers. No Colab, no "Run all", no waiting. The
finished video (MP4 + thumbnail + upload pack) appears in the
**Actions tab** — download it to your phone, then upload to YouTube
like always.

**What you get per run:** 1 Short (Loss Leader, 30s, topic researched
fresh by the bot itself — it asks Groq for new topics every run and
never repeats one; the built-in 76-topic bank is only a fallback),
same quality rules as the Colab bot — Groq script, Kokoro/Edge voice,
Perchance 3D illustrations ONLY (no stock photos, ever), PIL energy
motion (impact shakes, whip-pans, jump-cuts, hook zoom pulse),
engagement callouts on emphasis words, word-by-word captions, SFX +
music, thumbnail, upload pack, and an **automated QC gate** — a video
that fails the checks is deleted and the run fails loudly instead of
shipping a bad video.

**What you DON'T get on GitHub:** AnimateDiff (real 2D animation).
GitHub's free computers have **no GPU**, and AnimateDiff needs one.
Videos here use the PIL energy renderer instead (impact shakes,
whip-pans, jump-cuts, hook zoom pulse on stills — the Short 56 v3
energy, without real animation). For AnimateDiff videos, run the
Colab notebook instead.


**Cost:** $0. Public repo = unlimited free minutes. (Private repo =
2,000 min/month free — one run is ~15-25 min, 3 runs/day is
~1,350-2,250 min/month, so public is the safe choice. The repo has
**no secrets in it** — your keys live in GitHub Secrets, not in the
files — so public is safe.)

---

## Setup — do once, from your phone browser (about 10 minutes)

### 1. Make a GitHub account (if you don't have one)
1. Open **github.com** in Chrome on your phone.
2. Tap **Sign up** → make a free account (email + password).
3. Done. (No card, no payment.)

### 2. Make a new repo (PUBLIC)
1. Tap the **+** (top right) → **New repository**.
2. Name: `muse-bot` (anything is fine).
3. Pick **Public** (important — unlimited free minutes).
4. Tap **Create repository**.
5. Leave this tab open — you'll come back here.

### 3. Upload the bot files
1. On your new repo page, tap **"uploading an existing file"**
   (or **Add file → Upload files**).
2. Upload **these files** from your phone (they're in
   `your_files/muse-quality-bot/` — download the folder to your
   phone first if needed, or upload from Google Drive):
   - `muse_bot.py`
   - `run_github.py`
   - `topics.json`
   - `requirements-github.txt`
   - `README-GITHUB.md` (this file, optional)
   - the `.github/workflows/bot.yml` file (inside the `.github`
     folder — **keep the folder structure**: it must be at
     `.github/workflows/bot.yml` in the repo, not at the top level)
   - the `src/` folder (optional — the source of the bot, for
     reference; the run only needs `muse_bot.py`)
   - the `assets/chat-avatars/` folder (the 6 character avatar PNGs
     — needed only if you run the **Chat Stories** channel; see
     below)
3. Tap **Commit changes** (green button at the bottom).
4. Check the repo file list shows `run_github.py` and the
   `.github/workflows/bot.yml` file.

> Tip: uploading a whole folder from a phone is fiddly. Easiest way:
> on your phone, open the repo in Chrome → **Add file → Upload
> files** → pick the files one batch at a time. Do the
> `.github/workflows/bot.yml` file last, in its own upload, and
> GitHub will keep the `.github/workflows/` folders for it.

### 4. Add your key as a Secret (NEVER paste keys in chat or in a file)
1. Repo page → **Settings** (top bar) → left menu **Secrets and
   variables → Actions**.
2. Tap **New repository secret**.
3. Name: `GROQ_API_KEY` → paste your Groq key → **Add secret**.
4. Done. The key is now hidden — nobody (including anyone who
   views the public repo) can see it.
> `PIXABAY_API_KEY` is **no longer needed** — images are 3D
> illustrations only, no stock photos. If you added it before, you
> can leave it (ignored) or delete it. Optional: `HF_TOKEN` +
> variable `HF_IMAGE_ENABLED=1` enable the Hugging Face image
> fallback if Perchance keeps failing — see BUILD-NOTE-3D-ONLY.md.

### 5. Test it once (manual run)
1. Repo page → **Actions** tab (top bar).
2. Left side → **"Muse Bot — Daily Shorts"** → tap **Run workflow**
   (right side) → **Run workflow** (green button).
3. Wait ~15-25 minutes. The run shows a yellow dot while working,
   green tick when done.
4. Tap the finished run → scroll down to **Artifacts** →
   **bot-output-1** → download. It has the MP4 + thumbnail +
   upload-pack TXT.
5. Watch the MP4. If it's good, upload it from YouTube Studio
   using the upload pack.

### 6. That's it — the schedule takes over
- The bot now runs **automatically 9 times a day** — **3 Loss
  Leader + 3 Chat Stories + 3 It Happened To Me** — all in the
  early morning, so the full day's videos are ready **before the
  first posting time**:

  | UTC run | Channel | Video ready (US Eastern) |
  |---|---|---|
  | 05:00 | Loss Leader | ~00:15 ET |
  | 06:00 | Loss Leader | ~01:15 ET |
  | 07:00 | Loss Leader | ~02:15 ET |
  | 08:00 | Chat Stories | ~03:15 ET |
  | 09:00 | Chat Stories | ~04:15 ET |
  | 10:00 | Chat Stories | ~05:15 ET |
  | 11:00 | It Happened To Me | ~06:15 ET |
  | 12:00 | It Happened To Me | ~07:15 ET |
  | 13:00 | It Happened To Me | ~08:15 ET |

  All 9 videos are ready by ~08:15 ET (the 13:00 UTC run finishes
  ~13:08-13:25 UTC = 08:08-08:25 ET, so ~08:15 ET typically and
  ~08:25 ET at the latest if a run is slow). The Loss Leader videos
  for the 08:00 ET post were already ready by ~02:15 ET, and the
  last Relationship Stories video is ready well before its 09:00 ET
  post. Posting times (ET): Loss Leader 08:00 / 12:00 / 19:00, Chat
  Stories 10:00 / 15:00 / 21:00, It Happened To Me 09:00 / 14:00 /
  20:00 (suggested — morning/afternoon/night). (IST runs: 10:30 /
  11:30 / 12:30 / 13:30 / 14:30 / 15:30 / 16:30 / 17:30 / 18:30.)
- Each run picks a **fresh topic it hasn't used before** (the list
  is remembered between runs).
- You just open the **Actions tab** whenever you want, download the
  newest artifact, and upload the video.

---

## How to use it day to day

- **Get a video:** Actions tab → latest green run → Artifacts →
  download `bot-output-N` (ZIP with MP4 + thumbnail + upload pack).
- **Run one right now:** Actions tab → "Muse Bot — Daily Shorts" →
  Run workflow → pick a channel / type your own topic if you want →
  Run workflow.
- **Change the schedule:** edit `.github/workflows/bot.yml` → the
  `cron: "0 5,6,7,8,9,10,11,12,13 * * *"` line (times are UTC; US
  Eastern = UTC − 5 in winter, UTC − 4 in summer). The channel for
  each run comes from the hour map in `run_github.py`.
- **Change the channel:** the schedule runs 3 Loss Leader + 3 Chat
  Stories + 3 It Happened To Me. For What IF Only or Forgotten
  Version, use **Run workflow** and pick the channel there. (What IF
  Only stays hand-made — it is not on the GitHub schedule.)
- **Stop it:** Actions tab → the workflow → **⋯ → Disable workflow**.
  (Or delete the repo.)

## If a run fails (red X)

1. Tap the failed run → tap the failed step (red X) → read the last
   lines of the log.
2. Common causes:
   - **"GROQ_API_KEY is missing"** → the Secret isn't set (step 4
     above) or is spelled wrong. Secret name must be exactly
     `GROQ_API_KEY`.
   - **Perchance / Edge TTS blocked** → normal on datacenter IPs;
     the bot retries Perchance, then uses styled placeholder cards
     and the QC gate FAILS the run (no bad artifact) — check the log
     for the exact failure. Voice falls back to Kokoro/gTTS.
   - **Run timed out** → long-form (480s+) is too slow for GitHub
     CPU runners; keep DURATION_S at 30-45 (Shorts only).
   - **Run timed out** → long-form (480s+) is too slow for GitHub
     CPU runners; keep DURATION_S at 30-45 (Shorts only).
3. After fixing, tap **Re-run jobs** on the failed run.

## Chat Stories (new channel — text-message conversations)

A different kind of Short: a **text-message conversation on screen**
between everyday objects (Phone Charger, TV Remote,
WiFi Router, Fridge, Coffee, AirPods, Hair Dryer). It is the **best fit for GitHub
automation** — the visual is chat bubbles + fixed avatars, so it
needs **no AI images per scene and no AnimateDiff**, and characters
stay consistent because the same 7 avatar images are reused in
every video. Each character has its own Kokoro voice AND its own
personality (Charger exhausted, Remote FURIOUS, Router dramatic,
Fridge chill, Coffee hyper, AirPods anxious, Hair Dryer sassy Gen Z
girl) — every message speaks in that personality, so you know who
is talking from the words alone. Bubbles pop and
slide in one by one in sync with the voiceover, a typing indicator
("...") shows before EVERY reply, a phone notification banner + ding
announces each new message, and it ends with a debate question + a
"next time" tease. The chat is VIBRANT (vivid bubbles, big avatars,
name label above every bubble in that character's colour) and every
conversation is about one PROBLEM the human causes (the charger gets
bent, the remote gets slapped, one AirPod is always lost) — the hook
IS the problem, and every message has a mini-hook carrying you to
the next one. Each Short uses 3-4 characters (never all 7 at once).
Tagline: **"They talk. You watch."**

**How to run it:** Actions tab → "Muse Bot — Daily Shorts" → **Run
workflow** → channel: `chat-stories` → Run workflow. It also runs
3x a day on the schedule (10:00 / 15:00 / 21:00 ET). Channel name:
**Group Chat TV** (user picked Dec 8; YouTube rejected "The Group
Chat"). Handle: try @GroupChatTV (or @TheGroupChat if available).

**What it is NOT:** it is not a guarantee of viral views — the chat
format has 1M–50M-view examples, but no format guarantees that.
Voices are Kokoro (not the locked MAI_03/Chip voices), and if a
character's voice fails, that line falls back to a default voice
rather than killing the run.

## It Happened To Me (Relationship Stories)

A different kind of Short: **relationship drama stories** — betrayal,
wedding drama, family/in-law chaos, revenge/justice — told in the
first person ("My mother-in-law...") for a US audience (women 25-54).
It is the fastest faceless niche right now (Returbe Dec 2026:
1,009,577 views/day, median 4.8M views), and the gap is that every
competitor is long-form (11–75 min) with static visuals — nobody
does Shorts-first with 3D visuals.

**How it works:** every Short is 45–60s, ~110–130 words, 9–11
scenes. The hook is a **banger statement in the first line**,
ideally with a NUMBER ("My mother-in-law sold my $500,000 house
for $50,000"). Stakes stay high in every scene (money, property,
family, marriage or freedom on the line), a new shocking detail
lands every 2–3 scenes, one BIG mid-video twist reframes
everything (the person you trusted was in on it), and it ends with
a debate question ("Was I wrong to...? Comment below") + a
"Tomorrow..." tease. Visuals are 3D Pixar-style illustrations in
the channel's **burgundy + gold** palette, with the SAME character
descriptions repeated in every scene prompt so characters stay
consistent. Captions are white Anton words with gold emphasis, and
the big impact callouts (max 3) are **white text on a solid
burgundy box**. Voice is Kokoro `af_bella` (female, grade A-) for
warm, dramatic first-person narration.

**How to run it:** Actions tab → "Muse Bot — Daily Shorts" → **Run
workflow** → channel: `relationship-stories` → Run workflow. It
also runs 3x a day on the schedule (09:00 / 14:00 / 20:00 ET,
suggested). Channel name: **It Happened To Me** (user picked Dec 8).
First topic: "My mother-in-law sold my $500,000 house for $50,000
while I was on my honeymoon".

**What it is NOT:** character consistency is best-effort — Perchance
takes no reference image, so characters match by repeated
description, not by an image lock. It is not hand-made quality.

## Files in this folder

| File | What it is |
|---|---|
| `muse_bot.py` | The whole bot (script + voice + images + edit). Same file the Colab notebook uses. Never edit by hand — it is regenerated from `src/`. |
| `run_github.py` | GitHub runner: reads config from env, auto-picks a topic, patches the two Colab paths (`/content/...` → local folders), runs the bot. Has a `--self-test` mode. |
| `topics.json` | Topic bank (24 What IF Only / 22 Loss Leader / 18 Forgotten Version / 12 Chat Stories / 15 Relationship Stories) — fallback only; the bot researches fresh topics first. |
| `assets/chat-avatars/` | The 7 fixed Chat Stories character avatars (Charger, Remote, Router, Fridge, Coffee, AirPods, Hair Dryer) — generated once, reused in every chat video. |
| `used_topics.json` | Created on first run; remembers used topics (persisted by the workflow cache). Do NOT upload this by hand. |
| `requirements-github.txt` | Python packages the workflow installs. |
| `.github/workflows/bot.yml` | The schedule + run steps. |
| `src/` | Bot source in 3 parts (for reference / regen). |

## Limits (honest)

- **No GPU → no AnimateDiff.** Shorts use the PIL energy renderer
  (impact shakes, whip-pans, jump-cuts, hook zoom pulse) instead.
- **No MAI_03 / Chip / vdc_5723 voices.** Same as the Colab bot:
  Edge TTS → Kokoro → gTTS.
- **Perchance can be blocked** from GitHub IPs (Cloudflare). The
  bot retries with a stealth browser, then uses styled placeholder
  cards — and the **QC gate fails the run** rather than shipping a
  video full of placeholders. Check the video before uploading.
  Optional Hugging Face fallback: see BUILD-NOTE-3D-ONLY.md.
- **~15-25 min per Short.** Long-form is too slow here — use Colab.
- **Artifacts expire after 30 days.** Download videos you want to
  keep; don't leave them in the Actions tab.
