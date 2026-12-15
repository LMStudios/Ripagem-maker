begin;
create extension if not exists pgtap with schema extensions;
set local search_path to public, extensions;
select plan(30);

select ok(
    (select relrowsecurity from pg_class where oid = 'public.relatorios_ripagem'::regclass),
    'Relatórios protegidos por RLS'
);
select ok(not has_table_privilege('anon', 'public.relatorios_ripagem', 'SELECT'), 'Sem leitura anônima');
select ok(not has_column_privilege('authenticated', 'public.relatorios_ripagem', 'usuario', 'INSERT'), 'A autoria vem de Auth');
select ok(not has_column_privilege('authenticated', 'public.relatorios_ripagem', 'usuario', 'UPDATE'), 'Autoria imutável');
select ok(not has_column_privilege('anon', 'public.relatorios_ripagem', 'recursos', 'INSERT'), 'Anônimos não enviam recursos');
select ok(
    has_column_privilege('authenticated', 'public.relatorios_ripagem', 'etapa', 'INSERT')
    and has_column_privilege('authenticated', 'public.relatorios_ripagem', 'entregue_em', 'UPDATE')
    and has_column_privilege('authenticated', 'public.relatorios_ripagem', 'recursos', 'UPDATE'),
    'Editor envia as colunas do dashboard'
);
select ok(not has_column_privilege('authenticated', 'public.relatorios_ripagem', 'atualizado_em', 'UPDATE'), 'Horário de atualização vem do servidor');

insert into auth.users (id, email) values
    ('0bb5d04f-4afb-4fba-90cb-22d1389d5f00', 'admin-relatorio@exemplo.com'),
    ('0bb5d04f-4afb-4fba-90cb-22d1389d5f01', 'editor-relatorio-1@exemplo.com'),
    ('0bb5d04f-4afb-4fba-90cb-22d1389d5f02', 'editor-relatorio-2@exemplo.com'),
    ('0bb5d04f-4afb-4fba-90cb-22d1389d5f03', 'editor-inativo@exemplo.com');
insert into public.perfis (id, nome, codigo, funcao, ativo) values
    ('0bb5d04f-4afb-4fba-90cb-22d1389d5f00', 'Admin teste', 'QE00', 'administrador', true),
    ('0bb5d04f-4afb-4fba-90cb-22d1389d5f01', 'Editor um', 'QE01', 'editor', true),
    ('0bb5d04f-4afb-4fba-90cb-22d1389d5f02', 'Editor dois', 'QE02', 'editor', true),
    ('0bb5d04f-4afb-4fba-90cb-22d1389d5f03', 'Editor inativo', 'QE03', 'editor', false);

set local role authenticated;
set local request.jwt.claim.sub to '0bb5d04f-4afb-4fba-90cb-22d1389d5f01';
insert into relatorios_ripagem (projeto_id, tempo_ripagem_ms, medicao_completa, revisao, visuais, etapas_ms)
values ('5e532121-8668-49dd-b40d-d668ed1154f1', 56000, true, 1, '{"aprovadas":2}', '{"voz":15000}');
select results_eq(
    $$ select usuario::text from relatorios_ripagem $$,
    $$ values ('0bb5d04f-4afb-4fba-90cb-22d1389d5f01'::text) $$,
    'Servidor vincula o autor à sessão autenticada'
);
insert into relatorios_ripagem (projeto_id, tempo_ripagem_ms, medicao_completa, revisao, falhas)
values ('5e532121-8668-49dd-b40d-d668ed1154f1', 60000, false, 2, 3)
on conflict (projeto_id) do update
set tempo_ripagem_ms = excluded.tempo_ripagem_ms,
    medicao_completa = excluded.medicao_completa,
    revisao = excluded.revisao,
    falhas = excluded.falhas;
select results_eq(
    $$ select tempo_ripagem_ms, medicao_completa, falhas from relatorios_ripagem $$,
    $$ values (56000::bigint, true, 3) $$,
    'Métricas novas preservam o tempo do primeiro XML'
);
update relatorios_ripagem set revisao = 1, falhas = 9;
select results_eq(
    $$ select revisao, falhas from relatorios_ripagem $$, $$ values (2::bigint, 3) $$,
    'Uma retransmissão antiga preserva a revisão atual'
);
select throws_ok(
    $$ update relatorios_ripagem set revisao = 3, etapas_ms = '{"voz":"/Users/teste"}' $$,
    '23514', null, 'Métrica de etapa aceita só números'
);
select throws_ok(
    $$ update relatorios_ripagem set revisao = 3, visuais = '{"caminho":10}' $$,
    '23514', null, 'Métrica visual rejeita chaves fora do contrato'
);

insert into relatorios_ripagem (
    projeto_id, revisao, etapa, iniciado_em, produto_original, produto_novo,
    forma_origem, forma_destino, duracao_video_ms, recursos
) values (
    '5e532121-8668-49dd-b40d-d668ed1154f3', 1, 'falas', '2026-12-01 10:00:00+00',
    'Creme Aurora', 'Sérum Brisa', 'patch', 'capsule', 95000, '{"troca_forma":1,"gemini_forma":0}'
);
select results_eq(
    $$ select tempo_ripagem_ms, medicao_completa, etapa, recursos from relatorios_ripagem
       where projeto_id = '5e532121-8668-49dd-b40d-d668ed1154f3' $$,
    $$ values (null::bigint, false, 'falas'::text, '{"troca_forma":1,"gemini_forma":0}'::jsonb) $$,
    'Projeto em andamento é enviado sem tempo de ripagem'
);
insert into relatorios_ripagem (
    projeto_id, revisao, tempo_ripagem_ms, medicao_completa, etapa, iniciado_em, entregue_em
) values (
    '5e532121-8668-49dd-b40d-d668ed1154f3', 2, 90000, true, 'entregue',
    '2026-12-05 10:00:00+00', '2026-12-02 15:00:00+00'
)
on conflict (projeto_id) do update
set revisao = excluded.revisao,
    tempo_ripagem_ms = excluded.tempo_ripagem_ms,
    medicao_completa = excluded.medicao_completa,
    etapa = excluded.etapa,
    iniciado_em = excluded.iniciado_em,
    entregue_em = excluded.entregue_em;
select results_eq(
    $$ select tempo_ripagem_ms, medicao_completa, etapa, iniciado_em, entregue_em from relatorios_ripagem
       where projeto_id = '5e532121-8668-49dd-b40d-d668ed1154f3' $$,
    $$ values (90000::bigint, true, 'entregue'::text,
               '2026-12-01 10:00:00+00'::timestamptz, '2026-12-02 15:00:00+00'::timestamptz) $$,
    'A entrega grava o tempo de um relatório criado em andamento e mantém o início'
);
update relatorios_ripagem
set revisao = 3, tempo_ripagem_ms = 120000, medicao_completa = false,
    iniciado_em = null, entregue_em = '2026-12-03 09:00:00+00', duracao_video_ms = 96000
where projeto_id = '5e532121-8668-49dd-b40d-d668ed1154f3';
select results_eq(
    $$ select tempo_ripagem_ms, medicao_completa, iniciado_em, entregue_em, duracao_video_ms, revisao
       from relatorios_ripagem where projeto_id = '5e532121-8668-49dd-b40d-d668ed1154f3' $$,
    $$ values (90000::bigint, true, '2026-12-01 10:00:00+00'::timestamptz,
               '2026-12-02 15:00:00+00'::timestamptz, 96000::bigint, 3::bigint) $$,
    'Revisões seguintes preservam tempo, início e primeira entrega'
);
select throws_ok(
    $$ update relatorios_ripagem set revisao = 4, recursos = '{"audios_lote":1}' $$,
    '23514', null, 'Recursos rejeitam chaves fora do contrato'
);
select throws_ok(
    $$ update relatorios_ripagem set revisao = 4, recursos = '{"clonagem":2}' $$,
    '23514', null, 'Recursos aceitam só 0 ou 1'
);
select throws_ok(
    $$ update relatorios_ripagem set revisao = 4, recursos = '{"clonagem":"1"}' $$,
    '23514', null, 'Recursos rejeitam texto'
);
select throws_ok(
    $$ update relatorios_ripagem set revisao = 4, recursos = '[]' $$,
    '23514', null, 'Recursos precisam ser um objeto'
);
select throws_ok(
    $$ update relatorios_ripagem set revisao = 4, etapa = 'voz' $$,
    '23514', null, 'Etapa fora do contrato é rejeitada'
);
select throws_ok(
    $$ update relatorios_ripagem set revisao = 4, produto_novo = ' Sérum' $$,
    '23514', null, 'Produto precisa vir sem espaços nas bordas'
);
select throws_ok(
    $$ update relatorios_ripagem set revisao = 4, produto_original = E'Creme\nAurora' $$,
    '23514', null, 'Produto rejeita caracteres de controle'
);
select throws_ok(
    $$ update relatorios_ripagem set revisao = 4, produto_original = repeat('a', 121) $$,
    '23514', null, 'Produto limitado a 120 caracteres'
);
select throws_ok(
    $$ update relatorios_ripagem set revisao = 4, forma_destino = 'Capsule' $$,
    '23514', null, 'Forma aceita só chaves minúsculas'
);
select throws_ok(
    $$ update relatorios_ripagem set revisao = 4, duracao_video_ms = -1 $$,
    '23514', null, 'Duração do vídeo não pode ser negativa'
);

set local request.jwt.claim.sub to '0bb5d04f-4afb-4fba-90cb-22d1389d5f02';
select is((select count(*) from relatorios_ripagem), 0::bigint, 'Editor só lê relatórios próprios');
select throws_ok(
    $$ insert into relatorios_ripagem (projeto_id, revisao) values
       ('5e532121-8668-49dd-b40d-d668ed1154f1', 9)
       on conflict (projeto_id) do update set revisao = excluded.revisao $$,
    '42501', null, 'Editor não toma posse de relatório de outro usuário'
);
set local request.jwt.claim.sub to '0bb5d04f-4afb-4fba-90cb-22d1389d5f03';
select throws_ok(
    $$ insert into relatorios_ripagem (projeto_id) values ('5e532121-8668-49dd-b40d-d668ed1154f2') $$,
    '42501', null, 'Conta inativa não sincroniza'
);
set local request.jwt.claim.sub to '0bb5d04f-4afb-4fba-90cb-22d1389d5f00';
select is((select count(*) from relatorios_ripagem), 2::bigint, 'Admin ativo lê relatórios da equipe');
select results_eq(
    $$ select produto_original, produto_novo, forma_origem, forma_destino, etapa, recursos
       from relatorios_ripagem where projeto_id = '5e532121-8668-49dd-b40d-d668ed1154f3' $$,
    $$ values ('Creme Aurora'::text, 'Sérum Brisa'::text, 'patch'::text, 'capsule'::text,
               'entregue'::text, '{"troca_forma":1,"gemini_forma":0}'::jsonb) $$,
    'Admin lê as colunas do dashboard'
);

reset role;
select * from finish();
rollback;
