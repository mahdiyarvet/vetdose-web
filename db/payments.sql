-- Subscriptions bought through ZarinPal (Supabase project vetdose-pro). After awaiting_payment.sql.
-- The server alone may start and finish payments (p_key, as for sign-up).

create table private.payments (
  id          bigint generated always as identity primary key,
  user_id     bigint references private.users(id) on delete set null,
  phone       text not null,                 -- stays when the account is deleted: it is a record of money
  plan        text not null,
  months      int not null check (months between 1 and 36),
  amount_rial bigint not null check (amount_rial > 0),
  authority   text unique,                   -- ZarinPal's number for this payment
  status      text not null default 'open' check (status in ('open', 'canceled', 'paid')),
  ref_id      text,
  card        text,                          -- masked by ZarinPal: 502229******5995
  access_until timestamptz,                  -- the end date this payment gave
  created_at  timestamptz not null default now(),
  paid_at     timestamptz
);
create index payments_user on private.payments (user_id, created_at);
alter table private.payments enable row level security;

-- Someone who signed up with their number keeps their account when the subscription ends: they can
-- sign in and renew. Accounts made by the admin still close on their end date.
create function private.vd_renewable(u private.users)
returns boolean language sql immutable set search_path to '' as $$
  select u.username ~ '^09[0-9]{9}$' and not u.is_admin;
$$;

create or replace function private.vd_session_user(p_token text)
returns private.users language plpgsql set search_path to '' as $$
declare
  u private.users;
begin
  select usr.* into u
    from private.sessions s join private.users usr on usr.id = s.user_id
   where s.token_hash = encode(extensions.digest(coalesce(p_token, ''), 'sha256'), 'hex')
     and s.expires_at > now() and usr.is_active
     and (usr.access_until is null or usr.access_until > now() or private.vd_renewable(usr));
  if not found then
    raise exception 'no_session';
  end if;
  return u;
end;
$$;

create or replace function public.vd_login(p_username text, p_password text, p_agent text default null)
returns text language plpgsql security definer set search_path to '' as $$
declare
  u private.users;
  tok text;
begin
  select * into u from private.users where username = lower(trim(p_username));
  if not found or not u.is_active then
    return null;
  end if;
  if u.locked_until is not null and u.locked_until > now() then
    return null;
  end if;
  if u.password_hash <> extensions.crypt(p_password, u.password_hash) then
    update private.users
       set failed_count = failed_count + 1,
           locked_until = case when failed_count + 1 >= 5 then now() + interval '15 minutes' else locked_until end
     where id = u.id;
    return null;
  end if;
  if u.access_until is not null and u.access_until <= now() and not private.vd_renewable(u) then
    update private.users set failed_count = 0, locked_until = null where id = u.id;
    return 'expired';
  end if;
  update private.users set failed_count = 0, locked_until = null, last_login = now() where id = u.id;
  tok := encode(extensions.gen_random_bytes(32), 'hex');
  insert into private.sessions(token_hash, user_id, agent)
  values (encode(extensions.digest(tok, 'sha256'), 'hex'), u.id, left(p_agent, 300));
  return tok;
end;
$$;

-- as before; an ended subscription counts as awaiting payment, with access_ended to say why
create or replace function public.vd_check(p_token text)
returns json language plpgsql security definer set search_path to '' as $$
declare
  u private.users;
  h text := encode(extensions.digest(coalesce(p_token, ''), 'sha256'), 'hex');
  ended boolean;
begin
  begin
    u := private.vd_session_user(p_token);
  exception when raise_exception then
    return null;
  end;
  update private.sessions set last_seen = now()
   where token_hash = h and last_seen < now() - interval '1 hour';
  ended := u.access_until is not null and u.access_until <= now();
  return json_build_object('username', u.username, 'display_name', u.display_name, 'is_admin', u.is_admin,
    'awaiting_payment', u.awaiting_payment or ended, 'access_ended', ended,
    'needs_profile', u.username ~ '^09[0-9]{9}$'
                     and not exists (select 1 from private.profiles p where p.user_id = u.id));
end;
$$;

-- as before; a new password also signs in someone whose subscription has ended
create or replace function public.vd_signup_finish(p_key text, p_ticket text, p_code text, p_agent text default null)
returns json language plpgsql security definer set search_path to '' as $$
declare
  s private.signups;
  u private.users;
begin
  perform private.vd_need_server(p_key);
  select * into s from private.signups
   where ticket_hash = encode(extensions.digest(coalesce(p_ticket, ''), 'sha256'), 'hex')
     for update;
  if not found or s.expires_at <= now() then return json_build_object('error', 'expired'); end if;
  if s.attempts >= 5 then return json_build_object('error', 'too_many_tries'); end if;
  if s.code_hash <> encode(extensions.digest(p_ticket || coalesce(p_code, ''), 'sha256'), 'hex') then
    update private.signups set attempts = attempts + 1 where ticket_hash = s.ticket_hash;
    return json_build_object('error', 'wrong_code');
  end if;
  if s.purpose = 'signup' then
    insert into private.users(username, password_hash, email, awaiting_payment)
    values (s.phone, s.password_hash, s.email, true)
    on conflict (username) do nothing
    returning * into u;
    if u.id is null then return json_build_object('error', 'exists'); end if;
  else
    update private.users set password_hash = s.password_hash, failed_count = 0, locked_until = null
     where username = s.phone and is_active
    returning * into u;
    if u.id is null then return json_build_object('error', 'expired'); end if;
    delete from private.sessions where user_id = u.id;
  end if;
  delete from private.signups where phone = s.phone;
  if u.access_until is not null and u.access_until <= now() and not private.vd_renewable(u) then
    return json_build_object('error', 'access_ended');
  end if;
  return json_build_object('token', private.vd_new_session(u.id, p_agent));
end;
$$;

-- a payment is about to start; returns its number
create function public.vd_payment_start(p_key text, p_token text, p_plan text, p_months int, p_amount bigint)
returns bigint language plpgsql security definer set search_path to '' as $$
declare
  u private.users;
  new_id bigint;
begin
  perform private.vd_need_server(p_key);
  u := private.vd_session_user(p_token);
  if not private.vd_renewable(u) or (u.access_until is null and not u.awaiting_payment) then
    raise exception 'not_allowed';      -- an account with no end date has nothing to buy
  end if;
  if (select count(*) from private.payments
       where user_id = u.id and created_at > now() - interval '1 hour') >= 10 then
    raise exception 'too_many';
  end if;
  insert into private.payments(user_id, phone, plan, months, amount_rial)
  values (u.id, u.username, p_plan, p_months, p_amount) returning id into new_id;
  return new_id;
end;
$$;

create function public.vd_payment_opened(p_key text, p_id bigint, p_authority text)
returns void language plpgsql security definer set search_path to '' as $$
begin
  perform private.vd_need_server(p_key);
  update private.payments set authority = p_authority where id = p_id and authority is null;
  if not found then raise exception 'no_payment'; end if;
end;
$$;

create function private.vd_payment_json(p private.payments)
returns json language sql stable set search_path to '' as $$
  select json_build_object('authority', p.authority, 'username', p.phone, 'plan', p.plan, 'months', p.months,
    'amount_rial', p.amount_rial, 'status', p.status, 'ref_id', p.ref_id, 'access_until', p.access_until);
$$;

create function public.vd_payment_get(p_key text, p_authority text)
returns json language plpgsql security definer set search_path to '' as $$
declare
  p private.payments;
begin
  perform private.vd_need_server(p_key);
  select * into p from private.payments where authority = p_authority;
  if not found then return null; end if;
  return private.vd_payment_json(p);
end;
$$;

-- this user's payments that were started and whose end we never heard
create function public.vd_payment_unsettled(p_key text, p_token text)
returns json language plpgsql security definer set search_path to '' as $$
declare
  u private.users;
begin
  perform private.vd_need_server(p_key);
  u := private.vd_session_user(p_token);
  return coalesce((select json_agg(private.vd_payment_json(p)) from private.payments p where p.id in
    (select o.id from private.payments o where o.user_id = u.id and o.status = 'open' and o.authority is not null
        and o.created_at > now() - interval '3 days' order by o.created_at desc limit 3)), '[]'::json);
end;
$$;

create function public.vd_payment_cancel(p_key text, p_authority text)
returns void language plpgsql security definer set search_path to '' as $$
begin
  perform private.vd_need_server(p_key);
  update private.payments set status = 'canceled' where authority = p_authority and status = 'open';
end;
$$;

-- ZarinPal confirmed the money: give the months, once, however often this is called
create function public.vd_payment_finish(p_key text, p_authority text, p_ref text, p_card text default null)
returns json language plpgsql security definer set search_path to '' as $$
declare
  p private.payments;
  ends timestamptz;
begin
  perform private.vd_need_server(p_key);
  select * into p from private.payments where authority = p_authority for update;
  if not found then raise exception 'no_payment'; end if;
  if p.status <> 'paid' then
    update private.users
       set access_until = greatest(now(), coalesce(access_until, now())) + make_interval(months => p.months),
           awaiting_payment = false
     where id = p.user_id
    returning access_until into ends;
    update private.payments
       set status = 'paid', paid_at = now(), ref_id = left(p_ref, 40), card = left(p_card, 30), access_until = ends
     where id = p.id
    returning * into p;
  end if;
  return private.vd_payment_json(p);
end;
$$;

create function public.vd_admin_payments(p_token text)
returns json language plpgsql security definer set search_path to '' as $$
begin
  perform private.vd_admin(p_token);
  return coalesce((select json_agg(json_build_object(
             'username', p.phone, 'display_name', u.display_name, 'plan', p.plan, 'months', p.months,
             'amount_rial', p.amount_rial, 'ref_id', p.ref_id, 'card', p.card, 'paid_at', p.paid_at)
           order by p.paid_at desc)
      from private.payments p left join private.users u on u.id = p.user_id
     where p.status = 'paid'), '[]'::json);
end;
$$;

do $$
declare
  f regprocedure;
begin
  for f in select p.oid::regprocedure from pg_proc p join pg_namespace n on n.oid = p.pronamespace
            where n.nspname = 'public' and (p.proname like 'vd\_payment\_%' or p.proname = 'vd_admin_payments') loop
    execute format('revoke all on function %s from public, authenticated', f);
    execute format('grant execute on function %s to anon, service_role', f);
  end loop;
end;
$$;
