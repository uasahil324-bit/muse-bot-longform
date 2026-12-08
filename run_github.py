#!/usr/bin/env python3
"""Muse-Quality Bot — GitHub Actions runner.

Runs the SAME bot as the Colab notebook (muse_bot.py), but on a free
GitHub Actions CPU runner instead of Colab. Sahil does nothing — the
workflow runs on a schedule and the finished video lands in the
Actions tab as a downloadable artifact.

HOW IT WORKS
------------
muse_bot.py is written for Colab (paths under /content, keys from
Colab Secrets, download via google.colab). This runner does NOT edit
that file. Instead it:
  1. reads config from environment variables (CHANNEL / TOPIC /
     DURATION_S / WATERMARK, with the same defaults as the Colab CONFIG),
  2. when TOPIC is empty, the bot researches a fresh topic itself
     via Groq (filtered against used_topics.json so topics never
     repeat — the file is persisted between runs by the workflow's
     actions/cache step) and falls back to its built-in bank if
     research fails. A TOPIC given in the workflow input is used
     as-is (and recorded in used_topics.json too),
  3. loads muse_bot.py, patches ONLY the two Colab paths
     ("/content/mqbot" -> ./mqbot, "/content/output" -> ./output),
     and execs it in a namespace where CHANNEL / TOPIC / DURATION_S
     are already defined (exactly how the notebook RUN cell does it).

ANIMATEDIFF ON GITHUB: NO. GitHub free runners are CPU-only (no GPU),
and AnimateDiff needs a CUDA GPU. The bot's own code already gates
animation behind a CUDA check, so on GitHub it logs
"no CUDA GPU found — using Ken Burns stills" and builds the video
with Ken Burns motion, exactly like the Colab bot did before
AnimateDiff was added. AnimateDiff stays Colab-only.

KEYS: GROQ_API_KEY comes from GitHub Secrets (workflow env). It is
NEVER written to any file. If GROQ_API_KEY is missing the run fails
fast with a clear message instead of dying halfway through script
generation. PIXABAY_API_KEY is NO LONGER USED (3D illustrations only
— no stock photos; the old secret is ignored if present). HF_TOKEN is
OPTIONAL and OFF by default (Hugging Face image fallback — only used
when HF_IMAGE_ENABLED=1 is also set; see src/bot_part2.py).

Usage:
    GROQ_API_KEY=... python3 run_github.py
    python3 run_github.py --self-test   # no keys/network needed
"""
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BOT_FILE = os.path.join(HERE, "muse_bot.py")
TOPICS_FILE = os.path.join(HERE, "topics.json")
USED_FILE = os.path.join(HERE, "used_topics.json")

# Colab-only strings in muse_bot.py, replaced at runtime (the file on
# disk is never modified, so the Colab notebook keeps working as-is).
PATCHES = [
    ('OUT = "/content/mqbot"', 'OUT = "mqbot"'),
    ('final_dir = "/content/output"', 'final_dir = "output"'),
]
# NOTE: no patch for the bot's own "add it in Colab Secrets" error
# message — the runner fails fast with a clear message when
# GROQ_API_KEY is missing, before the bot ever runs, so that
# message can never trigger from here.


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


# Scheduled runs pick the channel from the UTC hour (9 runs/day:
# 3 Loss Leader + 3 Chat Stories + 3 It Happened To Me), ALL made in
# the early morning so Sahil always has the full day's videos ready
# BEFORE the first posting time (user: "time se pehle 3 video ready
# ho mere paas hmesha"). Loss Leader batch first (05/06/07 UTC),
# then the Chat Stories batch (08/09/10 UTC), then the Relationship
# Stories batch (11/12/13 UTC) — the three channels stay separate.
# All 9 videos are ready by ~08:15 ET (the 13:00 UTC run finishes
# ~13:08-13:25 UTC = 08:08-08:25 ET, so ~08:15 ET typically and
# ~08:25 ET at the latest if a run is slow), before the 09:00 ET
# first It Happened To Me post. Manual dispatch
# (workflow_dispatch) uses the channel the user picked in the
# Actions tab. What IF Only stays hand-made and is never on the
# schedule.
SCHEDULE_CHANNELS = {5: "loss-leader", 6: "loss-leader",
                     7: "loss-leader", 8: "chat-stories",
                     9: "chat-stories", 10: "chat-stories",
                     11: "relationship-stories",
                     12: "relationship-stories",
                     13: "relationship-stories"}

# Scheduled-run durations (seconds). Relationship Stories Shorts are
# 45-60s (median 57s for the niche) — longer than the 30s default
# the other two channels use. Applies to SCHEDULED runs only; manual
# dispatch uses the DURATION_S input (default 30).
SCHEDULE_DURATIONS = {"loss-leader": 30, "chat-stories": 30,
                      "relationship-stories": 50}

# LONG-FORM schedule (1 per channel per day, SAME channels, no new
# account — user: "inme hi long form bhi start krte h"). Runs AFTER
# the Shorts morning batch (05:00-13:00 UTC) so nothing collides;
# the muse-bot concurrency group queues a run if the previous one
# overruns. Times (UTC / ET / IST):
#   15:00 UTC -> Loss Leader long-form      (10:00 ET / 20:30 IST)
#   17:00 UTC -> Chat Stories long-form     (12:00 ET / 22:30 IST)
#   19:00 UTC -> Relationship long-form     (14:00 ET / 00:30 IST next day)
LONG_FORM_HOURS = {15: "loss-leader", 17: "chat-stories",
                   19: "relationship-stories"}
# First-test cap: 10 min (600s) for every long-form channel. Loss
# Leader wants 10-15 min eventually; 12-15 min only after the first
# 10-min test proves the GitHub CPU runtime fits the 90-min timeout.
LONG_FORM_DURATIONS = {"loss-leader": 600, "chat-stories": 600,
                       "relationship-stories": 600}
LONG_FORM_MAX_S = 600

def channel_for_long_form_hour(hour):
    """UTC hour -> channel for scheduled long-form runs (None if the
    hour is not a long-form hour)."""
    try:
        return LONG_FORM_HOURS.get(int(hour))
    except Exception:
        return None

def channel_for_schedule_hour(hour):
    """UTC hour -> channel for scheduled runs. Unknown hours fall back
    to Loss Leader (never crash on an unexpected hour)."""
    try:
        return SCHEDULE_CHANNELS.get(int(hour), "loss-leader")
    except Exception:
        return "loss-leader"


def load_topics():
    with open(TOPICS_FILE) as f:
        return json.load(f)


def load_patched_bot():
    """Read muse_bot.py, apply the Colab-path patches, return source."""
    src = open(BOT_FILE).read()
    for old, new in PATCHES:
        if old not in src:
            raise RuntimeError(
                f"Patch anchor not found in muse_bot.py: {old!r}. "
                "The bot file changed — update PATCHES in run_github.py.")
        src = src.replace(old, new)
    return src


def run_bot():
    event = os.environ.get("GITHUB_EVENT_NAME", "")
    long_form = os.environ.get("LONG_FORM", "").strip() == "1"
    if event == "schedule":
        # scheduled run: channel comes from the UTC hour, not the
        # workflow default (the workflow passes 'loss-leader' for
        # scheduled runs too, but the hour map overrides it).
        # Long-form hours (15/17/19 UTC) run AFTER the Shorts batch.
        hour = time.gmtime().tm_hour
        lf_channel = channel_for_long_form_hour(hour)
        if lf_channel:
            long_form = True
            channel = lf_channel
            duration_s = LONG_FORM_DURATIONS[channel]
            log(f"Scheduled LONG-FORM run (UTC {hour:02d}:00) -> "
                f"channel={channel}, {duration_s}s")
        else:
            channel = channel_for_schedule_hour(hour)
            duration_s = SCHEDULE_DURATIONS.get(channel, 30)
            log(f"Scheduled run (UTC {hour:02d}:00) -> channel={channel}")
            log(f"Scheduled duration for {channel}: {duration_s}s")
    else:
        channel = os.environ.get("CHANNEL", "what-if-only").strip() or "what-if-only"
        if event:
            log(f"Manual run ({event}) -> channel={channel}")
        try:
            duration_s = int(os.environ.get("DURATION_S", "30"))
        except ValueError:
            duration_s = 30
        if not long_form and duration_s >= 180:
            long_form = True
    topic = os.environ.get("TOPIC", "").strip()
    if long_form:
        if duration_s > LONG_FORM_MAX_S:
            log(f"LONG-FORM: requested {duration_s}s exceeds the "
                f"10-min first-test cap — clamped to {LONG_FORM_MAX_S}s.")
            duration_s = LONG_FORM_MAX_S
        os.environ["LONG_FORM"] = "1"
        log(f"LONG-FORM MODE: {channel} | {duration_s}s "
            f"(cap {LONG_FORM_MAX_S}s)")
    watermark = os.environ.get("WATERMARK", "")

    if not os.environ.get("GROQ_API_KEY"):
        print("ERROR: GROQ_API_KEY is missing.", flush=True)
        print("Add it as a GitHub Secret: repo -> Settings -> Secrets and "
              "variables -> Actions -> New repository secret -> "
              "name GROQ_API_KEY, value = your Groq key.", flush=True)
        print("The bot cannot write a script without it, so the run stops "
              "here instead of failing halfway.", flush=True)
        return 2
    if not os.environ.get("PIXABAY_API_KEY"):
        print("NOTE: PIXABAY_API_KEY is not set — fine, it is no longer "
              "used (3D illustrations only, no stock photos).",
              flush=True)

    if not topic:
        # Empty = let the bot research a fresh topic itself (Groq,
        # filtered against used_topics.json, bank fallback inside
        # the bot). The bot prints the picked topic in the log.
        log("TOPIC: (auto — the bot will research a fresh topic)")
    else:
        log(f"TOPIC (yours): {topic}")

    os.environ["WATERMARK"] = watermark
    log(f"Config: channel={channel} | duration={duration_s}s | "
        f"long_form={long_form} | watermark={watermark!r} "
        f"(empty = blended own channel name)")
    log("GitHub runner: CPU-only, no GPU — AnimateDiff off, "
        "Ken Burns stills motion (same as the pre-animation Colab bot).")

    src = load_patched_bot()
    namespace = {
        "__name__": "__main__",
        "__file__": BOT_FILE,
        "CHANNEL": channel,
        "TOPIC": topic,
        "DURATION_S": duration_s,
    }
    t0 = time.time()
    try:
        exec(compile(src, BOT_FILE, "exec"), namespace)
    except SystemExit as e:
        raise
    except Exception as e:
        print(f"\nBOT FAILED: {type(e).__name__}: {e}", flush=True)
        print("Check the log above for the failing step. Fallbacks "
              "(script template, voice engines, image sources) already "
              "ran inside the bot — this error means all of them failed "
              "or rendering crashed.", flush=True)
        return 1
    took = time.time() - t0

    result = namespace.get("RESULT") or {}
    topic = namespace.get("TOPIC", topic) or topic
    video = result.get("video", "")
    thumb = result.get("thumb", "")
    pack = result.get("pack", "")
    ok = bool(video and os.path.exists(video))
    print("\n================ GITHUB RUN SUMMARY ================")
    print(f"Channel:  {channel}")
    print(f"Topic:    {topic}")
    print(f"Video:    {video}")
    print(f"Thumb:    {thumb}")
    print(f"Pack:     {pack}")
    print(f"QC:       {'PASS' if result.get('qc_ok') else 'REVIEW NEEDED'}")
    print(f"Time:     {took / 60:.1f} min")
    print("Download the files from the Actions tab -> this run -> "
          "Artifacts.")
    print("====================================================")
    return 0 if ok else 1


def self_test():
    """No keys, no network. Checks the runner's own wiring:
    patches apply, patched source compiles, topic bank matches
    the bot's built-in bank, research functions exist,
    AnimateDiff gate returns False without a GPU."""
    fails = []

    import re

    def check(name, cond, detail=""):
        print(f"  [{'PASS' if cond else 'FAIL'}] {name} {detail}")
        if not cond:
            fails.append(name)

    print("--- run_github.py self-test ---")
    # 1. patches apply + patched source compiles
    try:
        src = load_patched_bot()
        check("patches apply", True)
        check("no /content/mqbot left",
              '"/content/mqbot"' not in src)
        check("no /content/output left",
              '"/content/output"' not in src)
        compile(src, BOT_FILE, "exec")
        check("patched bot compiles", True)
    except Exception as e:
        check(f"patch/compile ({e})", False)
        src = ""
    # 2. topic bank loads + the bot's built-in bank matches it +
    #    the bot defines the research functions (topic picking now
    #    lives inside the bot, not in this runner).
    # (save/restore used_topics.json — a test must not mark real
    # topics as used)
    used_backup = None
    try:
        used_backup = open(USED_FILE).read()
    except Exception:
        pass
    try:
        bank = load_topics()
        check("topic bank loads",
              set(bank) == {"what-if-only", "loss-leader",
                            "the-forgotten-version", "chat-stories",
                            "relationship-stories"},
              f"({sum(len(v) for v in bank.values())} topics)")
        check("relationship-stories bank has 15 topics incl. the approved first topic",
              len(bank.get("relationship-stories", [])) == 15
              and bank["relationship-stories"][0].startswith(
                  "My mother-in-law sold my $500,000 house"))
        m2 = re.search(r"TOPIC_BANK = \{.*?\n\}\n", src, re.S)
        ns2 = {}
        exec(m2.group(0), ns2)
        check("bot's built-in bank matches topics.json",
              ns2.get("TOPIC_BANK") == bank)
        check("research_topic + pick_topic_auto defined in bot",
              "def research_topic(" in src
              and "def pick_topic_auto(" in src
              and "def _topic_is_duplicate(" in src)
        check("chat-stories profile + render defined in bot",
              '"chat-stories"' in src
              and "CHAT_CHARACTERS = {" in src
              and "def render_chat_video(" in src
              and "def run_chat_bot(" in src
              and "def _synth_chat_kokoro(" in src)
        check("relationship-stories profile defined in bot",
              '"relationship-stories"' in src
              and '"It Happened To Me"' in src
              and '"@ItHappenedToMe"' in src
              and 'kokoro_voice": "af_bella"' in src
              and 'callout_back": "8A1538"' in src
              and 'callout_border_style": 3' in src
              and '"n_scenes": 10' in src)
        check("relationship-stories research prompt + bank in bot",
              '"relationship-stories": (' in src
              and '"relationship-stories": [' in src
              and "My mother-in-law sold my $500,000 house" in src)
        check("Kokoro voice comes from the profile (not hardcoded am_adam)",
              'prof.get("kokoro_voice", "am_adam")' in src
              and 'prof.get("kokoro_speed", 1.0)' in src)
        check("burgundy-box callout renderer present in part3",
              "callout_border_style" in src
              and "callout_back" in src
              and "callout_primary" in src)
        check("no fictional/dramatized disclaimer anywhere in the bot",
              "dramatized for entertainment" not in src.lower()
              and "fictional and dramatized" not in src.lower()
              and "this story is fictional" not in src.lower())
        yml = open(os.path.join(HERE, ".github", "workflows",
                                "bot.yml")).read()
        check("workflow cron is the 9-run morning batch",
              '"0 5,6,7,8,9,10,11,12,13 * * *"' in yml)
        check("workflow manual choices include relationship-stories",
              "relationship-stories" in yml)
        check("schedule durations: relationship-stories = 50s",
              SCHEDULE_DURATIONS.get("relationship-stories") == 50
              and SCHEDULE_DURATIONS.get("loss-leader") == 30
              and SCHEDULE_DURATIONS.get("chat-stories") == 30)
    except Exception as e:
        check(f"topic bank ({e})", False)
    finally:
        try:
            if used_backup is None:
                os.remove(USED_FILE)
            else:
                open(USED_FILE, "w").write(used_backup)
        except Exception:
            pass
    # 3. AnimateDiff gate: no CUDA here -> must be False, so the bot
    #    would use Ken Burns stills on a GitHub CPU runner.
    try:
        import re
        m = re.search(r"def _anim_available\(\):.*?return False\n",
                      src, re.S)
        ns = {}
        exec(m.group(0), ns)
        check("AnimateDiff gate = False without GPU",
              ns["_anim_available"]() is False)
    except Exception as e:
        check(f"anim gate ({e})", False)
    # 4. missing-key guard: run_bot() with no GROQ_API_KEY must exit 2
    try:
        import subprocess
        env = dict(os.environ)
        env.pop("GROQ_API_KEY", None)
        r = subprocess.run([sys.executable, __file__],
                           capture_output=True, text=True, env=env,
                           timeout=60)
        check("missing GROQ_API_KEY fails fast (exit 2)",
              r.returncode == 2 and "GROQ_API_KEY is missing" in r.stdout,
              f"(exit {r.returncode})")
    except Exception as e:
        check(f"missing-key guard ({e})", False)
    # 5. 3D-only image chain + motion + QC gate present; no stock/Pollinations
    try:
        check("no stock image code (pixabay/wikimedia/pollinations)",
              "def pixabay_image(" not in src
              and "def wikimedia_image(" not in src
              and "def pollinations_image(" not in src
              and "pixabay_image(" not in src
              and "wikimedia_image(" not in src
              and "pollinations_image(" not in src,
              "(any call would ship stock/watermarked images)")
        check("perchance client + HF optional + placeholder + CLIP present",
              "def _perchance_attempt(" in src
              and "def perchance_image(" in src
              and "def hf_image(" in src
              and "HF_IMAGE_ENABLED" in src
              and "def placeholder_image(" in src
              and "def clip_check_images(" in src
              and "def _clip_score(" in src)
        check("motion renderer + QC gate + callouts present",
              "def render_shot_pil(" in src
              and "def qc_video(" in src
              and "shake_times" in src
              and "Style: Callout" in src
              and "def placeholder_summary(" in src)
        check("chat cast is 7 objects (no Boss/Mom, Hair Dryer in)",
              '"Boss":' not in src and '"Mom":' not in src
              and '"Coffee"' in src and '"AirPods"' in src
              and '"Hair Dryer"' in src and "hairdryer.png" in src
              and "af_heart" in src and "af_sky" in src
              and "am_puck" in src)
        reqs = open(os.path.join(HERE, "requirements-github.txt")).read()
        check("requirements: transformers in, perchance out",
              "transformers" in reqs
              and "\nperchance\n" not in "\n" + reqs + "\n")
        check("schedule hour map: 3 Loss Leader + 3 Chat Stories + 3 Relationship Stories (morning batch)",
              channel_for_schedule_hour(5) == "loss-leader"
              and channel_for_schedule_hour(6) == "loss-leader"
              and channel_for_schedule_hour(7) == "loss-leader"
              and channel_for_schedule_hour(8) == "chat-stories"
              and channel_for_schedule_hour(9) == "chat-stories"
              and channel_for_schedule_hour(10) == "chat-stories"
              and channel_for_schedule_hour(11) == "relationship-stories"
              and channel_for_schedule_hour(12) == "relationship-stories"
              and channel_for_schedule_hour(13) == "relationship-stories"
              and channel_for_schedule_hour(3) == "loss-leader")
    except Exception as e:
        check(f"chain/motion/QC checks ({e})", False)
    # 6. QC gate simulation: a good video must PASS; a frozen silent
    #    video and a jammed-captions video must FAIL. Synthesizes
    #    tiny videos with ffmpeg (available on the runner).
    try:
        import subprocess as _sp
        import tempfile
        tmp = tempfile.mkdtemp(prefix="qc-sim-")
        # load part3 functions with stubs (no bot run)
        p3 = open(os.path.join(HERE, "src", "bot_part3.py")).read()
        p3 = p3.replace("RESULT = run_bot()", "# RESULT stripped for test")
        ns = {"__name__": "qc_sim", "OUT": tmp}
        ns["log"] = lambda m: print(f"    [qc-sim] {m}")

        def _run(cmd, check=True):
            r = _sp.run(cmd, shell=True, capture_output=True, text=True)
            if check and r.returncode != 0:
                raise RuntimeError(
                    f"CMD FAILED: {cmd}\n{r.stdout}\n{r.stderr}")
            return r
        ns["run"] = _run

        def _ffprobe_dur(path):
            r = _run(f'ffprobe -v error -show_entries format=duration '
                     f'-of default=noprint_wrappers=1:nokey=1 "{path}"',
                     check=False)
            try:
                return float(r.stdout.strip())
            except Exception:
                return 0.0
        ns["ffprobe_duration"] = _ffprobe_dur
        exec(compile(p3, "bot_part3.py", "exec"), ns)
        qc_video = ns["qc_video"]
        build_ass = ns["build_ass"]
        prof = {"width": 1080, "height": 1920, "fps": 30,
                "kind": "shorts", "caption_font": "Anton",
                "caption_size": 84, "caption_primary": "FFFFFF",
                "caption_secondary": "FFD21F", "caption_outline": 7,
                "caption_align": 8, "caption_margin_v": 220}

        def _mk(name):
            return os.path.join(tmp, name)
        # --- good video: moving frames + audible audio + voice lead-in
        good = _mk("good.mp4")
        voice = _mk("voice.wav")
        _sp.run(f'ffmpeg -y -v error -f lavfi -i '
                f'"sine=frequency=440:duration=2.75" -af '
                f'"adelay=250|250,volume=0.5" "{voice}"', shell=True,
                check=True)
        _sp.run(f'ffmpeg -y -v error -f lavfi '
                f'-i testsrc2=size=1080x1920:rate=30:duration=3 '
                f'-f lavfi -i "sine=frequency=440:duration=3" '
                f'-af "volume=0.5,afade=t=out:st=2.5:d=0.5" -shortest '
                f'-c:v libx264 -pix_fmt yuv420p '
                f'-c:a aac "{good}"', shell=True, check=True)
        # ASS via the real build_ass (also proves callouts exist)
        nar = "hello world this is a test of the captions here now"
        script = {"scenes": [{"narration": nar, "emphasis": ["test"]}]}
        words = [{"text": w, "start": i * 0.3, "end": (i + 1) * 0.3}
                 for i, w in enumerate(nar.split())]
        ass = _mk("good.ass")
        build_ass(words, [(0.0, 3.0)], script, prof, ass)
        ass_txt = open(ass).read()
        check("build_ass emits impact callout for emphasis word",
              "Callout" in ass_txt and "TEST" in ass_txt)
        # --- relationship-stories captions: white words + gold
        #     emphasis, burgundy-box callouts (white text on a solid
        #     burgundy box — never plain burgundy text, unreadable
        #     on dark scenes) ---
        rel_prof = dict(prof)
        rel_prof.update({"caption_size": 88,
                         "callout_primary": "FFFFFF",
                         "callout_back": "8A1538",
                         "callout_border_style": 3,
                         "callout_outline": 10})
        ass_rel = _mk("rel.ass")
        build_ass(words, [(0.0, 3.0)], script, rel_prof, ass_rel)
        ass_rel_txt = open(ass_rel).read()
        check("relationship captions: white words + gold emphasis",
              "Style: Cap,Anton,88,&H00FFFFFF,&H001FD2FF"
              in ass_rel_txt)
        check("relationship callout: white text on burgundy box",
              "&H0038158A" in ass_rel_txt
              and "Style: Callout,Anton,130,&H00FFFFFF" in ass_rel_txt
              and ",3,10,0,5," in ass_rel_txt)
        # --- twist freeze: the last shot of a "twist" scene holds its
        #     final frame for 0.7s (retention beat), others don't ---
        tw_script = {"scenes": [
            {"narration": "one two three four five six seven eight",
             "emphasis": [], "transition": "fade", "sfx": "whoosh",
             "overlay": ""},
            {"narration": "nine ten eleven twelve thirteen fourteen",
             "emphasis": [], "transition": "fade", "sfx": "whoosh",
             "overlay": "", "twist": True}]}
        tw_words = [{"text": w, "start": i * 0.3, "end": (i + 1) * 0.3}
                    for i, w in enumerate(
                        "one two three four five six seven eight "
                        "nine ten eleven twelve thirteen fourteen".split())]
        tw_timings = [(0.0, 2.4), (2.4, 4.2)]
        tw_shots = ns["plan_shots"](tw_script, tw_words, tw_timings, prof)
        tw_last = [s for s in tw_shots if s["scene"] == 1]
        check("twist scene's last shot freezes 0.7s (others don't)",
              bool(tw_last) and tw_last[-1].get("freeze_s") == 0.7
              and all(s.get("freeze_s", 0.0) == 0.0
                      for s in tw_shots if s["scene"] == 0))
        thumb = _mk("thumb.jpg")
        _sp.run(f'ffmpeg -y -v error -i "{good}" -frames:v 1 '
                f'"{thumb}"', shell=True, check=True)
        pack = _mk("pack.txt")
        open(pack, "w").write("TITLE: test\n")
        ok, reasons = qc_video(good, 3.0, thumb, pack, prof,
                               ass_path=ass, voice_wav=voice)
        check("QC gate PASSES a good video", ok, f"({reasons})")
        # --- bad video 1: frozen + silent ---
        bad1 = _mk("frozen.mp4")
        _sp.run(f'ffmpeg -y -v error -f lavfi '
                f'-i color=c=blue:size=1080x1920:rate=30:duration=3 '
                f'-c:v libx264 -pix_fmt yuv420p "{bad1}"', shell=True,
                check=True)
        ok1, reasons1 = qc_video(bad1, 3.0, thumb, pack, prof,
                                 ass_path=None, voice_wav=None)
        check("QC gate FAILS a frozen silent video", not ok1,
              f"({reasons1})")
        # --- bad video 2: jammed captions ---
        ass2 = _mk("jammed.ass")
        open(ass2, "w").write(
            "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\n"
            "PlayResY: 1920\nScaledBorderAndShadow: yes\n\n"
            "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, "
            "PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
            "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, "
            "Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
            "MarginL, MarginR, MarginV, Encoding\n"
            "Style: Cap,Anton,84,&H00FFFFFF,&H001FFFD2,&H00000000,"
            "&H00000000,1,0,0,0,100,100,0,0,1,7,0,8,20,20,220,1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, "
            "MarginR, MarginV, Effect, Text\n"
            "Dialogue: 0,0:00:00.25,0:00:02.95,Cap,,0,0,0,,"
            "{\\k30}supercalifragilisticexpialidociousjammedwordshere \n")
        ok2, reasons2 = qc_video(good, 3.0, thumb, pack, prof,
                                 ass_path=ass2, voice_wav=voice)
        check("QC gate FAILS jammed captions", not ok2,
              f"({reasons2})")
        # --- bad video 3: placeholder-only (the 2026-12-08 Loss
        #     Leader run PASSED with all 7 scenes on placeholders) ---
        ok3, reasons3 = qc_video(good, 3.0, thumb, pack, prof,
                                 ass_path=ass, voice_wav=voice,
                                 placeholder_scenes=[0, 1, 2],
                                 requested_dur=3)
        check("QC gate FAILS a placeholder-only video", not ok3,
              f"({reasons3})")
        # --- bad video 4: 7.7s stub for a 50s request (the 2026-12-08
        #     relationship run PASSED at 7.7s because the gate only
        #     compared the video to its own broken voice length) ---
        short7 = _mk("short7.mp4")
        _sp.run(f'ffmpeg -y -v error -f lavfi '
                f'-i testsrc2=size=1080x1920:rate=30:duration=7.7 '
                f'-f lavfi -i "sine=frequency=440:duration=7.7" '
                f'-af "volume=0.5,afade=t=out:st=7.2:d=0.5" -shortest '
                f'-c:v libx264 -pix_fmt yuv420p '
                f'-c:a aac "{short7}"', shell=True, check=True)
        ok4, reasons4 = qc_video(short7, 7.9, thumb, pack, prof,
                                 ass_path=None, voice_wav=None,
                                 placeholder_scenes=[],
                                 requested_dur=50)
        check("QC gate FAILS a 7.7s video for a 50s request",
              not ok4, f"({reasons4})")
        # --- bad video 5: caption overflow (an over-wide Cap line
        #     at Anton 84 — the old 8-word grouping produced these) ---
        ass3 = _mk("overflow.ass")
        open(ass3, "w").write(
            "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\n"
            "PlayResY: 1920\nScaledBorderAndShadow: yes\n\n"
            "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, "
            "PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
            "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, "
            "Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
            "MarginL, MarginR, MarginV, Encoding\n"
            "Style: Cap,Anton,84,&H00FFFFFF,&H001FFFD2,&H00000000,"
            "&H00000000,1,0,0,0,100,100,0,0,1,7,0,8,20,20,220,1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, "
            "MarginR, MarginV, Effect, Text\n"
            "Dialogue: 0,0:00:00.25,0:00:02.95,Cap,,0,0,0,,"
            "Sears poured $100 million into a website that sold nothing.\n")
        ok5, reasons5 = qc_video(good, 3.0, thumb, pack, prof,
                                 ass_path=ass3, voice_wav=voice)
        check("QC gate FAILS caption overflow", not ok5,
              f"({reasons5})")
        # --- bad video 6: voice tail cut off abruptly (no fade-out;
        #     the debate + tease would be lost mid-word) ---
        abrupt = _mk("abrupt.mp4")
        _sp.run(f'ffmpeg -y -v error -f lavfi '
                f'-i testsrc2=size=1080x1920:rate=30:duration=3 '
                f'-f lavfi -i "sine=frequency=440:duration=3" '
                f'-af volume=3.0 -shortest -c:v libx264 -pix_fmt yuv420p '
                f'-c:a aac "{abrupt}"', shell=True, check=True)
        ok6, reasons6 = qc_video(abrupt, 3.0, thumb, pack, prof,
                                 ass_path=ass, voice_wav=voice)
        check("QC gate FAILS an abrupt (unfaded) voice tail",
              not ok6, f"({reasons6})")
        # --- caption width: the real lines that clipped in the live
        #     runs must now fit (width-based breaking, measured with
        #     the real Anton font) ---
        cap_fn = ns["captions_fit_ass"]
        bad_lines = [
            ("Sears poured $100 million into a website that sold "
             "nothing. Why even try to keep it open?",
             "The $100 million vanished into servers, ads, and "
             "endless troubleshooting without any return."),
            ("My mother-in-law sold my $500,000 house for $50,000 "
             "while I was on my honeymoon.",
             "Marketplace collapsed—reckless gamble or survival "
             "move? Tomorrow, we reveal Walmart's comeback."),
        ]
        for li, (nar_ll, nar_rel) in enumerate(bad_lines):
            for pname, psz, pnar in (("loss-leader", 84, nar_ll),
                                     ("relationship", 88, nar_rel)):
                p2 = dict(prof)
                p2["caption_size"] = psz
                w2 = [{"text": w, "start": i * 0.3, "end": (i + 1) * 0.3}
                      for i, w in enumerate(pnar.split())]
                a2 = _mk(f"fit{li}{pname}.ass")
                ns["build_ass"](w2, [(0.0, 3.0)],
                                {"scenes": [{"narration": pnar,
                                             "emphasis": []}]}, p2, a2)
                fits2, bad2 = cap_fn(a2, p2)
                check(f"caption lines fit ({pname} #{li+1})",
                      fits2, f"({bad2[:1]})" if bad2 else "")
    except Exception as e:
        check(f"QC sim ({type(e).__name__}: {str(e)[:200]})", False)
    # 7. Voice-tail fix: the xfade used to eat one transition overlap
    #    per cut (~4s per Short), truncating the debate + "Tomorrow..."
    #    tease. Each shot is now rendered longer by its outgoing
    #    transition, so the video lands on the planned visible
    #    timeline and the voice survives.
    try:
        import subprocess as _sp7
        import tempfile as _tf7
        tmp7 = _tf7.mkdtemp(prefix="tail-sim-")
        p3b = open(os.path.join(HERE, "src", "bot_part3.py")).read()
        p3b = p3b.replace("RESULT = run_bot()", "# RESULT stripped")
        ns7 = {"__name__": "tail_sim", "OUT": tmp7}
        ns7["log"] = lambda m: print(f"    [tail-sim] {m}")

        def _run7(cmd, check=True):
            r = _sp7.run(cmd, shell=True, capture_output=True, text=True)
            if check and r.returncode != 0:
                raise RuntimeError(
                    f"CMD FAILED: {cmd}\n{r.stdout}\n{r.stderr}")
            return r
        ns7["run"] = _run7

        def _dur7(path):
            r = _run7(f'ffprobe -v error -show_entries format=duration '
                      f'-of default=noprint_wrappers=1:nokey=1 "{path}"',
                      check=False)
            try:
                return float(r.stdout.strip())
            except Exception:
                return 0.0
        ns7["ffprobe_duration"] = _dur7
        exec(compile(p3b, "bot_part3.py", "exec"), ns7)
        render_pil = ns7["render_shot_pil"]
        concat_xf = ns7["concat_xfade"]
        qc7 = ns7["qc_video"]
        xf7 = ns7["XFADE"]
        # 7 distinct textured images (one hue per shot) so frames are
        # distinguishable and non-frozen.
        from PIL import Image as _Im7, ImageDraw as _Dr7
        _hues = [(200, 40, 50), (40, 170, 60), (40, 80, 200),
                 (200, 160, 40), (150, 60, 180), (40, 180, 180),
                 (220, 120, 40)]
        _imgs = []
        for _i, _c in enumerate(_hues):
            _im = _Im7.new("RGB", (1080, 1920))
            _d = _Dr7.Draw(_im)
            for _y in range(1920):
                _t = _y / 1920
                _d.line([(0, _y), (1080, _y)],
                        fill=(int(_c[0] * (1 - _t * 0.5)),
                              int(_c[1] * (1 - _t * 0.5)),
                              int(_c[2] * (1 - _t * 0.5))))
            _by = 300 + (_i * 173) % 1100
            _d.rectangle([80, _by, 1000, _by + 110], fill=(240, 210, 90))
            _d.ellipse([420, 750, 660, 990], fill=(245, 235, 210))
            _p = os.path.join(tmp7, f"scene_{_i}.jpg")
            _im.save(_p, quality=90)
            _imgs.append(_p)
        # 7 shots x 1.0s, all "fade" (0.40s overlap each) -> the OLD
        # code lost 6 x 0.40 = 2.4s of voice; the fix must keep it.
        _durs = [1.0] * 7
        _trans = ["fade"] * 6
        _shots = []
        for _i in range(7):
            _shots.append({"scene": _i, "start": float(_i), "dur": 1.0,
                           "motion": "zin", "transition": "fade",
                           "shake_times": [], "pulse": (_i == 0),
                           "jumpcut": False, "whip_in": False,
                           "freeze_s": 0.0})
        _files, _rdurs = [], []
        for _i, _sh in enumerate(_shots):
            _fp = os.path.join(tmp7, f"shot_{_i:02d}.mp4")
            _out_td = (xf7.get(_shots[_i + 1]["transition"],
                               ("fade", 0.40))[1]
                       if _i + 1 < 7 else 0.0)
            render_pil(_imgs[_i], _sh, _sh["dur"], 1080, 1920, 30, _fp,
                       extra_s=_out_td)
            _files.append(_fp)
            _rdurs.append(_sh["dur"] + _out_td)
        _fixed = os.path.join(tmp7, "fixed.mp4")
        concat_xf(_files, _trans, _rdurs, _fixed)
        _vd = _dur7(_fixed)
        check("voice-tail fix: video duration == visible timeline "
              "(7.0s, not 4.6s truncated)",
              abs(_vd - 7.0) < 0.15, f"(video {_vd:.2f}s)")
        # alignment: a frame in the middle of shot 3's visible window
        # ([3.0, 4.0]s) must show shot 3's image, not a neighbour's.
        def _frame7(mp4, t, out_png):
            _sp7.run(f'ffmpeg -y -v error -ss {t:.3f} -i "{mp4}" '
                     f'-frames:v 1 "{out_png}"', shell=True, check=True)
            return _Im7.open(out_png).convert("L").resize((160, 90))
        import numpy as _np7
        _fr = _frame7(_fixed, 3.5, os.path.join(tmp7, "f35.png"))
        _fa = _np7.asarray(_fr, dtype=float)
        _diffs = []
        for _j in range(7):
            _src = _np7.asarray(
                _Im7.open(_imgs[_j]).convert("L").resize((160, 90)),
                dtype=float)
            _diffs.append(float(_np7.mean(_np7.abs(_fa - _src))))
        _best = min(range(7), key=lambda j: _diffs[j])
        check("shot content aligned to voice (frame at 3.5s is shot 3)",
              _best == 3, f"(closest shot {_best}, diffs "
              f"{[round(d, 1) for d in _diffs]})")
        # QC on the fixed video (muxed with a tone) must PASS with
        # expected = voice duration (7.0s).
        _tone = os.path.join(tmp7, "tone.m4a")
        _sp7.run(f'ffmpeg -y -v error -f lavfi -i '
                 f'"sine=frequency=440:duration=7" -af volume=0.5 '
                 f'-c:a aac "{_tone}"', shell=True, check=True)
        _mux = os.path.join(tmp7, "muxed.mp4")
        _sp7.run(f'ffmpeg -y -v error -i "{_fixed}" -i "{_tone}" '
                 f'-map 0:v -map 1:a -t 7.0 -c:v libx264 -pix_fmt yuv420p '
                 f'-c:a aac "{_mux}"', shell=True, check=True)
        _th7 = os.path.join(tmp7, "thumb.jpg")
        _sp7.run(f'ffmpeg -y -v error -i "{_mux}" -frames:v 1 "{_th7}"',
                 shell=True, check=True)
        _pk7 = os.path.join(tmp7, "pack.txt")
        open(_pk7, "w").write("TITLE: test\n")
        _prof7 = {"width": 1080, "height": 1920, "fps": 30,
                  "kind": "shorts"}
        _ok7, _rs7 = qc7(_mux, 7.0, _th7, _pk7, _prof7)
        check("QC PASSES the fixed video (video == voice duration)",
              _ok7, f"({_rs7})")
        # QC must FAIL a video 2.4s shorter than the voice (the old
        # truncation): same files, old-style concat (visible durs, no
        # tails) -> 4.6s video vs 7.0s expected.
        _old = os.path.join(tmp7, "old.mp4")
        concat_xf(_files, _trans, _durs, _old)
        _od = _dur7(_old)
        _ok8, _rs8 = qc7(_old, 7.0, _th7, _pk7, _prof7)
        check("QC FAILS a truncated video (old xfade behaviour)",
              (not _ok8) and "duration within +/-2s" in _rs8,
              f"(old video {_od:.2f}s vs 7.0s, reasons {_rs8})")
    except Exception as e:
        check(f"voice-tail sim ({type(e).__name__}: {str(e)[:200]})",
              False)
    # 8. HF image wiring: HF first when enabled, Perchance fallback,
    #    HF-off behaviour unchanged (no token -> no HF calls at all).
    try:
        p2 = open(os.path.join(HERE, "src", "bot_part2.py")).read()
        _fetch = p2[p2.index("def fetch_scene_image"):]
        check("HF is tried BEFORE Perchance in fetch_scene_image",
              _fetch.index("hf_image(prompt")
              < _fetch.index("perchance_image(prompt"))
        check("HF request asks for vertical/landscape size",
              '"parameters": {"width": w, "height": h}' in p2)
        _wf = open(os.path.join(
            HERE, ".github", "workflows", "bot.yml")).read()
        check("workflow passes HF_TOKEN (empty when secret missing) "
              "and enables HF",
              "HF_TOKEN: ${{ secrets.HF_TOKEN }}" in _wf
              and 'HF_IMAGE_ENABLED: "1"' in _wf)
        for _b in ("build_single.py", "build_notebook.py"):
            _bt = open(os.path.join(HERE, _b)).read()
            check(f"{_b} reads HF_TOKEN from Colab Secrets",
                  '"HF_TOKEN"' in _bt and "HF_IMAGE_ENABLED" in _bt)
        # functional: exec part2 with a stubbed requests module.
        import types as _ty8
        import tempfile as _tf8
        tmp8 = _tf8.mkdtemp(prefix="hf-sim-")
        os.makedirs(os.path.join(tmp8, "img"), exist_ok=True)
        # fake JPEG: gradient + noise, >15KB so it validates.
        from PIL import Image as _Im8
        _fj = _Im8.effect_noise((512, 896), 64).convert("RGB")
        _fb = bytearray()
        import io as _io8
        _buf = _io8.BytesIO()
        _fj.save(_buf, "JPEG", quality=90)
        _fb = _buf.getvalue()
        assert len(_fb) > 15000, f"fake JPEG too small: {len(_fb)}"

        class _Resp8:
            def __init__(self, status, content):
                self.status_code = status
                self.headers = {"content-type": "image/jpeg"}
                self.content = content
        _calls8 = []

        def _fake_post(url, headers=None, json=None, timeout=None):
            _calls8.append({"url": url, "json": json,
                            "auth": (headers or {}).get("Authorization",
                                                        "")})
            return _Resp8(200, bytes(_fb))
        _fake_req = _ty8.ModuleType("requests")
        _fake_req.post = _fake_post
        _real_req = sys.modules.get("requests")
        sys.modules["requests"] = _fake_req
        try:
            # --- HF OFF (no token, no flag): no HTTP calls at all ---
            for _k in ("HF_TOKEN", "HF_IMAGE_ENABLED"):
                os.environ.pop(_k, None)
            ns8 = {"__name__": "hf_sim_off", "OUT": tmp8,
                   "log": lambda m: None}
            exec(compile(p2, "bot_part2.py", "exec"), ns8)
            check("HF off: hf_image returns False, makes no HTTP call",
                  ns8["hf_image"]("test prompt",
                                  os.path.join(tmp8, "off.jpg"),
                                  vertical=True) is False
                  and not _calls8 and ns8["HF_ENABLED"] is False)
            # --- HF ON: FLUX first, right size, token sent ---
            os.environ["HF_TOKEN"] = "hf_test_token"
            os.environ["HF_IMAGE_ENABLED"] = "1"
            ns8b = {"__name__": "hf_sim_on", "OUT": tmp8,
                    "log": lambda m: None}
            exec(compile(p2, "bot_part2.py", "exec"), ns8b)
            _out8 = os.path.join(tmp8, "hf.jpg")
            _ok8b = ns8b["hf_image"]("a house with a SOLD sign",
                                     _out8, vertical=True)
            check("HF on: image returned, FLUX called with 512x896 "
                  "and Bearer token",
                  _ok8b and os.path.exists(_out8)
                  and len(_calls8) == 1
                  and "FLUX.1-schnell" in _calls8[0]["url"]
                  and _calls8[0]["json"]["parameters"]
                  == {"width": 512, "height": 896}
                  and _calls8[0]["auth"] == "Bearer hf_test_token")
            # --- HF on, landscape: 896x512; chain tries Gradio first,
            # then HF (the stub has no requests.get, so Gradio fails
            # and HF succeeds — the chain order is what matters) ---
            ns8b["_USED_IMAGE_HASHES"].clear()
            _calls8.clear()
            _prof8 = {"image_style": "3D Pixar style, dramatic lighting"}
            _sc8 = {"image_prompt": "a house with a SOLD sign",
                    "narration": "test narration here"}
            _res8 = ns8b["fetch_scene_image"](
                0, _sc8, _prof8, False, 1920, 1080)
            check("fetch_scene_image tries Gradio first, then HF "
                  "(landscape 896x512)",
                  os.path.exists(_res8) and len(_calls8) >= 2
                  and "gradio_api/queue/join" in _calls8[0]["url"]
                  and "FLUX.1-schnell" in _calls8[1]["url"]
                  and _calls8[1]["json"]["parameters"]
                  == {"width": 896, "height": 512})
        finally:
            if _real_req is not None:
                sys.modules["requests"] = _real_req
            else:
                sys.modules.pop("requests", None)
            for _k in ("HF_TOKEN", "HF_IMAGE_ENABLED"):
                os.environ.pop(_k, None)
    except Exception as e:
        check(f"HF sim ({type(e).__name__}: {str(e)[:200]})", False)
    # 9. Fail-loud + diagnostics (the 2026-12-08 lessons): a Groq
    #    script failure must RAISE (never a stub video); an HF 403
    #    permission error must name the token fix; a placeholder must
    #    not draw the narration (that duplicated the captions).
    try:
        import types as _ty9
        import tempfile as _tf9
        tmp9 = _tf9.mkdtemp(prefix="failloud-sim-")
        os.makedirs(os.path.join(tmp9, "img"), exist_ok=True)
        # --- 9a. Groq fail-loud: stub groq_chat to always fail ---
        p1 = open(os.path.join(HERE, "src", "bot_part1.py")).read()
        p1defs = p1[:p1.index("PROFILE = get_profile(CHANNEL)")]
        check("stub fallback scripts are gone (no _fallback_script)",
              "def _fallback_script(" not in p1
              and "def _fallback_chat_script(" not in p1)
        check("generate_script raises after 3 failed attempts",
              "raise RuntimeError(" in p1defs
              and "aborting run" in p1defs)
        ns9 = {"__name__": "failloud_sim", "OUT": tmp9,
               "log": lambda m: None}
        ns9["GROQ_API_KEY"] = "gsk_test_dummy"
        exec(compile(p1defs, "bot_part1.py", "exec"), ns9)

        def _always_fail(*a, **k):
            raise RuntimeError(
                "Groq 400: Failed to generate JSON. max completion "
                "tokens reached before generating a valid document")
        ns9["groq_chat"] = _always_fail
        _rel9 = ns9["PROFILES"]["relationship-stories"]
        _raised9 = False
        try:
            ns9["generate_script"]("test topic", _rel9, 50)
        except RuntimeError as e:
            _raised9 = "failed 3x" in str(e) and "stub" in str(e).lower()
        check("Groq 3x failure raises (no stub video)", _raised9)
        # --- 9b. HF 403 permission error names the token fix ---
        p2b = open(os.path.join(HERE, "src", "bot_part2.py")).read()
        _logs9 = []

        class _Resp9:
            def __init__(self):
                self.status_code = 403
                self.headers = {"content-type": "application/json"}
                self.text = json.dumps({"error": "This authentication "
                    "method does not have sufficient permissions to "
                    "call Inference Providers on behalf of user X"})
                self.content = self.text.encode()
        _fake_req9 = _ty9.ModuleType("requests")
        _fake_req9.post = lambda *a, **k: _Resp9()
        _real_req9 = sys.modules.get("requests")
        sys.modules["requests"] = _fake_req9
        try:
            os.environ["HF_TOKEN"] = "hf_test_token"
            os.environ["HF_IMAGE_ENABLED"] = "1"
            ns9b = {"__name__": "hf403_sim", "OUT": tmp9,
                    "log": lambda m: _logs9.append(m)}
            exec(compile(p2b, "bot_part2.py", "exec"), ns9b)
            _ok9b = ns9b["hf_image"]("a house", os.path.join(
                tmp9, "hf403.jpg"), vertical=True)
            _joined9 = " ".join(_logs9)
            check("HF 403 permission error names the token fix",
                  _ok9b is False
                  and "Inference Providers" in _joined9
                  and "HF_TOKEN" in _joined9
                  and "Access Tokens" in _joined9)
            # --- 9c. placeholder draws a short label, not narration ---
            _ph9 = os.path.join(tmp9, "ph.jpg")
            ns9b["placeholder_image"](
                _ph9, 1080, 1920,
                text=("My mother-in-law sold my $500,000 house for "
                      "$50,000 while I was on my honeymoon. ") * 2,
                scene_idx=0)
            from PIL import Image as _Im9
            import numpy as _np9
            _arr9 = _np9.asarray(_Im9.open(_ph9).convert("L"),
                                 dtype=float)
            # middle band (y 400-1400): the old card drew up to 6
            # lines of white narration here (~4-6% bright pixels);
            # the new card draws one short gold label (<2%).
            _mid9 = _arr9[400:1400, :]
            _bright9 = float((_mid9 > 200).mean())
            check("placeholder draws a short label, not narration",
                  os.path.exists(_ph9) and _bright9 < 0.02,
                  f"(bright fraction in middle band: {_bright9:.4f})")
        finally:
            if _real_req9 is not None:
                sys.modules["requests"] = _real_req9
            else:
                sys.modules.pop("requests", None)
            for _k in ("HF_TOKEN", "HF_IMAGE_ENABLED"):
                os.environ.pop(_k, None)
    except Exception as e:
        check(f"fail-loud sim ({type(e).__name__}: {str(e)[:200]})",
              False)
    # 10. Gradio Space image path (the 2026-12-08 image fix): the
    # public FLUX.1-schnell Space is the PRIMARY image source (no
    # token, no Colab); it sends HF_TOKEN as a Bearer token when
    # set (authenticated users get more ZeroGPU quota). Local SD
    # is gone (user will not open Colab). Static + stubbed
    # functional tests — no network, no GPU.
    try:
        import types as _ty10
        import tempfile as _tf10
        tmp10 = _tf10.mkdtemp(prefix="gradio-sim-")
        os.makedirs(os.path.join(tmp10, "img"), exist_ok=True)
        p2c = open(os.path.join(HERE, "src", "bot_part2.py")).read()
        check("gradio_space_image exists, local SD is gone",
              "def gradio_space_image(" in p2c
              and "def local_sd_image(" not in p2c
              and "local_sd" not in p2c)
        _fetch10 = p2c[p2c.index("def fetch_scene_image"):]
        check("fetch order is Gradio -> HF -> Perchance",
              _fetch10.index("gradio_space_image(prompt")
              < _fetch10.index("hf_image(prompt")
              < _fetch10.index("perchance_image(prompt"))
        check("gradio sends HF_TOKEN as Bearer when set",
              'headers["Authorization"] = f"Bearer {HF_TOKEN}"' in p2c)
        # functional: stubbed requests — fake SSE stream + download
        from PIL import Image as _Im10
        import io as _io10
        _fj10 = _Im10.effect_noise((512, 896), 64).convert("RGB")
        _buf10 = _io10.BytesIO()
        _fj10.save(_buf10, "JPEG", quality=90)
        _fb10 = _buf10.getvalue()
        assert len(_fb10) > 15000
        _file_url10 = ("https://black-forest-labs-flux-1-schnell.hf.space"
                       "/gradio_api/file=/tmp/gradio/x/image.webp")
        _sse10 = [
            'data: {"msg": "estimation", "rank": 0, "queue_size": 1}',
            '',
            'data: {"msg": "process_starts"}',
            '',
            'data: {"msg": "log", "log": "Waiting for a GPU to become available", "title": "ZeroGPU queue"}',
            '',
            'data: {"msg": "process_completed", "output": {"data": [[{"url": "'
            + _file_url10 + '"}]]}, "success": true}',
            '',
            'data: {"msg": "close_stream"}',
        ]

        class _Resp10:
            def __init__(self, status=200, content=b"", lines=None):
                self.status_code = status
                self.content = content
                self.headers = {"content-type": "image/jpeg"}
                self._lines = lines or []

            def iter_lines(self, decode_unicode=False):
                for ln in self._lines:
                    yield ln if decode_unicode else ln.encode()
        _calls10 = []

        def _fake_post10(url, headers=None, json=None, timeout=None):
            _calls10.append({"m": "POST", "url": url,
                             "auth": (headers or {}).get("Authorization",
                                                        "")})
            return _Resp10(200, b'{"event_id": "test"}')

        def _fake_get10(url, headers=None, params=None, stream=False,
                        timeout=None):
            _calls10.append({"m": "GET", "url": url,
                             "auth": (headers or {}).get("Authorization",
                                                        "")})
            if "queue/data" in url:
                return _Resp10(200, lines=_sse10)
            return _Resp10(200, content=bytes(_fb10))
        _fake_req10 = _ty10.ModuleType("requests")
        _fake_req10.post = _fake_post10
        _fake_req10.get = _fake_get10
        _real_req10 = sys.modules.get("requests")
        sys.modules["requests"] = _fake_req10
        try:
            os.environ["HF_TOKEN"] = "hf_test_token"
            ns10 = {"__name__": "gradio_sim", "OUT": tmp10,
                    "log": lambda m: None}
            exec(compile(p2c, "bot_part2.py", "exec"), ns10)
            _out10 = os.path.join(tmp10, "gradio.jpg")
            _ok10 = ns10["gradio_space_image"](
                "a red coffee maker", _out10, vertical=True, seed=42)
            check("gradio_space_image returns a real image (stubbed "
                  "SSE + download, Bearer token sent)",
                  _ok10 and os.path.exists(_out10)
                  and os.path.getsize(_out10) > 15000
                  and _calls10[0]["url"].endswith("/gradio_api/queue/join")
                  and _calls10[0]["auth"] == "Bearer hf_test_token")
            # quota path: process_completed with an error -> False
            _sse10q = [
                'data: {"msg": "process_completed", "output": {"error": "You have exceeded your ZeroGPU quota (120s requested vs. 0s left)."}, "success": false}',
            ]

            def _fake_get10q(url, headers=None, params=None, stream=False,
                             timeout=None):
                if "queue/data" in url:
                    return _Resp10(200, lines=_sse10q)
                return _Resp10(200, content=b"")
            _fake_req10.get = _fake_get10q
            _ok10q = ns10["gradio_space_image"](
                "a red coffee maker", os.path.join(tmp10, "q.jpg"),
                vertical=True, seed=43)
            check("gradio quota error returns False (no crash)",
                  _ok10q is False)
            # chain: with gradio stubbed to succeed, fetch uses it
            _fake_req10.get = _fake_get10
            _logs10 = []
            ns10["log"] = lambda m: _logs10.append(m)
            _prof10 = {"image_style": "3D Pixar style, dramatic lighting"}
            _sc10 = {"image_prompt": "a red coffee maker",
                     "narration": "test narration"}
            _res10 = ns10["fetch_scene_image"](
                0, _sc10, _prof10, True, 1080, 1920)
            check("fetch_scene_image uses Gradio first (stubbed)",
                  os.path.exists(_res10)
                  and any("gradio-flux" in m for m in _logs10))
        finally:
            if _real_req10 is not None:
                sys.modules["requests"] = _real_req10
            else:
                sys.modules.pop("requests", None)
            os.environ.pop("HF_TOKEN", None)
    except Exception as e:
        check(f"gradio sim ({type(e).__name__}: {str(e)[:200]})", False)
    # 11. Gradio content-filter retry (Fix 6, 2026-12-08): live run
    # 48033802794 proved Gradio works 6/7 scenes, but Scene 5 died
    # on "This request was blocked by our content filter" and the
    # bot fell through to dead HF + dead Perchance -> placeholder.
    # gradio_space_image() must now retry with a sanitized prompt,
    # then a generic safe prompt, before giving up. Perchance must
    # fast-fail (1 attempt, 20s key wait, 120s timeout). Static +
    # stubbed functional tests — no network, no GPU.
    try:
        import types as _ty11
        import tempfile as _tf11
        tmp11 = _tf11.mkdtemp(prefix="gradio-fix6-")
        os.makedirs(os.path.join(tmp11, "img"), exist_ok=True)
        p2c11 = open(os.path.join(HERE, "src", "bot_part2.py")).read()
        check("content-filter retry helpers exist",
              "def _sanitize_prompt(" in p2c11
              and "def _is_content_filter_error(" in p2c11
              and "def _gradio_generate_once(" in p2c11
              and "_GRADIO_GENERIC_PROMPT" in p2c11)
        check("perchance fast-fails (1 attempt, 20s key wait, 120s "
              "timeout)",
              "PERCHANCE_ATTEMPTS = 1" in p2c11
              and "PERCHANCE_KEY_WAIT_S = 20" in p2c11
              and "def perchance_image(prompt, shape, out_path, "
              "timeout=120):" in p2c11)
        from PIL import Image as _Im11
        import io as _io11

        def _fake_img11(seed):
            _im = _Im11.effect_noise((512, 896), seed).convert("RGB")
            _b = _io11.BytesIO()
            _im.save(_b, "JPEG", quality=90)
            return _b.getvalue()
        _file_url11 = ("https://black-forest-labs-flux-1-schnell"
                       ".hf.space/gradio_api/file=/tmp/gradio/x/img.webp")
        _sse_ok11 = [
            'data: {"msg": "process_completed", "output": {"data": '
            '[[{"url": "' + _file_url11 + '"}]]}, "success": true}',
        ]
        _sse_filter11 = [
            'data: {"msg": "process_completed", "output": {"error": '
            '"This request was blocked by our content filter."}, '
            '"success": false}',
        ]
        _sse_quota11 = [
            'data: {"msg": "process_completed", "output": {"error": '
            '"You have exceeded your ZeroGPU quota."}, '
            '"success": false}',
        ]

        class _Resp11:
            def __init__(self, status=200, content=b"", lines=None):
                self.status_code = status
                self.content = content
                self.headers = {"content-type": "image/jpeg"}
                self._lines = lines or []

            def iter_lines(self, decode_unicode=False):
                for ln in self._lines:
                    yield ln if decode_unicode else ln.encode()
        # scenario-driven fake: one SSE payload per join call
        _sc11 = {"scenarios": [], "posts": [], "n": 0, "img": b""}

        def _fake_post11(url, headers=None, json=None, timeout=None):
            _sc11["posts"].append((json or {}).get("data", [None])[0])
            return _Resp11(200, b'{"event_id": "t"}')

        def _fake_get11(url, headers=None, params=None, stream=False,
                        timeout=None):
            if "queue/data" in url:
                _lines = _sc11["scenarios"][min(
                    _sc11["n"], len(_sc11["scenarios"]) - 1)]
                _sc11["n"] += 1
                return _Resp11(200, lines=_lines)
            return _Resp11(200, content=bytes(_sc11["img"]))
        _fake_req11 = _ty11.ModuleType("requests")
        _fake_req11.post = _fake_post11
        _fake_req11.get = _fake_get11
        _real_req11 = sys.modules.get("requests")
        sys.modules["requests"] = _fake_req11
        try:
            os.environ.pop("HF_TOKEN", None)
            ns11 = {"__name__": "gradio_fix6", "OUT": tmp11,
                    "log": lambda m: None}
            exec(compile(p2c11, "bot_part2.py", "exec"), ns11)
            # sanitizer strips trigger words, leaves clean prompts
            _s11 = ns11["_sanitize_prompt"](
                "a failed platform disaster with blood")
            check("sanitizer strips trigger words",
                  "failed" not in _s11.lower()
                  and "disaster" not in _s11.lower()
                  and "blood" not in _s11.lower()
                  and "empty office" in _s11.lower())
            check("sanitizer leaves a clean prompt unchanged",
                  ns11["_sanitize_prompt"]("a red coffee maker")
                  == "a red coffee maker")
            # filter on 1st join -> sanitized 2nd join succeeds
            _sc11.update({"scenarios": [_sse_filter11, _sse_ok11],
                          "posts": [], "n": 0,
                          "img": _fake_img11(64)})
            _out11 = os.path.join(tmp11, "retry.jpg")
            _ok11 = ns11["gradio_space_image"](
                "a failed platform disaster", _out11,
                vertical=True, seed=42)
            check("filter block -> sanitized retry succeeds (2 joins, "
                  "2nd prompt sanitized)",
                  _ok11 and len(_sc11["posts"]) == 2
                  and "failed" not in _sc11["posts"][1].lower()
                  and "disaster" not in _sc11["posts"][1].lower()
                  and os.path.getsize(_out11) > 15000)
            # filter on all 3 joins -> generic tried, then False
            _sc11.update({"scenarios": [_sse_filter11, _sse_filter11,
                                         _sse_filter11],
                          "posts": [], "n": 0,
                          "img": _fake_img11(65)})
            _ok11b = ns11["gradio_space_image"](
                "blood and disaster",
                os.path.join(tmp11, "retry3.jpg"),
                vertical=True, seed=42)
            check("filter x3 -> generic safe prompt tried, then False",
                  _ok11b is False and len(_sc11["posts"]) == 3
                  and "3D animated movie style illustration"
                  in _sc11["posts"][2])
            # quota error -> NO retry (1 join only)
            _sc11.update({"scenarios": [_sse_quota11],
                          "posts": [], "n": 0,
                          "img": _fake_img11(66)})
            _ok11c = ns11["gradio_space_image"](
                "a red coffee maker",
                os.path.join(tmp11, "quota.jpg"),
                vertical=True, seed=42)
            check("quota error does NOT trigger a retry",
                  _ok11c is False and len(_sc11["posts"]) == 1)
        finally:
            if _real_req11 is not None:
                sys.modules["requests"] = _real_req11
            else:
                sys.modules.pop("requests", None)
    except Exception as e:
        check(f"gradio filter-retry sim "
              f"({type(e).__name__}: {str(e)[:200]})", False)
    # 12. POV raw-footage style (It Happened To Me, 2026-12-08):
    # the profile must be photorealistic POV (not 3D Pixar), the
    # script carries narrator / two-part hook / quote / Part 1 /
    # evidence chat / per-scene phone flag, the voice follows the
    # narrator, and the render draws the hook + quote + phone
    # overlay. Static + stubbed functional tests — no network.
    try:
        import tempfile as _tf12
        p1c12 = open(os.path.join(HERE, "src", "bot_part1.py")).read()
        p3c12 = open(os.path.join(HERE, "src", "bot_part3.py")).read()
        check("relationship profile is POV raw-footage (photorealistic, "
              "not 3D Pixar)",
              '"pov_style": True' in p1c12
              and "photorealistic first-person POV raw footage" in p1c12
              and '"3D Pixar-style illustration, dramatic lighting, "\n                    "deep burgundy and warm gold color palette, "' not in p1c12)
        _rel_neg12 = re.search(
            r'"relationship-stories": \{.*?image_negative": \(([^)]*)\)',
            p1c12, re.S)
        check("POV image negative bans illustration/cartoon, allows "
              "photorealistic",
              _rel_neg12 is not None
              and "illustration, cartoon" in _rel_neg12.group(1)
              and "photorealistic" not in _rel_neg12.group(1))
        check("narrator voices: af_bella female default, am_adam male, "
              "Edge male ChristopherNeural",
              'kokoro_voice": "af_bella"' in p1c12
              and 'kokoro_voice_male": "am_adam"' in p1c12
              and 'voice_male": "en-US-ChristopherNeural"' in p1c12)
        check("REL_JSON_SPEC has narrator / hook_top / hook_bottom / "
              "quote / part / chat_messages / phone / phone_mode / caller",
              all(k in p1c12 for k in
                  ['"narrator": "male or female',
                   '"hook_top": "hook setup line',
                   '"hook_bottom": "hook twist line',
                   '"quote": "one chilling first-person quote',
                   '"part": "Part 1"',
                   '"chat_messages": [',
                   '"phone_mode": "chat"',
                   '"caller": ""']))
        check("generate_script uses REL spec + normalizes POV fields "
              "for pov profiles",
              "spec = REL_JSON_SPEC if pov else SCRIPT_JSON_SPEC" in p1c12
              and 'script["narrator"] = ("male" if nar == "male"' in p1c12
              and 'script["hook_top"] = ht.upper()[:120]' in p1c12
              and 'sc["phone_mode"] = ("call" if str(' in p1c12)
        check("voice follows the narrator (Edge + Kokoro)",
              "def _edge_voice(prof, script):" in p1c12
              and 'if (script or {}).get("narrator") == "male" and prof.get(\n            "kokoro_voice_male"):' in p1c12
              and "_edge_voice(prof, script)" in p1c12)
        check("phone overlay renderer + POV attach in run_bot",
              "def _render_phone_image(" in p3c12
              and "def _pov_phone_images(" in p3c12
              and 'sh["phone_img"] = phone_imgs[mode]' in p3c12
              and "phone_scenes.pop(nsc - 1, None)" in p3c12)
        check("Hook + Quote ASS styles/events in build_ass, measured "
              "by captions_fit_ass",
              "Style: Hook,Anton,56" in p3c12
              and "Style: Quote,DejaVu Serif,44" in p3c12
              and '"Hook", "Quote"' in p3c12
              and 'part +\n                        " • Raw Footage")' in p3c12)
        # --- functional: phone renders + hook/quote ASS, no network ---
        tmp12 = _tf12.mkdtemp(prefix="pov12-")
        os.makedirs(os.path.join(tmp12, "img"), exist_ok=True)
        cut12 = p3c12.find("RESULT = run_bot()")
        ns12 = {"__name__": "pov12", "OUT": tmp12, "log": lambda m: None}
        exec(compile(p3c12[:cut12], "bot_part3.py", "exec"), ns12)
        _ph12 = ns12["_render_phone_image"](
            [{"sender": "MOM", "text": "DO NOT OPEN THE DOOR"},
             {"sender": "ME", "text": "I gave them everything."}],
            mode="chat")
        check("phone chat overlay renders (430x780 RGBA)",
              _ph12.size == (430, 780) and _ph12.mode == "RGBA")
        _pc12 = ns12["_render_phone_image"](
            [], mode="call", caller="MOM")
        check("phone incoming-call overlay renders (430x780 RGBA)",
              _pc12.size == (430, 780) and _pc12.mode == "RGBA")
        _prof12 = {"width": 1080, "height": 1920, "caption_font": "Anton",
                   "caption_size": 88, "caption_primary": "FFFFFF",
                   "caption_secondary": "FFD21F", "caption_outline": 8,
                   "caption_align": 8, "caption_margin_v": 320,
                   "callout_primary": "FFFFFF", "callout_back": "8A1538",
                   "callout_border_style": 3, "callout_outline": 10,
                   "pov_style": True}
        _sc12 = {"hook_top": "MY STEPMOM CHECKED INTO A LUXURY HOTEL",
                 "hook_bottom": "SO I CHECKED INTO THE ROOM ACROSS "
                                "THE HALLWAY",
                 "quote": "She told my dad her flight was delayed "
                          "until morning. I took the flight before hers.",
                 "part": "Part 1",
                 "scenes": [{"narration": "My stepmom checked into a "
                                          "luxury hotel",
                             "emphasis": ["luxury"], "image_prompt": "x",
                             "transition": "fade", "sfx": "none",
                             "overlay": ""},
                            {"narration": "So I checked into the room "
                                          "across the hallway",
                             "emphasis": [], "image_prompt": "y",
                             "transition": "fade", "sfx": "none",
                             "overlay": ""}]}
        _w12, _t12 = [], 0.0
        for _s in _sc12["scenes"]:
            for _w in _s["narration"].split():
                _w12.append({"text": _w, "start": _t12,
                             "end": _t12 + 0.3})
                _t12 += 0.3
        _ass12 = os.path.join(tmp12, "caps.ass")
        ns12["build_ass"](_w12, [(0.0, 2.1), (2.1, 4.2)], _sc12,
                          _prof12, _ass12)
        _txt12 = open(_ass12).read()
        # the hook/quote are width-broken across \N lines in the ASS,
        # so join lines before checking the full strings
        _flat12 = _txt12.replace("\\N", " ")
        check("Hook + Quote events in the ASS (hook text, quote, "
              "Part 1 pill)",
              "Style: Hook" in _txt12 and "Style: Quote" in _txt12
              and "MY STEPMOM CHECKED INTO A LUXURY HOTEL" in _flat12
              and "SO I CHECKED INTO THE ROOM ACROSS THE HALLWAY" in _flat12
              and "She told my dad her flight was delayed" in _flat12
              and "Part 1" in _txt12 and "Raw Footage" in _txt12)
        _fits12, _bad12 = ns12["captions_fit_ass"](_ass12, _prof12)
        check("Hook + Quote lines fit the frame (captions_fit_ass)",
              _fits12, f"bad={_bad12}")
    except Exception as e:
        check(f"POV raw-footage sim "
              f"({type(e).__name__}: {str(e)[:200]})", False)
    # 13. LONG-FORM mode (2026-12-08): same 3 channels, 1 long-form
    #     per channel per day, 10-min first-test cap, hook formula in
    #     every long-form script, blended own-logo watermark, separate
    #     used-topic buckets (channel:long vs channel).
    try:
        check("long-form hour map: 15 LL + 17 Chat + 19 Relationship",
              channel_for_long_form_hour(15) == "loss-leader"
              and channel_for_long_form_hour(17) == "chat-stories"
              and channel_for_long_form_hour(19) == "relationship-stories"
              and channel_for_long_form_hour(10) is None
              and channel_for_long_form_hour(5) is None)
        check("long-form durations all 600s, cap 600s",
              LONG_FORM_DURATIONS == {"loss-leader": 600,
                                      "chat-stories": 600,
                                      "relationship-stories": 600}
              and LONG_FORM_MAX_S == 600)
        p1 = open(os.path.join(HERE, "src", "bot_part1.py")).read()
        check("long-form mode detection + cap in part1",
              "LONG_FORM_MAX_S = 600" in p1
              and 'os.environ.get("LONG_FORM", "") == "1"' in p1
              and "(DURATION_S >= 180)" in p1
              and 'PROFILE["_long_form"] = True' in p1
              and 'TOPIC_KEY = CHANNEL + (":long" if LONG_FORM else "")' in p1)
        check("hook formula locked into part1 (direct/strong/strange, no intro)",
              "HOOK_FORMULA" in p1
              and "no introduction, no title card" in p1
              and "VERY STRANGE/WEIRD" in p1
              and "HOOK_FORMULA} {structure}" in p1
              and "{HOOK_FORMULA} First message" in p1)
        check("long-form profile keys: LL 20 scenes, Rel 20 scenes + captions, Chat 160 msgs",
              '"longform_n_scenes": 20' in p1
              and '"longform_captions": True' in p1
              and '"longform_max_msgs": 160' in p1
              and '"longform_publish_et": "19:00"' in p1
              and '"longform_publish_et": "21:00"' in p1
              and '"longform_publish_et": "20:00"' in p1
              and "longform_structure" in p1)
        check("long-form voice: Kokoro per-scene first, gTTS chunked",
              "def _synth_kokoro_per_scene(" in p1
              and 'if prof.get("_long_form"):' in p1
              and "_synth_kokoro_per_scene(script, prof, out_mp3)" in p1
              and "len(cur) + len(sent) + 1 > 4000" in p1)
        check("long-form topic buckets: pick_topic_auto(topic_key) + research long_form flag",
              "def pick_topic_auto(channel, topic_key=None):" in p1
              and "def research_topic(channel, used_topics, n=10, long_form=False):" in p1
              and "_record_used_topic(used, key, pick)" in p1)
        p3 = open(os.path.join(HERE, "src", "bot_part3.py")).read()
        check("blended own-logo watermark helper (small, 0.20, bottom-right, no centre)",
              "def _blended_watermark_filter(" in p3
              and "def _watermark_text(" in p3
              and "fontcolor=white@0.20" in p3
              and "x=w-text_w-20" in p3
              and "x=(w-text_w)/2:y=(h-text_h)/2" not in p3)
        check("long-form captions: Relationship keeps captions, Loss Leader overlays only",
              'prof.get("longform_captions")' in p3
              and "longform_captions" in p3)
        check("chat long-form holds are longer (0.90s) than Shorts (0.30s)",
              'chunk = 0.90 if prof.get("_long_form") else 0.30' in p3)
        yml13 = open(os.path.join(HERE, ".github", "workflows",
                                  "bot.yml")).read()
        check("workflow has a separate long-form cron + long_form input",
              '"0 15,17,19 * * *"' in yml13
              and "long_form" in yml13
              and 'LONG_FORM: ${{ inputs.long_form' in yml13)
        # functional: plan_shots splits a 50s long-form scene into
        # ~10s chunks (was: exactly 2 chunks at the midpoint, so a
        # 50s scene held one visual for 25s).
        import tempfile as _tf13
        tmp13 = _tf13.mkdtemp(prefix="lf-sim-")
        p3b = p3.replace("RESULT = run_bot()", "# RESULT stripped")
        ns13 = {"__name__": "lf_sim", "OUT": tmp13}
        ns13["log"] = lambda m: None

        def _run13(cmd, check=True):
            r = subprocess.run(cmd, shell=True, capture_output=True,
                               text=True)
            if check and r.returncode != 0:
                raise RuntimeError(
                    f"CMD FAILED: {cmd}\n{r.stdout}\n{r.stderr}")
            return r
        ns13["run"] = _run13
        exec(compile(p3b, "bot_part3.py", "exec"), ns13)
        _lf_prof = {"kind": "longform", "max_shot_s": 12.0,
                    "min_shot_s": 3.0, "pace_s": None}
        _lf_words = [{"text": f"w{i}", "start": i * 0.4,
                      "end": (i + 1) * 0.4} for i in range(125)]
        _lf_script = {"scenes": [{"narration": " ".join(
            f"w{i}" for i in range(125)), "emphasis": [],
            "transition": "fade", "sfx": "none", "overlay": ""}]}
        _lf_timings = [(0.0, 50.0)]
        _lf_shots = ns13["plan_shots"](_lf_script, _lf_words,
                                       _lf_timings, _lf_prof)
        check("long-form plan_shots splits a 50s scene into ~10s chunks (>=4 shots)",
              len(_lf_shots) >= 4
              and all(9.0 <= s["dur"] <= 13.0 for s in _lf_shots),
              f"({len(_lf_shots)} shots, durs "
              f"{[round(s['dur'], 1) for s in _lf_shots]})")
        # functional: blended watermark filter resolves to the
        # channel's own display name, bottom-right, 0.20 opacity;
        # WATERMARK=none disables it.
        ns13["WATERMARK"] = ""
        _wm13 = ns13["_blended_watermark_filter"](
            {"display": "Loss Leader"})
        check("blended watermark = own channel name, bottom-right, 0.20",
              "LOSS LEADER" in _wm13 and "fontsize=26" in _wm13
              and "white@0.20" in _wm13 and "x=w-text_w-20" in _wm13)
        ns13["WATERMARK"] = "none"
        check("WATERMARK=none disables the watermark",
              ns13["_blended_watermark_filter"](
                  {"display": "Loss Leader"}) == "")
        ns13["WATERMARK"] = ""
        _wm13c = ns13["_blended_watermark_filter"](
            {"display": "Group Chat TV"}, bottom_margin=140)
        check("chat watermark sits above the input bar (margin 140)",
              "GROUP CHAT TV" in _wm13c and "y=h-text_h-140" in _wm13c)
    except Exception as e:
        check(f"long-form sim ({type(e).__name__}: {str(e)[:200]})",
              False)
    print(f"SELF-TEST: {'ALL PASS' if not fails else 'FAILED: ' + ', '.join(fails)}")
    return 0 if not fails else 1


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        sys.exit(self_test())
    sys.exit(run_bot())
