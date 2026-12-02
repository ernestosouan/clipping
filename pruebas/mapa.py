import os, io, json, base64, re, requests, pathlib
from PIL import Image
KEY = os.environ["LLM_API_KEY"]; out = pathlib.Path("salida_img"); out.mkdir(exist_ok=True)
r = requests.get("https://www.powerpyx.com/wp-content/uploads/gta-6-full-world-map.png", timeout=120, headers={"User-Agent": "Mozilla/5.0"})
print("descarga", r.status_code, r.headers.get("content-type"), len(r.content))
im = Image.open(io.BytesIO(r.content)).convert("RGB"); print("tamaño", im.size)
im.thumbnail((3000, 3000)); im.save(out / "mapa.jpg", quality=88)
b = io.BytesIO(); im.save(b, "JPEG", quality=85)
SITIOS = ["Vice City", "Port Gellhorn", "Ocean Beach", "Little Cuba", "Key Lento", "Watson Bay", "Crosstown", "Kelly County", "Leonard County",
          "Mariana County", "Lummox County", "Vice-Dale County", "Ambrosia", "Mount Kalaga National Park", "Grassrivers", "Capri", "Southside", "Balsero"]
prompt = ("This is the official map of Leonida (GTA 6). For each place name below that is WRITTEN as a label on the map, return its location. "
          "Answer ONLY JSON: [{\"nombre\": \"...\", \"box_2d\": [ymin, xmin, ymax, xmax]}] with coordinates normalized 0-1000. Skip names that are not printed. "
          "Places: " + ", ".join(SITIOS))
for m in ["gemini-flash-latest", "gemini-3-flash-preview"]:
    rr = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent", headers={"x-goog-api-key": KEY}, timeout=240,
                       json={"contents": [{"parts": [{"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(b.getvalue()).decode()}}, {"text": prompt}]}],
                             "generationConfig": {"temperature": 0}})
    print(m, rr.status_code)
    if rr.ok:
        t = rr.json()["candidates"][0]["content"]["parts"][0]["text"]; print(t[:3000])
        (out / f"sitios-{m}.json").write_text(t); break
