import os, io, json, base64, re, requests, pathlib
from PIL import Image
KEY = os.environ["LLM_API_KEY"]; out = pathlib.Path("salida_img"); out.mkdir(exist_ok=True)
r = requests.get("https://www.rockstargames.com/VI/_next/static/media/Leonida_Map_Poster.08ir77j-.26ny.jpg", timeout=120, headers={"User-Agent": "Mozilla/5.0"})
print("descarga", r.status_code, r.headers.get("content-type"), len(r.content))
im = Image.open(io.BytesIO(r.content)).convert("RGB"); print("tamaño", im.size)
im.save(out / "mapa_leonida.jpg", quality=90)
im.thumbnail((3000, 3000))
b = io.BytesIO(); im.save(b, "JPEG", quality=85)
SITIOS = ["Vice City", "Port Gellhorn", "Ocean Beach", "Little Cuba", "Key Lento", "Watson Bay", "Crosstown", "Kelly County", "Leonard County",
          "Mariana County", "Lummox County", "Vice-Dale County", "Ambrosia", "Mount Kalaga National Park", "Grassrivers", "Capri", "Southside", "Balsero"]
prompt = ("This is the official map poster of Leonida (GTA 6). List EVERY place name that is written as a text label on the map itself "
          "(counties, cities, districts, towns, islands, parks, airports, lakes, landmarks), with the box of the label text. "
          "Answer ONLY JSON: [{\"nombre\": \"exact label text\", \"box_2d\": [ymin, xmin, ymax, xmax]}] normalized 0-1000. Ignore the legend box and the title.")
import time
for m in ["gemini-3-flash-preview", "gemini-flash-latest", "gemini-3-flash-preview", "gemini-flash-latest", "gemini-flash-lite-latest"]:
    time.sleep(5)
    rr = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent", headers={"x-goog-api-key": KEY}, timeout=240,
                       json={"contents": [{"parts": [{"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(b.getvalue()).decode()}}, {"text": prompt}]}],
                             "generationConfig": {"temperature": 0}})
    print(m, rr.status_code)
    if rr.ok:
        t = rr.json()["candidates"][0]["content"]["parts"][0]["text"]; print(t[:3000])
        (out / f"sitios-{m}.json").write_text(t); break
