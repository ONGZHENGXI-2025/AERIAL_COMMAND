-- Missions table schema
create table if not exists public.missions (
    id uuid primary key default gen_random_uuid(),
    source_filename text,
    clustered_image_url text,
    waypoint_file_url text,
    waypoint_content text,
    telemetry jsonb,
    cluster_summary jsonb,
    created_at timestamptz not null default now()
);

-- Realtime support
alter publication supabase_realtime add table public.missions;

-- Enable RLS and create policy (allow all for testing, adjust in production)
alter table public.missions enable row level security;
do $$
begin
    if not exists (
        select 1 from pg_policies
        where schemaname = 'public'
          and tablename = 'missions'
          and policyname = 'missions_all_authenticated'
    ) then
        create policy missions_all_authenticated
            on public.missions
            for all
            using (true)
            with check (true);
    end if;
end $$;

-- Storage buckets
insert into storage.buckets (id, name, public) values ('clustered-images', 'clustered-images', true) on conflict (id) do nothing;
insert into storage.buckets (id, name, public) values ('waypoint-files', 'waypoint-files', true) on conflict (id) do nothing;

-- Storage policies
create policy "Public Access" on storage.objects for select using ( bucket_id in ('clustered-images', 'waypoint-files') );
create policy "Allow all uploads" on storage.objects for insert with check ( bucket_id in ('clustered-images', 'waypoint-files') );
create policy "Allow all updates" on storage.objects for update using ( bucket_id in ('clustered-images', 'waypoint-files') );
create policy "Allow all deletes" on storage.objects for delete using ( bucket_id in ('clustered-images', 'waypoint-files') );
