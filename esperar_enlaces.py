"""Tras publicar: espera a que Upload-Post devuelva las URL públicas (hasta ~13 min, antes de que pase el ENVIADOR a los :41; YouTube a veces tarda) para que el ENVIADOR las envíe."""
import os, subprocess, time, requests
SB, K = os.environ["SUPABASE_URL"].rstrip("/"), os.environ["SUPABASE_SERVICE_KEY"]
H = {"apikey": K} if K.startswith("sb_") else {"apikey": K, "Authorization": f"Bearer {K}"}
for intento in range(13):
    r = requests.get(f"{SB}/rest/v1/publicaciones?estado=eq.ENVIADO&url=is.null&select=id", headers=H, timeout=30)
    if not (r.ok and r.json()): print("Sin publicaciones pendientes de enlace."); break
    time.sleep(60)
    subprocess.run(["python", "publicador.py"], env={**os.environ, "PUBLICAR_AHORA": "no"}, check=False)
