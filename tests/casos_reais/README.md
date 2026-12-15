# Casos reais

Cada arquivo `.json` é uma VSL que já deu problema, reduzida ao que os testes precisam:
- as palavras da transcrição, com tempo e speaker;
- o produto antigo e o novo, e as grafias;
- as falas aprovadas;
- os valores **certos** (`esperado`).

Os casos rodam a cada PR (`tests/test_casos_reais.py`), no Linux, no Windows e no Mac. Assim uma correção não volta a quebrar uma VSL que já funcionou.

## Como adicionar um caso

1. Quando uma VSL der problema, abra a pasta do projeto no computador onde ela foi feita.
2. Rode:

   ```bash
   python distribuicao/exportar_caso.py "<pasta do projeto>" eregummy-vsl19 --descricao "Takes paravam: a transcrição escreve o nome de outro jeito"
   ```

3. Confira no vídeo onde o produto é falado pela primeira vez e quantas vezes ele aparece. Passe esses valores com `--primeira-ms` e `--mencoes`, ou edite `esperado` no arquivo e mude `conferido` para `true`. **O valor esperado é o certo, não o que o app respondeu.** Caso sem conferência é ignorado pelo teste.
4. Faça o commit do arquivo junto com a correção.

## O que o caso leva e o que não leva

- Leva: palavras perto das menções e das falas trocadas (as outras viram `…`, com o tempo mantido), produto antigo e novo, grafias, falas aprovadas e a versão do app.
- Não leva: vídeo, áudio, caminhos, nomes de editores, chaves nem IDs do projeto.
- Use `--tudo` só quando o problema depender do roteiro inteiro.

`exemplo-grafia-diferente.json` é sintético (`"origem": "sintetico"`). Ele reproduz o caso EREGUMMY sem usar a VSL real. Substitua por casos reais à medida que eles chegarem.
