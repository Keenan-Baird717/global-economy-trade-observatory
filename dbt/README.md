## dbt

This dbt project builds `staging` and `marts` models in Postgres.

### Run locally

Set `DBT_PROFILES_DIR` to this folder so dbt uses the included `profiles.yml`.

PowerShell:

```powershell
$env:DBT_PROFILES_DIR = (Resolve-Path .).Path
dbt deps
dbt build
```


