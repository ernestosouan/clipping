"""Muestras de voz para los vídeos propios (narrador de curiosidades). Gemini TTS, misma clave que la fábrica (LLM_API_KEY).
Deja un .mp3 por voz en ./voces/ (el workflow lo sube como artefacto para escucharlo)."""
import base64, json, os, subprocess, time, requests

KEY = os.environ["LLM_API_KEY"]
MODELO = os.environ.get("TTS_MODELO", "gemini-2.5-flash-preview-tts")
TEXTO = ("¿Sabías que GTA 6 tiene cosas que el juego nunca te explica? Hoy te enseño tres. "
         "La primera: si dejas pulsado el botón de correr mientras saltas, llegas mucho más lejos. "
         "La segunda es todavía mejor, y casi nadie la conoce. Y la tercera… mándasela a ese amigo que siempre se pierde por el mapa.")
ESTILO = ("Lee esto como un narrador de vídeos de curiosidades de TikTok en español de España: voz cercana y natural, "
          "ritmo ágil, con energía y entusiasmo pero sin gritar, como si se lo contaras a un amigo")
VOCES = [v.strip() for v in (os.environ.get("VOCES") or "Puck,Fenrir,Orus,Charon,Enceladus,Algenib,Kore,Zephyr").split(",") if v.strip()]

os.makedirs("voces", exist_ok=True)
for i, voz in enumerate(VOCES):
    if i: time.sleep(25)  # el plan gratuito de Gemini TTS admite pocas peticiones por minuto
    r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{MODELO}:generateContent",
                      headers={"x-goog-api-key": KEY, "Content-Type": "application/json"}, timeout=180,
                      json={"contents": [{"parts": [{"text": f"{ESTILO}:\n{TEXTO}"}]}],
                            "generationConfig": {"responseModalities": ["AUDIO"],
                                                 "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voz}}}}})
    if r.status_code != 200:
        print(voz, "ERROR", r.status_code, r.text[:300]); continue
    try:
        datos = base64.b64decode(r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]["data"])
    except Exception as e:
        print(voz, "sin audio:", e, json.dumps(r.json())[:300]); continue
    pcm = f"voces/{voz}.pcm"
    open(pcm, "wb").write(datos)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "s16le", "-ar", "24000", "-ac", "1", "-i", pcm,
                    "-b:a", "128k", f"voces/{voz}.mp3"], check=True)
    os.remove(pcm)
    print(voz, "ok")
