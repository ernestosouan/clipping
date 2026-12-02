"""Vuelve a animar un vídeo propio que sigue en la cola (LISTO) con el director de arte, y sustituye el mp4 en Storage (misma ruta)."""
import json, sys, pathlib
import propio_diario as p, video_propio

for vid in sys.argv[1:]:
    ruta = pathlib.Path("propios/guiones") / f"{vid}.json"
    g = json.loads(ruta.read_text(encoding="utf-8"))
    c = p.sb("GET", f"clips?klap_project_id=eq.{vid}&select=id,estado")
    if not c or c[0]["estado"] != "LISTO": print(vid, "ya no está en la cola:", c); continue
    g = p.arte_palabras(p.arte(g))
    for e in g["escenas"]:
        v = e.get("visual") or {}
        print(" -", e.get("icono"), v.get("tipo"), v.get("valor", ""), v.get("etiqueta", ""))
    ruta.write_text(json.dumps(g, ensure_ascii=False, indent=1), encoding="utf-8")
    mp4 = video_propio.main(str(ruta))
    p.subir(mp4, f"clips/propios/{vid}.mp4")
    cambios = {"titulo": g["caption"][:2000]} if g.get("caption") else {}
    jpg = pathlib.Path(str(mp4)).with_suffix(".jpg")
    if jpg.exists(): cambios["portada"] = p.subir_img(jpg, f"clips/propios/{vid}.jpg")
    if cambios: p.sb("PATCH", f"clips?klap_project_id=eq.{vid}", json=cambios)
    print("sustituido:", vid)
