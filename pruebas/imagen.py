import requests, pathlib, urllib.parse, time
out = pathlib.Path("salida_img"); out.mkdir(exist_ok=True)
P = {"caja": "flat vector illustration, cinematic close-up, warm night lighting, soft neon glow, floating dust particles, rich detail, no text: a heavy steel safe with a combination dial on the floor of a jewelry store back office next to metal filing cabinets, a small red watch box on top",
     "joyeria": "flat vector illustration, cinematic, night, neon reflections, rich detail, no text: luxury jewelry store interior with glass display cases full of gold watches, a security guard, a door marked staff only",
     "mapa": "flat vector illustration, no text: top-down stylized tropical city map with a red location pin, palm trees, beaches, neon colors"}
for k, p in P.items():
    for modelo in ["flux", "turbo"]:
        url = "https://image.pollinations.ai/prompt/" + urllib.parse.quote(p) + f"?width=1080&height=1920&model={modelo}&nologo=true&seed=7"
        t = time.time(); r = requests.get(url, timeout=180)
        print(k, modelo, r.status_code, r.headers.get("content-type"), len(r.content), f"{time.time()-t:.0f}s")
        if r.ok and r.headers.get("content-type", "").startswith("image"): (out / f"{k}-{modelo}.jpg").write_bytes(r.content)
