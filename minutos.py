"""Cuenta los minutos de GitHub Actions gastados este mes (aprox., cada ejecución redondeada al minuto) y los guarda en
ajustes.minutos_github_mes para que Vigía avise antes de llegar al límite gratuito (2.000 min/mes en repos privados)."""
import os, math, time, requests, datetime as dt
SB, K, GH, REPO = os.environ.get("SUPABASE_URL", "").rstrip("/"), os.environ.get("SUPABASE_SERVICE_KEY", ""), os.environ.get("GITHUB_TOKEN", ""), os.environ.get("GITHUB_REPOSITORY", "")
if not (SB and K and GH and REPO): raise SystemExit
mes = time.strftime("%Y-%m-01"); total, pagina = 0, 1
while True:
    r = requests.get(f"https://api.github.com/repos/{REPO}/actions/runs", params={"created": f">={mes}", "per_page": 100, "page": pagina},
                     headers={"Authorization": f"Bearer {GH}", "Accept": "application/vnd.github+json"}, timeout=30)
    runs = r.json().get("workflow_runs", []) if r.ok else []
    for x in runs:
        if x.get("run_started_at") and x.get("updated_at") and x.get("status") == "completed":
            a = dt.datetime.fromisoformat(x["run_started_at"].replace("Z", "+00:00")); b = dt.datetime.fromisoformat(x["updated_at"].replace("Z", "+00:00"))
            total += max(1, math.ceil((b - a).total_seconds() / 60))
    if len(runs) < 100: break
    pagina += 1
h = {"apikey": K} if K.startswith("sb_") else {"apikey": K, "Authorization": f"Bearer {K}"}
requests.post(f"{SB}/rest/v1/ajustes?on_conflict=clave", headers={**h, "Content-Type": "application/json", "Prefer": "resolution=merge-duplicates"},
              json={"clave": "minutos_github_mes", "valor": f"{total} min en {mes[:7]} (límite gratis 2000)"}, timeout=30)
print(total, "minutos este mes")
