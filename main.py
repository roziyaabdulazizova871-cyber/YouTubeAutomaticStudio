import os
import json
import glob
import random
import urllib.parse
from datetime import datetime
from typing import List, Dict

import requests
from PIL import Image, ImageDraw, ImageFont
from fastapi import FastAPI, Request, UploadFile, File, Form
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from apscheduler.schedulers.background import BackgroundScheduler

from moviepy.editor import (
    ImageClip,
    AudioFileClip,
    concatenate_videoclips,
)
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from google.auth.transport.requests import Request as GoogleRequest
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

os.environ["OAUTHLIB_INSECURE_TRANSPORT"] = "1"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
for d in ["client_secrets", "tokens", "music_library", "assets", "output"]:
    os.makedirs(os.path.join(BASE_DIR, d), exist_ok=True)

DB_FILE = os.path.join(BASE_DIR, "channels_db.json")
SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]
MAX_CHANNELS = 15

app = FastAPI(title="YouTube 15-Kanal Multi-Niche Studio")
scheduler = BackgroundScheduler()

# --- HAR XIL KANAL TURLARI UCHUN TAYYOR SHABLONLAR ---
NICHE_PRESETS = {
    "architecture_uz": {
        "label": "Arxitektura va Uy Loyihalari (O'zbekcha)",
        "lang": "uz",
        "badge_color": (22, 163, 74, 235),
        "default_topics": [
            {
                "title": "7.5 Sotix Hovlini To'g'ri Rejalashtirish",
                "badge": "742 m² | Hovli: 185 m²",
                "card_title": "QURISH TARTIBI",
                "card_items": ["1. Basseyn qaziladi", "2. Podval va poydevor", "3. Uy karkasi", "4. Garaj va devorlar"],
                "captions": [
                    "UYNI O'RTAGA QURMANG",
                    "HOVLI BO'LINIB KETADI",
                    "ORQA DEVORGA TAQAB QURING",
                    "185 KVADRAT OCHIQ HOVLI",
                    "YASHIRIN 10 METRLIK BASSEYN",
                ],
                "prompts": [
                    "modern luxury villa aerial architectural 3d render courtyard pool",
                    "modern minimalist house entrance double gate architectural visualization",
                    "underground concrete basement parking lighting architectural 3d render",
                    "covered terrace modern house courtyard garden 3d architecture",
                    "hidden indoor glass roof swimming pool modern house 3d render",
                ],
            }
        ],
    },
    "roblox_gaming_en": {
        "label": "Roblox & Casual Gaming Facts (English)",
        "lang": "en",
        "badge_color": (37, 99, 235, 235),
        "default_topics": [
            {
                "title": "Impossible Obby Tricks Only 1% Know",
                "badge": "LEVEL 999 | SPEEDRUN",
                "card_title": "PRO CHECKLIST",
                "card_items": ["1. Camera shift lock", "2. Corner clip jump", "3. Diagonal boost", "4. Zero-lag timing"],
                "captions": [
                    "99% FAIL ON THIS JUMP",
                    "USE SHIFT LOCK HERE",
                    "WATCH THE EDGE TIMING",
                    "SECRET SHORTCUT UNLOCKED",
                    "PRO LEVEL COMPLETED",
                ],
                "prompts": [
                    "colorful vibrant 3d obstacle course floating islands game art",
                    "neon futuristic parkour tower sky blocks 3d game scene",
                    "glowing crystal bridge fantasy game environment 3d render",
                    "treasure portal summit floating island game art",
                    "victory golden trophy pedestal colorful 3d game background",
                ],
            }
        ],
    },
    "side_hustle_en": {
        "label": "Smart Hustle & AI Tools (English)",
        "lang": "en",
        "badge_color": (217, 119, 6, 235),
        "default_topics": [
            {
                "title": "3 Digital Products You Can Build on a Phone",
                "badge": "NO-CODE | $0 START",
                "card_title": "ACTION PLAN",
                "card_items": ["1. Pick 1 niche problem", "2. Build template in 1 day", "3. List on marketplace", "4. Automate delivery"],
                "captions": [
                    "STOP TRADING TIME FOR MONEY",
                    "BUILD DIGITAL ASSETS ONCE",
                    "SELL GLOBALLY 24/7",
                    "START WITH ZERO BUDGET",
                    "CONSISTENCY WINS ALWAYS",
                ],
                "prompts": [
                    "minimalist modern workspace dark navy and gold aesthetic 3d render",
                    "digital dashboard analytics clean interface concept 3d",
                    "global network connection golden nodes dark blue background",
                    "automated workflow gears glowing gold minimal 3d illustration",
                    "success upward chart minimal luxury navy gold design",
                ],
            }
        ],
    },
    "space_mystery_en": {
        "label": "Space & History Mysteries (English)",
        "lang": "en",
        "badge_color": (124, 58, 237, 235),
        "default_topics": [
            {
                "title": "What Happens Inside a Rogue Planet Without a Star?",
                "badge": "DEEP SPACE | -240°C",
                "card_title": "COSMIC FACTS",
                "card_items": ["1. No sunrise ever", "2. Frozen nitrogen oceans", "3. Hidden core heat", "4. Drifting at 30 km/s"],
                "captions": [
                    "A PLANET WITH NO SUN",
                    "ETERNAL DARKNESS IN SPACE",
                    "OCEANS FROZEN SOLID",
                    "LIFE UNDERGROUND POSSIBLE?",
                    "BILLIONS WANDER OUR GALAXY",
                ],
                "prompts": [
                    "dark rogue planet drifting in deep space nebula cinematic 3d",
                    "frozen alien ice ocean starry galaxy sky cinematic render",
                    "glowing molten planetary core cross section space science art",
                    "deep space cosmic dust clouds purple blue stars realistic",
                    "distant milky way galaxy view from dark exoplanet surface",
                ],
            }
        ],
    },
}


def load_db() -> Dict:
    if not os.path.exists(DB_FILE):
        return {"channels": [], "logs": []}
    with open(DB_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_db(data: Dict):
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def add_log(msg: str):
    db = load_db()
    ts = datetime.now().strftime("%H:%M:%S")
    db["logs"].insert(0, f"[{ts}] {msg}")
    db["logs"] = db["logs"][:120]
    save_db(db)
    print(f"[{ts}] {msg}")


# --- HAR BIR KANAL UCHUN ALOHIDA VIDEO YASASH ---
def fetch_scene_image(channel_id: str, prompt: str, width: int, height: int, save_path: str):
    ch_assets = glob.glob(os.path.join(BASE_DIR, "assets", channel_id, "*.*"))
    if ch_assets:
        img = Image.open(random.choice(ch_assets)).convert("RGB")
        img = img.resize((width, height), Image.Resampling.LANCZOS)
        img.save(save_path, quality=92)
        return

    encoded = urllib.parse.quote(prompt)
    url = f"https://image.pollinations.ai/prompt/{encoded}?width={width}&height={height}&nologo=true"
    try:
        r = requests.get(url, timeout=45)
        if r.status_code == 200:
            with open(save_path, "wb") as f:
                f.write(r.content)
            return
    except Exception:
        pass

    Image.new("RGB", (width, height), color=(18, 26, 42)).save(save_path)


def draw_overlay(
    image_path: str,
    badge_text: str,
    badge_color: tuple,
    caption_text: str,
    card_title: str = None,
    card_items: List[str] = None,
):
    img = Image.open(image_path).convert("RGBA")
    w, h = img.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    try:
        font_badge = ImageFont.truetype("arialbd.ttf", int(w * 0.04))
        font_cap = ImageFont.truetype("arialbd.ttf", int(w * 0.052))
        font_card = ImageFont.truetype("arialbd.ttf", int(w * 0.032))
    except Exception:
        font_badge = ImageFont.load_default()
        font_cap = ImageFont.load_default()
        font_card = ImageFont.load_default()

    # Yuqori indikator
    bx1, by1, bx2, by2 = int(w * 0.16), int(h * 0.08), int(w * 0.84), int(h * 0.145)
    draw.rounded_rectangle([bx1, by1, bx2, by2], radius=22, fill=badge_color)
    draw.text((w // 2, (by1 + by2) // 2), badge_text, fill=(255, 255, 255, 255), font=font_badge, anchor="mm")

    # O'rta ma'lumot kartochkasi
    if card_title and card_items:
        cx1, cy1, cx2, cy2 = int(w * 0.12), int(h * 0.21), int(w * 0.88), int(h * 0.45)
        draw.rounded_rectangle([cx1, cy1, cx2, cy2], radius=26, fill=(255, 255, 255, 235))
        draw.text((cx1 + 32, cy1 + 34), card_title, fill=(15, 23, 42, 255), font=font_card)
        for idx, item in enumerate(card_items):
            draw.text((cx1 + 32, cy1 + 90 + idx * int(h * 0.045)), item, fill=(30, 41, 59, 255), font=font_card)

    # Pastki dinamik subtitr
    cy_pos = int(h * 0.78)
    draw.rounded_rectangle(
        [int(w * 0.07), cy_pos - 44, int(w * 0.93), cy_pos + 44],
        radius=18,
        fill=(0, 0, 0, 180),
    )
    draw.text((w // 2, cy_pos), caption_text, fill=(255, 255, 255, 255), font=font_cap, anchor="mm")

    Image.alpha_composite(img, overlay).convert("RGB").save(image_path, quality=92)


def generate_channel_video(channel: Dict, is_short: bool = True) -> Dict:
    ch_id = channel["id"]
    niche_key = channel.get("niche", "architecture_uz")
    preset = NICHE_PRESETS.get(niche_key, NICHE_PRESETS["architecture_uz"])

    # Agar foydalanuvchi kanal uchun maxsus mavzular kiritgan bo'lsa, shulardan oladi
    custom_lines = [line.strip() for line in channel.get("custom_topics", "").splitlines() if line.strip()]
    base_topic = random.choice(preset["default_topics"])

    if custom_lines:
        chosen_title = random.choice(custom_lines)
        prompts = [f"{chosen_title}, scene {i+1}, high detail 3d visual render" for i in range(5)]
        captions = [
            chosen_title.upper()[:34],
            "KEY DETAIL #1",
            "WATCH HOW THIS WORKS",
            "IMPORTANT STEP TO REMEMBER",
            "SAVE THIS FOR LATER",
        ]
    else:
        chosen_title = base_topic["title"]
        prompts = base_topic["prompts"]
        captions = base_topic["captions"]

    width, height = (1080, 1920) if is_short else (1920, 1080)
    scene_duration = 6 if is_short else 13
    clips = []

    for idx, prompt in enumerate(prompts):
        img_path = os.path.join(BASE_DIR, "output", f"tmp_{ch_id}_{idx}.jpg")
        fetch_scene_image(ch_id, prompt, width, height, img_path)

        show_card = idx == len(prompts) - 1
        draw_overlay(
            img_path,
            badge_text=base_topic["badge"],
            badge_color=preset["badge_color"],
            caption_text=captions[idx % len(captions)],
            card_title=base_topic["card_title"] if show_card else None,
            card_items=base_topic["card_items"] if show_card else None,
        )

        clip = ImageClip(img_path).set_duration(scene_duration)
        clip = clip.resize(lambda t: 1.0 + 0.04 * (t / scene_duration))
        clips.append(clip)

    final_video = concatenate_videoclips(clips, method="compose")

    # Avval shu kanalning o'z papkasidagi MP3 larni qidiradi, bo'lmasa umumiy kutubxonadan oladi
    ch_music = glob.glob(os.path.join(BASE_DIR, "music_library", ch_id, "*.mp3"))
    all_music = ch_music if ch_music else glob.glob(os.path.join(BASE_DIR, "music_library", "*.mp3"))

    if all_music:
        audio = AudioFileClip(random.choice(all_music))
        if audio.duration < final_video.duration:
            loops = int(final_video.duration // audio.duration) + 1
            audio = concatenate_videoclips([audio] * loops)
        audio = audio.subclip(0, final_video.duration).audio_fadein(1.5).audio_fadeout(2.0)
        final_video = final_video.set_audio(audio)

    v_type = "short" if is_short else "long"
    out_path = os.path.join(BASE_DIR, "output", f"{ch_id}_{v_type}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.mp4")
    final_video.write_videofile(out_path, fps=24, codec="libx264", audio_codec="aac", logger=None)
    final_video.close()

    final_title = f"{chosen_title} #shorts" if is_short else chosen_title
    description = (
        f"{chosen_title}\n\n"
        f"Channel: {channel['title']}\n"
        "Music: YouTube Audio Library (No Copyright Music)\n"
        + ("#shorts" if is_short else "")
    )
    return {"path": out_path, "title": final_title[:98], "description": description, "is_short": is_short}


# --- YOUTUBE OAUTH VA AVTO-YUKLASH ---
def get_secret_for_channel(index: int) -> str:
    secrets = sorted(glob.glob(os.path.join(BASE_DIR, "client_secrets", "*.json")))
    if not secrets:
        raise FileNotFoundError("client_secrets/ papkasiga kamida 1 ta Google OAuth JSON faylini qo'ying!")
    return secrets[(index // 2) % len(secrets)]


def upload_video(channel: Dict, video_info: Dict):
    creds = Credentials.from_authorized_user_file(channel["token_path"], SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(GoogleRequest())
        with open(channel["token_path"], "w") as f:
            f.write(creds.to_json())

    youtube = build("youtube", "v3", credentials=creds)
    body = {
        "snippet": {
            "title": video_info["title"],
            "description": video_info["description"],
            "categoryId": "22",
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False,
        },
    }
    media = MediaFileUpload(video_info["path"], chunksize=-1, resumable=True, mimetype="video/mp4")
    resp = youtube.videos().insert(part="snippet,status", body=body, media_body=media).execute()
    add_log(f"[{channel['title']}] Yuklandi ({'Shorts' if video_info['is_short'] else 'Long'}): https://youtu.be/{resp.get('id')}")


def run_batch(is_short: bool, only_channel_id: str = None):
    db = load_db()
    targets = [
        c for c in db["channels"]
        if c.get("active", True) and (only_channel_id is None or c["id"] == only_channel_id)
    ]
    if not targets:
        return
    for ch in targets:
        try:
            add_log(f"[{ch['title']}] ({NICHE_PRESETS.get(ch.get('niche',''), {}).get('label','')}) video tayyorlanmoqda...")
            vid = generate_channel_video(ch, is_short=is_short)
            upload_video(ch, vid)
        except Exception as e:
            add_log(f"XATO [{ch['title']}]: {e}")


# Kuniga 2 ta Shorts (10:00, 18:00) + 1 ta Long video (14:00)
scheduler.add_job(lambda: run_batch(True), "cron", hour=10, minute=0, id="s1")
scheduler.add_job(lambda: run_batch(False), "cron", hour=14, minute=0, id="l1")
scheduler.add_job(lambda: run_batch(True), "cron", hour=18, minute=0, id="s2")
scheduler.start()


# --- WEB DASHBOARD ENDPOINTLARI ---
@app.get("/", response_class=HTMLResponse)
def home():
    with open(os.path.join(BASE_DIR, "index.html"), "r", encoding="utf-8") as f:
        return f.read()


@app.get("/api/state")
def get_state():
    db = load_db()
    for c in db["channels"]:
        c["music_count"] = len(glob.glob(os.path.join(BASE_DIR, "music_library", c["id"], "*.mp3")))
    global_music = len(glob.glob(os.path.join(BASE_DIR, "music_library", "*.mp3")))
    return {
        "channels": db["channels"],
        "logs": db["logs"],
        "niches": {k: v["label"] for k, v in NICHE_PRESETS.items()},
        "global_music": global_music,
        "max_channels": MAX_CHANNELS,
    }


@app.get("/auth/connect")
def auth_connect(request: Request):
    db = load_db()
    if len(db["channels"]) >= MAX_CHANNELS:
        return JSONResponse({"error": "Maksimal 15 ta kanal ulangan"}, status_code=400)
    secret_file = get_secret_for_channel(len(db["channels"]))
    redirect_uri = str(request.base_url).rstrip("/") + "/auth/callback"
    flow = Flow.from_client_secrets_file(secret_file, scopes=SCOPES, redirect_uri=redirect_uri)
    auth_url, _ = flow.authorization_url(access_type="offline", prompt="consent")
    return RedirectResponse(auth_url)


@app.get("/auth/callback")
def auth_callback(request: Request, code: str):
    db = load_db()
    secret_file = get_secret_for_channel(len(db["channels"]))
    redirect_uri = str(request.base_url).rstrip("/") + "/auth/callback"
    flow = Flow.from_client_secrets_file(secret_file, scopes=SCOPES, redirect_uri=redirect_uri)
    flow.fetch_token(code=code)
    creds = flow.credentials

    youtube = build("youtube", "v3", credentials=creds)
    ch_resp = youtube.channels().list(part="snippet", mine=True).execute()
    items = ch_resp.get("items", [])
    if not items:
        return HTMLResponse("<h3>Bu Google akkauntda YouTube kanal topilmadi.</h3>")

    ch_id = items[0]["id"]
    ch_title = items[0]["snippet"]["title"]
    ch_thumb = items[0]["snippet"]["thumbnails"]["default"]["url"]

    os.makedirs(os.path.join(BASE_DIR, "music_library", ch_id), exist_ok=True)
    os.makedirs(os.path.join(BASE_DIR, "assets", ch_id), exist_ok=True)

    token_path = os.path.join(BASE_DIR, "tokens", f"{ch_id}.json")
    with open(token_path, "w") as f:
        f.write(creds.to_json())

    existing = next((c for c in db["channels"] if c["id"] == ch_id), None)
    if existing:
        existing["title"] = ch_title
        existing["thumb"] = ch_thumb
        existing["token_path"] = token_path
    else:
        db["channels"].append({
            "id": ch_id,
            "title": ch_title,
            "thumb": ch_thumb,
            "token_path": token_path,
            "niche": "architecture_uz",
            "custom_topics": "",
            "active": True,
        })
    save_db(db)
    add_log(f"Kanal ulandi: {ch_title} ({len(db['channels'])}/15)")
    return RedirectResponse("/")


@app.post("/api/channel/{ch_id}/save")
def update_channel(
    ch_id: str,
    niche: str = Form(...),
    custom_topics: str = Form(""),
    active: bool = Form(True),
):
    db = load_db()
    for c in db["channels"]:
        if c["id"] == ch_id:
            c["niche"] = niche
            c["custom_topics"] = custom_topics
            c["active"] = active
    save_db(db)
    add_log(f"Kanal sozlamalari saqlandi: {ch_id}")
    return {"ok": True}


@app.post("/api/channel/{ch_id}/music")
async def upload_channel_music(ch_id: str, files: List[UploadFile] = File(...)):
    folder = os.path.join(BASE_DIR, "music_library", ch_id)
    os.makedirs(folder, exist_ok=True)
    count = 0
    for f in files:
        if f.filename.lower().endswith(".mp3"):
            with open(os.path.join(folder, f.filename), "wb") as out:
                out.write(await f.read())
            count += 1
    add_log(f"[{ch_id}] kanaliga {count} ta MP3 musiqa yuklandi.")
    return {"saved": count}


@app.post("/api/channel/{ch_id}/run")
def run_single_channel(ch_id: str, video_type: str = Form("short")):
    run_batch(is_short=(video_type == "short"), only_channel_id=ch_id)
    return {"ok": True}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
