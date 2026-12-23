"""Fluxo opt-in por projeto. Reusa o motor manual e deixa pendências recuperáveis."""
import json
import socket
import threading
import time
import re
from pathlib import Path

from . import formas as FORMS, kits_otimizacao as KITS, ml_core as M, ofertas as O, trocas as T

KIND = 'ripagem_automatica'
RUNNING = {'na_fila', 'executando'}
VISUAL_READS = {'deteccao_preparacao'}
RECHECK_MENTIONS = None


def path(out):
    return Path(out) / 'trocas' / 'automatico.json'


def load(out):
    file = path(out)
    return json.loads(file.read_text(encoding='utf-8')) if file.exists() else {}


def validate(config, prices):
    if config.get('autoriza') is not True:
        raise ValueError('Autorize este projeto a usar a transcrição e as vozes configuradas.')
    root = str(config.get('pasta', '')).strip()
    # A esteira pode começar sem a pasta dos takes: o projeto pausa na etapa Takes e pede só esse dado.
    optional = config.get('pasta_opcional') is True and not root
    if not optional:
        if not root or not Path(root).is_absolute() or not Path(root).is_dir():
            raise ValueError('Escolha uma pasta de takes que exista neste computador.')
        from .visuais import inventory
        if not inventory(root):
            raise ValueError('A pasta dos takes está vazia ou não contém materiais compatíveis.')
    demand = str(config.get('demanda', '')).strip()
    from . import demanda_troca as DT
    parsed = DT.parse(demand)
    offers = parsed.get('ofertas') or {}
    extra = {k: config.get(k) or offers.get(k) for k in ('preco_cheio', 'dias_por_frasco') if config.get(k) or offers.get(k)}
    if prices:
        from . import kits_otimizacao as K
        if K.is_task(demand):
            K.parse_task(demand)
        else:
            O.config({'demanda': demand, **extra})
    requested = config.get('forma') or {}
    # A demanda pode trazer a troca de forma; o que foi preenchido na tela tem prioridade.
    if not requested.get('ativo') and config.get('manter_uso') is not True and (parsed.get('forma') or {}).get('ativo') and not prices:
        requested = parsed['forma']
    form = FORMS.normalize(requested)
    voices = config.get('vozes', {})
    if not isinstance(voices, dict) or len(voices) > 20 or any(
        not re.fullmatch(r'[A-Za-z0-9_-]{1,32}', s) or not isinstance(v, str)
        or not re.fullmatch(r'[A-Za-z0-9_-]{1,200}', v) for s, v in voices.items()
    ):
        raise ValueError('Use um ID de voz válido por speaker, como A=id_da_voz.')
    from . import vozes as V
    bad = next(((s, V.voice_id_problem(v)) for s, v in voices.items() if V.voice_id_problem(v)), None)
    if bad:
        raise ValueError(f'Speaker {bad[0]}: {bad[1]}. Cole o Voice ID copiado do serviço de voz.')
    product_form = form['destino'] if form.get('ativo') else parsed.get('forma_produto')
    return {**extra, **({'forma_produto': product_form} if product_form else {}), 'avisos_demanda': parsed['avisos'],
            'pasta': '' if optional else str(Path(root).resolve()), 'demanda': demand, 'forma': form,
            'vozes': voices, 'autoriza': True, 'fluxo_squad': config.get('fluxo_squad') is True, 'renderizar_video': config.get('renderizar_video') is True,
            'aguardar_vozes': config.get('aguardar_vozes') is True,
            # Forma do produto novo informada na demanda, e o pedido explícito de não mexer no modo de uso.
            **({'forma_nova': config['forma_nova']} if config.get('forma_nova') in FORMS.FORMS else {}),
            **({'manter_uso': True} if config.get('manter_uso') is True else {}),
            **({'confirmar_precos': False} if config.get('confirmar_precos') is False else {}),
            **({'escolher_vozes': False} if config.get('escolher_vozes') is False else {})}


NAME_MESSAGE = 'Confirme o nome do produto original para o app buscar as frases.'


def waiting_name(state):
    """Esperando o editor confirmar o nome do produto antigo: só a confirmação continua (nome_produto.confirm)."""
    return bool((state or {}).get('aguardando_nome'))


def initialize(out, config, product, *, paused=False, hold=False, name_pending=False):
    if config.get('forma_produto'):
        from . import forma_video as FVID
        form = config.get('forma') or {}
        FVID.choose(out, {'original': form.get('origem') if form.get('ativo') else config['forma_produto'], 'novo': config['forma_produto']})
    state = {'config': config, 'produto': product or '', 'estado': 'preparando',
             'fase': 'textos', 'mensagem': 'Transcrição concluída.', 'textos': False}
    if name_pending:
        # Nada é enviado: sem o nome confirmado, a busca das frases trocaria trechos errados.
        state.update(estado='pausado', aguardando_nome=True, pausa_manual=False, produto='', mensagem=NAME_MESSAGE)
    if paused or hold:
        message = 'Arquivada. Restaure e clique em Continuar para seguir.' if hold else 'Execução pausada por você.'
        state.update(estado='pausado', pausa_manual=True, mensagem=NAME_MESSAGE if name_pending and not hold else message)
    with T.LOCK:
        T.write(path(out), state)
    return None if paused or hold or name_pending else submit(out)


def hold(out):
    """VSL arquivada: para o que estiver rodando e impede retomadas sozinhas (novas tentativas, chave nova)."""
    if active(out):
        pause(out)
    with T.LOCK:
        state = load(out)
        if state and state.get('estado') != 'concluido':
            state.update(pausa_manual=True, nova_tentativa_em=None, falha_passageira=False)
            if state.get('estado') in ('preparando', 'executando') and not active(out):
                state['estado'] = 'pausado'
            T.write(path(out), state)


def jobs_for(out, kind=None):
    root = Path(out).resolve()
    return [job for job in list(M.JOBS.values()) if job.status in RUNNING and
            (kind is None or job.kind == kind) and job.params.get('out') and
            Path(job.params['out']).resolve() == root]


def active(out):
    return next(iter(jobs_for(out, KIND)), None)


def view(out):
    state = load(out)
    if not state:
        return {'ativo': False}
    job = active(out)
    status = state['estado']
    message = state['mensagem']
    if job:
        status = 'executando'
    elif status in ('preparando', 'executando'):
        status, message = 'pausado', 'A execução foi interrompida. Retome a partir do último material salvo.'
    delivery = state.get('entrega')
    if delivery and not job:
        from .finalizacao import state as final_state
        # Sem legendas, a entrega vale enquanto o XML corresponder à montagem atual.
        current = T.flow_state(out)['entrega_atual'] if not CAPTIONS else final_state(out)['entrega']['atual']
        if not current:
            delivery = None
            message = 'A montagem ou os arquivos mudaram. Prepare uma nova entrega na etapa Entrega.'
    result = {'ativo': True, 'estado': status, 'fase': state['fase'], 'mensagem': message,
              'job': {'id': job.id, 'passo': job.step} if job else None,
              'entrega': delivery}
    if waiting_name(state):
        from . import nome_produto as NP
        result.update(aguardando_nome=True, produto_confirmar=NP.public(out))
    return result


def submit(out):
    out = Path(out).resolve()
    with M.STORAGE.LOCK:
        state = load(out)
        if not state:
            raise ValueError('Este projeto foi iniciado no modo manual.')
        running = active(out)
        if running:
            return running
        if state['estado'] == 'concluido':
            raise ValueError('A execução automática já concluiu este projeto.')
        if waiting_name(state):
            raise ValueError(NAME_MESSAGE)
        if any(job.kind not in VISUAL_READS for job in jobs_for(out)):
            raise ValueError('Aguarde terminar a tarefa em execução neste projeto antes de retomar.')
        return M.submit(KIND, 'Ripagem automática', run, 'render', dedupe_key=str(out), out=str(out))


def pause(out):
    job = active(out)
    if job:
        queued = job.status == 'na_fila'
        M.cancel_job(job.id)
        if queued and job.status == 'cancelado':
            state = load(out)
            state.update(estado='pausado', pausa_manual=True, mensagem='Execução pausada por você.')
            T.write(path(out), state)
    return view(out)


PREPARED_MESSAGE = 'Preparada: transcrição, falas e leitura do vídeo prontas. Confira e gere as vozes para continuar.'


def check_speakers(job, out, state):
    """Corrige o speaker das falas que a transcrição deu a outra pessoa. Só a dúvida fica para o editor, com as amostras prontas."""
    from . import quem_fala as QF, trocas as T
    found = QF.resolve(job, out) or {'mudou': [], 'duvidas': []}
    moves = {m['id']: m for m in state.get('speakers_corrigidos') or []}
    for move in found['mudou']:
        moves[move['id']] = {**move, 'de': moves.get(move['id'], move)['de'], 'nova': move['nova'] or moves.get(move['id'], move)['nova']}
    if moves:
        state['speakers_corrigidos'] = list(moves.values())
    plan = T.load(out)
    pending = any(r.get('aprovado') and (r.get('speaker_pendente') or r['speaker'] == 'A_CONFIRMAR') for r in plan['itens'])
    if pending or found['mudou'] and plan.get('samples'):
        try:
            T.sample_job(job, out)  # quem mudou de pessoa refaz a amostra; na dúvida, o editor compara as vozes
        except M.Cancelled:
            raise
        except Exception:  # noqa: BLE001 - sem amostra o editor ainda ouve o trecho, e as vozes tentam de novo
            pass
        plan = T.load(out)
    return plan


def waiting_voices(state):
    """Preparada sozinha ao chegar: as vozes (créditos) esperam o clique do editor."""
    return bool((state.get('config') or {}).get('aguardar_vozes')) and not state.get('vozes_liberadas')


def release_voices(out):
    """O editor pediu as vozes: libera e continua da etapa em que parou."""
    with T.LOCK:
        state = load(out)
        # Só no ponto de parada: um "Tentar novamente" de outra etapa não libera créditos de voz.
        if state and state.get('preparada') and waiting_voices(state) and not waiting_name(state):
            state['vozes_liberadas'] = True
            state.pop('preparada', None)
            T.write(path(out), state)
    return submit(out)


def resume_on_edit(out, action):
    state = load(out)
    if (state.get('estado') != 'pausado' or state.get('pausa_manual') or waiting_name(state)
            or any(job.kind not in VISUAL_READS for job in jobs_for(out))):
        return
    if state.get('preparada') and action in ('preferencias-voz-salvar', 'aprovar-audio'):
        # Mexer nas vozes no estúdio é o editor presente pedindo as vozes.
        try:
            release_voices(out)
        except ValueError:
            pass
        return
    triggers = {
        'textos': {'salvar', 'speaker-confirmar', 'forma', 'ofertas-adaptar', 'plano'},
        'vozes': {'preferencias-voz-salvar', 'aprovar-audio'},
        'takes': {'deteccao-revisar', 'visual-salvar', 'visual-adicionar', 'deteccao-automatico'},
        'legendas': {'finalizacao-confirmada'},
    }
    if action not in triggers.get(state['fase'], set()):
        return
    try:
        plan = T.load(out)
        rows = candidates(plan)
        if any(row.get('mencoes_revisar') and not row.get('aprovado') and not row.get('mencao_descartada') for row in rows):
            return
        T.approved(plan | {'itens': [row | {'aprovado': True} for row in rows]})
        submit(out)
    except ValueError:
        pass


def adapt_usage(job, out, plan, state):
    """Troca de modo de uso sem o editor: a IA lê cada trecho com sinal de uso, decide se fala do produto e reescreve
    (plataforma/uso_ia.py). Inclui as frases que ficariam com o áudio original, antes de gastar com vozes.

    Só sobra para o editor o que não passou na conferência. Devolve (plano, aviso para o editor ou '')."""
    from . import credenciais as C, fichas as FI, uso_ia as UI
    pending = {row['id'] for row in candidates(plan) if row.get('forma_pendente') and not row.get('forma_confirmada')}
    memory = {(r['original'], r['base']): r for r in FI.adaptations_for(plan) if not r['revisar']} if pending else {}
    for row in plan['itens']:
        base = row.get('base_novo') or row['original']
        example = memory.get((row['original'], base))
        if row['id'] not in pending or row['novo'] != base or not example:
            continue
        try:
            plan = T.save(out, [{'id': row['id'], 'novo': example['final'], 'forma_confirmada': True}],
                          aprender_forma=False)
        except ValueError:
            continue
        pending.remove(row['id'])
    if not UI.pending(out, plan):
        return plan, ''
    try:
        key = C.key('gemini')
    except RuntimeError:
        return plan, ('Falta adaptar o modo de uso. Para o app adaptar sozinho, coloque a chave do Gemini em '
                      'Ajustes → Integrações e APIs; ou adapte as falas em Falas.') if pending else ''
    job.step = 'Adaptando o modo de uso das falas'
    try:
        UI.run(job, out, key)
    except ValueError as error:
        return T.load(out), str(error)
    return T.load(out), ''


def discover_form(out, config, product):
    """A VSL vende uma forma e o produto novo é de outra: liga a troca de modo de uso sem perguntar.

    A forma do produto novo vem da ficha da equipe (respondida uma vez) ou da demanda; a da VSL, da transcrição."""
    from . import fichas as FI, forma_video as FVID
    if (config.get('forma') or {}).get('ativo') or config.get('manter_uso') or not product:
        return None
    try:
        sheet = FI.get(product) or {}
    except (OSError, ValueError):
        sheet = {}
    target = config.get('forma_nova') or sheet.get('forma')
    found = FVID.different(out, target)
    if not found:
        return None
    return FORMS.normalize({'ativo': True, 'origem': found, 'destino': target, **FI.usage_for(product, target)})


def candidates(plan):
    return [row for row in plan['itens']
            if not row.get('falha_voz_aceita') and not row.get('sobreposicao_resolvida') and not row.get('oferta_original_mantida')
            and (not row.get('mencao_descartada') or row.get('novo_sem_sugestoes')) and (row['novo'].strip() != row['original'].strip() or row.get('forma_pendente'))]


# Recusas da conta do serviço de voz (chave, créditos, permissão, modelo): valem para todas as falas.
# Não viram falha de cada trecho; o editor corrige uma vez em Ajustes → Integrações.
ACCOUNT_ERRORS = ('chave do serviço de voz', 'créditos do serviço de voz', 'conta do serviço de voz precisa',
                  'modelo de voz escolhido não está disponível', 'não tem permissão para gerar fala')


def account_error(text):
    return any(k in str(text or '') for k in ACCOUNT_ERRORS)


# Falhas passageiras (internet caiu, serviço instável, limite momentâneo): o app tenta de novo sozinho,
# com espera crescente, antes de mostrar qualquer coisa ao editor. Só depois da última tentativa a VSL para.
RETRY_DELAYS_S = (30, 120, 300)
_TRANSIENT_TEXT = re.compile(
    r'HTTP (429|5\d\d)|instável|ocupado ou instável|limite de uso .* no momento|tempo esgotado|timed? ?out|'
    r'conex[aã]o (caiu|recusada|perdida|interrompida)|sem conex[aã]o|sem internet|temporariamente indispon|'
    r'connection (reset|aborted|refused|error)|name resolution|max retries exceeded', re.I)


def transient(error):
    """Verdadeiro para falhas que podem dar certo sozinhas daqui a pouco. Nunca para recusas da conta."""
    text = str(error or '')
    if account_error(text):
        return False
    if isinstance(error, BaseException):
        from . import vozes as V
        if isinstance(error, (V.Transient, ConnectionError, TimeoutError, socket.timeout)):
            return True
        try:
            import requests
            if isinstance(error, (requests.ConnectionError, requests.Timeout)):
                return True
        except ImportError:
            pass
        import urllib.error
        if isinstance(error, urllib.error.URLError) and not isinstance(error, urllib.error.HTTPError):
            return True
        if isinstance(error, urllib.error.HTTPError) and (error.code == 429 or error.code >= 500):
            return True
    return bool(_TRANSIENT_TEXT.search(text))


def _wait_text(seconds):
    return f'{round(seconds)} s' if seconds < 60 else f'{round(seconds / 60)} min'


def later(delay, fn):
    timer = threading.Timer(delay, fn)
    timer.daemon = True
    timer.start()


def retry_due(out, now=None):
    """Dispara a nova tentativa marcada, se já passou da hora (também depois de reabrir o app)."""
    out = Path(out)
    state = load(out)
    due = state.get('nova_tentativa_em')
    if (not due or state.get('estado') != 'pausado' or state.get('pausa_manual') or waiting_name(state)
            or (now or time.time()) < due or jobs_for(out)):
        return False
    try:
        submit(out)
    except ValueError:
        return False
    return True


def pending_voice_failures(out, plan, failures):
    """Só mantém falhas de falas selecionadas que ainda precisam de áudio."""
    return {row['id']: failures[row['id']] for row in plan['itens']
            if row['id'] in failures and row.get('aprovado') and not row.get('falha_voz_aceita')
            and not ready_audio(out, plan, row)}


def ready_audio(out, plan, row):
    audio = row.get('audio', {})
    return (bool(audio.get('fit')) and (out / audio['fit']).is_file()
            and audio.get('texto_hash') == T.digest([row['novo'], row['speaker']])
            and audio.get('modo_duracao', 'fixo') == plan.get('modo_duracao', 'fixo'))


def offer_row(plan, row):
    return plan.get('somente_valores') or row.get('origem') in ('preco_kit', 'produto_e_preco')


def prepare_offer_mentions(out, rows):
    from . import visuais as VIS

    def kit(row):
        kits = row.get('ofertas_incluidas', [])
        # Fala com mais de um kit (inclusive um kit inserido pela otimização): um único take mostraria
        # a quantidade errada durante parte da fala, então os takes são associados no editor.
        return kits[0] if len(kits) == 1 else None
    if any(kit(row) is None for row in rows):
        raise ValueError('Uma fala reúne vários kits ou usa troca avulsa. Associe os takes aos kits em Takes para evitar mostrar uma quantidade errada.')
    if not T.load(out).get('somente_valores') and VIS.first_product_mention(out) is None:
        raise ValueError('Não encontrei a primeira menção do produto no vídeo. Confira a identificação em Falas e os intervalos em Takes.')
    state = VIS.load(out)
    state.update(mentions=[
        {'id': T.digest(['oferta', row['id']]), 'start': row['inicio_ms'], 'end': row['fim_ms'],
         'kit': kit(row), 'selected': True, 'text': row['novo']}
        for row in rows
    ], basis=VIS.basis(out))
    VIS.write(out, state)


# Legendas desligadas na ripagem automática (mesma escolha do fluxo guiado). True volta ao comportamento anterior.
CAPTIONS = False


def verify_offer_audio(job, out):
    from collections import Counter
    from . import legendas as L, valores as VAL

    def amounts(text):
        return Counter(VAL.price_key(match) for match in VAL.RX_PRICE.finditer(text))

    tmap = L.TimeMap(out)
    missing = []
    for item, heard in zip(tmap.replaced(), L.clip_words(job, out, tmap), strict=True):
        row = item['row']
        audio = row.get('audio') or {}
        # O editor já ouviu esta fala e confirmou o preço: não pergunta de novo.
        if audio.get('preco_conferido') and audio.get('preco_conferido') == audio.get('texto_hash'):
            continue
        expected = amounts(row['novo'])
        spoken = ' '.join(word['w'] for word in heard)
        if expected - amounts(spoken):
            missing.append((row.get('id', ''), round(item['inicio']), spoken))
    with T.LOCK:
        plan = T.load(out)
        flagged = {rid: text for rid, _, text in missing}
        for row in plan['itens']:
            audio = row.get('audio')
            if isinstance(audio, dict):
                if row['id'] in flagged:
                    audio['preco_ouvido'] = flagged[row['id']][:300]
                else:
                    audio.pop('preco_ouvido', None)
        T.write(T.plan_path(out), plan)
    if missing:
        timestamp = missing[0][1]
        raise ValueError(f'Não consegui confirmar todos os preços no áudio em {timestamp // 60:02d}:{timestamp % 60:02d}. '
                         'Confira o áudio e a legenda antes de retomar.')


def _visual_read(job, out, prices):
    """Busca do produto antigo na imagem. Não depende das vozes: roda também na preparação ao chegar."""
    from . import deteccao_visual as DV
    visual = DV.view(out)
    if not prices and visual.get('automatico') and visual.get('tem_video'):
        if visual.get('nome_confirmado') is False:
            raise ValueError('Confirme o nome do produto original em Falas antes da busca visual.')
        # Busca visual aberta pelo estúdio: espera terminar em vez de pausar a esteira.
        waited = 0
        while visual.get('tarefa') and waited < 3600:
            if job.cancel:
                raise M.Cancelled()
            job.step = 'Aguardando a busca do produto antigo na imagem'
            time.sleep(2)
            waited += 2
            visual = DV.view(out)
        if visual.get('tarefa'):
            raise ValueError('A busca visual está em andamento. Retome quando ela terminar.')
        if not visual.get('analise') or visual.get('desatualizado'):
            DV.yield_early(out)
            while jobs_for(out, 'deteccao_preparacao'):
                if job.cancel:
                    raise M.Cancelled()
                job.step = 'Reaproveitando a leitura visual já iniciada'
                time.sleep(.25)
            DV.analyze_job(job, out)
            visual = DV.view(out)
        # Takes sem gargalo: toda aparição provável do produto antigo é coberta. Cobrir a mais só põe um take;
        # deixar de cobrir mostraria o produto antigo. Ficam marcadas como automáticas no relatório.
        suggested = [r for r in visual['intervalos'] if r['status'] == 'sugerido' and not r['coberto_pela_fala']]
        if suggested:
            DV.review(out, {'itens': [{'id': r['id'], 'status': 'aprovado'} for r in suggested]})
            with T.LOCK:
                detection = DV.load(out)
                chosen = {r['id'] for r in suggested}
                for item in detection.get('intervalos', []):
                    if item['id'] in chosen:
                        item['aprovacao_automatica'] = True
                DV.write(out, detection)
    return visual


def voices_ahead(job, out, config, plan):
    """Speakers que vão parar na verificação do ElevenLabs, sem clonar nem gravar nada. Dúvida ou falha: vazio."""
    from . import experiencia as X, vozes_auto as VA
    if config.get('escolher_vozes') is False:
        return []
    try:
        prefs = X.preferences(out)
        voices = (config.get('vozes') or {}) | {s: v for s, v in (prefs.get('voices') or {}).items() if v.strip()}
        missing = {r['speaker'] for r in candidates(plan)} - {s for s, v in voices.items() if v} - set(config.get('clonar') or [])
        if not missing:
            return []
        T.sample_job(job, out)
        _, doubts = VA.decide(job, out, json.loads(json.dumps(config)), missing, voices, prefs.get('provider', 'elevenlabs'))
        return VA.held(doubts)
    except M.Cancelled:
        raise
    except Exception:  # noqa: BLE001 - o aviso é um adianto; a escolha de verdade acontece na geração
        return []


def run(job, out):
    from . import credenciais as C, editorial as E, experiencia as X
    from . import finalizacao as F, legendas as L, legendas_video as LV, otimizacao as OT, valores as VAL
    from . import visuais as VIS, vozes as V, workflow as W
    from . import comparar_amostras as CA, conferencia_falas as CFA, vozes_auto as VA

    out = Path(out)
    state = load(out)
    config = state['config']

    def checkpoint(fase, mensagem, estado='executando', **data):
        state.update(fase=fase, mensagem=mensagem, estado=estado, **data)
        T.write(path(out), state)
        job.step = mensagem

    def phase(name, message):
        if job.cancel:
            raise M.Cancelled()
        checkpoint(name, message, pausa_manual=False, nova_tentativa_em=None, falha_passageira=False)

    try:
        state.pop('preparada', None)  # volta a valer só se a execução parar de novo antes das vozes
        phase('textos', 'Preparando as falas a partir da transcrição')
        prices = OT.active(out)
        # Ficha da equipe dos dois produtos (grafias já aprendidas, modo de uso): sem rede, segue com a local.
        from . import fichas as FI
        new_product = (T.load(out).get('produto_novo') if T.plan_path(out).exists() else '') or ''
        for name in {state.get('produto') or '', new_product} - {''}:
            FI.sync(name)
        form = config.get('forma') or {}
        if not state['textos'] and form.get('ativo') and not form.get('uso_novo') and new_product:
            known = {k: v for k, v in FI.usage_for(new_product, form['destino']).items() if not form.get(k)}
            if known.get('uso_novo'):
                config['forma'] = FORMS.normalize({**form, **known})
                T.write(path(out), state)
        if not T.plan_path(out).exists():
            if not state['produto']:
                raise ValueError('Informe o produto original em Falas e busque os trechos.')
            T.build(out, state['produto'])
        plan = T.load(out)
        if not state['textos']:
            destination = plan.get('produto_novo')
            if not prices and not (plan.get('forma') or {}).get('ativo'):
                found = discover_form(out, config, destination)
                if found:
                    config['forma'] = found
                    state['forma_automatica'] = {'origem': found['origem'], 'destino': found['destino']}
                    T.write(path(out), state)
            form = config.get('forma') or {}
            if not prices and destination and form.get('ativo'):
                # A forma fica na ficha mesmo sem instrução de uso: a próxima VSL deste produto não pergunta.
                try:
                    sheet = FI.get(destination) or {}
                    if sheet.get('forma') in (None, form['destino']) and not (sheet.get('forma') and sheet.get('uso_novo')):
                        FI.from_form(destination, form)
                except (OSError, ValueError):
                    pass
            if (not prices and RECHECK_MENTIONS
                    and not any(row.get('aprovado') or row.get('audio') or row.get('mencoes_revisar')
                                or row.get('novo') != row.get('base_novo', row.get('novo')) for row in plan['itens'])):
                plan = RECHECK_MENTIONS(out, plan)
            if any(row.get('mencoes_revisar') and not row.get('aprovado') and not row.get('mencao_descartada')
                   for row in candidates(plan)):
                raise ValueError('Há menções com grafia aproximada. Confira os trechos marcados em Falas e selecione as menções corretas antes de retomar.')
            current_form = plan.get('forma') or {}
            if not prices and config['forma']['ativo'] and (not current_form.get('ativo') or (
                    not current_form.get('uso_novo') and config['forma'].get('uso_novo')
                    and (current_form.get('origem'), current_form.get('destino')) ==
                    (config['forma'].get('origem'), config['forma'].get('destino'))
                    and not any(row.get('aprovado') or row.get('forma_confirmada') or row.get('audio')
                                or row.get('novo') != row.get('base_novo', row.get('novo')) for row in plan['itens']))):
                plan = T.build(out, plan['produto'], plan.get('incluir_precos', False), config['forma'])
            if (prices or config.get('fluxo_squad') and config.get('demanda')) and not (out / 'trocas' / 'ofertas.json').exists():
                if config.get('fluxo_squad') and KITS.is_task(config['demanda']):
                    result = O.preview_task(out, config, insert_kits=not prices, allow_same=not prices)
                    if result['blocos']:
                        O.apply(out, result, combined=not prices)
                    else:  # a VSL já vende pelos preços da task: segue sem fala de preço
                        state['precos_iguais'] = True
                else:
                    O.apply(out, O.preview(out, config, VAL.RX_PRICE, VAL.price_key, combined=not prices),
                            combined=not prices)
            checkpoint('textos', 'Falas identificadas', textos=True)
        plan = T.load(out)
        selected = {row['id'] for row in candidates(plan)}
        if not selected and not any(r.get('falha_voz_aceita') for r in plan['itens']):
            raise ValueError('Nenhuma fala para trocar foi encontrada. Confira o produto ou a oferta em Falas.')
        if any(row.get('mencoes_revisar') and not row.get('aprovado') and not row.get('mencao_descartada') for row in candidates(plan)):
            raise ValueError('Há menções com grafia aproximada. Confira os trechos marcados em Falas e selecione as menções corretas antes de retomar.')
        if not prices and (config.get('forma') or {}).get('ativo'):
            plan, usage_note = adapt_usage(job, out, plan, state)
            selected = {row['id'] for row in candidates(plan)}  # inclui as frases que a adaptação acrescentou
        else:
            usage_note = ''
        if usage_note and transient(ValueError(usage_note)):
            raise ValueError(usage_note)  # internet ou limite do Gemini: tenta de novo sozinho, antes de gastar com vozes
        if config.get('fluxo_squad') and any(row.get('forma_pendente') and not row.get('forma_confirmada')
                                             for row in candidates(plan)):
            left = sum(1 for row in candidates(plan) if row.get('forma_pendente') and not row.get('forma_confirmada'))
            raise ValueError(usage_note or ('O modo de uso requer conferência antes de gerar as falas.' if not left else
                             f'Falta adaptar {left} fala{"s" if left > 1 else ""} do modo de uso: o app não conseguiu reescrever '
                             'sem inventar dose ou mecanismo. Confira só essas em Falas.'))
        waiting = [row for row in candidates(plan) if offer_row(plan, row) and not row.get('aprovado')]
        if config.get('fluxo_squad') and waiting:
            from . import oferta_auto as OA
            doubts = OA.review(out, plan, waiting) if config.get('confirmar_precos') is not False else OA.clear(out)
            if doubts is None or doubts:
                raise ValueError('A oferta requer conferência antes de gerar as falas.')
            OA.record(out, waiting)
            state['precos_confirmados'] = len(waiting)
        changes = [{'id': row['id'], 'aprovado': row['id'] in selected} for row in plan['itens']
                   if bool(row.get('aprovado')) != (row['id'] in selected)]
        if changes:
            plan = T.save(out, changes)
        plan = check_speakers(job, out, state)
        T.approved(plan)
        from . import coerencia as CO
        CO.require(out, plan)
        X.cached_pitch(out)

        if waiting_voices(state):
            # Preparada ao chegar: adianta o que não gasta créditos e para antes das vozes.
            if job.cancel:
                raise M.Cancelled()
            try:
                _visual_read(job, out, prices)
            except M.Cancelled:
                raise
            except Exception:  # noqa: BLE001 - a busca visual roda de novo na etapa Takes
                pass
            # Avisa já aqui qual voz o ElevenLabs quer verificada: dá para resolver antes de gerar.
            checkpoint('vozes', PREPARED_MESSAGE, 'pausado', preparada=True, pausa_manual=False,
                       voz_verificar=voices_ahead(job, out, config, plan),
                       nova_tentativa_em=None, falha_passageira=False)
            return {'preparada': True, 'fase': 'vozes'}

        phase('vozes', 'Verificando vozes e gerando os áudios que faltam')
        retry = state.pop('repetir_fala', None)
        # Falhas antigas por chave ou créditos não prendem trechos: a geração tenta de novo com a conta atual.
        stored = {rid: error for rid, error in (state.get('falhas_voz') or {}).items() if not account_error(error)}
        state['falhas_voz'] = pending_voice_failures(out, plan, stored)
        failure_message = 'Não foi possível gerar esta fala. Regere o trecho ou importe uma gravação.'
        if state['falhas_voz'] and retry not in state['falhas_voz']:
            raise ValueError(failure_message)
        speech = W.state(out)
        if selected and speech['estado'] == 'pronto_para_gerar':
            prefs = X.preferences(out)
            provider = prefs.get('provider', 'elevenlabs')
            model = prefs.get('model') or ('speech-2.8-hd' if provider == 'minimax' else 'eleven_multilingual_v2')
            options = {'provider': provider, 'model': model, 'autofit': True,
                       'somente_pendentes': True, 'autoriza_envio': True}
            if retry in state['falhas_voz']:
                options['row_ids'] = [retry]
            rows = V.selected_rows(T.load(out), options, out)
            automatic = config.get('escolher_vozes') is not False

            def assigned():
                voices = config['vozes'] | {speaker: voice for speaker, voice in (prefs.get('voices') or {}).items()
                                            if voice.strip() and speaker not in (config.get('clone_recusado') or [])}
                # Speakers marcados para clonar usam a amostra do próprio speaker: sem ID para copiar.
                samples = T.load(out).get('samples') or {}
                clone = {sp for sp in (config.get('clonar') or [])
                         if (samples.get(sp) or {}).get('arquivo') and (Path(out) / samples[sp]['arquivo']).is_file()}
                for sp in clone:
                    voices.pop(sp, None)
                # Mesma pessoa de outro speaker: usa a voz dele, já pronta ou clonada nesta geração.
                links, same = config.get('mesma_voz') or {}, {}
                for sp in links:
                    source = VA.owner(links, sp)
                    if sp in clone or voices.get(sp, '').strip():
                        continue
                    if voices.get(source, '').strip():
                        voices[sp] = voices[source]
                    elif source in clone:
                        same[sp] = source
                return voices, clone, same, sorted({r['speaker'] for r in rows if r['speaker'] not in clone and r['speaker'] not in same
                                                    and not voices.get(r['speaker'], '').strip()})

            mapping, clone, same, missing = assigned()
            doubts, sampled = {}, False
            if missing and automatic:
                T.sample_job(job, out)
                sampled = True
                chosen, doubts = VA.decide(job, out, config, missing, mapping, provider)
                checkpoint('vozes', 'Vozes escolhidas pelas amostras dos speakers', duvidas_voz=doubts,
                           vozes_escolhidas=(state.get('vozes_escolhidas') or {}) | chosen)
                mapping, clone, same, missing = assigned()
            invalid = {sp: V.voice_id_problem(mapping[sp]) for sp in sorted({r['speaker'] for r in rows}) if sp not in missing and sp not in clone and sp not in same and V.voice_id_problem(mapping.get(sp))}
            if missing or invalid:
                if not sampled:
                    T.sample_job(job, out)
                why = ''.join(f' O speaker {sp}: {reason}.' for sp, reason in invalid.items())
                if VA.held(doubts):
                    why += ' O ElevenLabs pede a verificação da voz de: ' + ', '.join(VA.held(doubts)) + '.'
                raise ValueError('Defina a voz para speaker ' + ', '.join(sorted([*missing, *invalid])) +
                                 ' em Gerar falas por speaker. As amostras locais estão disponíveis.' + why +
                                 (' Copie o Voice ID da voz no serviço de voz (no ElevenLabs, em My Voices, 20 caracteres).' if invalid else ''))
            options['voices'] = mapping
            if clone:
                options['autoriza_clonagem'] = True
                options['mesma_voz'] = same
                options['amostras'] = {sp: file for sp, file in (config.get('amostras_juntas') or {}).items()
                                       if sp in clone and (out / file).is_file()}
            key = V.validate(out, options)
            T.check_generation_voices(job,out,V.selected_rows(T.load(out),options,out))
            result = V.generate(job, out, options, key)
            created = result.get('vozes_criadas') or {}
            failures_by_speaker = [(r['speaker'], r.get('erro', '')) for r in result['resultados'] if r.get('speaker')]
            unverified = {sp for sp, error in failures_by_speaker if 'exige verificação' in error}
            blocked = {sp for sp, error in failures_by_speaker if 'detected_blocked_voice' in error}
            short_samples = {sp for sp, error in failures_by_speaker if 'voice_sample_too_short' in error or 'amostra é curta demais' in error}
            # Quem emprestou a voz foi recusado junto, mesmo sem fala própria nesta geração.
            links = config.get('mesma_voz') or {}
            lenders = {sp: VA.owner(links, sp) for sp in links if mapping.get(sp) == mapping.get(VA.owner(links, sp))}
            unverified, blocked, short_samples = ({*group, *(lenders[sp] for sp in group if sp in lenders)}
                                                  for group in (unverified, blocked, short_samples))
            refused = unverified | blocked | short_samples
            denied = {v for sp in refused for v in (created.get(sp), mapping.get(sp)) if v}
            created = {sp: v for sp, v in created.items() if sp not in refused}
            if refused:
                with T.LOCK:
                    saved = load(out)
                    for target in [config] + ([saved['config']] if saved else []):
                        target['vozes'] = {sp: v for sp, v in target['vozes'].items() if sp not in refused}
                        target['clonar'] = sorted(set(target.get('clonar') or []) - refused)
                        if short_samples and provider=='elevenlabs':
                            attempted=short_samples & (clone | same.keys())
                            target['loop_15_recusado']=sorted(set(target.get('loop_15_recusado',[])) | attempted)
                        target['clone_recusado'] = sorted(set(target.get('clone_recusado') or []) | refused)
                        target['voz_bloqueada'] = sorted(set(target.get('voz_bloqueada') or []) | unverified | blocked)
                        target['banco_recusado'] = sorted(set(target.get('banco_recusado') or []) | denied)
                        target['mesma_voz'] = {sp: source for sp, source in (target.get('mesma_voz') or {}).items()
                                               if sp not in refused and source not in refused}
                    if saved:
                        T.write(path(out), saved)
            if created:
                # A voz clonada fica salva no projeto: uma nova tentativa usa a mesma voz, sem clonar de novo.
                config['vozes'] = dict(config.get('vozes') or {}, **created)
                config['clonar'] = sorted(set(config.get('clonar') or []) - set(created))
                with T.LOCK:
                    saved = load(out)
                    if saved:
                        saved['config']['vozes'] = dict(saved['config'].get('vozes') or {}, **created)
                        saved['config']['clonar'] = config['clonar']
                        T.write(path(out), saved)
                # As próximas gerações desta execução usam o clone pronto, em vez de criar outro na conta.
                options['voices'] = mapping | created
            # Voz inexistente na conta: repetir não adianta. Volta para a escolha da voz do speaker.
            wrong = sorted({r['speaker'] for r in result['resultados'] if r.get('speaker') and
                            r['speaker'] not in refused and V.unusable_voice(r.get('erro'))})
            if refused and automatic:
                needed = refused & {r['speaker'] for r in rows}
                chosen, doubts = VA.decide(job, out, config, needed, {sp: v for sp, v in options['voices'].items()
                                                                      if sp not in refused}, provider)
                checkpoint('vozes', 'Trocando a voz recusada pela de outro speaker da mesma pessoa', duvidas_voz=doubts,
                           vozes_escolhidas=(state.get('vozes_escolhidas') or {}) | chosen)
                if not doubts:
                    if retry:
                        checkpoint('vozes', state['mensagem'], repetir_fala=retry)
                    return run(job, out)  # cada volta aumenta a lista de recusados: não repete para sempre
                refused = set(doubts)
                unverified, blocked, short_samples = unverified & refused, blocked & refused, short_samples & refused
            if refused:
                reasons = []
                if blocked:
                    reasons.append('O ElevenLabs bloqueou a voz de: ' + ', '.join(sorted(blocked)) + '. Escolha outra voz autorizada.')
                if short_samples:
                    CA.comparar(out, T.load(out).get('samples') or {}, job)
                    reasons.append('A amostra é curta demais para clonar a voz de: ' + ', '.join(sorted(short_samples)) +
                                   '. Escolha uma voz existente ou mantenha o áudio original.')
                if unverified - blocked:
                    reasons.append('As vozes de ' + ', '.join(sorted(unverified - blocked)) +
                                   ' exigem verificação no ElevenLabs. Verifique-as no site ou escolha outras vozes.')
                raise ValueError('Defina a voz para speaker ' + ', '.join(sorted(refused)) +
                                 ' em Gerar falas por speaker. ' + ' '.join(reasons))
            if wrong:
                raise ValueError('Defina a voz para speaker ' + ', '.join(wrong) +
                                 ' em Gerar falas por speaker. O serviço de voz não encontrou o Voice ID salvo. '
                                 'Copie o ID em My Voices e cole aqui.')
            account = next((r['erro'] for r in result['resultados'] if account_error(r.get('erro'))), None)
            if account:
                raise ValueError(account)
            if config.get('fluxo_squad'):
                failures = dict(state.get('falhas_voz') or {})
                for row in result['resultados']:
                    if row.get('erro'):
                        failures[row['id']] = row['erro']
                    else:
                        failures.pop(row['id'], None)
                state['falhas_voz'] = pending_voice_failures(out, T.load(out), failures)
                if state['falhas_voz']:
                    raise ValueError(failure_message)
            else:
                error = next((r['erro'] for r in result['resultados'] if 'erro' in r), None)
                if error:
                    raise ValueError(error)
            # Fala gerada com número, moeda ou nome diferente do texto: gera de novo uma vez, sem perguntar.
            problems = CFA.check(job, out)
            again = [rid for rid in problems if rid not in state.get('falas_regeradas_conferencia', [])]
            if again:
                state['falas_regeradas_conferencia'] = state.get('falas_regeradas_conferencia', []) + again
                checkpoint('vozes', 'Gerando de novo falas que não bateram com o texto aprovado')
                V.generate(job, out, options | {'row_ids': again, 'regenerar': True, 'somente_pendentes': False}, key)
        if job.cancel:
            raise M.Cancelled()
        # Só o que continuar divergente depois da nova tentativa chega ao editor, como "Ouça esta fala".
        CFA.flag(out, CFA.check(job, out))
        with T.LOCK:
            plan = T.load(out)
            for row in T.approved(plan):
                audio = row.get('audio', {})
                if (not audio.get('fit') or not (out / audio['fit']).is_file() or
                    audio.get('texto_hash') != T.digest([row['novo'], row['speaker']]) or
                    audio.get('modo_duracao', 'fixo') != plan.get('modo_duracao', 'fixo')):
                    raise ValueError('Há uma fala sem áudio válido. Confira a geração e o encaixe em Falas.')
                if not audio.get('aprovado'):
                    if audio.get('analise', {}).get('alertas'):
                        raise ValueError('Um áudio tem alertas. Ouça e aprove em Falas antes de retomar.')
                    audio.update(aprovado=True, aprovacao_automatica=True)
            T.write(T.plan_path(out), plan)

        phase('takes', 'Procurando o produto antigo e preparando os takes')
        # A música por baixo das falas novas é separada enquanto os takes andam.
        from . import trilha_continua as TC
        music_ready = TC.prepare_later(out)
        _visual_read(job, out, prices)
        visual_plan = VIS.load(out)
        if prices and config.get('fluxo_squad') and not visual_plan.get('root') and not config['pasta']:
            # A otimização da task altera a locução dos preços e preserva a imagem existente por padrão.
            visual_plan['sem_takes'] = True
            VIS.write(out, visual_plan)
        if config.get('fluxo_squad') and not visual_plan.get('nomes_livres'):
            visual_plan['nomes_livres'] = True
            VIS.write(out, visual_plan)
        if not visual_plan.get('sem_takes'):
            if not (visual_plan.get('root') or config['pasta']):
                raise ValueError('Escolha a pasta dos takes deste produto para montar as sobreposições.')
            if prices and (not visual_plan.get('mentions') or not VIS.basis_ok(out, visual_plan.get('basis'))):
                prepare_offer_mentions(out, T.approved(T.load(out)))
            VIS.automatic(job, out, visual_plan.get('root') or config['pasta'], visual_plan.get('max_clip_s', 6), redo_mentions=True)

        music_ready.wait(timeout=1800)
        try:
            TC.prepare(job, out)
        except M.Cancelled:
            raise
        except Exception:  # noqa: BLE001 - sem a música separada, a entrega segue como antes
            pass
        if not CAPTIONS:
            # Legendas desativadas: a automática entrega só o XML, como o botão "Gerar XML para o Premiere".
            phase('entrega', 'Conferindo e exportando o XML para o Premiere')
            plan = T.load(out)
            if plan.get('trilha', {}).get('modo', 'nao_definida') == 'nao_definida':
                E.soundtrack(out, {'modo': 'original'})
            if prices:
                verify_offer_audio(job, out)
            result = T.fast_delivery_job(job, out, True)
            result['autorizacao'] = 'Lote autorizado pela ripagem automática, sem prévia e sem legenda'
            checkpoint('entrega', 'Entrega automática pronta · XML para o Premiere.', 'concluido', entrega=result)
            return result
        phase('legendas', 'Gerando legendas e conferindo o áudio da montagem')
        plan = T.load(out)
        if plan.get('trilha', {}).get('modo', 'nao_definida') == 'nao_definida':
            E.soundtrack(out, {'modo': 'original'})
        sub = F.caption(out)
        if not sub:
            L.generate_job(job, out)
            sub = F.caption(out)
        if not sub:
            raise ValueError('A legenda ficou vazia. Confira os ajustes na etapa Legendas.')
        checked = T.load(out).get('legenda_conferida') or {}
        if checked.get('assinatura') != sub['assinatura']:
            if sub['avisos']:
                raise ValueError('A conferência local encontrou alertas na legenda. Confira os trechos em Legendas.')
            if prices:
                verify_offer_audio(job, out)
            F.confirm(out, True, automatic_job=job)

        if config.get('renderizar_video'):
            phase('legendas', 'Renderizando o vídeo com legendas')
            rendered = LV.view(out).get('final') or {}
            if not rendered.get('atual') or not (out / rendered['arquivo']).is_file():
                LV.render_job(job, out)

        phase('entrega', 'Exportando XML, relatório e legenda')
        result = F.deliver(job, out, sem_previa=True, automatic_job=job)
        checkpoint('entrega', 'Entrega automática pronta.', 'concluido', entrega=result, novas_tentativas={})
        from . import ciclo_revisao as CR
        try:
            CR.touch(out)
        except OSError:
            pass
        return result
    except M.Cancelled:
        checkpoint(state['fase'], 'Execução interrompida. Os materiais salvos podem ser reutilizados.', 'pausado', pausa_manual=True)
        raise
    except Exception as error:
        if job.cancel:
            checkpoint(state['fase'], 'Execução interrompida. Os materiais salvos podem ser reutilizados.', 'pausado', pausa_manual=True)
            raise M.Cancelled() from None
        from .diagnostico import redact
        message = redact(M.friendly_error(error, job))
        tries = dict(state.get('novas_tentativas') or {})
        done = tries.get(state['fase'], 0)
        if transient(error) and done < len(RETRY_DELAYS_S):
            delay = RETRY_DELAYS_S[done]
            due = time.time() + delay
            tries[state['fase']] = done + 1
            checkpoint(state['fase'], f'{message} O app tenta de novo sozinho em {_wait_text(delay)}.', 'pausado',
                       novas_tentativas=tries, nova_tentativa_em=due, falha_passageira=True)
            later(delay + 1, lambda: retry_due(out))
            return {'pendencia': message, 'fase': state['fase'], 'nova_tentativa_em': due}
        checkpoint(state['fase'], message, 'pausado', nova_tentativa_em=None, falha_passageira=False)
        from . import ciclo_revisao as CR
        try:
            CR.record_stop(out, state['fase'], message)
        except OSError:
            pass
        return {'pendencia': message, 'fase': state['fase']}
