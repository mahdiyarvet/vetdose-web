-- Self sign-up with an SMS code, and a profile per user (Supabase project vetdose-pro).
-- Applied as migration "signup_and_profiles". Only additions: existing accounts are not touched.
--
-- The publishable key is not a secret, so everything that sends or checks an SMS code asks for a
-- second key that only our server has (Render: VD_SERVER_KEY). Make it, once, in the SQL editor:
--     select private.vd_new_server_key();

alter table private.users add column if not exists email text;

create table private.profiles (
  user_id    bigint primary key references private.users(id) on delete cascade,
  full_name  text not null check (length(full_name) between 3 and 80),
  job        text not null check (length(job) between 2 and 80),
  education  text not null check (length(education) between 2 and 40),
  age        smallint not null check (age between 12 and 100),
  updated_at timestamptz not null default now()
);

create table private.server_keys (
  key_hash   text primary key,
  created_at timestamptz not null default now()
);

-- a sign-up (or password reset) waiting for its SMS code
create table private.signups (
  ticket_hash   text primary key,
  phone         text not null,
  purpose       text not null check (purpose in ('signup', 'reset')),
  password_hash text not null,
  email         text,
  code_hash     text not null,
  attempts      int not null default 0,
  expires_at    timestamptz not null,
  created_at    timestamptz not null default now()
);

create table private.sms_log (
  id      bigint generated always as identity primary key,
  phone   text not null,
  ip      text,
  sent_at timestamptz not null default now()
);
create index sms_log_sent_at on private.sms_log (sent_at);
create index sms_log_phone on private.sms_log (phone, sent_at);

alter table private.profiles    enable row level security;
alter table private.server_keys enable row level security;
alter table private.signups     enable row level security;
alter table private.sms_log     enable row level security;

create function private.vd_new_server_key()
returns text language plpgsql set search_path to '' as $$
declare
  k text := encode(extensions.gen_random_bytes(32), 'hex');
begin
  delete from private.server_keys where true;
  insert into private.server_keys(key_hash) values (encode(extensions.digest(k, 'sha256'), 'hex'));
  return k;
end;
$$;

create function private.vd_need_server(p_key text)
returns void language plpgsql set search_path to '' as $$
begin
  if not exists (select 1 from private.server_keys
                  where key_hash = encode(extensions.digest(coalesce(p_key, ''), 'sha256'), 'hex')) then
    raise exception 'not_server';
  end if;
end;
$$;

create function private.vd_session_user(p_token text)
returns private.users language plpgsql set search_path to '' as $$
declare
  u private.users;
begin
  select usr.* into u
    from private.sessions s join private.users usr on usr.id = s.user_id
   where s.token_hash = encode(extensions.digest(coalesce(p_token, ''), 'sha256'), 'hex')
     and s.expires_at > now() and usr.is_active
     and (usr.access_until is null or usr.access_until > now());
  if not found then
    raise exception 'no_session';
  end if;
  return u;
end;
$$;

create function private.vd_new_session(p_user bigint, p_agent text)
returns text language plpgsql set search_path to '' as $$
declare
  tok text := encode(extensions.gen_random_bytes(32), 'hex');
begin
  insert into private.sessions(token_hash, user_id, agent)
  values (encode(extensions.digest(tok, 'sha256'), 'hex'), p_user, left(p_agent, 300));
  update private.users set last_login = now() where id = p_user;
  return tok;
end;
$$;

-- every SMS costs money and can be used to bother a stranger: limit per number, address and day
create function private.vd_sms_allow(p_phone text, p_ip text)
returns void language plpgsql set search_path to '' as $$
begin
  perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtext('vd_sms'));
  delete from private.sms_log where sent_at < now() - interval '2 days';
  delete from private.signups where created_at < now() - interval '1 hour';
  if exists (select 1 from private.sms_log where phone = p_phone and sent_at > now() - interval '90 seconds') then
    raise exception 'too_soon';
  end if;
  if (select count(*) from private.sms_log where phone = p_phone and sent_at > now() - interval '1 day') >= 5 then
    raise exception 'too_many';
  end if;
  if p_ip is not null and
     (select count(*) from private.sms_log where ip = p_ip and sent_at > now() - interval '1 hour') >= 10 then
    raise exception 'too_many';
  end if;
  if (select count(*) from private.sms_log where sent_at > now() - interval '1 day') >= 200 then
    raise exception 'daily_cap';
  end if;
  insert into private.sms_log(phone, ip) values (p_phone, p_ip);
end;
$$;

create function private.vd_code()
returns text language sql set search_path to '' as $$
  select lpad(((get_byte(b, 0) * 65536 + get_byte(b, 1) * 256 + get_byte(b, 2)) % 100000)::text, 5, '0')
    from (select extensions.gen_random_bytes(3) as b) r;
$$;

create function public.vd_signup_start(p_key text, p_purpose text, p_phone text, p_password text,
                                       p_email text default null, p_ip text default null)
returns json language plpgsql security definer set search_path to '' as $$
declare
  u private.users;
  ticket text := encode(extensions.gen_random_bytes(32), 'hex');
  code text := private.vd_code();
begin
  perform private.vd_need_server(p_key);
  if p_purpose not in ('signup', 'reset') then raise exception 'bad_purpose'; end if;
  if coalesce(p_phone, '') !~ '^09[0-9]{9}$' then raise exception 'bad_phone'; end if;
  if length(coalesce(p_password, '')) < 6 or length(p_password) > 200 then raise exception 'short_password'; end if;
  select * into u from private.users where username = p_phone;
  if p_purpose = 'signup' and found then raise exception 'exists'; end if;
  if p_purpose = 'reset' and (u.id is null or not u.is_active) then raise exception 'no_user'; end if;
  perform private.vd_sms_allow(p_phone, p_ip);
  insert into private.signups(ticket_hash, phone, purpose, password_hash, email, code_hash, expires_at)
  values (encode(extensions.digest(ticket, 'sha256'), 'hex'), p_phone, p_purpose,
          extensions.crypt(p_password, extensions.gen_salt('bf', 10)), left(nullif(trim(p_email), ''), 120),
          encode(extensions.digest(ticket || code, 'sha256'), 'hex'), now() + interval '5 minutes');
  return json_build_object('ticket', ticket, 'code', code);
end;
$$;

create function public.vd_signup_resend(p_key text, p_ticket text, p_ip text default null)
returns json language plpgsql security definer set search_path to '' as $$
declare
  s private.signups;
  code text := private.vd_code();
begin
  perform private.vd_need_server(p_key);
  select * into s from private.signups
   where ticket_hash = encode(extensions.digest(coalesce(p_ticket, ''), 'sha256'), 'hex')
     and created_at > now() - interval '30 minutes';
  if not found then raise exception 'expired'; end if;
  perform private.vd_sms_allow(s.phone, p_ip);
  update private.signups
     set code_hash = encode(extensions.digest(p_ticket || code, 'sha256'), 'hex'),
         attempts = 0, expires_at = now() + interval '5 minutes'
   where ticket_hash = s.ticket_hash;
  return json_build_object('phone', s.phone, 'code', code);
end;
$$;

-- returns {"token": ...} or {"error": ...}; a wrong code is returned, not raised, so it is counted
create function public.vd_signup_finish(p_key text, p_ticket text, p_code text, p_agent text default null)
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
    -- one free month; the payment gateway will extend access_until
    insert into private.users(username, password_hash, email, access_until)
    values (s.phone, s.password_hash, s.email, now() + interval '31 days')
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
  if u.access_until is not null and u.access_until <= now() then
    return json_build_object('error', 'access_ended');
  end if;
  return json_build_object('token', private.vd_new_session(u.id, p_agent));
end;
$$;

create function public.vd_profile_get(p_token text)
returns json language plpgsql security definer set search_path to '' as $$
declare
  u private.users := private.vd_session_user(p_token);
begin
  return json_build_object(
    'username', u.username, 'display_name', u.display_name, 'email', u.email,
    'access_until', u.access_until, 'created_at', u.created_at,
    'profile', (select json_build_object('full_name', p.full_name, 'job', p.job,
                                         'education', p.education, 'age', p.age)
                  from private.profiles p where p.user_id = u.id));
end;
$$;

create function public.vd_profile_save(p_token text, p_full_name text, p_job text, p_education text,
                                       p_age int, p_email text default null)
returns void language plpgsql security definer set search_path to '' as $$
declare
  u private.users := private.vd_session_user(p_token);
begin
  -- accounts handed out by the admin may be shared by a group: no personal profile on those
  if u.username !~ '^09[0-9]{9}$' then raise exception 'not_allowed'; end if;
  if length(trim(coalesce(p_full_name, ''))) not between 3 and 80
     or length(trim(coalesce(p_job, ''))) not between 2 and 80
     or length(trim(coalesce(p_education, ''))) not between 2 and 40
     or p_age is null or p_age not between 12 and 100 then
    raise exception 'bad_profile';
  end if;
  insert into private.profiles(user_id, full_name, job, education, age)
  values (u.id, trim(p_full_name), trim(p_job), trim(p_education), p_age)
  on conflict (user_id) do update
    set full_name = excluded.full_name, job = excluded.job, education = excluded.education,
        age = excluded.age, updated_at = now();
  update private.users set display_name = trim(p_full_name), email = left(nullif(trim(p_email), ''), 120)
   where id = u.id;
end;
$$;

-- returns 'ok', 'wrong' or 'short'
create function public.vd_change_password(p_token text, p_old text, p_new text)
returns text language plpgsql security definer set search_path to '' as $$
declare
  u private.users := private.vd_session_user(p_token);
begin
  if u.username !~ '^09[0-9]{9}$' then raise exception 'not_allowed'; end if;
  if length(coalesce(p_new, '')) < 6 or length(p_new) > 200 then return 'short'; end if;
  if u.locked_until is not null and u.locked_until > now() then return 'wrong'; end if;
  if u.password_hash <> extensions.crypt(coalesce(p_old, ''), u.password_hash) then
    update private.users
       set failed_count = failed_count + 1,
           locked_until = case when failed_count + 1 >= 5 then now() + interval '15 minutes' else locked_until end
     where id = u.id;
    return 'wrong';
  end if;
  update private.users
     set password_hash = extensions.crypt(p_new, extensions.gen_salt('bf', 10)), failed_count = 0, locked_until = null
   where id = u.id;
  delete from private.sessions
   where user_id = u.id and token_hash <> encode(extensions.digest(p_token, 'sha256'), 'hex');
  return 'ok';
end;
$$;

-- as before, plus needs_profile for people who signed up themselves and have not filled it in
create or replace function public.vd_check(p_token text)
returns json language plpgsql security definer set search_path to '' as $$
declare
  r record;
begin
  select u.id, u.username, u.display_name, u.is_admin, s.token_hash into r
    from private.sessions s join private.users u on u.id = s.user_id
   where s.token_hash = encode(extensions.digest(p_token, 'sha256'), 'hex')
     and s.expires_at > now() and u.is_active
     and (u.access_until is null or u.access_until > now());
  if not found then
    return null;
  end if;
  update private.sessions set last_seen = now()
   where token_hash = r.token_hash and last_seen < now() - interval '1 hour';
  return json_build_object('username', r.username, 'display_name', r.display_name, 'is_admin', r.is_admin,
    'needs_profile', r.username ~ '^09[0-9]{9}$'
                     and not exists (select 1 from private.profiles p where p.user_id = r.id));
end;
$$;

-- as before, plus e-mail and profile
create or replace function public.vd_admin_list(p_token text)
returns json language plpgsql security definer set search_path to '' as $$
begin
  perform private.vd_admin(p_token);
  return coalesce((
    select json_agg(json_build_object(
             'username', u.username, 'display_name', u.display_name, 'is_active', u.is_active,
             'is_admin', u.is_admin, 'created_at', u.created_at, 'last_login', u.last_login,
             'last_seen', (select max(s.last_seen) from private.sessions s where s.user_id = u.id),
             'sessions', (select count(*) from private.sessions s where s.user_id = u.id and s.expires_at > now()),
             'locked', u.locked_until is not null and u.locked_until > now(),
             'access_until', u.access_until, 'email', u.email,
             'profile', (select json_build_object('job', p.job, 'education', p.education, 'age', p.age)
                           from private.profiles p where p.user_id = u.id))
           order by u.created_at desc)
      from private.users u), '[]'::json);
end;
$$;
