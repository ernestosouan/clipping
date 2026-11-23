"""Directos nuevos de los creadores de campañas ya aprobadas (creadores.feed_url = canal de Twitch/YouTube/Kick).
Mete en la cola los vídeos nuevos que cumplan el foco (si las reglas hablan de GTA, solo los que lo mencionan en el título).
Solo para campañas en las que Ernesto ya aprobó unirse y cuyas reglas permiten clipear esos directos."""
import os, json, re, subprocess, time, datetime, requests

SB, K = os.environ.get("SUPABASE_URL", "").rstrip("/"), os.environ.get("SUPABASE_SERVICE_KEY", "")
if not SB or not K: raise SystemExit
H = {"apikey": K} if K.startswith("sb_") else {"apikey": K, "Authorization": f"Bearer {K}"}
H = {**H, "Content-Type": "application/json"}

def sb(m, p, **kw):
    r = requests.request(m, f"{SB}/rest/v1/{p}", headers={**H, **kw.pop("headers", {})}, timeout=60, **kw)
    return r.json() if r.ok and r.text else []

aj = {r["clave"]: r["valor"] for r in sb("GET", "ajustes?select=clave,valor")}
if aj.get("stop") == "true": raise SystemExit
hoy = time.strftime("%Y-%m-%d")
for cr in sb("GET", "creadores?activo=eq.true&feed_url=not.is.null&select=id,nombre,feed_url,reglas,creado,permiso_caduca"):
    if cr.get("permiso_caduca") and cr["permiso_caduca"] < hoy: continue
    try:
        r = subprocess.run(["yt-dlp", "--flat-playlist", "--playlist-end", "4", "-J", "--js-runtimes", "node", cr["feed_url"]],
                           capture_output=True, text=True, timeout=180)
        entradas = (json.loads(r.stdout) or {}).get("entries") or []
    except Exception as e:
        print(cr["nombre"], "feed:", e); continue
    desde = datetime.datetime.fromisoformat(cr["creado"].replace("Z", "+00:00")).timestamp() - 2 * 86400
    exige_gta6 = bool(re.search(r"gta ?(6|vi)\b", (cr.get("reglas") or ""), re.I))
    for e in entradas:
        vid, titulo = re.sub(r"^v(?=\d+$)", "", str(e.get("id") or "")), e.get("title") or ""  # Twitch: «v123» = «123»
        url = e.get("url") or e.get("webpage_url") or ""
        if not vid or not url.startswith("http"): continue
        if e.get("timestamp") and e["timestamp"] < desde: continue  # anterior a unirnos a la campaña
        if exige_gta6 and not re.search(r"gta ?(6|vi)\b|grand theft auto (6|vi)\b", titulo, re.I): continue  # solo GTA 6, no los GTA antiguos
        plataforma = "twitch" if "twitch.tv" in url else "youtube" if "youtu" in url else "kick" if "kick.com" in url else "web"
        nuevo = sb("POST", "videos?on_conflict=plataforma,source_id", headers={"Prefer": "resolution=ignore-duplicates,return=representation"},
                   json={"creador_id": cr["id"], "plataforma": plataforma, "source_id": vid, "url": url, "titulo": titulo[:300],
                         "estado": "APROBADO", "motivo": "directo nuevo del canal de la campaña (vigilar_feeds)"})
        if nuevo: print(f"{cr['nombre']}: en cola {url} · {titulo[:80]}")

# Vídeos que el puente del PC deja en la carpeta compartida de Drive («GTA Factory – fuentes»): «c<creador_id>-….mp4» → cola.
carpeta = aj.get("drive_fuentes_id") or "1aAJV4bBCgQO3Sr688xhwaMkUISyzSIsX"
try:
    import gdown
    archivos = gdown.download_folder(id=carpeta, skip_download=True, quiet=True) or []
except Exception as e:
    print("drive:", str(e)[:200]); archivos = []
activos = {c["id"]: c for c in sb("GET", "creadores?activo=eq.true&select=id,nombre")}
for a in archivos:
    nombre = os.path.basename(getattr(a, "path", "") or "")
    m = re.match(r"c(\d+)-", nombre)
    if not m or not nombre.lower().endswith(".mp4") or int(m[1]) not in activos: continue
    nuevo = sb("POST", "videos?on_conflict=plataforma,source_id", headers={"Prefer": "resolution=ignore-duplicates,return=representation"},
               json={"creador_id": int(m[1]), "plataforma": "drive", "source_id": a.id,
                     "url": f"https://drive.google.com/file/d/{a.id}/view", "titulo": nombre[:300],
                     "estado": "APROBADO", "motivo": "tramo viral bajado por el puente (Drive)"})
    if nuevo: print(f"{activos[int(m[1])]['nombre']}: en cola desde Drive {nombre}")

# Prueba de la búsqueda de momentos virales (ajustes.prueba_momentos = url): guarda el resultado sin descargar nada.
url_prueba = aj.get("prueba_momentos") or ""
if url_prueba.startswith("http"):
    try:
        import momentos, shutil
        if not shutil.which("ffmpeg"):
            subprocess.run("sudo apt-get update -qq && sudo apt-get install -y -qq ffmpeg", shell=True, capture_output=True, timeout=600)
        t0 = time.time(); res = momentos.buscar(url_prueba, 5)
        salida = {"ok": True, "segundos": round(time.time() - t0), "ventanas": res, "diag": momentos.DIAG}
    except Exception as e:
        salida = {"ok": False, "error": str(e)[:500]}
    for clave, valor in (("prueba_momentos_resultado", json.dumps(salida)[:3000]), ("prueba_momentos", "")):
        sb("POST", "ajustes?on_conflict=clave", headers={"Prefer": "resolution=merge-duplicates"}, json={"clave": clave, "valor": valor})
