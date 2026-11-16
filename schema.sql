-- GTA Factory – esquema (proyecto Supabase NUEVO y aislado). Sin datos personales.
create table creadores (
  id bigint generated always as identity primary key,
  nombre text not null, plataforma text not null, canal_url text not null unique,
  feed_url text,                      -- p. ej. https://www.youtube.com/feeds/videos.xml?channel_id=...
  permiso_tipo text not null check (permiso_tipo in ('campaña','licencia_escrita','política_pública')),
  permiso_evidencia_url text not null, -- enlace a la campaña / licencia / política (obligatorio)
  permiso_caduca date, ia_permitida boolean not null default false, marca_agua boolean default false,
  reglas text, activo boolean not null default false,  -- solo Ernesto lo pone a true tras revisar la evidencia
  creado timestamptz default now());
create table videos (
  id bigint generated always as identity primary key,
  creador_id bigint references creadores(id), plataforma text not null, source_id text not null,
  url text not null, titulo text, publicado_at timestamptz,
  estado text not null default 'NUEVO' check (estado in ('NUEVO','APROBADO','EN_KLAP','CLIPS_LISTOS','DESCARTADO','ERROR')),
  motivo text, klap_task_id text, klap_folder_id text, intentos int default 0,
  creado timestamptz default now(), unique (plataforma, source_id));      -- evita duplicados
create table clips (
  id bigint generated always as identity primary key,
  video_id bigint references videos(id), klap_project_id text not null unique, titulo text,
  viralidad numeric, mp4_url text, sha256 text,
  estado text not null default 'GENERADO' check (estado in ('GENERADO','EXPORTADO','LISTO','PUBLICADO','BLOQUEADO','ERROR')),
  motivo text, creado timestamptz default now());
create table publicaciones (
  id bigint generated always as identity primary key,
  clip_id bigint references clips(id), plataforma text not null, cuenta text not null,
  estado text not null default 'PENDIENTE', remote_id text, error text, publicado_at timestamptz,
  unique (clip_id, plataforma, cuenta));
create table ajustes (clave text primary key, valor text not null);
insert into ajustes values
  ('stop','false'),                 -- apagado de emergencia: 'true' detiene CLIPPER y PUBLICADOR
  ('publicar','false'),             -- PUBLICADOR no publica nada hasta 'true'
  ('max_videos_dia','3'), ('max_clips_por_video','3'), ('max_exports_por_video','2'),
  ('max_publicaciones_dia_por_red','3'), ('min_viralidad','70'), ('gasto_max_usd_dia','8');
create table gasto (dia date primary key default current_date, usd numeric not null default 0);
alter table creadores enable row level security; alter table videos enable row level security;
alter table clips enable row level security; alter table publicaciones enable row level security;
alter table ajustes enable row level security; alter table gasto enable row level security;
-- Sin políticas públicas: solo la service_role (GitHub Actions) y el panel de Supabase acceden.
