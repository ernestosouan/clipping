"""VÍDEO PROPIO DIARIO (todo automático, sin Claude): Gemini busca en Google un dato REAL de GTA 6 (truco, curiosidad, secreto o
noticia) con fuentes, escribe el guion, video_propio.py lo anima con la voz de Charon y se deja en la cola de publicación de @mantkclips
(creador «Propios», que nunca se envía a campañas)."""
import json, os, re, sys, time, datetime, pathlib, requests

RAIZ = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))
import video_propio

SB, SK, KEY = os.environ["SUPABASE_URL"].rstrip("/"), os.environ["SUPABASE_SERVICE_KEY"], os.environ["LLM_API_KEY"]
H = {"apikey": SK} if SK.startswith("sb_") else {"apikey": SK, "Authorization": f"Bearer {SK}"}
ICONOS = ["dinero", "reloj", "policia", "mapa", "coche", "movil", "estrella", "casa", "mando", "compartir"]
FORMATOS = ["«N cosas que GTA 6 no te explica» (3 a 5 trucos o mecánicas útiles)",
            "«¿Sabías que…?» (una sola curiosidad o secreto sorprendente, contado con intriga y con 2-3 detalles)",
            "«N secretos / easter eggs de GTA 6» (3 a 4, sin spoilers de la historia)",
            "«Noticia de GTA 6» (lo último de Rockstar: actualización, evento, récord, dato oficial), contada con gancho"]

def sb(m, ruta, **kw):
    r = requests.request(m, f"{SB}/rest/v1/{ruta}", headers={**H, "Content-Type": "application/json", "Prefer": "return=representation"}, timeout=60, **kw)
    r.raise_for_status(); return r.json() if r.text else None

def ajuste(k, d=None):
    r = sb("GET", f"ajustes?clave=eq.{k}&select=valor"); return r[0]["valor"] if r else d

def poner(k, v):
    requests.post(f"{SB}/rest/v1/ajustes?on_conflict=clave", headers={**H, "Content-Type": "application/json", "Prefer": "resolution=merge-duplicates"},
                  json={"clave": k, "valor": v}, timeout=30)

MODELOS = [m for m in os.environ.get("MODELOS_GUION", "gemini-flash-latest,gemini-3-flash-preview,gemini-flash-lite-latest").split(",") if m]

def gemini_buscar(prompt):
    for intento in range(6):
        modelo = MODELOS[min(intento, len(MODELOS) - 1)] if intento < len(MODELOS) else MODELOS[-1]
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent",
                          headers={"x-goog-api-key": KEY, "Content-Type": "application/json"}, timeout=240,
                          json={"contents": [{"parts": [{"text": prompt}]}], "tools": [{"google_search": {}}],
                                "generationConfig": {"temperature": 0.9}})
        if r.status_code == 429: time.sleep(40); continue
        if r.status_code in (400, 404): print(modelo, r.status_code, r.text[:200]); continue  # modelo retirado o sin búsqueda: el siguiente
        r.raise_for_status(); j = r.json()["candidates"][0]
        texto = "".join(p.get("text", "") for p in j["content"]["parts"])
        fuentes = [c["web"]["uri"] for c in (j.get("groundingMetadata") or {}).get("groundingChunks", []) if c.get("web")]
        return texto, fuentes
    raise RuntimeError("Gemini sin respuesta")

def guion_nuevo(hechos):
    hoy = datetime.date.today()
    formato = FORMATOS[hoy.toordinal() % len(FORMATOS)]
    patrones = sb("GET", "patrones?activo=eq.true&categoria=in.(gancho_texto,titulo,caption)&order=peso.desc&limit=8&select=patron")
    prompt = f"""Eres guionista de una cuenta de TikTok/Reels en español de España sobre GTA 6 (salió el 19 de noviembre de 2026; hoy es {hoy}).
Busca en Google datos REALES y comprobables de GTA 6 publicados por medios o guías fiables (IGN, Kotaku, Rockstar, Eurogamer, PowerPyx, Alcasthq…).
Formato de hoy: {formato}.
NO repitas estos temas ya publicados: {json.dumps(hechos[-40:], ensure_ascii=False)}
Reglas: nada inventado ni rumores presentados como hechos; sin spoilers de la historia; nada de contenido sexual; tono de colega, frases cortas;
el vídeo dura 25-40 s → entre 65 y 100 palabras en total. La primera escena es el gancho (máx. 12 palabras, que obligue a seguir viendo).
La última escena SIEMPRE invita a compartir con un amigo concreto («Mándaselo a ese amigo que…»).
Patrones virales a seguir: {'; '.join(p['patron'] for p in patrones)}
Iconos disponibles para cada escena (elige el que mejor encaje): {', '.join(ICONOS)}.
Devuelve SOLO un JSON válido, sin texto alrededor, con esta forma:
{{"tema": "frase corta que identifique el tema para no repetirlo",
  "titulo": "título para YouTube/post, 40-70 caracteres, con 1 emoji al final",
  "caption": "1.ª línea gancho con emoji\\nlínea que invite a compartir\\n#gta6 #gtavi + 2-3 hashtags de nicho (máx. 5)",
  "escenas": [{{"tipo": "titulo", "texto": "lo que dice la voz", "rotulo": "TEXTO EN PANTALLA MAYÚSCULAS (máx. 6 palabras)", "icono": "mando"}},
              {{"tipo": "punto", "n": 1, "de": 3, "texto": "...", "rotulo": "...", "icono": "..."}},
              {{"tipo": "cierre", "texto": "Mándaselo a ese amigo que...", "rotulo": "MÁNDASELO A ESE AMIGO", "icono": "compartir"}}]}}
(En el formato «¿Sabías que…?» usa escenas tipo "punto" sin "n" ni "de".)"""
    texto, fuentes = gemini_buscar(prompt)
    m = re.search(r"\{.*\}", texto, re.S)
    if not m: raise ValueError("sin JSON: " + texto[:300])
    g = json.loads(m.group(0))
    pal = sum(len(e.get("texto", "").split()) for e in g.get("escenas", []))
    if not (3 <= len(g.get("escenas", [])) <= 8) or not (45 <= pal <= 130): raise ValueError(f"guion fuera de medida: {len(g.get('escenas', []))} escenas, {pal} palabras")
    for e in g["escenas"]:
        if e.get("icono") not in ICONOS: e["icono"] = "mando"
        e["rotulo"] = re.sub(r"[^\w ÁÉÍÓÚÜÑáéíóúüñ0-9¿?¡!.,:%$'-]", "", e.get("rotulo", "")).upper()[:60]
    g.update({"id": f"propio-{hoy:%Y%m%d}-{int(time.time()) % 10000}", "idioma": "es", "fuentes": fuentes[:8]})
    return g

def subir(local, remoto):
    with open(local, "rb") as f:
        r = requests.post(f"{SB}/storage/v1/object/{remoto}", headers={**H, "Content-Type": "video/mp4", "x-upsert": "true"}, data=f, timeout=600)
    r.raise_for_status(); return remoto

def main():
    if ajuste("stop") == "true" or ajuste("propios_activo", "true") != "true": print("propios desactivados"); return
    creador = sb("GET", "creadores?permiso_tipo=eq.propio&activo=eq.true&select=id&limit=1")
    if not creador: print("sin creador propio"); return
    try: hechos = json.loads(ajuste("propios_temas", "[]") or "[]")
    except ValueError: hechos = []
    for intento in range(3):
        try: g = guion_nuevo(hechos); break
        except Exception as e: print("guion:", e); time.sleep(20)
    else: raise SystemExit("no se pudo escribir el guion")
    ruta = RAIZ / "propios" / "guiones" / f"{g['id']}.json"; ruta.write_text(json.dumps(g, ensure_ascii=False, indent=1), encoding="utf-8")
    print("guion:", g["tema"], "|", g["titulo"])
    mp4 = video_propio.main(str(ruta))
    remoto = subir(mp4, f"clips/propios/{g['id']}.mp4")
    v = sb("POST", "videos", json={"creador_id": creador[0]["id"], "plataforma": "propio", "source_id": g["id"], "url": g["fuentes"][0] if g["fuentes"] else "propio",
                                   "titulo": g["tema"][:300], "estado": "CLIPS_LISTOS", "motivo": "vídeo propio: " + " | ".join(g["fuentes"][:3])[:280]})
    sb("POST", "clips", json={"video_id": v[0]["id"], "klap_project_id": g["id"], "titulo": g["caption"][:2000], "viralidad": 85, "mp4_url": remoto,
                              "estado": "LISTO", "idioma": "es", "motivo": f"propio · {g['tema']}"[:300]})
    poner("propios_temas", json.dumps((hechos + [g["tema"]])[-80:], ensure_ascii=False))
    print("en cola:", g["id"])

if __name__ == "__main__":
    main()
