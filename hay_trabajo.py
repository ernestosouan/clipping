"""Decide si merece instalar AutoClip en esta ejecución (ahorra minutos de GitHub)."""
import os, requests
SB, K = os.environ.get("SUPABASE_URL", "").rstrip("/"), os.environ.get("SUPABASE_SERVICE_KEY", "")
if not SB or not K: print("autoclip=no"); raise SystemExit
h = {"apikey": K} if K.startswith("sb_") else {"apikey": K, "Authorization": f"Bearer {K}"}
g = lambda p: requests.get(f"{SB}/rest/v1/{p}", headers=h, timeout=30).json()
aj = {r["clave"]: r["valor"] for r in g("ajustes?select=clave,valor")}
pend = aj.get("prueba_pendiente") == "true" or ":" in (aj.get("prueba_version") or "") or aj.get("cortes_pendientes", "[]") not in ("", "[]") or (aj.get("motor_clips", "autoclip") == "autoclip" and g("videos?estado=eq.APROBADO&select=id&limit=1"))
import time
lleno = aj.get("cupo_lleno") == time.strftime("%Y-%m-%d") and aj.get("cortes_pendientes", "[]") in ("", "[]")
print("autoclip=" + ("si" if pend and aj.get("stop") != "true" and not lleno else "no"))
