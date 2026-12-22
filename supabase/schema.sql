-- Run once in the Supabase SQL editor. Private: only the secret key can read or write.

create table if not exists public.ledger_events (seq bigint primary key, kind text not null, id text not null, data text not null, hash text not null);
alter table public.ledger_events enable row level security;
revoke all on public.ledger_events from anon, authenticated;
grant select, insert, update, delete on public.ledger_events to service_role;

create table if not exists public.daily_values (date date, contender text, value numeric not null, primary key (date, contender));
alter table public.daily_values enable row level security;
revoke all on public.daily_values from anon, authenticated;
grant select, insert, update, delete on public.daily_values to service_role;

create table if not exists public.standings (as_of date, contender text, value numeric not null, after_tax numeric not null, worst_fall numeric not null, primary key (as_of, contender));
alter table public.standings enable row level security;
revoke all on public.standings from anon, authenticated;
grant select, insert, update, delete on public.standings to service_role;

create table if not exists public.holdings (as_of date, stock text, weight numeric not null, primary key (as_of, stock));
alter table public.holdings enable row level security;
revoke all on public.holdings from anon, authenticated;
grant select, insert, update, delete on public.holdings to service_role;

create table if not exists public.trades (date date, portfolio text, n int, stock text not null, side text not null, shares numeric not null, price numeric not null, fee numeric not null, reason text, primary key (date, portfolio, n));
alter table public.trades enable row level security;
revoke all on public.trades from anon, authenticated;
grant select, insert, update, delete on public.trades to service_role;

create table if not exists public.ai_reasons (date date, run text, n int, side text not null, stock text not null, reason text, primary key (date, run, n));
alter table public.ai_reasons enable row level security;
revoke all on public.ai_reasons from anon, authenticated;
grant select, insert, update, delete on public.ai_reasons to service_role;
