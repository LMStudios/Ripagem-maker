# Etapa concluída: Dashboard do administrador

**Onde fica:** Ripagem Maker → **Equipe** → aba **Dashboard** (só aparece para perfil *administrador*).
Nada foi alterado no Squad de Ripagem: tudo vive dentro do Ripagem Maker, agrupado por editor.

![Dashboard no app](dashboard-admin-app.png)

## O que tem na tela
1. **Filtros:** período (7, 30, 90 dias ou datas personalizadas) e editor. Toda comparação é com o mesmo número de dias antes.
2. **Indicadores:** projetos no período, entregues, em andamento (com quantos estão parados há 3+ dias), tempo médio de ripagem, % de retrabalho e XML com pendências.
3. **Produtos que mais estão vindo:** ranking dos produtos novos (top 6 + "Outros"), mostrando a troca *Antigo → Novo* e a variação contra o período anterior.
4. **Volume por semana:** 12 semanas, separando entregues de em andamento.
5. **Melhores implementações:** para cada recurso (modo automático, clonagem de voz, troca de forma, Gemini na forma e no uso), compara o tempo e o retrabalho de quem usou com quem não usou. Quando há menos de 3 projetos de um lado, aparece "poucos dados" em vez de uma conclusão.
6. **Ripagens mais limpas:** entregas medidas sem retrabalho nem pendências, ordenadas pelo tempo.
7. **Alertas:** projetos parados, editor com falhas seguidas, produto com retrabalho alto e editores em versão antiga do app.
8. **Editores, etapas, feedback e versões**, além do **CSV** da aba Relatórios, que agora traz as novas colunas.

## Como os dados chegam
- O app atualiza o relatório do projeto ao criar o projeto e a cada ação na troca de potes, como aprovar uma fala, gerar um áudio ou salvar o XML. O envio ao Supabase acontece em segundo plano e nunca trava a ação do editor.
- **Projetos antigos:** no primeiro login, cada editor envia automaticamente os projetos que já estão no computador dele.
- **O que sai do computador:** nome do produto antigo e do novo, formas, etapa, datas, duração do vídeo e quais recursos foram usados. **O roteiro, as falas e os caminhos de pasta nunca são enviados.**

## Revisão adversarial: 9 problemas encontrados e corrigidos
1. Um editor podia "assumir" projetos de outro ao enviar os projetos antigos. Agora só envia os projetos dele. Projeto sem autor só é assumido quando ele é o único editor que usa aquele computador.
2. Quando outro editor salvava o XML, o relatório podia mudar de dono. Agora o dono é sempre quem criou o projeto.
3. Projetos antigos (iniciados há mais de 30 dias) deixaram de disparar o alerta de "parado".
4. A paginação do Supabase podia repetir projetos. Agora a ordem é estável e os repetidos são removidos.
5. Projeto antigo ficava sem data de início. Agora usa a data do arquivo mais antigo da pasta.
6. Corrigida uma condição de corrida quando várias ações seguidas atualizavam o mesmo projeto.
7. Ao registrar o autor, a lista de projetos mudava de ordem. Agora a data original do arquivo é preservada.
8. Projeto antigo com XML já entregue aparecia como "em andamento". Agora aparece como entregue.
9. Se o Supabase falhasse, o dashboard ficava "Carregando…" para sempre. Agora mostra o erro e pede para clicar em Atualizar.

## Testes
- **Banco (pgTAP):** 38/38. Cobrem as permissões, a validação das colunas e o fato de que a data de entrega e o tempo não podem ser sobrescritos.
- **Python:** relatórios e autenticação da equipe passando. **Suite completa:** 610 passando. As **20 falhas** que aparecem já existiam antes e não têm relação com o dashboard.
- **Tela (Node):** 14/14, incluindo um nome de produto com `<img onerror>`, que aparece como texto e não executa nada. Os outros testes `.cjs` também passam.
- **Navegador:** 230 projetos fictícios em 3 páginas, sem nenhum erro de JavaScript. O estado de erro também foi conferido.
- **Pente fino:** 0 erros, 0 avisos.

## ⚠️ O que você precisa fazer
Aplicar a migração no Supabase do **Ripagem Maker**:
`supabase/migrations/20261207120000_dashboard_admin.sql`
Enquanto ela não for aplicada, o envio das colunas novas falha. O app tenta de novo depois, sem perder nada.

## Premissas que adotei (me avise se alguma estiver errada)
- **"Projeto"** = o produto novo da ripagem.
- **"Melhores implementações"** = recurso usado × resultado (tempo e retrabalho).
- **Áudios em lote** não entra em "recursos", porque não pertence a nenhum projeto.
- **Autor** = quem criou o projeto.
- Os nomes dos produtos são enviados ao Supabase do Ripagem Maker.
