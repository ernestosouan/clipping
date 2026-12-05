"""CLIPPER con AutoClip (gratis, MIT, github.com/zhouxiaoka/autoclip) – corre en GitHub Actions.
vídeo APROBADO (material oficial de la campaña) -> transcripción local (faster-whisper) -> AutoClip elige momentos
con un modelo barato (Gemini vía API compatible con OpenAI) -> export 9:16 con subtítulos -> Supabase Storage (bucket privado «clips»).
Nunca descarga de YouTube: solo enlaces directos o de Google Drive que da la campaña.
Modo prueba: si ajustes.prueba_pendiente = 'true', procesa prueba/prueba.mp4 (vídeo propio) y deja el resultado en ajustes.prueba_resultado."""
import os, sys, json, time, subprocess, re, pathlib, textwrap, requests

SB, KEY = os.environ.get("SUPABASE_URL", "").rstrip("/"), os.environ.get("SUPABASE_SERVICE_KEY", "")
if not SB or not KEY:
    print("Sin configurar (faltan secrets de Supabase)."); sys.exit(0)
if not os.environ.get("AUTOCLIP_API_KEY"):
    print("Sin LLM_API_KEY: AutoClip no puede elegir momentos."); sys.exit(0)

def _auth(k): return {"apikey": k} if k.startswith("sb_") else {"apikey": k, "Authorization": f"Bearer {k}"}
H = {**_auth(KEY), "Content-Type": "application/json"}
DATA = pathlib.Path(os.environ.get("AUTOCLIP_DATA_DIR", "ac-data")).resolve()

def sb(m, p, **kw):
    r = requests.request(m, f"{SB}/rest/v1/{p}", headers={**H, **kw.pop("headers", {})}, timeout=60, **kw)
    if r.status_code >= 300: raise RuntimeError(f"Supabase {r.status_code}: {r.text[:200]}")
    return r.json() if r.text else None
def ajuste(c, defecto=None):
    v = sb("GET", f"ajustes?clave=eq.{c}"); return v[0]["valor"] if v else defecto
def poner(c, v): sb("POST", "ajustes?on_conflict=clave", json={"clave": c, "valor": v}, headers={"Prefer": "resolution=merge-duplicates"})
def ajustar_peso(local, limite_mb=45):
    """El plan gratuito de Supabase no admite archivos de más de 50 MB: si el clip pesa más, se recodifica con el bitrate justo."""
    if os.path.getsize(local) <= limite_mb * 1024 * 1024: return local
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", local],
                               capture_output=True, text=True).stdout.strip() or 0)
    if dur <= 0: return local
    kbps = max(800, int(limite_mb * 8 * 1024 / dur * 0.92) - 128)
    salida = local + ".ligero.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", local, "-c:v", "libx264", "-preset", "veryfast", "-b:v", f"{kbps}k",
                    "-maxrate", f"{kbps}k", "-bufsize", f"{2 * kbps}k", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
                    "-movflags", "+faststart", salida], check=True, timeout=1500)
    return salida

_detector = None
PROHIBIDO = {"FEMALE_BREAST_EXPOSED", "FEMALE_GENITALIA_EXPOSED", "MALE_GENITALIA_EXPOSED", "BUTTOCKS_EXPOSED", "ANUS_EXPOSED"}
def contenido_seguro(local):
    """Instagram borró un clip por desnudos (escena de club de striptease de GTA): antes de subir cualquier clip se revisa
    1 fotograma cada 2 s con un detector de desnudos (también vale para desnudos dentro del juego). Si hay algo, el clip no se sube."""
    global _detector
    if ajuste("filtro_desnudos", "true") != "true": return True
    import tempfile, glob
    try:
        if _detector is None:
            from nudenet import NudeDetector
            _detector = NudeDetector()
        umbral = float(ajuste("umbral_desnudos", "0.45"))
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(local), "-vf", "fps=1/2,scale=640:-2", f"{d}/f%04d.jpg"],
                           check=True, timeout=600)
            for img in sorted(glob.glob(f"{d}/*.jpg")):
                for det in _detector.detect(img):
                    if det.get("class") in PROHIBIDO and float(det.get("score") or 0) >= umbral:
                        poner("clip_bloqueado_desnudos", f"{os.path.basename(str(local))}: {det.get('class')} {float(det.get('score')):.2f} en {os.path.basename(img)}")
                        return False
        return True
    except Exception as e:  # si el detector falla, NO se sube (mejor perder un clip que una sanción de la red)
        poner("filtro_desnudos_error", str(e)[:200]); return False

def subir(local, remoto):
    if not contenido_seguro(local): raise ValueError("BLOQUEADO_DESNUDOS: el detector encontró desnudos; clip descartado")
    local = ajustar_peso(local)
    with open(local, "rb") as f:
        r = requests.post(f"{SB}/storage/v1/object/clips/{remoto}", data=f, timeout=300,
                          headers={**_auth(KEY), "Content-Type": "video/mp4", "x-upsert": "true"})
    if r.status_code >= 300: raise RuntimeError(f"Storage {r.status_code}: {r.text[:200]}")
    try:  # miniatura: el fotograma del segundo 1,5, con el gancho amarillo ya en pantalla, al lado del vídeo (mismo nombre .jpg)
        jpg = str(local).rsplit(".", 1)[0] + "_portada.jpg"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "1.5", "-i", str(local), "-frames:v", "1", "-q:v", "3", jpg], check=True, timeout=60)
        with open(jpg, "rb") as f:
            requests.post(f"{SB}/storage/v1/object/clips/{remoto.rsplit('.', 1)[0]}.jpg", data=f, timeout=120,
                          headers={**_auth(KEY), "Content-Type": "image/jpeg", "x-upsert": "true"})
    except Exception as e: print("portada:", e)
    return f"clips/{remoto}"

def firmar(ruta, segundos=86400):  # enlace temporal (24 h) para que Ernesto vea el clip antes de publicar
    r = requests.post(f"{SB}/storage/v1/object/sign/{ruta}", json={"expiresIn": segundos}, timeout=30, headers={**_auth(KEY), "Content-Type": "application/json"})
    return (SB + "/storage/v1" + r.json().get("signedURL", "")) if r.ok else None

def autoclip(*args):
    base = ["autoclip", "--data-dir", str(DATA), *args]
    r = subprocess.run(base, capture_output=True, text=True, timeout=3000)
    try: out = json.loads(r.stdout) if r.stdout.strip() else {}
    except ValueError: out = {}
    if r.returncode != 0 or (isinstance(out, dict) and out.get("ok") is False):
        err = "\n".join(l for l in r.stderr.splitlines() if l.strip() and "SyncHttpxClientWrapper" not in l and "Exception ignored" not in l)
        print(f"autoclip {args[0]} falló ({r.returncode}):", ((out.get('error') if isinstance(out, dict) else '') or err)[-3000:], (r.stdout or "")[-1500:])
        raise RuntimeError(f"autoclip {args[0]} falló ({r.returncode}): {(out.get('error') if isinstance(out, dict) else '') or err[-280:]}")
    return out

def elegir_modelo():
    """Comprueba la clave y el modelo antes de gastar minutos (sin exponer la clave)."""
    k = os.environ["AUTOCLIP_API_KEY"]; base = ajuste("llm_base_url"); modelo = ajuste("llm_model")
    if k.startswith("sk-") and "googleapis" in base:  # es una clave de OpenAI
        base, modelo = "https://api.openai.com/v1/", "gpt-4.1-mini"
    r = requests.get(base.rstrip("/") + "/models", headers={"Authorization": f"Bearer {k}"}, timeout=30)
    ids = [m.get("id", "").replace("models/", "") for m in (r.json().get("data", []) if r.ok else [])]
    poner("llm_diagnostico", json.dumps({"tipo_clave": "gemini" if k.startswith("AIza") else ("openai" if k.startswith("sk-") else "otra"),
          "http": r.status_code, "error": None if r.ok else r.text[:300],
          "modelos_baratos": [i for i in ids if re.search(r"flash|mini", i)][:15]}, ensure_ascii=False))
    candidatos = [modelo] + [m for m in ("gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-flash-lite-latest", "gemini-3-flash-preview", "gpt-4.1-mini") if m in ids]
    pruebas = {}
    for m in dict.fromkeys(candidatos):  # prueba real mínima: el primero que responda 200 es el que se usa
        try:
            t = requests.post(base.rstrip("/") + "/chat/completions", timeout=45, headers={"Authorization": f"Bearer {k}"},
                              json={"model": m, "messages": [{"role": "user", "content": "Responde solo: ok"}], "max_tokens": 5})
            pruebas[m] = t.status_code if t.ok else f"{t.status_code}: {t.text[:160]}"
        except requests.RequestException as e:
            pruebas[m] = f"sin respuesta: {type(e).__name__}"; continue
        if t.ok: modelo = m; break
    else:
        poner("llm_pruebas", json.dumps(pruebas, ensure_ascii=False)[:2500])
        raise RuntimeError("ningún modelo responde con esta clave: " + json.dumps(pruebas, ensure_ascii=False)[:600])
    poner("llm_pruebas", json.dumps(pruebas, ensure_ascii=False)[:2500])
    return base, modelo

LLM = {}
def llm(prompt, max_tokens=60):
    """Llamada corta al modelo barato (Gemini). Si falla, devuelve '' y el clip sale sin gancho."""
    try:
        if "base" not in LLM: LLM["base"], LLM["modelo"] = elegir_modelo()
        r = requests.post(LLM["base"].rstrip("/") + "/chat/completions", timeout=60,
                          headers={"Authorization": f"Bearer {os.environ['AUTOCLIP_API_KEY']}"},
                          json={"model": LLM["modelo"], "max_tokens": max_tokens, "temperature": 0.7,
                                "messages": [{"role": "user", "content": prompt}]})
        return r.json()["choices"][0]["message"]["content"].strip() if r.ok else ""
    except Exception: return ""

def patrones():
    """Manual de patrones virales que el agente Analista va mejorando (tabla patrones)."""
    try: return sb("GET", "patrones?activo=eq.true&order=peso.desc&limit=25&select=categoria,patron,ejemplo")
    except Exception: return []

def generar_gancho(titulo, contexto, idioma="en"):
    if ajuste("gancho_activo", "true") != "true": return ""
    guia = "\n".join(f"- [{p['categoria']}] {p['patron']}" + (f" (ej.: {p['ejemplo']})" if p.get("ejemplo") else "") for p in patrones())
    t = llm(f"""Write ONE short on-screen hook text for a vertical short clip (TikTok / Reels / Shorts).
Language: {'Spanish' if idioma == 'es' else 'English'}. Max 7 words. No hashtags, no emojis, no quotes.
It must be true to what the clip shows: no invented facts, no fake promises.
Do NOT just describe the clip: make the viewer need to keep watching (curiosity, tension, what is at stake, a bold claim the clip proves).
Clip title: {titulo}
What happens: {contexto}
Viral patterns that work best right now (follow them):
{guia or '- Start with tension or curiosity; say what is at stake.'}
Answer with only the hook text.""")
    t = re.sub(r'["“”#*]', "", t).strip().split("\n")[0].strip()
    return t[:60]

def fuente_gancho():
    """Tipografía de los ganchos virales (gruesa y condensada, estilo TikTok). La descarga el workflow; si falta, otra gruesa."""
    import glob
    for f in [os.path.join(os.path.dirname(os.path.abspath(__file__)), "fuentes", "Anton-Regular.ttf"),
              *sorted(glob.glob("/usr/share/fonts/**/Montserrat-Black.*", recursive=True)),
              *sorted(glob.glob("/usr/share/fonts/**/Montserrat-ExtraBold.*", recursive=True)),
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]:
        if os.path.exists(f): return f
    return "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

def poner_gancho(src, texto, salida):
    """Texto gancho arriba del vídeo (como los clips que más ven). Si algo falla, devuelve el vídeo sin tocar.
    Cada línea va en su propio drawtext: el salto de línea dentro de un mismo texto salía dibujado como un cuadrado."""
    texto = re.sub(r"[^0-9A-Za-zÀ-ÿ¿¡!?.,:;'’()&%$€+\-/ ]", "", texto or "")  # sin emojis ni símbolos raros
    texto = re.sub(r"\s+", " ", texto).strip()
    if not texto: return src
    try:
        fuente = fuente_gancho(); condensada = "Anton" in fuente
        tam = int(ajuste("gancho_tamano", "88" if condensada else "64"))
        lineas = textwrap.wrap(texto.upper(), 20 if condensada else 17)[:3]
        y0 = GANCHO_Y.get(src, 192)  # el montaje decide (pantalla partida: justo encima del juego)
        color = ajuste("gancho_color", "0xFFE600")  # amarillo: el estilo de los reels de GTA 6 que se hacen virales (p. ej. 1,4M con 67 seguidores)
        seg = int(ajuste("gancho_segundos", "0") or 0)  # 0 = todo el clip
        filtros = []
        for i, linea in enumerate(lineas):
            tf = f"{salida}.{i}.txt"
            with open(tf, "w", encoding="utf-8") as f: f.write(linea)  # sin salto de línea
            filtros.append(f"drawtext=textfile={tf}:fontfile={fuente}:fontsize={tam}:fontcolor={color}:borderw=7:bordercolor=black"
                           f":shadowcolor=black@0.6:shadowx=3:shadowy=4:x=(w-text_w)/2:y={y0}+{i}*{int(tam * 1.18)}"
                           + (f":enable='lt(t,{seg})'" if seg > 0 else ""))
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-vf", ",".join(filtros), "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
                        "-maxrate", "4500k", "-bufsize", "9000k", "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", salida],
                       check=True, timeout=1200)
        return salida
    except Exception as e:
        poner("gancho_error", str(e)[:300]); return src

def guia_patrones(*categorias):
    pats = [p for p in patrones() if not categorias or p["categoria"] in categorias]
    return "\n".join(f"- {p['patron']}" + (f" (ej.: {p['ejemplo']})" if p.get("ejemplo") else "") for p in pats)

_whisper = None
def acortar(src, salida, titulo, motivo):
    """Los Shorts virales duran 15-40 s y empiezan en lo más fuerte. AutoClip saca clips de 50-90 s: aquí se elige, con la
    transcripción y el manual de patrones, el mejor tramo (gancho en el segundo 0, final con el remate) y se recorta."""
    global _whisper
    # Límites duros (seguridad); la duración ideal la marcan los patrones «duracion» del Analista, que el modelo sigue.
    dmax, dmin = float(ajuste("duracion_max_s", "60")), float(ajuste("duracion_min_s", "12"))
    total = duracion(src)
    if total <= float(ajuste("duracion_sin_recorte_s", "25")): return src, None
    try:
        if _whisper is None:
            _whisper = modelo_whisper()
        segs, _ = _whisper.transcribe(src, vad_filter=True)
        lineas = [f"[{s.start:.1f}-{s.end:.1f}] {s.text.strip()}" for s in segs][:120]
    except Exception as e:
        poner("acortar_error", str(e)[:200]); lineas = []
    ini, fin = 0.0, dmax
    if lineas:
        r = llm(f"""You cut viral YouTube Shorts / TikToks. From this clip ({total:.0f} s) pick ONE continuous segment. Its length MUST follow the duration patterns below (hard limits {dmin:.0f}-{dmax:.0f} s).
It must START exactly on the strongest moment (a shocking line, action, reaction or question: no build-up, no intro) and END right after the payoff/punchline.
Viral patterns to follow:
{guia_patrones('momento', 'duracion') or '- Start in the action. 20-40 s. Loopable ending.'}
Clip title: {titulo}
Why it is interesting: {motivo}
Transcript with seconds:
{chr(10).join(lineas)[:5000]}
Answer ONLY: start_seconds,end_seconds""", max_tokens=20)
        m = re.search(r"([\d.]+)\s*,\s*([\d.]+)", r or "")
        if m: ini, fin = float(m[1]), float(m[2])
    ini = max(0.0, min(ini, total - dmin)); fin = min(total, max(fin, ini + dmin))
    if fin - ini > dmax + 2: fin = ini + dmax
    try:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{ini:.2f}", "-i", src, "-t", f"{fin - ini:.2f}",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
                        "-movflags", "+faststart", salida], check=True, timeout=600)
        return salida, (ini, fin)
    except Exception as e:
        poner("acortar_error", str(e)[:200]); return src, None

def generar_titulo(titulo, contexto, gancho, idioma="en"):
    """Título viral (YouTube Shorts / texto del post): curiosidad + tema reconocible, sin mentir."""
    if ajuste("titulo_viral", "true") != "true": return titulo
    t = llm(f"""Write ONE title for a short vertical clip (YouTube Shorts title and first line of the TikTok/Instagram caption).
Language: {'Spanish' if idioma == 'es' else 'English'}. 40-70 characters (plus emojis only if the patterns ask for them, max 2). No hashtags, no quotes.
Make people need to watch: curiosity gap, stakes, surprise or a bold claim the clip proves. Put the recognisable topic/name early (e.g. GTA 6, the streamer).
It must be true to the clip: no invented facts. Do not repeat the on-screen hook word for word.
Viral title patterns that work now:
{guia_patrones('titulo', 'caption') or '- Curiosity + concrete subject. Short. Present tense.'}
Original title: {titulo}
What happens: {contexto}
On-screen hook: {gancho}
Answer with only the title.""", max_tokens=40)
    t = re.sub(r'["“”#*]', "", t or "").strip().split("\n")[0].strip()
    t = re.sub(r"[\x00-\x1f\u200b-\u200f\u2028-\u202e\ufeff]", "", t).strip()  # solo caracteres invisibles; los emojis se ven bien en el post
    return t[:100] if len(t) >= 15 else titulo

def modelo_whisper():
    global _whisper
    if _whisper is None:
        from faster_whisper import WhisperModel
        _whisper = WhisperModel("base", device="cpu", compute_type="int8", download_root=str(DATA / "whisper-models"))
    return _whisper

GANCHO_Y = {}  # salida → altura (px) donde va el gancho según el montaje

def dimensiones(p):
    wh = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(p)],
                        capture_output=True, text=True).stdout.strip().split(",")
    return int(wh[0]), int(wh[1])

def buscar_camara(p, W, H):
    """Caja (x, y, w, h) en píxeles de la cara más grande que aparece en al menos 2 de 3 fotogramas (la cámara del streamer)."""
    global _detector
    import tempfile
    if _detector is None:
        from nudenet import NudeDetector
        _detector = NudeDetector()
    caras = []
    with tempfile.TemporaryDirectory() as d:
        dur = duracion(p) or 30
        for i, t in enumerate((dur * 0.2, dur * 0.5, dur * 0.8)):
            subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{t:.1f}", "-i", str(p), "-frames:v", "1", f"{d}/c{i}.jpg"], timeout=120)
            if os.path.exists(f"{d}/c{i}.jpg"):
                mejor = [det["box"] for det in _detector.detect(f"{d}/c{i}.jpg")
                         if det.get("class", "").startswith("FACE") and float(det.get("score") or 0) >= 0.4]
                if mejor: caras.append(max(mejor, key=lambda b: b[2] * b[3]))
    if len(caras) < 2: return None
    cx = sorted(b[0] + b[2] / 2 for b in caras)[len(caras) // 2]; cy = sorted(b[1] + b[3] / 2 for b in caras)[len(caras) // 2]
    fw = sorted(b[2] for b in caras)[len(caras) // 2]; fh = sorted(b[3] for b in caras)[len(caras) // 2]
    # Solo si parece una cámara superpuesta (cara pequeña respecto al vídeo); una cara enorme = escena del juego o vídeo a cámara
    if fw > W * 0.22: return None
    return (cx - fw / 2, cy - fh / 2, fw, fh)

def a_trozos(segs, palabras=3):
    """Subtítulos estilo TikTok: trozos de 2-3 palabras repartidos en el tiempo de cada frase."""
    out = []
    for a, b, t in segs:
        ws = t.split()
        if not ws: continue
        grupos = [ws[i:i + palabras] for i in range(0, len(ws), palabras)]
        paso = (b - a) / len(grupos)
        for k, g in enumerate(grupos): out.append((a + k * paso, a + (k + 1) * paso, " ".join(g)))
    return out

def transcribir(p, idioma=None):
    """Trozos (inicio, fin, texto) con tiempos por palabra cuando se puede."""
    segs, _ = modelo_whisper().transcribe(str(p), language=idioma if idioma in ("es", "en") else None, vad_filter=True, word_timestamps=True)
    trozos = []
    for sg in segs:
        ws = [w for w in (sg.words or []) if w.word.strip()]
        if not ws: trozos += a_trozos([(sg.start, sg.end, sg.text.strip())]); continue
        for i in range(0, len(ws), 3):
            g = ws[i:i + 3]; trozos.append((g[0].start, g[-1].end, "".join(w.word for w in g).strip()))
    return trozos

def escribir_ass(trozos, ruta, y):
    def t(x): h, r = divmod(max(0.0, x), 3600); m, s_ = divmod(r, 60); return f"{int(h)}:{int(m):02}:{s_:05.2f}"
    fuente = "Anton" if "Anton" in fuente_gancho() else "DejaVu Sans"
    tam = int(ajuste("subtitulos_tamano", "78" if fuente == "Anton" else "60"))
    lineas = ["[Script Info]", "ScriptType: v4.00+", "PlayResX: 1080", "PlayResY: 1920", "", "[V4+ Styles]",
              "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
              f"Style: S,{fuente},{tam},&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,{-1 if fuente != 'Anton' else 0},0,0,0,100,100,1,0,1,6,2,5,40,40,0,1",
              "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    for a, b, txt in trozos:
        txt = re.sub(r"[{}\\]", "", txt).upper()
        if txt: lineas.append(f"Dialogue: 0,{t(a)},{t(b)},S,,0,0,0,,{{\\pos(540,{y})}}{txt}")
    with open(ruta, "w", encoding="utf-8") as f: f.write("\n".join(lineas) + "\n")

def montar_vertical(src, salida, trozos=None, idioma=None):
    """Montaje viral 1080x1920 (como las cuentas de GTA 6 con millones de visitas):
    - streamer con cámara → PANTALLA PARTIDA: su cámara arriba (1/3) y el juego llenando la parte de abajo (2/3);
    - sin cámara → juego ampliado (encuadre_horizontal) con fondo desenfocado;
    - vídeo ya vertical → se respeta.
    Subtítulos grandes de 2-3 palabras (Anton, blanco con borde) y deja apuntado dónde va el gancho."""
    W, H = dimensiones(src)
    if trozos is None:
        try: trozos = transcribir(src, idioma)
        except Exception as e: poner("subtitulos_error", str(e)[:200]); trozos = []
    cam = None
    if W > H and ajuste("pantalla_partida", "true") == "true":
        try: cam = buscar_camara(src, W, H)
        except Exception as e: poner("encuadre_error", str(e)[:200])
    alto_cam = int(ajuste("alto_camara_px", "640"))
    if cam:
        x, y, fw, fh = cam
        # Zona de la cámara: bastante más grande que la cara (hombros, gestos y el marco de la webcam enteros), centrada en la cara
        f = float(ajuste("camara_factor", "4.8"))
        ch = min(H, max(fh * f * 0.62, fw * f * alto_cam / 1080)); cw = min(W, ch * 1080 / alto_cam); ch = cw * alto_cam / 1080
        cx = min(max(0, x + fw / 2 - cw / 2), W - cw); cy = min(max(0, y + fh * 0.45 - ch / 2), H - ch)
        gh = 1920 - alto_cam; gw = min(W, H * 1080 / gh)  # juego: recorte central que llena 1080 x gh
        grafo = (f"[0:v]split[c][g];[c]crop={int(cw)}:{int(ch)}:{int(cx)}:{int(cy)},scale=1080:{alto_cam}[cam];"
                 f"[g]crop={int(gw)}:{int(min(H, gw * gh / 1080))}:{int((W - gw) / 2)}:0,scale=1080:{gh},setsar=1[jue];[cam][jue]vstack[base]")
        y_gancho, y_subs = alto_cam + 30, alto_cam + int(gh * 0.70)
    elif W > H:
        fc = encuadre_horizontal(src)[1]
        grafo = fc + "[base]"
        y_gancho, y_subs = int(1920 * 0.10), int(1920 * 0.77)
    else:
        grafo = "[0:v]scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2[base]"
        y_gancho, y_subs = int(1920 * 0.10), int(1920 * 0.72)
    if trozos:
        ass = salida + ".ass"; escribir_ass(trozos, ass, y_subs)
        fdir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fuentes")
        grafo += f";[base]subtitles={ass.replace(':', chr(92) + ':')}" + (f":fontsdir={fdir}" if os.path.isdir(fdir) else "") + "[out]"
    else:
        grafo += ";[base]null[out]"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-filter_complex", grafo, "-map", "[out]", "-map", "0:a?",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-maxrate", "4500k", "-bufsize", "9000k", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", salida], check=True, timeout=1200)
    GANCHO_Y[salida] = y_gancho
    return salida

def encuadre_horizontal(p):
    """Vídeo horizontal → vertical con el juego lo MÁS GRANDE posible sin perder al streamer:
    se amplía (ajustes.encuadre_zoom, 1.35 por defecto: el juego se ve un 35% más grande; más zoom podría cortar subtítulos largos) y el recorte
    lateral se coloca de forma que la cámara del streamer (cara detectada en 3 fotogramas) quede dentro. Fondo desenfocado."""
    global _detector
    z = max(1.0, min(2.0, float(ajuste("encuadre_zoom", "1.35"))))
    W = int(round(1080 * z / 2) * 2); X = (W - 1080) // 2
    try:
        import tempfile, glob
        if _detector is None:
            from nudenet import NudeDetector
            _detector = NudeDetector()
        caras = []
        with tempfile.TemporaryDirectory() as d:
            dur = duracion(p) or 30
            for i, t in enumerate((dur * 0.2, dur * 0.5, dur * 0.8)):
                subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{t:.1f}", "-i", str(p), "-frames:v", "1", "-vf", "scale=960:-2", f"{d}/c{i}.jpg"], timeout=120)
                if os.path.exists(f"{d}/c{i}.jpg"):
                    for det in _detector.detect(f"{d}/c{i}.jpg"):
                        if det.get("class", "").startswith("FACE") and float(det.get("score") or 0) >= 0.4:
                            x, y, w, h = det["box"]; caras.append((x / 960, (x + w) / 960))
        if caras:
            caras.sort(key=lambda c: c[1] - c[0], reverse=True)
            izq, der = caras[0]  # la cara más grande (la del streamer en su cámara)
            margen = 0.10  # deja la cámara completa, no solo la cara
            if izq * W - margen * W < X: X = max(0, int((izq - margen) * W))
            elif der * W + margen * W > X + 1080: X = min(W - 1080, int((der + margen) * W) - 1080)
    except Exception as e:
        poner("encuadre_error", str(e)[:200])
    return ["-filter_complex", "[0:v]split[a][b];[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=24:2,"
            f"eq=brightness=-0.08[f];[b]scale={W}:-2,crop=1080:ih:{X}:0[v];[f][v]overlay=(W-w)/2:(H-h)/2"]

def modo_musica(video_path, etiqueta, max_clips, idioma="en"):
    """Material sin voz (actuaciones en directo, música): los momentos más fuertes del audio (estribillos, subidas, aplausos)
    en tramos de ~35 s, con el mismo montaje viral (subtítulos de la letra si Whisper la entiende, gancho y título)."""
    largo = float(ajuste("musica_segundos", "35"))
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(video_path), "-vn", "-af",
                        "aresample=8000,asetnsamples=8000,astats=metadata=1:reset=1,ametadata=print:key=lavfi.astats.Overall.RMS_level:file=-",
                        "-f", "null", "-"], capture_output=True, text=True, timeout=1800)
    rms = [float(x) if x not in ("-inf", "inf") else -90.0 for x in re.findall(r"RMS_level=(-?[\d.]+|-inf)", r.stdout)]
    if len(rms) < largo: return []
    w = int(largo); medias = [(sum(rms[i:i + w]) / w, i) for i in range(0, len(rms) - w, 5)]
    elegidos = []
    for m, i in sorted(medias, reverse=True):
        if all(abs(i - j) >= w for _, j in elegidos): elegidos.append((m, i))
        if len(elegidos) >= max(1, min(int(max_clips or 3), int(ajuste("clips_max_por_video", "5")))): break
    salida = []
    for n, (m, i) in enumerate(sorted(elegidos, key=lambda x: x[1]), 1):
        try:
            tramo = f"/tmp/musica_{etiqueta}_{n}.mp4"
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(i), "-t", str(largo), "-i", str(video_path), "-c:v", "libx264",
                            "-preset", "veryfast", "-crf", "18", "-c:a", "aac", "-b:a", "160k", tramo], check=True, timeout=900)
            ligero = tramo + ".web.mp4"; montar_vertical(tramo, ligero, idioma=idioma)
            motivo = "Live performance: the loudest moment of the show (chorus or crowd reaction)"
            gancho = generar_gancho("Live performance highlight", motivo, idioma)
            final = poner_gancho(ligero, gancho, tramo + ".gancho.mp4")
            titulo = generar_titulo("Live performance highlight", motivo, gancho, idioma)
            salida.append({"id": f"m{n}", "title": titulo, "reason": motivo, "start_time": i, "end_time": i + largo, "score_100": 70,
                           "gancho": gancho if final != ligero else None, "storage": subir(final, f"{etiqueta}/m{n}.mp4")})
        except Exception as e:
            poner("clip_error", f"{etiqueta}:m{n}: {str(e)[:300]}")
    return salida

def procesar(video_path, etiqueta, max_clips, idioma="en", foco=None):
    base, modelo = elegir_modelo()
    prov = ["--provider", "openai", "--base-url", base, "--model", modelo]  # (no llamarlo llm: tapa la función llm)
    try:
        res = autoclip("run", str(video_path), "--category", "entertainment", "--min-score", ajuste("min_puntuacion_autoclip", "0.6"),
                       "--no-db", "--json", *prov)
    except RuntimeError as e:
        if "没有字幕" in str(e) or "no subtit" in str(e).lower():  # sin voz que analizar (conciertos, música): modo música
            return {}, modo_musica(video_path, etiqueta, max_clips, idioma)
        raise
    todos = sorted(res.get("clips", []), key=lambda c: c.get("score", 0), reverse=True)
    # Nº de clips VARIABLE según la viralidad: siempre los clips_min mejores; además todos los que pasen
    # umbral_viral (0-100), hasta clips_max. Vídeo flojo → 1-2 clips; vídeo con muchos momentos buenos → hasta 5.
    p100 = lambda c: c.get("score_100") if c.get("score_100") is not None else round(100 * float(c.get("score") or 0))
    bruto = [(p100(c), (c.get("title") or "")[:70]) for c in todos[:8]]; rechazados = []
    if foco:  # solo momentos que cumplan el foco de la campaña (p. ej. «solo GTA 6»), salvo algo MUY viral
        fuera = float(ajuste("umbral_fuera_foco", "90")); ok = []
        for c in todos[:12]:
            if p100(c) >= fuera: ok.append(c); continue
            dicho = str(c.get("transcript") or c.get("text") or c.get("transcription") or "")[:700]
            r = llm(f"""The source video is a stream/video that the campaign allows clipping. Campaign rules: {foco[:600]}
Candidate clip title: {c.get('title')}
Why it was picked: {c.get('reason')}
What is said: {dicho}
Gameplay moments, in-game events, missions, chases, in-game news, funny reactions WHILE playing all count as on-topic.
Is this clip CLEARLY OFF-TOPIC (e.g. pure off-game talk, a stream intro/outro or goodbye, sponsor read, unrelated IRL segment)? Answer only YES or NO.""", max_tokens=5)
            if not r or not r.strip().upper().startswith("Y"): ok.append(c)  # solo se descarta lo claramente fuera de tema
            else: rechazados.append((c.get("title") or "")[:70])
        todos = ok
    sensible = re.compile(r"strip ?club|stripper|lap ?dance|pole danc|naked|nude|nudity|topless|\bsex|porn|hooker|prostitut|onlyfans|desnud|stripteas", re.I)
    antes = len(todos)
    todos = [c for c in todos if not sensible.search(" ".join(str(c.get(k) or "") for k in ("title", "reason", "transcript", "text")))]
    if len(todos) < antes: rechazados.append(f"{antes - len(todos)} por contenido sexual o desnudos")
    cmin, cmax = int(ajuste("clips_min_por_video", "1")), int(ajuste("clips_max_por_video", "5"))
    umbral = float(ajuste("umbral_viral", "75"))
    clips = todos[:cmin] + [c for c in todos[cmin:cmax] if p100(c) >= umbral]
    poner("clips_ultimo_video", json.dumps({"etiqueta": etiqueta, "autoclip": bruto, "fuera_de_foco": rechazados, "error_autoclip": str(res.get("error") or "")[:200], "claves": list(res.keys())[:10],
          "audio": subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_name", "-of", "csv=p=0", str(video_path)], capture_output=True, text=True).stdout.strip()[:40],
          "segundos": round(duracion(video_path)),
          "candidatos": len(todos), "hechos": len(clips),
          "puntuaciones": [p100(c) for c in todos[:10]], "umbral": umbral}))
    if not clips: return res, []
    ex = autoclip("export", res["project_id"], "--preset", "shorts", "--no-title", "--no-subtitles", *sum([["--clip", str(c["id"])] for c in clips], []), "--json")
    filas = ex if isinstance(ex, list) else ex.get("results") or ex.get("clips") or []
    rutas = {str(f.get("id") or f.get("clip_id")): f.get("path") for f in filas if isinstance(f, dict)}
    salida = []
    for c in clips:
        p = rutas.get(str(c["id"])) or c.get("file")
        try:
            if p and os.path.exists(p):
                p, tramo = acortar(p, f"{p}.corto.mp4", c.get("title") or "", c.get("reason") or "")
                if tramo and segundos(c.get("start_time")) is not None:  # la versión traducida usa el mismo tramo corto
                    t0 = segundos(c.get("start_time")); c = {**c, "start_time": round(t0 + tramo[0], 2), "end_time": round(t0 + tramo[1], 2)}
                ligero = f"{p}.web.mp4"  # el plan gratuito de Supabase admite hasta 50 MB por archivo
                montar_vertical(p, ligero, idioma=idioma)  # pantalla partida o juego ampliado + subtítulos grandes
                gancho = generar_gancho(c.get("title") or "", c.get("reason") or "", idioma)
                final = poner_gancho(ligero, gancho, f"{p}.gancho.mp4")
                c = {**c, "title_original": c.get("title"), "title": generar_titulo(c.get("title") or "", c.get("reason") or "", gancho, idioma)}
                salida.append({**c, "gancho": gancho if final != ligero else None, "storage": subir(final, f"{etiqueta}/{c['id']}.mp4")})
        except Exception as e:  # un clip que falla no tumba a los demás
            poner("clip_error", f"{etiqueta}:{c.get('id')}: {str(e)[:300]}")
    return res, salida

def segundos(t):
    """'83.5', 83.5 o '00:01:23.5' -> 83.5"""
    if t is None: return None
    if isinstance(t, (int, float)): return float(t)
    partes = [float(x) for x in str(t).replace(",", ".").split(":")]
    return sum(v * 60 ** i for i, v in enumerate(reversed(partes)))

def traducir_lineas(lineas, idioma):
    """Traduce subtítulos línea a línea (mismo número de líneas). Si algo no cuadra devuelve None y no se hace la versión."""
    if not lineas: return None
    nombre = {"es": "Spanish (Spain, natural and casual, like a Spanish gaming clipper)", "en": "English"}.get(idioma, idioma)
    texto = "\n".join(f"{i}|{l}" for i, l in enumerate(lineas, 1))
    r = llm(f"""Translate these video subtitles into {nombre}. Keep the meaning and the tone (jokes, slang, hype).
Keep names of people, games and places as they are. Keep it short: they are on-screen subtitles.
Answer ONLY with the same numbered lines in the format N|translation, one per line, same count ({len(lineas)}).
{texto}""", max_tokens=min(4000, 80 + 60 * len(lineas)))
    sal = {}
    for l in r.splitlines():
        m = re.match(r"\s*(\d+)\s*\|\s*(.*)", l)
        if m: sal[int(m.group(1))] = m.group(2).strip()
    if len(sal) < len(lineas) * 0.9: return None
    return [sal.get(i) or lineas[i - 1] for i in range(1, len(lineas) + 1)]

def corte_manual(src, inicio, fin, salida, idioma=None, traducir_a=None):
    """Corte vertical 1080x1920 con fondo desenfocado, vídeo centrado y subtítulos del propio audio (Whisper local).
    Con traducir_a ('es'), los subtítulos salen traducidos (misma voz, sin doblaje)."""
    tramo = salida + ".tramo.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(inicio), "-to", str(fin), "-i", src, "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", "18", "-c:a", "aac", "-b:a", "160k", tramo], check=True, timeout=900)
    segs, _ = modelo_whisper().transcribe(tramo, language=idioma if idioma in ("es", "en") else None)  # subtítulos en el idioma de la campaña (es/en)
    def ts(t): h, r = divmod(t, 3600); m, s_ = divmod(r, 60); return f"{int(h):02}:{int(m):02}:{int(s_):02},{int((s_ % 1) * 1000):03}"
    segs = [(sg.start, sg.end, sg.text.strip()) for sg in segs]
    if traducir_a:
        tr = traducir_lineas([t for _, _, t in segs], traducir_a)
        if not tr: raise RuntimeError("TRADUCCION_FALLIDA")
        with open(salida + ".original.txt", "w", encoding="utf-8") as f: f.write(" ".join(t for _, _, t in segs))
        segs = [(a, b, t) for (a, b, _), t in zip(segs, tr)]
    srt = salida + ".srt"  # se guarda para leer lo que se dice (gancho de la versión)
    with open(srt, "w", encoding="utf-8") as f:
        for i, (a, b, t) in enumerate(segs, 1): f.write(f"{i}\n{ts(a)} --> {ts(b)}\n{t}\n\n")
    montar_vertical(tramo, salida, trozos=a_trozos(segs))
    GANCHO_Y[salida] = GANCHO_Y.get(salida, 192)
    return salida

PLATAFORMAS = r"(youtube\.com|youtu\.be|twitch\.tv|kick\.com|tiktok\.com|instagram\.com|x\.com|twitter\.com|facebook\.com|rumble\.com)"
VIDEO_EXT = (".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi", ".mxf")

def duracion(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    try: return float(r.stdout.strip())
    except ValueError: return 0.0

def _mayor_video(carpeta):
    vids = [f for f in pathlib.Path(carpeta).rglob("*") if f.is_file() and f.suffix.lower() in VIDEO_EXT]
    if not vids: raise RuntimeError("el material no contiene ningún vídeo")
    return max(vids, key=lambda f: f.stat().st_size)

def bajar_enlace(url, destino, inicio=None, fin=None):
    """Material que la campaña da como enlace (directo o vídeo de YouTube, Twitch, Kick…): lo baja con yt-dlp, como máximo 1080p.
    Si las reglas solo permiten un tramo, baja solo ese tramo (un directo de 8 horas no se baja entero)."""
    import subprocess
    destino = pathlib.Path(destino); destino.unlink(missing_ok=True)
    cmd = ["yt-dlp", "--no-playlist", "--no-progress", "-f", "bv*[height<=1080]+ba/b[height<=1080]/b", "--merge-output-format", "mp4",
           "-o", str(destino), "--retries", "3", "--socket-timeout", "30", "--js-runtimes", "node"]
    if inicio or fin:
        cmd += ["--download-sections", f"*{float(inicio or 0)}-{float(fin) if fin else 'inf'}", "--force-keyframes-at-cuts"]
    r = subprocess.run(cmd + [url], capture_output=True, text=True, timeout=5400)
    if r.returncode != 0 or not destino.exists() or destino.stat().st_size < 100_000:
        err = (r.stderr or r.stdout)[-400:]
        if re.search(r"Sign in to confirm|not a bot|429|HTTP Error 403", err):
            raise RuntimeError("BLOQUEO_PLATAFORMA: la web bloqueó la descarga desde GitHub (" + err.strip().splitlines()[-1][:200] + "). Radar puede descargarlo en Chrome a la carpeta de Drive si la campaña lo permite.")
        raise RuntimeError("no se pudo bajar el enlace con yt-dlp: " + err.strip()[-300:])
    return destino

def duracion_remota(url):
    """Duración en segundos de un vídeo por enlace (sin bajarlo), o None si no se sabe."""
    import subprocess
    try:
        r = subprocess.run(["yt-dlp", "--no-playlist", "--skip-download", "--print", "duration", "--js-runtimes", "node", url],
                           capture_output=True, text=True, timeout=120)
        return float(r.stdout.strip().splitlines()[-1])
    except Exception: return None

def descargar(url, destino, inicio=None, fin=None):
    """Descarga el material oficial, venga como venga. Formatos automáticos: archivo o carpeta de Google Drive, Dropbox,
    OneDrive/SharePoint con enlace de descarga, enlace directo a .mp4/.mov, .zip con vídeos dentro, y vídeos de YouTube, Twitch,
    Kick y demás webs (con yt-dlp, solo el material que la campaña da y autoriza a clipear). Devuelve True si ya bajó solo el tramo."""
    destino = pathlib.Path(destino)
    if re.search(PLATAFORMAS, url):
        bajar_enlace(url, destino, inicio, fin); return bool(inicio or fin)
    tmp = pathlib.Path(f"dl_{destino.stem}"); tmp.mkdir(exist_ok=True)
    if "drive.google.com" in url:
        import gdown
        if "/folders/" in url:  # carpeta compartida: baja todo y se queda con el vídeo más grande
            gdown.download_folder(url=url, output=str(tmp), quiet=True, use_cookies=False)
            bajado = _mayor_video(tmp)
        else:
            m = re.search(r"/d/([A-Za-z0-9_-]{20,})|[?&]id=([A-Za-z0-9_-]{20,})", url)
            fid = next(g for g in m.groups() if g) if m else None
            out = gdown.download(id=fid, output=str(tmp) + "/", quiet=True) if fid else gdown.download(url=url, output=str(tmp) + "/", quiet=True, fuzzy=True)
            if not out: raise RuntimeError("no se pudo descargar de Google Drive (¿está compartido como «cualquier persona con el enlace»?)")
            bajado = pathlib.Path(out)
    else:
        if "dropbox.com" in url: url = re.sub(r"([?&])dl=0", r"\1dl=1", url) if "dl=0" in url else url + ("&" if "?" in url else "?") + "dl=1"
        if ("1drv.ms" in url or "sharepoint.com" in url or "onedrive.live.com" in url) and "download=1" not in url:
            url += ("&" if "?" in url else "?") + "download=1"
        with requests.get(url, stream=True, timeout=600, allow_redirects=True) as r:
            r.raise_for_status()
            tipo = r.headers.get("content-type", "")
            if "text/html" in tipo:  # una página web: quizá es un reproductor que yt-dlp sabe leer (Vimeo, Dailymotion, Streamable…)
                try:
                    bajar_enlace(url, destino); return False
                except RuntimeError as e:
                    if str(e).startswith("BLOQUEO_PLATAFORMA"): raise
                raise RuntimeError("NECESITA_NAVEGADOR: el enlace abre una página web (Frame.io, MediaSilo, WeTransfer, Box, Mega…); Radar debe descargarlo en Chrome a la carpeta de Drive")
            nombre = re.search(r'filename="?([^";]+)', r.headers.get("content-disposition", ""))
            bajado = tmp / (nombre.group(1) if nombre else "material" + (".zip" if "zip" in tipo else ".mp4"))
            with open(bajado, "wb") as f:
                for b in r.iter_content(1 << 20): f.write(b)
    if bajado.suffix.lower() == ".zip" or zipfile_es(bajado):
        import zipfile
        with zipfile.ZipFile(bajado) as z: z.extractall(tmp / "zip")
        bajado = _mayor_video(tmp / "zip")
    if duracion(bajado) <= 0: raise RuntimeError("lo descargado no es un vídeo válido")
    bajado.replace(destino)

def zipfile_es(p):
    try:
        with open(p, "rb") as f: return f.read(4) == b"PK\x03\x04"
    except OSError: return False

def recortar(src, inicio, fin, salida):
    """Si la campaña solo permite un tramo (p. ej. «desde 2:56:29»), recorta antes de buscar momentos (sin recodificar)."""
    args = ["ffmpeg", "-y", "-loglevel", "error"] + (["-ss", str(inicio)] if inicio else []) + ["-i", str(src)] + (["-t", str(fin - (inicio or 0))] if fin else []) + ["-c", "copy", str(salida)]
    subprocess.run(args, check=True, timeout=1800); return pathlib.Path(salida)

def version_traducida(v, src, cl, original, idioma, otra, estado="LISTO"):
    """Segunda versión del mismo clip: misma imagen y voz original, subtítulos y gancho traducidos (sin doblaje).
    Se publica solo en la cuenta de ese idioma (perfiles_idioma); el original va a la suya."""
    ini, fin = segundos(cl.get("start_time")), segundos(cl.get("end_time"))
    if fin is None or fin <= (ini or 0): return 0
    base = f"ver_{v['id']}_{cl['id']}_{otra}.mp4"
    out = corte_manual(str(src), ini or 0, fin, base, idioma, traducir_a=otra)
    try: dicho = " ".join(l for l in open(base + ".srt", encoding="utf-8").read().splitlines() if l and not l[0].isdigit() and "-->" not in l)[:800]
    except OSError: dicho = ""
    gancho = generar_gancho(cl.get("title") or "", "What is said in the clip: " + dicho, otra)
    out2 = poner_gancho(out, gancho, base + ".gancho.mp4")
    ruta = subir(out2, f"v{v['id']}/{cl['id']}-{otra}.mp4")
    sb("POST", "clips?on_conflict=klap_project_id", headers={"Prefer": "resolution=ignore-duplicates"},
       json={"video_id": v["id"], "klap_project_id": f"autoclip:v{v['id']}:{cl['id']}:{otra}" + ("" if estado == "LISTO" else f":{estado.lower()}{int(time.time())}"), "titulo": cl.get("title"),
             "viralidad": cl.get("score_100"), "mp4_url": ruta, "estado": estado, "idioma": otra, "original_id": original["id"],
             "vista_url": firmar(ruta), "motivo": f"versión {otra} (subtítulos traducidos) de #{original['id']}"[:300],
             "gancho": gancho if out2 != out else None})
    return 1

def main():
    if ajuste("stop") == "true": print("STOP activo"); return
    pv = ajuste("prueba_version")  # «<clip_id>:<idioma>»: genera la versión traducida de un clip ya hecho como BLOQUEADO (prueba: no se publica)
    if pv and ":" in pv:
        poner("prueba_version", "")
        try:
            cid, otra = pv.split(":", 1)
            o = sb("GET", f"clips?id=eq.{cid}&select=*,videos(*,creadores(idioma))")[0]; v = o["videos"]
            ini, fin = re.search(r"([\d:.]+)\s*–\s*([\d:.]+)", o.get("motivo") or "").groups()
            src = pathlib.Path(f"src_{v['id']}.mp4"); ya = descargar(v["url"], src, v.get("inicio_s"), v.get("fin_s"))
            if (v.get("inicio_s") or v.get("fin_s")) and not ya: src = recortar(src, v.get("inicio_s"), v.get("fin_s"), f"src_{v['id']}_tramo.mp4")
            t0 = time.time()
            version_traducida(v, src, {"id": f"prueba{cid}", "title": o.get("titulo"), "score_100": 0, "start_time": ini, "end_time": fin},
                              o, (v.get("creadores") or {}).get("idioma") or "en", otra, estado="BLOQUEADO")
            n = sb("GET", f"clips?original_id=eq.{cid}&estado=eq.BLOQUEADO&order=id.desc&limit=1&select=id,vista_url,gancho")
            poner("prueba_version_resultado", json.dumps({"ok": True, "segundos": round(time.time() - t0), "clip": n[0] if n else None}, ensure_ascii=False)[:2000])
        except Exception as e:
            poner("prueba_version_resultado", json.dumps({"ok": False, "error": str(e)[:800]}, ensure_ascii=False))
    if ajuste("prueba_pendiente") == "true":
        t0 = time.time()
        try:
            res, clips = procesar(pathlib.Path("prueba/prueba.mp4"), "prueba", 3)
            poner("prueba_resultado", json.dumps({"ok": True, "modelo": res.get("llm"), "segundos": round(time.time() - t0), "llm": res.get("llm"),
                  "clips": [{"titulo": c.get("title"), "puntuacion": c.get("score_100"), "inicio": c.get("start_time"),
                             "fin": c.get("end_time"), "archivo": c.get("storage")} for c in clips]}, ensure_ascii=False)[:3000])
        except Exception as e:
            poner("prueba_resultado", json.dumps({"ok": False, "error": str(e)[:1500]}, ensure_ascii=False))
        poner("prueba_pendiente", "false"); return
    cortes = json.loads(ajuste("cortes_pendientes", "[]") or "[]")
    if cortes:  # cortes extra pedidos a mano (mismo material oficial, otros tramos)
        hechos_c = []
        for c in cortes:
            try:
                v = sb("GET", f"videos?id=eq.{c['video_id']}&select=*")[0]
                src = pathlib.Path(f"src_{v['id']}.mp4")
                if not src.exists(): descargar(v["url"], src)
                out = corte_manual(str(src), c["inicio"], c["fin"], f"corte_{v['id']}_{c['clave']}.mp4", (c.get("idioma") or None))
                idioma = ((sb("GET", f"creadores?id=eq.{v.get('creador_id')}&select=idioma") or [{}])[0].get("idioma") or "en")
                gancho = c.get("gancho") or generar_gancho(c["titulo"], c.get("contexto", ""), idioma)
                out2 = poner_gancho(out, gancho, f"corte_{v['id']}_{c['clave']}.gancho.mp4")
                ruta = subir(out2, f"v{v['id']}/{c['clave']}.mp4")
                nuevo = sb("POST", "clips?on_conflict=klap_project_id", headers={"Prefer": "resolution=ignore-duplicates,return=representation"},
                   json={"video_id": v["id"], "klap_project_id": f"manual:v{v['id']}:{c['clave']}", "titulo": c["titulo"], "viralidad": c.get("prioridad", 70),
                         "mp4_url": ruta, "estado": "LISTO", "vista_url": firmar(ruta), "motivo": f"corte manual {c['inicio']}–{c['fin']} s",
                         "gancho": gancho if out2 != out else None})
                if nuevo and c.get("solo_redes"):  # p. ej. rehacer solo en YouTube: las demás redes quedan marcadas como OMITIDO
                    perfil = ajuste("uploadpost_perfil", "default")
                    for red in [r.strip() for r in ajuste("redes", "").split(",") if r.strip() and r.strip() not in c["solo_redes"]]:
                        sb("POST", "publicaciones?on_conflict=clip_id,plataforma,cuenta", headers={"Prefer": "resolution=ignore-duplicates"},
                           json={"clip_id": nuevo[0]["id"], "plataforma": red, "cuenta": perfil, "estado": "OMITIDO"})
                hechos_c.append(c["clave"])
            except Exception as e:
                poner("cortes_error", f"{c.get('clave')}: {str(e)[:500]}")
        poner("cortes_pendientes", json.dumps([c for c in cortes if c["clave"] not in hechos_c], ensure_ascii=False))
    lleno = ajuste("cupo_lleno") == time.strftime("%Y-%m-%d")  # con el cupo lleno solo se procesan campañas IMPRESCINDIBLES
    if ajuste("motor_clips", "autoclip") != "autoclip": print("Motor configurado: Klap (clipper.py)."); return
    hoy = time.strftime("%Y-%m-%d"); maxv = int(ajuste("max_videos_dia", "3")); nexp = int(ajuste("max_exports_por_video", "2"))
    hechos = len(sb("GET", f"videos?estado=eq.CLIPS_LISTOS&creado=gte.{hoy}&creador_id=neq.11&select=id"))
    cola = sb("GET", "videos?estado=eq.APROBADO&order=creado.asc&limit=20&select=*,creadores(activo,permiso_caduca,idioma,version_idioma,prioritaria_hasta,reglas)")
    es_imp = lambda v: bool((v.get("creadores") or {}).get("prioritaria_hasta") and v["creadores"]["prioritaria_hasta"] >= hoy)
    cola = sorted(cola, key=lambda v: not es_imp(v))[:2]  # las IMPRESCINDIBLES primero; 2 vídeos por ejecución
    for v in cola:
        c = v.get("creadores") or {}
        if lleno and not es_imp(v):
            print(f"Cupo lleno: el vídeo {v['id']} espera a mañana."); continue
        if not c.get("activo") or (c.get("permiso_caduca") and c["permiso_caduca"] < hoy):
            sb("PATCH", f"videos?id=eq.{v['id']}", json={"estado": "DESCARTADO", "motivo": "permiso inactivo o caducado"}); continue
        if hechos >= maxv and not es_imp(v): print("límite diario alcanzado"); continue
        sb("PATCH", f"videos?id=eq.{v['id']}", json={"estado": "EN_KLAP", "motivo": "procesando con AutoClip", "intentos": (v.get("intentos") or 0) + 1})
        try:
            src = pathlib.Path(f"src_{v['id']}.mp4")
            # Directos y vídeos largos por enlace (p. ej. un maratón de 10 h en Twitch): se procesan POR TRAMOS de
            # minutos_por_tramo, uno por ejecución, siempre el tramo MÁS RECIENTE aún no hecho (lo fresco es lo que más rinde
            # en las campañas y, en un directo en curso, lo que acaba de pasar), hasta max_tramos_por_video.
            tramo_txt, quedan, desde = "", False, None
            ya_tramo = None
            # 1º: MOMENTOS VIRALES sin descargar (lo más visto de YouTube, recortes y chat de Twitch): solo se bajan ~2 min
            # alrededor de cada pico y se juntan en un vídeo corto para AutoClip.
            if re.search(PLATAFORMAS, v["url"]) and not v.get("inicio_s") and ajuste("usar_momentos", "true") == "true":
                try:
                    import momentos
                    hecho = float(v.get("progreso_s") or 0)
                    vent = [w for w in momentos.buscar(v["url"], int(ajuste("momentos_por_video", "5"))) if w["inicio"] >= hecho]
                except Exception as e:
                    vent = []; poner("momentos_error", f"v{v['id']}: {str(e)[:300]}")
                if vent:
                    trozos = []
                    for i, w in enumerate(sorted(vent, key=lambda w: w["inicio"])):
                        t = pathlib.Path(f"m_{v['id']}_{i}.mp4")
                        try:
                            descargar(v["url"], t, w["inicio"], w["fin"])
                            if t.exists() and t.stat().st_size > 0: trozos.append(t)
                        except Exception as e:
                            if "BLOQUEO_PLATAFORMA" in str(e): raise
                    if trozos:
                        lista = pathlib.Path(f"m_{v['id']}.txt"); lista.write_text("".join(f"file '{t.resolve()}'\n" for t in trozos))
                        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lista), "-c:v", "libx264",
                                        "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-b:a", "160k", str(src)], check=True, timeout=1800)
                        ya_tramo = True
                        desde = float(max(w["fin"] for w in vent))
                        fuentes = ",".join(sorted({w["fuente"] for w in vent}))
                        tramo_txt = f"[t] {len(trozos)} momentos virales ({fuentes})"
                        n_prev = len(re.findall(r"\[t\]", v.get("motivo") or "")) if v.get("progreso_s") else 0
                        joven = (time.time() - time.mktime(time.strptime(v["creado"][:19], "%Y-%m-%dT%H:%M:%S"))) < 12 * 3600
                        quedan = joven and n_prev + 1 < int(ajuste("max_tramos_por_video", "6"))
                        v = {**v, "fin_s": desde}
            if ya_tramo is None and re.search(PLATAFORMAS, v["url"]):
                tmax = float(ajuste("minutos_por_tramo", "30")) * 60
                ini0 = float(v.get("inicio_s") or 0)
                total = float(v["fin_s"]) if v.get("fin_s") else duracion_remota(v["url"])
                hecho = float(v.get("progreso_s") or 0)
                n_hechos = len(re.findall(r"\[t\]", v.get("motivo") or "")) if v.get("progreso_s") else 0
                if total and total - ini0 > tmax * 1.2:
                    if total - max(hecho, ini0) < tmax * 0.5:  # aún no hay material nuevo suficiente
                        joven = (time.time() - time.mktime(time.strptime(v["creado"][:19], "%Y-%m-%dT%H:%M:%S"))) < 12 * 3600
                        sb("PATCH", f"videos?id=eq.{v['id']}", json={"estado": "APROBADO" if joven else "CLIPS_LISTOS", "intentos": 0,
                                                                       "motivo": (v.get("motivo") or "")[:250] + " · esperando material nuevo"})
                        continue
                    desde = max(ini0, hecho, total - tmax); hasta = total
                    quedan = n_hechos + 1 < int(ajuste("max_tramos_por_video", "6"))
                    v = {**v, "inicio_s": desde, "fin_s": hasta}
                    tramo_txt = f"[t] tramo {int(desde // 60)}-{int(hasta // 60)} min de {int(total // 60)}"
                elif total is None and not v.get("fin_s"):
                    desde = ini0; hasta = ini0 + tmax; v = {**v, "inicio_s": desde, "fin_s": hasta}
                    tramo_txt = f"[t] tramo {int(desde // 60)}-{int(hasta // 60)} min"; quedan = False
            if ya_tramo is None: ya_tramo = descargar(v["url"], src, v.get("inicio_s"), v.get("fin_s"))
            if (v.get("inicio_s") or v.get("fin_s")) and not ya_tramo:
                src = recortar(src, v.get("inicio_s"), v.get("fin_s"), f"src_{v['id']}_tramo.mp4")
            idioma = c.get("idioma") or "en"
            if duracion(src) < float(ajuste("duracion_clip_directo", "75")):
                # el material ya es un clip corto: vertical + subtítulos + gancho, sin buscar momentos
                out = corte_manual(str(src), 0, duracion(src), f"directo_{v['id']}.mp4", idioma)
                try: dicho = " ".join(l for l in open(f"directo_{v['id']}.mp4.srt", encoding="utf-8").read().splitlines() if l and not l[0].isdigit())[:800]
                except OSError: dicho = ""
                gancho = generar_gancho(v.get("titulo") or "", "What is said in the clip: " + dicho, idioma)
                out2 = poner_gancho(out, gancho, f"directo_{v['id']}.gancho.mp4")
                titulo = generar_titulo(re.sub(r"\.(mp4|mov|mkv|webm)$", "", v.get("titulo") or "", flags=re.I).replace("-", " ").replace("_", " "),
                                        "What is said in the clip: " + dicho, gancho, idioma)  # nunca el nombre del archivo
                clips = [{"id": "directo", "title": titulo, "score_100": 70, "reason": "material corto publicado entero",
                          "start_time": 0, "end_time": duracion(src),
                          "storage": subir(out2, f"v{v['id']}/directo.mp4"), "gancho": gancho if out2 != out else None}]
            else:
                _, clips = procesar(src, f"v{v['id']}" + (f"t{int(desde)}" if desde is not None else ""), nexp, idioma, c.get("reglas"))
                if desde is not None:
                    clips = [{**cl, "id": f"t{int(desde)}-{cl['id']}"} for cl in clips]  # claves únicas por tramo
            otra = (c.get("version_idioma") or "").strip().lower()
            versiones = 0
            for cl in clips:
                fila = sb("POST", "clips?on_conflict=klap_project_id", headers={"Prefer": "resolution=ignore-duplicates,return=representation"},
                   json={"video_id": v["id"], "klap_project_id": f"autoclip:v{v['id']}:{cl['id']}", "titulo": cl.get("title"),
                         "viralidad": cl.get("score_100"), "mp4_url": cl["storage"], "estado": "LISTO", "idioma": idioma,
                         "vista_url": firmar(cl["storage"]), "motivo": f"{cl.get('start_time')}–{cl.get('end_time')} · {cl.get('reason', '')}"[:300],
                         "gancho": cl.get("gancho")})
                if otra and otra != idioma and fila and cl.get("end_time") is not None:
                    try: versiones += version_traducida(v, src, cl, fila[0], idioma, otra)
                    except Exception as e: poner("version_error", f"v{v['id']}:{cl['id']}: {str(e)[:300]}")
            resumen = f"{len(clips)} clips" + (f" + {versiones} en {otra}" if versiones else "") + (f" ({tramo_txt})" if tramo_txt else "")
            if quedan:  # queda directo por recorrer: vuelve a la cola y la siguiente ejecución hace el tramo siguiente
                previo = re.findall(r"\[t\]", v.get("motivo") or "") if v.get("progreso_s") else []
                sb("PATCH", f"videos?id=eq.{v['id']}", json={"estado": "APROBADO", "progreso_s": v["fin_s"], "intentos": 0,
                                                               "motivo": ("[t]" * len(previo) + f" {resumen}; sigue con el tramo más reciente")[:300]})
            else:
                sb("PATCH", f"videos?id=eq.{v['id']}", json={"estado": "CLIPS_LISTOS", "motivo": resumen[:300]}); hechos += 1
        except Exception as e:
            fatal = str(e).startswith(("NECESITA_ARCHIVO", "NECESITA_NAVEGADOR", "BLOQUEO_PLATAFORMA")) or (v.get("intentos") or 0) >= 2
            print(f"vídeo {v['id']}: {'ERROR' if fatal else 'reintento'}: {str(e)[:500]}")
            sb("PATCH", f"videos?id=eq.{v['id']}", json={"estado": "ERROR" if fatal else "APROBADO", "motivo": str(e)[:300]})
            if fatal:  # memoria compartida: queda como incidencia para que los agentes (o Claude) la arreglen y la solución se aprenda
                try: sb("POST", "rpc/incidencia", json={"p_agente": "fabrica", "p_problema": f"Vídeo {v['id']} en ERROR en la fábrica: {str(e)[:120]}", "p_detalle": str(e)[:1500]})
                except Exception: pass

if __name__ == "__main__": main()
