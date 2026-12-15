begin;

create function public.registrar_telemetria(lote jsonb)
returns void
language sql
security invoker
set search_path = ''
as $$
    insert into public.telemetria_eventos (id, quando, sessao, tipo, etapa, projeto_id, dados, versao_app, sistema)
    select e.id, e.quando, e.sessao, e.tipo, e.etapa, e.projeto_id, e.dados, e.versao_app, e.sistema
    from pg_catalog.jsonb_to_recordset(lote) as e (
        id uuid, quando timestamptz, sessao uuid, tipo text, etapa text,
        projeto_id uuid, dados jsonb, versao_app text, sistema text
    )
    where pg_catalog.jsonb_array_length(lote) between 1 and 400
    on conflict do nothing;
$$;

revoke all on function public.registrar_telemetria(jsonb) from public, anon, authenticated;
grant execute on function public.registrar_telemetria(jsonb) to authenticated;
notify pgrst, 'reload schema';

commit;
