# Esteira de produção (VSL / Demandas)

A partir da versão 3.17.0, o Ripagem Maker abre em **VSL / Demandas**. O editor clica na demanda e o app faz o resto até a entrega. O editor só age quando uma decisão é realmente dele.

## Navegação

O menu principal tem três seções.

| Seção | O que reúne |
|---|---|
| **VSL / Demandas** | Demandas do squad, VSLs em processamento, revisões, pendências, concluídas e histórico. Projetos antigos aparecem aqui também. |
| **Ajustes** | Automação e demandas (nova aba), integrações e chaves, fluxo e notificações, takes e áudio, pastas, versão. Experiência Studio e Equipe (administradores) ficam aqui. |
| **Ferramentas avulsas** | Transcrição, menções, adaptação, falas, limpeza e separação de áudio, takes, B-rolls, SRT, XML, Microlead’s, Nomenclatura VTurb e troca de potes manual, com busca. |

Projetos, Microlead’s, Nomenclatura, Experiência Studio e Equipe continuam existindo, mas fora da navegação principal. A paleta de busca (Ctrl/⌘ K) foi removida porque era um segundo modo de navegação.

## Como uma demanda chega

1. **Colada**: em VSL / Demandas, use **Nova demanda** e cole a task do squad.
2. **Pasta compartilhada**: em Ajustes → Automação, indique a pasta onde o squad deixa as tasks em `.txt`, `.md` ou `.json`. Cada arquivo vira uma demanda. Se o editor corrigir um campo, a correção vale mesmo que o arquivo mude.
3. **Endereço JSON (opcional)**: uma URL que devolve uma lista de tasks, ou `{"demandas": [...]}`.

O código atual não tinha integração com a ferramenta de tasks do squad. As três entradas acima funcionam sem depender dela. Para ler as tasks direto da ferramenta usada pelo squad, é preciso saber qual é e como ela autentica.

### Campos lidos da task

Rótulos com dois-pontos, sem diferença entre maiúsculas e acentos. Exemplo:

```
VSL 12 - Emagrecimento lead nova
Squad: Ripagem 2
ID: RIP-482
Produto antigo: Glucoshield
Produto novo: Glycowise
Link da VSL: https://drive.google.com/file/d/…/view
Arquivo: /Volumes/VSLs/RIP-482.mp4
Modo de uso: cápsulas para gotas
Oferta: 2/3/6 para 1/3/6 ($59/$39/$29 - $59/$117/$174)
Prazo: 12/12/2026
Obs: manter a trilha original
```

- `Produto:` sem qualificação é tratado como produto novo.
- O título é a primeira linha sem rótulo.
- O código da demanda também é reconhecido no formato `#123` ou `ABC-123`.
- O modo de uso só vira troca de forma quando as duas formas são inequívocas.
- O que não está escrito fica vazio. O app não inventa nada.

## O que acontece no clique

1. Lê a demanda e confere o indispensável. Só o produto novo é obrigatório, ou a oferta quando a demanda é somente de preços. Se faltar, o app pede apenas esse campo.
2. Confere a autorização de consumo e os limites. Com "Autorizo… em todas as demandas" ligado em Ajustes, não pergunta. Desligado, mostra **Autorizar e iniciar**.
3. Localiza o vídeo nesta ordem:
   1. o arquivo indicado na task;
   2. um arquivo da pasta de VSLs com o código ou o título da demanda no nome;
   3. o download pelo link da VSL (Drive, link direto ou HLS).

   Sem nenhum deles, mostra **Selecionar vídeo da VSL**.
4. Copia ou baixa o vídeo numa fila própria. O original do editor não é movido.
5. Inicia a mesma transcrição do fluxo manual pelo AssemblyAI, com o modo automático já configurado:
   - produto antigo da task, ou identificação automática;
   - produto novo;
   - oferta;
   - troca de forma;
   - vozes padrão por speaker;
   - pasta de takes do produto.
6. O modo automático encadeia identificação, adaptação e validação dos textos, geração de falas, takes, legenda e XML. Se encontrar algo que precisa de decisão, ele pausa na etapa certa e a tela mostra uma única ação, como **Revisar falas**. Essa ação abre o estúdio nessa etapa, com retorno para a VSL.

A pasta de takes é procurada como uma subpasta da pasta raiz de takes com o nome do produto novo. Sem correspondência única, o projeto anda até os takes e pede só a pasta.

## Tela da VSL

Cada estado mostra no máximo três ações:

- uma ação principal;
- uma secundária, só quando necessária;
- **Mais ferramentas**.

Mais ferramentas reúne:

- estúdio completo;
- pasta do projeto;
- dados da demanda;
- pausar ou retomar a automação;
- outro vídeo;
- arquivos da entrega;
- arquivar.

O andamento é calculado pelos arquivos salvos no projeto. Nenhuma etapa é marcada como concluída sem um arquivo que comprove:

1. vídeo;
2. transcrição;
3. produto antigo;
4. produto novo;
5. speakers;
6. menções;
7. textos;
8. falas;
9. takes;
10. XML e legenda.

## Arquivos

- `plataforma/esteira.py`: leitura das tasks, estado, início e retomada.
- `plataforma/esteira_api.py`: rotas `/api/esteira…`.
- `plataforma/static/esteira.js` e `plataforma/static/esteira.css`: telas VSL / Demandas, VSL e Ajustes → Automação.
- `plataforma/workspace/esteira/`: demandas recebidas, consumo do mês e vídeos enviados pela tela. Fica fora do Git.

Ajustes da automação ficam em `plataforma/workspace/ajustes.json`, chave `esteira`. As chaves de API continuam no cofre do sistema, em Integrações.

## Mapeamento do código antes da mudança

| Área | Onde estava | Observação |
|---|---|---|
| Servidor | `app.py` (transcrição AssemblyAI, fatiamento, `/upload`, rotas da troca de potes) e `plataforma/api.py`, `trocas_api.py`, `ferramentas_api.py`, `equipe_api.py` | Servidor HTTP local; tarefas em `ml_core.JOBS` (filas `asr`, `render`, `visual`) e transcrições no dicionário `JOBS` do `app.py`. |
| Criação de projeto | Upload no estúdio (`/upload`), que transcreve e cria a pasta `Produto_para_Novo_data` | O projeto só existia depois da transcrição. |
| Modo automático | `automatico.py` + `automatico.js` | Já encadeava textos → vozes → takes → legenda → XML com pausas recuperáveis, mas exigia formulário por projeto: pasta de takes, vozes, autorização e upload manual. |
| "Demandas" | `demandas.py` / `demandas.js` | Eram as Microlead’s (troca de abertura por links e tempos), não as tasks do squad de ripagem. |
| Painel | `app.js` + `ferramentas.js` + `graphite.js` + `equipe.js` + `shell.js` | Nove itens de navegação, alguns injetados por scripts diferentes, mais a paleta Ctrl+K e atalhos duplicados: Painel, Projetos, Troca de potes, Continuar projeto. |
| Estúdio | `index.html` da raiz, com cerca de 30 camadas de JS; `studio-layout.js` organiza as etapas | Continua sendo a área de revisão detalhada, acessada pela VSL. |

Duplicações removidas da navegação:

- Painel e Projetos (agora a lista de VSL / Demandas);
- Troca de potes, Nova ripagem e Continuar projeto (agora a demanda abre o projeto);
- Experiência Studio e Equipe (agora em Ajustes);
- paleta de comandos.

Nada foi apagado: as rotas antigas continuam funcionando por link direto.
