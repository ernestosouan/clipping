"""Momentos más virales de un vídeo/directo descargando lo mínimo, para recortar solo esos tramos.

Fuentes, por orden:
  1. YouTube «lo más visto» (heatmap público que da yt-dlp): segundos que más se repiten. Sin descargar nada.
  2. Twitch: recortes (clips) de los espectadores con la API oficial (Helix) — solo si hay credenciales propias
     de Twitch en TWITCH_CLIENT_ID / TWITCH_CLIENT_SECRET.
  3. Picos de volumen del audio (gritos, risas, euforia): se baja SOLO el audio (unas 10 veces menos que el vídeo).
Devuelve [{"inicio": s, "fin": s, "fuente": ..., "peso": ...}] ordenados por peso (máx. n), sin solaparse.
Uso: python momentos.py <url> [n]   → imprime JSON.
"""
import json, os, re, subprocess, sys, statistics, pathlib
DIAG = {}


def _ventanas(picos, n, antes=45, despues=75, total=None):
    sal = []
    if total and total > 7200: picos = [p for p in picos if p[0] > 600]  # en directos largos, fuera la intro
    for t, peso, fuente in sorted(picos, key=lambda x: -x[1]):
        ini, fin = max(0, t - antes), t + despues
        if total: fin = min(fin, total)
        if fin - ini < 20 or any(not (fin <= v["inicio"] or ini >= v["fin"]) for v in sal): continue
        sal.append({"inicio": int(ini), "fin": int(fin), "fuente": fuente, "peso": round(float(peso), 3)})
        if len(sal) >= n: break
    return sal


def youtube_heatmap(url):
    r = subprocess.run(["yt-dlp", "--no-playlist", "--skip-download", "--js-runtimes", "node",
                        "--print", "%(heatmap)j", "--print", "%(duration)s", url], capture_output=True, text=True, timeout=180)
    lineas = r.stdout.strip().splitlines()
    total = None
    if len(lineas) >= 2 and lineas[1] not in ("NA", ""):
        try: total = float(lineas[1])
        except ValueError: pass
    if not lineas or lineas[0] in ("NA", "null", ""): return [], total
    hm = json.loads(lineas[0]) or []
    if not hm: return [], total
    media = sum(p["value"] for p in hm) / len(hm)
    return [((p["start_time"] + p["end_time"]) / 2, p["value"], "youtube_mas_visto") for p in hm if p["value"] > media * 1.3], total


def twitch_clips_helix(video_id):
    """API oficial de Twitch (requiere una app propia registrada por Ernesto). Sin credenciales, no hace nada."""
    cid, sec = os.environ.get("TWITCH_CLIENT_ID"), os.environ.get("TWITCH_CLIENT_SECRET")
    DIAG["twitch_credenciales"] = bool(cid and sec)
    if not (cid and sec): return [], None
    import requests
    tok = requests.post("https://id.twitch.tv/oauth2/token", data={"client_id": cid, "client_secret": sec,
                        "grant_type": "client_credentials"}, timeout=30).json().get("access_token")
    DIAG["twitch_token"] = bool(tok)
    if not tok: return [], None
    h = {"Client-ID": cid, "Authorization": f"Bearer {tok}"}
    v = (requests.get("https://api.twitch.tv/helix/videos", params={"id": video_id}, headers=h, timeout=30).json().get("data") or [{}])[0]
    if not v.get("user_id"): return [], None
    dur = v.get("duration", "")  # p. ej. 9h53m12s
    total = sum(int(x) * {"h": 3600, "m": 60, "s": 1}[u] for x, u in re.findall(r"(\d+)([hms])", dur)) or None
    picos, cursor = [], None
    for _ in range(5):
        p = {"broadcaster_id": v["user_id"], "first": 100, "started_at": v.get("created_at")}
        if cursor: p["after"] = cursor
        j = requests.get("https://api.twitch.tv/helix/clips", params=p, headers=h, timeout=30).json()
        for c in j.get("data") or []:
            if str(c.get("video_id")) == str(video_id) and c.get("vod_offset") is not None:
                picos.append((c["vod_offset"] + (c.get("duration") or 30) / 2, c.get("view_count") or 1, "twitch_clips"))
        cursor = (j.get("pagination") or {}).get("cursor")
        if not cursor: break
    DIAG["twitch_clips"] = len(picos)
    return picos, total


def audio_picos(url, ventana=30, max_horas=12):
    """Baja solo el audio y busca los tramos con más volumen respecto a la mediana (euforia, gritos, risas)."""
    a = pathlib.Path("momentos_audio.m4a")
    r = subprocess.run(["yt-dlp", "--no-playlist", "-f", "bestaudio/audio_only/worst", "--js-runtimes", "node",
                    "--download-sections", f"*0-{max_horas * 3600}", "-o", str(a), "--force-overwrites", url],
                   capture_output=True, text=True, timeout=2400)
    DIAG["audio_dl"] = (r.stderr or r.stdout or "")[-500:]
    if not a.exists() or a.stat().st_size == 0: return [], None
    sr = 8000
    r = subprocess.run(["ffmpeg", "-nostats", "-i", str(a), "-af",
                        f"aresample={sr},asetnsamples=n={sr * ventana}:p=0,astats=metadata=1:reset=1,"
                        "ametadata=print:key=lavfi.astats.Overall.RMS_level", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=2400)
    niveles = []
    for l in r.stderr.splitlines():
        m = re.search(r"RMS_level=(-?[\d.]+|-inf)", l)
        if m: niveles.append(-120.0 if m.group(1) == "-inf" else float(m.group(1)))
    a.unlink(missing_ok=True)
    if len(niveles) < 10: return [], None
    med = statistics.median(niveles)
    picos = [(i * ventana + ventana / 2, lv - med, "audio_volumen") for i, lv in enumerate(niveles) if lv - med > 4]
    return picos, len(niveles) * ventana


def buscar(url, n=5):
    m = re.search(r"twitch\.tv/videos/(\d+)", url)
    picos, total = (twitch_clips_helix(m.group(1)) if m else youtube_heatmap(url))
    if len(picos) < n:
        p2, t2 = audio_picos(url)
        picos += p2; total = total or t2
    return _ventanas(picos, n, total=total)


if __name__ == "__main__":
    print(json.dumps(buscar(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 5)))
