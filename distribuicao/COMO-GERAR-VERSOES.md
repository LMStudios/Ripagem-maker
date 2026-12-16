# Ripagem Maker: uma base para Mac e Windows

## Próximas versões

1. Atualize o código, rode os testes e aumente VERSION.
2. Execute `python3 distribuicao/gerar_versao.py` no Mac Apple Silicon. Antes de tudo, ele roda o conjunto de VSLs (abaixo) e para se a versão saiu pior que a anterior.
3. Confira os pacotes completos Mac arm64 e Windows x64 e o ZIP de atualização, todos da mesma versão.
4. Envie a pasta `distribuicao/pacotes/Ripagem-Maker-VERSAO` ao Drive e confirme a conclusão do upload.

**Os executáveis completos são obrigatórios em toda publicação.** O ZIP de atualização é apenas uma alternativa para quem já tem o aplicativo. Para gerar somente essa alternativa durante testes, use `python3 distribuicao/gerar_atualizacao.py`; isso não conclui uma publicação.

## Trava do conjunto de VSLs

Nenhuma versão sai pior que a anterior. `gerar_versao.py` e `gerar_atualizacao.py` rodam `qa/conjunto_vsls.py` isolado (sem aprendizado, fichas ou banco da equipe deste computador) e comparam as diferenças com as da última versão publicada.

- Bloqueia: erro numa VSL que já rodou na versão anterior, ou qualquer diferença nova (inclusive numa VSL que estava igual). Se nenhuma VSL rodar, também bloqueia.
- Passa: diferenças já publicadas (falas que o editor reescreveu à mão) e melhorias, que aparecem na saída.
- Primeira vez: a rodada vira a base. Confira `relatorio_conjunto.md` antes de publicar.
- VSL nova no conjunto entra na base como está; VSL retirada só gera aviso.

Sem configurar nada, a trava monta o conjunto sozinha em `plataforma/workspace/conjunto_vsls` (fora do Git) com até 8 VSLs entregues neste computador, achadas no app instalado e nesta pasta: as aprovadas no Squad primeiro, depois as mais recentes. Tasks ainda em revisão ou em ajustes ficam de fora. Cada VSL é copiada uma vez e o gabarito é a entrega como estava; VSL nova que não roda sai do conjunto com aviso (fica como `_fora-<nome>`). Publicar num computador sem nenhuma entrega bloqueia.

Para usar uma pasta escolhida à mão: `export RIPAGEM_CONJUNTO_VSLS="<pasta>"` ou `distribuicao/conjunto_vsls.json` com `{"pasta": "<pasta>"}` (fica fora do Git). Pasta escolhida que não existe ou está vazia bloqueia a publicação.

A base fica em `<pasta>/base_publicada.json` e só muda ao fim de `gerar_versao.py`. `gerar_atualizacao.py` sozinho confere, mas não muda a base. Para conferir sem gerar nada: `python3 distribuicao/trava_conjunto.py`.

Emergência: `RIPAGEM_PUBLICAR_SEM_CONJUNTO="<motivo>" python3 distribuicao/gerar_versao.py`. O motivo vai para o `latest.json` e o LEIA-ME, e a base não muda. Os relatórios do conjunto têm texto das VSLs e nunca vão para os pacotes.

O atualizador verifica hashes, bloqueia tarefas ativas, permite apenas código e guarda
backup em .atualizacoes/antes-.... Não inclui ou substitui chaves, mídias, trabalhos,
configurações ou .runtime. Hashes detectam corrupção, não autenticam o publicador:
use apenas pacotes recebidos de quem mantém o aplicativo.

Se requirements.txt mudar, os iniciadores preparam dependências na próxima abertura.
Mudanças nos iniciadores nativos C/Swift exigem um novo pacote de instalação; o ZIP
universal atualiza Python e interface, não os binários nativos.
Não há hospedagem ou checagem automática de releases; o ZIP é selecionado manualmente.

## Primeira migração

Versões anteriores não têm atualizador. Instale uma vez o pacote 2.2.0 do seu sistema.
No Windows, use o atalho instalado. No Mac, selecione a pasta da versão anterior.
O iniciador Mac 2.2.0 preserva código mais novo, sem sobrescrevê-lo com a cópia do bundle.
Não apague a pasta de dados escolhida.

## Todos os pacotes

No Mac Apple Silicon com Node e Python, execute `python3 distribuicao/gerar_versao.py`.
Gera aplicativo Electron Mac arm64 com runtime incluído, instalador Windows x64 com runtime incluído e ZIP de atualização universal.
Os scripts nativos antigos permanecem disponíveis separadamente para compatibilidade.
O Mac tem assinatura local, sem notarização. Windows não tem assinatura comercial.
Compilação cruzada não substitui testes no Windows.


## Credenciais e arquivos na versão 2.3

AssemblyAI e ElevenLabs são configurados em Ajustes → Integrações e APIs.
As credenciais são guardadas pelo keyring no cofre do sistema e não fazem parte dos
pacotes. A chave antiga do AssemblyAI no .env é migrada quando o cofre está disponível;
se estiver bloqueado, a configuração antiga é preservada. Chaves de voz que só existiam
na memória da versão antiga devem ser salvas uma vez no novo painel.
No Windows, use a janela do aplicativo atualizada para ter diálogos nativos de pasta e
Salvar uma cópia. No navegador normal, a seleção de pasta local pode exigir colar o caminho.
A entrega só é apresentada como atual se o XML estiver presente e não vazio; o caminho
completo aparece na tela. Os XMLs continuam dependendo das mídias nos caminhos originais.

## Atualização online pela conta da equipe

A migração `20261123100000_atualizacoes_storage.sql` cria um bucket privado no projeto Supabase da equipe. A leitura é permitida para perfis ativos. A publicação é feita pelo mantenedor no painel de Storage.

1. Gere e valide o ZIP de atualização (a trava do conjunto de VSLs precisa passar). Envie `Ripagem-Maker-Atualizacao-<versão>.zip` ao bucket `ripagem-updates`.
2. Envie o arquivo `.latest.json` gerado junto do ZIP com o nome `latest.json`, substituindo o catálogo anterior. Publique o catálogo depois do ZIP.
3. Confira a atualização em **Ajustes → Versão e atualizações** com uma conta de teste.

### Pela main, com o GitHub Actions (a partir da 3.30.7)

Toda versão sai da `main`, depois do merge do PR. Não publique a partir de outra branch.

1. No PR, aumente `VERSION`, `electron/package*.json` e crie a seção `## <versão>` no `CHANGELOG.md`. Liste em `qa/para-testar.md` o que não deu para testar no desenvolvimento.
2. O merge que muda `VERSION` na `main` dispara sozinho o workflow **Publicar atualização**. Para publicar à mão, abra **Actions → Publicar atualização → Run workflow** na `main`.
3. O workflow roda os testes no Linux, no Windows e no Mac, gera o ZIP e o `latest.json` e cria a release `v<versão>` com esses arquivos e a lista de módulos do motor. Se faltar a seção no CHANGELOG, ele para com erro. Se a versão já tiver release, o disparo automático termina sem publicar nada, e o disparo à mão para com erro.
4. Com os segredos `SUPABASE_URL` e `SUPABASE_SERVICE_ROLE_KEY` cadastrados em **Settings → Secrets and variables → Actions**, o workflow envia o ZIP e depois o `latest.json` ao bucket. Sem eles, baixe os dois arquivos da release e envie pelo painel (passos 1 e 2 acima).
5. Se o workflow avisar de módulos usados pela primeira vez, confira num Mac com o app instalado (`python3 distribuicao/modulos_motor.py`) ou gere um instalador novo antes de publicar o ZIP.

Os instaladores completos continuam saindo do `gerar_versao.py` no Mac, como na seção Próximas versões.

A 3.15.2 é a primeira versão com consulta online. Para ativá-la em instalações mais antigas, distribua os instaladores completos. O canal online atualiza o código. Mudanças no Electron ou nas dependências nativas ainda requerem instalador completo.
