-- Run once in the Supabase SQL editor. Prefixed so it can share a project with other apps.
-- Private: only the secret key can read or write.

create table if not exists public.fourfold_ledger_events (seq bigint primary key, kind text not null, id text not null, data text not null, hash text not null);
alter table public.fourfold_ledger_events enable row level security;
revoke all on public.fourfold_ledger_events from anon, authenticated;
grant select, insert, update, delete on public.fourfold_ledger_events to service_role;

create table if not exists public.fourfold_daily_values (date date, contender text, value numeric not null, primary key (date, contender));
alter table public.fourfold_daily_values enable row level security;
revoke all on public.fourfold_daily_values from anon, authenticated;
grant select, insert, update, delete on public.fourfold_daily_values to service_role;

create table if not exists public.fourfold_standings (as_of date, contender text, value numeric not null, after_tax numeric not null, worst_fall numeric not null, primary key (as_of, contender));
alter table public.fourfold_standings enable row level security;
revoke all on public.fourfold_standings from anon, authenticated;
grant select, insert, update, delete on public.fourfold_standings to service_role;

create table if not exists public.fourfold_holdings (as_of date, stock text, weight numeric not null, primary key (as_of, stock));
alter table public.fourfold_holdings enable row level security;
revoke all on public.fourfold_holdings from anon, authenticated;
grant select, insert, update, delete on public.fourfold_holdings to service_role;

create table if not exists public.fourfold_trades (date date, portfolio text, n int, stock text not null, side text not null, shares numeric not null, price numeric not null, fee numeric not null, reason text, primary key (date, portfolio, n));
alter table public.fourfold_trades enable row level security;
revoke all on public.fourfold_trades from anon, authenticated;
grant select, insert, update, delete on public.fourfold_trades to service_role;

create table if not exists public.fourfold_ai_reasons (date date, run text, n int, side text not null, stock text not null, reason text, primary key (date, run, n));
alter table public.fourfold_ai_reasons enable row level security;
revoke all on public.fourfold_ai_reasons from anon, authenticated;
grant select, insert, update, delete on public.fourfold_ai_reasons to service_role;
