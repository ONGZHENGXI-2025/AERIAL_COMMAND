-- Chat Messages table schema
create table if not exists public.team_messages (
    id uuid primary key default gen_random_uuid(),
    team_id text not null,
    message_text text not null,
    is_ai boolean not null default false,
    created_at timestamptz not null default now()
);

-- Realtime support
alter publication supabase_realtime add table public.team_messages;

-- Enable RLS and create policy (allow all for testing, adjust in production)
alter table public.team_messages enable row level security;
do $$
begin
    if not exists (
        select 1 from pg_policies
        where schemaname = 'public'
          and tablename = 'team_messages'
          and policyname = 'team_messages_all_authenticated'
    ) then
        create policy team_messages_all_authenticated
            on public.team_messages
            for all
            using (true)
            with check (true);
    end if;
end $$;
