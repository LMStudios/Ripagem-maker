"""Executor da skill /ripagem.

Roda no computador que já tem as mídias e o motor do Ripagem Maker. Recebe comandos da skill,
mantém uma fonte de verdade por projeto (estado.json), produz proxy, prévia e XML a partir de uma
lista única de cortes e serve uma tela de revisão protegida por link com prazo.

Regras desta primeira versão (incremento 1):
- Modo de simulação por padrão: nenhuma chamada paga. Cada dependência externa aparece no estado
  como validada, simulada ou pendente.
- O original nunca é alterado. A prova trabalha sobre um recorte copiado para a pasta do projeto.
- Só o coordenador (pipeline.executar e as decisões) grava o estado; adaptadores devolvem propostas.
"""

VERSAO_EXECUTOR = '0.1.0'
