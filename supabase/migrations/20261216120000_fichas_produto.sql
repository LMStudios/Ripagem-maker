-- Ficha do produto compartilhada pela equipe: forma, modo de uso, preço cheio, dias por frasco,
-- grafias do nome ouvidas na transcrição e nome da pasta de takes. Um editor confirma uma vez e vale para todos.
-- O app junta campo a campo pela hora de cada mudança; sem esta tabela, a ficha fica só no computador.
begin;

create table public.fichas_produto (
    chave text primary key check (chave ~ '^[a-z0-9]([a-z0-9-]{0,78}[a-z0-9])?$'),
    produto text not null check (char_length(produto) between 1 and 200),
    dados jsonb not null default '{}'::jsonb check (
        pg_catalog.jsonb_typeof(dados) = 'object' and pg_catalog.pg_column_size(dados) <= 65536
    ),
    atualizado_por uuid not null default auth.uid() references public.perfis(id),
    criado_em timestamptz not null default now(),
    atualizado_em timestamptz not null default now()
);

create index fichas_produto_atualizacao on public.fichas_produto (atualizado_em desc);

create function ripagem_privado.carimbar_ficha()
returns trigger language plpgsql set search_path = ''
as $$
begin
    if tg_op = 'UPDATE' then
        if new.chave is distinct from old.chave then
            raise exception 'A chave da ficha é imutável.' using errcode = '23514';
        end if;
        new.criado_em := old.criado_em;
    else
        new.criado_em := pg_catalog.clock_timestamp();
    end if;
    new.atualizado_por := auth.uid();
    new.atualizado_em := pg_catalog.clock_timestamp();
    return new;
end;
$$;

revoke all on function ripagem_privado.carimbar_ficha() from public, anon, authenticated, service_role;

create trigger carimbar_ficha before insert or update on public.fichas_produto
    for each row execute function ripagem_privado.carimbar_ficha();

alter table public.fichas_produto enable row level security;
revoke all on public.fichas_produto from public, anon, authenticated, service_role;
grant select on public.fichas_produto to authenticated;
grant insert (chave, produto, dados) on public.fichas_produto to authenticated;
grant update (chave, produto, dados) on public.fichas_produto to authenticated;

-- Qualquer pessoa ativa da equipe lê e atualiza as fichas; ninguém apaga.
create policy fichas_produto_leitura on public.fichas_produto
    for select to authenticated using (exists (
        select 1 from public.perfis p where p.id = (select auth.uid()) and p.ativo
    ));

create policy fichas_produto_insercao on public.fichas_produto
    for insert to authenticated with check (exists (
        select 1 from public.perfis p where p.id = (select auth.uid()) and p.ativo
    ));

create policy fichas_produto_atualizacao on public.fichas_produto
    for update to authenticated
    using (exists (select 1 from public.perfis p where p.id = (select auth.uid()) and p.ativo))
    with check (exists (select 1 from public.perfis p where p.id = (select auth.uid()) and p.ativo));

commit;
