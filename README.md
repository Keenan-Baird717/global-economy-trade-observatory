# Global Economy & Trade Observatory (Warehouse + BI)

Portfolio-ready data engineering project:

- **Sources**: World Bank Indicators API + UN Comtrade API
- **Bronze**: raw payload landing (local disk by default; optional MinIO)
- **Silver**: normalized staging tables in Postgres
- **Gold**: dbt marts optimized for Power BI (star schema + wide marts)
- **Orchestration**: Prefect flow (extract → load → dbt)

## Repo layout

- `infra/` – Docker (Postgres, MinIO)
- `pipelines/` – Python extract/load jobs + Prefect flows
- `dbt/` – dbt project (models/tests/docs)
- `powerbi/` – `.pbix` and notes
- `docs/` – ERD, architecture, data dictionary

If you’re picking this project back up after a break, start here:
- `docs/NEXT_STEPS.md`

## Quickstart (local dev)

### 1) Prereqs

- Docker Desktop (recommended) **or** a local Postgres install
- Python 3.11+
- dbt-core + dbt-postgres (installed via `pip`)

### 2) Configure env

Copy `config/env.example` to `config/env.local` and fill values as needed.

### 3) Start infrastructure

#### Option A (recommended): Docker Desktop (Postgres + optional MinIO)

If `docker` is not recognized, install Docker Desktop first.

PowerShell (via winget):

```powershell
winget install -e --id Docker.DockerDesktop
```

Then reboot if prompted, open Docker Desktop once, and try:

```bash
docker compose -f infra/docker-compose.yml up -d
```

This starts:

- Postgres on `localhost:5432` (db: `warehouse`, user: `warehouse`, pw: `warehouse`)
- MinIO on `localhost:9000` (console `localhost:9001`) if enabled in compose

#### Option B: No Docker (local Postgres)

Install Postgres, create the DB/user, and run the init SQL:

```powershell
# Example (via winget)
winget install -e --id PostgreSQL.PostgreSQL

# Then in psql (adjust paths/credentials to your install)
psql -U postgres -c "create user warehouse with password 'warehouse';"
psql -U postgres -c "create database warehouse owner warehouse;"
psql -U warehouse -d warehouse -f infra/sql/init.sql
```

Then set `POSTGRES_HOST/PORT/DB/USER/PASSWORD` in `config/env.local` to match your local Postgres.

### 4) Create Python venv + install deps

```bash
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

### 5) Run a minimal World Bank load (bronze → Postgres)

```bash
python -m pipelines.cli wb-countries
python -m pipelines.cli wb-indicators --indicators NY.GDP.MKTP.CD,EN.GHG.CO2.PC.CE.AR5 --start-year 2000 --end-year 2023
```

### 6) Run dbt (build marts)

```bash
cd dbt
dbt deps
dbt build
```

### 7) Power BI

- Connect Power BI to Postgres
- Use `marts.*` tables as your semantic model base (star schema + wide marts)

## Notes

- Bronze payloads are stored under `data/bronze/...` (and optionally mirrored to MinIO).
- API keys/secrets should live in `config/env.local` (never commit).
- Comtrade connectivity is environment-dependent; if the API host changes, set `COMTRADE_BASE_URL` in `config/env.local`.

## Comtrade (batch load)

Comtrade uses **M49 numeric codes** for reporters/partners in the current UN Comtrade v1 API (e.g. USA=`842`).

Example: batch load G7 trade totals (imports+exports vs world) for 2000–2023:

```powershell
python -m pipelines.cli comtrade-batch --reporters 842,124,826,250,276,380,392 --start-year 2000 --end-year 2023 --partner 0 --commodity TOTAL --flows both --sleep-seconds 1.0
```


