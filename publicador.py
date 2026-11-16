"""PUBLICADOR (sin LLM): clips LISTO -> redes. DESACTIVADO hasta ajustes.publicar='true' y una integración configurada.
Integración prevista: Upload-Post (una API para TikTok/Instagram/YouTube) o APIs oficiales auditadas.
El endpoint exacto de subida se fija al conectar la cuenta (docs.upload-post.com/api/upload-video)."""
import os, sys, time, requests
def _auth(k):  # claves nuevas (sb_secret_…) van solo en «apikey»; las antiguas (JWT) también en Authorization
    return {"apikey": k} if k.startswith("sb_") else {"apikey": k, "Authorization": f"Bearer {k}"}
if not os.environ.get("SUPABASE_URL") or not os.environ.get("SUPABASE_SERVICE_KEY"):
    print("Sin configurar (faltan secrets de Supabase): no se hace nada."); sys.exit(0)
SB, KEY = os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"]
H = {**_auth(KEY), "Content-Type": "application/json"}
def sb(m, p, **kw):
    r = requests.request(m, f"{SB}/rest/v1/{p}", headers=H, timeout=30, **kw); r.raise_for_status(); return r.json() if r.text else None
def ajuste(c): return sb("GET", f"ajustes?clave=eq.{c}")[0]["valor"]
def main():
    if ajuste("stop") == "true" or ajuste("publicar") != "true": print("Publicación desactivada (stop/publicar)."); return
    if not os.environ.get("UPLOADPOST_API_KEY"): print("Sin integración de publicación configurada."); return
    # Se completa al conectar la integración: por cada clip LISTO de creador con permiso vigente,
    # respetando max_publicaciones_dia_por_red y las reglas de la campaña (marca de agua, mención, hashtags),
    # subir, registrar en publicaciones (unique clip+red+cuenta evita duplicados) y marcar PUBLICADO.
    print("Integración pendiente de verificar con la documentación del proveedor elegido.")
if __name__ == "__main__": main()
