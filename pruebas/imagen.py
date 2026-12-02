import os, base64, json, requests, pathlib
KEY = os.environ["LLM_API_KEY"]; out = pathlib.Path("salida_img"); out.mkdir(exist_ok=True)
PROMPT = ("Vertical 9:16 flat vector illustration, cinematic close-up, warm night lighting with soft neon glow and floating dust particles, "
          "rich detail, no text, no logos: a jewelry store back office at night, a heavy steel safe with a combination dial on the floor next to "
          "metal filing cabinets, a small red watch box on top of the safe.")
for m in ["gemini-2.5-flash-image", "gemini-3.1-flash-lite-image", "gemini-2.0-flash-preview-image-generation", "gemini-3.1-flash-image"]:
    r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent", headers={"x-goog-api-key": KEY},
                      json={"contents": [{"parts": [{"text": PROMPT}]}], "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]}}, timeout=180)
    print(m, r.status_code, r.text[:200].replace("\n", " ") if not r.ok else "ok")
    if r.ok:
        for p in r.json().get("candidates", [{}])[0].get("content", {}).get("parts", []):
            if "inlineData" in p: (out / f"{m}.png").write_bytes(base64.b64decode(p["inlineData"]["data"])); print("  imagen guardada")
