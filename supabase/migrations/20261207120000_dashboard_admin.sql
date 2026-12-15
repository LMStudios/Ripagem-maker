begin;

-- Resumo para o dashboard do administrador. Todas as colunas novas são opcionais:
-- o aplicativo envia o que souber, inclusive para projetos ainda em andamento.
alter table public.relatorios_ripagem
    add column if not exists produto_original text check (
        produto_original = pg_catalog.btrim(produto_original)
        and pg_catalog.char_length(produto_original) between 1 and 120
        and produto_original !~ '[[:cntrl:]]'
    ),
    add column if not exists produto_novo text check (
        produto_novo = pg_catalog.btrim(produto_novo)
        and pg_catalog.char_length(produto_novo) between 1 and 120
        and produto_novo !~ '[[:cntrl:]]'
    ),
    add column if not exists forma_origem text check (forma_origem ~ '^[a-z_]{1,30}$'),
    add column if not exists forma_destino text check (forma_destino ~ '^[a-z_]{1,30}$'),
    add column if not exists etapa text check (etapa in (
        'transcricao', 'falas', 'takes', 'entrega', 'entregue'
    )),
    add column if not exists iniciado_em timestamptz,
    add column if not exists entregue_em timestamptz,
    add column if not exists duracao_video_ms bigint check (duracao_video_ms between 0 and 2592000000),
    add column if not exists recursos jsonb not null default '{}'::jsonb check (ripagem_privado.numeros_validos(
        recursos, array['automatico', 'clonagem', 'gemini_forma', 'gemini_uso', 'troca_forma'], 1
    ));

-- Relatórios de projetos em andamento chegam sem tempo_ripagem_ms. O tempo do primeiro
-- XML só passa a ser preservado depois de gravado. Início e entrega nunca são reescritos.
create or replace function ripagem_privado.preservar_relatorio()
returns trigger language plpgsql set search_path = ''
as $$
begin
    if new.usuario is distinct from old.usuario or new.projeto_id is distinct from old.projeto_id then
        raise exception 'O projeto e seu autor são imutáveis.' using errcode = '23514';
    end if;
    if new.revisao <= old.revisao then
        return old;
    end if;
    if old.tempo_ripagem_ms is not null then
        new.tempo_ripagem_ms := old.tempo_ripagem_ms;
        new.medicao_completa := old.medicao_completa;
    end if;
    new.iniciado_em := coalesce(old.iniciado_em, new.iniciado_em);
    new.entregue_em := coalesce(old.entregue_em, new.entregue_em);
    new.atualizado_em := pg_catalog.clock_timestamp();
    return new;
end;
$$;

revoke all on function ripagem_privado.preservar_relatorio()
    from public, anon, authenticated, service_role;

grant insert (
    produto_original, produto_novo, forma_origem, forma_destino, etapa,
    iniciado_em, entregue_em, duracao_video_ms, recursos
) on public.relatorios_ripagem to authenticated;
grant update (
    produto_original, produto_novo, forma_origem, forma_destino, etapa,
    iniciado_em, entregue_em, duracao_video_ms, recursos
) on public.relatorios_ripagem to authenticated;

commit;
