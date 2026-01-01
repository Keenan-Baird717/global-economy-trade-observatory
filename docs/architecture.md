## Architecture (Bronze/Silver/Gold)

- **Bronze (raw)**: API payloads stored as-is (`data/bronze/...`) and optionally mirrored to MinIO.
- **Silver (staging)**: Cleaned/typed tables in Postgres (`staging` schema).
- **Gold (marts)**: Analytics-ready dbt models (`marts` schema) consumed by Power BI.

Orchestration:

- Prefect flow executes: extract → land raw → load normalized → run dbt build


