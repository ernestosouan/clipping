"""VÍDEO PROPIO DIARIO (todo automático, sin Claude): Gemini busca en Google un dato REAL de GTA 6 (truco, curiosidad, secreto o
noticia) con fuentes, escribe el guion, video_propio.py lo anima con la voz de Charon y se deja en la cola de publicación de @mantkclips
(creador «Propios», que nunca se envía a campañas)."""
import unicodedata, json, os, re, sys, time, datetime, pathlib, requests

RAIZ = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))
import video_propio

SB, SK, KEY = os.environ["SUPABASE_URL"].rstrip("/"), os.environ["SUPABASE_SERVICE_KEY"], os.environ["LLM_API_KEY"]
H = {"apikey": SK} if SK.startswith("sb_") else {"apikey": SK, "Authorization": f"Bearer {SK}"}
ICONOS = ["dinero", "reloj", "policia", "mapa", "coche", "movil", "estrella", "casa", "mando", "compartir", "tesoro", "meteorito",
          "tele", "consola", "casino", "avion", "barco", "personaje", "caja_fuerte", "llave", "puerta"]
VISUALES = ("icono", "dato", "lugar", "lista", "comparacion", "codigo", "dibujo", "escena", "ajuste")
FONDOS = ["casa", "interior", "calle", "playa", "muelle", "bosque", "cueva", "tienda", "garaje", "tejado"]
FORMATOS = [  # patrón de @d3trasdelmundo (dic 2026): lo que se puede HACER con premio concreto arrasa; las curiosidades sueltas no
    "«Ruta a un premio»: un premio concreto (dinero con cifra, arma, coche o objeto único) y los pasos EXACTOS para conseguirlo en 4-6 pasos: sitio, por dónde entrar sin que te vean, código, qué coger; y un detalle misterioso por el camino",
    "«Ajustes que arreglan un problema» (3-4 ajustes del MENÚ de opciones con su nombre exacto, p. ej. «por esto chocas tanto: 4 ajustes para conducir mejor»); SOLO si las fuentes traen ajustes reales del menú: si no, haz una «Ruta a un premio»",
    "«Misión o lugar secreto con premio», contado como mini historia con intriga (qué pasa, qué tienes que hacer) y el premio con cifra al final",
    "«Ruta a un premio» (dinero, coche o arma gratis), con los pasos exactos y algún código o truco para no cruzarte con nadie"]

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
7) Sigue siendo un vídeo de 45-65 s (110-170 palabras), con el premio y la cifra en la primera frase y «Envíaselo a ese amigo que…» al final.
Si hay que cambiar algo, corrígelo manteniendo la estructura (mismas claves y tipos de escena).
8) Cada dato es de GTA 6 (no de GTA 5, GTA Online ni otro juego). Si la fuente habla de otro juego, ese dato fuera.
PRUEBAS OBLIGATORIAS: para CADA escena de tipo "punto" del guion final copia, LITERALMENTE y sin cambiar ni una palabra, la frase de las
fuentes que demuestra lo que dice (mínimo 8 palabras seguidas, en el idioma de la fuente). Si no encuentras esa frase, la escena no vale.
Responde SOLO con JSON: {{"veredicto": "OK" o "CORREGIDO" o "RECHAZADO", "motivo": "…", "guion": <guion final completo>,
"pruebas": [{{"escena": <índice de la escena empezando en 0>, "cita": "frase literal de la fuente"}}]}}.
FUENTES:
{bloque[:9000]}
GUION:
{json.dumps({k: g[k] for k in g if k in ("tema", "titulo", "pregunta", "hashtags", "portada", "escenas")}, ensure_ascii=False)}"""
    m = re.search(r"\{.*\}", gemini(prompt), re.S)
    r = json.loads(m.group(0))
    print("revisor:", r.get("veredicto"), "-", str(r.get("motivo", ""))[:200])
    if r.get("veredicto") == "RECHAZADO" or not isinstance(r.get("guion"), dict): raise ValueError("revisor: " + str(r.get("motivo", ""))[:200])
    nuevo = {**g, **{k: v for k, v in r["guion"].items() if k in ("tema", "titulo", "pregunta", "hashtags", "portada", "escenas")}}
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

SVG_ETIQUETAS = {"g", "path", "circle", "ellipse", "rect", "line", "polyline", "polygon"}
SVG_ATRIBUTOS = {"d", "cx", "cy", "r", "rx", "ry", "x", "y", "width", "height", "x1", "y1", "x2", "y2", "points", "fill", "stroke",
                 "stroke-width", "stroke-linecap", "stroke-linejoin", "opacity", "fill-opacity", "transform"}

def sanear_svg(svg):
    """Solo deja formas simples con atributos de una lista blanca (sin scripts, enlaces, imágenes, texto ni url()). None si no vale."""
    import xml.etree.ElementTree as ET
    svg = re.sub(r"(?is)^\s*<svg[^>]*>|</svg>\s*$", "", (svg or "").strip())
    svg = re.sub(r'\sxmlns(:\w+)?="[^"]*"', "", svg)
    if not svg or len(svg) > 12000: return None
    try: raiz = ET.fromstring(f"<g>{svg}</g>")
    except ET.ParseError: return None
    piezas = list(raiz.iter())
    if len(piezas) > 60: return None
    for el in piezas:
        if el.tag not in SVG_ETIQUETAS or (el.text or "").strip(): return None
        for k, v in list(el.attrib.items()):
            if k not in SVG_ATRIBUTOS or not re.fullmatch(r"[#\w\s.,()\-]{1,3000}", v) or re.search(r"url|script|expression", v, re.I): del el.attrib[k]
        if el.tag != "g" and "stroke" not in el.attrib and el.attrib.get("fill", "") not in ("none", ""):  # contorno cartoon siempre
            el.attrib["stroke"] = "#14041f"; el.attrib["stroke-width"] = "8"; el.attrib["stroke-linejoin"] = "round"
    return "".join(ET.tostring(h, encoding="unicode") for h in raiz)

def arte(g):
    """DIRECTOR DE ARTE: decide para cada escena qué se ve, para que la imagen explique literalmente lo que dice la voz. Si el kit no tiene
    el objeto (una ballena, un tejado, un coche fantasma…), lo dibuja en SVG. No toca el texto ni los datos."""
    escenas = [{"i": i, "texto": e.get("texto", ""), "rotulo": e.get("rotulo", ""), "icono": e.get("icono"), "visual": e.get("visual")}
               for i, e in enumerate(g["escenas"])]
    prompt = f"""Eres director de arte de vídeos verticales animados, estilo cartoon plano (como @d3trasdelmundo). Para cada escena decide la
imagen que EXPLICA LITERALMENTE lo que dice la voz. Lo que mejor funciona: ESCENAS DIBUJADAS con un personaje haciendo el paso.
Opciones por escena:
- {{"tipo": "escena", "fondo": uno de {FONDOS}, "objeto": icono del kit o null, "personaje": true/false, "accion": "senalar"|"coger"|"andar", "etiqueta": "..."}}
  → la opción por defecto para cada paso de una ruta (ir a un sitio, entrar, coger algo). Elige el fondo que más se parezca al sitio
  (casa junto al lago → casa; oficina/almacén por dentro → interior; contenedores/puerto → muelle; azotea → tejado; pantano o bosque → bosque;
  cueva o bajo el agua → cueva; minisúper o tienda → tienda; coche guardado → garaje; ciudad → calle; costa o isla → playa).
  "objeto" = lo que hay que coger o mirar (dinero, caja_fuerte, coche, llave, puerta, tesoro…). Si el objeto no está en el kit, en vez de
  "objeto" pon "svg" con un dibujo tuyo (reglas del svg abajo).
- {{"tipo": "ajuste", "menu": "CÁMARA", "opcion": "ALTURA EN VEHÍCULOS", "valor": "ALTA" o "10" o "DESACTIVADO"}} → cuando la voz dice un ajuste del menú.
- {{"tipo": "codigo", "valor": "solo dígitos que aparecen en la frase", "fondo": "...", "objeto": "caja_fuerte", "etiqueta": "..."}} → si se dice un código
  o combinación: primero se ve la escena con el objeto y, cuando la voz dice el código, el teclado con la mano.
- {{"tipo": "dato", "valor": "70000", "unidad": "$", "etiqueta": "..."}} → para la cifra del premio (sobre todo en el gancho o al final).
- Deja dato, lugar, lista o comparacion si ya enseñan exactamente lo que se dice.
- {{"tipo": "icono", "etiqueta": "..."}} + "icono" del kit, o {{"tipo": "dibujo", "svg": "...", "etiqueta": "..."}}, para escenas sueltas.
Kit de iconos: {', '.join(ICONOS)}.
Reglas del svg: SOLO <g>, <path>, <circle>, <ellipse>, <rect>, <line>, <polyline>, <polygon>; centrado en 0,0 y dentro de ±250; colores
#ff4fd8 #3ff0ff #ffd400 #7ed957 #f2c09a #ffffff #2a0b45 con stroke="#14041f" stroke-width="8"; máximo 35 formas; sin texto ni scripts.
No repitas el mismo fondo en escenas seguidas si el sitio cambia. Etiquetas: 1-4 PALABRAS en MAYÚSCULAS en el idioma del texto.
Responde SOLO con JSON: {{"escenas": [{{"i": 0, "icono": "...", "visual": {{...}}}}, ...]}}
ESCENAS:
{json.dumps(escenas, ensure_ascii=False)}"""
    try:
        m = re.search(r"\{.*\}", gemini(prompt), re.S); r = json.loads(m.group(0))
    except Exception as ex:
        print("arte: IA sin respuesta (", str(ex)[:120], ")"); r = {}
    cambios = 0
    for x in r.get("escenas") or []:
        try: e = g["escenas"][int(x.get("i"))]
        except (ValueError, TypeError, IndexError): continue
        v = x.get("visual") if isinstance(x.get("visual"), dict) else None
        if x.get("icono") in ICONOS: e["icono"] = x["icono"]
        if not v or v.get("tipo") not in VISUALES: continue
        if v["tipo"] == "dibujo":
            v["svg"] = sanear_svg(v.get("svg"))
            if not v["svg"]: continue
        if v["tipo"] == "escena":
            if v.get("fondo") not in FONDOS: v["fondo"] = "calle"
            if v.get("objeto") not in ICONOS: v.pop("objeto", None)
            if v.get("svg"): v["svg"] = sanear_svg(v["svg"]) or None
            if not v.get("svg"): v.pop("svg", None)
            v["personaje"] = v.get("personaje") is not False
            if v.get("accion") not in ("senalar", "coger", "andar"): v["accion"] = "senalar"
        if v["tipo"] == "ajuste":
            v = {"tipo": "ajuste", **{k: re.sub(r"[<>&\"]", "", str(v.get(k, ""))).upper()[:28] for k in ("menu", "opcion", "valor")}}
            if not v["opcion"] or not v["valor"]: continue
        if v["tipo"] == "codigo":
            v["valor"] = re.sub(r"\D", "", str(v.get("valor", "")))[:6]
            if len(v["valor"]) < 2 or v["valor"] not in re.sub(r"\D", "", e.get("texto", "")): continue  # el código tiene que decirse
            if v.get("fondo") not in FONDOS: v.pop("fondo", None)
            if v.get("objeto") not in ICONOS: v.pop("objeto", None)
        if e.get("tipo") == "titulo" and v["tipo"] not in ("icono", "dibujo", "escena", "dato"): continue
        e["visual"] = v; cambios += 1
    # REGLA FIJA (no depende de la IA): si la voz dice un código seguido de números, siempre se ve el teclado tecleándolo
    for e in g["escenas"]:
        m = re.search(r"(c[oó]digo|code|combinaci[oó]n|combination|contraseña|password|\bpin\b)\D{0,12}(\d[\d .-]{0,10}\d)", e.get("texto", ""), re.I)
        if m and e.get("tipo") != "titulo" and (e.get("visual") or {}).get("tipo") != "codigo":
            antes = e.get("visual") or {}
            e["visual"] = {"tipo": "codigo", "valor": re.sub(r"\D", "", m.group(2))[:6], "etiqueta": antes.get("etiqueta") or m.group(1).upper()}
            if antes.get("tipo") == "escena":  # antes del teclado se ve la escena (el sitio, el personaje y la caja fuerte)
                e["visual"].update({k: antes[k] for k in ("fondo", "objeto") if antes.get(k)})
            if e.get("icono") not in ("caja_fuerte", "puerta", "llave", "movil", "coche"): e["icono"] = "caja_fuerte"
    # REGLA FIJA: cada paso de la ruta es una escena dibujada (lo que mejor funciona); cifras, códigos y ajustes se respetan
    claves = [("cueva|bajo el mar|bucea|submarin|underwater|cave|dive", "cueva"), ("playa|isla|costa|beach|island|cayo|key", "playa"),
              ("muelle|puerto|contenedor|astillero|dock|port|container|shipping", "muelle"), ("tejado|azotea|roof", "tejado"),
              ("bosque|pantano|lago|selva|forest|swamp|lake|excavaci", "bosque"), ("tienda|minisúper|supermercado|gasolinera|store|shop", "tienda"),
              ("garaje|taller|garage", "garaje"), ("casa|mansión|chalet|house|mansion", "casa"), ("dentro|oficina|habitación|almacén|inside|office|room", "interior")]
    for e in g["escenas"]:
        v = e.get("visual") or {}
        if e.get("tipo") != "punto" or v.get("tipo") in ("escena", "codigo", "ajuste", "dato", "comparacion"): continue
        txt = e.get("texto", "").lower()
        fondo = next((f for pat, f in claves if re.search(pat, txt)), "calle")
        e["visual"] = {"tipo": "escena", "fondo": fondo, "personaje": True, "accion": "senalar", "etiqueta": v.get("etiqueta", ""),
                       **({"objeto": e["icono"]} if e.get("icono") not in (None, "mando", "compartir", "estrella", "mapa") else {}),
                       **({"svg": v["svg"]} if v.get("svg") else {})}
    print("arte: visuales decididos", cambios, "| escenas", sum(1 for e in g["escenas"] if (e.get("visual") or {}).get("tipo") == "escena"), "| dibujos", sum(1 for e in g["escenas"] if (e.get("visual") or {}).get("tipo") == "dibujo"))
    return g

SITIOS_MAPA = json.loads((RAIZ / "propios" / "mapa_sitios.json").read_text(encoding="utf-8")) if (RAIZ / "propios" / "mapa_sitios.json").exists() else {}
MAPA_DEMASIADO_GENERAL = {"VICE CITY", "LEONIDA", "GULF OF LEONIDA", "ATLANTIC OCEAN", "VCIA"}

def visual_mapa(nombre):
    n = re.sub(r"\s+", " ", str(nombre or "")).strip().upper()
    if n not in SITIOS_MAPA: return None
    x, y = SITIOS_MAPA[n]; return {"tipo": "mapa", "sitio": n, "x": x, "y": y}

def arte_palabras(g):
    """IMAGEN POR PALABRA: cada cosa que se nombra (un submarino, 70.000 dólares, una puerta, un código…) aparece en el momento exacto en
    que la voz la dice. Devuelve g["beats"] = [{"escena": i, "ancla": "palabras literales del texto", "visual": {...}}]."""
    try: libreria = json.loads(ajuste("propios_dibujos", "{}") or "{}")
    except ValueError: libreria = {}
    escenas = [{"i": i, "texto": e.get("texto", "")} for i, e in enumerate(g["escenas"])]
    prompt = f"""Eres el editor visual de un vídeo vertical animado (cartoon plano, neón). La regla es: LO QUE SE OYE, SE VE. Cada cosa concreta
que dice la voz (objetos, vehículos, animales, sitios, personas, cifras, códigos, acciones) tiene que aparecer en pantalla JUSTO cuando se
dice. Si dice «submarino», se ve un submarino; si dice «70.000 dólares», se ve la cifra con billetes; si dice «sube al tejado», se ve el tejado.
Para cada escena da entre 2 y 5 "beats" (uno cada 4-8 palabras, en el orden del texto). Cada beat:
{{"escena": i, "ancla": "1-3 palabras COPIADAS LITERALMENTE del texto de esa escena, donde empieza a verse", "visual": {{...}}}}
Visuales posibles:
- {{"tipo": "icono", "icono": uno del kit, "etiqueta": "1-3 PALABRAS"}} si el kit tiene ESE objeto. Kit: {', '.join(ICONOS)}.
- {{"tipo": "dibujo", "nombre": "submarino", "etiqueta": "..."}} si ya existe en la librería de dibujos: {', '.join(sorted(libreria)[:250]) or '(vacía)'}.
- {{"tipo": "dibujo", "nombre": "nombre en español en minúsculas", "svg": "...", "etiqueta": "..."}} para dibujar algo nuevo: SVG plano estilo icono
  cartoon, siluetas grandes y muy reconocibles: SOLO <g>, <path>, <circle>, <ellipse>, <rect>, <line>, <polyline>, <polygon>; centrado en 0,0
  dentro de ±250; colores #ff4fd8 #3ff0ff #ffd400 #7ed957 #f2c09a #ffffff #8a5a2b #2a0b45 con stroke="#14041f" stroke-width="8"; 8-35 formas; sin texto.
- {{"tipo": "escena", "fondo": uno de {FONDOS}, "objeto": icono del kit o null, "personaje": true, "accion": "senalar"|"coger"|"andar", "etiqueta": "..."}} para un sitio o una acción del personaje.
- {{"tipo": "dato", "valor": "70000", "unidad": "$", "etiqueta": "..."}} para una cifra (ancla = la cifra).
- {{"tipo": "codigo", "valor": "7304", "etiqueta": "..."}} para un código (ancla = el código).
- {{"tipo": "ajuste", "menu": "...", "opcion": "...", "valor": "..."}} para un ajuste del menú.
- {{"tipo": "mapa", "sitio": "NOMBRE EXACTO de la lista"}} cuando se nombra un sitio que está en el mapa oficial (se hace zoom y cae una chincheta).
  Sitios del mapa: {', '.join(sorted(SITIOS_MAPA))}.
Los dibujos SOLO para cosas físicas concretas que se pueden dibujar (un submarino, un club, una tarjeta, una pantalla, un cuchillo);
NUNCA para ideas abstractas (amigo, sin armas, bloqueado, sigilo, rápido): ahí usa un icono, una escena o nada.
No hagas beats para «GTA 6», números de capítulo ni la escena final (la de «Envíaselo…»).
Etiquetas en el idioma del texto, en MAYÚSCULAS. No repitas el mismo visual en beats seguidos.
Responde SOLO con JSON: {{"beats": [...]}}
ESCENAS:
{json.dumps(escenas, ensure_ascii=False)}"""
    try:
        m = re.search(r"\{.*\}", gemini(prompt), re.S); r = json.loads(m.group(0))
    except Exception as ex:
        print("beats: sin respuesta (", str(ex)[:120], ")"); return g
    norm = lambda x: " ".join(re.sub(r"[^a-z0-9ñ ]", " ", (x or "").lower().translate(str.maketrans("áéíóúü", "aeiouu"))).split())
    beats, nuevos = [], 0
    for b in r.get("beats") or []:
        try: i = int(b.get("escena")); e = g["escenas"][i]
        except (ValueError, TypeError, IndexError): continue
        if i == len(g["escenas"]) - 1 or re.fullmatch(r"(gta ?(6|vi)|cap[ií]tulo \w+|chapter \w+)", norm(b.get("ancla", ""))): continue
        v, ancla = b.get("visual") if isinstance(b.get("visual"), dict) else {}, str(b.get("ancla", "")).strip()
        if not ancla or norm(ancla) not in norm(e.get("texto", "")) or v.get("tipo") not in VISUALES: continue
        t = v["tipo"]
        if t == "icono" and v.get("icono") not in ICONOS: continue
        if t == "dibujo":
            nombre = re.sub(r"[^a-z0-9ñáéíóú ]", "", str(v.get("nombre", "")).lower()).strip()[:40]
            svg = sanear_svg(v.get("svg") or libreria.get(nombre))
            if not svg or (v.get("svg") and svg.count("<") - svg.count("</") < 5): continue  # dibujos con poco detalle no valen
            if nombre and nombre not in libreria and v.get("svg"): libreria[nombre] = svg; nuevos += 1
            v = {"tipo": "dibujo", "svg": svg, "etiqueta": v.get("etiqueta", "")}
        if t == "escena":
            if v.get("fondo") not in FONDOS: v["fondo"] = "calle"
            if v.get("objeto") not in ICONOS: v.pop("objeto", None)
            v.pop("svg", None); v["personaje"] = True
            if v.get("accion") not in ("senalar", "coger", "andar"): v["accion"] = "senalar"
        if t == "dato" and not re.match(r"^\d+([.,]\d+)?$", str(v.get("valor", "")).replace(".", "").strip()): continue
        if t == "dato": v["valor"] = str(v["valor"]).replace(".", "")
        if t == "codigo":
            v["valor"] = re.sub(r"\D", "", str(v.get("valor", "")))[:6]
            if len(v["valor"]) < 2 or v["valor"] not in re.sub(r"\D", "", e.get("texto", "")): continue
        if t == "ajuste":
            v = {"tipo": "ajuste", **{k: re.sub(r"[<>&\"]", "", str(v.get(k, ""))).upper()[:28] for k in ("menu", "opcion", "valor")}}
        if t in ("lista", "comparacion"): continue  # en beats, una cosa cada vez
        if t == "mapa":
            v = visual_mapa(v.get("sitio"))
            if not v: continue
        if t == "lugar" and visual_mapa(v.get("texto")): v = visual_mapa(v.get("texto"))
        if isinstance(v.get("etiqueta"), str): v["etiqueta"] = re.sub(r"[<>&\"]", "", v["etiqueta"]).upper()[:30]
        beats.append({"escena": i, "ancla": ancla, "visual": v})
    # REGLA FIJA: cada sitio del mapa que se nombra sale en el mapa con su chincheta, cuando se dice
    for i, e in enumerate(g["escenas"][:-1]):
        texto, usados = norm(e.get("texto", "")), set()
        for nombre in sorted(SITIOS_MAPA, key=len, reverse=True):
            nn = norm(nombre)
            if nombre in MAPA_DEMASIADO_GENERAL or len(nn) < 4 or not re.search(rf"\b{re.escape(nn)}\b", texto) or any(nn in u for u in usados): continue
            usados.add(nn)
            previo = next((b for b in beats if b["escena"] == i and norm(b["ancla"]) in (nn, nn.split()[0])), None)
            if previo: previo["visual"] = visual_mapa(nombre); previo["ancla"] = nombre.title()
            else: beats.append({"escena": i, "ancla": nombre.title(), "visual": visual_mapa(nombre)})
    g["beats"] = beats
    if nuevos:
        poner("propios_dibujos", json.dumps(dict(list(libreria.items())[-300:]), ensure_ascii=False))
    print(f"beats: {len(beats)} imágenes sincronizadas con la voz | dibujos nuevos en la librería: {nuevos}")
    return g

SUELTO = "__suelto__"

def serie_de(x):
    return x.get("serie") or re.sub(r"-\d+$", "", str(x.get("id", "")))

def siguiente_encargo():
    """Series pedidas a mano (ajustes.propios_encargos): [{"id", "serie"?, "tema", "indicaciones", "hechos", "fuentes", "hecho": false}].
    Las series SIEMPRE se intercalan: se rota entre cada serie a medias y un vídeo suelto (noticias), nunca dos seguidos de la misma serie.
    Con una serie A: A, suelto, A, suelto… Con A y B: A, B, suelto, A, B, suelto… Devuelve None cuando toca vídeo suelto."""
    try: lista = json.loads(ajuste("propios_encargos", "[]") or "[]")
    except ValueError: return None
    pendientes = [x for x in lista if not x.get("hecho")]
    if not pendientes: return None
    turnos = list(dict.fromkeys(serie_de(x) for x in pendientes)) + [SUELTO]  # en el orden en que se encargaron, y luego un suelto
    ultima = ajuste("propios_ultima_serie", "") or ""
    toca = turnos[(turnos.index(ultima) + 1) % len(turnos)] if ultima in turnos else turnos[0]
    return None if toca == SUELTO else next(x for x in pendientes if serie_de(x) == toca)

def marcar_encargo(eid):
    try: lista = json.loads(ajuste("propios_encargos", "[]") or "[]")
    except ValueError: return
    for x in lista:
        if x.get("id") == eid: x["hecho"] = True; poner("propios_ultima_serie", serie_de(x))
    poner("propios_encargos", json.dumps(lista, ensure_ascii=False))

VACIAS = set("gta como donde para conseguir encontrar todos todas estos estas esta este sobre entre desde hasta mejor mejores ruta rutas guia secreto secreta secretos secretas dinero gratis rapido facil parte truco trucos the and with your where how find".split())
def clave_tema(texto):
    t = unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode()
    return {w for w in re.findall(r"[a-z]{4,}", t) if w not in VACIAS}

def rendimiento_propios():
    """Lo que han hecho de verdad NUESTROS vídeos propios (visitas medidas por el Analista): el guionista copia lo que funciona y evita lo que no.
    Así los vídeos mejoran solos con cada medición."""
    try:
        r = requests.post(f"{SB}/rest/v1/rpc/propios_rendimiento", headers=H, json={"p_idioma": "es"}, timeout=30).json()
        if not r or not r.get("medidos") or r["medidos"] < 4: return ""
        f = lambda x: f"«{x['titulo']}» ({x.get('total') or 0} visitas; empieza: «{(x.get('gancho') or '')[:120]}»)"
        return ("\nRENDIMIENTO REAL DE NUESTROS VÍDEOS PROPIOS (últimas 3 semanas, media " + str(r.get("media_total")) + " visitas): "
                "LOS QUE MÁS FUNCIONAN → " + "; ".join(f(x) for x in r["mejores"]) + ". LOS QUE MENOS → " + "; ".join(f(x) for x in r["peores"]) +
                ". Fíjate en qué tienen en común los mejores (tipo de tema, premio, tipo de título, primera frase) y haz este vídeo más parecido a ellos "
                "y menos a los peores, sin copiar el tema.")
    except Exception as e:
        print("rendimiento propios:", e); return ""

def guion_nuevo(hechos, n=0):
    hoy = datetime.date.today()
    formato = FORMATOS[(hoy.toordinal() * 2 + n) % len(FORMATOS)]  # los 2 vídeos del día con formatos distintos
    patrones = sb("GET", "patrones?activo=eq.true&categoria=in.(propios,gancho_texto,titulo,caption)&order=peso.desc&limit=10&select=patron")
    rend = rendimiento_propios()
    prompt = f"""Eres guionista de una cuenta de TikTok/Reels en español de España sobre GTA 6 (salió el 19 de noviembre de 2026; hoy es {hoy}).
Usa SOLO datos que aparezcan en estas fuentes recientes (no añadas nada que no esté en ellas; si una fuente no es fiable o es un rumor, ignórala):
{{FUENTES}}
Formato de hoy: {formato}.
NO repitas estos temas ya publicados: {json.dumps(hechos[-40:], ensure_ascii=False)}
Reglas: nada inventado ni rumores presentados como hechos; sin spoilers de la historia; TODO el texto en español de España (los patrones
de abajo pueden venir en inglés: copia la idea, nunca las palabras); prohibido hablar de drogas, sexo, desnudos o violencia explícita
(las redes recortan el alcance); nada que caduque (nada de «hoy», «esta noche», «cierra el día X», «quedan N horas»: el vídeo se ve durante
semanas); nada de exageraciones sin prueba («nunca en la historia», «el primero»); ortografía perfecta; tono de colega, frases cortas;
el vídeo dura 60-80 s (en TikTok las guías de más de 1 minuto son las que más arrasan) → entre 155 y 205 palabras en total; con varios objetos, un paso por objeto. La primera escena es el gancho: el PREMIO con cifra + un giro («En GTA 6 hay 70.000 dólares en una casa, y no hace falta sacar el arma»); nunca empieces con «¿Sabías que…?».
Los pasos van en orden, con nombres de sitios y códigos exactos de las fuentes; cada escena «punto» es un paso de la ruta (n de N).
La última escena SIEMPRE invita a compartir con un amigo concreto («Envíaselo a ese amigo que…»).
Patrones virales a seguir: {'; '.join(p['patron'] for p in patrones)}{rend}
Iconos disponibles (elige el que mejor encaje con lo que se dice): {', '.join(ICONOS)}.
VISUAL de cada escena (lo que se ve tiene que EXPLICAR lo que se dice; usa variedad, no repitas el mismo tipo seguido):
- {{"tipo": "dato", "valor": "210", "unidad": "GB", "etiqueta": "2-4 PALABRAS"}} → cuando se dice una cifra (tamaño, dinero, tiempo, cantidad).
- {{"tipo": "lugar", "texto": "NOMBRE DEL SITIO"}} → cuando se dice dónde está algo en el mapa.
- {{"tipo": "lista", "items": [{{"icono": "...", "texto": "1-2 PALABRAS"}}, …]}} → 2-3 cosas que se enumeran en la frase.
- {{"tipo": "comparacion", "a": {{"icono": "...", "texto": "..."}}, "b": {{"icono": "...", "texto": "..."}}}} → antes/después, esto vs aquello.
- {{"tipo": "codigo", "valor": "1122", "etiqueta": "2-4 PALABRAS"}} → cuando se dice un código, contraseña numérica o combinación (sale un teclado y una mano tecleándolo; el número tiene que estar en la frase).
- {{"tipo": "icono", "etiqueta": "2-4 PALABRAS"}} → una sola cosa (usa el "icono" de la escena).
Devuelve SOLO un JSON válido, sin texto alrededor, con esta forma:
{{"tema": "frase corta que identifique el tema para no repetirlo", "fuente": "url de la fuente principal usada",
  "titulo": "titular 40-80 caracteres que diga EXACTAMENTE lo que hay en el vídeo (nada de prometer «ajustes» si son consejos), con el premio y la cifra, estilo «GTA 6: 70.000 $ y una sala secreta en la casa del lago»; si el vídeo enseña varias cosas, empieza por el número: «5 ubicaciones secretas de armas legendarias en GTA 6», sin emojis",
  "pregunta": "pregunta corta para comentar, estilo «¿Habías entrado ya en esa casa?»",
  "portada": "texto de la MINIATURA: 2-4 palabras en MAYÚSCULAS que digan de qué va y den ganas de pulsar (p. ej. «RELOJES DE LUJO GRATIS», «LA SALA SECRETA»); sin la cifra (va aparte)",
  "hashtags": "#gta6 #gtavi + 3 hashtags de nicho (5 en total)",
  "escenas": [{{"tipo": "titulo", "texto": "lo que dice la voz", "rotulo": "TEXTO EN PANTALLA MAYÚSCULAS (máx. 6 palabras)", "icono": "mando"}},
              {{"tipo": "punto", "n": 1, "de": 3, "texto": "...", "rotulo": "...", "icono": "...", "visual": {{"tipo": "dato", "valor": "...", "unidad": "...", "etiqueta": "..."}}}},
              {{"tipo": "cierre", "texto": "Envíaselo a ese amigo que...", "rotulo": "ENVÍASELO A ESE AMIGO", "icono": "compartir"}}]}}
(Todas las escenas «punto» llevan "n" y "de".)"""
    encargo = siguiente_encargo()
    if encargo:  # serie pedida por Ernesto: hechos ya comprobados + indicaciones, en vez de las noticias del día
        print("encargo:", encargo["id"], encargo.get("tema", ""))
        prompt = prompt.replace(f"Formato de hoy: {formato}.", "Formato de hoy: " + encargo["indicaciones"])
        fs = [{"titulo": encargo.get("tema", ""), "url": u, "texto": encargo["hechos"] if i == 0 else ""} for i, u in enumerate(encargo["fuentes"])]
    else:
        usadas = json.loads(ajuste("propios_fuentes", "[]") or "[]")
        fs = leer_fuentes(set(usadas))
    if not any(f["texto"] for f in fs): raise ValueError("sin fuentes legibles hoy")
    bloque = "\n\n".join(f"[{i + 1}] {f['titulo']} ({f.get('url_final') or f['url']})\n{f['texto'][:6000]}" for i, f in enumerate(fs) if f["texto"])
    texto = gemini(prompt.replace("{FUENTES}", bloque))
    fuentes = [f.get("url_final") or f["url"] for f in fs if f["texto"] or encargo]
    m = re.search(r"\{.*\}", texto, re.S)
    if not m: raise ValueError("sin JSON: " + texto[:300])
    g = json.loads(m.group(0))
    if encargo and encargo.get("puntos"):  # en una serie, cada paso es un objeto distinto (p. ej. un reloj por escena)
        n_p = sum(1 for e in g.get("escenas", []) if e.get("tipo") == "punto")
        nombres = [x for x in encargo.get("nombres", []) if x]
        textos = " ".join(e.get("texto", "") for e in g.get("escenas", [])).lower()
        faltan = [x for x in nombres if x.lower() not in textos]
        if n_p != encargo["puntos"] or faltan: raise ValueError(f"encargo mal cubierto: {n_p} pasos, faltan {faltan}")
    pal = sum(len(e.get("texto", "").split()) for e in g.get("escenas", []))
    if not encargo:  # tema repetido aunque esté dicho con otras palabras (p. ej. «carta plateada de Remy Herbert» y «cromo de plata de Remy Herbert»)
        nuevo = clave_tema(g.get("tema", "") + " " + g.get("titulo", ""))
        for viejo in hechos[-30:]:
            comunes = nuevo & clave_tema(viejo)
            if len(comunes) >= 3:
                hechos.append(g.get("tema", "") + " | " + g.get("titulo", ""))
                raise ValueError(f"tema repetido ({', '.join(sorted(comunes))}): {viejo[:80]}")
    if not (3 <= len(g.get("escenas", [])) <= 9) or not (125 <= pal <= 235): raise ValueError(f"guion fuera de medida: {len(g.get('escenas', []))} escenas, {pal} palabras")
    g = revisar(g, bloque)
    if not encargo:  # el revisor puede rehacer el guion con otra noticia: se vuelve a comprobar que no repite tema
        nuevo = clave_tema(g.get("tema", "") + " " + g.get("titulo", ""))
        for viejo in hechos[-30:]:
            comunes = nuevo & clave_tema(viejo)
            if len(comunes) >= 3:
                hechos.append(g.get("tema", "") + " | " + g.get("titulo", ""))  # el siguiente intento lo evita
                raise ValueError(f"tema repetido tras la revisión ({', '.join(sorted(comunes))}): {viejo[:80]}")
    g = arte_palabras(arte(g))
    if encargo: g["encargo"] = encargo["id"]
    for e in g["escenas"]:
        if e.get("icono") not in ICONOS: e["icono"] = "mando"
        v = e.get("visual") if isinstance(e.get("visual"), dict) else {}
        if v.get("tipo") not in VISUALES: v = {"tipo": "icono"}
        for it in (v.get("items") or []) + [v.get("a") or {}, v.get("b") or {}]:
            if isinstance(it, dict) and it and it.get("icono") not in ICONOS: it["icono"] = e["icono"]
        if v["tipo"] == "dato" and not re.match(r"^\d+([.,]\d+)?$", str(v.get("valor", "")).strip()): v = {"tipo": "icono", "etiqueta": v.get("etiqueta", "")}
        if v["tipo"] == "lista" and len(v.get("items") or []) < 2: v = {"tipo": "icono"}
        if v["tipo"] == "codigo" and not re.sub(r"\D", "", str(v.get("valor", ""))): v = {"tipo": "icono", "etiqueta": v.get("etiqueta", "")}
        if v["tipo"] == "dibujo" and not v.get("svg"): v = {"tipo": "icono", "etiqueta": v.get("etiqueta", "")}
        e["visual"] = v
        e["rotulo"] = re.sub(r"[^\w ÁÉÍÓÚÜÑáéíóúüñ0-9¿?¡!.,:%$'-]", "", e.get("rotulo", "")).upper()[:60]
    g["caption"] = componer_caption(g, "Te leo 👇")
    g.update({"id": f"propio-{hoy:%Y%m%d}-{int(time.time()) % 10000}", "idioma": "es", "fuentes": ([g["fuente"]] if g.get("fuente") else []) + fuentes[:6]})
    return g

def componer_caption(g, cola):
    """Como @d3trasdelmundo: 1.ª línea el titular (también es el título de YouTube), la pregunta, el guion entero y 5 hashtags."""
    tags = " ".join(re.findall(r"#\w+", g.get("hashtags") or "")[:5]) or "#gta6 #gtavi"
    guion = " ".join(e.get("texto", "").strip() for e in g["escenas"])
    return f"{g.get('titulo', '').strip()}\n\n{(g.get('pregunta') or '').strip()} {cola}\n\n{guion}\n\n{tags}"[:2150]

def version_ingles(g):
    """Misma historia, adaptada al inglés natural de TikTok (sin añadir datos)."""
    prompt = f"""Adapt this Spanish TikTok script about GTA 6 into natural, casual American English for a gaming facts account.
Keep EXACTLY the same facts and scene structure (same number of scenes, same "tipo", "n", "de", "icono" and "visual" structure); do not add or change any fact.
Translate only the visible words inside "visual" (etiqueta, texto, unidad, menu, opcion, and valor only when it is a word) into short UPPERCASE English; keep numbers, icons and any "svg" untouched.
Same length (spoken 45-65 s). "rotulo" in UPPERCASE English, max 6 words. Last scene: "Send this to that friend who..." style.
"titulo": headline 40-80 characters with the prize and number, no emojis. "pregunta": short question to spark comments. "hashtags": #gta6 #gtavi + 3 niche English hashtags. "portada": 2-4 punchy UPPERCASE words for the thumbnail.
Return ONLY valid JSON with keys: tema, titulo, pregunta, hashtags, portada, escenas.
{json.dumps({k: g.get(k, "") for k in ("tema", "titulo", "pregunta", "hashtags", "portada", "escenas")}, ensure_ascii=False)}"""
    m = re.search(r"\{.*\}", gemini(prompt), re.S)
    e = json.loads(m.group(0))
    if len(e.get("escenas", [])) != len(g["escenas"]): raise ValueError("la versión inglesa no tiene las mismas escenas")
    for a_, b_ in zip(e["escenas"], g["escenas"]):
        if not isinstance(a_.get("visual"), dict) or a_["visual"].get("tipo") != (b_.get("visual") or {}).get("tipo"): a_["visual"] = b_.get("visual", {"tipo": "icono"})
        for k in ("svg", "valor", "fondo", "objeto", "personaje", "accion"):  # dibujo, código y escena se copian tal cual del guion español (ya saneados)
            if k in (b_.get("visual") or {}): a_["visual"][k] = b_["visual"][k]
        a_["icono"] = b_.get("icono", "mando"); a_["rotulo"] = re.sub(r"[^\w ?!.,:%$'-]", "", a_.get("rotulo", "")).upper()[:60]
    en = {**g, **{k: e.get(k, g.get(k)) for k in ("titulo", "pregunta", "hashtags", "portada", "escenas")}, "id": g["id"] + "-en", "idioma": "en"}
    en["caption"] = componer_caption(en, "Tell me 👇")
    en.pop("beats", None); return arte_palabras(en)

def poner_en_cola(g, mp4, creador_id):
    remoto = subir(mp4, f"clips/propios/{g['id']}.mp4")
    v = sb("POST", "videos?on_conflict=plataforma,source_id", json={"creador_id": creador_id, "plataforma": "propio", "source_id": g["id"],
           "url": g["fuentes"][0] if g["fuentes"] else "propio", "titulo": g["tema"][:300], "estado": "CLIPS_LISTOS",
           "motivo": "vídeo propio: " + " | ".join(g["fuentes"][:3])[:280]})
    portada = None
    jpg = pathlib.Path(str(mp4)).with_suffix(".jpg")
    if jpg.exists():
        try: portada = subir_img(jpg, f"clips/propios/{g['id']}.jpg")
        except Exception as ex: print("portada:", ex)
    sb("POST", "clips", json={"video_id": v[0]["id"], "klap_project_id": g["id"], "titulo": g["caption"][:2000], "viralidad": 85, "mp4_url": remoto, "portada": portada,
                              "estado": "LISTO", "idioma": g["idioma"], "motivo": f"propio · {g['tema']}"[:300]})
    print("en cola:", g["id"], g["idioma"])

def subir_img(local, remoto):
    with open(local, "rb") as f:
        r = requests.post(f"{SB}/storage/v1/object/{remoto}", headers={**H, "Content-Type": "image/jpeg", "x-upsert": "true"}, data=f, timeout=120)
    r.raise_for_status(); return remoto

def subir(local, remoto):
    for intento in range(4):  # el almacenamiento a veces falla un momento: se reintenta
        with open(local, "rb") as f:
            r = requests.post(f"{SB}/storage/v1/object/{remoto}", headers={**H, "Content-Type": "video/mp4", "x-upsert": "true"}, data=f, timeout=600)
        if r.ok: return remoto
        print("subida:", r.status_code, r.text[:200]); time.sleep(15 * (intento + 1))
    r.raise_for_status(); return remoto

def main():
    fallos, total = 0, int(ajuste("propios_por_dia", "2"))
    # RELLENO: sin clips de campaña listos para publicar, se hacen vídeos propios extra para las horas de clips
    # (con un freno si el mes ya va justo de minutos de GitHub)
    try:
        campana = [c for c in sb("GET", "clips?estado=eq.LISTO&klap_project_id=not.like.propio-*&select=id,videos(creadores(activo,en_espera))&limit=200")
                   if (((c.get("videos") or {}).get("creadores") or {}).get("activo") and not ((c.get("videos") or {}).get("creadores") or {}).get("en_espera"))]
    except Exception as e: print("relleno: no se pudo mirar la cola de campañas:", e); campana = [0, 0]
    try: minutos = int(re.match(r"\d+", ajuste("minutos_github_mes", "0") or "0").group())
    except Exception: minutos = 0
    dia = int(time.strftime("%d")); limite = int(ajuste("minutos_github_limite", "2000"))
    holgura = minutos < limite * min(1, dia / 30) * 0.9
    extra = int(ajuste("relleno_propios_max", "2")) if len(campana) < 2 and holgura else 0
    if extra: print(f"sin clips de campaña ({len(campana)} en cola): {extra} vídeos propios extra de relleno")
    total += extra
    en_cola = len(sb("GET", "clips?estado=eq.LISTO&idioma=eq.es&klap_project_id=like.propio-*&select=id"))
    total = max(0, total - en_cola)  # si ya hay vídeos propios esperando, se hacen solo los que faltan (ahorra minutos)
    if siguiente_encargo(): total = max(total, 1)  # una serie encargada avanza al menos un vídeo por día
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
    for intento in range(4):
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
    if g.get("encargo"): marcar_encargo(g["encargo"])
    else: poner("propios_ultima_serie", SUELTO)  # el siguiente vuelve a ser de serie (si queda alguna a medias)
    poner("propios_temas", json.dumps((hechos + [g["tema"] + " | " + g.get("titulo", "")])[-80:], ensure_ascii=False))
    try: usadas = json.loads(ajuste("propios_fuentes", "[]") or "[]")
    except ValueError: usadas = []
    poner("propios_fuentes", json.dumps((usadas + g["fuentes"][:1])[-200:]))
    print("en cola:", g["id"])

if __name__ == "__main__":
    main()
