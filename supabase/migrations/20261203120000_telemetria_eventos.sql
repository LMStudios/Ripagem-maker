-- Eventos de uso do Ripagem Maker (cliques, etapas, tarefas, fases e erros) para o relatório de otimização.
-- Cada editor grava somente os próprios eventos. Somente administradores ativos leem os eventos da equipe.
-- Nenhum conteúdo de transcrição, texto digitado, chave ou caminho de arquivo é enviado pelo aplicativo.
begin;

create table public.telemetria_eventos (
    id uuid primary key,
    usuario uuid not null default auth.uid() references public.perfis(id),
    quando timestamptz not null,
    sessao uuid not null,
    tipo text not null check (tipo in (
        'sessao', 'clique', 'etapa', 'tarefa', 'fase', 'erro_js', 'ocioso', 'produto_corrigido', 'navegacao', 'aviso'
    )),
    etapa text check (etapa is null or char_length(etapa) <= 40),
    projeto_id uuid,
    dados jsonb not null default '{}'::jsonb check (
        pg_catalog.jsonb_typeof(dados) = 'object' and pg_catalog.octet_length(dados::text) <= 4000
    ),
    versao_app text check (versao_app is null or versao_app ~ '^[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}$'),
    sistema text check (sistema is null or sistema in ('macOS', 'Windows', 'Linux', 'Outro')),
    recebido_em timestamptz not null default now(),
    check (quando between '2026-01-01'::timestamptz and recebido_em + interval '1 day')
);

create index telemetria_eventos_quando on public.telemetria_eventos (quando desc);
create index telemetria_eventos_usuario on public.telemetria_eventos (usuario, quando desc);
create index telemetria_eventos_projeto on public.telemetria_eventos (projeto_id, quando) where projeto_id is not null;

alter table public.telemetria_eventos enable row level security;
revoke all on public.telemetria_eventos from public, anon, authenticated, service_role;
grant select on public.telemetria_eventos to authenticated;
grant insert (id, quando, sessao, tipo, etapa, projeto_id, dados, versao_app, sistema)
    on public.telemetria_eventos to authenticated;

create policy telemetria_eventos_insercao on public.telemetria_eventos
    for insert to authenticated with check (usuario = (select auth.uid()) and exists (
        select 1 from public.perfis p where p.id = (select auth.uid()) and p.ativo
    ));

create policy telemetria_eventos_leitura on public.telemetria_eventos
    for select to authenticated using (exists (
        select 1 from public.perfis p
        where p.id = (select auth.uid()) and p.ativo and p.funcao = 'administrador'
    ));

commit;
