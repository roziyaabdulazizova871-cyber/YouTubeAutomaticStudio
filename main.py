@app.get("/auth/connect")
def auth_connect(request: Request):
    db = load_db()
    if len(db["channels"]) >= MAX_CHANNELS:
        return JSONResponse({"error": "Maksimal 15 ta kanal ulangan"}, status_code=400)

    secret_file = get_secret_for_channel(len(db["channels"]))
    redirect_uri = "https://youtubeautomaticstudio-production.up.railway.app/auth/callback"
    flow = Flow.from_client_secrets_file(
        secret_file,
        scopes=SCOPES,
        redirect_uri=redirect_uri,
    )
    auth_url, _ = flow.authorization_url(
        access_type="offline",
        prompt="consent",
        include_granted_scopes="true",
    )
    return RedirectResponse(url=auth_url)


@app.get("/auth/callback")
def auth_callback(request: Request, code: str):
    db = load_db()
    secret_file = get_secret_for_channel(len(db["channels"]))
    redirect_uri = "https://youtubeautomaticstudio-production.up.railway.app/auth/callback"
    flow = Flow.from_client_secrets_file(
        secret_file,
        scopes=SCOPES,
        redirect_uri=redirect_uri,
    )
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
    os.makedirs(os.path.join(BASE_DIR, "tokens"), exist_ok=True)

    token_path = os.path.join(BASE_DIR, "tokens", f"{ch_id}.json")
    with open(token_path, "w", encoding="utf-8") as f:
        f.write(creds.to_json())

    existing = next((c for c in db["channels"] if c["id"] == ch_id), None)
    if existing:
        existing["title"] = ch_title
        existing["thumb"] = ch_thumb
        existing["token_path"] = token_path
        existing["active"] = True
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
    return RedirectResponse(url="/")
