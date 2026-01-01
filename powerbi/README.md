## Power BI

Put your `.pbix` file here and add short notes:

- connection settings (Postgres host/db/schema)
- measures created
- pages/visuals

Quick connection reminder:

- Host: `localhost`
- Port: `5432`
- Database: `warehouse`
- Schema to use: `public_marts`

### Recommended tables (semantic model)

- `public_marts.gdp_vs_trade_openness_by_country_year` (main wide fact for visuals)
- `public_marts.dim_country`
- `public_marts.dim_date`

Notes:

- For a portfolio demo, **Import mode** is usually simplest and fastest; refresh after running ingestion + `dbt build`.
- `trade_openness_pct` will be NULL for countries/years not yet ingested from Comtrade.


