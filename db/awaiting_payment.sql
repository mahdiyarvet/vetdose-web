-- People who sign up themselves have an account but no access until they buy it (vet, 2026-12-24).
-- The payment gateway opens an account with:
--   update private.users set awaiting_payment = false, access_until = <end> where username = '09...';
-- Accounts made by the admin are not affected (default false).
-- Applied to the Supabase project on 2026-12-24, after signup_and_profiles.sql.

alter table private.users add column awaiting_payment boolean not null default false;

-- as before, but a new account waits for payment instead of getting a free month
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
  if u.access_until is not null and u.access_until <= now() then
    return json_build_object('error', 'access_ended');
  end if;
  return json_build_object('token', private.vd_new_session(u.id, p_agent));
end;
$$;

-- as before, plus awaiting_payment
create or replace function public.vd_check(p_token text)
returns json language plpgsql security definer set search_path to '' as $$
declare
  r record;
begin
  select u.id, u.username, u.display_name, u.is_admin, u.awaiting_payment, s.token_hash into r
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
    'awaiting_payment', r.awaiting_payment,
    'needs_profile', r.username ~ '^09[0-9]{9}$'
                     and not exists (select 1 from private.profiles p where p.user_id = r.id));
end;
$$;

-- as before, plus awaiting_payment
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
             'access_until', u.access_until, 'awaiting_payment', u.awaiting_payment, 'email', u.email,
             'profile', (select json_build_object('job', p.job, 'education', p.education, 'age', p.age)
                           from private.profiles p where p.user_id = u.id))
           order by u.created_at desc)
      from private.users u), '[]'::json);
end;
$$;
