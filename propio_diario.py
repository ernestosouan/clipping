"""VÍDEO PROPIO DIARIO (todo automático, sin Claude): Gemini busca en Google un dato REAL de GTA 6 (truco, curiosidad, secreto o
noticia) con fuentes, escribe el guion, video_propio.py lo anima con la voz de Charon y se deja en la cola de publicación de @mantkclips
(creador «Propios», que nunca se envía a campañas)."""
import json, os, re, sys, time, datetime, pathlib, requests

RAIZ = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))
import video_propio

SB, SK, KEY = os.environ["SUPABASE_URL"].rstrip("/"), os.environ["SUPABASE_SERVICE_KEY"], os.environ["LLM_API_KEY"]
H = {"apikey": SK} if SK.startswith("sb_") else {"apikey": SK, "Authorization": f"Bearer {SK}"}
ICONOS = ["dinero", "reloj", "policia", "mapa", "coche", "movil", "estrella", "casa", "mando", "compartir", "tesoro", "meteorito",
          "tele", "consola", "casino", "avion", "barco", "personaje"]
VISUALES = ("icono", "dato", "lugar", "lista", "comparacion")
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

def leer_fuentes(usadas, n=6):
    """Últimas noticias y guías de GTA 6 (Google News RSS, español e inglés) con el texto del artículo."""
    import html as _h, xml.etree.ElementTree as ET
    items = []
    feeds = [u for u in (ajuste("propios_feeds", "") or "").split() if u] or [
        "https://gtaboom.com/feed/", "https://www.powerpyx.com/?s=gta+6&feed=rss2", "https://alcasthq.com/?s=gta+6&feed=rss2",
        "https://kotaku.com/rss", "https://www.sportskeeda.com/gta/feed", "https://www.thegamer.com/feed/",
        "https://vandal.elespanol.com/xml.cgi", "https://www.3djuegos.com/feed", "https://as.com/meristation/rss/"]
    for url in feeds:
        try:
            r = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0 (GTA Factory; +https://github.com/ernestosouan/clipping)"})
            for it in ET.fromstring(r.content).iter("item"):
                t = it.findtext("title") or ""
                if re.search(r"GTA ?(6|VI)\b|Grand Theft Auto VI", t, re.I):
                    items.append({"titulo": t, "url": (it.findtext("link") or "").strip(), "fecha": it.findtext("pubDate") or ""})
        except Exception as e: print("feed", url, "→", str(e)[:80])
    print("fuentes encontradas:", len(items))
    vistos, elegidas = set(), []
    for it in items:
        if it["url"] in usadas or it["titulo"] in vistos or "GTA" not in it["titulo"].upper(): continue
        vistos.add(it["titulo"])
        try:
            r = requests.get(it["url"], timeout=30, headers={"User-Agent": "Mozilla/5.0"}, allow_redirects=True)
            txt = re.sub(r"(?is)<(script|style|nav|footer|header|aside).*?</\1>", " ", r.text)
            txt = _h.unescape(re.sub(r"(?s)<[^>]+>", " ", txt)); txt = re.sub(r"\s+", " ", txt)
            if len(txt) > 800: it["texto"] = txt[:5000]; it["url_final"] = r.url
        except Exception: pass
        it.setdefault("texto", ""); elegidas.append(it)
        if len([x for x in elegidas if x["texto"]]) >= n: break
    return elegidas

def gemini(prompt, buscar=False):
    for intento in range(6):
        modelo = MODELOS[intento % len(MODELOS)]
        cuerpo = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.8}}
        if buscar: cuerpo["tools"] = [{"google_search": {}}]
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent",
                          headers={"x-goog-api-key": KEY, "Content-Type": "application/json"}, timeout=240, json=cuerpo)
        if r.status_code in (400, 404, 429) or r.status_code >= 500:  # retirado, sin cupo o saturado: siguiente modelo
            print(modelo, r.status_code, r.text[:160].replace("\n", " "))
            if r.status_code == 429 or r.status_code >= 500: time.sleep(15)
            continue
        r.raise_for_status(); j = r.json()["candidates"][0]
        return "".join(p.get("text", "") for p in j["content"]["parts"])
    raise RuntimeError("Gemini sin respuesta")

def revisar(g, bloque):
    """REVISOR: segunda pasada que comprueba el guion antes de animarlo. Corrige lo que pueda; si no, lo rechaza."""
    prompt = f"""Eres el revisor de calidad de una cuenta de TikTok en español de España sobre GTA 6. Revisa este guion con estas fuentes.
Comprueba UNO A UNO:
1) Cada dato aparece en las fuentes (si uno no está, quítalo o cámbialo por otro que sí esté).
2) Todo el texto (texto, rotulo, titulo, caption) está en español de España, sin frases en inglés (salvo nombres propios como Jason, Lucia, Leonida).
3) Nada de drogas, sexo, desnudos ni violencia explícita.
4) Nada que caduque: ni «hoy», «esta noche», «mañana», fechas límite u horas.
5) Nada de exageraciones sin prueba («nunca», «el primero», «en toda su historia»).
6) Ortografía y gramática perfectas; frases naturales para leer en voz alta.
7) Sigue siendo un vídeo de 25-40 s (65-100 palabras), con gancho al principio y «Mándaselo a ese amigo que…» al final.
Si hay que cambiar algo, corrígelo manteniendo la estructura (mismas claves y tipos de escena).
8) Cada dato es de GTA 6 (no de GTA 5, GTA Online ni otro juego). Si la fuente habla de otro juego, ese dato fuera.
PRUEBAS OBLIGATORIAS: para CADA escena de tipo "punto" del guion final copia, LITERALMENTE y sin cambiar ni una palabra, la frase de las
fuentes que demuestra lo que dice (mínimo 8 palabras seguidas, en el idioma de la fuente). Si no encuentras esa frase, la escena no vale.
Responde SOLO con JSON: {{"veredicto": "OK" o "CORREGIDO" o "RECHAZADO", "motivo": "…", "guion": <guion final completo>,
"pruebas": [{{"escena": <índice de la escena empezando en 0>, "cita": "frase literal de la fuente"}}]}}.
FUENTES:
{bloque[:9000]}
GUION:
{json.dumps({k: g[k] for k in g if k in ("tema", "titulo", "caption", "escenas")}, ensure_ascii=False)}"""
    m = re.search(r"\{.*\}", gemini(prompt), re.S)
    r = json.loads(m.group(0))
    print("revisor:", r.get("veredicto"), "-", str(r.get("motivo", ""))[:200])
    if r.get("veredicto") == "RECHAZADO" or not isinstance(r.get("guion"), dict): raise ValueError("revisor: " + str(r.get("motivo", ""))[:200])
    nuevo = {**g, **{k: v for k, v in r["guion"].items() if k in ("tema", "titulo", "caption", "escenas")}}
    if not (3 <= len(nuevo.get("escenas", [])) <= 8): raise ValueError("revisor devolvió un guion sin escenas válidas")
    # COMPROBACIÓN SIN IA: cada escena «punto» necesita una cita que exista de verdad en el texto de las fuentes
    norm = lambda x: re.sub(r"[^a-z0-9áéíóúüñ]+", " ", (x or "").lower()).strip()
    fuente_n = norm(bloque); citas = {}
    for pr in r.get("pruebas") or []:
        c = norm(pr.get("cita"))
        if len(c.split()) >= 8 and c in fuente_n: citas.setdefault(int(pr.get("escena", -1)), c)
    sin = [i for i, e in enumerate(nuevo["escenas"]) if e.get("tipo") == "punto" and i not in citas]
    if sin: raise ValueError(f"escenas sin prueba literal en las fuentes: {sin}")
    nuevo["pruebas"] = {str(i): c[:300] for i, c in citas.items()}
    print("pruebas comprobadas:", len(citas))
    return nuevo

def guion_nuevo(hechos, n=0):
    hoy = datetime.date.today()
    formato = FORMATOS[(hoy.toordinal() * 2 + n) % len(FORMATOS)]  # los 2 vídeos del día con formatos distintos
    patrones = sb("GET", "patrones?activo=eq.true&categoria=in.(gancho_texto,titulo,caption)&order=peso.desc&limit=8&select=patron")
    prompt = f"""Eres guionista de una cuenta de TikTok/Reels en español de España sobre GTA 6 (salió el 19 de noviembre de 2026; hoy es {hoy}).
Usa SOLO datos que aparezcan en estas fuentes recientes (no añadas nada que no esté en ellas; si una fuente no es fiable o es un rumor, ignórala):
{{FUENTES}}
Formato de hoy: {formato}.
NO repitas estos temas ya publicados: {json.dumps(hechos[-40:], ensure_ascii=False)}
Reglas: nada inventado ni rumores presentados como hechos; sin spoilers de la historia; TODO el texto en español de España (los patrones
de abajo pueden venir en inglés: copia la idea, nunca las palabras); prohibido hablar de drogas, sexo, desnudos o violencia explícita
(las redes recortan el alcance); nada que caduque (nada de «hoy», «esta noche», «cierra el día X», «quedan N horas»: el vídeo se ve durante
semanas); nada de exageraciones sin prueba («nunca en la historia», «el primero»); ortografía perfecta; tono de colega, frases cortas;
el vídeo dura 25-40 s → entre 65 y 100 palabras en total. La primera escena es el gancho (máx. 12 palabras, que obligue a seguir viendo).
La última escena SIEMPRE invita a compartir con un amigo concreto («Mándaselo a ese amigo que…»).
Patrones virales a seguir: {'; '.join(p['patron'] for p in patrones)}
Iconos disponibles (elige el que mejor encaje con lo que se dice): {', '.join(ICONOS)}.
VISUAL de cada escena (lo que se ve tiene que EXPLICAR lo que se dice; usa variedad, no repitas el mismo tipo seguido):
- {{"tipo": "dato", "valor": "210", "unidad": "GB", "etiqueta": "2-4 PALABRAS"}} → cuando se dice una cifra (tamaño, dinero, tiempo, cantidad).
- {{"tipo": "lugar", "texto": "NOMBRE DEL SITIO"}} → cuando se dice dónde está algo en el mapa.
- {{"tipo": "lista", "items": [{{"icono": "...", "texto": "1-2 PALABRAS"}}, …]}} → 2-3 cosas que se enumeran en la frase.
- {{"tipo": "comparacion", "a": {{"icono": "...", "texto": "..."}}, "b": {{"icono": "...", "texto": "..."}}}} → antes/después, esto vs aquello.
- {{"tipo": "icono", "etiqueta": "2-4 PALABRAS"}} → una sola cosa (usa el "icono" de la escena).
Devuelve SOLO un JSON válido, sin texto alrededor, con esta forma:
{{"tema": "frase corta que identifique el tema para no repetirlo", "fuente": "url de la fuente principal usada",
  "titulo": "título para YouTube/post, 40-70 caracteres, con 1 emoji al final",
  "caption": "1.ª línea gancho con emoji\\nlínea que invite a compartir\\n#gta6 #gtavi + 2-3 hashtags de nicho (máx. 5)",
  "escenas": [{{"tipo": "titulo", "texto": "lo que dice la voz", "rotulo": "TEXTO EN PANTALLA MAYÚSCULAS (máx. 6 palabras)", "icono": "mando"}},
              {{"tipo": "punto", "n": 1, "de": 3, "texto": "...", "rotulo": "...", "icono": "...", "visual": {{"tipo": "dato", "valor": "...", "unidad": "...", "etiqueta": "..."}}}},
              {{"tipo": "cierre", "texto": "Mándaselo a ese amigo que...", "rotulo": "MÁNDASELO A ESE AMIGO", "icono": "compartir"}}]}}
(En el formato «¿Sabías que…?» usa escenas tipo "punto" sin "n" ni "de".)"""
    usadas = json.loads(ajuste("propios_fuentes", "[]") or "[]")
    fs = leer_fuentes(set(usadas))
    if not any(f["texto"] for f in fs): raise ValueError("sin fuentes legibles hoy")
    bloque = "\n\n".join(f"[{i + 1}] {f['titulo']} ({f.get('url_final') or f['url']})\n{f['texto'][:3500]}" for i, f in enumerate(fs) if f["texto"])
    texto = gemini(prompt.replace("{FUENTES}", bloque))
    fuentes = [f.get("url_final") or f["url"] for f in fs if f["texto"]]
    m = re.search(r"\{.*\}", texto, re.S)
    if not m: raise ValueError("sin JSON: " + texto[:300])
    g = json.loads(m.group(0))
    pal = sum(len(e.get("texto", "").split()) for e in g.get("escenas", []))
    if not (3 <= len(g.get("escenas", [])) <= 8) or not (45 <= pal <= 130): raise ValueError(f"guion fuera de medida: {len(g.get('escenas', []))} escenas, {pal} palabras")
    g = revisar(g, bloque)
    for e in g["escenas"]:
        if e.get("icono") not in ICONOS: e["icono"] = "mando"
        v = e.get("visual") if isinstance(e.get("visual"), dict) else {}
        if v.get("tipo") not in VISUALES: v = {"tipo": "icono"}
        for it in (v.get("items") or []) + [v.get("a") or {}, v.get("b") or {}]:
            if isinstance(it, dict) and it and it.get("icono") not in ICONOS: it["icono"] = e["icono"]
        if v["tipo"] == "dato" and not re.match(r"^\d+([.,]\d+)?$", str(v.get("valor", "")).strip()): v = {"tipo": "icono", "etiqueta": v.get("etiqueta", "")}
        if v["tipo"] == "lista" and len(v.get("items") or []) < 2: v = {"tipo": "icono"}
        e["visual"] = v
        e["rotulo"] = re.sub(r"[^\w ÁÉÍÓÚÜÑáéíóúüñ0-9¿?¡!.,:%$'-]", "", e.get("rotulo", "")).upper()[:60]
    g.update({"id": f"propio-{hoy:%Y%m%d}-{int(time.time()) % 10000}", "idioma": "es", "fuentes": ([g["fuente"]] if g.get("fuente") else []) + fuentes[:6]})
    return g

def version_ingles(g):
    """Misma historia, adaptada al inglés natural de TikTok (sin añadir datos)."""
    prompt = f"""Adapt this Spanish TikTok script about GTA 6 into natural, casual American English for a gaming facts account.
Keep EXACTLY the same facts and scene structure (same number of scenes, same "tipo", "n", "de", "icono" and "visual" structure); do not add or change any fact.
Translate only the visible words inside "visual" (etiqueta, texto, unidad) into short UPPERCASE English; keep numbers and icons.
Same length (spoken 25-40 s). "rotulo" in UPPERCASE English, max 6 words. Last scene: "Send this to that friend who..." style.
"titulo": 40-70 characters with 1 emoji at the end. "caption": hook line with emoji, a line inviting to share, then #gta6 #gtavi + 2-3 niche English hashtags (max 5).
Return ONLY valid JSON with keys: tema, titulo, caption, escenas.
{json.dumps({k: g[k] for k in ("tema", "titulo", "caption", "escenas")}, ensure_ascii=False)}"""
    m = re.search(r"\{.*\}", gemini(prompt), re.S)
    e = json.loads(m.group(0))
    if len(e.get("escenas", [])) != len(g["escenas"]): raise ValueError("la versión inglesa no tiene las mismas escenas")
    for a_, b_ in zip(e["escenas"], g["escenas"]):
        if not isinstance(a_.get("visual"), dict) or a_["visual"].get("tipo") != (b_.get("visual") or {}).get("tipo"): a_["visual"] = b_.get("visual", {"tipo": "icono"})
        a_["icono"] = b_.get("icono", "mando"); a_["rotulo"] = re.sub(r"[^\w ?!.,:%$'-]", "", a_.get("rotulo", "")).upper()[:60]
    return {**g, **{k: e[k] for k in ("titulo", "caption", "escenas")}, "id": g["id"] + "-en", "idioma": "en"}

def poner_en_cola(g, mp4, creador_id):
    remoto = subir(mp4, f"clips/propios/{g['id']}.mp4")
    v = sb("POST", "videos?on_conflict=plataforma,source_id", json={"creador_id": creador_id, "plataforma": "propio", "source_id": g["id"],
           "url": g["fuentes"][0] if g["fuentes"] else "propio", "titulo": g["tema"][:300], "estado": "CLIPS_LISTOS",
           "motivo": "vídeo propio: " + " | ".join(g["fuentes"][:3])[:280]})
    sb("POST", "clips", json={"video_id": v[0]["id"], "klap_project_id": g["id"], "titulo": g["caption"][:2000], "viralidad": 85, "mp4_url": remoto,
                              "estado": "LISTO", "idioma": g["idioma"], "motivo": f"propio · {g['tema']}"[:300]})
    print("en cola:", g["id"], g["idioma"])

def subir(local, remoto):
    with open(local, "rb") as f:
        r = requests.post(f"{SB}/storage/v1/object/{remoto}", headers={**H, "Content-Type": "video/mp4", "x-upsert": "true"}, data=f, timeout=600)
    r.raise_for_status(); return remoto

def main():
    fallos, total = 0, int(ajuste("propios_por_dia", "2"))
    en_cola = len(sb("GET", "clips?estado=eq.LISTO&idioma=eq.es&klap_project_id=like.propio-*&select=id"))
    total = max(0, total - en_cola)  # si ya hay vídeos propios esperando, se hacen solo los que faltan (ahorra minutos)
    if not total: print(f"ya hay {en_cola} vídeos propios en cola: hoy no hace falta generar"); return
    for n in range(total):
        print(f"=== vídeo propio {n + 1}")
        try: uno(n)
        except Exception as e: print("vídeo propio", n + 1, "falló:", e); fallos += 1
    poner("propios_ultimo", json.dumps({"fecha": time.strftime("%Y-%m-%d %H:%M"), "hechos": total - fallos, "fallos": fallos}))
    if fallos == total: raise SystemExit("ningún vídeo propio salió hoy")  # la ejecución sale en rojo y el Vigía lo ve

def uno(n=0):
    if ajuste("stop") == "true" or ajuste("propios_activo", "true") != "true": print("propios desactivados"); return
    creador = sb("GET", "creadores?permiso_tipo=eq.propio&activo=eq.true&select=id&limit=1")
    if not creador: print("sin creador propio"); return
    try: hechos = json.loads(ajuste("propios_temas", "[]") or "[]")
    except ValueError: hechos = []
    for intento in range(3):
        try: g = guion_nuevo(hechos, n); break
        except Exception as e: print("guion:", e); time.sleep(20)
    else: raise RuntimeError("no se pudo escribir el guion")
    ruta = RAIZ / "propios" / "guiones" / f"{g['id']}.json"; ruta.write_text(json.dumps(g, ensure_ascii=False, indent=1), encoding="utf-8")
    print("guion:", g["tema"], "|", g["titulo"])
    mp4 = video_propio.main(str(ruta))
    poner_en_cola(g, mp4, creador[0]["id"])
    if ajuste("propios_ingles", "true") == "true":
        try:
            en = version_ingles(g)
            ruta_en = RAIZ / "propios" / "guiones" / f"{en['id']}.json"; ruta_en.write_text(json.dumps(en, ensure_ascii=False, indent=1), encoding="utf-8")
            poner_en_cola(en, video_propio.main(str(ruta_en)), creador[0]["id"])
        except Exception as e: print("versión inglesa:", e)
    poner("propios_temas", json.dumps((hechos + [g["tema"]])[-80:], ensure_ascii=False))
    try: usadas = json.loads(ajuste("propios_fuentes", "[]") or "[]")
    except ValueError: usadas = []
    poner("propios_fuentes", json.dumps((usadas + g["fuentes"][:1])[-200:]))
    print("en cola:", g["id"])

if __name__ == "__main__":
    main()
