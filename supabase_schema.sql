-- Base 1 (Supabase Postgres). Ejecutar en Supabase > SQL Editor.

create table if not exists public.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  nombre text,
  rol text not null default 'usuario' check (rol in ('usuario', 'admin')),
  tienda_id integer,
  creado_en timestamptz not null default now()
);

create table if not exists public.subscriptions (
  id bigint generated always as identity primary key,
  user_id uuid not null unique references public.profiles(id) on delete cascade,
  plan text not null default 'free' check (plan in ('free', 'premium')),
  estado text not null default 'active',
  stripe_customer_id text,
  stripe_subscription_id text,
  vigente_hasta timestamptz
);

-- Seguridad: RLS activado y sin políticas públicas. Solo el backend (service role) accede.
alter table public.profiles enable row level security;
alter table public.subscriptions enable row level security;

-- Al registrarse un usuario: crea su perfil (tienda 1, 2 o 3) y su suscripción gratuita.
create or replace function public.handle_new_user()
returns trigger language plpgsql security definer set search_path = public as $$
begin
  insert into public.profiles (id, nombre, rol, tienda_id)
  values (new.id, split_part(new.email, '@', 1), 'usuario', (abs(hashtext(new.id::text)) % 3) + 1);
  insert into public.subscriptions (user_id, plan, estado) values (new.id, 'free', 'active');
  return new;
end; $$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created after insert on auth.users
  for each row execute function public.handle_new_user();

-- Para crear un administrador (reemplaza el correo):
-- update public.profiles set rol = 'admin', tienda_id = null
--   where id = (select id from auth.users where email = 'admin@ejemplo.com');
