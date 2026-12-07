"""VÍDEOS PROPIOS (curiosidades, trucos y noticias de GTA 6) — animación neón estilo Vice City hecha con código,
voz en off de Gemini (Charon), subtítulos palabra a palabra y música de fondo. Sin imágenes del juego: cero problemas de derechos.

Uso: python video_propio.py propios/guiones/<id>.json   →   propios/salida/<id>.mp4
"""
import base64, json, os, re, subprocess, sys, time, pathlib, requests

RAIZ = pathlib.Path(__file__).resolve().parent
KEY = os.environ["LLM_API_KEY"]
VOZ = os.environ.get("VOZ_PROPIOS", "Charon")
MODELO_TTS = os.environ.get("TTS_MODELO", "gemini-2.5-flash-preview-tts")
ESTILOS = {
    "es": ("Lee esto como un narrador de vídeos de curiosidades de TikTok en español de España: voz cercana y natural, "
           "ritmo ágil, con energía pero sin gritar, como si se lo contaras a un amigo. Haz una pausa breve entre cada punto"),
    "en": ("Read this like a popular TikTok gaming facts narrator in American English: natural, friendly and casual, "
           "upbeat pace with energy but no shouting, like telling a friend. Short pause between each point")}
MARCAS = {"es": "@MANTKCLIPS", "en": "@CLIPSMANTKEN"}
FPS = int(os.environ.get("FPS_PROPIOS", "25"))
TROZOS = max(1, int(os.environ.get("TROZOS_PROPIOS", str(min(4, os.cpu_count() or 2)))))  # se renderiza en paralelo, un navegador por núcleo (ahorra minutos de GitHub)

def tts(texto, salida_wav, idioma="es"):
    for intento in range(4):
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{MODELO_TTS}:generateContent",
                          headers={"x-goog-api-key": KEY, "Content-Type": "application/json"}, timeout=300,
                          json={"contents": [{"parts": [{"text": f"{ESTILOS.get(idioma, ESTILOS['es'])}:\n{texto}"}]}],
                                "generationConfig": {"responseModalities": ["AUDIO"],
                                                     "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": VOZ}}}}})
        if r.status_code == 429: time.sleep(30); continue
        r.raise_for_status()
        pcm = base64.b64decode(r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]["data"])
        crudo = str(salida_wav) + ".pcm"; open(crudo, "wb").write(pcm)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "s16le", "-ar", "24000", "-ac", "1", "-i", crudo, str(salida_wav)], check=True)
        os.remove(crudo); return
    raise RuntimeError("TTS sin respuesta (límite de Gemini)")

def voz_guardada(texto, voz, idioma):
    """La voz se guarda en Storage por texto: rehacer un vídeo (otra animación) no vuelve a gastar cupo de voz de Gemini."""
    import hashlib
    sb, sk = os.environ.get("SUPABASE_URL", "").rstrip("/"), os.environ.get("SUPABASE_SERVICE_KEY", "")
    h = {"apikey": sk} if sk.startswith("sb_") else {"apikey": sk, "Authorization": f"Bearer {sk}"}
    ruta = f"clips/propios/voz/{hashlib.sha1((VOZ + idioma + texto).encode()).hexdigest()[:20]}.wav"
    if sb and sk:
        try:
            r = requests.get(f"{sb}/storage/v1/object/{ruta}", headers=h, timeout=60)
            if r.status_code == 200 and len(r.content) > 10000: open(voz, "wb").write(r.content); print("voz reutilizada"); return
        except Exception as e: print("voz guardada:", e)
    tts(texto, voz, idioma)
    if sb and sk:
        try: requests.post(f"{sb}/storage/v1/object/{ruta}", headers={**h, "Content-Type": "audio/wav", "x-upsert": "true"}, data=open(voz, "rb"), timeout=120)
        except Exception as e: print("guardar voz:", e)

def palabras(wav, idioma):
    from faster_whisper import WhisperModel
    m = WhisperModel(os.environ.get("WHISPER_PROPIOS", "small"), device="cpu", compute_type="int8")
    # Audio a 16 kHz en memoria (evita depender de la versión de PyAV que usa faster-whisper para abrir archivos)
    import numpy as np
    crudo = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(wav), "-f", "s16le", "-ac", "1", "-ar", "16000", "-"],
                           capture_output=True, check=True).stdout
    audio = np.frombuffer(crudo, np.int16).astype(np.float32) / 32768.0
    segs, _ = m.transcribe(audio, language=idioma, word_timestamps=True)
    out = []
    for s in segs:
        for w in (s.words or []):
            t = re.sub(r"[^\wÁÉÍÓÚÜÑáéíóúüñ0-9%$'-]", "", w.word.strip())
            if t: out.append({"w": t, "t0": round(w.start, 3), "t1": round(w.end, 3)})
    return out

def alinear(texto, oidas):
    """Subtítulos con las palabras EXACTAS del guion (nombres bien escritos) y los tiempos de lo que dijo la voz."""
    import difflib
    limpia = lambda w: re.sub(r"[^\wÁÉÍÓÚÜÑáéíóúüñ0-9%$'-]", "", w)
    guion = [w for w in (limpia(x) for x in texto.split()) if w]
    if not oidas or not guion: return oidas
    n = lambda w: re.sub(r"[^a-z0-9ñ]", "", w.lower().translate(str.maketrans("áéíóúü", "aeiouu")))
    sm = difflib.SequenceMatcher(None, [n(w) for w in guion], [n(o["w"]) for o in oidas], autojunk=False)
    t = [None] * len(guion)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal" or (tag == "replace" and i2 - i1 == j2 - j1):
            for k in range(i2 - i1): t[i1 + k] = (oidas[j1 + k]["t0"], oidas[j1 + k]["t1"])
        elif tag == "replace" and j2 > j1:  # distinto número de palabras: se reparte el tramo oído
            a, b = oidas[j1]["t0"], oidas[j2 - 1]["t1"]; paso = (b - a) / (i2 - i1)
            for k in range(i2 - i1): t[i1 + k] = (a + k * paso, a + (k + 1) * paso)
    # huecos sin tiempo: interpolar entre vecinos
    for i in range(len(t)):
        if t[i] is None:
            prev = next((t[j][1] for j in range(i - 1, -1, -1) if t[j]), 0.0)
            nxt = next((t[j][0] for j in range(i + 1, len(t)) if t[j]), prev + 0.4)
            t[i] = (prev, max(prev + 0.15, min(nxt, prev + 0.4)))
    return [{"w": w, "t0": round(a, 3), "t1": round(b, 3)} for w, (a, b) in zip(guion, t)]

def duracion(f):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)],
                                capture_output=True, text=True).stdout.strip())

def musica(dur, salida):
    """Fondo synthwave suave generado (dos acordes que se alternan). Provisional hasta tener pistas libres de derechos en el repo."""
    pista = RAIZ / "propios" / "musica.mp3"
    if pista.exists():
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-stream_loop", "-1", "-i", str(pista), "-t", f"{dur:.2f}", str(salida)], check=True); return
    a = "+".join(f"sin(2*PI*{f}*t)" for f in (110, 220, 277.18, 329.63)); b = "+".join(f"sin(2*PI*{f}*t)" for f in (98, 196, 246.94, 293.66))
    expr = f"(if(lt(mod(t,8),4),{a},{b}))*0.06*(0.75+0.25*sin(2*PI*2*t))"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"aevalsrc='{expr}':s=44100:d={dur:.2f}",
                    "-af", "lowpass=f=1800,afade=t=in:d=1,afade=t=out:st=" + f"{max(0, dur - 1.5):.2f}" + ":d=1.5", str(salida)], check=True)

def tiempos_beats(g, pal):
    """Cada beat aparece cuando la voz dice su «ancla» (las palabras del guion ya alineadas con el audio)."""
    limpia = lambda w: re.sub(r"[^\wÁÉÍÓÚÜÑáéíóúüñ0-9%$'-]", "", w)
    n = lambda w: re.sub(r"[^a-z0-9ñ]", "", w.lower().translate(str.maketrans("áéíóúü", "aeiouu")))
    out, off = [], 0
    for i, e in enumerate(g["escenas"]):
        ws = [n(w) for w in (limpia(x) for x in e["texto"].split()) if w]; usados = set()
        for b in (x for x in g.get("beats") or [] if x.get("escena") == i):
            a = [n(w) for w in (limpia(x) for x in b["ancla"].split()) if w]
            a = [w for w in a if w]
            k = next((k for k in range(0, len(ws) - len(a) + 1) if a and ws[k:k + len(a)] == a and k not in usados), None)  # los beats pueden venir desordenados
            if k is None or off + k >= len(pal): continue
            usados.add(k); out.append({"escena": i, "t": max(0.0, pal[off + k]["t0"] - 0.12), "visual": b["visual"]})
        off += len(ws)
    out = sorted(out, key=lambda x: x["t"]); final = []
    for b in out:  # el mapa necesita tiempo (zoom lento + chincheta): lo que caiga en sus 2,8 s siguientes se salta
        if final and final[-1]["visual"].get("tipo") == "mapa" and final[-1]["escena"] == b["escena"] and b["t"] - final[-1]["t"] < 2.8: continue
        final.append(b)
    return final

def _render_trozo(arg):
    """Renderiza los fotogramas [f0, f1) en un mp4 propio (se ejecuta en un proceso aparte)."""
    pagina, f0, f1, salida = arg
    from playwright.sync_api import sync_playwright
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(FPS), "-i", "-",
                           "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-maxrate", "8M", "-bufsize", "16M", "-pix_fmt", "yuv420p",
                           "-g", str(FPS * 2), salida], stdin=subprocess.PIPE)
    with sync_playwright() as pw:
        nav = pw.chromium.launch()
        p = nav.new_page(viewport={"width": 1080, "height": 1920})
        p.goto(pathlib.Path(pagina).as_uri()); p.wait_for_timeout(800)
        for f in range(f0, f1):
            p.evaluate(f"render({f / FPS:.4f})")
            ff.stdin.write(p.screenshot(type="jpeg", quality=90))
        nav.close()
    ff.stdin.close(); ff.wait()
    if ff.returncode: raise RuntimeError(f"ffmpeg falló en el trozo {f0}-{f1}")

def main(ruta):
    g = json.loads(pathlib.Path(ruta).read_text(encoding="utf-8"))
    out_dir = RAIZ / "propios" / "salida"; out_dir.mkdir(parents=True, exist_ok=True)
    tmp = out_dir / g["id"]; tmp.mkdir(exist_ok=True)
    texto = "\n\n".join(e["texto"] for e in g["escenas"])
    voz = tmp / "voz.wav"; voz_guardada(texto, voz, g.get("idioma", "es"))
    dur = duracion(voz) + 0.8
    pal = alinear(texto, palabras(voz, g.get("idioma", "es")))
    # Escenas: se reparten según cuántas palabras tiene cada una (proporcional a lo que entendió Whisper)
    cuentas = [len(e["texto"].split()) for e in g["escenas"]]; total = sum(cuentas) or 1
    escala = (len(pal) or total) / total; acum = 0; esc = []
    for e, n in zip(g["escenas"], cuentas):
        i0 = min(int(round(acum * escala)), max(0, len(pal) - 1)); acum += n
        t0 = 0.0 if not esc else (pal[i0]["t0"] - 0.15 if pal else len(esc) * dur / len(cuentas))
        esc.append({**{k: v for k, v in e.items() if k != "texto"}, "t0": max(0.0, t0)})
    for i, e in enumerate(esc): e["t1"] = esc[i + 1]["t0"] if i + 1 < len(esc) else dur + 1
    ajustes = any((e.get("visual") or {}).get("tipo") == "ajuste" for e in g["escenas"])
    en = g.get("idioma") == "en"
    # datos de la portada: titular corto + la cifra del gancho (o su objeto) + parte de la serie
    b0 = next((b for b in (g.get("beats") or []) if b.get("escena") == 0 and (b.get("visual") or {}).get("tipo") == "dato"), None)
    v0 = (b0 or {}).get("visual") or (g["escenas"][0].get("visual") or {})
    m_parte = re.search(r"(?:parte|part)\s*(\d)\s*(?:de|of)\s*(\d)", " ".join(e.get("texto", "") for e in g["escenas"]), re.I)
    texto_p = g.get("portada") or g["escenas"][0].get("rotulo") or g.get("titulo", "")[:30]
    if v0.get("tipo") == "dato": texto_p = re.sub(r"\s+", " ", re.sub(r"[\d.,]+\s*(\$|€|dólares|dollars)?", "", texto_p)).strip()  # la cifra ya va en grande
    portada = {"texto": texto_p,
               "valor": re.sub(r"\D", "", str(v0.get("valor", ""))) if v0.get("tipo") == "dato" else "", "unidad": v0.get("unidad", ""),
               "icono": g["escenas"][0].get("icono"), "parte": (("PART " if g.get("idioma") == "en" else "PARTE ") + f"{m_parte.group(1)}/{m_parte.group(2)}") if m_parte else ""}
    datos = {"portada": portada, "escenas": esc, "palabras": pal, "duracion": dur, "marca": MARCAS.get(g.get("idioma", "es"), ""),
             "beats": tiempos_beats(g, pal),
             "etiqueta_ruta": ("SETTING" if en else "AJUSTE") if ajustes else ("STEP" if en else "PASO")}
    html = (RAIZ / "propios" / "plantilla.html").read_text(encoding="utf-8").replace("<script>", "<script>const DATOS=" + json.dumps(datos, ensure_ascii=False) + ";", 1)
    pagina = RAIZ / "propios" / f"_render_{g['id']}.html"; pagina.write_text(html, encoding="utf-8")

    video_mudo = tmp / "video.mp4"
    n = int(dur * FPS)
    cortes = [round(i * n / TROZOS) for i in range(TROZOS + 1)]
    trozos = [(str(pagina), cortes[i], cortes[i + 1], str(tmp / f"trozo{i}.mp4")) for i in range(TROZOS) if cortes[i + 1] > cortes[i]]
    if len(trozos) == 1: _render_trozo(trozos[0])
    else:
        import multiprocessing as mp
        with mp.get_context("spawn").Pool(len(trozos)) as pool: pool.map(_render_trozo, trozos)
    lista = tmp / "trozos.txt"; lista.write_text("".join(f"file '{t[3]}'\n" for t in trozos))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lista), "-c", "copy", str(video_mudo)], check=True)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:  # miniatura
        nav = pw.chromium.launch(); p = nav.new_page(viewport={"width": 1080, "height": 1920})
        p.goto(pagina.as_uri()); p.wait_for_timeout(800)
        p.evaluate("portada()"); p.wait_for_timeout(300)
        (out_dir / f"{g['id']}.jpg").write_bytes(p.screenshot(type="jpeg", quality=90))
        nav.close()
    fondo = tmp / "musica.wav"; musica(dur, fondo)
    final = out_dir / f"{g['id']}.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(video_mudo), "-i", str(voz), "-i", str(fondo), "-filter_complex",
                    "[1:a]apad,volume=1.0[v];[2:a]volume=0.35[m];[v][m]amix=inputs=2:duration=first:dropout_transition=0[a]",
                    "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(final)], check=True)
    if final.stat().st_size > 45e6:  # Storage gratis admite 50 MB: si se pasa (el mapa tiene mucho detalle), se recomprime
        menor = out_dir / f"{g['id']}_m.mp4"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(final), "-c:v", "libx264", "-preset", "veryfast", "-crf", "25", "-maxrate", "5M",
                        "-bufsize", "10M", "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", str(menor)], check=True)
        menor.replace(final); print("recomprimido:", round(final.stat().st_size / 1e6, 1), "MB")
    pagina.unlink(missing_ok=True)
    print("listo", final, f"{dur:.1f}s", len(pal), "palabras")
    return final

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "propios/guiones/prueba1.json")
