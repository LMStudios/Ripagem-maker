"""Por que uma VSL parou, numa lista fixa de motivos: serve ao relatório de uso e não leva texto da VSL.

A ripagem automática termina como "concluída" mesmo quando para esperando o editor. Aqui o resultado dela vira
um destes: entregue, parou (com o motivo), tenta_de_novo (falha passageira) ou preparada (espera as vozes).
"""
import re

# A ordem importa: o primeiro que combina é o motivo.
REASONS = (
    ('ia_limite', 'Limite ou falha da IA (Gemini)', r'gemini'),
    ('voz_verificacao', 'O ElevenLabs pediu para verificar a voz', r'exigem? verifica'),
    ('voz_bloqueada', 'O ElevenLabs bloqueou a voz', r'bloqueou (a|esta) voz'),
    ('conta_voz', 'Conta do serviço de voz (créditos, chave ou plano)', r'\b401\b|\b402\b|cr[eé]dito|cota|chave .*(inv[aá]lid|recus)|plano (da|do) '),
    ('voz_escolher', 'Escolher a voz de um speaker', r'defina a voz para speaker|voice id|id de voz'),
    ('falha_voz', 'Uma fala não foi gerada', r'n[aã]o foi poss[ií]vel gerar est'),
    ('audio_alerta', 'Conferir um áudio gerado', r'[aá]udio tem alertas|sem [aá]udio v[aá]lido'),
    ('nome_produto', 'Confirmar o nome do produto antigo', r'nome do produto original|produto original em falas|nenhuma fala para trocar'),
    ('grafia', 'Menção com grafia parecida', r'grafia aproximada'),
    ('speaker', 'Confirmar quem fala', r'speaker a confirmar|quem fala|confirme .*speaker'),
    ('mencao', 'Menção do produto antigo sem troca', r'sem substitui[cç][aã]o conclu[ií]da|poss[ií]veis resqu[ií]cios'),
    ('modo_uso', 'Conferir o modo de uso', r'modo de uso'),
    ('oferta', 'Conferir preços ou kits', r'oferta requer|\bkits?\b.*(confer|corret|associe)|pre[cç]os? '),
    ('roteiro', 'Conferir um trecho do roteiro final', r'checagem final encontrou'),
    ('sobreposicao', 'Duas falas no mesmo trecho', r'sobrepost'),
    ('takes', 'Faltam takes', r'takes|imagens ou v[ií]deos'),
    ('legenda', 'Conferir a legenda', r'legenda'),
    ('video', 'Falta o vídeo original', r'v[ií]deo original|v[ií]deo da vsl|origem ausente|ler a m[ií]dia'),
    ('internet', 'Internet ou serviço fora do ar', r'internet|conex[aã]o|inst[aá]vel|http 5\d\d|tempo esgotado'),
    ('disco', 'Disco cheio ou arquivo bloqueado', r'espa[cç]o em disco|acesso negado|ler ou gravar'),
)
# Paradas antes da transcrição (o tipo já diz o motivo).
BLOCKS = {
    'dados': ('dados', 'Falta um dado da demanda'), 'autorizacao': ('autorizacao', 'Autorizar a transcrição'),
    'iniciar': ('iniciar', 'Espera o clique em Começar'), 'video': ('video', 'Falta o vídeo original'),
    'limite': ('limite', 'Limite de minutos dos Ajustes'), 'reaproveitar': ('reaproveitar', 'Reaproveitar a transcrição?'),
    'ficha-forma': ('ficha_forma', 'Ficha e demanda dizem formas diferentes'), 'squad': ('squad', 'A task mudou no Squad'),
    'ml': ('ml', 'Microlead: falta um dado'), 'erro': ('inicio_erro', 'Erro ao preparar o vídeo'),
}
LABELS = {key: label for key, label, _ in REASONS} | dict(BLOCKS.values()) | {'outro': 'Outro motivo'}


def reason(message):
    text = str(message or '')
    return next((key for key, _, pattern in REASONS if re.search(pattern, text, re.I)), 'outro')


def outcome(result):
    """Como a ripagem automática terminou, a partir do que ela devolve."""
    if not isinstance(result, dict):
        return {'resultado': 'entregue'}
    if result.get('preparada'):
        return {'resultado': 'preparada', 'fase': result.get('fase')}
    if result.get('pendencia'):
        return {'resultado': 'tenta_de_novo' if result.get('nova_tentativa_em') else 'parou', 'fase': result.get('fase'),
                'motivo': reason(result['pendencia'])}
    return {'resultado': 'entregue'}
