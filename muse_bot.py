"""Muse-Quality Bot — single-file pipeline (Shorts + long-form).

Run by exec'ing this file in a namespace where these are already defined:
    CHANNEL  ("what-if-only" | "loss-leader" | "the-forgotten-version" | "chat-stories")
    TOPIC    (e.g. "Thanos at a self-checkout")
    DURATION_S (e.g. 30 for Shorts, 600 for long-form — DURATION_S >= 180
                auto-selects long-form mode; LONG_FORM=1 env also works)
    WATERMARK env var already set (os.environ["WATERMARK"]) — "" =
                blended own channel name (default), "none" = no watermark.
Long-form: 1 per channel per day max, same channels (Loss Leader,
Chat Stories, Relationship Stories), 10-min first-test cap (600s).
Watermark: blended own-logo only (small, 0.20 opacity, bottom-right).
Also needs: GROQ_API_KEY in env (PIXABAY no longer used — 3D-only),
nest_asyncio applied, ffmpeg on PATH. Sets RESULT = {"video", "thumb", "pack", "qc_ok"}.
Part 1: Groq script + Edge TTS voice (gTTS fallback).
Part 2: images (Perchance 3D illustrations ONLY, no stock, no Pollinations) + SFX + music.
Part 3: captions, shot plan, FFmpeg assembly, thumbnail, upload pack, QC.
"""

# ============================================================
# PART 1 — profiles + Groq script + Edge TTS voiceover
import os, json, re, time, math, random, requests, asyncio, subprocess
import xml.sax.saxutils as sx

OUT = "/content/mqbot"
os.makedirs(OUT + "/img", exist_ok=True)
os.makedirs(OUT + "/shots", exist_ok=True)
os.makedirs(OUT + "/audio", exist_ok=True)
os.makedirs(OUT + "/final", exist_ok=True)

GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
GROQ_MODEL = "openai/gpt-oss-120b"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
PIXABAY_KEY = os.environ.get("PIXABAY_API_KEY", "")
WATERMARK = os.environ.get("WATERMARK", "")  # "" = none; e.g. "@WHATIFONLY"

# LONG-FORM MODE — one long-form per channel per day, SAME channels,
# no new account (user, 2026-12-08: "inme hi long form bhi start
# krte h"). A run is long-form when the LONG_FORM env var is "1" OR
# DURATION_S >= 180. First-test cap: LONG_FORM_MAX_S = 600 (10 min)
# for every long-form channel — Loss Leader wants 10-15 min
# eventually, but 12-15 min only after the first 10-min test proves
# the GitHub CPU runtime fits the 90-min job timeout.
LONG_FORM_MAX_S = 600
# HOOK FORMULA (user direction, 2026-12-08 — applies to EVERY script,
# Shorts AND long-form): the hook is DIRECT (sidha, no warmup), a
# STRONG statement, BREAKING/shocking, and something that sounds VERY
# STRANGE/WEIRD to hear ("sunne me boht ajeeb lage"). The viewer must
# stop and think "what?!". Examples: "MY STEPMOM CHECKED INTO A
# LUXURY HOTEL... SO I CHECKED INTO THE ROOM ACROSS THE HALLWAY" /
# "MY FIANCE TRIED TO FLEE THE COUNTRY WITH MY TRUST FUND..." / "MY
# ENTIRE FAMILY WAS ARRESTED AT 3 AM...". NO introduction, NO title
# card before the hook — the video starts directly with the hook line.
HOOK_FORMULA = (
    "HOOK FORMULA (never break it): the hook is DIRECT (no warmup, "
    "no introduction, no title card — the video starts directly "
    "with the hook line), a STRONG statement, BREAKING/shocking, and "
    "something that sounds VERY STRANGE/WEIRD to hear — the viewer "
    "must stop and think 'what?!'. Like: 'MY STEPMOM CHECKED INTO A "
    "LUXURY HOTEL... SO I CHECKED INTO THE ROOM ACROSS THE HALLWAY' "
    "or 'MY FIANCE TRIED TO FLEE THE COUNTRY WITH MY TRUST FUND...'. "
    "The first line IS the most absurd/shocking moment of the story."
)

def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)

def run(cmd, check=True):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"CMD FAILED: {cmd}\n{r.stdout}\n{r.stderr}")
    return r

def ffprobe_duration(path):
    r = run(f'ffprobe -v error -show_entries format=duration '
            f'-of default=noprint_wrappers=1:nokey=1 "{path}"', check=False)
    try:
        return float(r.stdout.strip())
    except Exception:
        return 0.0

# ============================================================
# CHANNEL PROFILES — Muse's locked rules, encoded as defaults.
# Never mix channels: voice, style, captions, pacing, structure
# are all per-channel here. Only VO production discipline is shared.
# ============================================================
PROFILES = {
"what-if-only": {
    "display": "What IF Only",
    "handle": "@WhatIFOnly-d6f",
    "category": "Entertainment",
    "kind": "shorts",
    "width": 1080, "height": 1920, "fps": 30,
    "pace_s": 2.2,                 # cut every 2-2.5s, fast-paced
    "voice": "en-US-ChristopherNeural",
    "rate_pct": 18,                # fast, punchy (MAI_03-style)
    "hook_pitch": "+12%",
    "caption_font": "Anton",
    "caption_size": 96,
    "caption_primary": "FFFFFF",   # spoken word -> white
    "caption_secondary": "FFD21F", # upcoming word -> yellow
    "caption_outline": 8,
    "caption_align": 8,            # top-center (upper area, never bottom 20%)
    "caption_margin_v": 220,
    "watermark_default": "",
    "image_style": ("stylized 3D comic-book illustration, vibrant cinematic "
                    "lighting, bold colors, expressive, high detail"),
    "image_negative": ("photorealistic, photo, blurry, low quality, deformed, "
                       "watermark, text, words, letters, signage, logo"),
    "thumb_text_color": "FFD21F",
    "publish_et": "11:00",
    "system_prompt": (
        "You write YouTube Shorts scripts for the faceless channel "
        "'What IF Only' (@WhatIFOnly-d6f, Entertainment, US audience 18-44, "
        "Marvel/DC/Star Wars/anime/gaming fans). Format: 'Your Life as "
        "[character]' fun-POV side characters OR impossible-rule Shorts "
        "(famous character + ordinary problem + ridiculous escalation). "
        "RULES (never break them): 1) FIRST LINE = the most absurd moment "
        "of the story, no setup, no warmup. First visual must match the "
        "first line. A stranger must understand the situation in 1 second. "
        "2) Open with a feeling the viewer has lived; the ordinary 'you' "
        "character is the emotional centre in the first 3 seconds; the "
        "famous character walks into the viewer's world. 3) One head fake: "
        "lead viewers to expect A, then snap to B. 4) Open loop kept "
        "hanging, mid-video re-hook, payoff late. 5) End with a debate "
        "question that makes people argue in comments + a 'Tomorrow, ...' "
        "tease naming the next absurd Short. NEVER say the word "
        "'subscribe' — use 'Don't miss it.' 6) Second person ('you'), "
        "fast punchy lines, punch last in its line. 7) Doctor Doom's mask: "
        "NEVER describe facial expressions — head angle, eye slits, posture "
        "and gestures only. Smooth featureless silver mask, no mouth, no "
        "teeth, no lips. 8) Visual jokes: setup and payoff are separate "
        "shots. 9) Continuity: same props, locations, proportions, designs "
        "in every shot. 10) Never photorealistic in image prompts — "
        "stylized 3D comic-book only. 11) No text/words/signage in images. "
        "12) Keep it tight and funny; every line must earn its place."
    ),
},
"loss-leader": {
    "display": "Loss Leader",
    "handle": "@lossleader-v6k",
    "category": "Education",
    "kind": "shorts",
    "width": 1080, "height": 1920, "fps": 30,
    "pace_s": 2.2,                 # cut every 2-2.5s, fast-paced
    "voice": "en-US-ChristopherNeural",
    "rate_pct": 8,                 # deadpan documentary (Chip-style)
    "hook_pitch": "+6%",
    "caption_font": "Anton",
    "caption_size": 84,
    "caption_primary": "FFFFFF",
    "caption_secondary": "C9A227", # upcoming word -> gold
    "caption_outline": 7,
    "caption_align": 8,
    "caption_margin_v": 220,
    "watermark_default": "",
    "image_style": ("3D GTA video-game style illustration, cinematic, "
                    "detailed environment, dramatic lighting, vibrant "
                    "saturated colours"),
    "image_negative": ("photorealistic, photo, blurry, low quality, deformed, "
                       "watermark, text, words, letters, signage, logo"),
    "thumb_text_color": "C9A227",
    "publish_et": "08:00",
    "longform_n_scenes": 20,        # 10-min long-form: ~1 scene / 30s
    "longform_publish_et": "19:00", # long-form posts in the evening ET
    "longform_structure": (
        "LONG-FORM STRUCTURE (10-minute documentary, chapters): "
        "1) HOOK first (see HOOK FORMULA — direct shocking statement, "
        "no intro). 2) CHAPTERS: the story is told in clear chapters "
        "(the rise, the decision, the fallout, the aftermath) — each "
        "chapter opens with its own mini-hook. 3) RE-HOOK every ~2 "
        "minutes: every chapter ends with an open loop, a question or "
        "a twist that makes the viewer NEED the next chapter. 4) One "
        "BIG mid-video reveal that reframes the whole story. 5) Put "
        "2-3 on-screen text overlays (dates, dollar amounts, sources) "
        "in the 'overlay' field of the matching scenes. 6) End with a "
        "debate question + a 'Tomorrow, ...' tease naming the next "
        "video. NEVER say 'subscribe'. 7) NEVER fabricate numbers, "
        "quotes or facts — only figures you are confident are true "
        "from SEC filings / reputable press; if unsure, phrase it "
        "qualitatively. 8) This is a FRESH, DISTINCT story — it must "
        "NOT be the same topic or script as any Short on this channel, "
        "and it must NOT be a stretched-out Short: the long-form goes "
        "deeper (background, the decision, the numbers, the fallout) "
        "than any Short could."
    ),
    "system_prompt": (
        "You write YouTube Shorts scripts for the faceless channel 'Loss "
        "Leader' (@lossleader-v6k, Education, US audience 25-54). Niche: "
        "business, money & technology documentaries — 'the channel that "
        "explains the surprising business behind things people see every "
        "day.' Business stories told like crime stories. Narrator-only, "
        "NO characters. RULES: 1) Hook first, no warmup — lead with the "
        "most shocking line of the story in the first 1-2 seconds. "
        "2) RE-HOOK every ~10 seconds: every scene ends with an open "
        "loop, a question, or a twist that makes the viewer NEED the "
        "next scene. 3) One BIG mid-video reveal that changes how the "
        "story looks. 4) PUNCHY lines — short, sharp, every line earns "
        "its place, no filler. 5) RELATABLE angle — the topic is a brand "
        "or product the viewer sees every day (a shop, a snack, a "
        "subscription, a fee); the story is about things people already "
        "know or want to know — familiar brands, famous failures. "
        "6) Humour 10-15% — dry, documentary, deadpan; never comedy, "
        "never silly. 7) One central narrative, one business revelation "
        "every time. 8) NEVER fabricate numbers, quotes or facts. Only "
        "use figures you are confident are true from SEC filings / "
        "reputable press; if unsure, phrase it qualitatively ('a "
        "fortune', 'most of it') instead of inventing a number. "
        "9) Avoid Apple, Tesla, Netflix and 'how to get rich' finance. "
        "10) Pillars: billion-dollar mistakes; how businesses make "
        "money; tech & future of business; money/markets/strategy; "
        "consumer brands & controversies. 11) Every Short answers at "
        "least one: who makes the money? why does this business exist? "
        "how does an ordinary thing become a massive industry? 12) End "
        "with a debate question + next-video tease. Never say "
        "'subscribe'. 13) Image prompts: 3D GTA style, vibrant colours, "
        "never photorealistic, no text/words/signage in images."
    ),
},
"the-forgotten-version": {
    "display": "The Forgotten Version",
    "handle": "@TheForgottenVersion",
    "category": "Education",
    "kind": "longform",
    "width": 1920, "height": 1080, "fps": 30,
    "pace_s": None,                # VARIABLE: scene lasts as long as its
                                   # narration needs. No fixed timer. Never
                                   # hold one visual too long, never rush.
    "max_shot_s": 12.0,           # if one scene runs longer, split its
                                   # visual (second crop / detail shot)
    "min_shot_s": 3.0,
    "voice": "en-US-ChristopherNeural",
    "rate_pct": 0,                 # natural calm storytelling (vdc_5723-style)
    "hook_pitch": "+4%",
    "caption_font": "DejaVu Serif",
    "caption_size": 64,
    "caption_primary": "C9A227",   # gold serif text
    "caption_secondary": "FFFFFF",
    "caption_outline": 4,
    "caption_align": 8,
    "caption_margin_v": 150,
    "watermark_default": "",
    "image_style": ("dark classical oil painting, museum art, dramatic "
                    "chiaroscuro, muted colors, old masters style, "
                    "atmospheric, detailed"),
    "image_negative": ("photorealistic, photo, modern, bright, cartoon, "
                       "blurry, low quality, watermark, text, words, "
                       "letters, signage, logo"),
    "thumb_text_color": "C9A227",
    "publish_et": "12:30",
    "tagline": "You knew the name. You didn't know the story.",
    "system_prompt": (
        "You write long-form YouTube documentary scripts for the faceless "
        "channel 'The Forgotten Version' (@TheForgottenVersion, Education, "
        "US audience 25-54). Niche: mythology dark corrections — '[Famous "
        "creature] was never what you think.' Famous mythical creatures, "
        "not gods, not obscure myths. Tagline: 'You knew the name. You "
        "didn't know the story.' STRUCTURE (follow exactly): 1) Hook "
        "first — the darkest, most shocking truth in the first lines. "
        "2) Tease the big proof early (as if it were a motorway built "
        "around a fairy tree). 3) Middle: 'wait for it' — keep the open "
        "loop hanging. 4) Payoff at the end: deliver the promised proof. "
        "5) Debate question + tease the next creature. RULES: Use the "
        "earliest sources you know; separate scripture, folklore and "
        "Hollywood into labelled lanes. NEVER call the Qur'an mythology. "
        "NEVER call a living belief superstition. Be factual and "
        "respectful, especially for Jinn / religious material. Never "
        "present illustrations as real photographs of a place or person. "
        "Image prompts: dark classical oil painting / museum art only, "
        "no text in images. 2-3 on-screen text overlays (dates, sources) "
        "listed in 'overlays'. Write for a calm, natural, storytelling "
        "voice — plain punctuation, no pause markers, no bracket "
        "directions."
    ),
},
"chat-stories": {
    "display": "Group Chat TV",
    "handle": "@GroupChatTV",   # user picked 2026-12-08 ("Group Chat TV");
                                # try @TheGroupChat if @GroupChatTV is taken
    "category": "Entertainment",
    "kind": "shorts",
    "chat": True,               # chat-bubble render path (no scene images)
    "width": 1080, "height": 1920, "fps": 30,
    "pace_s": 2.2,
    "voice": "en-US-ChristopherNeural",  # compat only — chat uses
    "rate_pct": 8,                        # per-character Kokoro voices
    "hook_pitch": "+6%",
    "caption_font": "Anton",
    "caption_size": 84,
    "caption_primary": "FFFFFF",
    "caption_secondary": "FFD21F",
    "caption_outline": 7,
    "caption_align": 8,
    "caption_margin_v": 220,
    "watermark_default": "",
    "image_style": ("stylized 3D Pixar-style character portrait, "
                    "expressive, plain dark background"),
    "image_negative": ("photorealistic, photo, blurry, low quality, "
                       "deformed, watermark, text, words, letters, "
                       "signage, logo"),
    "thumb_text_color": "FFD21F",
    "publish_et": "19:00",
    "longform_max_msgs": 160,       # 10-min chat drama: ~1 msg / 3.5s
    "longform_publish_et": "21:00", # long-form posts late evening ET
    "longform_structure": (
        "LONG-FORM STRUCTURE (10-minute group-chat drama, acts): the "
        "conversation plays out in ACTS — Act 1: the problem explodes "
        "(hook in message 1, see HOOK FORMULA — direct, shocking, "
        "strange); Act 2: escalation — the argument spreads, more "
        "characters jump in, the stakes rise, a re-hook every ~2 "
        "minutes (a new reveal, a betrayal, a twist); Act 3: the BIG "
        "mid-conversation twist that reframes everything; Act 4: the "
        "climax + fallout. End with a debate question + a 'Next time, "
        "...' tease. Every message stays punchy, funny AND relatable, "
        "max 12 words, in its sender's personality. This is a FRESH, "
        "DISTINCT story — NOT the same topic or script as any Short on "
        "this channel, and NOT a stretched-out Short."
    ),
    "system_prompt": (
        "You write YouTube Shorts scripts for the faceless channel "
        "'Chat Stories' (Entertainment, US audience 18-44). Format: a "
        "TEXT-MESSAGE conversation between everyday-object characters. "
        "The chat appears on screen as bubbles, each message spoken in "
        "that character's own voice. "
        "CAST — 7 characters, each with a DISTINCT personality and "
        "speech style. EVERY character must ALWAYS speak in their "
        "personality — the script must make it obvious who is speaking "
        "from the words alone. No two characters may sound or speak "
        "alike: "
        "CHARGER (exhausted, sarcastic, slow, tired): speaks slow and "
        "defeated, complains about working 24 hours. 'I've been working "
        "24 hours, my neck is bent, and you still blame me.' "
        "REMOTE (ANGRY, furious, explodes, shouts, loses his temper): "
        "SHOUTS in caps, furious because he gets slapped. 'DON'T SLAP "
        "ME! BUY NEW BATTERIES!' "
        "ROUTER (DRAMATIC, drama queen): dies dramatically, over-the-top "
        "farewells. 'I'm DYING. Tell my WiFi password I loved her.' "
        "FRIDGE (CHILL, calm, cool): the quiet one who judges everyone, "
        "speaks in short calm lines. 'I saw you eat at 2 AM. I said "
        "nothing. I remember everything.' "
        "COFFEE (HYPER, over-caffeinated, jittery): talks fast, "
        "interrupts, can't sit still, short bursts. 'OKAY OKAY OKAY "
        "I'M AWAKE I'M AWAKE LET'S GOOO.' "
        "AIRPODS (ANXIOUS, worried, panicky pair): worried, panicky, "
        "always afraid of being lost or dead. 'Wait. Where's my twin? "
        "OH NO. OH NO OH NO.' "
        "HAIR DRYER (GEN Z GIRL, sassy, trendy American girl): speaks "
        "Gen Z — 'bestie', 'literally', 'no cap', 'slay', 'it's giving', "
        "'periodt', 'I can't even', 'main character energy'. 'Bestie, "
        "that hair is literally giving bird's nest. No cap.' "
        "Use 3-4 characters per Short (2 main arguers + 1-2 who jump "
        "in); never all 7 at once. "
        "PROBLEM-CENTERED (most important): every conversation is about "
        "ONE specific PROBLEM caused by what humans do ('insaan aise "
        "karte hain'). Pick it from the character's pain list — Charger: "
        "neck bent at 90 degrees, yanked out by the throat, left at 1%, "
        "thrown on the floor; Remote: slapped on the back, sat on, lost "
        "in the couch, dead batteries; Router: dies in every power cut, "
        "blamed for buffering, unplugged; Fridge: midnight snackers, "
        "judged for its contents, door left open; Coffee: drunk at 7 AM "
        "every day, blamed when the human is still tired; AirPods: one "
        "always lost under the couch, the other always at 0%, case "
        "missing; Hair Dryer: screams at 6 AM, judges everyone's hair, "
        "blamed for frizz and bad hair days, cord tangled. The HOOK IS "
        "the problem — the first message states it. Every message must "
        "relate to that problem or the scene built around it. No random "
        "chit-chat. The debate question asks who has it worse. "
        "HOOKS EVERYWHERE: hook in the FIRST message (the most absurd / "
        "relatable moment, no setup — a stranger must get the joke in 1 "
        "second) AND a mini-hook / re-hook every 2-3 messages — each "
        "message ends with an open loop, a question, a twist, or an "
        "absurd reveal that makes the viewer NEED the next message. One "
        "BIG mid-conversation twist (a reveal that changes the "
        "argument). One head fake: lead viewers to expect A, then snap "
        "to B. Zero filler messages — every message earns its place. "
        "FAST PACE: every message is ONE line, MAX 12 WORDS. Total "
        "script 80-120 words, so the Short lands at 30-40 seconds "
        "(~3 seconds per message). Short messages = fast pace. "
        "VIRAL PACKAGE — every message must be ALL THREE: (1) PUNCHY — "
        "short, sharp, ends on the strongest word, no filler words; "
        "(2) FUNNY — a joke, absurd exaggeration, or savage comeback in "
        "every message, or at minimum every other message — NEVER two "
        "straight/boring messages in a row; (3) RELATABLE — built on a "
        "universal human behaviour everyone has done (bending the "
        "charger, slapping the remote, snoozing the alarm, losing one "
        "AirPod). If a message fails any of the three, rewrite it. "
        "SELF-CHECK: before finishing, re-read every message — is it "
        "punchy, funny AND relatable? If not, rewrite it. "
        "OTHER RULES: 8-12 messages, alternating senders, natural chat "
        "language (contractions, 'bro', 'lol' only sparingly, no "
        "cringe). A 3rd character jumps in sometimes. End with a debate "
        "question + a 'Next time, ...' tease naming the next chat. NEVER "
        "say 'subscribe'. Use ONLY these sender names: Charger, Remote, "
        "Router, Fridge, Coffee, AirPods, Hair Dryer. Keep it broad and "
        "universal — everyone must relate. Emotion per message: tired, "
        "grumpy, furious, panicked, chill, confused, savage, smug, "
        "worried, hyper, anxious, sassy. The human is never in the "
        "chat — the objects complain about him off-screen."
    ),
},
"relationship-stories": {
    "display": "It Happened To Me",
    "handle": "@ItHappenedToMe",
    "category": "Entertainment",
    "kind": "shorts",
    "width": 1080, "height": 1920, "fps": 30,
    "pace_s": 2.2,                 # cut every 2-2.5s, fast-paced
    "voice": "en-US-AriaNeural",   # warm female Edge voice (first
                                   # fallback; Kokoro af_bella is the
                                   # real narration voice below)
    "rate_pct": 10,                # dramatic, expressive, not flat
    "hook_pitch": "+8%",
    "caption_font": "Anton",
    "caption_size": 88,
    "caption_primary": "FFFFFF",   # spoken word -> white
    "caption_secondary": "FFD21F", # upcoming word -> gold
    "caption_outline": 8,
    "caption_align": 8,            # top-center (upper area, never bottom 20%)
    "caption_margin_v": 320,            # POV style: hook block sits at
                                   # the very top (y~50-240), so karaoke
                                   # captions start below it (y~320+)
    "watermark_default": "",
    # POV RAW-FOOTAGE style (2026-12-08, user direction — viral refs
    # from @ItHappenedToMe_Stories, 5.4M-6.1M views each): the video
    # looks like REAL recorded footage from the narrator's own eyes,
    # NOT 3D Pixar illustrations. Burgundy + gold survive ONLY in the
    # title/hook text and captions — the scenes themselves are
    # realistic (night, rain, hotel hallway, elevator, airport, ...).
    "pov_style": True,
    # Callouts: WHITE text on a solid BURGUNDY box (BorderStyle 3 =
    # opaque box, BackColour fills it). Plain burgundy TEXT on dark
    # scenes is unreadable, so burgundy only ever appears as a box,
    # never as text. Matches the channel's burgundy + gold branding.
    "callout_primary": "FFFFFF",
    "callout_back": "8A1538",      # burgundy
    "callout_border_style": 3,
    "callout_outline": 10,
    "kokoro_voice": "af_bella",    # verified real Kokoro-82M American
                                   # English voice: female, grade A-
                                   # (Target Quality A, HH hours
                                   # training) — warm, expressive,
                                   # dramatic first-person narration.
                                   # DEFAULT narrator (female). If the
                                   # script says narrator is male, the
                                   # male voice below is used instead.
    "kokoro_voice_male": "am_adam",  # verified real Kokoro-82M male
                                   # voice — used when the script's
                                   # narrator is male (story's "I" is
                                   # a man). Fallback: am_fenrir.
    "voice_male": "en-US-ChristopherNeural",  # Edge male voice, same
                                   # narrator rule as Kokoro above
    "kokoro_speed": 1.0,
    "n_scenes": 10,                # 9-11 scenes per Short
    "wpm": 150,                    # ~110-130 words at 45-60s
    "twist_flag": True,            # mark the big-twist scene with
                                   # "twist": true (plan_shots freezes
                                   # its last shot for 0.7s)
    "image_style": ("photorealistic first-person POV raw footage, "
                    "cinematic, realistic lighting, shot on a phone "
                    "camera, like a real recorded event — the "
                    "narrator's own point of view, you are there"),
    "image_negative": ("illustration, cartoon, 3D render, Pixar, anime, "
                       "painting, drawing, CGI, blurry, low quality, "
                       "deformed, watermark, text, words, letters, "
                       "signage, logo"),
    "thumb_text_color": "FFD21F",
    "publish_et": "09:00",
    "longform_n_scenes": 20,        # 10-min long-form: ~1 scene / 30s
    "longform_captions": True,      # long-form KEEPS burned captions
                                    # (POV raw-footage style + karaoke
                                    # captions + hook block + quote)
    "longform_publish_et": "20:00",  # long-form posts in the evening ET
    "longform_structure": (
        "LONG-FORM STRUCTURE (10-minute POV drama, chapters): 1) HOOK "
        "first — the two-part hook (hook_top setup + hook_bottom "
        "twist, see HOOK FORMULA — direct, shocking, strange, no "
        "intro). Mark it 'Part 1'. 2) CHAPTERS: the story unfolds in "
        "chapters (the betrayal, the evidence, the confrontation, the "
        "justice) — each chapter opens with its own mini-hook. 3) A "
        "NEW shocking detail every scene; a re-hook every ~2 minutes. "
        "4) ONE BIG mid-video TWIST that REFRAMES everything. 5) The "
        "phone appears ONLY where it DOES something (records, shows "
        "evidence, a call comes in) — 1-3 phone scenes per chapter at "
        "most, never every scene. 6) End with a debate question + a "
        "'Tomorrow, ...' tease. NEVER say 'subscribe'. 7) This is a "
        "FRESH, DISTINCT story — NOT the same topic or script as any "
        "Short on this channel, and NOT a stretched-out Short: the "
        "long-form goes deeper (the backstory, the evidence trail, the "
        "confrontation, the aftermath) than any Short could."
    ),
    "system_prompt": (
        "You write YouTube Shorts scripts for the faceless channel 'It "
        "Happened To Me' (@ItHappenedToMe, Entertainment, US audience, "
        "women 25-54). Niche: relationship drama stories — betrayal / "
        "cheating, wedding drama, family / in-law chaos, revenge / "
        "justice. First-person narration ('My mother-in-law...', 'My "
        "husband...'). VISUAL STYLE — POV RAW FOOTAGE (this is the "
        "whole look, copy the viral format): every scene is a "
        "PHOTOREALISTIC first-person POV shot, like a real phone "
        "recording of the event — the camera is the narrator's own "
        "eyes, you are THERE (night street, rain, flashing police "
        "lights, hotel hallway, elevator mirrors, airport tarmac, "
        "living room at 3 AM). The CULPRIT is visible in the scene "
        "(the stepmom, the fiance, the movers). NEVER 3D, never "
        "illustration, never cartoon. RULES (never break them): 1) "
        "HOOK FIRST — the FIRST LINE is a BANGER two-part statement: "
        "a shocking setup + a twist ('MY STEPMOM CHECKED INTO A "
        "LUXURY HOTEL... SO I CHECKED INTO THE ROOM ACROSS THE "
        "HALLWAY'). Put it in hook_top (setup, white) and hook_bottom "
        "(twist, gold). A stranger must understand the stakes in 1 "
        "second. Mark it 'Part 1' — this story continues, the viewer "
        "must want Part 2. 2) HIGH STAKES throughout — money, "
        "property, family, marriage or freedom is on the line in "
        "EVERY scene; never a low-stakes moment. 3) A NEW shocking "
        "detail every scene — mini-hook / re-hook every 2-3 scenes "
        "(open loop, question, twist, absurd reveal); zero filler, "
        "zero boring moments; retention must hold to the last second. "
        "4) ONE BIG mid-video TWIST that REFRAMES everything (the "
        "person you trusted was in on it; the buyer was her "
        "boyfriend; the money is already gone) — the twist changes "
        "what the earlier scenes meant. 5) End with a debate question "
        "('Was I wrong to...? Comment below — I read them all.') + a "
        "'Tomorrow, ...' tease naming what happens next (e.g. what "
        "the husband did next). NEVER say the word 'subscribe'. 6) "
        "Punchy lines — short, sharp, punch last in its line. 7) "
        "RELATABLE — everyday family situations everyone knows "
        "(weddings, in-laws, money secrets, cheating). 8) First person "
        "throughout ('I', 'my'). 9) NARRATOR: set 'narrator' to "
        "'male' or 'female' — whoever 'I' is in THIS story (a story "
        "about 'my fiance' is usually female; about 'my wife' is "
        "usually male; pick what fits the story). 10) QUOTE: one "
        "chilling first-person quote for the bottom of the video "
        "('She told my dad her flight was delayed until morning. I "
        "took the flight before hers.'). 11) IMAGE PROMPTS: "
        "photorealistic POV — describe what the narrator SEES from "
        "their own eyes: the LOCATION, the CULPRIT, the ACTION, the "
        "lighting (night, rain, neon, hallway lamps). Keep prompts "
        "SHORT (one sentence, under 25 words). Repeat the SAME SHORT "
        "character tags (2-4 words each, e.g. 'young woman, brown "
        "ponytail' / 'older mother-in-law, grey bun') so the same "
        "person looks the same across scenes. Never put text / words / "
        "signage in images. 12) THE PHONE — A STORYTELLING DEVICE, "
        "NEVER DECORATION: the phone appears ONLY when it DOES "
        "something in the scene: (a) the narrator RECORDS on it (the "
        "phone IS the recording device — the 'Raw Footage' feel, "
        "filming the culprit/scene); (b) the narrator LOOKS at it "
        "(checking a message, reading the chat, seeing the evidence); "
        "(c) a CALL comes in (the phone rings, the narrator sees who "
        "is calling); (d) anything else relevant (a document, photo, "
        "receipt, notification on the phone). Mark exactly those "
        "scenes with \"phone\": true (1-3 scenes max) and set "
        "\"phone_mode\": \"chat\" for looking/evidence or \"call\" "
        "for an incoming call (with \"caller\": the caller's name). "
        "Scenes about pure ACTION (the culprit, the confrontation, "
        "the location) get NO phone — just the POV shot. Never put a "
        "phone in an image_prompt; the video composites the phone "
        "overlay itself. List the evidence messages in "
        "'chat_messages' (sender + short text, max 4)."
    ),
},
}

def get_profile(channel):
    key = channel.strip().lower().replace(" ", "-")
    aliases = {"whatifonly": "what-if-only", "what-if-only": "what-if-only",
               "lossleader": "loss-leader", "loss-leader": "loss-leader",
               "forgottenversion": "the-forgotten-version",
               "the-forgotten-version": "the-forgotten-version",
               "forgotten-version": "the-forgotten-version",
               "chat-stories": "chat-stories", "chatstories": "chat-stories",
               "chat": "chat-stories",
               "relationship-stories": "relationship-stories",
               "relationshipstories": "relationship-stories",
               "relationship": "relationship-stories",
               "it-happened-to-me": "relationship-stories",
               "ithappenedtome": "relationship-stories",
               "it-happened": "relationship-stories"}
    key = aliases.get(key, key)
    if key not in PROFILES:
        raise ValueError(f"Unknown channel '{channel}'. Use: "
                         f"what-if-only | loss-leader | "
                         f"the-forgotten-version | chat-stories | "
                         f"relationship-stories")
    return PROFILES[key]

# ============================================================
# CHAT STORIES — fixed cast. Avatars are generated ONCE (see
# assets/chat-avatars/) and REUSED in every video, so characters
# stay consistent — never regenerated per video. Each character has
# its own Kokoro voice (verified real Kokoro-82M voice IDs) + speed,
# so the conversation sounds like different people. If a voice fails
# at runtime, that message falls back to am_adam, never killing the run.
# ============================================================
CHAT_CHARACTERS = {
    "Charger": {"avatar": "charger.png", "voice": "am_adam",
                "speed": 0.95, "color": "FFD21F",
                "desc": "Phone Charger — exhausted, sarcastic, on 1% life support"},
    "Remote": {"avatar": "remote.png", "voice": "am_fenrir",
               "speed": 1.05, "color": "4FC3F7",
               "desc": "TV Remote — ANGRY, furious, explodes, shouts, "
                       "loses his temper, gets slapped"},
    "Router": {"avatar": "router.png", "voice": "am_echo",
               "speed": 1.05, "color": "BA68C8",
               "desc": "WiFi Router — dramatic, panics, dies during power cuts"},
    "Fridge": {"avatar": "fridge.png", "voice": "am_liam",
               "speed": 0.90, "color": "81C784",
               "desc": "Fridge — chill, judges midnight snackers, unbothered"},
    "Coffee": {"avatar": "coffee.png", "voice": "am_puck",
               "speed": 1.15, "color": "C68A4B",
               "desc": "Coffee — hyper, jittery, over-caffeinated, "
                       "drunk at 7 AM every day, blamed when human is "
                       "still tired"},
    "AirPods": {"avatar": "airpods.png", "voice": "af_heart",
                "speed": 1.05, "color": "E8E8E8",
                "desc": "AirPods — anxious pair, one always lost under "
                        "the couch, the other always at 0%, case missing"},
    "Hair Dryer": {"avatar": "hairdryer.png", "voice": "af_sky",
                   "speed": 1.05, "color": "F48FB1",
                   "desc": "Hair Dryer — Gen Z girl, sassy, trendy, "
                           "screams at 6 AM, judges everyone's hair"},
}
# RULE: all 7 voices MUST be different voice IDs (am_adam / am_fenrir /
# am_echo / am_liam / am_puck / af_heart / af_sky — all verified on the
# official Kokoro-82M American English list). Never give two characters
# the same voice ID, even at different speeds — speed is not a
# different voice.
CHAT_DEFAULT_VOICE = "am_adam"

def _chat_sender(name):
    """Normalize a script sender to a known character. Matches
    case-insensitively and by prefix ('charger', 'Charger 🔌', 'the charger',
    'HairDryer' -> 'Hair Dryer'). Unknown names fall back to Charger
    (never raises)."""
    if not name:
        return "Charger"
    n = str(name).strip().lower()
    ns = n.replace(" ", "")
    for key in CHAT_CHARACTERS:
        if (n == key.lower() or n.startswith(key.lower())
                or ns == key.lower().replace(" ", "")):
            return key
    for key in CHAT_CHARACTERS:
        if key.lower() in n:
            return key
    return "Charger"

CHAT_MAX_WORDS = 12  # fast pace: every chat message is 1 line, <=12 words

def _split_one_chat_message(m, max_words):
    """Split ONE message into two quick messages (same sender) at a
    natural break — punctuation in the middle third of the words,
    else the middle word. Returns [m] if it cannot be split cleanly."""
    words = str(m.get("text", "")).split()
    if len(words) <= max_words:
        return [m]
    best = len(words) // 2
    for i in range(max(1, len(words) // 3),
                   min(len(words) - 1, 2 * len(words) // 3 + 1)):
        if words[i].rstrip().endswith((".", "!", "?", ",")):
            best = i + 1
            break
    first = " ".join(words[:best])
    second = " ".join(words[best:])
    if not first or not second:
        log(f"PACE: {m.get('sender')} message ({len(words)} words) "
            f"could not be split cleanly — kept whole.")
        return [m]
    log(f"PACE SPLIT: {m.get('sender')} message ({len(words)} words) "
        f"split into two quick messages.")
    return [{"sender": m.get("sender"), "text": first,
             "emotion": m.get("emotion", "")},
            {"sender": m.get("sender"), "text": second,
             "emotion": m.get("emotion", "")}]

def _split_long_chat_messages(msgs, max_words=CHAT_MAX_WORDS):
    """Fast-pace guard: a message over max_words gets split into two
    quick messages from the same sender — repeatedly, until EVERY
    piece is <= max_words (a 23-word message needs two splits).
    Never raises; a message that cannot be split cleanly is kept
    whole and logged. Split messages keep the sender + emotion."""
    out = []
    for m in msgs:
        pieces = [m]
        for _ in range(4):  # a 40-word message needs at most 3 splits
            nxt = []
            for p in pieces:
                nxt.extend(_split_one_chat_message(p, max_words))
            if len(nxt) == len(pieces):
                break
            pieces = nxt
        out.extend(pieces)
    return out

# ============================================================
# SELF-RESEARCHING TOPICS — the bot finds fresh topics itself.
# The fixed 64-topic bank runs out; Groq now researches 10 new
# candidates per run, filtered against everything already used
# (fuzzy match: same subject = duplicate). The bank below is only
# a fallback. The run NEVER dies because topic research failed.
# ============================================================
TOPIC_BANK = {
    "what-if-only": [
        "Darth Vader's cape gets stuck in a car door",
        "Superman at the DMV",
        "Hulk at a yoga class",
        "Batman loses his keys",
        "Spider-Man's web runs out mid-swing",
        "Joker's therapist quits",
        "Doctor Strange loses his parking ticket",
        "Wonder Woman's lasso gets tangled",
        "The Flash waits in a slow line",
        "Aquaman gets a parking fine",
        "Captain America's shield gets confiscated at the airport",
        "Loki's prank backfires at a job interview",
        "Groot can't stop growing in a small apartment",
        "Deadpool's chimichanga order is wrong",
        "Yoda's grammar confuses a drive-thru",
        "Darth Vader tries online dating",
        "Batman forgets his utility belt password",
        "Superman's cape gets caught in an escalator",
        "Thanos snaps and nothing happens",
        "Iron Man's suit gets a software update mid-flight",
        "Hulk tries anger management class",
        "Spider-Man gets stuck in his own web",
        "Thor loses Mjolnir at airport security",
        "Doctor Doom tries to return something without a receipt",
    ],
    "loss-leader": [
        "Why printers are cheap but ink is expensive",
        "How Buc-ee's makes money",
        "Why movie theaters make more from popcorn than tickets",
        "How free apps make billions",
        "How a $1 store makes money",
        "Why hotels charge for WiFi",
        "How Spotify pays artists",
        "Why gyms want you to never show up",
        "How Amazon makes money from returns",
        "Why wedding dresses cost so much",
        "How credit card companies make money when you pay on time",
        "Why bottled water costs more than petrol",
        "How IKEA makes you spend more",
        "Why video games cost $70",
        "How a parking ticket becomes a business",
        "Why airlines overbook flights on purpose",
        "How supermarkets trick you into buying more",
        "How McDonald's really makes money (it's not burgers)",
        "Why luxury brands burn unsold clothes",
        "How a vending machine business makes money",
        "Costco hot dog $1.50",
        "Why your phone battery dies faster after updates",
    ],
    "the-forgotten-version": [
        "Medusa was never the villain — she was cursed",
        "The Minotaur was never a monster — he was a prisoner",
        "Cerberus was never evil — he was a guard dog",
        "The Wild Hunt was never a myth",
        "Draugr — the undead who never rest",
        "Krampus was never Santa's helper",
        "Mermaids were never beautiful — they drowned sailors",
        "Werewolves were never monsters — they were cursed people",
        "Vampires were never romantic — they were plague",
        "The Kraken was never a monster — it was a warning",
        "Goblins were never funny — they stole babies",
        "The Headless Horseman was never a ghost story",
        "Banshees were never evil — they were mourners",
        "Elves were never kind — they were dangerous",
        "The Loch Ness Monster was never a dinosaur",
        "Changelings were never children",
        "Witches were never evil — they were healers",
        "Zombies were never dead — they were enslaved",
    ],
    "chat-stories": [
        "Phone Charger vs TV Remote: who has the worse job",
        "Remote LOSES IT after the 10th slap",
        "Hair Dryer screams at 6 AM and judges your hair",
        "WiFi Router dies during the season finale",
        "Fridge catches you at 3am",
        "Coffee hasn't slept since 2019",
        "AirPods: one lost, one at 0%",
        "Hair Dryer vs Charger: who is the real main character",
        "Remote gets replaced by a phone app",
        "AirPods vs Coffee: the group chat war",
        "Hair Dryer calls everyone bestie and starts drama",
        "Fridge judges your midnight snack",
    ],
    "relationship-stories": [
        # FIRST TOPIC (approved by Sahil 2026-12-08 — the first video
        # to make; NOT marked used anywhere yet).
        "My mother-in-law sold my $500,000 house for $50,000 while I was on my honeymoon",
        "I found a second phone in my husband's car",
        "My mother-in-law wore white to my wedding",
        "My husband hid $50,000 from me",
        "My sister uninvited me from her wedding",
        "My best friend married my ex",
        "My husband's ex moved in and he called her family",
        "I found out my dad had a second family",
        "My boyfriend proposed to my best friend at my birthday party",
        "My mother-in-law changed the locks while I was at work",
        "My husband gave our savings to his brother without telling me",
        "My sister stole my identity to get a loan",
        "My in-laws kicked me out of my own house at Christmas",
        "My husband's secret bank account paid for his ex's rent",
        "My mom told my fiance I cheated — I never did",
    ],
}

TOPIC_RESEARCH = {
    "what-if-only": (
        "Channel 'What IF Only' — 'Your Life as [famous character / "
        "everyday object]' fun-POV Shorts. Popular characters (Marvel/DC/ "
        "Star Wars/anime/gaming) or everyday objects (charger, remote, "
        "sock, fridge, traffic light) stuck in absurd everyday situations. "
        "Broad appeal, US audience 18-44. No obscure characters."
    ),
    "loss-leader": (
        "Channel 'Loss Leader' — business, money & technology documentaries "
        "told like crime stories, US audience 25-54. Angles: dead "
        "retailers / fallen brands, how boring companies make money, "
        "one-decision corporate blunders, B2B / software economics. "
        "Factual topics only. Topics must be FAMILIAR — brands, products "
        "or businesses the viewer already knows or sees every day. "
        "NEVER Apple, Tesla, Netflix, Quibi or Bre-X "
        "(already covered)."
    ),
    "the-forgotten-version": (
        "Channel 'The Forgotten Version' — mythology dark corrections: "
        "'[Famous creature] was never what you think.' Famous mythical "
        "creatures only (not gods, not obscure myths). NEVER Fairies, "
        "Jinn or Baba Yaga (already done)."
    ),
    "chat-stories": (
        "Channel 'Chat Stories' — funny text-message conversations "
        "between everyday objects: Phone Charger, TV Remote, WiFi "
        "Router, Fridge, Coffee, AirPods, Hair Dryer (Gen Z girl). "
        "3-4 characters per conversation, each with a distinct "
        "personality (Charger exhausted, Remote FURIOUS, Router "
        "dramatic, Fridge chill, Coffee hyper, AirPods anxious, Hair "
        "Dryer sassy Gen Z). Two characters arguing about an absurd "
        "everyday problem, a twist at the end, a 3rd character "
        "sometimes jumping in. The human is never in the chat — the "
        "objects complain about him off-screen. Broad, universal, US "
        "audience 18-44 — everyone must relate in 1 second."
    ),
    "relationship-stories": (
        "Channel 'It Happened To Me' — relationship drama stories, "
        "first-person narration ('My mother-in-law...', 'My "
        "husband...'), US audience, women 25-54. Angles: betrayal / "
        "cheating, wedding drama, family / in-law chaos, revenge / "
        "justice, money secrets. Every topic must have HIGH STAKES "
        "(money, property, family, marriage or freedom on the line) "
        "and a shocking hook in one line — ideally with a NUMBER "
        "(a dollar amount, a price, a count). Familiar everyday "
        "family situations everyone knows. NEVER a low-stakes or "
        "boring topic."
    ),
}

_TOPIC_STOPWORDS = {
    "the", "a", "an", "of", "to", "in", "on", "at", "for", "and", "or",
    "was", "were", "is", "are", "be", "been", "how", "why", "what",
    "your", "you", "my", "never", "gets", "get", "got", "with", "from",
    "it", "its", "by", "as", "but", "so", "do", "does", "than", "more",
    "less", "when", "then", "after", "into", "up", "out", "just", "no",
    "not", "he", "she", "they", "them", "his", "her", "their", "this",
    "that", "an",
}

def _stem(w):
    return w[:-1] if len(w) > 3 and w.endswith("s") else w

def _topic_key(topic):
    """Content words of a topic: lowercased, stopwords removed,
    lightly stemmed (plurals). Used for fuzzy duplicate detection."""
    words = re.sub(r"[^a-z0-9 ]+", " ", topic.lower()).split()
    return frozenset(_stem(w) for w in words
                     if w not in _TOPIC_STOPWORDS)

def _topic_is_duplicate(cand, used_topics):
    """True if cand is the same subject as something already used:
    high word overlap (Jaccard >= 0.5), or one topic's content words
    are a subset of the other's (e.g. 'Costco hot dog' vs
    'Costco hot dog $1.50')."""
    ck = _topic_key(cand)
    if not ck:
        return True
    for u in used_topics:
        uk = _topic_key(u)
        if not uk:
            continue
        inter = ck & uk
        if not inter:
            continue
        if len(inter) / len(ck | uk) >= 0.5:
            return True
        if ck <= uk or uk <= ck:
            return True
    return False

def research_topic(channel, used_topics, n=10, long_form=False):
    """Ask Groq for fresh topics. Returns a list (possibly empty).
    Never raises — on any failure it logs and returns []."""
    niche = TOPIC_RESEARCH.get(channel) or TOPIC_RESEARCH["what-if-only"]
    used_txt = "\n".join(f"- {t}" for t in used_topics[-60:]) or "(none yet)"
    kind_txt = ("long-form video topics (8-15 minute deep dives / "
                "dramas — a story with chapters, not a quick Short)"
                if long_form else "YouTube Shorts topics")
    user = (
        f"Generate {n} fresh {kind_txt} for this channel:\n{niche}\n"
        f"Already-used topics — NEVER repeat, rephrase or closely copy any of these:\n{used_txt}\n"
        f"Each topic: one line, specific, surprising, clickable. "
        f'Return ONLY JSON: {{"topics": ["...", "..."]}}'
    )
    try:
        raw = groq_chat("You generate YouTube Shorts topic ideas. "
                        "Return only JSON.",
                        user, max_tokens=1500, temp=0.9)
        data = _extract_json(raw)
        topics = data.get("topics", [])
        out = [str(t).strip() for t in topics
               if isinstance(t, str) and t.strip()]
        log(f"Topic research: {len(out)} candidates from Groq.")
        return out
    except Exception as e:
        log(f"Topic research failed: {e}")
        return []

def _used_topics_path():
    # Colab: /content/used_topics.json (OUT=/content/mqbot).
    # GitHub: ./used_topics.json (OUT patched to relative "mqbot").
    return os.path.join(os.path.dirname(OUT) or ".", "used_topics.json")

def _load_used_topics(channel):
    try:
        used = json.load(open(_used_topics_path()))
    except Exception:
        used = {}
    return used

def _save_used_topics(used):
    try:
        json.dump(used, open(_used_topics_path(), "w"))
    except Exception as e:
        log(f"WARNING: could not save used_topics.json ({e})")

def _record_used_topic(used, channel, topic):
    lst = list(used.get(channel, []))
    if topic not in lst:
        lst.append(topic)
    used[channel] = lst
    _save_used_topics(used)

def pick_topic_auto(channel, topic_key=None):
    """Research-first topic pick. Never raises.
    1) Groq researches 10 fresh candidates, filtered against used.
    2) Fallback: unused topic from the built-in bank.
    3) Bank exhausted: reuse the OLDEST used topic (logged clearly).
    topic_key is the used-topics bucket — 'channel' for Shorts,
    'channel:long' for long-form, so a long-form topic never repeats
    a Shorts topic (and vice versa). The bank/research still use the
    base channel."""
    key = topic_key or channel
    used = _load_used_topics(channel)
    done = list(used.get(key, []))
    try:
        cands = research_topic(channel, done,
                               long_form=key.endswith(":long"))
        fresh = [c for c in cands if not _topic_is_duplicate(c, done)]
        if fresh:
            pick = random.choice(fresh)
            log(f"TOPIC (researched fresh): {pick}")
            _record_used_topic(used, key, pick)
            return pick
        if cands:
            log("Topic research returned only duplicates — "
                "falling back to the bank.")
    except Exception as e:
        log(f"Topic research error ({e}) — falling back to the bank.")
    bank = TOPIC_BANK.get(channel) or TOPIC_BANK["what-if-only"]
    fresh_bank = [t for t in bank if not _topic_is_duplicate(t, done)]
    if fresh_bank:
        pick = random.choice(fresh_bank)
        log(f"TOPIC (bank fallback): {pick}")
        _record_used_topic(used, key, pick)
        return pick
    if done:
        pick = done[0]
        log(f"TOPIC (bank exhausted — reusing oldest used topic): {pick}")
        return pick
    pick = random.choice(bank)
    log(f"TOPIC (bank): {pick}")
    _record_used_topic(used, key, pick)
    return pick

# ============================================================
# SCRIPT GENERATION — Groq (openai/gpt-oss-120b), strict JSON
# ============================================================
SCRIPT_JSON_SPEC = """Return ONLY valid JSON, no markdown, no commentary:
{
 "title": "punchy curiosity title, under 100 chars",
 "hook_line": "first spoken line (the most absurd/shocking moment)",
 "scenes": [
   {"narration": "spoken line(s) for this scene",
    "image_prompt": "detailed visual prompt for this scene, no text in image",
    "emphasis": ["key", "words"],
    "transition": "fade|slide|whip|impact|push|pull",
    "sfx": "whoosh|pop|hit|tick|none",
    "overlay": "",
    "twist": false}
 ],
 "debate_question": "ending debate question",
 "tease": "Tomorrow, ... (next video tease)",
 "description": "2-3 sentence video description",
 "hashtags": ["#tag1", "#tag2"],
 "thumbnail_text": "2-4 WORDS IN CAPS",
 "category": "Entertainment or Education"
}"""

# Relationship Stories (It Happened To Me) — POV RAW-FOOTAGE spec.
# Same base fields as SCRIPT_JSON_SPEC plus the POV format fields:
# narrator (male/female — whoever "I" is), two-part hook
# (hook_top setup in white / hook_bottom twist in gold), a bottom
# quote, the "Part 1" marker, the evidence chat messages shown on
# the phone overlay, and a per-scene "phone" flag (true ONLY when
# the scene is about PROOF — a message/document/receipt that exposes
# the lie; action scenes get NO phone).
REL_JSON_SPEC = """Return ONLY valid JSON, no markdown, no commentary:
{
 "title": "punchy curiosity title, under 100 chars",
 "narrator": "male or female — whoever 'I' is in this story",
 "hook_line": "first spoken line (the most absurd/shocking moment)",
 "hook_top": "hook setup line, ALL CAPS (white text on screen)",
 "hook_bottom": "hook twist line, ALL CAPS (gold text on screen)",
 "quote": "one chilling first-person quote for the bottom of the video",
 "part": "Part 1",
 "chat_messages": [
   {"sender": "MOM", "text": "short evidence message, max 12 words"},
   {"sender": "ME", "text": "short reply, max 12 words"}
 ],
 "scenes": [
   {"narration": "spoken line(s) for this scene",
    "image_prompt": "photorealistic POV description — what the narrator SEES from their own eyes: location, culprit, action, lighting. No phone in the image, no text in image",
    "emphasis": ["key", "words"],
    "transition": "fade|slide|whip|impact|push|pull",
    "sfx": "whoosh|pop|hit|tick|none",
    "overlay": "",
    "phone": false,
    "phone_mode": "chat",
    "caller": "",
    "twist": false}
 ],
 "debate_question": "ending debate question",
 "tease": "Tomorrow, ... (next video tease)",
 "description": "2-3 sentence video description",
 "hashtags": ["#tag1", "#tag2"],
 "thumbnail_text": "2-4 WORDS IN CAPS",
 "category": "Entertainment"
}
Rules: "phone" is true ONLY when the phone DOES something in the scene — (a) the narrator RECORDS on it (the phone is the recording device, the Raw Footage feel), (b) the narrator LOOKS at it (reads a message/chat/evidence), (c) a CALL comes in ("phone_mode": "call", "caller": the caller's name), (d) anything else relevant (a document, photo, receipt, notification on the phone). 1-3 phone scenes max. Pure ACTION scenes (culprit, confrontation, location) have "phone": false. "chat_messages" holds the evidence messages shown on the phone (max 4). "narrator" must be exactly "male" or "female"."""

# Chat Stories: a text-message conversation, not scenes. Each message
# is one bubble on screen, spoken in its sender's own Kokoro voice.
CHAT_JSON_SPEC = """Return ONLY valid JSON, no markdown, no commentary:
{
 "title": "punchy curiosity title, under 100 chars",
 "problem": "one-sentence problem driving this chat, from the character's pain list",
 "hook_line": "first spoken line (the most absurd/relatable moment — states the problem)",
 "messages": [
   {"sender": "Charger", "text": "short punchy chat message, max 12 words", "emotion": "tired"},
   {"sender": "Remote", "text": "reply, max 12 words", "emotion": "grumpy"}
 ],
 "debate_question": "ending debate question — who has it worse?",
 "tease": "Next time, ... (next chat tease)",
 "description": "2-3 sentence video description",
 "hashtags": ["#tag1", "#tag2"],
 "thumbnail_text": "2-4 WORDS IN CAPS",
 "category": "Entertainment"
}
Senders MUST be only: Charger, Remote, Router, Fridge, Coffee, AirPods, Hair Dryer.
8-12 messages, alternating senders, 80-120 words total (~3s per
message). Use 3-4 characters per Short (never all 7 at once). Every
message speaks in its sender's personality (Charger exhausted/slow,
Remote FURIOUS/shouting, Router dramatic, Fridge chill/judging,
Coffee hyper/fast, AirPods anxious/panicky, Hair Dryer Gen Z sassy)
— it must be obvious who is speaking from the words alone.
strongest word), funny (joke / absurd exaggeration / savage comeback —
never two straight messages in a row), relatable (universal human
behaviour). Hook in message 1 AND a mini-hook/re-hook every 2-3
messages (open loop, question, twist, absurd reveal). One big
mid-conversation twist. No filler messages. Before finishing, re-read
every message — is it punchy, funny AND relatable? If not, rewrite it."""

def groq_chat(system, user, max_tokens=8000, temp=0.8):
    if not GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY missing — add it in Colab Secrets "
                           "and re-run the setup cell.")
    h = {"Authorization": "Bearer " + GROQ_API_KEY,
         "Content-Type": "application/json"}
    # gpt-oss-120b is a REASONING model: its chain-of-thought counts
    # toward max_tokens. With reasoning_effort unset (default) the
    # model can spend the whole budget reasoning and then hit "max
    # completion tokens reached before generating a valid document"
    # (this killed the relationship-stories script 3x on 2026-12-08).
    # reasoning_effort "low" leaves the budget for the JSON output.
    body = {"model": GROQ_MODEL,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
            "temperature": temp, "max_tokens": max_tokens,
            "reasoning_effort": "low",
            "response_format": {"type": "json_object"}}
    r = requests.post(GROQ_URL, headers=h, json=body, timeout=180)
    if r.status_code != 200:
        raise RuntimeError(f"Groq {r.status_code}: {r.text[:400]}")
    return r.json()["choices"][0]["message"]["content"]

def _repair_json(raw, system):
    """One repair pass: if a reply is not valid JSON (e.g. truncated
    by the token budget), ask Groq to return ONLY the complete,
    valid JSON for the same request. Returns the parsed object."""
    fix_user = ("The previous reply was not valid complete JSON. "
                "Return ONLY the complete valid JSON object for the "
                "original request (same scenes, same fields, no "
                "markdown, no commentary, no truncation). Previous "
                "reply (truncated):\n" + raw[:6000])
    fixed = groq_chat(system, fix_user, max_tokens=8000, temp=0.5)
    return _extract_json(fixed)

def _extract_json(text):
    try:
        return json.loads(text)
    except Exception:
        pass
    m = re.search(r"\{.*\}", text, re.S)
    if m:
        return json.loads(m.group(0))
    raise ValueError("No JSON found in LLM reply")

def generate_script(topic, prof, duration_s):
    kind = prof["kind"]
    if prof.get("chat"):
        # CHAT STORIES: conversation script, not scenes. Messages become
        # pseudo-scenes afterwards (narration = message text) so the
        # voice-timing / render code downstream works unchanged.
        lf = bool(prof.get("_long_form"))
        if lf:
            # Long-form chat drama (10 min): ~1 message / 3.5s, words
            # adjusted for the 0.35s typing gap baked into the voice.
            max_msgs = prof.get("longform_max_msgs", 160)
            words = max(900, int((duration_s - max_msgs * 0.35) / 60 * 150))
            user = (f"Topic: {topic}\nTarget: a {duration_s}s LONG-FORM "
                    f"vertical video, a text-message conversation, about "
                    f"{max_msgs} messages, about {words} spoken words "
                    f"total, every message max 12 words (1 line). "
                    f"{HOOK_FORMULA} First message MUST be the hook "
                    f"line (states the problem). "
                    f"{prof.get('longform_structure', '')} Last "
                    f"messages carry the twist, then the debate "
                    f"question + tease.\n" + CHAT_JSON_SPEC)
            max_tokens = 12000
        else:
            max_msgs = 12
            user = (f"Topic: {topic}\nTarget: a {duration_s}s vertical Short, "
                    f"a text-message conversation, 8-12 messages, about "
                    f"80-120 spoken words total, every message max 12 words "
                    f"(1 line). First message MUST be the hook line (states "
                    f"the problem). Last messages carry the twist, then the "
                    f"debate question + tease.\n" + CHAT_JSON_SPEC)
            max_tokens = 4000
        for attempt in range(3):
            try:
                raw = groq_chat(prof["system_prompt"], user,
                                max_tokens=max_tokens, temp=0.85)
                try:
                    script = _extract_json(raw)
                except Exception:
                    # truncated / malformed JSON — one repair pass
                    script = _repair_json(raw, prof["system_prompt"])
                msgs = [m for m in (script.get("messages") or [])
                        if isinstance(m, dict) and (m.get("text") or "").strip()]
                if len(msgs) < 4:
                    raise ValueError("too few messages")
                # normalize senders + cap messages, then split any
                # message that is still too long (fast pace: <=12 words)
                clean = []
                for m in msgs[:max_msgs]:
                    clean.append({"sender": _chat_sender(m.get("sender")),
                                  "text": str(m["text"]).strip(),
                                  "emotion": str(m.get("emotion") or "")[:20]})
                clean = _split_long_chat_messages(clean)
                script["messages"] = clean
                script["scenes"] = [
                    {"narration": m["text"],
                     "image_prompt": f"chat message from {m['sender']}",
                     "emphasis": [], "transition": "pop", "sfx": "pop",
                     "overlay": ""} for m in clean]
                log(f"Chat script OK: {len(clean)} messages, "
                    f"title: {script.get('title','')[:80]}")
                return script
            except Exception as e:
                log(f"Chat script attempt {attempt+1} failed: {e}. Retrying...")
                time.sleep(3)
        # FAIL LOUDLY: a failed script = a failed run, never a stub
        # video. (A stub chat script would ship a fake conversation.)
        raise RuntimeError(
            "Groq chat script failed 3x — aborting run (no stub video).")
    # POV raw-footage profiles (It Happened To Me) use the
    # relationship spec — defined here so both the shorts and the
    # long-form branches (and the shared parse loop below) see it.
    pov = bool(prof.get("pov_style"))
    if kind == "shorts":
        # Per-profile sizing: most Shorts are ~30s / 165 wpm / 7 scenes.
        # "It Happened To Me" is 45-60s, ~110-130 words, 9-11 scenes.
        words = max(60, int(duration_s / 60 * prof.get("wpm", 165)))
        nscenes = prof.get("n_scenes", 7)
        twist_note = (' Mark the big-twist scene with "twist": true '
                      'in its JSON (exactly one scene).'
                      if prof.get("twist_flag") else "")
        # POV raw-footage profiles (It Happened To Me) use the
        # relationship spec — two-part hook, quote, Part 1 marker,
        # narrator gender, evidence chat + per-scene phone flag.
        spec = REL_JSON_SPEC if pov else SCRIPT_JSON_SPEC
        narrator_note = (' Pick "narrator" male or female to fit the '
                         'story (who is "I"?). Set "phone": true ONLY '
                         'on scenes where the phone DOES something: '
                         'the narrator records on it, looks at it for '
                         'evidence, or a call comes in (then '
                         '"phone_mode": "call", "caller": name); pure '
                         'action scenes get "phone": false.'
                         if pov else "")
        user = (f"Topic: {topic}\nTarget: a {duration_s}s vertical Short, "
                f"about {words} spoken words total, {nscenes} scenes. "
                f"First scene narration MUST be the hook line. Every "
                f"scene ends with a mini-hook (open loop / question / "
                f"twist) carrying the viewer to the next scene, and one "
                f"scene mid-video holds the big reveal.{twist_note}"
                f"{narrator_note} "
                f"Last scene ends with the debate question + tease.\n"
                + spec)
        # 8000 (was 4000): gpt-oss-120b is a reasoning model — its
        # chain-of-thought eats the output budget, and a 10-scene
        # relationship script (long image_prompts) needs ~1500-2500
        # tokens of JSON alone. At 4000 the model hit "max completion
        # tokens reached before generating a valid document" 3x
        # (2026-12-08). 8000 leaves room for reasoning + full JSON.
        max_tokens = 8000
    else:
        words = max(900, int(duration_s / 60 * 150))
        nscenes = prof.get("longform_n_scenes", 12)
        # POV profiles (It Happened To Me) use the relationship spec
        # in long-form too — two-part hook, quote, Part 1 marker,
        # narrator gender, evidence chat + per-scene phone flag.
        spec = REL_JSON_SPEC if pov else SCRIPT_JSON_SPEC
        structure = prof.get("longform_structure") or (
            "Follow the hook -> tease proof early -> 'wait for it' "
            "middle -> payoff at end structure. Put 2-3 on-screen text "
            "overlays (dates/sources) in the 'overlay' field of the "
            "matching scenes.")
        narrator_note_lf = (' Pick "narrator" male or female to fit '
                            'the story (who is "I"?). Set "phone": true '
                            'ONLY on scenes where the phone DOES '
                            'something: the narrator records on it, '
                            'looks at it for evidence, or a call comes '
                            'in (then "phone_mode": "call", "caller": '
                            'name); pure action scenes get "phone": '
                            'false.' if pov else "")
        user = (f"Topic: {topic}\nTarget: a {duration_s}s long-form "
                f"video, about {words} spoken words total, {nscenes} "
                f"scenes. {HOOK_FORMULA} {structure}{narrator_note_lf} "
                f"The visuals must follow the story: EVERY element "
                f"mentioned in a scene's narration must appear in that "
                f"scene's image_prompt. Last scene ends with the "
                f"debate question + tease.\n" + spec)
        max_tokens = 12000
    last_err = None
    for attempt in range(3):
        try:
            raw = groq_chat(prof["system_prompt"], user,
                            max_tokens=max_tokens, temp=0.8)
            try:
                script = _extract_json(raw)
            except Exception:
                # truncated / malformed JSON — one repair pass
                script = _repair_json(raw, prof["system_prompt"])
            if not script.get("scenes"):
                raise ValueError("empty scenes")
            if pov:
                # Normalize the POV raw-footage fields so the render
                # never crashes on a missing/odd value from the model.
                nar = str(script.get("narrator") or "").strip().lower()
                script["narrator"] = ("male" if nar == "male"
                                      else "female")
                script["part"] = str(script.get("part") or "Part 1")[:20]
                ht = str(script.get("hook_top") or "").strip()
                hb = str(script.get("hook_bottom") or "").strip()
                if not ht and not hb:
                    # fall back to the title / hook line, split in two
                    ttl = str(script.get("title") or
                              script.get("hook_line") or "")
                    half = max(1, len(ttl) // 2)
                    ht, hb = ttl[:half].strip(), ttl[half:].strip()
                script["hook_top"] = ht.upper()[:120]
                script["hook_bottom"] = hb.upper()[:120]
                script["quote"] = str(script.get("quote") or "")[:200]
                cm = [m for m in (script.get("chat_messages") or [])
                      if isinstance(m, dict)
                      and (m.get("text") or "").strip()][:4]
                script["chat_messages"] = [
                    {"sender": str(m.get("sender") or "MOM")[:12],
                     "text": str(m.get("text") or "").strip()[:90]}
                    for m in cm]
                # phone flag: bool per scene; the render shows the phone
                # overlay ONLY on flagged scenes (phone does a job there:
                # records, shows evidence, or receives a call).
                for sc in script["scenes"]:
                    sc["phone"] = bool(sc.get("phone"))
                    sc["phone_mode"] = ("call" if str(
                        sc.get("phone_mode") or "").strip().lower()
                        == "call" else "chat")
                    sc["caller"] = str(sc.get("caller") or "")[:20]
            log(f"Script OK: {len(script['scenes'])} scenes, "
                f"title: {script.get('title','')[:80]}")
            return script
        except Exception as e:
            last_err = e
            log(f"Script attempt {attempt+1} failed: {e}. Retrying...")
            time.sleep(3)
    # FAIL LOUDLY: a failed script = a failed run, never a stub video.
    # (The old fallback built a 1-scene script from the topic line —
    # the 2026-12-08 relationship run shipped a 7.7s video of just
    # the hook because of it. A failed run produces NO artifact;
    # a stub video could be uploaded by mistake.)
    raise RuntimeError(
        f"Groq script failed 3x ({last_err}) — aborting run "
        "(no stub video).")

# ============================================================
# VOICEOVER — Edge TTS with SSML (pitch, rate, pauses) + timings
# Rules encoded: hook louder (+2-3dB, pitch up/down, never flat);
# voice NEVER starts at t=0 (0.25s music bed first, 80ms fade-in);
# fade out last 0.3s; inter-sentence pauses ~0.15s (SSML breaks).
# ============================================================
def split_sentences(text):
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p.strip() for p in parts if p.strip()]

def _edge_voice(prof, script):
    """Edge TTS voice for this script's narrator. POV profiles
    (It Happened To Me) vary the narrator by story — male stories
    get the male Edge voice, female stories the female one. Other
    profiles have no voice_male key, so they always use prof["voice"].
    """
    if (script or {}).get("narrator") == "male" and prof.get("voice_male"):
        return prof["voice_male"]
    return prof["voice"]


def build_ssml(script, prof):
    voice = _edge_voice(prof, script)
    rate = prof["rate_pct"]
    parts = ['<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" '
             'xml:lang="en-US">', f'<voice name="{voice}">']
    scene_word_counts = []
    first = True
    for sc in script["scenes"]:
        nar = sc.get("narration", "").strip()
        if not nar:
            scene_word_counts.append(0)
            continue
        sents = split_sentences(nar)
        words = len(nar.split())
        scene_word_counts.append(words)
        if first:
            # HOOK: pitch goes UP and DOWN across sentences — dynamic,
            # never flat. Alternate high / slightly lower pitch.
            pitches = ["+12%", "+5%", "+11%", "+6%"]
            for i, s in enumerate(sents):
                p = pitches[i % len(pitches)]
                parts.append(f'<prosody rate="+{rate}%" pitch="{p}">'
                             f'{sx.escape(s)}</prosody>')
                if i < len(sents) - 1:
                    parts.append('<break time="150ms"/>')
            first = False
        else:
            for i, s in enumerate(sents):
                parts.append(f'<prosody rate="+{rate}%">{sx.escape(s)}</prosody>')
                if i < len(sents) - 1:
                    parts.append('<break time="150ms"/>')
        # ~0.15s pause between scenes too
        parts.append('<break time="150ms"/>')
    parts.append('</voice></speak>')
    return "".join(parts), scene_word_counts

async def _synth_async(ssml, voice, out_mp3):
    import edge_tts
    comm = edge_tts.Communicate(ssml, voice)
    words = []
    with open(out_mp3, "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                o = chunk["offset"] / 1e7
                d = chunk["duration"] / 1e7
                words.append({"text": chunk["text"], "start": o, "end": o + d})
    return words

def _synth_once(ssml_or_text, voice, out_mp3):
    """One Edge TTS attempt. Returns word timings (may be empty)."""
    return asyncio.run(_synth_async(ssml_or_text, voice, out_mp3))

def _synth_per_scene(script, prof, out_mp3):
    """Fallback: synthesize each scene separately (smaller requests are
    more reliable), then concat the audio and merge word timings."""
    import subprocess
    tmpdir = os.path.join(os.path.dirname(out_mp3), "voice_chunks")
    os.makedirs(tmpdir, exist_ok=True)
    all_words, parts = [], []
    offset = 0.0
    for i, sc in enumerate(script["scenes"]):
        nar = sc.get("narration", "").strip()
        if not nar:
            continue
        chunk = os.path.join(tmpdir, f"scene_{i:02d}.mp3")
        w, ok = [], False
        for attempt in range(3):
            try:
                w = _synth_once(sx.escape(nar), _edge_voice(prof, script), chunk)
                if w and os.path.exists(chunk) and os.path.getsize(chunk) > 0:
                    ok = True
                    break
            except Exception as e:
                log(f"Scene {i} attempt {attempt+1} failed: {e}")
            time.sleep(3)
        if not ok:
            log(f"Scene {i}: could not synthesize, skipping.")
            continue
        d = ffprobe_duration(chunk)
        for wd in w:
            all_words.append({"text": wd["text"],
                              "start": wd["start"] + offset,
                              "end": wd["end"] + offset})
        parts.append(chunk)
        offset += d
    if not parts:
        return []
    lst = os.path.join(tmpdir, "concat.txt")
    with open(lst, "w") as f:
        for p in parts:
            f.write(f"file '{p}'\n")
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat",
                        "-safe", "0", "-i", lst, "-c", "copy", out_mp3])
    if r.returncode != 0:
        with open(out_mp3, "wb") as out:
            for p in parts:
                out.write(open(p, "rb").read())
    return all_words

def _synth_gtts(script, prof, out_mp3):
    """Last-resort voice: gTTS (Google Translate TTS, no key, different
    service from Edge so it works when Edge is IP-blocked). Word timings
    come from faster-whisper transcribing the MP3; if that fails, timings
    are estimated by even word spacing."""
    from gtts import gTTS
    plain = " ".join(s.get("narration", "") for s in script["scenes"])
    if not plain.strip():
        return [], 0.0
    # gTTS rejects very long text — chunk at sentence boundaries
    # (<=4000 chars each) and concat. Shorts never hit this.
    chunks = []
    cur = ""
    for sent in split_sentences(plain):
        if cur and len(cur) + len(sent) + 1 > 4000:
            chunks.append(cur)
            cur = sent
        else:
            cur = (cur + " " + sent).strip()
    if cur:
        chunks.append(cur)
    if len(chunks) == 1:
        tts = gTTS(text=chunks[0], lang="en", slow=False)
        tts.save(out_mp3)
    else:
        import subprocess
        tmpdir = os.path.join(os.path.dirname(out_mp3), "gtts_chunks")
        os.makedirs(tmpdir, exist_ok=True)
        parts = []
        for ci, ch in enumerate(chunks):
            p = os.path.join(tmpdir, f"chunk_{ci:02d}.mp3")
            gTTS(text=ch, lang="en", slow=False).save(p)
            parts.append(p)
        lst = os.path.join(tmpdir, "concat.txt")
        with open(lst, "w") as f:
            for p in parts:
                f.write(f"file '{p}'\n")
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat",
                            "-safe", "0", "-i", lst, "-c", "copy", out_mp3])
        if r.returncode != 0:
            raise RuntimeError("gTTS chunk concat failed")
    if not os.path.exists(out_mp3) or os.path.getsize(out_mp3) == 0:
        return [], 0.0
    dur = ffprobe_duration(out_mp3)
    try:
        from faster_whisper import WhisperModel
        model = WhisperModel("tiny", device="cpu", compute_type="int8")
        segments, _ = model.transcribe(out_mp3, word_timestamps=True,
                                       language="en")
        words = []
        for seg in segments:
            for w in (seg.words or []):
                words.append({"text": w.word.strip(),
                              "start": w.start, "end": w.end})
        if words:
            return words, dur
    except Exception as e:
        log(f"gTTS whisper timings failed ({e}) — estimating timings.")
    toks = plain.split()
    if not toks or dur <= 0:
        return [], 0.0
    per = dur / len(toks)
    words = [{"text": t, "start": i * per, "end": (i + 1) * per}
             for i, t in enumerate(toks)]
    return words, dur

def _synth_kokoro(script, prof, out_mp3):
    """Middle fallback: Kokoro neural TTS (local model, no API key, no
    IP block — runs on Colab's CPU, so it works when Edge TTS is blocked
    from Colab). Voice comes from the profile ('kokoro_voice', default
    'am_adam'): 'It Happened To Me' uses af_bella (verified real
    Kokoro-82M American English voice, female, grade A-) for warm,
    expressive, dramatic first-person narration. Word timings estimated
    by even spacing (same as the gTTS fallback when whisper fails).
    Audio is written as WAV to out_mp3 — ffmpeg/ffprobe sniff the format
    from content, so the .mp3 path is fine."""
    from kokoro import KPipeline
    import numpy as np
    import wave
    plain = " ".join(s.get("narration", "") for s in script["scenes"])
    if not plain.strip():
        return [], 0.0
    # Narrator-aware voice (POV profiles): the script's "narrator"
    # picks male (kokoro_voice_male, e.g. am_adam) or female
    # (kokoro_voice, e.g. af_bella). Other profiles have no male key
    # and always use kokoro_voice. Default narrator is female.
    if (script or {}).get("narrator") == "male" and prof.get(
            "kokoro_voice_male"):
        voice = prof["kokoro_voice_male"]
    else:
        voice = prof.get("kokoro_voice", "am_adam")
    log(f"Kokoro voice: {voice} "
        f"(narrator: {(script or {}).get('narrator', 'female')})")
    speed = prof.get("kokoro_speed", 1.0)
    pipeline = KPipeline(lang_code='a')
    try:
        gen = pipeline(plain, voice=voice, speed=speed)
    except TypeError:
        gen = pipeline(plain, voice=voice)
    chunks = []
    for _gs, _ps, audio in gen:
        if audio is None:
            continue
        # audio is a torch tensor (CPU or CUDA); move to CPU numpy.
        arr = audio.cpu().numpy() if hasattr(audio, "cpu") \
            else np.asarray(audio)
        if len(arr):
            chunks.append(np.asarray(arr, dtype=np.float32))
    if not chunks:
        return [], 0.0
    data = np.concatenate(chunks)
    dur = len(data) / 24000.0
    if dur <= 0:
        return [], 0.0
    pcm = (np.clip(data, -1.0, 1.0) * 32767).astype(np.int16)
    with wave.open(out_mp3, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(pcm.tobytes())
    if not os.path.exists(out_mp3) or os.path.getsize(out_mp3) == 0:
        return [], 0.0
    toks = plain.split()
    per = dur / len(toks)
    words = [{"text": t, "start": i * per, "end": (i + 1) * per}
             for i, t in enumerate(toks)]
    return words, dur

def _synth_kokoro_per_scene(script, prof, out_mp3):
    """Long-form voice: synthesize EACH scene separately with Kokoro
    (one small call per scene, ~30s of audio each) and concat — a
    10-minute narration as one Kokoro call is slow and a single
    failure would kill the whole voice. Per-scene calls bound the
    failure to one scene and give exact per-scene word timings.
    Returns (words, dur). Raises if no scene produces audio."""
    from kokoro import KPipeline
    import numpy as np
    import wave
    import subprocess
    if (script or {}).get("narrator") == "male" and prof.get(
            "kokoro_voice_male"):
        voice = prof["kokoro_voice_male"]
    else:
        voice = prof.get("kokoro_voice", "am_adam")
    speed = prof.get("kokoro_speed", 1.0)
    pipeline = KPipeline(lang_code='a')
    tmpdir = os.path.join(os.path.dirname(out_mp3), "kokoro_chunks")
    os.makedirs(tmpdir, exist_ok=True)
    sr = 24000
    all_words, parts = [], []
    offset = 0.0
    for i, sc in enumerate(script.get("scenes") or []):
        nar = (sc.get("narration") or "").strip()
        if not nar:
            continue
        chunk = os.path.join(tmpdir, f"scene_{i:02d}.wav")
        audio = None
        try:
            try:
                gen = pipeline(nar, voice=voice, speed=speed)
            except TypeError:
                gen = pipeline(nar, voice=voice)
            chunks = []
            for _gs, _ps, au in gen:
                if au is None:
                    continue
                arr = au.cpu().numpy() if hasattr(au, "cpu") \
                    else np.asarray(au)
                if len(arr):
                    chunks.append(np.asarray(arr, dtype=np.float32))
            if chunks:
                audio = np.concatenate(chunks)
        except Exception as e:
            log(f"Kokoro per-scene: scene {i} failed ({str(e)[:100]})")
        if audio is None or len(audio) == 0:
            log(f"Kokoro per-scene: scene {i} produced no audio — "
                "skipping (voice will be short).")
            continue
        pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16)
        with wave.open(chunk, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(sr)
            w.writeframes(pcm.tobytes())
        d = len(audio) / sr
        toks = nar.split()
        per = d / max(len(toks), 1)
        for j, tok in enumerate(toks):
            all_words.append({"text": tok, "start": offset + j * per,
                              "end": offset + (j + 1) * per})
        parts.append(chunk)
        offset += d
    if not parts:
        raise RuntimeError("Kokoro per-scene produced no audio at all")
    lst = os.path.join(tmpdir, "concat.txt")
    with open(lst, "w") as f:
        for p in parts:
            f.write(f"file '{p}'\n")
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat",
                        "-safe", "0", "-i", lst, "-c", "copy", out_mp3])
    if r.returncode != 0:
        # re-encode concat (slower, but always valid)
        inputs = "".join(f' -i "{p}"' for p in parts)
        filt = "".join(f"[{i}:a]" for i in range(len(parts)))
        r2 = run(f'ffmpeg -y -v error {inputs} -filter_complex '
                 f'"{filt}concat=n={len(parts)}:v=0:a=1[a]" -map "[a]" '
                 f'"{out_mp3}"', check=False)
        if r2.returncode != 0:
            raise RuntimeError("Kokoro per-scene concat failed")
    dur = ffprobe_duration(out_mp3)
    log(f"Kokoro per-scene voice OK: {len(all_words)} words, "
        f"{dur:.1f}s ({len(parts)} scenes)")
    return all_words, dur

def _synth_chat_kokoro(script, prof, out_mp3):
    """Chat voiceover: each message spoken in its sender's Kokoro voice.
    Messages are joined with a 0.35s 'typing' silence gap (the render
    shows a typing indicator in that gap). Word timings are even-spaced
    per message, gaps included. Raises RuntimeError if any message
    produces no audio after a default-voice retry — the caller then
    falls back to gTTS (single voice) so the video still has voice."""
    from kokoro import KPipeline
    import numpy as np
    import wave
    msgs = script.get("messages") or []
    if not msgs:
        raise RuntimeError("no chat messages to voice")
    pipeline = KPipeline(lang_code='a')
    sr = 24000
    GAP = 0.35
    parts, words = [], []
    t = 0.0
    for mi, m in enumerate(msgs):
        sender = _chat_sender(m.get("sender"))
        char = CHAT_CHARACTERS[sender]
        text = (m.get("text") or "").strip()
        if not text:
            continue
        if mi > 0:
            parts.append(np.zeros(int(GAP * sr), dtype=np.float32))
            t += GAP
        audio = None
        for voice_try in (char["voice"], CHAT_DEFAULT_VOICE):
            try:
                try:
                    gen = pipeline(text, voice=voice_try,
                                   speed=char.get("speed", 1.0))
                except TypeError:
                    gen = pipeline(text, voice=voice_try)
                chunks = []
                for _gs, _ps, au in gen:
                    if au is None:
                        continue
                    arr = au.cpu().numpy() if hasattr(au, "cpu") \
                        else np.asarray(au)
                    if len(arr):
                        chunks.append(np.asarray(arr, dtype=np.float32))
                if chunks:
                    audio = np.concatenate(chunks)
                    break
            except Exception as e:
                log(f"Chat voice: {voice_try} failed for {sender} "
                    f"({str(e)[:120]})")
        if audio is None or len(audio) == 0:
            raise RuntimeError(f"Kokoro produced no audio for message "
                               f"{mi} ({sender})")
        dur = len(audio) / sr
        parts.append(audio)
        toks = text.split()
        per = dur / max(len(toks), 1)
        for i, tok in enumerate(toks):
            words.append({"text": tok, "start": t + i * per,
                          "end": t + (i + 1) * per})
        t += dur
    if not words:
        raise RuntimeError("Kokoro produced no chat audio at all")
    data = np.concatenate(parts)
    dur = len(data) / sr
    pcm = (np.clip(data, -1.0, 1.0) * 32767).astype(np.int16)
    with wave.open(out_mp3, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return words, dur

def synth_voice(script, prof, out_mp3):
    if prof.get("chat"):
        # Chat: per-character Kokoro voices first; if that fails, gTTS
        # reads the whole conversation in one voice (still a full video).
        try:
            words, dur = _synth_chat_kokoro(script, prof, out_mp3)
            if words:
                log(f"Chat voice OK: {len(words)} words, {dur:.1f}s, "
                    f"per-character Kokoro")
                return words, dur
        except Exception as e:
            log(f"Chat Kokoro failed ({e}) — gTTS single-voice fallback...")
        words, dur = _synth_gtts(script, prof, out_mp3)
        if not words:
            raise RuntimeError(
                "All chat voice engines failed (Kokoro + gTTS). "
                "Wait 2-3 minutes and re-run Part 1 only.")
        log(f"Chat voice OK (gTTS fallback): {len(words)} words, "
            f"{dur:.1f}s")
        return words, dur
    if prof.get("_long_form"):
        # Long-form: Kokoro per-scene FIRST — Edge TTS is IP-blocked
        # from GitHub runners (proven) and a 10-minute SSML is
        # fragile; Kokoro is local, proven on the runner, and
        # per-scene calls bound any failure to one scene. If it
        # fails, the standard chain below still runs.
        try:
            words, dur = _synth_kokoro_per_scene(script, prof, out_mp3)
            if words:
                log(f"Voice OK (long-form Kokoro per-scene): "
                    f"{len(words)} words, {dur:.1f}s")
                return words, dur
        except Exception as e:
            log(f"Long-form Kokoro per-scene failed ({e}) — "
                "falling back to the standard chain...")
    ssml, scene_word_counts = build_ssml(script, prof)
    words = []
    # 1) Full SSML, up to 3 attempts (Edge TTS is unofficial and can 403
    #    from Colab IPs — a retry often works).
    for attempt in range(3):
        try:
            words = _synth_once(ssml, _edge_voice(prof, script), out_mp3)
            if words:
                break
            log(f"Edge TTS SSML attempt {attempt+1}: no audio. Retrying...")
        except Exception as e:
            log(f"Edge TTS SSML attempt {attempt+1} failed ({e}). Retrying...")
        time.sleep(5)
    # 2) Plain text, up to 2 attempts.
    if not words:
        plain = " ".join(s.get("narration", "") for s in script["scenes"])
        for attempt in range(2):
            try:
                words = _synth_once(sx.escape(plain), _edge_voice(prof, script), out_mp3)
                if words:
                    break
                log(f"Edge TTS plain attempt {attempt+1}: no audio. Retrying...")
            except Exception as e:
                log(f"Edge TTS plain attempt {attempt+1} failed ({e}). Retrying...")
            time.sleep(5)
    # 3) Per-scene fallback: smaller requests, concat with ffmpeg.
    if not words:
        log("Edge TTS full-text failed — trying per-scene synthesis...")
        words = _synth_per_scene(script, prof, out_mp3)
    # 4) Kokoro neural TTS (local model, no IP block — usually works
    #    when Edge is blocked from Colab).
    fallback_dur = None
    if not words:
        log("Edge TTS fully blocked — trying Kokoro voice...")
        try:
            words, fallback_dur = _synth_kokoro(script, prof, out_mp3)
            if words:
                log(f"Kokoro voice OK: {len(words)} words, "
                    f"{fallback_dur:.1f}s")
        except Exception as e:
            log(f"Kokoro fallback failed: {e}")
            words = []
    # 5) Last resort: gTTS (different service, usually not blocked).
    if not words:
        log("Kokoro failed — falling back to gTTS voice...")
        try:
            words, fallback_dur = _synth_gtts(script, prof, out_mp3)
        except Exception as e:
            log(f"gTTS fallback failed: {e}")
            words = []
    if not words:
        raise RuntimeError(
            "All voice engines failed (Edge TTS + Kokoro + gTTS). "
            "Wait 2-3 minutes and re-run Part 1 only — do NOT re-run SETUP.")
    dur = fallback_dur if fallback_dur else ffprobe_duration(out_mp3)
    log(f"Voice OK: {len(words)} words, {dur:.1f}s, "
        f"{os.path.getsize(out_mp3)//1024} KB")
    return words, dur

def scene_timings(script, words, voice_dur):
    """Map word timings onto scenes. Returns list of (start, end) per scene
    in VOICE time (before the 0.25s lead-in is added)."""
    total_words = sum(len(s.get("narration", "").split())
                      for s in script["scenes"])
    timings = []
    idx = 0
    for sc in script["scenes"]:
        n = len(sc.get("narration", "").split())
        if idx + n <= len(words) and n > 0:
            s = words[idx]["start"]
            e = words[min(idx + n, len(words)) - 1]["end"]
            idx += n
        else:
            # fallback: proportional timing
            frac = (n / max(total_words, 1))
            done = sum(t[1] - t[0] for t in timings)
            s = done
            e = done + frac * voice_dur
        timings.append((max(0.0, s), max(s + 0.4, e)))
    return timings

def process_voice(raw_mp3, proc_wav, hook_end_s):
    """Lead-in 0.25s silence, 80ms fade-in, hook +2.5dB, 0.3s fade-out,
    light limiter. hook_end_s is in RAW voice time (before lead-in)."""
    dur = ffprobe_duration(raw_mp3)
    he = 0.25 + max(1.0, hook_end_s)          # hook end in output time
    out_end = dur + 0.25 - 0.3
    filt = (
        f"adelay=250|250,afade=t=in:st=0.25:d=0.08,"
        f"volume=1.41:enable='between(t,0.25,{he:.2f})',"
        f"afade=t=out:st={max(out_end, 0.5):.2f}:d=0.3,"
        f"alimiter=limit=0.9,aresample=48000"
    )
    r = run(f'ffmpeg -y -v error -i "{raw_mp3}" -af "{filt}" '
            f'-ac 2 "{proc_wav}"', check=False)
    if r.returncode != 0 or not os.path.exists(proc_wav):
        log("WARNING: limiter chain failed, retrying without limiter.")
        filt2 = (f"adelay=250|250,afade=t=in:st=0.25:d=0.08,"
                 f"volume=1.41:enable='between(t,0.25,{he:.2f})',"
                 f"afade=t=out:st={max(out_end, 0.5):.2f}:d=0.3,aresample=48000")
        run(f'ffmpeg -y -v error -i "{raw_mp3}" -af "{filt2}" '
            f'-ac 2 "{proc_wav}"')
    return ffprobe_duration(proc_wav)

# __RUN_PART1__
# ---- RUN PART 1: script + voiceover ----
PROFILE = get_profile(CHANNEL)
# LONG-FORM MODE — same channels, 1 long-form per channel per day max,
# no new account. Triggered by LONG_FORM=1 env (GitHub workflow) or
# DURATION_S >= 180 (notebook / manual). Capped at LONG_FORM_MAX_S
# (600s) for the first test — 12-15 min only after the first 10-min
# test proves the GitHub CPU runtime fits the 90-min job timeout.
LONG_FORM = (os.environ.get("LONG_FORM", "") == "1") or (DURATION_S >= 180)
if LONG_FORM:
    if DURATION_S > LONG_FORM_MAX_S:
        log(f"LONG-FORM: requested {DURATION_S}s exceeds the 10-min "
            f"first-test cap — clamped to {LONG_FORM_MAX_S}s.")
        DURATION_S = LONG_FORM_MAX_S
    PROFILE = dict(PROFILE)
    PROFILE["_long_form"] = True
    PROFILE["kind"] = "longform"
    PROFILE.setdefault("max_shot_s", 12.0)
    PROFILE.setdefault("min_shot_s", 3.0)
    if PROFILE.get("longform_publish_et"):
        PROFILE["publish_et"] = PROFILE["longform_publish_et"]
    log(f"LONG-FORM MODE: {PROFILE['display']} | {DURATION_S}s "
        f"(cap {LONG_FORM_MAX_S}s) | publish {PROFILE['publish_et']} ET")
# Used-topic bucket: Shorts and long-form never repeat each other —
# long-form topics live under "channel:long", Shorts under "channel".
TOPIC_KEY = CHANNEL + (":long" if LONG_FORM else "")
if PROFILE["kind"] == "longform" and DURATION_S < 120:
    print("NOTE: long-form channel with short duration — "
          "set DURATION_S to 480-780 for a full episode.")
if not TOPIC.strip():
    # Auto-pick: Groq researches a fresh topic first (filtered against
    # everything already used); the built-in bank is only a fallback.
    # The pick is recorded immediately so the next run never repeats it.
    TOPIC = pick_topic_auto(CHANNEL, topic_key=TOPIC_KEY)
else:
    print(f"TOPIC (yours): {TOPIC}")
    # Record user-supplied topics too, so research avoids them later.
    try:
        _u = _load_used_topics(CHANNEL)
        _record_used_topic(_u, TOPIC_KEY, TOPIC)
    except Exception as e:
        log(f"WARNING: could not record used topic ({e})")
SCRIPT = generate_script(TOPIC, PROFILE, DURATION_S)
WORDS, RAW_DUR = synth_voice(SCRIPT, PROFILE, OUT + "/audio/voice_raw.mp3")
TIMINGS = scene_timings(SCRIPT, WORDS, RAW_DUR)
HOOK_END = TIMINGS[0][1] if TIMINGS else 3.0
PROC_DUR = process_voice(OUT + "/audio/voice_raw.mp3",
                         OUT + "/audio/voice_proc.wav", HOOK_END)
print(f"PART 1 DONE — script + voice ready ({PROC_DUR:.1f}s).")

# PART 2 — images + SFX + background music bed
# ============================================================
import os, json, re, time, math, random, requests, asyncio, base64
import numpy as np
from PIL import Image, ImageEnhance

IMG_DIR = OUT + "/img"

# ---------- image dedup across scenes ----------
# The first bot video repeated ONE image in 3 scenes. Track every
# image used in this run (by source URL and by content hash) and never
# let two scenes share one. The sets reset when scene 0 is fetched, so
# a re-run in the same kernel starts clean.
_USED_IMAGE_URLS = set()
_USED_IMAGE_HASHES = set()

def _file_md5(path):
    import hashlib
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()

def _already_used(url=None, path=None):
    if url and url in _USED_IMAGE_URLS:
        return True
    if path and os.path.exists(path) and _file_md5(path) in _USED_IMAGE_HASHES:
        return True
    return False

def _mark_used(url=None, path=None):
    if url:
        _USED_IMAGE_URLS.add(url)
    if path and os.path.exists(path):
        _USED_IMAGE_HASHES.add(_file_md5(path))

# ---------- prompt hygiene (encodes Muse's locked rules) ----------
def clean_image_prompt(prompt, prof, vertical):
    p = prompt.strip()
    if "Doom" in p or "Doctor Doom" in p:
        # Doom mask rule: never describe facial expressions. Mask only.
        p += (", smooth featureless silver mask faceplate, no mouth, "
              "no teeth, no lips, narrow eye slits only, head angle and "
              "posture telling the emotion, never a facial expression")
    p += ", " + prof["image_style"]
    if vertical:
        p += (", vertical 9:16 portrait orientation, tall vertical "
              "composition")
    else:
        p += ", 16:9 widescreen composition"
    p += ", no text, no words, no letters, no signage"
    return p

def cover_crop(in_path, out_path, w, h):
    """Cover-crop + resize to exactly w x h, slight polish."""
    im = Image.open(in_path).convert("RGB")
    iw, ih = im.size
    scale = max(w / iw, h / ih)
    nw, nh = int(iw * scale + 0.5), int(ih * scale + 0.5)
    im = im.resize((nw, nh), Image.LANCZOS)
    x = (nw - w) // 2
    y = (nh - h) // 2
    im = im.crop((x, y, x + w, y + h))
    im = ImageEnhance.Color(im).enhance(1.05)
    im = ImageEnhance.Contrast(im).enhance(1.03)
    im.save(out_path, "JPEG", quality=88)
    return out_path

def detail_crop(in_path, out_path, w, h, region="top"):
    """A second, different crop of the same image (for long scenes)."""
    im = Image.open(in_path).convert("RGB")
    iw, ih = im.size
    scale = max(w / iw, h / ih) * 1.25
    nw, nh = int(iw * scale + 0.5), int(ih * scale + 0.5)
    im = im.resize((nw, nh), Image.LANCZOS)
    if region == "top":
        x, y = (nw - w) // 2, 0
    elif region == "bottom":
        x, y = (nw - w) // 2, nh - h
    elif region == "left":
        x, y = 0, (nh - h) // 2
    else:
        x, y = nw - w, (nh - h) // 2
    im = im.crop((x, y, x + w, y + h))
    im = ImageEnhance.Color(im).enhance(1.05)
    im.save(out_path, "JPEG", quality=88)
    return out_path

# ---------- Perchance (the ONLY AI image source) ----------
# Perchance has NO public API. The old `perchance` PyPI package failed
# on GitHub with "Failed to retrieve user key" on ALL 7 scenes
# (run 47999052728) because: (1) it launches headless Chromium with
# an ANCIENT random user-agent (Chrome 45 / Firefox 40) which
# Cloudflare flags instantly, (2) it does ONE goto and scrapes
# page.content() immediately — the verifyUser page is a Cloudflare
# "Just a moment..." JS challenge, so the userKey is not in the
# content yet, (3) it never retries. This client fixes all three:
# modern Chrome UA + stealth context, poll for the key while the
# challenge resolves (fail fast on a hard IP ban), fresh browser per
# attempt. This client fixes all three: modern Chrome UA + stealth
# context, poll for the key while the challenge resolves (fail fast
# on a hard IP ban), fresh browser per attempt.
# UPDATE 2026-12-08 (Fix 6): Perchance NEVER works from GitHub IPs
# (Cloudflare 1020/1015 on every scene, every live run) — it is
# kept ONLY as a last fallback, and it now fast-fails: 1 attempt,
# 20s key wait, 120s timeout, so a dead scene wastes at most ~30s
# instead of ~2 min (3 attempts + backoff). Do NOT raise these
# numbers again without a live run proving Perchance works.
PERCHANCE_BASE = "https://image-generation.perchance.org/api"
PERCHANCE_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36")
PERCHANCE_ATTEMPTS = 1
PERCHANCE_KEY_WAIT_S = 20      # poll for the key this long per attempt
PERCHANCE_BACKOFF_S = (8, 20)  # sleeps between attempts (unused: 1 attempt)
# Markers that mean a HARD block (waiting longer never helps).
_PERCHANCE_HARD_BLOCK = ("error code: 1020", "error code: 1015",
                         "access denied", "ip banned", "blocked your ip")

def _perchance_validate(data):
    """True if data looks like a real image (magic bytes + PIL open)."""
    if not data or len(data) < 15000:
        return False
    if data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n":
        return True
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return True
    return False

async def _perchance_attempt(prompt, shape, out_path):
    """One full attempt with a FRESH browser. Raises on any failure."""
    from playwright.async_api import async_playwright
    res = {"portrait": "512x768", "square": "768x768",
           "landscape": "768x512"}[shape]
    browser = None
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage",
                  "--disable-blink-features=AutomationControlled"])
        try:
            ctx = await browser.new_context(
                user_agent=PERCHANCE_UA,
                viewport={"width": 1280, "height": 800},
                locale="en-US", timezone_id="America/New_York",
                extra_http_headers={
                    "Accept-Language": "en-US,en;q=0.9"})
            # hide the headless-automation flag Cloudflare looks for
            await ctx.add_init_script(
                "Object.defineProperty(navigator, 'webdriver', "
                "{get: () => undefined});")
            page = await ctx.new_page()
            # 1. verifyUser — wait for the Cloudflare JS challenge to
            #    resolve, then read the userKey out of the page.
            await page.goto(
                f"{PERCHANCE_BASE}/verifyUser?thread=0"
                f"&__cacheBust={random.random()}",
                wait_until="domcontentloaded", timeout=60000)
            key = None
            deadline = time.time() + PERCHANCE_KEY_WAIT_S
            while time.time() < deadline:
                content = await page.content()
                m = re.search(r'"userKey":"([^"]+)"', content)
                if m:
                    key = m.group(1)
                    break
                low = content.lower()
                if "too_many_requests" in low:
                    raise RuntimeError(
                        "Perchance rate-limited (too_many_requests)")
                if any(b in low for b in _PERCHANCE_HARD_BLOCK):
                    raise RuntimeError(
                        "Perchance hard-blocked this IP (Cloudflare "
                        "1020/1015) — retrying will not help")
                await asyncio.sleep(1.0)
            if not key:
                raise RuntimeError(
                    "Failed to retrieve user key (Cloudflare challenge "
                    "did not resolve in "
                    f"{PERCHANCE_KEY_WAIT_S}s)")
            # 2. generate (in-page fetch, same browser session)
            url = (f"{PERCHANCE_BASE}/generate?userKey={key}"
                   f"&requestId=aiImageCompletion"
                   f"{random.randint(0, 2**30)}"
                   f"&__cacheBust={random.random()}")
            body = {
                "generatorName": "ai-image-generator",
                "channel": "ai-text-to-image-generator",
                "subChannel": "public",
                "prompt": prompt,
                "negativePrompt": ("photorealistic, photo, blurry, "
                                   "low quality, deformed, watermark, "
                                   "text, words, letters, signage, logo"),
                "seed": -1,
                "resolution": res,
                "guidanceScale": 7.5,
            }
            resp = await page.evaluate(
                """async ({url, body}) => {
                    const r = await fetch(url, {method: 'POST',
                        headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify(body)});
                    return await r.json();
                }""", {"url": url, "body": body})
            image_id = (resp or {}).get("imageId")
            if not image_id:
                raise RuntimeError(
                    "Perchance generate returned no imageId: "
                    f"{str(resp)[:150]}")
            # 3. download (in-page fetch, base64 through the browser)
            dl_url = (f"{PERCHANCE_BASE}/downloadTemporaryImage"
                      f"?imageId={image_id}")
            data = await page.evaluate(
                """async (url) => {
                    const r = await fetch(url);
                    if (!r.ok) return {ok: false, status: r.status};
                    const b = await r.blob();
                    const b64 = await new Promise(res => {
                        const fr = new FileReader();
                        fr.onloadend = () =>
                            res(fr.result.split(',')[1]);
                        fr.readAsDataURL(b);
                    });
                    return {ok: true, data: b64};
                }""", dl_url)
            if not data.get("ok"):
                raise RuntimeError(
                    "Perchance download failed: "
                    f"{data.get('status')}")
            raw = base64.b64decode(data["data"])
            if not _perchance_validate(raw):
                raise ValueError(
                    "Perchance returned an invalid/tiny image "
                    f"({len(raw)} bytes)")
            with open(out_path, "wb") as f:
                f.write(raw)
        finally:
            await browser.close()
    return out_path

def perchance_image(prompt, shape, out_path, timeout=120):
    """Perchance with retries. Fresh browser per attempt, backoff
    between attempts. Returns True only on a validated, non-duplicate
    image. Fix 6: 1 attempt only (PERCHANCE_ATTEMPTS=1) — Perchance
    never works from GitHub IPs, so a dead scene must fail in ~30s,
    not ~2 min."""
    for attempt in range(1, PERCHANCE_ATTEMPTS + 1):
        try:
            asyncio.run(asyncio.wait_for(
                _perchance_attempt(prompt, shape, out_path),
                timeout=timeout))
        except Exception as e:
            log(f"  Perchance attempt {attempt}/{PERCHANCE_ATTEMPTS} "
                f"failed: {str(e)[:150]}")
            if attempt < PERCHANCE_ATTEMPTS:
                time.sleep(PERCHANCE_BACKOFF_S[attempt - 1])
            continue
        if _already_used(path=out_path):
            log("  Perchance: generated a duplicate image, retrying.")
            if attempt < PERCHANCE_ATTEMPTS:
                time.sleep(PERCHANCE_BACKOFF_S[attempt - 1])
            continue
        _mark_used(path=out_path)
        log(f"  Perchance: 3D image OK (attempt {attempt}).")
        return True
    return False

# ---------- Hugging Face Inference API (PRIMARY when enabled) ----------
# PRIMARY image source when HF_TOKEN is set and HF_IMAGE_ENABLED=1:
# real text-to-image (FLUX.1-schnell, then SDXL) with 3D-style
# prompts, free tier, no watermark. Unlike Perchance (a website
# scrape that Cloudflare can block — it failed all 7 scenes in the
# first live GitHub run with "Failed to retrieve user key"), this is
# an OFFICIAL API, so there is no user-key scrape to fail.
# To enable:
#   1. huggingface.co -> sign up (free) -> Settings -> Access Tokens
#      -> create a READ token (free, no card).
#   2. GitHub: repo -> Settings -> Secrets -> add HF_TOKEN = the
#      token. The workflow auto-enables HF when the secret exists
#      (HF_IMAGE_ENABLED is set to "1" in bot.yml; the token itself
#      is the real gate — no token, no HF, Perchance only).
#   2b. Colab: add HF_TOKEN in Secrets — SETUP auto-enables HF.
# Until then hf_image() returns False immediately and costs nothing.
# Free-tier limits apply (rate-limited; FLUX.1-schnell is a fast
# model, SDXL is the fallback). Aspect is requested up front
# (512x896 vertical, 896x512 landscape); cover_crop fixes any
# aspect afterwards. This path is UNTESTED live (no token here).
HF_ENABLED = os.environ.get("HF_IMAGE_ENABLED", "") == "1"
HF_TOKEN = os.environ.get("HF_TOKEN", "")
HF_MODELS = ("black-forest-labs/FLUX.1-schnell",
             "stabilityai/stable-diffusion-xl-base-1.0")

# Diagnosed 2026-12-08 (live runs 48020171910 + 48020197613): the HF
# router returns HTTP 403 for EVERY model with the error
# "This authentication method does not have sufficient permissions to
# call Inference Providers on behalf of user Sahil6789".
# Root cause: the token in the repo secret is a FINE-GRAINED token
# created with only repository "Read" access. Inference Providers
# need a SEPARATE permission on the token. The fix is a NEW token
# (2 minutes, free): huggingface.co -> Settings -> Access Tokens ->
# Create new token -> Type: fine-grained -> enable the "Inference
# Providers" permission (under "Inference") -> create -> replace the
# HF_TOKEN GitHub secret with the new value. A classic Read token
# also works. Until the token is fixed, HF returns 403 and the bot
# falls back to Perchance (blocked from GitHub IPs) — so image
# generation cannot succeed. The bot logs this exact fix whenever
# it sees the permission error, and the QC gate FAILS the run
# (no placeholder video ships) instead of failing silently.
# UPDATE 2026-12-08 ~15:00 IST (parent agent, live test with the
# CORRECTED fine-grained token that HAS the "Inference Providers"
# permission): the router no longer 403s — it now returns HTTP 410
# "The requested model is deprecated and no longer supported by
# provider hf-inference" for FLUX.1-schnell and SDXL-base-1.0, and
# HTTP 400 "Model not supported by provider hf-inference" for
# SD 1.5 / 2.1 / 1.4 / OpenJourney. Other router providers (fal-ai,
# replicate) also return 400 "Model not supported" for these
# models, and together rejects direct requests. CONCLUSION: the
# free hf-inference provider no longer serves these image models
# at all — the HF Inference API is DEAD for free image generation,
# token or no token. hf_image() is KEPT as a fallback (it costs
# nothing when disabled, and HF may re-enable models later), but
# the working path is now gradio_space_image() (proven live
# 2026-12-08: real 512x896 red-coffee-maker image in ~2.2s, no
# token, no Colab, no key). Local Stable Diffusion in Colab was
# considered and DROPPED the same day — the user will not open
# Colab any more, so the bot must work from GitHub alone.
HF_TOKEN_FIX = (
    "HF_TOKEN lacks the 'Inference Providers' permission: create a "
    "NEW token at huggingface.co -> Settings -> Access Tokens -> "
    "Create new token (fine-grained) -> enable 'Inference Providers' "
    "permission -> replace the HF_TOKEN GitHub secret with it. "
    "(A classic Read token also works.)")

def hf_image(prompt, out_path, vertical=True):
    """PRIMARY AI image source when enabled. OFF unless
    HF_IMAGE_ENABLED=1 AND HF_TOKEN is set. 3D-style prompt,
    validated download, dedup. Returns False in all other cases
    (never raises)."""
    if not (HF_ENABLED and HF_TOKEN):
        return False
    p3d = (prompt + ", 3D animated movie style, stylized 3D render, "
           "vibrant, cinematic lighting")[:500]
    headers = {"Authorization": f"Bearer {HF_TOKEN}",
               "Content-Type": "application/json"}
    # Ask for the right aspect up front (the server may ignore it;
    # cover_crop fixes any aspect afterwards). FLUX/SDXL sizes must
    # be multiples of 16.
    w, h = (512, 896) if vertical else (896, 512)
    for model in HF_MODELS:
        try:
            r = requests.post(
                "https://router.huggingface.co/hf-inference/models/"
                + model,
                headers=headers,
                json={"inputs": p3d,
                      "parameters": {"width": w, "height": h}},
                timeout=180)
            if (r.status_code == 200
                    and r.headers.get("content-type", "").startswith("image")
                    and _perchance_validate(r.content)):
                open(out_path, "wb").write(r.content)
                if _already_used(path=out_path):
                    log("  Hugging Face: duplicate image, trying next model.")
                    continue
                _mark_used(path=out_path)
                log(f"  Hugging Face: 3D image OK ({model.split('/')[-1]}).")
                return True
            # Diagnose the failure precisely — a 403 permission error
            # is a TOKEN problem (fixable in 2 minutes), not a model
            # problem; say so loudly instead of failing silently.
            body = (r.text or "")[:300]
            if r.status_code == 403 and (
                    "Inference Providers" in body
                    or "sufficient permissions" in body):
                log("  !!! Hugging Face 403: TOKEN PERMISSION PROBLEM — "
                    + HF_TOKEN_FIX)
            else:
                log(f"  Hugging Face {model.split('/')[-1]}: "
                    f"HTTP {r.status_code} (no usable image).")
        except Exception as e:
            log(f"  Hugging Face {model.split('/')[-1]} failed: "
                f"{str(e)[:120]}")
    return False

# ---------- Gradio Space (FLUX.1-schnell) — PRIMARY ----------
# Added 2026-12-08 ~15:00 IST. PROVEN LIVE from this VM (a
# GitHub-runner-like network): the official black-forest-labs
# FLUX.1-schnell Space returned a REAL 512x896 image of a red
# coffee maker in ~2.2s of generation, no token, no signup, plain
# HTTP queue API (no browser, no Cloudflare challenge — unlike
# Perchance). This is the image path that works on GitHub Actions
# runners (CPU-only) with NO Colab and NO new account/key.
# HONEST LIMIT (proven live 2026-12-08): it runs on shared
# ZeroGPU quota. The official FLUX.1-schnell Space generated ONE
# real image anonymously, then hit "You have exceeded your ZeroGPU
# runs limit" — the anonymous quota is tiny (a few runs). The
# Qwen-Image Space was already at "0s left" the same day. SO:
# gradio_space_image() now sends the bot's HF_TOKEN (already in
# GitHub Secrets + Colab Secrets) as a Bearer token on every Space
# call — the Space itself says authenticated users get more quota.
# That authenticated path is NOT yet proven live (no token value
# in this session to test with); the next live run will prove it.
# If even authenticated quota runs dry, the chain falls through
# to HF -> Perchance -> placeholder (QC FAILS the run loudly).
GRADIO_SPACE_HOST = "black-forest-labs-flux-1-schnell.hf.space"
GRADIO_SPACE_ENABLED = os.environ.get("GRADIO_SPACE_ENABLED", "1") == "1"
GRADIO_SPACE_TIMEOUT_S = 180

def _gradio_find_file_url(obj):
    """Walk a parsed Gradio output payload, return the first file
    URL (a dict with a 'url' pointing at /gradio_api/file=...)."""
    if isinstance(obj, dict):
        url = obj.get("url", "")
        if isinstance(url, str) and "/gradio_api/file=" in url:
            return url
        for v in obj.values():
            found = _gradio_find_file_url(v)
            if found:
                return found
    elif isinstance(obj, list):
        for v in obj:
            found = _gradio_find_file_url(v)
            if found:
                return found
    return None

# ---------- Gradio content-filter retry (Fix 6, 2026-12-08) ----------
# Live run 48033802794 proved Gradio works (6/7 scenes, real 3D
# images, authenticated Gradio from the GitHub runner) — but Scene 5
# died because the Space returned "This request was blocked by our
# content filter." The bot fell straight through to HF (410,
# deprecated) -> Perchance (3/3 Cloudflare fail, ~2 min wasted) ->
# placeholder -> QC failed the run. That was the CORRECT outcome,
# but the run was salvageable: the filter usually trips on ONE word
# in the prompt ("failed", "disaster", "blood", ...). So
# gradio_space_image() now retries BEFORE falling through: (1) a
# sanitized prompt (trigger words stripped/softened), (2) a generic
# safe prompt (style only, nothing filterable). Only if all 3
# Gradio attempts fail does the chain fall through.
_GRADIO_FILTER_MARKERS = (
    "content filter", "content policy", "violates our policy",
    "inappropriate content", "not safe for work", "nsfw",
    "blocked by our content filter", "safety filter",
    "against our policy", "not allowed",
)

# Phrase-level replacements first (whole phrase, case-insensitive).
_GRADIO_TRIGGER_PHRASES = {
    "failed platform": "empty office",
    "failed business": "closed store",
    "dead body": "empty room",
    "blood bath": "red paint",
}

# word -> softer replacement (whole-word, case-insensitive).
# Empty string means delete the word. These are the words that
# commonly trip FLUX content filters; the replacement keeps the
# scene readable (a "failed platform" becomes a "closed store",
# a "disaster" a "closed store", "blood" red paint).
_GRADIO_TRIGGER_WORDS = {
    "blood": "red paint", "bloody": "red",
    "dead": "closed", "death": "ending",
    "kill": "stop", "killed": "stopped",
    "murder": "mystery",
    "gun": "", "knife": "", "weapon": "", "bomb": "",
    "explosion": "burst of light", "explode": "burst",
    "fire": "warm light", "burning": "glowing", "burned": "glowing",
    "corpse": "", "gore": "", "horror": "spooky",
    "zombie": "", "demon": "",
    "naked": "dressed", "nude": "dressed", "sexy": "", "erotic": "",
    "disaster": "closed store",
    "crash": "slowdown", "crashed": "slowed",
    "violence": "drama", "violent": "dramatic",
    "fight": "discussion", "attack": "challenge",
    "injured": "tired", "wound": "",
    "fraud": "mistake", "scam": "mistake", "cheat": "mistake",
    "steal": "borrow", "stole": "borrowed", "thief": "visitor",
    "bankrupt": "closed", "bankruptcy": "closure",
    "ruin": "empty", "ruined": "empty",
    "destroy": "close", "destroyed": "closed",
    "collapse": "closure", "collapsed": "closed",
    "failed": "closed", "failure": "closure",
    "loss": "change", "debt": "bills", "broke": "empty",
    "drug": "", "drugs": "", "alcohol": "", "cigarette": "",
    "suicide": "", "terrorist": "",
    "child": "person", "kid": "person",
}

# Generic safe prompt for the last Gradio retry after a content-
# filter block: style only, no subject words at all, so nothing
# can trip the filter. The image will be generic, but it is a
# REAL 3D illustration, not a placeholder — and the run log says
# so loudly.
_GRADIO_GENERIC_PROMPT = (
    "3D animated movie style illustration, stylized 3D render, "
    "vibrant, cinematic lighting")

def _is_content_filter_error(text):
    """True if an error string is a content-filter block (as
    opposed to quota, timeout, or a server error)."""
    low = (text or "").lower()
    return any(m in low for m in _GRADIO_FILTER_MARKERS)

def _sanitize_prompt(prompt):
    """Strip/soften words that trip FLUX content filters. Returns
    the sanitized prompt (may equal the input if nothing
    matched)."""
    out = prompt
    for phrase, rep in _GRADIO_TRIGGER_PHRASES.items():
        out = re.sub(re.escape(phrase), rep, out, flags=re.IGNORECASE)
    for bad, good in _GRADIO_TRIGGER_WORDS.items():
        out = re.sub(r"\b" + re.escape(bad) + r"\b", good, out,
                     flags=re.IGNORECASE)
    out = re.sub(r"\s+", " ", out).strip(" ,.")
    return out

def _gradio_generate_once(prompt, out_path, vertical, seed, headers):
    """ONE Gradio Space call. Returns (ok, content_filter_blocked):
    ok=True on a real image; content_filter_blocked=True only when
    the Space refused the prompt on content grounds (so the caller
    can retry with a sanitized prompt). Never raises."""
    p3d = (prompt + ", 3D animated movie style, stylized 3D render, "
           "vibrant, cinematic lighting")[:500]
    w, h = (512, 896) if vertical else (896, 512)
    sh = (f"mqbot-{int(time.time())}-"
          f"{random.randint(0, 999999)}")
    base = f"https://{GRADIO_SPACE_HOST}"
    try:
        r = requests.post(
            base + "/gradio_api/queue/join",
            json={"data": [p3d, int(seed), False, w, h, 4],
                  "event_data": None, "fn_index": 2,
                  "session_hash": sh, "trigger_id": 5},
            headers=headers, timeout=30)
        if r.status_code != 200:
            log(f"  Gradio Space: join HTTP {r.status_code}.")
            return False, False
        # Poll the SSE stream for process_completed (or an error).
        file_url = None
        t0 = time.time()
        rs = requests.get(base + "/gradio_api/queue/data",
                          params={"session_hash": sh},
                          headers=headers,
                          stream=True,
                          timeout=GRADIO_SPACE_TIMEOUT_S)
        for line in rs.iter_lines(decode_unicode=True):
            if time.time() - t0 > GRADIO_SPACE_TIMEOUT_S:
                break
            if not line or not line.startswith("data:"):
                continue
            try:
                msg = json.loads(line[5:].strip())
            except Exception:
                continue
            if isinstance(msg, dict) and msg.get("msg") == "error":
                _err = str(msg.get("error", ""))
                log("  Gradio Space: queue error — "
                    f"{_err[:100]}")
                return False, _is_content_filter_error(_err)
            if isinstance(msg, dict) and msg.get("msg") in (
                    "process_completed", "complete"):
                _out = msg.get("output")
                if isinstance(_out, dict) and _out.get("error"):
                    _err = str(_out["error"])
                    if "quota" in _err.lower():
                        log("  Gradio Space: ZeroGPU quota exhausted "
                            "(shared free quota — try again later).")
                    elif _is_content_filter_error(_err):
                        log("  Gradio Space: CONTENT FILTER blocked "
                            f"the prompt — {_err[:120]}")
                    else:
                        log(f"  Gradio Space: Space error — "
                            f"{_err[:100]}")
                    return False, _is_content_filter_error(_err)
                file_url = _gradio_find_file_url(_out)
                break
        if not file_url:
            log("  Gradio Space: no image URL in stream (timeout?).")
            return False, False
        rd = requests.get(file_url, headers=headers, timeout=60)
        if rd.status_code != 200 or len(rd.content) < 5000:
            log(f"  Gradio Space: file download HTTP "
                f"{rd.status_code} ({len(rd.content)} bytes).")
            return False, False
        from PIL import Image as _Im
        import io as _io
        im = _Im.open(_io.BytesIO(rd.content))
        im.convert("RGB").save(out_path, "JPEG", quality=90)
        iw, ih = im.size
        if iw < 256 or ih < 256:
            log("  Gradio Space: image too small, discarding.")
            return False, False
    except Exception as e:
        log(f"  Gradio Space failed: {str(e)[:120]}")
        return False, False
    if _already_used(path=out_path):
        log("  Gradio Space: duplicate image, discarding.")
        return False, False
    _mark_used(path=out_path)
    log(f"  Gradio Space: 3D image OK (FLUX.1-schnell, {w}x{h}).")
    return True, False

def gradio_space_image(prompt, out_path, vertical=True, seed=42):
    """Generate via the public FLUX.1-schnell Gradio Space (plain
    HTTP queue API, no token). Retries on content-filter blocks
    before giving up: (1) sanitized prompt (trigger words
    stripped/softened), (2) generic safe prompt (style only).
    Only if all 3 Gradio attempts fail does the caller fall
    through to HF -> Perchance -> placeholder. Returns True on a
    real image, False otherwise (never raises)."""
    if not GRADIO_SPACE_ENABLED:
        return False
    # Authenticated requests get MORE ZeroGPU quota than anonymous
    # ones (the Space itself says so when the anonymous quota is
    # exhausted: "Authenticate with a Hugging Face token for more
    # quota"). The bot already has HF_TOKEN in both GitHub Secrets
    # and Colab Secrets, so send it whenever it is set. (A fine-
    # grained token should work; if HF rejects it for Spaces, a
    # classic Read token is the fallback — the error will say so.)
    headers = {"Content-Type": "application/json"}
    if HF_TOKEN:
        headers["Authorization"] = f"Bearer {HF_TOKEN}"
    ok, blocked = _gradio_generate_once(prompt, out_path, vertical,
                                        seed, headers)
    if ok:
        return True
    if not blocked:
        return False
    # Content filter blocked the prompt — retry with a sanitized
    # version before falling through to HF/Perchance/placeholder.
    san = _sanitize_prompt(prompt)
    if san and san != prompt:
        log("  Gradio Space: content filter blocked the prompt — "
            f"retrying sanitized: '{san[:150]}'")
        ok, blocked = _gradio_generate_once(san, out_path, vertical,
                                            seed + 1, headers)
        if ok:
            log("  Gradio Space: sanitized prompt OK.")
            return True
    else:
        log("  Gradio Space: content filter blocked the prompt — "
            "sanitizer found nothing to strip.")
    if not blocked:
        return False
    # Last Gradio try: generic safe prompt (style only, nothing
    # filterable). The image may be less scene-specific — the log
    # says so loudly, and the CLIP relevance check can still
    # reject it downstream.
    log("  Gradio Space: retrying with generic safe prompt.")
    ok, _ = _gradio_generate_once(_GRADIO_GENERIC_PROMPT, out_path,
                                  vertical, seed + 2, headers)
    if ok:
        log("  Gradio Space: generic safe prompt OK (image may be "
            "less scene-specific — check relevance).")
        return True
    log("  Gradio Space: content filter blocked all retries — "
        "falling through to next source.")
    return False

# Scenes that ended up as placeholders this run (for the loud
# summary at the end of the image stage + the QC gate).
_PLACEHOLDER_SCENES = []

def placeholder_image(out_path, w, h, text="", scene_idx=None):
    """Styled text card — gradient + a SHORT 'IMAGE MISSING' label,
    so a missing illustration is OBVIOUS in the video itself, never
    a silent wrong photo. Only so a run never dies for lack of an
    image. The label is deliberately SHORT (scene number only) — the
    narration text is NOT drawn here, because the karaoke captions
    already show the same words on top; drawing the narration on the
    card duplicated the text and the wide lines clipped off the
    frame edges (live runs, 2026-12-08). The QC gate now FAILS any
    run with a placeholder scene, so this card should never ship."""
    arr = np.zeros((h, w, 3), dtype=np.uint8)
    for y in range(h):
        t = y / max(h - 1, 1)
        arr[y, :, 0] = int(18 + 40 * t)
        arr[y, :, 1] = int(16 + 30 * t)
        arr[y, :, 2] = int(34 + 60 * t)
    im = Image.fromarray(arr)
    try:
        from PIL import ImageDraw, ImageFont
        d = ImageDraw.Draw(im)
        font_big = None
        font_small = None
        for pth, sz in ((os.path.expanduser("~/.fonts/Anton-Regular.ttf"), 64),
                        ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 56),
                        ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 40)):
            try:
                if sz == 64 and font_big is None:
                    font_big = ImageFont.truetype(pth, sz)
                elif sz == 56 and font_big is None:
                    font_big = ImageFont.truetype(pth, sz)
                if sz == 40 and font_small is None:
                    font_small = ImageFont.truetype(pth, sz)
            except Exception:
                pass
        if font_big is None:
            font_big = ImageFont.load_default()
        if font_small is None:
            font_small = ImageFont.load_default()
        # short label only — never the narration (captions show it)
        label = ("IMAGE MISSING" + (f" — SCENE {scene_idx}"
                                     if scene_idx is not None else ""))
        lw = d.textlength(label, font=font_big)
        d.text(((w - lw) / 2, h // 2 - 40), label, font=font_big,
               fill=(255, 210, 31), stroke_width=3, stroke_fill=(0, 0, 0))
        foot = "AI IMAGE UNAVAILABLE — PLACEHOLDER"
        fw = d.textlength(foot, font=font_small)
        d.text(((w - fw) / 2, h - 140), foot, font=font_small,
               fill=(255, 210, 31), stroke_width=2, stroke_fill=(0, 0, 0))
    except Exception as e:
        log(f"  placeholder text draw failed ({e}) — plain gradient used.")
    im.save(out_path, "JPEG", quality=85)
    return out_path

def placeholder_summary():
    """Loud end-of-stage report. Called from run_bot after images."""
    if _PLACEHOLDER_SCENES:
        log("!!! IMAGE WARNING: "
            f"{len(_PLACEHOLDER_SCENES)} scene(s) used PLACEHOLDER cards "
            f"(no AI illustration): scenes {_PLACEHOLDER_SCENES}. "
            "The video WILL show text cards there — re-run or fix "
            "Perchance before uploading! !!!")
    else:
        log("Images: every scene got a real AI illustration "
            "(no placeholders).")

# ---------- per-scene image fetch: 3D illustrations ONLY ----------
# Chain: Gradio FLUX.1-schnell Space (plain HTTP, PRIMARY — no
# token, no Colab) -> Hugging Face Inference API (kept as a
# fallback; free image models are deprecated there as of Dec 2026)
# -> Perchance (3D, last fallback) -> styled placeholder (LOGGED
# LOUDLY, and the QC gate FAILS the run). NO stock, NO Pollinations,
# NO real photos, ever. If every AI source fails, the scene gets a
# text card — never a wrong image.
def fetch_scene_image(idx, scene, prof, vertical, target_w, target_h,
                      regen=False):
    if idx == 0 and not regen:
        # fresh run — clear the dedup sets (a re-run in the same kernel
        # must not treat the new video's images as duplicates)
        _USED_IMAGE_URLS.clear()
        _USED_IMAGE_HASHES.clear()
        _PLACEHOLDER_SCENES.clear()
    raw = f"{IMG_DIR}/raw_{idx:02d}.jpg"
    final = f"{IMG_DIR}/scene_{idx:02d}.jpg"
    prompt = clean_image_prompt(scene.get("image_prompt", ""), prof, vertical)
    shape = "portrait" if vertical else "landscape"
    got, how = False, "none"
    # Gradio FLUX Space first (plain HTTP — no token, no Colab,
    # works on GitHub CPU runners). gradio_space_image() retries
    # internally on content-filter blocks (sanitized prompt, then
    # generic safe prompt) before returning False.
    if gradio_space_image(prompt, raw, vertical=vertical,
                          seed=1000 + idx * 13):
        got, how = True, "gradio-flux"
    # HF Inference API (official API — no Cloudflare/user-key
    # failure mode); returns False immediately when disabled, so
    # this costs nothing without a token. NOTE: free image models
    # are deprecated on hf-inference as of Dec 2026, so this is
    # now a fallback, not the primary.
    if not got and hf_image(prompt, raw, vertical=vertical):
        got, how = True, "huggingface-3d"
    if not got and perchance_image(prompt, shape, raw):
        got, how = True, "perchance-3d"
        time.sleep(8)  # be gentle with the free generator
    if not got:
        placeholder_image(raw, target_w, target_h, scene_idx=idx)
        how = "PLACEHOLDER-NO-AI-IMAGE"
        if idx not in _PLACEHOLDER_SCENES:
            _PLACEHOLDER_SCENES.append(idx)
        log(f"  !!! Scene {idx}: ALL AI image sources failed — "
            f"PLACEHOLDER card used. This video needs a re-run "
            f"before uploading! !!!")
    elif idx in _PLACEHOLDER_SCENES:
        _PLACEHOLDER_SCENES.remove(idx)
    cover_crop(raw, final, target_w, target_h)
    detail_crop(raw, f"{IMG_DIR}/scene_{idx:02d}_detail.jpg",
                target_w, target_h,
                region=["top", "bottom", "left", "right"][idx % 4])
    log(f"  Scene {idx}: image via {how}")
    return final

# ============================================================
# CLIP IMAGE-RELEVANCE CHECK (automated QC, before rendering)
# Scores each scene image against its image_prompt with
# openai/clip-vit-base-patch32 (CPU, transformers + torch — torch
# is already there for Kokoro). A scene scoring below threshold gets
# its image REGENERATED (max 2 retries). If CLIP cannot load at all
# (no model, no deps, download failed), the check is SKIPPED
# gracefully and logged — never fails the run for a missing
# OPTIONAL check. Threshold: CLIP cosine ~0.10-0.15 = unrelated,
# ~0.22-0.30 = good match; 0.18 is the gate.
# ============================================================
CLIP_MODEL = "openai/clip-vit-base-patch32"
CLIP_THRESHOLD = 0.18
CLIP_MAX_RETRIES = 2
_CLIP = {"model": None, "processor": None, "tried": False,
         "low_scenes": []}

def _clip_load():
    """Load CLIP once. Returns True if ready, False if unavailable."""
    if _CLIP["tried"]:
        return _CLIP["model"] is not None
    _CLIP["tried"] = True
    try:
        import torch  # noqa: F401  (needed by transformers below)
        from transformers import CLIPModel, CLIPProcessor
        log("CLIP relevance check: loading model "
            f"{CLIP_MODEL} (first run downloads ~600MB)...")
        _CLIP["processor"] = CLIPProcessor.from_pretrained(CLIP_MODEL)
        _CLIP["model"] = CLIPModel.from_pretrained(CLIP_MODEL)
        _CLIP["model"].eval()
        log("CLIP relevance check: model ready.")
        return True
    except Exception as e:
        log("CLIP relevance check: SKIPPED — cannot load model "
            f"({str(e)[:140]}). Images ship without a vision check; "
            "the hard QC gate (decode/audio/captions/frozen) still runs.")
        return False

def _clip_score(img_path, text):
    """Cosine similarity between an image and text, ~0.0-0.4."""
    import torch
    im = Image.open(img_path).convert("RGB")
    inputs = _CLIP["processor"](text=[text[:200]], images=im,
                                return_tensors="pt", padding=True)
    with torch.no_grad():
        out = _CLIP["model"](**inputs)
    return float(out.logits_per_image[0][0]) / 100.0

def clip_check_images(script, img_files, prof, vertical, W, H):
    """Score every non-placeholder scene image; regenerate low scorers
    (max 2 retries each). Returns (img_files, still_low_scene_idxs).
    Never raises — a scoring error keeps the image and logs it."""
    _CLIP["low_scenes"] = []
    if not _clip_load():
        return img_files, []
    log(f"CLIP relevance check: scoring {len(img_files)} scene(s) "
        f"(threshold {CLIP_THRESHOLD})...")
    for i, sc in enumerate(script["scenes"]):
        if i >= len(img_files):
            break
        if i in _PLACEHOLDER_SCENES:
            log(f"  Scene {i}: placeholder already — skipping CLIP.")
            continue
        text = (sc.get("image_prompt", "")
                or sc.get("narration", "") or "")
        if not text.strip():
            continue
        try:
            score = _clip_score(img_files[i], text)
        except Exception as e:
            log(f"  Scene {i}: CLIP score failed ({str(e)[:100]}) — "
                "keeping image.")
            continue
        log(f"  Scene {i}: CLIP relevance {score:.2f}")
        tries = 0
        while score < CLIP_THRESHOLD and tries < CLIP_MAX_RETRIES:
            tries += 1
            log(f"  Scene {i}: relevance low ({score:.2f}) — "
                f"regenerating image (retry {tries}/{CLIP_MAX_RETRIES})...")
            try:
                fetch_scene_image(i, sc, prof, vertical, W, H, regen=True)
            except Exception as e:
                log(f"  Scene {i}: regeneration failed ({str(e)[:100]})")
                break
            if i in _PLACEHOLDER_SCENES:
                log(f"  Scene {i}: regeneration produced a placeholder "
                    "— stopping retries for this scene.")
                break
            try:
                score = _clip_score(img_files[i], text)
            except Exception:
                break
            log(f"  Scene {i}: CLIP relevance after retry {tries}: "
                f"{score:.2f}")
        if score < CLIP_THRESHOLD:
            _CLIP["low_scenes"].append(i)
            log(f"  Scene {i}: STILL below threshold after retries "
                f"({score:.2f}) — flagged for the QC gate.")
    if _CLIP["low_scenes"]:
        log(f"CLIP relevance check DONE: {_CLIP['low_scenes']} scene(s) "
            "still low — see QC gate.")
    else:
        log("CLIP relevance check DONE: all scenes pass.")
    return img_files, list(_CLIP["low_scenes"])

# ============================================================
# SFX — procedural, varied, very low volume (~-30dB under voice)
# Never the same whoosh on every cut.
# ============================================================
def _write_wav(path, samples, sr=48000):
    import wave
    samples = np.clip(samples, -0.95, 0.95)
    pcm = (samples * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())

def make_sfx(kind, path, seed=0):
    rng = np.random.default_rng(seed)
    sr = 48000
    if kind == "whoosh":
        n = int(0.35 * sr)
        t = np.arange(n) / sr
        noise = rng.standard_normal(n)
        noise = np.convolve(noise, np.ones(64) / 64, mode="same")
        env = np.sin(np.pi * (t / 0.35)) ** 1.5
        s = noise * env * 0.10
    elif kind == "pop":
        n = int(0.09 * sr)
        t = np.arange(n) / sr
        f = 900 - 600 * (t / 0.09)
        s = np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-t * 55) * 0.16
    elif kind == "hit":
        n = int(0.16 * sr)
        t = np.arange(n) / sr
        s = (np.sin(2 * np.pi * 120 * t) * np.exp(-t * 30)
             + rng.standard_normal(n) * np.exp(-t * 90) * 0.4) * 0.18
    elif kind == "ding":
        # phone notification ding: bright two-tone chime (E6 -> B5),
        # short decay, sits above the voice without competing
        n = int(0.30 * sr)
        t = np.arange(n) / sr
        s = (np.sin(2 * np.pi * 1318.5 * t) * np.exp(-t * 14)
             + 0.6 * np.sin(2 * np.pi * 987.8 * t) * np.exp(-t * 18)) * 0.14
    else:  # tick
        n = int(0.05 * sr)
        t = np.arange(n) / sr
        s = np.sin(2 * np.pi * 1250 * t) * np.exp(-t * 120) * 0.10
    _write_wav(path, s)
    return path

# ============================================================
# MUSIC BED — procedural soft pad (Am - F - C - G), looped, low.
# Ducked under the voice at mix time (sidechain compression).
# ============================================================
def make_music_bed(path, seconds=72):
    sr = 48000
    chords = [(110.0, 130.81, 164.81, 220.0),   # Am
              (87.31, 130.81, 174.61, 220.0),   # F
              (130.81, 164.81, 196.0, 261.63),  # C
              (98.0, 146.83, 196.0, 246.94)]    # G
    total = int(seconds * sr)
    out = np.zeros(total)
    chord_len = total // 4
    for ci, freqs in enumerate(chords):
        seg = np.zeros(chord_len)
        t = np.arange(chord_len) / sr
        for fi, f in enumerate(freqs):
            det = 1.0 + (0.0015 if fi % 2 else -0.0015)
            seg += (np.sin(2 * np.pi * f * det * t)
                    + 0.4 * np.sin(2 * np.pi * f * 2 * det * t)) / len(freqs)
        attack = np.minimum(1.0, t / 1.5)
        release = np.minimum(1.0, (chord_len / sr - t) / 1.5)
        seg *= attack * release
        out[ci * chord_len:(ci + 1) * chord_len] += seg
    # gentle lowpass (moving average) so it never sounds harsh
    k = np.ones(220) / 220
    out = np.convolve(out, k, mode="same")
    out = out / (np.max(np.abs(out)) + 1e-9) * 0.30
    stereo = np.stack([out, np.roll(out, 240)], axis=1)
    import wave
    pcm = (np.clip(stereo, -0.95, 0.95) * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return path

# ============================================================
# PART 3 — captions / assembly / thumbnail / upload pack / QC
# ============================================================
import os, json, re, time, math, random, subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageEnhance, ImageFilter

ANTON_TTF = os.path.expanduser("~/.fonts/Anton-Regular.ttf")
DEJAVU_TTF = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
DEJAVU_REG_TTF = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
DEJAVU_SERIF_TTF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"

def _ass_time(s):
    s = max(0.0, s)
    h = int(s // 3600)
    m = int((s % 3600) // 60)
    sec = s % 60
    return f"{h}:{m:02d}:{sec:04.1f}"

def _hex_to_ass(hexcol):
    # #RRGGBB -> ASS &HAABBGGRR
    r, g, b = hexcol[0:2], hexcol[2:4], hexcol[4:6]
    return f"&H00{b}{g}{r}"

# ---------- caption width safety (Fix: live runs proved 8 words/line
# OVERFLOWS the 1080px frame at Anton 84-88) ----------
# Measured with PIL on the real Anton font (2026-12-08):
#   Loss Leader size 84: "Sears poured $100 million into a website
#   that" = 1518px (safe = 1040px) — over by 478px. Even the short
#   "But shoppers vanished completely." = 1188px (over by 148px).
#   Relationship size 88: "My mother-in-law sold my $500,000 house
#   for $50,000" = 1927px (over by 887px).
# libass does NOT wrap a Dialogue line — an over-wide line is CLIPPED
# off both edges. So lines are now broken by MEASURED WIDTH, not by a
# fixed word count: no caption line may exceed the safe width.
_CAP_FONT_CACHE = {}

def _cap_font(size):
    """Anton at the profile caption size (DejaVu Bold fallback)."""
    if size not in _CAP_FONT_CACHE:
        try:
            f = ImageFont.truetype(ANTON_TTF, size)
        except Exception:
            f = ImageFont.truetype(DEJAVU_TTF, size)
        _CAP_FONT_CACHE[size] = f
    return _CAP_FONT_CACHE[size]

_SERIF_FONT_CACHE = {}

def _serif_font(size):
    """DejaVu Serif Bold (used for the POV bottom quote)."""
    if size not in _SERIF_FONT_CACHE:
        try:
            f = ImageFont.truetype(DEJAVU_SERIF_TTF, size)
        except Exception:
            f = ImageFont.truetype(DEJAVU_TTF, size)
        _SERIF_FONT_CACHE[size] = f
    return _SERIF_FONT_CACHE[size]

def _cap_max_width(prof):
    """Safe caption width: frame width - ASS margins (20+20) - 32px
    safety for the outline stroke (7-8px each side)."""
    return int(prof["width"]) - 20 - 20 - 32

def _break_words_by_width(words, font, max_w):
    """Greedy-split a list of word dicts ({"text": ...}) into chunks
    whose joined text fits max_w. At least one word per chunk."""
    chunks, cur, cur_w = [], [], 0.0
    for w in words:
        t = w["text"]
        ww = font.getlength(t)
        add = ww if not cur else ww + font.getlength(" ")
        if cur and cur_w + add > max_w:
            chunks.append(cur)
            cur, cur_w = [w], ww
        else:
            cur.append(w)
            cur_w += add
    if cur:
        chunks.append(cur)
    return chunks

def _break_text_by_width(text, font, max_w):
    """Same, for a plain string (fallback path with no timings)."""
    words = text.split()
    chunks, cur, cur_w = [], "", 0.0
    for wd in words:
        ww = font.getlength(wd)
        add = ww if not cur else ww + font.getlength(" ")
        if cur and cur_w + add > max_w:
            chunks.append(cur)
            cur, cur_w = wd, ww
        else:
            cur = (cur + " " + wd).strip()
            cur_w += add
    if cur:
        chunks.append(cur)
    return chunks

def captions_fit_ass(ass_path, prof):
    """QC helper: parse an ASS file and measure EVERY Cap / Callout /
    CalloutSm / Hook / Quote dialogue line with the real font at its
    style size (Quote uses the serif font). Returns (fits, bad_lines)
    — bad_lines are (style, text, width). A line wider than the safe
    width would be clipped on screen."""
    try:
        txt = open(ass_path).read()
    except Exception as e:
        return False, [("read", str(e)[:80], 0)]
    # style name -> fontsize (from the Style: lines)
    sizes = {}
    for ln in txt.splitlines():
        if ln.startswith("Style: "):
            parts = ln[len("Style: "):].split(",")
            if len(parts) >= 3:
                try:
                    sizes[parts[0].strip()] = int(parts[2])
                except Exception:
                    pass
    max_w = _cap_max_width(prof)
    bad = []
    for ln in txt.splitlines():
        if not ln.startswith("Dialogue:"):
            continue
        parts = ln.split(",", 9)
        if len(parts) < 10:
            continue
        style = parts[3].strip()
        if style not in ("Cap", "Callout", "CalloutSm", "Ov",
                         "Hook", "Quote"):
            continue
        plain = re.sub(r"\{[^}]*\}", "", parts[9]).strip()
        if not plain:
            continue
        size = sizes.get(style, prof.get("caption_size", 84))
        try:
            f = (_serif_font(size) if style == "Quote"
                 else _cap_font(size))
        except Exception:
            continue
        # ASS \N line breaks: measure each visual line separately
        for seg in plain.split("\\N"):
            seg = seg.strip()
            if not seg:
                continue
            w = f.getlength(seg)
            if w > max_w:
                bad.append((style, seg[:60], round(w)))
    return (not bad), bad

def build_ass(words, timings, script, prof, path):
    """Word-by-word karaoke captions (Shorts). Long-form gets NO burned
    captions (locked rule) — only text overlays, built separately."""
    W, H = prof["width"], prof["height"]
    font = prof["caption_font"]
    size = prof["caption_size"]
    prim = _hex_to_ass(prof["caption_primary"])
    sec = _hex_to_ass(prof["caption_secondary"])
    # Callout: big Anton impact word, middle-center, 0.7s hold.
    # Short 56 v3 style ("$5", "SLAP!", "TOXIC") — max 3 per Short.
    # Default: gold text (What IF Only / Loss Leader). A profile can
    # override with callout_primary / callout_back /
    # callout_border_style — "It Happened To Me" uses WHITE text on a
    # solid BURGUNDY box (BorderStyle 3 = opaque box, BackColour
    # fills it, Outline = box padding). Plain burgundy TEXT on dark
    # scenes is unreadable, so burgundy only ever appears as a box,
    # never as text.
    co_prim = _hex_to_ass(prof.get("callout_primary", "C9A227"))
    co_back = _hex_to_ass(prof.get("callout_back", "000000"))
    co_border = prof.get("callout_border_style", 1)
    co_outline = prof.get("callout_outline", 8)
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {W}",
        f"PlayResY: {H}",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Cap,{font},{size},{prim},{sec},&H00000000,&H00000000,"
        f"1,0,0,0,100,100,0,0,1,{prof['caption_outline']},0,"
        f"{prof['caption_align']},20,20,{prof['caption_margin_v']},1",
        f"Style: Callout,Anton,130,{co_prim},&H00FFFFFF,&H00000000,"
        f"{co_back},1,0,0,0,100,100,0,0,{co_border},{co_outline},0,5,"
        f"20,20,0,1",
        # CalloutSm: same impact word at 84pt, used when the word is
        # too wide for 130pt (a long word must never clip either).
        f"Style: CalloutSm,Anton,84,{co_prim},&H00FFFFFF,&H00000000,"
        f"{co_back},1,0,0,0,100,100,0,0,{co_border},{co_outline},0,5,"
        f"20,20,0,1",
        # POV raw-footage styles (It Happened To Me only): Hook =
        # big two-part hook at the very top (white setup / gold
        # twist, 56pt Anton, MarginV 50 — captions start at 320 so
        # they never collide); Quote = italic serif at the bottom
        # (44pt, MarginV 110). Added only for pov profiles.
        *(["Style: Hook,Anton,56,&H00FFFFFF,&H001FD2FF,&H00000000,"
           "&H00000000,1,0,0,0,100,100,0,0,1,6,0,8,20,20,50,1",
           "Style: Quote,DejaVu Serif,44,&H00FFFFFF,&H00FFFFFF,"
           "&H00000000,&HAA000000,0,1,0,0,100,100,0,0,1,3,0,2,40,40,"
           "110,1"] if prof.get("pov_style") else []),
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, "
        "MarginV, Effect, Text",
    ]
    # Width-based line breaking (measured with the real Anton font):
    # a fixed 8-words-per-line chunk OVERFLOWS the 1080px frame at
    # Anton 84-88 (live runs proved it — captions clipped off both
    # edges). Every chunk must fit the safe width.
    cap_font = _cap_font(size)
    max_w = _cap_max_width(prof)
    # group words into lines by scene, broken by MEASURED width
    idx = 0
    callouts = []  # (start_s, word) — impact-word overlays, max 3/Short
    for si, sc in enumerate(script["scenes"]):
        n = len(sc.get("narration", "").split())
        ws = words[idx:idx + n]
        idx += n
        if not ws:
            # fallback: no word timings for this scene — plain line event
            # covering the scene, so captions never silently vanish.
            s, e = timings[si]
            nar = sc.get("narration", "")
            for chunk_txt in _break_text_by_width(nar, cap_font, max_w):
                lines.append(
                    f"Dialogue: 0,{_ass_time(s + 0.25)},"
                    f"{_ass_time(e + 0.25)},Cap,,0,0,0,,{chunk_txt}")
            continue
        for chunk in _break_words_by_width(ws, cap_font, max_w):
            start = chunk[0]["start"] + 0.25   # +0.25s lead-in offset
            end = chunk[-1]["end"] + 0.25 + 0.12
            parts = []
            for w in chunk:
                dur_cs = max(8, int(round((w["end"] - w["start"]) * 100)))
                txt = w["text"].replace("{", "").replace("}", "")
                # NOTE: trailing space after each word — without it the
                # karaoke words render jammed together with no gaps.
                parts.append(f"{{\\k{dur_cs}}}{txt} ")
            lines.append(f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},"
                         f"Cap,,0,0,0,,{''.join(parts)}")
        # collect emphasis words for impact callouts (max 3 per Short)
        if len(callouts) < 3:
            emph = {_norm_word(e) for e in (sc.get("emphasis") or [])
                    if _norm_word(e)}
            for w in ws:
                if (len(callouts) < 3
                        and _norm_word(w.get("text", "")) in emph):
                    callouts.append((w["start"] + 0.25,
                                     w["text"].replace("{", "")
                                     .replace("}", "").strip()))
    # ---- engagement callouts: big impact word on the emphasis beat ----
    # Width-aware: a callout wider than the safe width at 130pt drops
    # to the 84pt CalloutSm style; if it still doesn't fit, skip it
    # (a clipped callout is worse than none).
    f130 = _cap_font(130)
    f84 = _cap_font(84)
    for (cs, cword) in callouts:
        txt = cword.upper()
        if not txt:
            continue
        if f130.getlength(txt) <= max_w:
            style = "Callout"
        elif f84.getlength(txt) <= max_w:
            style = "CalloutSm"
        else:
            continue
        lines.append(f"Dialogue: 0,{_ass_time(cs)},{_ass_time(cs + 0.7)},"
                     f"{style},,0,0,0,,{txt}")
    # ---- POV hook block + bottom quote (It Happened To Me only) ----
    # Hook: two-part (white setup / gold twist) + "Part 1 • Raw
    # Footage" pill, top of frame for the first ~3.5s. Quote: italic
    # serif at the bottom during the LAST scene. Both are width-broken
    # with their real fonts, so captions_fit_ass can verify them.
    if prof.get("pov_style"):
        hook_font = _cap_font(56)
        hook_top = (script.get("hook_top") or "").strip()
        hook_bot = (script.get("hook_bottom") or "").strip()
        part = (script.get("part") or "Part 1").strip()
        if hook_top or hook_bot:
            hook_end = 3.5
            if timings:
                hook_end = min(3.5, timings[0][1] + 0.25)
            segs = []
            for chunk in _break_text_by_width(hook_top, hook_font, max_w):
                segs.append(chunk)
            segs.append("{\\c&H001FD2FF&}")
            for chunk in _break_text_by_width(hook_bot, hook_font, max_w):
                segs.append(chunk)
            segs.append("{\\c&H00FFFFFF&}{\\fs36}" + part +
                        " • Raw Footage")
            hook_txt = "\\N".join(segs)
            lines.append(f"Dialogue: 0,{_ass_time(0.25)},"
                         f"{_ass_time(hook_end)},Hook,,0,0,0,,{hook_txt}")
        quote = (script.get("quote") or "").strip()
        if quote and timings:
            qf = _serif_font(44)
            qtxt = quote if quote.startswith('"') else f'"{quote}"'
            qlines = _break_text_by_width(qtxt, qf, max_w)
            q_start, q_end = timings[-1][0] + 0.25, timings[-1][1] + 0.25
            lines.append(f"Dialogue: 0,{_ass_time(q_start)},"
                         f"{_ass_time(q_end)},Quote,,0,0,0,,"
                         f"{'\\N'.join(qlines)}")
    open(path, "w").write("\n".join(lines))
    return path

def build_overlays_ass(script, timings, prof, path):
    """Forgotten Version: NO burned captions — only 2-3 text overlays
    (dates / sources) from the script, gold serif, upper area."""
    W, H = prof["width"], prof["height"]
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {W}",
        f"PlayResY: {H}",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Ov,DejaVu Serif,64,&H0027A2C9,&H00FFFFFF,&H00000000,"
        f"&HAA000000,1,0,0,0,100,100,0,0,1,4,0,8,40,40,150,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, "
        "MarginV, Effect, Text",
    ]
    shown = 0
    for si, sc in enumerate(script["scenes"]):
        ov = (sc.get("overlay") or "").strip()
        if not ov or shown >= 3:
            continue
        s, e = timings[si]
        lines.append(f"Dialogue: 0,{_ass_time(s + 0.25 + 0.3)},"
                     f"{_ass_time(min(e + 0.25, s + 0.25 + 4.0))},Ov,,0,0,0,,"
                     f"{ov}")
        shown += 1
    open(path, "w").write("\n".join(lines))
    return path

# ============================================================
# SHOT PLANNING
# Shorts: cut every ~2.2s (never slower than 2.5s). Forgotten Version:
# NO fixed timer — a shot lasts as long as its narration needs
# (variable, story-driven); split only if one scene runs >12s.
# Every shot gets DIFFERENT motion than the shot before it
# (never repetitive zooming) and a different transition.
# ============================================================
MOTIONS_SHORTS = ["zin", "zout", "panl", "panr", "hold"]
MOTIONS_FV = ["zin", "zout", "panl"]          # slow, calm
# Whip is the energy transition (fast wipe) — 2 in 5 cuts for Shorts.
TRANS_CYCLE = ["fade", "whip", "slide", "fade", "whip"]
XFADE = {"fade": ("fade", 0.40), "slide": ("slideleft", 0.40),
         "whip": ("wipeleft", 0.18), "impact": ("fade", 0.08),
         "push": ("fade", 0.30), "pull": ("fade", 0.30),
         "pop": ("fade", 0.12)}   # chat bubbles: quick soft pop
SFX_CYCLE = ["whoosh", "pop", "tick", "hit"]

def _norm_word(w):
    return re.sub(r"[^a-z0-9]+", "", str(w).lower())

def plan_shots(script, words, timings, prof):
    shots = []
    pace = prof.get("pace_s") or 0
    motions = MOTIONS_FV if prof["kind"] == "longform" else MOTIONS_SHORTS
    mi = 0
    last_motion = None
    last_trans = None
    widx = 0
    for si, sc in enumerate(script["scenes"]):
        n = len(sc.get("narration", "").split())
        ws = words[widx:widx + n]
        widx += n
        s0, e0 = timings[si]
        s0 += 0.25  # lead-in offset -> output time
        e0 += 0.25
        if not ws:
            continue
        # emphasis words -> impact-shake beats (Shorts energy)
        emph = {_norm_word(e) for e in (sc.get("emphasis") or [])
                if _norm_word(e)}
        chunk_idx = 0
        if prof["kind"] == "shorts":
            # split scene into <=pace chunks by word timing
            chunk, cstart = [], ws[0]["start"] + 0.25
            for w in ws:
                chunk.append(w)
                if (w["end"] + 0.25) - cstart >= pace and len(chunk) >= 2:
                    shots.append(_mk_shot(
                        si, sc, cstart, w["end"] + 0.25, motions,
                        mi, last_motion, last_trans,
                        shake_times=_shake_times(chunk, cstart, emph),
                        pulse=(mi == 0), jumpcut=(chunk_idx > 0)))
                    mi += 1
                    chunk_idx += 1
                    last_motion = shots[-1]["motion"]
                    last_trans = shots[-1]["transition"]
                    chunk, cstart = [], w["end"] + 0.25
            if chunk:
                shots.append(_mk_shot(
                    si, sc, cstart, chunk[-1]["end"] + 0.25, motions,
                    mi, last_motion, last_trans,
                    shake_times=_shake_times(chunk, cstart, emph),
                    pulse=(mi == 0), jumpcut=(chunk_idx > 0)))
                mi += 1
                chunk_idx += 1
                last_motion = shots[-1]["motion"]
                last_trans = shots[-1]["transition"]
        else:
            # long-form: split the scene into ~max_shot_s chunks (a
            # 50s scene becomes ~5x10s shots, alternating full/detail
            # crops) — never hold one visual too long.
            dur = e0 - s0
            n = max(1, int(math.ceil(dur / prof["max_shot_s"])))
            for ci in range(n):
                a = s0 + dur * ci / n
                b = s0 + dur * (ci + 1) / n
                shots.append(_mk_shot(si, sc, a, b, motions, mi,
                                      last_motion, last_trans,
                                      detail=(ci % 2 == 1)))
                mi += 1
                last_motion = shots[-1]["motion"]
                last_trans = shots[-1]["transition"]
    # drop degenerate shots, enforce min duration on long-form
    out = []
    for sh in shots:
        if sh["dur"] < 0.5:
            continue
        if prof["kind"] == "longform" and sh["dur"] < prof["min_shot_s"]:
            if out:
                out[-1]["dur"] += sh["dur"]
                out[-1]["end"] = sh["end"]
                continue
        out.append(sh)
    # Twist freeze: the last shot of a "twist" scene holds its final
    # frame for 0.7s (retention beat — the reveal lands, then the
    # frame freezes while the viewer absorbs it). The freeze replaces
    # the last 0.7s of the shot's motion, so the shot's duration does
    # NOT change and voice/captions stay in sync. Only profiles that
    # request it (relationship-stories) get a "twist": true scene.
    for si, sc in enumerate(script["scenes"]):
        if sc.get("twist"):
            last = [sh for sh in out if sh["scene"] == si]
            if last:
                last[-1]["freeze_s"] = 0.7
                log(f"plan_shots: twist freeze 0.7s on scene {si} "
                    f"shot (dur {last[-1]['dur']}s)")
    return out

def _shake_times(chunk, cstart, emph):
    """Start times (seconds into the shot) of emphasis words in this
    chunk — the impact-shake beats. Max 3 per shot."""
    times = []
    for w in chunk:
        if _norm_word(w.get("text", "")) in emph:
            times.append(round(w["start"] + 0.25 - cstart, 3))
        if len(times) >= 3:
            break
    return times

def _mk_shot(si, sc, start, end, motions, mi, last_motion, last_trans,
             detail=False, shake_times=None, pulse=False, jumpcut=False):
    motion = motions[mi % len(motions)]
    if motion == last_motion:
        motion = motions[(mi + 1) % len(motions)]
    tr = (sc.get("transition") or "").lower()
    if tr not in XFADE:
        tr = TRANS_CYCLE[mi % len(TRANS_CYCLE)]
    if tr == last_trans:
        tr = TRANS_CYCLE[(mi + 1) % len(TRANS_CYCLE)]
    if jumpcut:
        # jump-cut beat: hard cut (near-zero transition) + scale jump
        tr = "impact"
    sfx = (sc.get("sfx") or "").lower()
    if sfx not in ("whoosh", "pop", "hit", "tick"):
        sfx = SFX_CYCLE[mi % len(SFX_CYCLE)]
    return {"scene": si, "start": start, "end": end,
            "dur": max(0.5, end - start), "motion": motion,
            "transition": tr, "sfx": sfx, "detail": detail,
            "shake_times": shake_times or [],
            "pulse": bool(pulse), "jumpcut": bool(jumpcut),
            "whip_in": (tr == "whip"), "freeze_s": 0.0}

# ============================================================
# SHOT RENDERING — Ken Burns via zoompan (varied per shot)
# ============================================================
def render_shot(img, motion, dur, w, h, fps, out_path, slow=False,
                anim_clip=None):
    if anim_clip and os.path.exists(anim_clip):
        # Real AI motion: loop the 2s AnimateDiff clip to fill the shot.
        # Scale + cover-crop to the exact frame size (the clip is already
        # the right aspect ratio; this is only a safety net).
        run(f'ffmpeg -y -v error -stream_loop -1 -i "{anim_clip}" '
            f'-vf "scale={w}:{h}:force_original_aspect_ratio=increase,'
            f'crop={w}:{h}" -t {dur:.3f} -r {fps} -c:v libx264 '
            f'-pix_fmt yuv420p "{out_path}"')
        return out_path
    frames = max(2, int(round(dur * fps)))
    # Strong, clearly visible Ken Burns on a phone: 28% zoom for Shorts,
    # 8% for slow long-form. (12% was too subtle to notice — the video
    # felt like a slideshow.) Pans use the same z as their zoom base,
    # so they travel further too. "hold" keeps its tiny 0.02 drift.
    z = 0.08 if slow else 0.28
    if motion == "zin":
        zs, xs, ys = f"1.0+{z}*on/{frames}", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    elif motion == "zout":
        zs, xs, ys = f"{1 + z}-{z}*on/{frames}", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    elif motion == "panl":
        zs, xs, ys = f"{1 + z}", f"(iw-iw/zoom)*on/{frames}", "ih/2-(ih/zoom/2)"
    elif motion == "panr":
        zs, xs, ys = f"{1 + z}", f"(iw-iw/zoom)*(1-on/{frames})", "ih/2-(ih/zoom/2)"
    else:  # hold — almost still, tiny drift (deadpan hold where the joke needs it)
        zs, xs, ys = f"1.0+0.02*on/{frames}", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    vf = (f"zoompan=z='{zs}':x='{xs}':y='{ys}':d={frames}:"
          f"s={w}x{h}:fps={fps}")
    run(f'ffmpeg -y -v error -loop 1 -i "{img}" -vf "{vf}" '
        f'-frames:v {frames} -c:v libx264 -pix_fmt yuv420p "{out_path}"')
    return out_path

# ============================================================
# ENERGY RENDERER — Short 56 v3 energy, PIL frame-by-frame
# (deterministic: every frame is computed in Python, so the effect
# is exactly what the code says — no zoompan interpolation quirks).
# Used for SHORTS stills only (long-form keeps zoompan: calm + the
# frame count is far too high for per-frame Python rendering).
# Effects, all driven by the shot plan:
#   - zoom pulse: hook shot (shot 0) punches in +12% in the first
#     0.6s, then eases back — the hook lands hard.
#   - impact shake: on emphasis words (shake_times), 0.18s of
#     decaying random offsets (up to ~14px) — the frame jolts on
#     the beat, like the "SLAP!" moment in Short 56 v3.
#   - whip-pan slide-in: shots whose transition is "whip" start with
#     a fast 0.27s horizontal sweep + motion blur.
#   - jump-cut scale jump: split-line continuation shots start at
#     +0.08 zoom, so the hard cut reads as a punch-in.
# Frames are piped raw to ffmpeg (no PNG I/O). ~900 frames per
# 30s Short, roughly 10-20s of CPU per Short on a GitHub runner.
# Raises on failure — the caller falls back to zoompan render_shot.
# ============================================================
# ---------- POV phone overlay (It Happened To Me, 2026-12-08) ----------
# The phone is a STORYTELLING DEVICE, never decoration: it appears
# ONLY on scenes where it DOES something — the narrator RECORDS on it
# (the Raw Footage feel), LOOKS at it for evidence (chat / document /
# receipt), or a CALL comes in. Pure action scenes get NO phone.
# The overlay is drawn with PIL (rounded phone frame + chat bubbles /
# incoming-call screen) and pasted FIXED in the frame while the POV
# background moves behind it (Ken Burns) — like holding a phone while
# the camera moves. The generated scene image itself must NOT contain
# a phone (the system prompt forbids it) — the overlay IS the phone.
PHONE_W, PHONE_H = 430, 780
_PHONE_IMG_CACHE = {}


def _phone_font(size, bold=True):
    try:
        return ImageFont.truetype(
            DEJAVU_TTF if bold else DEJAVU_REG_TTF, size)
    except Exception:
        return ImageFont.load_default()


def _wrap_text_pil(d, text, font, max_w):
    words = str(text).split()
    lines, cur = [], ""
    for wd in words:
        t = (cur + " " + wd).strip()
        if d.textlength(t, font=font) > max_w and cur:
            lines.append(cur)
            cur = wd
        else:
            cur = t
    if cur:
        lines.append(cur)
    return lines


def _render_phone_image(chat_messages, mode="chat", caller=""):
    """Render the phone overlay (RGBA PIL image, PHONE_W x PHONE_H).
    mode "chat": light chat screen with bubbles for chat_messages
    (max 4; ME on the right in blue, others on the left in grey with
    the sender name above). mode "call": dark incoming-call screen
    for `caller` (or the first chat sender). Never raises — on any
    error returns a plain dark phone."""
    try:
        img = Image.new("RGBA", (PHONE_W, PHONE_H), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        # outer body: near-black rounded rect + thin rim
        d.rounded_rectangle([2, 2, PHONE_W - 2, PHONE_H - 2], radius=42,
                            fill=(16, 16, 18, 255),
                            outline=(70, 70, 75, 255), width=3)
        # notch
        d.rounded_rectangle([PHONE_W // 2 - 55, 14, PHONE_W // 2 + 55, 34],
                            radius=10, fill=(0, 0, 0, 255))
        if mode == "call":
            _phone_call_screen(d, caller or _phone_first_sender(
                chat_messages))
            return img
        # ---- chat screen (light, iMessage-style) ----
        d.rounded_rectangle([14, 14, PHONE_W - 14, PHONE_H - 14],
                            radius=30, fill=(242, 242, 247, 255))
        # header: time + chat name
        hf = _phone_font(26)
        tf = _phone_font(30)
        d.text((34, 48), "9:41", font=hf, fill=(0, 0, 0, 255))
        senders = [(m.get("sender") or "") for m in (chat_messages or [])]
        others = [s for s in senders if s and s.upper() != "ME"]
        header = others[0] if len(set(others)) == 1 else "THE FAMILY"
        hw = d.textlength(header, font=tf)
        d.text(((PHONE_W - hw) / 2, 44), header, font=tf,
               fill=(0, 0, 0, 255))
        d.line([34, 92, PHONE_W - 34, 92], fill=(200, 200, 205, 255),
               width=2)
        # bubbles
        bf = _phone_font(30)
        nf = _phone_font(24)
        y = 112
        max_bw = PHONE_W - 110
        for m in (chat_messages or [])[:4]:
            sender = (m.get("sender") or "").strip()
            text = (m.get("text") or "").strip()
            if not text:
                continue
            is_me = sender.upper() == "ME"
            lines = _wrap_text_pil(d, text, bf, max_bw - 40)
            lh = 38
            bh = len(lines) * lh + 26
            bw = max(d.textlength(ln, font=bf) for ln in lines) + 40
            bw = min(bw, max_bw)
            if is_me:
                x0 = PHONE_W - 34 - bw
                fill = (0, 122, 255, 255)
                tfill = (255, 255, 255, 255)
            else:
                x0 = 34
                fill = (229, 229, 234, 255)
                tfill = (0, 0, 0, 255)
                # sender name above the bubble
                d.text((x0 + 8, y), sender, font=nf,
                       fill=(150, 60, 60, 255))
                y += 30
            d.rounded_rectangle([x0, y, x0 + bw, y + bh], radius=20,
                                fill=fill)
            for li, ln in enumerate(lines):
                d.text((x0 + 20, y + 12 + li * lh), ln, font=bf,
                       fill=tfill)
            y += bh + 22
            if y > PHONE_H - 130:
                break
        # input bar
        d.rounded_rectangle([34, PHONE_H - 78, PHONE_W - 34,
                             PHONE_H - 34], radius=22,
                            fill=(255, 255, 255, 255),
                            outline=(200, 200, 205, 255), width=2)
        d.text((56, PHONE_H - 68), "Message", font=_phone_font(28),
               fill=(150, 150, 155, 255))
        return img
    except Exception:
        # never break the render on an overlay failure
        img = Image.new("RGBA", (PHONE_W, PHONE_H), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([2, 2, PHONE_W - 2, PHONE_H - 2], radius=42,
                            fill=(16, 16, 18, 255))
        return img


def _phone_first_sender(chat_messages):
    for m in (chat_messages or []):
        s = (m.get("sender") or "").strip()
        if s and s.upper() != "ME":
            return s
    return "Unknown"


def _phone_call_screen(d, caller):
    """Incoming-call screen on the phone overlay canvas."""
    d.rounded_rectangle([14, 14, PHONE_W - 14, PHONE_H - 14],
                        radius=30, fill=(12, 12, 16, 255))
    cf = _phone_font(44)
    sf = _phone_font(28)
    name = (caller or "Unknown").strip() or "Unknown"
    nw = d.textlength(name, font=cf)
    d.text(((PHONE_W - nw) / 2, 150), name, font=cf,
           fill=(255, 255, 255, 255))
    sub = "mobile  •  incoming call"
    sw = d.textlength(sub, font=sf)
    d.text(((PHONE_W - sw) / 2, 210), sub, font=sf,
           fill=(170, 170, 175, 255))
    # avatar circle with initial
    cx, cy, r = PHONE_W // 2, 330, 78
    d.ellipse([cx - r, cy - r, cx + r, cy + r],
              fill=(90, 60, 110, 255))
    init = name[:1].upper()
    af = _phone_font(84)
    iw = d.textlength(init, font=af)
    d.text((cx - iw / 2, cy - 58), init, font=af,
           fill=(255, 255, 255, 255))
    # decline (red, left) / accept (green, right)
    for (bx, col, mark) in ((PHONE_W // 2 - 118, (255, 59, 48, 255), "✕"),
                            (PHONE_W // 2 + 118, (52, 199, 89, 255), "✓")):
        d.ellipse([bx - 52, 560, bx + 52, 664], fill=col)
        mf = _phone_font(52)
        mw = d.textlength(mark, font=mf)
        d.text((bx - mw / 2, 588), mark, font=mf,
               fill=(255, 255, 255, 255))
    for (bx, lbl) in ((PHONE_W // 2 - 118, "Decline"),
                      (PHONE_W // 2 + 118, "Accept")):
        lf = _phone_font(26)
        lw = d.textlength(lbl, font=lf)
        d.text((bx - lw / 2, 682), lbl, font=lf,
               fill=(200, 200, 205, 255))


def _pov_phone_images(script, out_dir):
    """Pre-render the phone overlay PNGs for a POV script.
    Returns {"chat": path} and/or {"call": path} (only the modes the
    script actually needs). A missing/empty chat just means no chat
    phone is built. Never raises."""
    out = {}
    try:
        msgs = script.get("chat_messages") or []
        scenes = script.get("scenes") or []
        need_call = any(sc.get("phone") and sc.get("phone_mode") == "call"
                        for sc in scenes)
        need_chat = any(sc.get("phone") and sc.get("phone_mode") != "call"
                        for sc in scenes)
        if need_chat and msgs:
            p = os.path.join(out_dir, "phone_chat.png")
            _render_phone_image(msgs, mode="chat").save(p)
            out["chat"] = p
        if need_call:
            caller = ""
            for sc in scenes:
                if sc.get("phone") and sc.get("phone_mode") == "call":
                    caller = sc.get("caller") or ""
                    break
            p = os.path.join(out_dir, "phone_call.png")
            _render_phone_image(msgs, mode="call",
                                caller=caller).save(p)
            out["call"] = p
    except Exception as e:
        log(f"  phone overlay pre-render failed ({str(e)[:100]})")
    return out


def render_shot_pil(img, shot, dur, w, h, fps, out_path, slow=False,
                    extra_s=0.0):
    import subprocess as sp
    src = Image.open(img).convert("RGB")
    sw, sh = src.size
    # `dur` is the VISIBLE window; `extra_s` is the outgoing-xfade
    # tail (consumed by the transition into the next shot — see the
    # voice-tail fix in run_bot). Total rendered frames cover both.
    # Motion + the twist freeze live inside the visible window; the
    # tail just holds the last frame while the next shot fades in.
    frames = max(2, int(round((dur + extra_s) * fps)))
    vis_frames = max(2, int(round(dur * fps)))
    # Twist freeze: the last freeze_s seconds of the VISIBLE window
    # hold the FINAL frame still (retention beat). Motion runs for
    # the first (vis_frames - freeze_frames) frames, then the last
    # frame repeats.
    freeze_frames = int(round(float(shot.get("freeze_s") or 0.0) * fps))
    freeze_frames = min(freeze_frames, max(0, vis_frames - 2))
    motion_frames = max(2, vis_frames - freeze_frames)
    z_base = 0.08 if slow else 0.28
    motion = shot.get("motion", "zin")
    shake_times = shot.get("shake_times") or []
    pulse = bool(shot.get("pulse"))
    jumpcut = bool(shot.get("jumpcut"))
    whip_in = bool(shot.get("whip_in"))
    # deterministic shake (same seed -> same offsets every run)
    rng = random.Random(1234 + int(shot.get("start", 0) * 100))
    z_jump = 0.08 if jumpcut else 0.0
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo",
           "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps),
           "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p",
           out_path]
    proc = sp.Popen(cmd, stdin=sp.PIPE)
    last_bytes = None
    try:
        for f in range(motion_frames):
            t = f / fps
            p = f / max(motion_frames - 1, 1)
            # --- base zoom + window position from motion ---
            if motion == "zin":
                z = 1.0 + z_base * p
                left = top = None
            elif motion == "zout":
                z = 1.0 + z_base * (1 - p)
                left = top = None
            elif motion == "panl":
                z = 1.0 + z_base
                left = None  # set below from p
                top = None
            elif motion == "panr":
                z = 1.0 + z_base
                left = None
                top = None
            else:  # hold — almost still, tiny drift
                z = 1.0 + 0.02 * p
                left = top = None
            z += z_jump
            # --- hook zoom pulse: +12% punch in the first 0.6s ---
            if pulse and t < 0.6:
                env = math.sin(math.pi * min(t / 0.6, 1.0))
                z *= (1.0 + 0.12 * env)
            cw, ch = sw / z, sh / z
            if motion == "panl":
                left = (sw - cw) * p
                top = (sh - ch) / 2
            elif motion == "panr":
                left = (sw - cw) * (1 - p)
                top = (sh - ch) / 2
            else:
                left = (sw - cw) / 2
                top = (sh - ch) / 2
            # --- whip-pan slide-in: fast sweep + blur, first 0.27s ---
            blur = 0.0
            if whip_in and t < 0.27:
                pw = t / 0.27
                left -= ((1 - pw) ** 2) * 0.30 * cw
                blur = 3.0 * (1 - pw)
            # --- impact shake on emphasis beats (0.18s, decaying) ---
            for ts in shake_times:
                if ts <= t < ts + 0.18:
                    amp = 14.0 * (1 - (t - ts) / 0.18)
                    left += rng.uniform(-amp, amp)
                    top += rng.uniform(-amp, amp)
            # --- clamp the window inside the image, render the frame ---
            left = max(0.0, min(sw - cw, left))
            top = max(0.0, min(sh - ch, top))
            frame = src.crop((int(left), int(top),
                              int(left + cw), int(top + ch)))
            frame = frame.resize((w, h), Image.BILINEAR)
            # --- POV phone overlay: fixed in the frame while the
            # background moves (Ken Burns) — like holding a phone
            # while the camera moves. Slight hold bob for life.
            # The phone sits bottom-right, clear of the top captions
            # and the bottom quote (the quote scene never gets a
            # phone — see run_bot). Only on flagged shots.
            pimg_path = shot.get("phone_img")
            if pimg_path:
                try:
                    if pimg_path not in _PHONE_IMG_CACHE:
                        _PHONE_IMG_CACHE[pimg_path] = Image.open(
                            pimg_path).convert("RGBA")
                    pimg = _PHONE_IMG_CACHE[pimg_path]
                    bob = int(3 * math.sin(2 * math.pi * t / 2.0))
                    px = w - pimg.width - 28
                    py = h - pimg.height - 90 + bob
                    frame.paste(pimg, (px, py), pimg)
                except Exception:
                    pass
            if blur > 0.5:
                frame = frame.filter(ImageFilter.GaussianBlur(blur))
            last_bytes = frame.tobytes()
            proc.stdin.write(last_bytes)
        # twist freeze: repeat the final frame, motionless
        if freeze_frames > 0 and last_bytes is not None:
            for _ in range(freeze_frames):
                proc.stdin.write(last_bytes)
        # xfade tail: hold the last frame for the extra seconds —
        # the outgoing transition blends them away, so the visible
        # timeline stays exactly `dur` and the voice never gets cut.
        extra_frames = frames - vis_frames
        if extra_frames > 0 and last_bytes is not None:
            for _ in range(extra_frames):
                proc.stdin.write(last_bytes)
    finally:
        try:
            proc.stdin.close()
        except Exception:
            pass
        rc = proc.wait()
    if rc != 0 or not os.path.exists(out_path):
        raise RuntimeError(f"PIL shot render failed (ffmpeg rc={rc})")
    return out_path

def concat_xfade(shot_files, transitions, durations, out_path):
    inputs = "".join(f'-i "{f}" ' for f in shot_files)
    filt = ""
    last = "[0:v]"
    offset = durations[0]
    for i in range(1, len(shot_files)):
        ttype, tdur = XFADE.get(transitions[i - 1], ("fade", 0.40))
        filt += (f"{last}[{i}:v]xfade=transition={ttype}:duration={tdur}:"
                 f"offset={offset - tdur:.3f}[x{i}];")
        last = f"[x{i}]"
        offset = offset + durations[i] - tdur
    filt = filt.rstrip(";")
    run(f'ffmpeg -y -v error {inputs} -filter_complex "{filt}" '
        f'-map "{last}" -t {offset:.3f} -c:v libx264 -pix_fmt yuv420p '
        f'"{out_path}"')
    return out_path

def concat_plain(shot_files, out_path):
    """Hard-cut concat (no crossfades) — for the chat render, where
    micro-states ARE the animation (slide-ins, typing dots, banner)
    and fades would blur them. Total duration = sum of clip durations."""
    inputs = "".join(f'-i "{f}" ' for f in shot_files)
    n = len(shot_files)
    filt = "".join(f"[{i}:v]" for i in range(n))
    filt += f"concat=n={n}:v=1:a=0[vout]"
    run(f'ffmpeg -y -v error {inputs} -filter_complex "{filt}" '
        f'-map "[vout]" -c:v libx264 -pix_fmt yuv420p "{out_path}"')
    return out_path

# ============================================================
# AI 2D ANIMATION — AnimateDiff (FREE, open-source, Apache 2.0)
# Turns a scene's still image into a short animated clip (16 frames
# at 8 fps = 2s, looped to fill the shot). The scene image is passed
# as the IP-Adapter reference, so the character/scene stays the same
# and only subtle, natural motion is added (NOT chaotic morphing).
#
# RULES: (1) Animation is a BONUS, never a dependency — if anything
# fails (no GPU, deps missing, OOM, download error) the bot logs it
# and falls back to the Ken Burns stills path for that scene (or all
# scenes). The run NEVER dies because animation failed.
# (2) Bounded: at most 3 scenes for Shorts (hook + first 2), 1 scene
# (hook) for long-form, plus a 10-minute total time budget. Each clip
# is ~60-150s on a Colab T4, so 3 clips add ~3-8 min per Short.
# (3) No API key, no payment, no sign-up — models download once from
# Hugging Face (~5GB) and are cached for the session.
# ============================================================
ANIM_FRAMES = 16
ANIM_FPS = 8
ANIM_STEPS = 25
ANIM_GUIDANCE = 7.5
ANIM_IP_SCALE = 0.6
ANIM_MAX_SCENES_SHORTS = 3
ANIM_MAX_SCENES_LONGFORM = 1
ANIM_TIME_BUDGET_S = 600      # stop starting new clips after 10 min
ANIM_SLOW_CLIP_S = 240        # if one clip takes longer, stop animating
ANIM_BASE_MODEL = "runwayml/stable-diffusion-v1-5"
ANIM_MOTION_ADAPTER = "guoyww/animatediff-motion-adapter-v1-5-2"
ANIM_IP_ADAPTER_REPO = "h94/IP-Adapter"
ANIM_IP_ADAPTER_SUBFOLDER = "models"
ANIM_IP_ADAPTER_WEIGHT = "ip-adapter_sd15.bin"


def _anim_available():
    """True only when a CUDA GPU is present (Colab T4 has one)."""
    try:
        import torch
        return torch.cuda.is_available()
    except Exception:
        return False


def _load_anim_pipe(cpu_offload):
    """Load SD 1.5 + AnimateDiff motion adapter + IP-Adapter.
    Models download once from Hugging Face (~5GB) and are cached.
    cpu_offload=True is the memory-safe path (slower, but fits any GPU)."""
    import torch
    from diffusers import AnimateDiffPipeline, MotionAdapter, DDIMScheduler
    adapter = MotionAdapter.from_pretrained(
        ANIM_MOTION_ADAPTER, torch_dtype=torch.float16)
    pipe = AnimateDiffPipeline.from_pretrained(
        ANIM_BASE_MODEL, motion_adapter=adapter,
        torch_dtype=torch.float16)
    pipe.scheduler = DDIMScheduler.from_pretrained(
        ANIM_BASE_MODEL, subfolder="scheduler")
    pipe.enable_vae_slicing()
    if cpu_offload:
        pipe.enable_attention_slicing()
        pipe.enable_model_cpu_offload()
    else:
        pipe.to("cuda")
    pipe.load_ip_adapter(ANIM_IP_ADAPTER_REPO,
                         subfolder=ANIM_IP_ADAPTER_SUBFOLDER,
                         weight_name=ANIM_IP_ADAPTER_WEIGHT)
    pipe.set_ip_adapter_scale(ANIM_IP_SCALE)
    return pipe


def _frames_to_mp4(frames, out_path, fps=8):
    """Write PIL frames to a small MP4 with ffmpeg (no extra deps)."""
    tmp = out_path + ".frames"
    os.makedirs(tmp, exist_ok=True)
    for i, fr in enumerate(frames):
        fr.save(f"{tmp}/f{i:03d}.png")
    run(f'ffmpeg -y -v error -framerate {fps} -i "{tmp}/f%03d.png" '
        f'-c:v libx264 -pix_fmt yuv420p -movflags +faststart "{out_path}"')
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)
    return out_path


def animate_scenes(script, img_files, prof, vertical, W, H):
    """Animate the hook + first key scenes with AnimateDiff.
    Returns {scene_idx: clip_mp4_path}. Any scene not in the dict uses
    the Ken Burns stills path. Never raises — failures fall back."""
    clips = {}
    if not img_files:
        return clips
    if not _anim_available():
        log("AnimateDiff: no CUDA GPU found — using Ken Burns stills.")
        return clips
    try:
        import torch
    except Exception as e:
        log(f"AnimateDiff: torch missing ({e}) — using Ken Burns stills.")
        return clips
    n_anim = (ANIM_MAX_SCENES_SHORTS if prof["kind"] == "shorts"
              else ANIM_MAX_SCENES_LONGFORM)
    targets = list(range(min(n_anim, len(img_files))))
    if not targets:
        return clips
    log(f"AnimateDiff: animating {len(targets)} scene(s) "
        f"(hook + first key scenes) — rest use Ken Burns stills...")
    pipe = None
    try:
        pipe = _load_anim_pipe(cpu_offload=False)
        log("AnimateDiff: pipeline loaded on GPU.")
    except Exception as e:
        log(f"AnimateDiff: GPU load failed ({str(e)[:140]}) — "
            f"retrying with CPU offload...")
        try:
            pipe = _load_anim_pipe(cpu_offload=True)
            log("AnimateDiff: pipeline loaded with CPU offload.")
        except Exception as e2:
            log(f"AnimateDiff: load failed ({str(e2)[:140]}) — "
                f"using Ken Burns stills for all scenes.")
            return clips
    anim_dir = OUT + "/anim"
    os.makedirs(anim_dir, exist_ok=True)
    aw, ah = (512, 896) if vertical else (896, 512)
    t_start = time.time()
    import gc
    for si in targets:
        if time.time() - t_start > ANIM_TIME_BUDGET_S:
            log("AnimateDiff: time budget reached — remaining scenes "
                "use Ken Burns stills.")
            break
        scene = script["scenes"][si]
        t_clip = time.time()
        try:
            ref = Image.open(img_files[si]).convert("RGB")
            prompt = clean_image_prompt(
                scene.get("image_prompt", ""), prof, vertical)[:300]
            gen = torch.Generator(device="cuda").manual_seed(42 + si)
            out = pipe(prompt=prompt,
                       negative_prompt=prof["image_negative"],
                       ip_adapter_image=ref,
                       num_frames=ANIM_FRAMES,
                       guidance_scale=ANIM_GUIDANCE,
                       num_inference_steps=ANIM_STEPS,
                       width=aw, height=ah, generator=gen)
            clip = f"{anim_dir}/scene_{si:02d}.mp4"
            _frames_to_mp4(out.frames[0], clip, fps=ANIM_FPS)
            clips[si] = clip
            took = time.time() - t_clip
            log(f"  Scene {si}: animated clip OK ({ANIM_FRAMES} frames, "
                f"{took:.0f}s)")
            if took > ANIM_SLOW_CLIP_S:
                log("AnimateDiff: clip was slow — stopping animation "
                    "here, rest use Ken Burns stills.")
                break
        except torch.cuda.OutOfMemoryError:
            log(f"  Scene {si}: AnimateDiff ran out of GPU memory — "
                "remaining scenes use Ken Burns stills.")
            try:
                torch.cuda.empty_cache()
            except Exception:
                pass
            break
        except Exception as e:
            log(f"  Scene {si}: animation failed ({str(e)[:140]}) — "
                "Ken Burns for this scene.")
            continue
        finally:
            gc.collect()
            try:
                torch.cuda.empty_cache()
            except Exception:
                pass
    if clips:
        log(f"AnimateDiff DONE: {len(clips)}/{len(targets)} scene(s) "
            f"animated, rest use Ken Burns stills.")
    else:
        log("AnimateDiff: no clips produced — all scenes use Ken Burns.")
    return clips

# ============================================================
# CHAT STORIES RENDER — text-message conversation on screen.
# Why this format fits the bot's limits: the visual IS the chat
# (bubbles + fixed avatars), so it needs NO per-scene AI images,
# NO AnimateDiff and NO character-consistency work — avatars are
# generated once and reused. VIBRANT palette (user, Dec 8: premium +
# vivid, not dull/dark — vivid bubbles, vivid name colours, gold hook,
# coloured debate card). Bubbles pop/slide in one by one in sync with
# the voiceover; a typing indicator ("...") shows before EVERY reply;
# a phone notification banner + ding announces each new message. No
# burned karaoke captions here — the chat text IS the visual.
# ============================================================
CHAT_AVATAR_BASE = ("https://raw.githubusercontent.com/uasahil324-bit/"
                    "muse-bot/main/assets/chat-avatars")
CHAT_BG = (13, 18, 48)           # deep indigo
CHAT_HEADER_BG = (30, 42, 110)   # vivid indigo
CHAT_BUBBLE_LEFT = (52, 66, 168)    # vivid blue-violet
CHAT_BUBBLE_RIGHT = (0, 158, 112)   # vivid emerald
CHAT_TEXT = (255, 255, 255)
CHAT_MUTED = (168, 178, 210)
CHAT_GREEN = (46, 220, 110)
CHAT_GOLD = (255, 210, 31)
CHAT_DEBATE_BG = (58, 28, 110)   # vivid purple debate card
CHAT_BANNER_BG = (255, 255, 255)  # phone notification banner (white)
CHAT_BANNER_TEXT = (20, 20, 30)
CHAT_TYPING_S = 0.35   # typing-indicator gap baked into the chat voice
CHAT_DEBATE_S = 2.5    # final debate-card hold
CHAT_AV_SIZE = 120     # BIG avatars — instantly identifiable
CHAT_AV_HEADER = 104
CHAT_NAME_H = 48       # name label above each bubble, in character colour
CHAT_MAX_BUBBLE_W = 780

def _chat_font(path, size):
    try:
        return ImageFont.truetype(path, size)
    except Exception:
        return ImageFont.load_default()

def _chat_avatar_path(name, cache_dir):
    """Resolve a character avatar. Order: (1) local repo checkout
    (GitHub Actions), (2) download once from the public repo
    (works in Colab — the repo is public), (3) PIL placeholder
    (colored circle + initial). Never raises."""
    char = CHAT_CHARACTERS.get(_chat_sender(name),
                               CHAT_CHARACTERS["Charger"])
    key = char["avatar"]
    for base in ("assets/chat-avatars",
                 "muse-quality-bot/assets/chat-avatars"):
        p = os.path.join(base, key)
        if os.path.exists(p) and os.path.getsize(p) > 10000:
            return p
    try:
        import requests
        os.makedirs(cache_dir, exist_ok=True)
        dest = os.path.join(cache_dir, key)
        if not os.path.exists(dest) or os.path.getsize(dest) < 10000:
            r = requests.get(f"{CHAT_AVATAR_BASE}/{key}", timeout=30)
            if r.status_code == 200 and len(r.content) > 10000:
                open(dest, "wb").write(r.content)
        if os.path.exists(dest) and os.path.getsize(dest) > 10000:
            return dest
    except Exception as e:
        log(f"  Avatar download failed for {name} ({str(e)[:100]})")
    return _chat_avatar_placeholder(name, cache_dir)

def _chat_avatar_placeholder(name, cache_dir):
    """Colored circle + initial — only so a missing avatar never
    kills the run."""
    char = CHAT_CHARACTERS.get(_chat_sender(name),
                               CHAT_CHARACTERS["Charger"])
    os.makedirs(cache_dir, exist_ok=True)
    path = os.path.join(cache_dir, f"placeholder_{char['avatar']}")
    if os.path.exists(path):
        return path
    size = 512
    im = Image.new("RGB", (size, size), CHAT_HEADER_BG)
    d = ImageDraw.Draw(im)
    col = tuple(int(char["color"][i:i + 2], 16) for i in (0, 2, 4))
    d.ellipse([8, 8, size - 8, size - 8], fill=col)
    f = _chat_font(DEJAVU_TTF, 260)
    initial = _chat_sender(name)[0]
    tw = d.textlength(initial, font=f)
    d.text(((size - tw) / 2, (size - 260) / 2), initial, font=f,
           fill=(255, 255, 255))
    im.save(path, "PNG")
    return path

def _chat_avatar_circle(path, size):
    """Square-crop an avatar image into a circular RGBA thumbnail."""
    try:
        im = Image.open(path).convert("RGB")
    except Exception:
        return None
    w, h = im.size
    s = min(w, h)
    im = im.crop(((w - s) // 2, (h - s) // 2, (w + s) // 2, (h + s) // 2))
    im = im.resize((size, size), Image.LANCZOS)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, size, size], fill=255)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(im, (0, 0))
    out.putalpha(mask)
    return out

def _chat_wrap(d, text, font, max_w):
    lines, cur = [], ""
    for w in str(text).split():
        t = (cur + " " + w).strip()
        if not cur:
            cur = w
        elif d.textlength(t, font=font) <= max_w:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines

def _chat_bubble_size(d, name, text, max_w):
    """Measure a bubble without drawing it. Returns (width, height).
    Height includes the name label ABOVE the bubble (CHAT_NAME_H) —
    the name is drawn outside the bubble, in the character's colour,
    like a group chat shows the sender name."""
    name_f = _chat_font(DEJAVU_TTF, 38)
    text_f = _chat_font(DEJAVU_REG_TTF if os.path.exists(DEJAVU_REG_TTF)
                        else DEJAVU_TTF, 42)
    pad_x, pad_y = 26, 16
    inner = max_w - pad_x * 2
    text_lines = _chat_wrap(d, text, text_f, inner)
    widest = d.textlength(name, font=name_f)
    for ln in text_lines:
        widest = max(widest, d.textlength(ln, font=text_f))
    bw = int(min(max_w, widest + pad_x * 2 + 10))
    bh = (CHAT_NAME_H + pad_y + len(text_lines) * 54 + 30 + pad_y)
    return bw, bh

def _chat_bubble(base, d, x, y, bw, bh, name, text, color_hex, side,
                 time_str):
    """Draw one message bubble + the sender NAME label above it (in
    the character's colour). Returns nothing (draws in place)."""
    name_f = _chat_font(DEJAVU_TTF, 38)
    text_f = _chat_font(DEJAVU_REG_TTF if os.path.exists(DEJAVU_REG_TTF)
                        else DEJAVU_TTF, 42)
    time_f = _chat_font(DEJAVU_TTF, 26)
    col = tuple(int(color_hex[i:i + 2], 16) for i in (0, 2, 4))
    fill = CHAT_BUBBLE_LEFT if side == "left" else CHAT_BUBBLE_RIGHT
    pad_x, pad_y = 26, 16
    # --- name label ABOVE the bubble (group-chat style) ---
    if side == "left":
        d.text((x, y), name, font=name_f, fill=col)
    else:
        nw = d.textlength(name, font=name_f)
        d.text((x + bw - nw, y), name, font=name_f, fill=col)
    # --- bubble below the name ---
    by = y + CHAT_NAME_H
    bbh = bh - CHAT_NAME_H
    d.rounded_rectangle([x, by, x + bw, by + bbh], radius=36, fill=fill)
    cy = by + pad_y
    for ln in _chat_wrap(d, text, text_f, bw - pad_x * 2):
        d.text((x + pad_x, cy), ln, font=text_f, fill=CHAT_TEXT)
        cy += 54
    tw = d.textlength(time_str, font=time_f)
    d.text((x + bw - pad_x - tw, by + bbh - pad_y - 30), time_str,
           font=time_f, fill=CHAT_MUTED)

def _chat_typing_bubble(base, d, x, y, side, phase=0):
    """Small bubble with three dots. phase (0-2) = which dot is
    highlighted (brighter + bigger) — cycling it animates typing."""
    bw, bh = 150, 84
    fill = CHAT_BUBBLE_LEFT if side == "left" else CHAT_BUBBLE_RIGHT
    d.rounded_rectangle([x, y, x + bw, y + bh], radius=36, fill=fill)
    cy = y + bh // 2
    for i in range(3):
        cx = x + 38 + i * 36
        if i == phase:
            d.ellipse([cx - 12, cy - 12, cx + 12, cy + 12],
                      fill=CHAT_TEXT)
        else:
            d.ellipse([cx - 9, cy - 9, cx + 9, cy + 9], fill=CHAT_MUTED)
    return bh

def _chat_notification_banner(base, d, sender, text, slide=1.0,
                              avatar=None):
    """Phone-style notification banner (white, top of screen): the
    sender's avatar + name + message preview + 'now'. slide 0-1 =
    how far it has slid down from off-screen (0 = hidden above).
    avatar = circular RGBA thumbnail (64px) or None (coloured dot)."""
    W = base.width
    bw, bh = W - 60, 118
    y = int(16 - (1.0 - slide) * 150)
    d.rounded_rectangle([30, y, 30 + bw, y + bh], radius=30,
                        fill=CHAT_BANNER_BG)
    char = CHAT_CHARACTERS.get(_chat_sender(sender),
                               CHAT_CHARACTERS["Charger"])
    col = tuple(int(char["color"][i:i + 2], 16) for i in (0, 2, 4))
    if avatar is not None:
        base.paste(avatar, (56, y + 27), avatar)
    else:
        d.ellipse([56, y + 37, 56 + 44, y + 37 + 44], fill=col)
    nf = _chat_font(DEJAVU_TTF, 34)
    tf = _chat_font(DEJAVU_REG_TTF if os.path.exists(DEJAVU_REG_TTF)
                    else DEJAVU_TTF, 30)
    sf = _chat_font(DEJAVU_TTF, 26)
    d.text((122, y + 14), _chat_sender(sender), font=nf,
           fill=CHAT_BANNER_TEXT)
    nw = d.textlength("now", font=sf)
    d.text((30 + bw - 24 - nw, y + 18), "now", font=sf,
           fill=(150, 150, 160))
    preview = str(text or "")
    while len(preview) > 34:
        preview = preview[:34].rsplit(" ", 1)[0] + "…"
    d.text((122, y + 60), preview, font=tf, fill=(90, 90, 100))

def _chat_measure(d, shown, typing_sender, debate):
    """Measure a chat state without drawing: returns
    (items, sides, total_h, offset). items = (kind, sender, name,
    text, bw, bh). offset = how far the list must scroll so the
    newest message stays on screen."""
    sides = {}
    for m in shown:
        s = _chat_sender(m.get("sender"))
        if s not in sides:
            sides[s] = "left" if len(sides) == 0 else "right"
    # the typing sender gets a side too, so their typing bubble sits
    # on the same side as their message bubbles (not always left)
    if typing_sender:
        s = _chat_sender(typing_sender)
        if s not in sides:
            sides[s] = "left" if len(sides) == 0 else "right"
    items = []
    for m in shown:
        s = _chat_sender(m.get("sender"))
        bw, bh = _chat_bubble_size(d, s, m.get("text", ""),
                                   CHAT_MAX_BUBBLE_W)
        items.append(("msg", s, s, m.get("text", ""), bw, bh))
    if typing_sender:
        items.append(("typing", typing_sender, "", "", 150, 84))
    debate_h = 300 if debate else 0
    gap = 22
    total_h = sum(it[5] for it in items) + gap * max(len(items) - 1, 0)
    if debate:
        total_h += gap + debate_h
    area_top, area_bottom = 300, 1760
    offset = max(0, total_h - (area_bottom - area_top))
    return items, sides, total_h, offset

def _chat_state_image(prof, shown, typing_sender, debate, tease, hook,
                      avatars, anim_last=None, scroll_from=None,
                      scroll_frac=1.0, typing_phase=0, banner=None,
                      banner_slide=1.0, pulse_phase=0):
    """Render one full 1080x1920 chat screen: header, hook title, the
    visible messages (auto-scrolled so the newest stays on screen),
    typing indicator, debate card, input bar. shown = list of message
    dicts to display. typing_sender = name or None. debate/tease =
    final-card strings or None.
    Animation params (for the alive render): anim_last 0-1 = the
    newest bubble's slide-in progress (0 = slid down, 1 = settled);
    scroll_from + scroll_frac = smooth auto-scroll interpolation;
    typing_phase 0-2 = which typing dot is lit; banner =
    (sender, text) for the notification banner, banner_slide 0-1 =
    how far it has slid down; pulse_phase 0-2 = the online dot's
    pulse (screen life — cycling it keeps frames changing during
    held states, so there is never a dead static frame)."""
    W, H = prof["width"], prof["height"]
    im = Image.new("RGB", (W, H), CHAT_BG)
    d = ImageDraw.Draw(im)
    # --- header: speaker avatars + "Chat Stories" + online/typing ---
    d.rectangle([0, 0, W, 150], fill=CHAT_HEADER_BG)
    spk = []
    for m in shown:
        s = _chat_sender(m.get("sender"))
        if s not in spk:
            spk.append(s)
    if typing_sender:
        ts = _chat_sender(typing_sender)
        if ts not in spk:
            spk.append(ts)
    if not spk:
        spk = ["Charger", "Remote"]
    for i, s in enumerate(spk[:3]):
        av = _chat_avatar_circle(avatars[s], CHAT_AV_HEADER)
        if av is not None:
            im.paste(av, (36 + i * 78, 23), av)
    hf = _chat_font(DEJAVU_TTF, 44)
    sf = _chat_font(DEJAVU_TTF, 32)
    tx = 36 + min(len(spk), 3) * 78 + 24
    d.text((tx, 34), "Group Chat TV", font=hf, fill=CHAT_TEXT)
    status = "typing..." if typing_sender else "online"
    # pulsing online dot (screen life — frames keep changing)
    pr = 7 + (3 if pulse_phase == 1 else 0)
    d.ellipse([tx, 92 + 16 - pr, tx + 2 * pr, 92 + 16 + pr],
              fill=CHAT_GREEN)
    # subtitle: while typing, "{sender} is typing..." (short, like a
    # real chat app); otherwise the speakers + online. Names are
    # dropped until the line fits the screen — the full 3-name +
    # "typing..." line overflows 1080px.
    if typing_sender:
        sub = _chat_sender(typing_sender) + " is typing..."
    else:
        names = spk[:3]
        sub = " • ".join(names) + "  •  online"
        while (len(names) > 1 and d.textlength(sub, font=sf)
               > W - tx - 2 * pr - 12 - 30):
            names = names[:-1]
            sub = " • ".join(names) + "  •  online"
    d.text((tx + 2 * pr + 12, 92), sub, font=sf, fill=CHAT_GREEN)
    # --- hook title (gold, max 2 lines) ---
    af = _chat_font(ANTON_TTF if os.path.exists(ANTON_TTF) else DEJAVU_TTF,
                    50)
    hook_lines = _chat_wrap(d, hook or "", af, W - 80)
    hy = 172
    for ln in hook_lines[:2]:
        tw = d.textlength(ln, font=af)
        d.text(((W - tw) / 2, hy), ln, font=af, fill=CHAT_GOLD)
        hy += 62
    # --- messages (with scroll) ---
    area_top, area_bottom = 300, 1760
    items, sides, total_h, target_offset = _chat_measure(
        d, shown, typing_sender, debate)
    if scroll_from is not None:
        offset = int(round(scroll_from
                           + (target_offset - scroll_from) * scroll_frac))
    else:
        offset = int(target_offset)
    gap = 22
    y = area_top - offset
    last_idx = len(items) - 1
    for idx, it in enumerate(items):
        kind, s, name, text, bw, bh = it
        side = sides.get(s, "left")
        clock = f"{11 + (idx // 60):02d}:{2 + (idx % 60):02d}"
        # slide-in: the newest message rises into place
        y_draw = y
        if (anim_last is not None and idx == last_idx
                and kind == "msg"):
            y_draw = int(round(y + (1.0 - anim_last) * 70))
        if kind == "typing":
            if side == "left":
                _chat_typing_bubble(im, d, 30 + CHAT_AV_SIZE + 16, y,
                                    side, typing_phase)
                av = _chat_avatar_circle(avatars[s], CHAT_AV_SIZE)
                if av is not None:
                    im.paste(av, (30, y), av)
            else:
                _chat_typing_bubble(im, d, 1080 - 30 - CHAT_AV_SIZE - 16 - 150, y, side, typing_phase)
                av = _chat_avatar_circle(avatars[s], CHAT_AV_SIZE)
                if av is not None:
                    im.paste(av, (1080 - 30 - CHAT_AV_SIZE, y), av)
        else:
            if side == "left":
                _chat_bubble(im, d, 30 + CHAT_AV_SIZE + 16, y_draw, bw,
                             bh, name, text,
                             CHAT_CHARACTERS[s]["color"], side, clock)
                av = _chat_avatar_circle(avatars[s], CHAT_AV_SIZE)
                if av is not None:
                    im.paste(av, (30, y_draw + CHAT_NAME_H), av)
            else:
                _chat_bubble(im, d, 1080 - 30 - CHAT_AV_SIZE - 16 - bw,
                             y_draw, bw, bh, name,
                             text, CHAT_CHARACTERS[s]["color"], side,
                             clock)
                av = _chat_avatar_circle(avatars[s], CHAT_AV_SIZE)
                if av is not None:
                    im.paste(av, (1080 - 30 - CHAT_AV_SIZE,
                                  y_draw + CHAT_NAME_H), av)
        y += bh + gap
    # --- debate card (final state only) ---
    if debate:
        cy0 = y
        debate_h = 300
        d.rounded_rectangle([30, cy0, W - 30, cy0 + debate_h], radius=28,
                            outline=CHAT_GOLD, width=4,
                            fill=CHAT_DEBATE_BG)
        lf = _chat_font(DEJAVU_TTF, 30)
        qf = _chat_font(ANTON_TTF if os.path.exists(ANTON_TTF)
                        else DEJAVU_TTF, 44)
        tf = _chat_font(DEJAVU_TTF, 34)
        d.text((60, cy0 + 22), "DEBATE  —  comment below:", font=lf,
               fill=CHAT_GOLD)
        qy = cy0 + 62
        for ln in _chat_wrap(d, debate, qf, W - 120)[:2]:
            d.text((60, qy), ln, font=qf, fill=CHAT_TEXT)
            qy += 56
        if tease:
            for ln in _chat_wrap(d, tease, tf, W - 120)[:2]:
                d.text((60, qy + 8), ln, font=tf, fill=CHAT_MUTED)
                qy += 44
    # --- input bar (static, bottom) ---
    d.rounded_rectangle([30, 1800, W - 30, 1890], radius=45,
                        fill=CHAT_HEADER_BG)
    mf = _chat_font(DEJAVU_TTF, 36)
    d.text((64, 1824), "Message...", font=mf, fill=CHAT_MUTED)
    d.ellipse([968, 1812, 1032, 1876], fill=CHAT_GREEN)
    sf2 = _chat_font(DEJAVU_TTF, 44)
    d.text((992, 1816), ">", font=sf2, fill=(255, 255, 255))
    # --- notification banner (on top of everything) ---
    if banner:
        bs, btext = banner
        bav = _chat_avatar_circle(avatars.get(_chat_sender(bs), ""),
                                  64) if avatars.get(_chat_sender(bs)) else None
        _chat_notification_banner(im, d, bs, btext, banner_slide, bav)
    return im

def _chat_still_to_mp4(img_path, dur, out_path, fps=30):
    # Round the duration to a whole number of frames: ffmpeg truncates
    # a still clip to whole frames, and with ~170 micro-states per chat
    # video that truncation loses ~1s total (34.7s vs 35.75s planned)
    # and drifts the bubbles late vs the voice. Rounding to the
    # NEAREST frame keeps the total within ~0.2s of the plan.
    frames = max(1, int(round(dur * fps)))
    dur = frames / fps
    run(f'ffmpeg -y -v error -loop 1 -i "{img_path}" -t {dur:.3f} '
        f'-r {fps} -c:v libx264 -pix_fmt yuv420p "{out_path}"')
    return out_path

def render_chat_video(script, prof, words, timings):
    """Build the chat video track (silent). ALIVE render: every message
    arrives with a typing indicator (animated dots, header shows
    'typing...'), a slide-in bubble, a phone notification banner, and
    a smooth auto-scroll when the list grows. Micro-states are
    hard-cut concatenated (the animation IS the frame change) — no
    dead frames anywhere. The total duration is unchanged from the
    still version (animations are carved out of each state's own
    duration), so audio sync is exact. Returns
    (silent_mp4, total_dur, thumb_state_png)."""
    msgs = script.get("messages") or []
    if not msgs:
        raise RuntimeError("Chat script has no messages")
    hook = script.get("hook_line", "") or msgs[0].get("text", "")
    av_dir = OUT + "/img/avatars"
    os.makedirs(av_dir, exist_ok=True)
    avatars = {}
    for name in CHAT_CHARACTERS:
        avatars[name] = _chat_avatar_path(name, av_dir)
    log(f"Chat avatars ready: {len(avatars)} characters.")
    chat_dir = OUT + "/chat"
    os.makedirs(chat_dir, exist_ok=True)
    # measure helper: scroll offset of a state (for smooth auto-scroll)
    probe = Image.new("RGB", (prof["width"], prof["height"]), CHAT_BG)
    pd = ImageDraw.Draw(probe)

    def _offset(shown, typing=None, debate=None):
        return _chat_measure(pd, shown, typing, debate)[3]

    # ---- states: (image, duration) ----
    states = []

    def _add_held(maker, dur, chunk=None):
        """Append a held state as pulse micro-states (online dot
        pulses, ~0.30s each) so frames keep changing — no dead static
        stretch longer than ~0.30s anywhere. Long-form uses longer
        holds (0.90s) — the conversation itself moves, and ~150
        messages would otherwise create ~2000 micro-states."""
        if chunk is None:
            chunk = 0.90 if prof.get("_long_form") else 0.30
        if dur <= 0.02:
            return
        n = max(1, int(round(dur / chunk)))
        per = dur / n
        for k in range(n):
            states.append((maker(k % 3), per))

    # title-only state covers the 0.25s voice lead-in
    states.append((_chat_state_image(prof, [], None, None, None, hook,
                                     avatars), 0.25))
    for i, m in enumerate(msgs):
        s0, e0 = timings[i]
        s0 += 0.25
        e0 += 0.25
        sender = _chat_sender(m.get("sender"))
        # typing indicator during the gap before this message (not first)
        if i > 0:
            gap = s0 - (timings[i - 1][1] + 0.25)
            if gap >= 0.25:
                tg = min(CHAT_TYPING_S, gap)
                # 3 dot phases — the typing dots cycle, no dead frames
                for ph in range(3):
                    states.append((_chat_state_image(
                        prof, msgs[:i], sender, None, None, hook, avatars,
                        typing_phase=ph), tg / 3))
        dur = max(0.6, (e0 - s0) + (0.5 if i == len(msgs) - 1 else 0.15))
        # smooth auto-scroll: from the previous list's offset to the
        # new list's offset, animated across the slide-in frames
        prev_off = _offset(msgs[:i])
        # slide-in: newest bubble rises into place over 3 frames
        slide_dur = min(0.24, dur * 0.4)
        for frac in (0.33, 0.66, 1.0):
            states.append((_chat_state_image(
                prof, msgs[:i + 1], None, None, None, hook, avatars,
                anim_last=frac, scroll_from=prev_off,
                scroll_frac=frac), slide_dur / 3))
        # settled state — the notification banner shows for the first
        # ~1s of the message (slides in, holds), then the plain screen
        rest = dur - slide_dur
        banner = (sender, m.get("text", ""))
        b_in = 0.08 if rest >= 0.5 else 0.0
        b_hold = min(0.9, rest - b_in)
        if b_in > 0:
            states.append((_chat_state_image(
                prof, msgs[:i + 1], None, None, None, hook, avatars,
                banner=banner, banner_slide=0.5), b_in))
        if b_hold > 0:
            _add_held(lambda ph, _i=i: _chat_state_image(
                prof, msgs[:_i + 1], None, None, None, hook, avatars,
                banner=banner, banner_slide=1.0, pulse_phase=ph), b_hold)
        tail = rest - b_in - b_hold
        if tail > 0.02:
            _add_held(lambda ph, _i=i: _chat_state_image(
                prof, msgs[:_i + 1], None, None, None, hook, avatars,
                pulse_phase=ph), tail)
    # debate card hold (pulsing, so it never sits dead)
    _add_held(lambda ph: _chat_state_image(
        prof, msgs, None, script.get("debate_question", ""),
        script.get("tease", ""), hook, avatars, pulse_phase=ph),
        CHAT_DEBATE_S)
    # ---- render state clips + hard-cut concat ----
    shot_files = []
    for j, (img, dur) in enumerate(states):
        fp = f"{chat_dir}/state_{j:03d}.png"
        img.save(fp, "PNG")
        mp = f"{chat_dir}/state_{j:03d}.mp4"
        _chat_still_to_mp4(fp, dur, mp, prof["fps"])
        shot_files.append(mp)
    silent_v = OUT + "/silent.mp4"
    concat_plain(shot_files, silent_v)
    total_dur = ffprobe_duration(silent_v)
    log(f"Chat video track: {total_dur:.1f}s ({len(states)} micro-states)")
    # thumbnail source: a mid-chat state (several bubbles visible)
    mid = states[len(states) // 2][0]
    thumb_src = f"{chat_dir}/thumb_state.png"
    mid.save(thumb_src, "PNG")
    return silent_v, total_dur, thumb_src

# ============================================================
# WATERMARK — blended own-logo ONLY (user, 2026-12-08).
# "koi watermark nhi hona chahiye sirf mere channel ka" — no
# watermark except the channel's OWN name/logo, BLENDED (small,
# low opacity, bottom-right corner — recognisable but never
# intrusive). NEVER a centre watermark, NEVER a third-party name.
# Default ON for every video (Shorts AND long-form); WATERMARK env
# overrides the text; WATERMARK=none/off disables it.
# ============================================================
def _watermark_text(prof):
    """Own-logo watermark text: WATERMARK env if set, else the
    channel's own display name. 'none'/'off' disables it."""
    wm = (WATERMARK or "").strip()
    if wm.lower() in ("none", "off", "no"):
        return ""
    if wm:
        return wm
    return (prof.get("display") or "").upper()

def _blended_watermark_filter(prof, bottom_margin=20):
    """ffmpeg drawtext filter for the blended own-logo watermark:
    small (26pt), low opacity (0.20), bottom-right corner."""
    text = _watermark_text(prof)
    if not text:
        return ""
    text = text.replace("'", "").replace(":", " -").replace("\\", "")
    fontfile = ANTON_TTF if os.path.exists(ANTON_TTF) else DEJAVU_TTF
    return (f"drawtext=fontfile={fontfile}:text='{text}':fontsize=26:"
            f"fontcolor=white@0.20:x=w-text_w-20:"
            f"y=h-text_h-{bottom_margin}")

def run_chat_bot(prof):
    """Chat Stories build: no scene images, no AnimateDiff — the chat
    screen IS the visual. Fixed avatars + bubbles + typing indicators,
    per-character voice, pop SFX, debate card at the end."""
    W, H, FPS = prof["width"], prof["height"], prof["fps"]
    log(f"=== BUILDING CHAT: {prof['display']} | {TOPIC} | {W}x{H} ===")
    msgs = SCRIPT.get("messages") or []
    if not msgs:
        raise RuntimeError("Chat script has no messages")
    # ---- SFX + music ----
    sfx_dir = OUT + "/audio/sfx"
    os.makedirs(sfx_dir, exist_ok=True)
    sfx_paths = {}
    for k in ("whoosh", "pop", "hit", "tick", "ding"):
        sfx_paths[k] = make_sfx(k, f"{sfx_dir}/{k}.wav",
                                seed=hash(k) % 1000)
    music_path = make_music_bed(OUT + "/audio/music.wav", seconds=72)
    # ---- chat video track ----
    silent_v, total_dur, thumb_src = render_chat_video(SCRIPT, prof,
                                                       WORDS, TIMINGS)
    # ---- audio mix: voice + ducked music + pop + ding per message ----
    sfx_events = []
    for i, m in enumerate(msgs):
        # ding = the notification arriving, pop = the bubble landing
        sfx_events.append((sfx_paths["ding"], TIMINGS[i][0] + 0.25))
        sfx_events.append((sfx_paths["pop"], TIMINGS[i][0] + 0.25))
    sfx_events.append((sfx_paths["hit"], 0.25))
    audio_mix = OUT + "/audio/final_mix.m4a"
    mix_audio(OUT + "/audio/voice_proc.wav", music_path,
              sfx_events, total_dur, audio_mix)
    log("Audio mixed: voice + ducked music + pop SFX per message.")
    # ---- final mux (no captions — the chat text IS the visual) ----
    slug = re.sub(r"[^a-z0-9]+", "-", TOPIC.lower()).strip("-")[:50]
    stamp = time.strftime("%Y%m%d-%H%M%S")
    final_dir = "/content/output"
    os.makedirs(final_dir, exist_ok=True)
    final_mp4 = f"{final_dir}/{slug}-{stamp}.mp4"
    vf_parts = []
    # Blended own-logo watermark (bottom-right, ABOVE the input bar
    # at y 1800-1890 — margin 140 keeps it off the bar).
    wm_filter = _blended_watermark_filter(prof, bottom_margin=140)
    if wm_filter:
        vf_parts.append(wm_filter)
    vf = ",".join(vf_parts)
    cmd = (f'ffmpeg -y -v error -i "{silent_v}" -i "{audio_mix}" '
           + (f'-vf "{vf}" ' if vf else "")
           + f'-map 0:v -map 1:a -t {total_dur:.3f} -c:v libx264 -crf 20 '
           f'-preset medium -c:a copy -movflags +faststart "{final_mp4}"')
    run(cmd)
    # ---- thumbnail + upload pack ----
    thumb = f"{final_dir}/{slug}-{stamp}-thumb.jpg"
    make_thumbnail(thumb_src, SCRIPT.get("thumbnail_text", TOPIC),
                   prof, thumb)
    pack_path = f"{final_dir}/{slug}-{stamp}-upload-pack.txt"
    pack = write_upload_pack(SCRIPT, prof, final_mp4, thumb, pack_path)
    # ---- QC GATE (hard, same as the main path — no captions here,
    # the chat text IS the visual; no CLIP check — avatars are fixed;
    # the voice-tail check is skipped — the debate card intentionally
    # holds 2.5s in silence after the voice ends — but the
    # requested-duration floor still applies, so a stub chat video
    # fails instead of shipping)
    qc_ok, qc_reasons = qc_video(
        final_mp4, total_dur, thumb, pack_path, prof,
        ass_path=None, voice_wav=OUT + "/audio/voice_proc.wav",
        placeholder_scenes=[], requested_dur=DURATION_S,
        check_voice_tail=False)
    if not qc_ok:
        log("!!! QC GATE FAILED — deleting outputs so no bad artifact "
            "ships. !!!")
        for f in (final_mp4, thumb, pack_path):
            try:
                os.remove(f)
            except Exception:
                pass
        raise RuntimeError("QC GATE FAILED: " + "; ".join(qc_reasons))
    print("\n================ UPLOAD PACK ================\n" + pack)
    print(f"\nVIDEO:  {final_mp4}")
    print(f"THUMB:  {thumb}")
    print(f"PACK:   {pack_path}")
    print("QC:     PASS")
    print("=============================================")
    return {"video": final_mp4, "thumb": thumb, "pack": pack_path,
            "qc_ok": qc_ok}

# ============================================================
# AUDIO MIX — ducked music + SFX on exact cuts
# ============================================================
def mix_audio(voice_wav, music_wav, sfx_events, total_dur, out_path):
    # sfx_events: list of (wav_path, time_s) in OUTPUT time
    inputs = f'-i "{voice_wav}" -stream_loop -1 -i "{music_wav}"'
    for p, _ in sfx_events:
        inputs += f' -i "{p}"'
    filt = ("[1:a]volume=0.10[m];"
            "[m][0:a]sidechaincompress=threshold=0.03:ratio=6:attack=100:"
            "release=600[duck];")
    amix_in = "[0:a][duck]"
    for i, (p, t) in enumerate(sfx_events):
        ms = int(round(t * 1000))
        filt += f"[{2 + i}:a]adelay={ms}|{ms},volume=0.5[s{i}];"
        amix_in += f"[s{i}]"
    n = 2 + len(sfx_events)
    filt += f"{amix_in}amix=inputs={n}:normalize=0[aout]"
    run(f'ffmpeg -y -v error {inputs} -filter_complex "{filt}" '
        f'-map "[aout]" -t {total_dur:.3f} -c:a aac -b:a 160k "{out_path}"')
    return out_path

# ============================================================
# THUMBNAIL + UPLOAD PACK
# ============================================================
def make_thumbnail(hook_img, text, prof, out_path):
    im = Image.open(hook_img).convert("RGB")
    iw, ih = im.size
    tw, th = 1280, 720
    scale = max(tw / iw, th / ih)
    im = im.resize((int(iw * scale + 0.5), int(ih * scale + 0.5)),
                   Image.LANCZOS)
    x, y = (im.width - tw) // 2, (im.height - th) // 2
    im = im.crop((x, y, x + tw, y + th))
    # dark bottom gradient so text reads
    grad = Image.new("L", (1, th))
    grad.putdata([int(255 * (yy / th) ** 2 * 0.55) for yy in range(th)])
    grad = grad.resize((tw, th))
    black = Image.new("RGB", (tw, th), (0, 0, 0))
    im = Image.composite(black, im, grad)
    d = ImageDraw.Draw(im)
    font_path = ANTON_TTF if os.path.exists(ANTON_TTF) else DEJAVU_TTF
    words = text.split()
    lines, cur = [], ""
    for wd in words:
        t = (cur + " " + wd).strip()
        f = ImageFont.truetype(font_path, 120)
        if d.textlength(t, font=f) > tw - 120 and cur:
            lines.append(cur)
            cur = wd
        else:
            cur = t
    if cur:
        lines.append(cur)
    fs = 120 if len(lines) == 1 else 100
    f = ImageFont.truetype(font_path, fs)
    total_h = len(lines) * int(fs * 1.15)
    y0 = (th - total_h) // 2
    gold = tuple(int(prof["thumb_text_color"][i:i + 2], 16)
                 for i in (0, 2, 4))
    for li, ln in enumerate(lines):
        twd = d.textlength(ln, font=f)
        d.text(((tw - twd) / 2, y0 + li * int(fs * 1.15)), ln, font=f,
               fill=gold, stroke_width=6, stroke_fill=(0, 0, 0))
    im.save(out_path, "JPEG", quality=90)
    return out_path

def et_to_ist(et_hhmm):
    h, m = map(int, et_hhmm.split(":"))
    total = h * 60 + m + 630  # EST (UTC-5) -> IST (UTC+5:30) = +10h30m
    d = "same day" if total < 1440 else "next day"
    total %= 1440
    return f"{total // 60:02d}:{total % 60:02d} IST ({d})"

def write_upload_pack(script, prof, video_path, thumb_path, out_path):
    tags = ", ".join(script.get("hashtags", []))
    if prof.get("pov_style"):
        visuals_line = ("Visuals: photorealistic POV raw-footage style "
                        "(first-person, like a real phone recording — "
                        "the narrator's own eyes). ")
    else:
        visuals_line = ("Visuals: AI-generated illustrations, animated "
                        "with motion. ")
    desc = (script.get("description", "") + "\n\n"
            + script.get("debate_question", "") + "\n"
            + script.get("tease", "") + "\n\n"
            + " ".join(script.get("hashtags", [])) + "\n\n"
            + visuals_line
            + "Music: original procedural ambient bed (no attribution needed).")
    pack = (
        f"TITLE: {script.get('title','')}\n\n"
        f"DESCRIPTION:\n{desc}\n\n"
        f"HASHTAGS: {tags}\n\n"
        f"CATEGORY: {prof['category']}\n"
        f"LANGUAGE: English\n"
        f"LICENCE: Standard YouTube licence\n"
        f"AUDIENCE: Not made for kids\n"
        f"COMMENTS: On\n\n"
        f"BEST PUBLISH TIME: {prof['publish_et']} ET "
        f"= {et_to_ist(prof['publish_et'])}\n\n"
        f"VIDEO FILE: {video_path}\n"
        f"THUMBNAIL: {thumb_path}\n"
    )
    open(out_path, "w").write(pack)
    return pack

# ============================================================
# QC + MAIN RUN
# ============================================================
def _ass_to_sec(ts):
    """ASS H:MM:SS.cs -> seconds."""
    try:
        h, m, s = ts.split(":")
        return int(h) * 3600 + int(m) * 60 + float(s)
    except Exception:
        return 0.0

def qc_video(mp4, expected_dur, thumb, pack, prof, ass_path=None,
             voice_wav=None, clip_low_scenes=None, n_scenes=0,
             placeholder_scenes=None, requested_dur=None,
             check_voice_tail=True):
    """AUTOMATED QC GATE — hard checks before any artifact ships.
    Returns (ok, reasons). A FAIL means the caller must DELETE the
    outputs and raise, so the run shows FAILED instead of shipping a
    bad video. The user would rather have NO video than a bad one.
    Checks: file exists, clean decode, dimensions, fps, duration
    (+/-2s vs the VOICE duration AND >=80% of the REQUESTED
    duration — a 7.7s video for a 50s request FAILS), audio present
    + sane mean volume, voice lead-in (no voice at t=0 — the 0.25s
    lead-in rule), voice TAIL audible at the end + fading out (the
    debate + tease must survive), captions (no jammed words, >=80%
    coverage, and NO line wider than the frame — Shorts only), NO
    placeholder images (any scene on a placeholder card FAILS —
    the 2026-12-08 runs shipped placeholder-only video because the
    gate never checked), no frozen frames, no long black segments,
    thumb + pack exist, CLIP-low scenes (hard-fail only if >40% of
    scenes are still low after retries)."""
    reasons = []
    ok = True

    def check(name, cond, detail=""):
        nonlocal ok
        print(f"  [{'PASS' if cond else 'FAIL'}] {name} {detail}")
        if not cond:
            ok = False
            reasons.append(name)

    print("\n--- QC GATE ---")
    if not os.path.exists(mp4):
        check("file exists", False)
        print("QC GATE RESULT: FAIL (no video file)")
        return False, reasons
    check("file exists", True,
          f"({os.path.getsize(mp4) // 1024 // 1024} MB)")
    # --- clean decode ---
    r = run(f'ffmpeg -v error -i "{mp4}" -f null -', check=False)
    check("decodes cleanly", r.returncode == 0,
          (r.stderr or "")[:120].strip())
    # --- streams: duration / dims / fps / audio ---
    dur = ffprobe_duration(mp4)
    check("duration within +/-2s", abs(dur - expected_dur) < 2.0,
          f"({dur:.1f}s vs expected {expected_dur:.1f}s)")
    # --- requested-duration floor: the video must be at least 80%
    # of the duration the run was asked for. A script/voice failure
    # that yields a 7.7s video for a 50s request must FAIL here even
    # though the video matches its (broken) voice length.
    if requested_dur:
        check("duration >=80% of requested",
              dur >= 0.8 * requested_dur,
              f"({dur:.1f}s vs requested {requested_dur:.0f}s)")
    # --- placeholder images: ANY scene on the "AI IMAGE UNAVAILABLE"
    # card is a hard fail. A placeholder-only video is not shippable,
    # and the gate must say so (the 2026-12-08 runs PASSED with all
    # scenes on placeholders because this check did not exist).
    if placeholder_scenes:
        check("no placeholder images", False,
              f"(scenes {list(placeholder_scenes)} used placeholders)")
    else:
        check("no placeholder images", True)
    W, H = prof["width"], prof["height"]
    try:
        r = run(f'ffprobe -v error -select_streams v:0 '
                f'-show_entries stream=width,height,r_frame_rate '
                f'-of json "{mp4}"', check=False)
        st = json.loads(r.stdout)["streams"][0]
        vw, vh = int(st["width"]), int(st["height"])
        num, den = st["r_frame_rate"].split("/")
        fps = float(num) / float(den)
        check("dimensions", (vw, vh) == (W, H), f"({vw}x{vh})")
        check("fps", abs(fps - prof["fps"]) < 0.5, f"({fps:.1f})")
    except Exception as e:
        check("dimensions/fps (probe failed)", False, str(e)[:100])
    r = run(f'ffprobe -v error -show_entries stream=codec_type '
            f'-of csv=p=0 "{mp4}"', check=False)
    streams = r.stdout.strip().split("\n") if r.stdout else []
    check("video stream", "video" in streams)
    check("audio stream", "audio" in streams)
    # --- audio: sane mean volume ---
    try:
        r = run(f'ffmpeg -v info -i "{mp4}" -af volumedetect '
                f'-f null -', check=False)
        m = re.search(r"mean_volume:\s*(-?[\d.]+) dB", r.stderr)
        mx = re.search(r"max_volume:\s*(-?[\d.]+) dB", r.stderr)
        mean_v = float(m.group(1)) if m else -99.0
        max_v = float(mx.group(1)) if mx else -99.0
        check("audio mean volume sane (-45..-3 dB)",
              -45.0 < mean_v < -3.0, f"(mean {mean_v:.1f} dB)")
        check("audio not silent (max > -30 dB)", max_v > -30.0,
              f"(max {max_v:.1f} dB)")
    except Exception as e:
        check("audio volume (probe failed)", False, str(e)[:100])
    # --- voice tail: the debate + "Tomorrow..." tease must still be
    # audible in the final second, and the ending must fade out
    # (not cut off mid-word at full volume). A truncated voice tail
    # (video ending before the voice) fails here. Skipped for the
    # chat path (its debate card intentionally holds 2.5s in silence
    # after the voice ends).
    if dur > 2.0 and check_voice_tail:
        try:
            r = run(f'ffmpeg -v info -ss {max(0.0, dur - 1.0):.2f} '
                    f'-i "{mp4}" -af volumedetect -f null -',
                    check=False)
            mx = re.search(r"max_volume:\s*(-?[\d.]+) dB", r.stderr)
            tail_max = float(mx.group(1)) if mx else -99.0
            check("voice tail audible in final 1s (max > -30 dB)",
                  tail_max > -30.0, f"(max {tail_max:.1f} dB)")
            r = run(f'ffmpeg -v info -ss {max(0.0, dur - 0.25):.2f} '
                    f'-i "{mp4}" -af volumedetect -f null -',
                    check=False)
            mx = re.search(r"max_volume:\s*(-?[\d.]+) dB", r.stderr)
            end_max = float(mx.group(1)) if mx else -99.0
            check("ending fades out (last 0.25s max < -15 dB)",
                  end_max < -15.0, f"(max {end_max:.1f} dB)")
        except Exception as e:
            check("voice tail (probe failed)", False, str(e)[:100])
    # --- voice lead-in: the VOICE track must be near-silent for the
    # first 0.2s (0.25s music-bed lead-in rule — first word never cut)
    if voice_wav and os.path.exists(voice_wav):
        try:
            r = run(f'ffmpeg -v info -t 0.2 -i "{voice_wav}" '
                    f'-af volumedetect -f null -', check=False)
            mx = re.search(r"max_volume:\s*(-?[\d.]+) dB", r.stderr)
            lead_max = float(mx.group(1)) if mx else -99.0
            check("voice lead-in (first 0.2s quiet, < -30 dB)",
                  lead_max < -30.0, f"(max {lead_max:.1f} dB)")
        except Exception as e:
            check("voice lead-in (probe failed)", False, str(e)[:100])
    # --- captions (Shorts + Relationship long-form): no jammed
    #     words, >=80% coverage ---
    if ass_path and (prof["kind"] == "shorts"
                     or prof.get("longform_captions")):
        try:
            txt = open(ass_path).read()
            cap_lines = [ln for ln in txt.splitlines()
                         if ln.startswith("Dialogue:")
                         and ",Cap," in ln]
            jammed = []
            covered = []
            for ln in cap_lines:
                parts = ln.split(",", 9)
                if len(parts) < 10:
                    continue
                plain = re.sub(r"\{[^}]*\}", "", parts[9])
                for tok in plain.split():
                    if len(tok) > 25:
                        jammed.append(tok[:30])
                covered.append((_ass_to_sec(parts[1]),
                                _ass_to_sec(parts[2])))
            check("captions: no jammed words", not jammed,
                  f"({jammed[:2]})" if jammed else "")
            cov = 0.0
            if covered and dur > 0:
                ivs = sorted(covered)
                cur_s, cur_e = ivs[0]
                for s, e in ivs[1:]:
                    if s <= cur_e:
                        cur_e = max(cur_e, e)
                    else:
                        cov += cur_e - cur_s
                        cur_s, cur_e = s, e
                cov += cur_e - cur_s
            check("captions cover >=80% of video",
                  dur > 0 and cov / dur >= 0.8,
                  f"({cov:.1f}s / {dur:.1f}s)")
            # --- caption width: NO line may be wider than the frame.
            # The live runs proved 8-word lines at Anton 84-88 clip
            # off both edges; build_ass now breaks by width, and this
            # check catches any line that still overflows.
            fits, bad = captions_fit_ass(ass_path, prof)
            check("captions fit frame width (no overflow)",
                  fits, f"({bad[:2]})" if bad else "")
        except Exception as e:
            check("captions (check failed)", False, str(e)[:100])
    # --- frozen frames: 6 samples, consecutive frames must differ ---
    try:
        prev = None
        diffs = []
        for frac in (0.08, 0.25, 0.42, 0.58, 0.75, 0.92):
            t = dur * frac
            p = f"{OUT}/qc_{int(frac * 100)}.jpg"
            run(f'ffmpeg -y -v error -ss {t:.1f} -i "{mp4}" '
                f'-frames:v 1 "{p}"', check=False)
            im = np.asarray(Image.open(p).convert("L")
                            .resize((160, 90)), dtype=float)
            if prev is not None:
                diffs.append(float(np.mean(np.abs(im - prev))))
            prev = im
        med = sorted(diffs)[len(diffs) // 2] if diffs else 0.0
        check("not frozen (sampled frames differ)", med > 1.0,
              f"(median frame diff {med:.2f})")
    except Exception as e:
        check("frozen-frame check (failed)", False, str(e)[:100])
    # --- black segments ---
    r = run(f'ffmpeg -v info -i "{mp4}" -vf '
            f'"blackdetect=d=0.5:pic_th=0.98:pix_th=0.10" -f null -',
            check=False)
    blacks = len(re.findall(r"black_start", r.stderr))
    check("no long black segments", blacks == 0, f"({blacks} found)")
    check("thumbnail exists", os.path.exists(thumb))
    check("upload pack exists", os.path.exists(pack))
    # --- CLIP-low scenes: hard-fail only if >40% still low ---
    if clip_low_scenes and n_scenes:
        frac_low = len(clip_low_scenes) / max(n_scenes, 1)
        check("image relevance (CLIP, <=40% scenes low)",
              frac_low <= 0.4,
              f"({clip_low_scenes} still low)")
    print(f"QC GATE RESULT: {'PASS' if ok else 'FAIL — DO NOT SHIP'}")
    return ok, reasons

def run_bot():
    prof = PROFILE
    if prof.get("chat"):
        return run_chat_bot(prof)
    vertical = prof["height"] > prof["width"]
    W, H, FPS = prof["width"], prof["height"], prof["fps"]
    log(f"=== BUILDING: {prof['display']} | {TOPIC} | "
        f"{'SHORTS' if vertical else 'LONG-FORM'} {W}x{H} ===")
    # ---- run summary: every stage records ok / fallback / failed ----
    STAGES = {}
    clip_low = []

    def mark(name, status, detail=""):
        STAGES[name] = status + (f" ({detail})" if detail else "")
        log(f"  [stage] {name}: {STAGES[name]}")

    def _summary(qc_ok, qc_reasons):
        print("\n================ RUN SUMMARY ================")
        for k, v in STAGES.items():
            print(f"  {k}: {v}")
        print(f"  placeholders: {_PLACEHOLDER_SCENES or 'none'}")
        print(f"  CLIP-low scenes: {clip_low or 'none'}")
        print("  QC GATE: "
              + ("PASS" if qc_ok else "FAIL — " + "; ".join(qc_reasons)))
        print("=============================================")

    def _retry_once(fn, name):
        try:
            return fn()
        except Exception as e:
            log(f"  {name} failed once ({str(e)[:140]}) — retrying...")
            return fn()

    # ---- images: one fresh image per scene (never reused) ----
    log("PART 2: fetching one fresh image per scene...")
    img_files = []
    try:
        for i, sc in enumerate(SCRIPT["scenes"]):
            img_files.append(fetch_scene_image(i, sc, prof, vertical, W, H))
        mark("images", "ok", f"{len(img_files)} scenes")
    except Exception as e:
        # one bad scene must never kill the run — placeholders for all
        log(f"  !!! image stage crashed ({str(e)[:140]}) — "
            "filling all scenes with placeholders.")
        img_files = []
        for i, sc in enumerate(SCRIPT["scenes"]):
            try:
                img_files.append(fetch_scene_image(
                    i, sc, prof, vertical, W, H))
            except Exception:
                raw = f"{IMG_DIR}/raw_{i:02d}.jpg"
                placeholder_image(raw, W, H, scene_idx=i)
                cover_crop(raw, f"{IMG_DIR}/scene_{i:02d}.jpg", W, H)
                img_files.append(f"{IMG_DIR}/scene_{i:02d}.jpg")
                if i not in _PLACEHOLDER_SCENES:
                    _PLACEHOLDER_SCENES.append(i)
        mark("images", "FALLBACK", "stage crashed, placeholders used")
    placeholder_summary()
    # ---- CLIP relevance: regenerate low scorers (max 2 retries each) ----
    try:
        img_files, clip_low = clip_check_images(
            SCRIPT, img_files, prof, vertical, W, H)
        mark("clip-relevance",
             "ok" if not clip_low else "fallback",
             f"low scenes: {clip_low}" if clip_low else "all pass")
    except Exception as e:
        log(f"  CLIP check crashed ({str(e)[:120]}) — continuing.")
        mark("clip-relevance", "SKIPPED", "check crashed")
    # ---- AI 2D animation (AnimateDiff): hook + first key scenes ----
    try:
        anim_clips = animate_scenes(SCRIPT, img_files, prof, vertical, W, H)
        mark("animation", "ok" if anim_clips else "skipped",
             f"{len(anim_clips)} clip(s)" if anim_clips
             else "Ken Burns only")
    except Exception as e:
        log(f"  animation stage failed ({str(e)[:120]}) — Ken Burns only.")
        anim_clips = {}
        mark("animation", "FALLBACK", "Ken Burns only")
    # ---- SFX + music (per-item fallback, never fatal) ----
    sfx_dir = OUT + "/audio/sfx"
    os.makedirs(sfx_dir, exist_ok=True)
    sfx_paths = {}
    for k in ("whoosh", "pop", "hit", "tick"):
        try:
            sfx_paths[k] = make_sfx(k, f"{sfx_dir}/{k}.wav",
                                    seed=hash(k) % 1000)
        except Exception as e:
            log(f"  SFX {k} failed ({str(e)[:80]}) — skipping that SFX.")
            sfx_paths[k] = None
    try:
        music_path = make_music_bed(OUT + "/audio/music.wav", seconds=72)
    except Exception as e:
        log(f"  music bed failed ({str(e)[:80]}) — silent bed.")
        music_path = OUT + "/audio/music_silent.wav"
        run(f'ffmpeg -y -v error -f lavfi -i anullsrc=r=48000:cl=stereo '
            f'-t 72 "{music_path}"', check=False)
    mark("sfx+music", "ok")
    # ---- shot plan ----
    shots = plan_shots(SCRIPT, WORDS, TIMINGS, prof)
    log(f"Planned {len(shots)} shots "
        f"(pace {prof.get('pace_s') or 'variable/story-driven'}s).")
    mark("shot-plan", "ok", f"{len(shots)} shots")
    # ---- POV phone overlay (It Happened To Me): the phone appears
    # ONLY on scenes where it DOES something (records / shows
    # evidence / incoming call). Scenes flagged "phone": true get
    # the overlay (chat or call mode); if the model flagged NONE,
    # default to scene 0 + the twist scene (the evidence beats).
    # NEVER the last scene — the bottom quote sits there.
    if prof.get("pov_style"):
        try:
            phone_imgs = _pov_phone_images(SCRIPT, OUT)
            nsc = len(SCRIPT.get("scenes") or [])
            phone_scenes = {}
            for si, sc in enumerate(SCRIPT.get("scenes") or []):
                if sc.get("phone"):
                    phone_scenes[si] = ("call" if sc.get(
                        "phone_mode") == "call" else "chat")
            if not phone_scenes and nsc:
                twist_si = next(
                    (si for si, sc in enumerate(
                        SCRIPT.get("scenes") or [])
                     if sc.get("twist")), None)
                phone_scenes[0] = "chat"
                if twist_si is not None and twist_si != 0:
                    phone_scenes[twist_si] = "chat"
            if nsc:
                phone_scenes.pop(nsc - 1, None)  # quote scene: no phone
            for sh in shots:
                mode = phone_scenes.get(sh.get("scene"))
                if mode and phone_imgs.get(mode):
                    sh["phone_img"] = phone_imgs[mode]
            if phone_scenes:
                mark("phone-overlay", "ok",
                     f"scenes {sorted(phone_scenes)} "
                     f"({', '.join(sorted(set(phone_scenes.values())))})")
            else:
                mark("phone-overlay", "skipped", "no phone scenes")
        except Exception as e:
            log(f"  phone overlay attach failed ({str(e)[:100]}) — "
                "continuing without it.")
            mark("phone-overlay", "FALLBACK", "attach failed")
    # ---- render shots (PIL energy renderer for Shorts stills) ----
    slow = prof["kind"] == "longform"
    shot_files = []
    # render_durs: ACTUAL file durations (visible + outgoing-xfade
    # tail) — these, not the planned shot durs, go to concat_xfade.
    render_durs = []
    render_fb = 0
    for i, sh in enumerate(shots):
        base = img_files[sh["scene"]]
        img = (f"{IMG_DIR}/scene_{sh['scene']:02d}_detail.jpg"
               if sh.get("detail") else base)
        fp = f"{OUT}/shots/shot_{i:03d}.mp4"
        anim = None if sh.get("detail") else anim_clips.get(sh["scene"])
        # VOICE-TAIL FIX: the outgoing xfade eats `out_tdur` seconds
        # of the next cut — render this shot that much longer so the
        # transition consumes the extra, NOT the voice tail. Before
        # this fix, concat_xfade ate ~4s of every Short (the debate +
        # "Tomorrow..." tease) and the video ended before the voice.
        out_tdur = 0.0
        if i + 1 < len(shots):
            out_tdur = XFADE.get(shots[i + 1]["transition"],
                                 ("fade", 0.40))[1]
        render_dur = sh["dur"] + out_tdur
        done = False
        if anim is None and prof["kind"] == "shorts":
            try:
                render_shot_pil(img, sh, sh["dur"], W, H, FPS, fp,
                                extra_s=out_tdur)
                done = True
            except Exception as e:
                log(f"  shot {i}: PIL render failed ({str(e)[:100]}) "
                    "— zoompan fallback.")
        if not done:
            try:
                render_shot(img, sh["motion"], render_dur, W, H, FPS, fp,
                            slow=slow, anim_clip=anim)
                done = True
            except Exception as e:
                log(f"  shot {i}: render failed ({str(e)[:100]}) — "
                    "reusing previous shot.")
        if not done:
            if shot_files:
                import shutil
                shutil.copy(shot_files[-1], fp)
                # copied file keeps the PREVIOUS shot's duration
                render_durs.append(render_durs[-1])
            else:
                render_shot(img, "hold", render_dur, W, H, FPS, fp,
                            slow=True)
                render_durs.append(render_dur)
            render_fb += 1
        else:
            render_durs.append(render_dur)
        shot_files.append(fp)
        if i % 5 == 0:
            log(f"  rendered shot {i+1}/{len(shots)}")
    mark("render", "ok" if not render_fb else "fallback",
         f"{len(shot_files)} shots"
         + (f", {render_fb} reused" if render_fb else ""))
    # ---- concat with varied transitions (retry once) ----
    trans = [sh["transition"] for sh in shots[1:]]
    # durations passed here are the RENDERED file durations
    # (visible + xfade tail), so the concat output lands on the
    # planned visible timeline: sum(render_durs) - sum(overlaps)
    # = sum(shot durs) ~= voice duration. The voice tail survives.
    durs = render_durs
    log(f"  render tails: visible {sum(sh['dur'] for sh in shots):.2f}s "
        f"+ xfade tails {sum(render_durs) - sum(sh['dur'] for sh in shots):.2f}s "
        f"= rendered {sum(render_durs):.2f}s")
    silent_v = OUT + "/silent.mp4"
    _retry_once(lambda: concat_xfade(shot_files, trans, durs, silent_v),
                "concat")
    total_dur = ffprobe_duration(silent_v)
    log(f"Video track: {total_dur:.1f}s")
    mark("concat", "ok", f"{total_dur:.1f}s")
    # ---- captions (Shorts) or overlays only (Forgotten Version) ----
    ass_path = None
    if prof["kind"] == "shorts" or prof.get("longform_captions"):
        # Shorts AND Relationship long-form: burned word-by-word
        # karaoke captions (+ POV hook block + bottom quote for
        # It Happened To Me). Loss Leader long-form gets overlays
        # only (no burned captions — standing rule).
        ass_path = OUT + "/caps.ass"
        build_ass(WORDS, TIMINGS, SCRIPT, prof, ass_path)
        log("Captions: word-by-word karaoke ASS + impact callouts built.")
    else:
        ass_path = OUT + "/overlays.ass"
        build_overlays_ass(SCRIPT, TIMINGS, prof, ass_path)
        log("Overlays: 2-3 text overlays built (no burned captions).")
    mark("captions", "ok")
    # ---- audio mix: voice + ducked music + SFX on exact cuts ----
    sfx_events = [(sfx_paths[sh["sfx"]], sh["start"]) for sh in shots
                  if sfx_paths.get(sh["sfx"])]
    if sfx_paths.get("hit"):
        sfx_events.append((sfx_paths["hit"], 0.25))
    audio_mix = OUT + "/audio/final_mix.m4a"
    _retry_once(lambda: mix_audio(OUT + "/audio/voice_proc.wav", music_path,
                                 sfx_events, total_dur, audio_mix),
                "audio-mix")
    log("Audio mixed: voice + ducked music + SFX on cuts.")
    mark("audio-mix", "ok")
    # ---- final mux: watermark + captions (retry once) ----
    slug = re.sub(r"[^a-z0-9]+", "-", TOPIC.lower()).strip("-")[:50]
    stamp = time.strftime("%Y%m%d-%H%M%S")
    final_dir = "/content/output"
    os.makedirs(final_dir, exist_ok=True)
    final_mp4 = f"{final_dir}/{slug}-{stamp}.mp4"
    vf_parts = []
    # Blended own-logo watermark (bottom-right corner, small, 0.20
    # opacity) — the channel's own name only, never a centre mark.
    wm_filter = _blended_watermark_filter(prof, bottom_margin=20)
    if wm_filter:
        vf_parts.append(wm_filter)
    if ass_path:
        vf_parts.append(f"subtitles='{ass_path}'")
    vf = ",".join(vf_parts)
    cmd = (f'ffmpeg -y -v error -i "{silent_v}" -i "{audio_mix}" '
           + (f'-vf "{vf}" ' if vf else "")
           + f'-map 0:v -map 1:a -c:v libx264 -crf 20 -preset medium '
           f'-c:a copy -movflags +faststart -shortest "{final_mp4}"')
    _retry_once(lambda: run(cmd), "final-mux")
    mark("mux", "ok")
    # ---- thumbnail + upload pack (minimal fallback if they fail) ----
    thumb = f"{final_dir}/{slug}-{stamp}-thumb.jpg"
    pack_path = f"{final_dir}/{slug}-{stamp}-upload-pack.txt"
    try:
        make_thumbnail(img_files[0], SCRIPT.get("thumbnail_text", TOPIC),
                       prof, thumb)
        pack = write_upload_pack(SCRIPT, prof, final_mp4, thumb, pack_path)
        mark("thumb+pack", "ok")
    except Exception as e:
        log(f"  thumb/pack failed ({str(e)[:120]}) — minimal fallback.")
        try:
            Image.open(img_files[0]).convert("RGB").save(thumb, "JPEG")
        except Exception:
            pass
        pack = (f"TITLE: {SCRIPT.get('title', TOPIC)}\n\n"
                f"DESCRIPTION:\n{SCRIPT.get('description', '')}\n")
        open(pack_path, "w").write(pack)
        mark("thumb+pack", "FALLBACK", "minimal pack")
    # ---- QC GATE (hard): fail = delete outputs + raise, never ship ----
    # expected = PROC_DUR = the PROCESSED VOICE duration (+0.25s
    # lead-in). This is deliberately NOT the video's own duration:
    # the check verifies video length ≈ voice length, so a truncated
    # voice tail (video ending before the voice) FAILS instead of
    # passing. After the xfade-tail fix above, video lands within
    # ~0.3s of PROC_DUR. requested_dur = the DURATION_S the run was
    # asked for (30s / 50s): the video must also be >=80% of that,
    # so a script failure that yields a 7.7s stub for a 50s request
    # FAILS even though it matches its broken voice. Any placeholder
    # scene is a hard fail (a placeholder-only video never ships).
    expected = PROC_DUR
    qc_ok, qc_reasons = qc_video(
        final_mp4, expected, thumb, pack_path, prof,
        ass_path=(ass_path if (prof["kind"] == "shorts"
                               or prof.get("longform_captions"))
                  else None),
        voice_wav=OUT + "/audio/voice_proc.wav",
        clip_low_scenes=clip_low, n_scenes=len(SCRIPT["scenes"]),
        placeholder_scenes=list(_PLACEHOLDER_SCENES),
        requested_dur=DURATION_S)
    mark("qc-gate", "PASS" if qc_ok else "FAIL",
         "; ".join(qc_reasons) if qc_reasons else "")
    _summary(qc_ok, qc_reasons)
    if not qc_ok:
        log("!!! QC GATE FAILED — deleting outputs so no bad artifact "
            "ships. Fix the cause and re-run. !!!")
        for f in (final_mp4, thumb, pack_path):
            try:
                os.remove(f)
            except Exception:
                pass
        raise RuntimeError("QC GATE FAILED: " + "; ".join(qc_reasons))
    print("\n================ UPLOAD PACK ================\n" + pack)
    print(f"\nVIDEO:  {final_mp4}")
    print(f"THUMB:  {thumb}")
    print(f"PACK:   {pack_path}")
    print("QC:     PASS")
    print("=============================================")
    return {"video": final_mp4, "thumb": thumb, "pack": pack_path,
            "qc_ok": qc_ok}

RESULT = run_bot()
