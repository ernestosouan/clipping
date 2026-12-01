# GTA Factory – clipping autorizado

- **CAZADOR** (tarea programada de Claude, Haiku): mete en `videos` los vídeos nuevos de creadores/campañas con permiso registrado en `creadores`.
- **CLIPPER** (`clipper.py`, sin IA propia): manda los vídeos APROBADO a Klap y guarda los mejores clips.
- **PUBLICADOR** (`publicador.py`): desactivado hasta `ajustes.publicar = 'true'` y una integración configurada.

Base de datos: Supabase `gta-factory` (esquema en `schema.sql`). Corre cada hora en GitHub Actions (`.github/workflows/factory.yml`).

## Secrets necesarios (Settings → Secrets and variables → Actions)
- `SUPABASE_URL` = https://xtsjlbvoqccfbcrvrdzt.supabase.co
- `SUPABASE_SERVICE_KEY` = clave service_role del proyecto (Supabase → Project Settings → API). Solo aquí, nunca en el código.
- `KLAP_API_KEY` = klap.app/rest-api
- `UPLOADPOST_API_KEY` = (opcional, cuando se decida la publicación)

## Apagado de emergencia
`update ajustes set valor='true' where clave='stop';`
