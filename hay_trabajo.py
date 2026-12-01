"""Decide si merece instalar AutoClip en esta ejecución (ahorra minutos de GitHub)."""
import os, requests
SB, K = os.environ.get("SUPABASE_URL", "").rstrip("/"), os.environ.get("SUPABASE_SERVICE_KEY", "")
if not SB or not K: print("autoclip=no"); raise SystemExit
h = {"apikey": K} if K.startswith("sb_") else {"apikey": K, "Authorization": f"Bearer {K}"}
g = lambda p: requests.get(f"{SB}/rest/v1/{p}", headers=h, timeout=30).json()
aj = {r["clave"]: r["valor"] for r in g("ajustes?select=clave,valor")}
# Vídeos huérfanos: solo corre una fábrica a la vez (concurrency), así que al empezar cualquier EN_KLAP es de una ejecución
# que se cortó (tiempo agotado). Vuelve a la cola; al tercer corte, ERROR para no atascar la fábrica.
for v in g("videos?estado=eq.EN_KLAP&select=id,intentos"):
    n = int(v.get("intentos") or 0) + 1
    requests.patch(f"{SB}/rest/v1/videos?id=eq.{v['id']}", headers={**h, "Content-Type": "application/json"}, timeout=30,
                   json={"estado": "ERROR" if n >= 3 else "APROBADO", "intentos": n, "motivo": f"ejecución cortada a mitad (intento {n})"})
pend = aj.get("prueba_pendiente") == "true" or ":" in (aj.get("prueba_version") or "") or aj.get("cortes_pendientes", "[]") not in ("", "[]") or (aj.get("motor_clips", "autoclip") == "autoclip" and g("videos?estado=eq.APROBADO&select=id&limit=1"))
import time
hoy = time.strftime("%Y-%m-%d")
_r = g(f"videos?estado=eq.APROBADO&select=id,creadores!inner(prioritaria_hasta)&creadores.prioritaria_hasta=gte.{hoy}&limit=1"); imprescindible = isinstance(_r, list) and bool(_r)
lleno = aj.get("cupo_lleno") == hoy and aj.get("cortes_pendientes", "[]") in ("", "[]") and not imprescindible and ":" not in (aj.get("prueba_version") or "")
print("autoclip=" + ("si" if pend and aj.get("stop") != "true" and not lleno else "no"))
