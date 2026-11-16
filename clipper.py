"""CLIPPER (sin LLM): videos APROBADO -> Klap API -> clips exportados. Corre en GitHub Actions.
Klap v2 (docs klap.app/api): POST /tasks/video-to-shorts, GET /tasks/{id}, GET /projects/{folder},
POST /projects/{folder}/{project}/exports, GET .../exports/{export} -> src_url.
Precios Klap: 0,44 $ por vídeo, 0,32 $ por short generado, 0,48 $ por export."""
import os, sys, time, requests
def _auth(k):  # claves nuevas (sb_secret_…) van solo en «apikey»; las antiguas (JWT) también en Authorization
    return {"apikey": k} if k.startswith("sb_") else {"apikey": k, "Authorization": f"Bearer {k}"}
if not os.environ.get("SUPABASE_URL") or not os.environ.get("SUPABASE_SERVICE_KEY"):
    print("Sin configurar (faltan secrets de Supabase): no se hace nada."); sys.exit(0)
def _latido():  # deja constancia de que GitHub conecta con Supabase (sin datos sensibles)
    import requests as _r
    u, k = os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"]
    r = _r.post(f"{u.rstrip('/')}/rest/v1/ajustes?on_conflict=clave", timeout=30,
            headers={**_auth(k), "Content-Type": "application/json", "Prefer": "resolution=merge-duplicates"},
            json={"clave": "ultimo_latido_github", "valor": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()) + (" | klap=si" if os.environ.get("KLAP_API_KEY") else " | klap=no")})
    if r.status_code >= 300: print(f"Supabase respondió {r.status_code}: {r.text[:200]}"); sys.exit(1)
_latido()
if not os.environ.get("KLAP_API_KEY"):
    print("Sin KLAP_API_KEY: no se hace nada."); sys.exit(0)
SB, KEY, KLAP = os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"], os.environ["KLAP_API_KEY"]
H = {**_auth(KEY), "Content-Type": "application/json", "Prefer": "return=representation"}
K = {"Authorization": f"Bearer {KLAP}", "Content-Type": "application/json"}
API = "https://api.klap.app/v2"
def sb(method, path, **kw):
    r = requests.request(method, f"{SB}/rest/v1/{path}", headers=H, timeout=30, **kw); r.raise_for_status(); return r.json() if r.text else None
def ajuste(c): return sb("GET", f"ajustes?clave=eq.{c}")[0]["valor"]
def gastar(usd):
    hoy = time.strftime("%Y-%m-%d"); g = sb("GET", f"gasto?dia=eq.{hoy}")
    total = (float(g[0]["usd"]) if g else 0) + usd
    sb("POST", "gasto?on_conflict=dia", json={"dia": hoy, "usd": total}, headers={**H, "Prefer": "resolution=merge-duplicates"}); return total
def gasto_hoy():
    g = sb("GET", f"gasto?dia=eq.{time.strftime('%Y-%m-%d')}"); return float(g[0]["usd"]) if g else 0
def main():
    if ajuste("stop") == "true": print("STOP activo"); return
    if (sb("GET", "ajustes?clave=eq.motor_clips") or [{"valor": "autoclip"}])[0]["valor"] != "klap": print("Motor: AutoClip"); return
    nclips, nexp, minv = int(ajuste("max_clips_por_video")), int(ajuste("max_exports_por_video")), float(ajuste("min_viralidad"))
    tope, maxv = float(ajuste("gasto_max_usd_dia")), int(ajuste("max_videos_dia"))
    hoy = time.strftime("%Y-%m-%d")
    hechos = len(sb("GET", f"videos?estado=in.(EN_KLAP,CLIPS_LISTOS)&creado=gte.{hoy}&select=id"))
    # 1) lanzar vídeos aprobados (de creadores activos con permiso vigente)
    for v in sb("GET", "videos?estado=eq.APROBADO&order=creado.asc&limit=5&select=*,creadores(activo,permiso_caduca)"):
        c = v["creadores"] or {}
        if not c.get("activo") or (c.get("permiso_caduca") and c["permiso_caduca"] < hoy):
            sb("PATCH", f"videos?id=eq.{v['id']}", json={"estado": "DESCARTADO", "motivo": "permiso inactivo o caducado"}); continue
        coste = 0.44 + 0.32 * nclips + 0.48 * nexp
        if hechos >= maxv or gasto_hoy() + coste > tope: print("límite diario alcanzado"); break
        t = requests.post(f"{API}/tasks/video-to-shorts", headers=K, timeout=60,
                          json={"source_video_url": v["url"], "max_clip_count": nclips, "max_duration": 60}).json()
        sb("PATCH", f"videos?id=eq.{v['id']}", json={"estado": "EN_KLAP", "klap_task_id": t["id"], "klap_folder_id": t["output_id"]})
        gastar(0.44 + 0.32 * nclips); hechos += 1
    # 2) recoger tareas terminadas y exportar los mejores clips
    for v in sb("GET", "videos?estado=eq.EN_KLAP&select=*"):
        st = requests.get(f"{API}/tasks/{v['klap_task_id']}", headers=K, timeout=30).json()
        if st.get("status") != "ready":
            if st.get("status") in ("error", "failed"): sb("PATCH", f"videos?id=eq.{v['id']}", json={"estado": "ERROR", "motivo": str(st)[:300]})
            continue
        proj = requests.get(f"{API}/projects/{v['klap_folder_id']}", headers=K, timeout=30).json()
        score = lambda p: float(p.get("virality_score") or p.get("virality") or 0)
        for p in sorted(proj, key=score, reverse=True)[:nexp]:
            if score(p) < minv: continue
            ex = requests.post(f"{API}/projects/{v['klap_folder_id']}/{p['id']}/exports", headers=K, json={}, timeout=60).json()
            for _ in range(60):
                e = requests.get(f"{API}/projects/{v['klap_folder_id']}/{p['id']}/exports/{ex['id']}", headers=K, timeout=30).json()
                if e.get("status") == "ready": break
                time.sleep(20)
            gastar(0.48)
            sb("POST", "clips?on_conflict=klap_project_id", json={"video_id": v["id"], "klap_project_id": p["id"], "titulo": p.get("title"),
                                      "viralidad": score(p), "mp4_url": e.get("src_url"), "estado": "LISTO" if e.get("src_url") else "ERROR"},
               headers={**H, "Prefer": "resolution=ignore-duplicates"})
        sb("PATCH", f"videos?id=eq.{v['id']}", json={"estado": "CLIPS_LISTOS"})
if __name__ == "__main__": main()
