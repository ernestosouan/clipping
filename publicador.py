"""PUBLICADOR (sin IA): clips LISTO -> Upload-Post (docs.upload-post.com/api/upload-video).
Solo publica si: no hay STOP, hay UPLOADPOST_API_KEY y perfil configurado, y
  - modo normal: ajustes.publicar = 'true' (respeta max_publicaciones_dia_por_red y la privacidad configurada), o
  - modo prueba: ajustes.prueba_publicacion = 'true' -> sube clips/prueba/1.mp4 SOLO a YouTube en PRIVADO y deja el resultado.
Nunca publica dos veces lo mismo: tabla publicaciones (UNIQUE clip+red+cuenta) e Idempotency-Key en Upload-Post."""
import re, os, sys, json, time, requests
SB, KEY, UP = os.environ.get("SUPABASE_URL", "").rstrip("/"), os.environ.get("SUPABASE_SERVICE_KEY", ""), os.environ.get("UPLOADPOST_API_KEY", "")
if not SB or not KEY: print("Sin configurar (faltan secrets de Supabase)."); sys.exit(0)
def _auth(k): return {"apikey": k} if k.startswith("sb_") else {"apikey": k, "Authorization": f"Bearer {k}"}
H = {**_auth(KEY), "Content-Type": "application/json"}
def sb(m, p, **kw):
    r = requests.request(m, f"{SB}/rest/v1/{p}", headers={**H, **kw.pop("headers", {})}, timeout=60, **kw)
    if r.status_code >= 300: raise RuntimeError(f"Supabase {r.status_code}: {r.text[:200]}")
    return r.json() if r.text else None
def ajuste(c, d=None):
    v = sb("GET", f"ajustes?clave=eq.{c}"); return v[0]["valor"] if v else d
def poner(c, v): sb("POST", "ajustes?on_conflict=clave", json={"clave": c, "valor": v}, headers={"Prefer": "resolution=merge-duplicates"})
def bajar(ruta):  # ruta = "clips/…/x.mp4" en Storage privado
    r = requests.get(f"{SB}/storage/v1/object/{ruta}", headers=_auth(KEY), timeout=300); r.raise_for_status(); return r.content

PRIVACIDAD = {  # 'privado' hasta que Ernesto diga lo contrario
    "privado": {"tiktok": {"privacy_level": "SELF_ONLY"}, "youtube": {"privacyStatus": "private"}},
    "publico": {"tiktok": {"privacy_level": "PUBLIC_TO_EVERYONE"}, "youtube": {"privacyStatus": "public"}},
}
def subir(perfil, redes, video, titulo, clave, privacidad="privado", descripcion=None, marca=False, portada=None):
    datos = [("user", perfil), ("title", titulo[:95] if redes == ["youtube"] else titulo[:2200]), ("async_upload", "true"), ("request_id", clave)]
    if descripcion: datos.append(("description", descripcion[:4900]))
    datos += [("platform[]", r) for r in redes]
    for r in redes:
        datos += list(PRIVACIDAD[privacidad].get(r, {}).items())
    if "youtube" in redes:  # declarar audiencia, categoría e idioma: sin esto YouTube deja el Short «pendiente de audiencia» y no lo reparte
        idioma = "en" if perfil == "ClipsEnglish" else "es"
        datos += [("selfDeclaredMadeForKids", "false"), ("categoryId", "20"), ("defaultLanguage", idioma), ("defaultAudioLanguage", idioma)]
    if "instagram" in redes: datos += [("media_type", "REELS"), ("thumb_offset", "1500")]  # portada: un fotograma con el gancho ya en pantalla, no el primero en negro
    if "tiktok" in redes and marca: datos.append(("brand_content_toggle", "true"))  # «Colaboración pagada»: obligatorio en campañas pagadas (TikTok y normas UE)
    archivos = {"video": ("clip.mp4", video, "video/mp4")}
    if portada:  # portada/miniatura propia: lo primero que ve la gente antes de pulsar
        campo = {"instagram": "cover_image", "tiktok": "tiktok_cover_image", "youtube": "thumbnail"}
        for r_ in redes:
            if r_ in campo: archivos[campo[r_]] = ("portada.jpg", portada, "image/jpeg")
    r = requests.post("https://api.upload-post.com/api/upload", timeout=120, data=datos,
                      files=archivos,
                      headers={"Authorization": f"Apikey {UP}", "Idempotency-Key": clave})
    return r.status_code, (r.json() if r.headers.get("content-type", "").startswith("application/json") else {"texto": r.text[:300]})

def actualizar_estados():  # recoge la URL pública de lo ya enviado
    for p in sb("GET", "publicaciones?estado=eq.ENVIADO&url=is.null&select=id,remote_id&limit=20"):
        r = requests.get("https://api.upload-post.com/api/uploadposts/status", params={"request_id": p["remote_id"]},
                         headers={"Authorization": f"Apikey {UP}"}, timeout=60)
        if not r.ok: continue
        j = r.json(); urls = []
        for v in (j.get("results") or j.get("platforms") or {}).values() if isinstance(j.get("results") or j.get("platforms"), dict) else (j.get("results") or []):
            if isinstance(v, dict) and (v.get("post_url") or v.get("url")): urls.append(v.get("post_url") or v.get("url"))
            if isinstance(v, dict) and v.get("error"):
                sb("PATCH", f"publicaciones?id=eq.{p['id']}", json={"estado": "ERROR", "error": str(v["error"])[:300]})
                try: sb("POST", "rpc/incidencia", json={"p_agente": "publicador", "p_problema": f"Publicación {p['id']} con ERROR en {p.get('plataforma','?')}: {str(v['error'])[:100]}", "p_detalle": str(v["error"])[:1500]})
                except Exception: pass
        if urls: sb("PATCH", f"publicaciones?id=eq.{p['id']}", json={"url": urls[0], "estado": "PUBLICADO"})
        else: sb("PATCH", f"publicaciones?id=eq.{p['id']}", json={"error": json.dumps(j)[:300]})

def main():
    try:  # latido: Vigía comprueba que GitHub sigue funcionando
        sb("POST", "ajustes?on_conflict=clave", headers={"Prefer": "resolution=merge-duplicates"},
           json={"clave": "ultimo_latido_github", "valor": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime())})
    except Exception: pass
    if ajuste("stop") == "true": print("STOP activo"); return
    if not UP: print("Upload-Post sin clave."); return
    # Perfiles de Upload-Post: uno por idioma (cuentas en español y cuentas en inglés). Se refresca la lista en cada pasada.
    r = requests.get("https://api.upload-post.com/api/uploadposts/users", headers={"Authorization": f"Apikey {UP}"}, timeout=60)
    try: j = r.json()
    except ValueError: j = {"texto": r.text[:300]}
    lista = j.get("profiles") or j.get("users") or []
    resumen = [{"perfil": p.get("username") or p.get("user"), "redes": [k for k, v in (p.get("social_accounts") or {}).items() if v]} for p in lista if isinstance(p, dict)]
    poner("uploadpost_perfiles", json.dumps({"http": r.status_code, "perfiles": resumen} if resumen else {"http": r.status_code, "respuesta": j}, ensure_ascii=False)[:2000])
    redes_de = {x["perfil"]: set(x["redes"]) for x in resumen if x["perfil"]}
    try: por_idioma = json.loads(ajuste("perfiles_idioma", "{}") or "{}")
    except ValueError: por_idioma = {}
    if not por_idioma and ajuste("uploadpost_perfil"): por_idioma = {"es": ajuste("uploadpost_perfil")}
    if not por_idioma and len(redes_de) == 1: por_idioma = {"es": next(iter(redes_de))}
    por_idioma = {k: v for k, v in por_idioma.items() if not redes_de or v in redes_de}
    if not por_idioma: print("Perfil de Upload-Post sin elegir (ajustes.perfiles_idioma)."); return
    perfil = por_idioma.get("es") or next(iter(por_idioma.values()))
    if ajuste("prueba_publicacion") == "true":
        try:
            code, resp = subir(perfil, ["youtube"], bajar("clips/prueba/1.mp4"), "Prueba privada GTA Factory", f"prueba-yt-{int(time.time())}")
            poner("prueba_publicacion_resultado", json.dumps({"http": code, "respuesta": resp}, ensure_ascii=False)[:2000])
        except Exception as e:
            poner("prueba_publicacion_resultado", json.dumps({"error": str(e)[:500]}, ensure_ascii=False))
        poner("prueba_publicacion", "false"); return
    actualizar_estados()
    if ajuste("publicar") != "true": print("Publicación desactivada (ajustes.publicar)."); return
    # Las campañas exigen enviar el enlace en <30 min: solo se publica cuando lo lanza el agente ENVIADOR
    # (que envía justo después), salvo que ajustes.publicar_en_cron = 'true'.
    if os.environ.get("PUBLICAR_AHORA") != "si" and ajuste("publicar_en_cron", "false") != "true":
        print("Esperando al ENVIADOR para publicar."); return
    redes = [r.strip() for r in (ajuste("redes", "youtube") or "").split(",") if r.strip()]
    tope = int(ajuste("max_publicaciones_dia_por_red", "3")); priv = ajuste("privacidad", "privado")
    hoy = time.strftime("%Y-%m-%d")
    # ANTI-SHADOWBAN: nada de ráfagas. Como mucho N por red en cada pasada, un hueco mínimo entre publicaciones de la misma red
    # y solo dentro del horario de publicación (hora local de ajustes.zona_horaria).
    por_pasada = int(ajuste("max_por_red_por_pasada", "1")); hueco = int(ajuste("minutos_entre_publicaciones", "90"))
    try:
        from zoneinfo import ZoneInfo; import datetime as _dt
        h_local = _dt.datetime.now(ZoneInfo(ajuste("zona_horaria", "Europe/Madrid"))).hour
        # HORARIO POR CUENTA Y TIPO: cada cuenta tiene sus horas para clips de campaña y sus horas para vídeos propios
        try: HORARIO = json.loads(ajuste("horario_publicacion", "") or "{}")
        except ValueError: HORARIO = {}
        if HORARIO:
            if h_local not in {h for v in HORARIO.values() for lst in v.values() for h in lst}: print(f"Ninguna cuenta publica a las {h_local} h."); return
        else:
            h_ini, h_fin = [int(x) for x in ajuste("horas_publicacion", "10-23").split("-")]
            if not (h_ini <= h_local <= h_fin): print(f"Fuera del horario de publicación ({h_ini}-{h_fin} h)."); return
        # PLAZO DE 30 MIN: el ENVIADOR pasa a los :41. Solo se publica entre los :15 y los :32 de cada hora, para que todo lo
        # publicado se envíe a la campaña como mucho ~25 min después. Una ejecución que llegue tarde (GitHub se retrasa) no publica.
        m_ini, m_fin = [int(x) for x in ajuste("ventana_publicacion_min", "15-32").split("-")]
        m_local = _dt.datetime.now(ZoneInfo(ajuste("zona_horaria", "Europe/Madrid"))).minute
        if not (m_ini <= m_local <= m_fin) and os.environ.get("FORZAR_VENTANA") != "si":
            print(f"Fuera de la ventana de publicación (:{m_ini:02}-:{m_fin:02}): el Enviador no llegaría a tiempo."); return
    except Exception as e: print("horario:", e)
    marca = ajuste("tiktok_contenido_marca", "true") == "true" and priv == "publico"  # TikTok no deja marcar como colaboración un vídeo privado
    import datetime as _dt2
    for idioma, perfil in por_idioma.items():
        for red in redes:
            if redes_de and red not in redes_de.get(perfil, set()): continue  # esa cuenta no está conectada en esa red
            # ¿Qué toca en esta cuenta a esta hora? clips de campaña o vídeo propio (los propios NO cuentan en el cupo de clips)
            hp = (HORARIO.get(perfil) or HORARIO.get("*") or {}) if HORARIO else {}
            tipo = "clips" if not hp or h_local in hp.get("clips", []) else ("propios" if h_local in hp.get("propios", []) else None)
            if not tipo: continue
            hoy_pubs = sb("GET", f"publicaciones?plataforma=eq.{red}&cuenta=eq.{perfil}&publicado_at=gte.{hoy}&estado=neq.OMITIDO&select=id,clips(klap_project_id)")
            es_prop = lambda p_: str(((p_.get("clips") or {}).get("klap_project_id")) or "").startswith("propio-")
            hechas = sum(1 for p_ in hoy_pubs if es_prop(p_) == (tipo == "propios"))
            if tipo == "propios" and hechas >= int(ajuste("propios_por_dia", "2")): continue
            # Campañas IMPRESCINDIBLES (creadores.prioritaria_hasta >= hoy): cupo extra y hueco más corto, solo para sus clips
            extra = int(ajuste("cupo_extra_imprescindible", "2")); hueco_imp = int(ajuste("minutos_entre_publicaciones_imprescindible", "30"))
            if tipo == "clips" and hechas >= tope + extra: print(f"{perfil}/{red}: cupo de clips lleno ({hechas})."); continue
            hace_min = 10 ** 6
            ultima = sb("GET", f"publicaciones?plataforma=eq.{red}&cuenta=eq.{perfil}&estado=neq.OMITIDO&publicado_at=not.is.null&order=publicado_at.desc&limit=1&select=publicado_at")
            if ultima:
                t0 = _dt2.datetime.fromisoformat(ultima[0]["publicado_at"].replace("Z", "+00:00"))
                hace_min = (_dt2.datetime.now(_dt2.timezone.utc) - t0).total_seconds() / 60
                if hace_min < min(hueco, hueco_imp): print(f"{perfil}/{red}: última publicación hace menos de {min(hueco, hueco_imp)} min."); continue
            en_pasada = 0
            # RESCATE: si a partir de hora_rescate esta cuenta aún no ha publicado nada hoy en esta red, vale cualquier clip
            # listo (aunque sea de otro idioma o de una campaña que no pague esta red): mínimo 1 publicación al día por red.
            try:
                from zoneinfo import ZoneInfo as _ZI
                h_local = _dt2.datetime.now(_ZI(ajuste("zona_horaria", "Europe/Madrid"))).hour
            except Exception: h_local = 0
            rescate = tipo == "clips" and hechas == 0 and h_local >= int(ajuste("hora_rescate", "21"))
            candidatos = sb("GET", "clips?estado=eq.LISTO&order=viralidad.desc,id.asc&limit=100&select=*,videos(creador_id,creadores(activo,permiso_caduca,reglas,plantilla_caption,plantilla_caption_version,redes_aceptadas,idioma,prioritaria_hasta,prioridad,en_espera,permiso_tipo))")
            # Reparto del cupo: primero las campañas de más prioridad (las que pagan por CPM), luego el contenido de relleno
            candidatos.sort(key=lambda c: (-(((c.get("videos") or {}).get("creadores") or {}).get("prioridad") or 5), -float(c.get("viralidad") or 0)))
            if rescate:  # en el rescate, antes que nada un clip del idioma de esta cuenta (y de una campaña que pague esta red)
                def _encaja(c):
                    cr_ = (c.get("videos") or {}).get("creadores") or {}
                    l_ = c.get("idioma") or cr_.get("idioma") or "es"
                    paga = not cr_.get("redes_aceptadas") or red in [x.strip() for x in cr_["redes_aceptadas"].split(",")]
                    return (0 if (por_idioma.get(l_) or por_idioma.get("es") or perfil) == perfil else 1, 0 if paga else 1)
                candidatos.sort(key=_encaja)
            motivos = []
            # RELLENO: si en una hora de clips no hay ningún clip de campaña que publicar aquí, sale un vídeo propio extra
            # (los días sin campañas de GTA 6 se cubren con más vídeos propios), sin quitar los de las horas de propios
            modos = ["normal"]
            if tipo == "clips" and ajuste("relleno_propios", "true") == "true":
                lang_cuenta = next((l for l, pf in por_idioma.items() if pf == perfil), "es")
                propios_hoy = sum(1 for p_ in hoy_pubs if es_prop(p_))
                quedan_horas = len([x for x in (hp or {}).get("propios", []) if x > h_local])
                cola_propios = sum(1 for c in candidatos if (((c.get("videos") or {}).get("creadores") or {}).get("permiso_tipo") == "propio") and (c.get("idioma") or "es") == lang_cuenta)
                if cola_propios > quedan_horas and propios_hoy < int(ajuste("propios_por_dia", "3")) + int(ajuste("relleno_propios_max", "2")):
                    modos.append("relleno")
            for modo in modos:
                if modo == "relleno" and en_pasada: break
                tipo_c = "propios" if modo == "relleno" else tipo
                for c in candidatos:
                    if en_pasada >= por_pasada: break
                    cr = ((c.get("videos") or {}).get("creadores") or {})
                    if red == "instagram" and str((c.get("videos") or {}).get("creador_id")) not in [x.strip() for x in (ajuste("instagram_solo_creadores", "11") or "11").split(",")]:
                        continue  # Instagram: solo vídeos propios (originales); los clips de streamers hundían el alcance de las cuentas
                    if not cr.get("activo") or (cr.get("permiso_caduca") and cr["permiso_caduca"] < hoy): motivos.append(f"{c['id']}:inactivo"); continue
                    if cr.get("en_espera"): motivos.append(f"{c['id']}:en_espera"); continue  # la campaña no admite envíos ahora (límite de clips): se guarda sin publicar
                    if (cr.get("permiso_tipo") == "propio") != (tipo_c == "propios"): motivos.append(f"{c['id']}:tipo"); continue  # cada tipo en sus horas
                    imp = bool(cr.get("prioritaria_hasta") and cr["prioritaria_hasta"] >= hoy)
                    if tipo_c == "clips" and hechas >= (tope + extra if imp else tope): motivos.append(f"{c['id']}:cupo"); continue  # cupo normal lleno: solo pasan las imprescindibles
                    if hace_min < (hueco_imp if imp else hueco): motivos.append(f"{c['id']}:hueco"); continue
                    lang = c.get("idioma") or cr.get("idioma") or "es"  # el idioma del clip manda (versiones traducidas)
                    if c.get("original_id") and lang not in por_idioma: motivos.append(f"{c['id']}:sin_cuenta"); continue  # versión traducida sin cuenta de ese idioma
                    destino = por_idioma.get(lang) or por_idioma.get("es") or perfil
                    if red == "youtube" and c.get("original_id") and lang != (cr.get("idioma") or lang) and int(cr.get("prioridad") or 5) < 10:
                        motivos.append(f"{c['id']}:version_traducida_youtube"); continue  # YouTube: solo propios y campañas en su idioma; las versiones traducidas solo si es un creador enorme (MrBeast)
                    if destino != perfil and not rescate: motivos.append(f"{c['id']}:otro_idioma"); continue  # cada clip solo en las cuentas de su idioma
                    if destino != perfil and int(cr.get("prioridad") or 5) >= 10: motivos.append(f"{c['id']}:prioridad_otra_cuenta"); continue  # los de máxima prioridad (MrBeast, GTA 6) no se gastan en otra cuenta
                    if not rescate and cr.get("redes_aceptadas") and red not in [x.strip() for x in cr["redes_aceptadas"].split(",")]: motivos.append(f"{c['id']}:red_no_paga"); continue  # la campaña no paga en esta red
                    if sb("GET", f"publicaciones?clip_id=eq.{c['id']}&plataforma=eq.{red}&cuenta=eq.{perfil}&estado=neq.OMITIDO&select=id"): motivos.append(f"{c['id']}:ya_publicado"); continue  # ya está en ESTA cuenta
                    titulo = (c.get("titulo") or "Clip").strip()
                    plantilla = cr.get("plantilla_caption") or "{titulo}"
                    if c.get("original_id"):  # versión traducida: título = gancho en su idioma, texto de campaña de la versión si existe
                        titulo = (c.get("gancho") or titulo).strip().capitalize()
                        plantilla = cr.get("plantilla_caption_version") or plantilla
                    texto = plantilla.replace("{titulo}", titulo)
                    try: portada = bajar(c.get("portada") or c["mp4_url"].rsplit(".", 1)[0] + ".jpg")  # la de la fábrica va al lado del vídeo
                    except Exception: portada = None
                    if red == "youtube":  # título corto (solo la primera línea) + descripción con el texto completo
                        titulo_yt = next((l.strip() for l in titulo.splitlines() if l.strip() and not l.strip().startswith("@")), titulo)[:95]
                        menciones = [m for m in dict.fromkeys(re.findall(r"@[A-Za-z0-9_.]+", plantilla)) if m.lower() not in titulo_yt.lower()]
                        if menciones:  # las campañas (p. ej. Vyro) exigen la etiqueta también en el título del Short
                            extra = " " + " ".join(menciones)
                            titulo_yt = titulo_yt[:95 - len(extra)].rstrip() + extra
                        code, resp = subir(perfil, [red], bajar(c["mp4_url"]), titulo_yt, f"clip-{c['id']}-{red}-{perfil}", priv, descripcion=texto, portada=portada)
                    else:
                        code, resp = subir(perfil, [red], bajar(c["mp4_url"]), texto, f"clip-{c['id']}-{red}-{perfil}", priv,
                                          marca=marca and int(cr.get("prioridad") or 5) >= 3, portada=portada)  # relleno sin pago (prioridad < 3): sin «Paid partnership», que hace a TikTok silenciar la música
                    ok = code < 300 and resp.get("success", True); hechas += 1; en_pasada += 1
                    sb("POST", "publicaciones?on_conflict=clip_id,plataforma,cuenta", headers={"Prefer": "resolution=merge-duplicates"},
                       json={"clip_id": c["id"], "plataforma": red, "cuenta": perfil, "estado": "ENVIADO" if ok else "ERROR",
                             "remote_id": f"clip-{c['id']}-{red}-{perfil}", "error": None if ok else json.dumps(resp)[:300],
                             "publicado_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
            if en_pasada and len(modos) > 1 and tipo_c == "propios": print(f"{perfil}/{red}: hora de clips sin campaña → vídeo propio de relleno")
            if not en_pasada and tipo == "clips": print(f"{perfil}/{red} ({tipo}): nada publicado; {len(candidatos)} candidatos, descartes {motivos[:20]}")
    poner("perfiles_idioma_activos", json.dumps(por_idioma))

def revisar_cupo():
    """Si todas las parejas (cuenta, red) en las que pagan nuestras campañas activas llegaron al tope diario, marca ajustes.cupo_lleno = hoy.
    Radar y la fábrica lo leen y dejan de buscar y de hacer clips hasta el día siguiente (el Enviador sigue, para enviar lo publicado)."""
    try:
        hoy = time.strftime("%Y-%m-%d"); tope = int(ajuste("max_publicaciones_dia_por_red", "3"))
        redes = [r.strip() for r in (ajuste("redes", "youtube") or "").split(",") if r.strip()]
        try: por_idioma = json.loads(ajuste("perfiles_idioma_activos", "{}") or "{}")
        except ValueError: por_idioma = {}
        activas = set()
        for cr in sb("GET", "creadores?activo=eq.true&select=redes_aceptadas,idioma,version_idioma"):
            ra = cr.get("redes_aceptadas")
            cuentas = {por_idioma.get(cr.get("idioma") or "es") or por_idioma.get("es") or ""}
            if cr.get("version_idioma") and por_idioma.get(cr["version_idioma"]): cuentas.add(por_idioma[cr["version_idioma"]])  # su versión traducida
            for red in (set(redes) if not ra else {x.strip() for x in ra.split(",")} & set(redes)):
                if red == "instagram": continue  # en Instagram ya no van clips de campañas (solo propios)
                for cuenta in cuentas: activas.add((cuenta, red))
        if not activas: return
        def hechas(cuenta, red):
            filtro = f"&cuenta=eq.{cuenta}" if cuenta else ""
            pubs = sb("GET", f"publicaciones?plataforma=eq.{red}{filtro}&publicado_at=gte.{hoy}&estado=neq.OMITIDO&select=id,clips(klap_project_id)")
            return sum(1 for p_ in pubs if not str(((p_.get("clips") or {}).get("klap_project_id")) or "").startswith("propio-"))  # los propios no cuentan
        llenas = [(c, r) for c, r in activas if hechas(c, r) >= tope]
        if len(llenas) == len(activas):
            if ajuste("cupo_lleno") != hoy: poner("cupo_lleno", hoy); print(f"Cupo diario lleno en {sorted(llenas)}")
    except Exception as e: print("revisar_cupo:", e)

def limpiar_almacen():
    """El plan gratuito de Supabase da 1 GB de almacenamiento (~110 clips). Los clips de más de N días (ajustes.dias_guardar_clips, 7 por
    defecto) ya están publicados o se han quedado viejos para su campaña: se borra el archivo y el clip queda como PUBLICADO (archivado)."""
    try:
        dias = int(ajuste("dias_guardar_clips", "7"))
        limite = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - dias * 86400))
        viejos = sb("GET", f"clips?creado=lt.{limite}&mp4_url=not.is.null&select=id,mp4_url,estado,motivo&limit=100")
        for c in viejos:
            ruta = c["mp4_url"]; bucket, _, obj = ruta.partition("/")
            requests.delete(f"{SB}/storage/v1/object/{bucket}", headers={**_auth(KEY), "Content-Type": "application/json"},
                            json={"prefixes": [obj]}, timeout=60)
            sb("PATCH", f"clips?id=eq.{c['id']}", json={"mp4_url": None, "vista_url": None, "estado": "PUBLICADO" if c["estado"] == "LISTO" else c["estado"],
                                                       "motivo": ((c.get("motivo") or "") + f" · archivo borrado a los {dias} días")[:300]})
        if viejos: print(f"Almacén: borrados {len(viejos)} clips de más de {dias} días")
        # Campañas cerradas (creador inactivo): sus archivos ya no sirven → se borran para liberar espacio
        muertos = [c for c in sb("GET", "clips?mp4_url=not.is.null&select=id,mp4_url,estado,motivo,videos(creadores(activo))&limit=200")
                   if ((c.get("videos") or {}).get("creadores") or {}).get("activo") is False]
        for c in muertos:
            bucket, _, obj = c["mp4_url"].partition("/")
            requests.delete(f"{SB}/storage/v1/object/{bucket}", headers={**_auth(KEY), "Content-Type": "application/json"},
                            json={"prefixes": [obj]}, timeout=60)
            sb("PATCH", f"clips?id=eq.{c['id']}", json={"mp4_url": None, "vista_url": None,
                                                       "estado": "BLOQUEADO" if c["estado"] in ("LISTO", "GENERADO", "EXPORTADO") else c["estado"],
                                                       "motivo": ((c.get("motivo") or "") + " · campaña cerrada: archivo borrado")[:300]})
        if muertos: print(f"Almacén: borrados {len(muertos)} clips de campañas cerradas")
    except Exception as e: print("limpiar_almacen:", e)

def marcar_publicados():
    """Un clip que ya salió en todas las redes que paga su campaña pasa a PUBLICADO: así «LISTO» = de verdad pendiente
    (Radar y el Vigía cuentan los LISTO para saber si hace falta buscar más campañas)."""
    try:
        redes = {r.strip() for r in (ajuste("redes", "youtube") or "").split(",") if r.strip()}
        for c in sb("GET", "clips?estado=eq.LISTO&select=id,videos(creadores(redes_aceptadas))&limit=200"):
            ra = ((c.get("videos") or {}).get("creadores") or {}).get("redes_aceptadas") or ""
            objetivo = ({x.strip() for x in ra.split(",")} & redes) if ra else redes
            hechas = {p["plataforma"] for p in sb("GET", f"publicaciones?clip_id=eq.{c['id']}&estado=not.in.(ERROR,OMITIDO)&select=plataforma")}
            if objetivo and objetivo <= hechas:
                sb("PATCH", f"clips?id=eq.{c['id']}", json={"estado": "PUBLICADO"})
    except Exception as e: print("marcar_publicados:", e)

if __name__ == "__main__":
    main(); marcar_publicados(); revisar_cupo(); limpiar_almacen()
