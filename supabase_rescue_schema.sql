-- Rescue Coordination schema for Aero Command
-- Run in Supabase SQL Editor on the same project.

create table if not exists public.rescue_teams (
    team_id text primary key,
    team_name text not null,
    latitude double precision not null,
    longitude double precision not null,
    status text not null default 'active',
    current_group text,
    updated_at timestamptz not null default now()
);

create table if not exists public.rescue_groups (
    group_id text primary key,
    latitude double precision not null,
    longitude double precision not null,
    victim_count integer not null default 0,
    status text not null default 'unassigned',
    assigned_team text,
    mission_id uuid,
    updated_at timestamptz not null default now()
);

-- Status quality checks
alter table public.rescue_groups
    drop constraint if exists rescue_groups_status_check;

alter table public.rescue_groups
    add constraint rescue_groups_status_check
    check (status in ('unassigned', 'assigned', 'in_progress', 'completed', 'rescued'));

alter table public.rescue_teams
    drop constraint if exists rescue_teams_status_check;

alter table public.rescue_teams
    add constraint rescue_teams_status_check
    check (status in ('active', 'offline', 'busy'));

-- Optional FK-like relation using text key for flexibility
alter table public.rescue_groups
    drop constraint if exists rescue_groups_assigned_team_fkey;

alter table public.rescue_groups
    add constraint rescue_groups_assigned_team_fkey
    foreign key (assigned_team)
    references public.rescue_teams(team_id)
    on update cascade
    on delete set null;

-- Helpful indexes
create index if not exists idx_rescue_groups_status on public.rescue_groups(status);
create index if not exists idx_rescue_groups_updated_at on public.rescue_groups(updated_at desc);
create index if not exists idx_rescue_teams_updated_at on public.rescue_teams(updated_at desc);

-- Realtime support
alter publication supabase_realtime add table public.rescue_groups;
alter publication supabase_realtime add table public.rescue_teams;

-- If RLS is enabled, allow service-role writes and authenticated reads/writes.
alter table public.rescue_groups enable row level security;
alter table public.rescue_teams enable row level security;

do $$
begin
    if not exists (
        select 1 from pg_policies
        where schemaname = 'public'
          and tablename = 'rescue_groups'
          and policyname = 'rescue_groups_all_authenticated'
    ) then
        create policy rescue_groups_all_authenticated
            on public.rescue_groups
            for all
            to authenticated
            using (true)
            with check (true);
    end if;

    if not exists (
        select 1 from pg_policies
        where schemaname = 'public'
          and tablename = 'rescue_teams'
          and policyname = 'rescue_teams_all_authenticated'
    ) then
        create policy rescue_teams_all_authenticated
            on public.rescue_teams
            for all
            to authenticated
            using (true)
            with check (true);
    end if;
end $$;
