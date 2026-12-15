begin;

-- Ciclo com a revisão: paradas da esteira, decisões do editor e pedidos de alteração da revisão
-- do Squad, por projeto. Só contagens (nenhum texto de nota sai do computador do editor).
-- Coluna opcional: versões antigas do app continuam enviando sem ela.
alter table public.relatorios_ripagem
    add column if not exists qualidade jsonb not null default '{}'::jsonb check (ripagem_privado.numeros_validos(
        qualidade, array[
            'paradas', 'decisoes', 'retornos', 'alteracoes',
            'produto_antigo', 'kit_oferta', 'audio', 'imagem', 'legenda', 'modo_uso', 'speaker', 'outro'
        ], 100000
    ));

grant insert (qualidade) on public.relatorios_ripagem to authenticated;
grant update (qualidade) on public.relatorios_ripagem to authenticated;

commit;
