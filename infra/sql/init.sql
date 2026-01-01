-- Base schemas (Bronze/Silver/Gold-ish)
create schema if not exists raw authorization warehouse;
create schema if not exists staging authorization warehouse;
create schema if not exists marts authorization warehouse;

-- Ensure the app role can work end-to-end
grant usage, create on schema raw to warehouse;
grant usage, create on schema staging to warehouse;
grant usage, create on schema marts to warehouse;

alter default privileges in schema raw grant select, insert, update, delete on tables to warehouse;
alter default privileges in schema raw grant usage, select, update on sequences to warehouse;
alter default privileges in schema staging grant select, insert, update, delete on tables to warehouse;
alter default privileges in schema staging grant usage, select, update on sequences to warehouse;
alter default privileges in schema marts grant select, insert, update, delete on tables to warehouse;
alter default privileges in schema marts grant usage, select, update on sequences to warehouse;

-- Landing tables (raw payload metadata)
create table if not exists raw.api_payloads (
  payload_id        bigserial primary key,
  source            text not null,              -- e.g. 'worldbank', 'comtrade'
  endpoint          text not null,              -- e.g. '/country', '/indicator/NY.GDP...'
  request_params    jsonb not null,
  request_hash      text not null,
  http_status       int,
  retrieved_at      timestamptz not null default now(),
  body              jsonb,                      -- store parsed JSON if available
  body_text         text,                       -- fallback for non-JSON or debugging
  error             text,
  unique (source, request_hash, retrieved_at)
);

grant select, insert, update, delete on all tables in schema raw to warehouse;
grant usage, select, update on all sequences in schema raw to warehouse;

-- World Bank: countries (slow-changing, refreshed monthly)
create table if not exists raw.worldbank_countries (
  iso2_code     text primary key,
  iso3_code     text,
  name          text,
  region        text,
  income_level  text,
  lending_type  text,
  capital_city  text,
  longitude     text,
  latitude      text,
  retrieved_at  timestamptz not null default now()
);

-- World Bank: indicator catalog (metadata + attribution)
create table if not exists raw.worldbank_indicators (
  indicator_code  text primary key,
  name            text,
  source_note     text,
  source_org      text,
  topic           text,
  unit            text,
  attribution     text,
  license         text,
  retrieved_at    timestamptz not null default now()
);

-- World Bank: fact at country x indicator x year grain
create table if not exists raw.worldbank_indicator_values (
  iso3_code     text not null,
  indicator_code text not null,
  year          int not null,
  value         numeric,
  retrieved_at  timestamptz not null default now(),
  source_run_id text,
  primary key (iso3_code, indicator_code, year)
);

-- UN Comtrade: fact at reporter x partner x year x flow x commodity grain
create table if not exists raw.comtrade_trade (
  reporter_iso3  text not null,
  partner_iso3   text not null,
  year           int not null,
  flow           text not null,                 -- 'imports'/'exports'
  commodity_code text not null,                 -- e.g. 'TOTAL' or HS2
  trade_value    numeric,
  qty            numeric,
  netweight      numeric,
  retrieved_at   timestamptz not null default now(),
  source_run_id  text,
  primary key (reporter_iso3, partner_iso3, year, flow, commodity_code)
);


