"""Esteira de produção: a demanda do squad vira um projeto que anda sozinho até a entrega.

Reaproveita os motores existentes (transcrição do app.py, modo automático, falas, takes e XML).
Este módulo só decide o que fazer a seguir e quando o editor precisa agir:

- guarda as demandas recebidas (texto colado, pasta compartilhada do squad ou feed JSON);
- localiza ou baixa o vídeo da VSL, respeitando autorização e limites de consumo dos Ajustes;
- inicia a transcrição com o modo automático já configurado;
- resume o andamento real de cada projeto em etapas verificáveis e numa única próxima ação.

Nunca inventa dado ausente: o que a demanda não informa fica vazio e vira pendência quando for indispensável.
"""
from functools import lru_cache
import hashlib
import json
import re
import shutil
import threading
import time
import unicodedata
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

from . import armazenamento as STORAGE, conferencia_guardada as SAVED, tentativas as AT

LOCK = threading.RLock()
ROOT = STORAGE.PROJECT / 'plataforma/workspace/esteira'
MEDIA = {'.mp4', '.mov', '.m4v', '.mkv', '.webm'}
TEXT_SOURCES = {'.txt', '.md', '.json'}

# Registrados pelo app.py: inicia a transcrição (src, nome, prod) -> id e devolve o dicionário de tarefas.
STARTER = None
TRANSCRIPTIONS = None
UPLOADS = None

DEFAULTS = {
    'pasta_demandas': '',          # pasta compartilhada onde o squad deixa as tasks (.txt, .md ou .json)
    'feed_url': '',                # endereço JSON opcional com a lista de demandas
    'pasta_vsls': '',              # onde procurar o vídeo original pelo nome da VSL ou da demanda
    'pasta_takes': '',             # pasta raiz: uma subpasta por produto novo
    'iniciar_automaticamente': True,
    'autoriza_consumo': False,     # transcrição e vozes sem confirmação por projeto
    'preparar_ao_chegar': False,   # task nova do Squad: baixa, transcreve e prepara sozinha; as vozes esperam o editor
    'confirmar_precos': True,      # preço que bate com a tabela da task segue sozinho; dúvida continua com o editor
    'escolher_vozes': True,        # clona a voz de cada speaker pela amostra; dúvida continua com o editor
    'limite_minutos_mes': 0,       # 0 = sem limite
    'limite_minutos_video': 0,
    'idioma': 'auto',
    'vozes': {},                   # speaker -> ID da voz padrão
    'renderizar_video': False,
    'mostrar_ferramentas': False,    # a barra lateral só mostra as ferramentas avulsas quando usadas
}
AUTO_STARTS_PER_SYNC = 1           # demandas novas iniciadas sozinhas a cada leitura das fontes
MAX_RUNNING_STARTS = 3             # não inicia outra se já houver estas em download ou transcrição

STAGES = [
    ('video', 'Vídeo da VSL localizado', 5),
    ('transcricao', 'Transcrição concluída', 25),
    ('produto_antigo', 'Produto antigo identificado', 5),
    ('produto_novo', 'Produto novo configurado', 5),
    ('speakers', 'Speakers identificados', 5),
    ('mencoes', 'Menções encontradas', 5),
    ('textos', 'Textos adaptados', 10),
    ('falas', 'Falas preparadas', 15),
    ('takes', 'Takes montados', 15),
    ('entrega', 'XML e legenda prontos', 10),
]
PRIORITY = {'pendencia': 0, 'revisao': 1, 'erro': 2, 'transcrevendo': 3, 'baixando': 3, 'preparando': 3, 'processando': 3,
            'nova': 4, 'concluida': 5}


# ------------------------------------------------------------------ armazenamento
def _file():
    return ROOT / 'demandas.json'


def _usage_file():
    return ROOT / 'consumo.json'


def _squad_file():
    """Tasks do Squad já vistas neste computador e as que o editor tirou da tela inicial."""
    return ROOT / 'squad_local.json'


def _read(path, default):
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        return data if isinstance(data, type(default)) else default
    except FileNotFoundError:
        return default
    except (OSError, UnicodeDecodeError):
        return default
    except ValueError:
        pass
    # Arquivo danificado (gravação interrompida, disco cheio): separa o arquivo ruim e volta à
    # última versão boa. Voltar ao padrão vazio faria a próxima gravação apagar as demandas.
    try:
        path.replace(path.with_name(path.name + '.ilegivel-' + time.strftime('%Y%m%d-%H%M%S')))
    except OSError:
        pass
    try:
        data = json.loads(path.with_name(path.name + '.bak').read_text(encoding='utf-8'))
        if isinstance(data, type(default)):
            _write(path, data)
            return data
    except (OSError, ValueError):
        pass
    return default


def _write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
        tmp.replace(path)
        try:
            shutil.copyfile(path, path.with_name(path.name + '.bak'))  # cópia da última versão boa
        except OSError:
            pass
    finally:
        tmp.unlink(missing_ok=True)


def load():
    return _read(_file(), {})


def save(demands):
    with LOCK:
        _write(_file(), demands)


def update(did, **changes):
    with LOCK:
        demands = load()
        if did not in demands:
            raise ValueError('Demanda não encontrada.')
        demands[did].update(changes, atualizado=_now())
        save(demands)
        return demands[did]


def _now():
    return datetime.now().isoformat(timespec='seconds')


# ------------------------------------------------------------------ ajustes
def preferences(changes=None):
    with STORAGE.LOCK:
        cfg = STORAGE.read()
        current = DEFAULTS | {k: v for k, v in (cfg.get('esteira') or {}).items() if k in DEFAULTS}
        if changes is None:
            return current
        if not isinstance(changes, dict):
            raise ValueError('Configuração inválida.')
        turned_on = False
        for key, value in changes.items():
            if key not in DEFAULTS:
                raise ValueError('Ajuste desconhecido: ' + str(key))
            value = _clean_pref(key, value)
            turned_on |= key == 'preparar_ao_chegar' and value and not current[key]
            current[key] = value
        cfg['esteira'] = current
        STORAGE.write_config(cfg)
    if turned_on:
        # Ao ligar, o que já está na caixa do Squad é histórico: só a task que chegar depois começa sozinha.
        # Fora do STORAGE.LOCK: open_demand segura LOCK e depois lê os ajustes (mesma ordem sempre).
        with LOCK:
            local = _read(_squad_file(), {})
            local.pop('vistas', None)
            _write(_squad_file(), local)
        _SQUAD_AUTO['at'] = 0.0
    return current


def _clean_pref(key, value):
    default = DEFAULTS[key]
    if isinstance(default, bool):
        if type(value) is not bool:
            raise ValueError('Escolha ligar ou desligar.')
        return value
    if key.startswith('limite_'):
        if isinstance(value, bool):
            raise ValueError('Informe um limite em minutos.')
        try:
            number = float(value or 0)
        except (TypeError, ValueError):
            raise ValueError('Informe um limite em minutos.') from None
        if not 0 <= number <= 100000:
            raise ValueError('Use um limite entre 0 (sem limite) e 100000 minutos.')
        return number
    if key == 'vozes':
        if isinstance(value, str):
            value = parse_voices(value)
        if not isinstance(value, dict) or len(value) > 20 or any(
                not re.fullmatch(r'[A-Za-z0-9_-]{1,32}', str(s)) or not isinstance(v, str)
                or not re.fullmatch(r'[A-Za-z0-9_-]{1,200}', v) for s, v in value.items()):
            raise ValueError('Use um ID de voz por speaker, como A=id_da_voz.')
        from . import vozes as VOICES
        for speaker, voice in value.items():
            problem = VOICES.voice_id_problem(voice)
            if problem:
                raise ValueError(f'Speaker {speaker}: {problem}. Cole o Voice ID copiado do serviço de voz.')
        return value
    if key == 'idioma':
        if value not in ('auto', 'en', 'pt', 'es', 'fr', 'de', 'it'):
            raise ValueError('Idioma inválido.')
        return value
    value = str(value or '').strip()
    if len(value) > 2000:
        raise ValueError('Valor muito longo.')
    if key == 'feed_url' and value and not re.match(r'https?://', value):
        raise ValueError('O endereço das demandas precisa começar com http:// ou https://.')
    if key.startswith('pasta_') and value and not Path(value).is_absolute():
        raise ValueError('Informe o caminho completo da pasta.')
    return value


CLONE = 'CLONAR'
SAME_VOICE = 'MESMA_'                # + speaker: usa a voz de outro speaker da VSL, já pronta ou clonada na geração


def _valid_voice(voice):
    from . import vozes as VOICES
    voice = str(voice or '').strip()
    return voice if voice and not VOICES.voice_id_problem(voice) else ''


def _speaker_sample(out, samples, speaker):
    """Amostra curta de um speaker para comparar vozes.

    Usa a amostra da clonagem quando existe. Sem ela, escolhe uma fala já
    separada em SPEAKER_<x>/ com perto de 10 segundos, para ter voz suficiente
    sem virar um arquivo de vários minutos.
    """
    saved = (samples.get(speaker) or {}).get('arquivo', '')
    if saved:
        return saved
    folder = Path(out) / ('SPEAKER_' + speaker)
    try:
        clips = sorted((f.stat().st_size, f.name) for f in folder.iterdir() if f.suffix.lower() in ('.mp3', '.wav', '.m4a') and f.stat().st_size > 20000)
    except OSError:
        return ''
    if not clips:
        return ''
    # ~10 s de voz em MP3 de 128 kbps: o bastante para reconhecer a pessoa.
    return 'SPEAKER_' + speaker + '/' + min(clips, key=lambda c: abs(c[0] - 160000))[1]


def parse_voices(text):
    voices = {}
    for row in str(text or '').replace(',', '\n').splitlines():
        row = row.strip()
        if not row:
            continue
        match = re.fullmatch(r'([A-Za-z0-9_-]{1,32})\s*[=:]\s*([A-Za-z0-9_-]{1,200})', row)
        if not match or match[1] in voices:
            raise ValueError('Informe um ID por speaker, no formato A=id_da_voz.')
        voices[match[1]] = match[2]
    return voices


# ------------------------------------------------------------------ leitura da task
def _norm(text):
    text = unicodedata.normalize('NFKD', str(text or '')).encode('ascii', 'ignore').decode()
    return re.sub(r'\s+', ' ', text).strip().casefold()


# rótulo normalizado -> campo. A ordem importa: rótulos mais específicos primeiro.
LABELS = [
    (r'produto (?:novo|destino|final)|novo produto|trocar para|produto para', 'produto_novo'),
    (r'produto (?:antigo|original|atual|de origem)|trocar de', 'produto_antigo'),
    (r'(?:link|url) da vsl(?: (?:original|a ser rippada|base))?|vsl (?:original|base)|video original|link do video', 'vsl_url'),
    (r'arquivo(?: do video| da vsl)?|caminho(?: do video| da vsl)?', 'video_local'),
    (r'squad|time|equipe', 'squad'),
    (r'id|demanda|task|tarefa|ticket|card|codigo', 'demanda'),
    (r'titulo|nome da vsl|vsl', 'titulo'),
    (r'prazo|deadline|due(?: date)?|data (?:de entrega|limite|final)|entrega(?: ate| para)?|entregar(?: ate)?|vencimento|para quando', 'prazo'),
    (r'ofertas?|precos?|kits?|valores', 'oferta'),
    (r'modo de uso|forma(?: de uso)?|troca de forma', 'modo_uso'),
    (r'uso novo|instrucao de uso(?: nova| confirmada)?|como usar o produto novo', 'uso_novo'),
    (r'instrucoes|instrucao|observacoes|observacao|obs|notas?|briefing', 'instrucoes'),
    (r'nicho', 'nicho'),
    (r'numero da vsl|vsl n', 'numero_vsl'),
    (r'copy|copywriter', 'copy'),
    (r'speakers?|(?:quantidade|numero|qtd) de (?:speakers?|locutores|vozes|pessoas)|locutores|pessoas que falam', 'speakers'),
    (r'produto', 'produto'),
]
LABEL_RX = [(re.compile(r'^(?:' + rx + r')$'), field) for rx, field in LABELS]
URL = re.compile(r'https?://[^\s<>)\]]+')
PATH = re.compile(r'((?:[A-Za-z]:\\|/)[^\n<>"|?*]+?\.(?:mp4|mov|m4v|mkv|webm))', re.I)


VIDEO_HOSTS = ('drive.google.com', 'drive.usercontent.google.com', 'dropbox.com', 'vimeo.com', 'youtube.com', 'youtu.be',
               'wistia', 'converteai', 'vturb', 'pandavideo', 'bunny', 'cloudfront.net', 'amazonaws.com', 'frame.io', 'loom.com')


def video_url(texts):
    """Link do vídeo entre os links da task: prefere arquivo/player de vídeo; nunca uma pasta do Drive."""
    found = []
    for text in texts:
        for match in URL.finditer(str(text or '')):
            url = match[0].rstrip('.,;')
            if url not in found:
                found.append(url)
    usable = [u for u in found if not re.search(r'/(?:drive/)?folders/|/drive/u/\d+/folders/', u)]

    def score(url):
        low = url.lower()
        path = low.split('?')[0]
        if re.search(r'\.(?:mp4|mov|m4v|mkv|webm|m3u8)$', path):
            return 3
        if 'drive.google.com' in low and ('/file/d/' in low or 'id=' in low):
            return 3
        return 2 if any(host in low for host in VIDEO_HOSTS) else 1
    return max(usable, key=lambda u: (score(u), -usable.index(u))) if usable else ''


def _forms():
    from .formas import FORM_PATTERNS
    return FORM_PATTERNS


def expected_speakers(demand):
    """Quantas pessoas falam na VSL, quando a task diz ("Speakers: 9", "9 speakers", "nove locutores").

    A transcrição separa melhor as vozes sabendo o número; sem ele, ela pode juntar várias pessoas numa só.
    """
    words = {'dois': 2, 'duas': 2, 'tres': 3, 'quatro': 4, 'cinco': 5, 'seis': 6, 'sete': 7, 'oito': 8, 'nove': 9, 'dez': 10,
             'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10}
    def number(token):
        token = _norm(token)
        return int(token) if token.isdigit() else words.get(token)
    field = _norm(demand.get('speakers'))
    found = re.search(r'\b(\d{1,2}|' + '|'.join(words) + r')\b', field) if field else None
    if not found:
        free = ' '.join(_norm(demand.get(k)) for k in ('instrucoes', 'titulo', 'demanda'))
        found = re.search(r'\b(\d{1,2}|' + '|'.join(words) + r')\s+(?:speakers?|locutores|vozes diferentes|pessoas falando)\b', free)
    value = number(found[1]) if found else None
    return value if value and 1 <= value <= 10 else None


def form_change(text):
    """'cápsula para gotas' -> {'origem': 'capsule', 'destino': 'dropper'}; vazio quando não dá para afirmar."""
    parts = re.split(r'\s*(?:->|→|=>|\bpara\b|\bto\b|\bpor\b)\s*', str(text or ''), maxsplit=1, flags=re.I)
    if len(parts) != 2:
        return {}
    found = []
    for part in parts:
        names = [name for name, rx in _forms().items() if rx.search(part)]
        if len(names) != 1:
            return {}
        found.append(names[0])
    return {'origem': found[0], 'destino': found[1]} if found[0] != found[1] else {}


def parse_task(text):
    """Lê uma task do squad (texto livre com rótulos ou JSON) e devolve só o que está escrito nela."""
    raw = text if isinstance(text, dict) else None
    if raw is None:
        stripped = str(text or '').strip()
        if stripped.startswith('{'):
            try:
                raw = json.loads(stripped)
            except ValueError:
                raw = None
    fields = {k: '' for k in ('titulo', 'demanda', 'squad', 'produto_novo', 'produto_antigo', 'vsl_url',
                              'video_local', 'prazo', 'oferta', 'modo_uso', 'uso_novo', 'instrucoes', 'nicho', 'numero_vsl', 'copy', 'speakers')}
    if raw is not None:
        if not isinstance(raw, dict):
            raise ValueError('A demanda em JSON precisa ser um objeto.')
        source = json.dumps(raw, ensure_ascii=False)
        for key, value in raw.items():
            field = _label_field(_norm(key).replace('_', ' '))
            if field and value not in (None, '') and not isinstance(value, (dict, list)):
                fields[field if field != 'produto' else 'produto'] = fields.get(field) or str(value).strip()
        body = str(raw.get('descricao') or raw.get('description') or raw.get('texto') or '')
        if body:
            extra = parse_task(body)
            for key, value in extra.items():
                if key in fields and not fields[key] and value:
                    fields[key] = value
    else:
        source = str(text or '')
        clean = re.sub(r'<[^>]+>', ' ', source).replace('**', '').replace('__', '')
        clean = re.sub(r'\[([^\]]*)\]\((https?://[^\s)]+)\)', r'\2', clean)
        lines = [line.strip(' \t-•*>') for line in clean.splitlines()]
        free = []
        pending = None
        for line in lines:
            if not line:
                pending = None
                continue
            match = re.match(r'^([^:]{1,40}?)\s*[:：]\s*(.*)$', line)
            field = _label_field(_norm(match[1])) if match and not re.match(r'https?$', match[1].strip(), re.I) else None
            if field:
                value = match[2].strip()
                if value:
                    if not fields.get(field):
                        fields[field] = value
                    pending = field if field in ('instrucoes', 'oferta') else None
                else:
                    pending = field
                continue
            if pending and not fields.get(pending):
                fields[pending] = line
                pending = None if pending not in ('instrucoes', 'oferta') else pending
                continue
            if pending in ('instrucoes', 'oferta'):
                fields[pending] += '\n' + line
                continue
            free.append(line)
        if not fields['titulo']:
            first = next((l for l in free if not URL.fullmatch(l)), '')
            fields['titulo'] = first[:160]
    if fields.get('produto') and not fields['produto_novo']:
        # Na task de ripagem, "Produto:" sem qualificação é o produto que entra na VSL.
        fields['produto_novo'] = fields['produto']
    fields.pop('produto', None)
    # "Produto: Glucoshield -> Glycowise" (ou "para"): a própria task diz o antigo e o novo.
    pair = re.fullmatch(r'\s*(.+?)\s*(?:->|→|=>|\bpara\b)\s*(.+?)\s*', fields['produto_novo'] or '', flags=re.I)
    if pair and len(pair[1]) <= 60 and len(pair[2]) <= 60:
        fields['produto_novo'] = pair[2]
        fields['produto_antigo'] = fields['produto_antigo'] or pair[1]
    if not fields['produto_novo'] and raw is None:
        _free_products(fields, [l for l in (source or '').splitlines() if l.strip()])
    all_text = source
    if not fields['vsl_url']:
        fields['vsl_url'] = video_url([fields['titulo'], all_text])
    else:
        url = URL.search(fields['vsl_url'])
        fields['vsl_url'] = url[0].rstrip('.,;') if url else ''
    if fields['video_local']:
        found = PATH.search(fields['video_local'])
        fields['video_local'] = found[1].strip() if found else ''
    else:
        found = PATH.search(all_text)
        fields['video_local'] = found[1].strip() if found else ''
    if not fields['demanda']:
        code = re.search(r'(?<![\w/])(#\d{1,8}|[A-Z]{2,8}-\d{1,8})(?![\w/])', all_text)
        fields['demanda'] = code[1] if code else ''
    if not fields['oferta']:
        from .ofertas import TRIPLE
        triples = [m.group(0) for m in TRIPLE.finditer(all_text)]
        line = next((l for l in all_text.splitlines() if len(TRIPLE.findall(l)) >= 2), '')
        fields['oferta'] = line.strip() if line else ''
        if not fields['oferta'] and len(triples) == 4:
            fields['oferta'] = ' '.join(triples)
    for key in fields:
        fields[key] = re.sub(r'[ \t]+', ' ', str(fields[key])).strip()[:4000]
    fields['titulo'] = URL.sub('', fields['titulo']).strip(' -–|:') or ('VSL ' + fields['produto_novo'] if fields['produto_novo'] else '')
    fields['forma'] = form_change(fields['modo_uso']) if fields['modo_uso'] else {}
    return fields


# Texto livre sem rótulos ("trocar Neurotonix por Golden Brain", "projeto da Golden Brain"): só o que está escrito.
_NAME = r"([A-Z0-9][\w'’&.+-]*(?: [A-Z0-9][\w'’&.+-]*){0,3})"
_FREE_PAIR = [
    re.compile(r'(?:trocar|troca|substituir|ripar|rippar|ripagem)(?: (?:d[aoe]s?|[oa]))?(?: produto)? ' + _NAME + r' (?:por|para|pelo|pela|->|→|=>) (?:[oa] )?' + _NAME, re.I),
    re.compile(r'\bd[aoe]s? ' + _NAME + r' (?:para|->|→|=>) (?:[oa] )?' + _NAME),
    re.compile(r'^\s*' + _NAME + r' ?(?:->|→|=>) ?' + _NAME + r'\s*$'),
]
_FREE_NEW = re.compile(r'(?:projeto|produto|demanda|edi[cç][aã]o|pote|oferta)s? (?:d[aoe]s? |para (?:[oa] )?|pr[oa] )' + _NAME)


def _free_products(fields, lines):
    for line in lines[:12]:
        line = URL.sub(' ', line).strip()
        for rx in _FREE_PAIR:
            pair = rx.search(line)
            if pair and pair[1].strip().lower() != pair[2].strip().lower():
                fields['produto_antigo'] = fields['produto_antigo'] or pair[1].strip(' .,;')
                fields['produto_novo'] = pair[2].strip(' .,;')
                return
    names = set()
    for line in lines[:12]:
        for found in _FREE_NEW.finditer(URL.sub(' ', line)):
            name = found[1].strip(' .,;')
            if not re.fullmatch(r'(?:VSL|ID|Squad|Drive|Link|\d+)', name, re.I):
                names.add(name)
    if len(names) == 1:
        fields['produto_novo'] = names.pop()


def _label_field(label):
    label = label.strip(' #*-')
    for rx, field in LABEL_RX:
        if rx.match(label):
            return field
    return None


def missing_fields(demand):
    """Só o que é indispensável para o pipeline andar sozinho."""
    missing = []
    if demand.get('tipo_trabalho') == 'otimizacao' and not demand.get('oferta'):
        missing.append({'campo': 'oferta', 'rotulo': 'Preços dos kits (1/3/6 → [79-59-35])'})
    elif not demand.get('produto_novo') and not demand.get('oferta'):
        missing.append({'campo': 'produto_novo', 'rotulo': 'Produto novo'})
    if usage_question_open(demand):
        missing.append({'campo': 'troca_uso', 'tipo': 'modo_uso', 'rotulo': USAGE_QUESTION, 'formas': form_options()})
    return missing


USAGE_QUESTION = 'Em que forma é o produto novo?'


def product_form(name):
    """Forma do produto novo já respondida pela equipe (ficha), ou ''."""
    from . import fichas as FI
    try:
        return (FI.get(name or '') or {}).get('forma') or ''
    except (OSError, ValueError):
        return ''


def usage_question_open(demand):
    """O app só precisa saber a forma do produto novo, uma vez por produto: depois de ouvir a VSL ele compara e
    decide sozinho se o modo de uso muda (automatico.discover_form)."""
    if demand.get('tipo_trabalho') in ('otimizacao', 'ml') or prices_only(demand):
        return False
    form = demand.get('forma') or {}
    if form.get('origem') and form.get('destino'):
        return False
    if demand.get('troca_uso') is None and NO_USAGE_CHANGE.search(str(demand.get('modo_uso') or '')):
        return False  # a demanda já diz por escrito que não muda
    if demand.get('troca_uso') == 'auto' and form.get('destino'):
        return False
    return demand.get('troca_uso') != 'nao' and not product_form(demand.get('produto_novo'))


NO_USAGE_CHANGE = re.compile(r'^\s*(?:n[aã]o\b|nenhuma?\b|sem (?:troca|mudan[cç]a|altera[cç][aã]o)|mesm[oa]s?\b|igual|mant[eé]m|manter)', re.I)


def usage_answer(demand):
    """'sim', 'nao' ou '' (sem resposta): o que já se sabe sobre a troca de modo de uso desta demanda."""
    form = demand.get('forma') or {}
    target = form.get('destino') or product_form(demand.get('produto_novo'))
    if demand.get('troca_uso') != 'nao' and target and not form.get('origem'):
        out = project_dir(demand)
        if out:
            from . import forma_video as FVID
            try:
                return 'sim' if FVID.different(out, target) else 'nao'
            except (OSError, ValueError):
                return ''
    if demand.get('troca_uso') in ('sim', 'nao'):
        return demand['troca_uso']
    if form.get('origem') and form.get('destino'):
        return 'sim'
    return 'nao' if NO_USAGE_CHANGE.search(str(demand.get('modo_uso') or '')) else ''


def form_options():
    from .formas import FORMS
    return [{'valor': name, 'rotulo': form['pt'][1][:1].upper() + form['pt'][1][1:]} for name, form in FORMS.items()]


def _usage_answer(clean):
    """auto com a forma do produto novo (o app compara com a VSL), nao para não mexer no modo de uso, ou sim com as
    duas formas. O modo de uso novo só entra se o editor escrever."""
    from . import formas as FORMS
    answer = clean.pop('troca_uso')
    source, target, usage = clean.pop('forma_origem', ''), clean.pop('forma_destino', ''), clean.pop('uso_novo', '')
    if answer == 'nao':
        return {'troca_uso': 'nao', 'forma': {}, 'modo_uso': 'Sem troca de modo de uso'}
    if answer == 'auto':
        if target not in FORMS.FORMS:
            raise ValueError('Escolha a forma do produto novo.')
        return {'troca_uso': 'auto', 'forma': {'destino': target}, 'uso_novo': usage,
                'modo_uso': 'Produto novo: ' + next(o['rotulo'] for o in form_options() if o['valor'] == target).lower()}
    if answer != 'sim':
        raise ValueError('Responda em que forma é o produto novo.')
    if source not in FORMS.FORMS or target not in FORMS.FORMS:
        raise ValueError('Escolha a forma original e a forma nova do produto.')
    FORMS.normalize({'ativo': True, 'origem': source, 'destino': target, 'uso_novo': usage})
    names = {o['valor']: o['rotulo'] for o in form_options()}
    return {'troca_uso': 'sim', 'forma': {'origem': source, 'destino': target}, 'uso_novo': usage,
            'modo_uso': names[source] + ' → ' + names[target]}


# ------------------------------------------------------------------ entrada de demandas
def _digest(*parts):
    return hashlib.sha256('\x00'.join(map(str, parts)).encode()).hexdigest()[:12]


def add(text, origem='colada', chave=None):
    data = parse_task(text)
    if not any(data[k] for k in ('titulo', 'produto_novo', 'vsl_url', 'video_local', 'oferta', 'demanda')):
        raise ValueError('Não encontrei dados de VSL nesta demanda. Cole a task completa do squad.')
    with LOCK:
        demands = load()
        did = chave or _digest(origem, data['demanda'] or '', data['titulo'], data['vsl_url'], data['produto_novo'])
        existing = demands.get(did, {})
        record = {'id': did, 'origem': origem, 'texto': (text if isinstance(text, str) else json.dumps(text, ensure_ascii=False))[:20000],
                  'criado': existing.get('criado') or _now(), 'atualizado': _now()}
        # Campos corrigidos pelo editor na própria demanda prevalecem sobre a releitura do arquivo.
        edited = existing.get('editados') or {}
        record.update(data)
        record.update({k: existing[k] for k in edited if k in existing})
        for key in ('pasta', 'transcricao_job', 'preparo_job', 'pasta_takes', 'autorizado', 'bloqueio', 'arquivada', 'editados', 'fonte_mtime',
                    'iniciada', 'auto', 'arquivo_demanda', 'pausa_manual'):
            if key in existing:
                record[key] = existing[key]
        demands[did] = record
        save(demands)
    _prefetch_sheets(record)
    return record


def _prefetch_sheets(demand):
    """Traz a ficha da equipe dos produtos da demanda em segundo plano, antes de o editor abrir a VSL."""
    from . import fichas as FI
    for name in {demand.get('produto_novo') or '', demand.get('produto_antigo') or ''} - {''}:
        FI.sync_later(name)


def add_manual(body):
    title, product, url = (str(body.get(key) or '').strip() for key in ('titulo', 'produto_novo', 'vsl_url'))
    if not title or not product or len(title) > 400 or len(product) > 400:
        raise ValueError('Informe o nome do projeto e o produto novo (até 400 caracteres).')
    if url and (len(url) > 2000 or not URL.fullmatch(url)):
        raise ValueError('Cole o link completo da VSL.')
    return add({'titulo': title, 'produto_novo': product, 'vsl_url': url}, 'manual', uuid.uuid4().hex)


def squad_inbox():
    from . import squad as S
    assigned = S.demands()['tasks']
    _track_reviews(assigned)
    imported = set(load())
    hidden = _read(_squad_file(), {}).get('dispensadas') or {}
    return {'demandas': [{'id': row['id'], 'titulo': row.get('name'), 'tipo': row.get('tipo_nome'),
                          'prazo': row.get('deadline'), 'tipo_trabalho': row.get('task_type'), 'status': row.get('status')}
                         for row in assigned if row.get('task_type') in ('ripagem', 'otimizacao', 'ml')
                         and row.get('status') in ('a_iniciar', 'em_edicao', 'em_ajustes')
                         and 'squad-' + row['id'] not in imported and str(row['id']) not in hidden]}


_SQUAD_AUTO = {'at': 0.0}
SQUAD_AUTO_EVERY_S = 60


def squad_candidates(now=None):
    """Tasks novas do Squad para preparar sozinho (opção 'Preparar sozinho quando a task chega').

    Como na pasta de demandas, o que já estava na caixa quando a opção foi ligada é histórico e espera o clique,
    menos a entrega de ontem a amanhã. Só ripagem e otimização a iniciar; nunca task já em edição por alguém."""
    if not preferences()['preparar_ao_chegar']:
        return []
    now = time.time() if now is None else now
    with LOCK:
        if now - _SQUAD_AUTO['at'] < SQUAD_AUTO_EVERY_S:
            return []
        _SQUAD_AUTO['at'] = now
    from .squad import SquadError
    try:
        inbox = squad_inbox()['demandas']
    except (SquadError, OSError, ValueError, KeyError):
        return []
    startable = lambda t: t.get('tipo_trabalho') in ('ripagem', 'otimizacao') and t.get('status') == 'a_iniciar'
    with LOCK:
        local = _read(_squad_file(), {})
        first = 'vistas' not in local
        seen = set(local.get('vistas') or [])
        ids = {str(t['id']) for t in inbox}
        hidden = set(local.get('dispensadas') or {})
        fresh = [t for t in inbox if str(t['id']) not in seen and not first]
        # Vistas: tudo na primeira leitura (histórico); depois, só o que nunca vai começar sozinho.
        # Task nova que ficou para a próxima leitura (limite de inícios) continua nova até começar.
        marked = ids if first else {str(t['id']) for t in fresh if not startable(t)}
        local['vistas'] = sorted(((seen | marked) & (ids | hidden)) | (hidden if first else set()))
        _write(_squad_file(), local)
    eligible = [t for t in inbox if startable(t) and (t in fresh or _due_soon({'prazo': t.get('prazo')}))]
    running = 0
    for did, demand in load().items():
        try:
            running += view(did, demand)['status'] in ('baixando', 'preparando', 'transcrevendo')
        except (OSError, ValueError):
            continue
    eligible.sort(key=lambda t: _deadline_key(t.get('prazo')))
    return [t['id'] for t in eligible[:max(0, min(AUTO_STARTS_PER_SYNC, MAX_RUNNING_STARTS - running))]]


def _mark_seen(task_id):
    with LOCK:
        local = _read(_squad_file(), {})
        if 'vistas' in local:
            local['vistas'] = sorted(set(local['vistas']) | {str(task_id)})
            _write(_squad_file(), local)


def squad_auto_start(task_ids, profile=None):
    """Prepara a task do Squad sem o clique: baixa, transcreve e adianta falas e leitura do vídeo."""
    for task_id in task_ids:
        try:
            start_squad(task_id, profile, preparo=True)
        except Exception:  # noqa: BLE001 - a task continua na caixa do Squad; tenta na próxima leitura
            continue
        _mark_seen(task_id)


def dismiss_squad(task_id, value=True, titulo=None):
    """Tira (ou devolve) uma task do Squad da tela inicial só neste computador. No Squad nada muda."""
    task_id = str(task_id or '').strip()
    if not task_id or len(task_id) > 100:
        raise ValueError('Task inválida.')
    with LOCK:
        local = _read(_squad_file(), {})
        hidden = local.get('dispensadas') or {}
        if value:
            hidden[task_id] = {'titulo': str(titulo or '')[:200], 'quando': _now()}
        else:
            hidden.pop(task_id, None)
            if 'vistas' in local:  # restaurada volta para a caixa e espera o clique
                local['vistas'] = sorted(set(local['vistas']) | {task_id})
        local['dispensadas'] = hidden
        _write(_squad_file(), local)
        imported = 'squad-' + task_id in load()
    if imported:
        # Já tinha começado (ex.: preparada sozinha): arquiva a VSL também, o que pausa o trabalho.
        archive('squad-' + task_id, value)
    return {'dispensadas': dismissed_squad()}


def dismissed_squad():
    hidden = _read(_squad_file(), {}).get('dispensadas') or {}
    return [{'id': tid, 'titulo': info.get('titulo') or 'Task do Squad', 'quando': info.get('quando')}
            for tid, info in sorted(hidden.items(), key=lambda kv: kv[1].get('quando') or '', reverse=True)]


def quality():
    """Indicadores do ciclo com a revisão nos projetos deste computador."""
    from . import automatico as AUTO, ciclo_revisao as CR, projetos as PROJ

    def delivered(out):
        return AUTO.load(out).get('estado') == 'concluido' or bool((_plan(out).get('entrega') or {}).get('xml'))
    return CR.summary(PROJ.all_projects(), delivered)


def _track_reviews(tasks):
    """Em segundo plano: guarda o status do Squad na demanda e registra cada pedido de alteração no projeto."""
    from . import ciclo_revisao as CR
    demands = load()
    for task in tasks:
        did = 'squad-' + str(task.get('id') or '')
        demand = demands.get(did)
        if not demand:
            continue
        try:
            if demand.get('squad_status') != task.get('status'):
                # Voltou da revisão pedindo ajustes: reaparece na tela inicial mesmo se estava arquivada.
                back = task.get('status') == 'em_ajustes' and demand.get('arquivada')
                update(did, squad_status=task.get('status'), **({'arquivada': False} if back else {}))
            out = project_dir(demand)
            if out:
                CR.record_return(out, task)
            follow_squad(did, task)
        except (OSError, ValueError):
            continue


def _squad_values(task):
    """O que a task do Squad diz hoje sobre o trabalho: tipo, produtos, tabela de preços e prazo."""
    from . import squad as S
    from .squad_fluxo import price_task
    setup = S.project_setup(task)
    return {'tipo_trabalho': task.get('task_type'), 'produto_novo': setup['produto_novo'],
            'produto_antigo': setup['produto_antigo'], 'oferta': price_task(setup.get('tabela')),
            'prazo': task.get('deadline')}


def follow_squad(did, task):
    """A task mudou no Squad depois de a VSL começar (ex.: virou otimização): a demanda local acompanha.

    Só o que mudou no Squad desde a última leitura é trazido; o que o editor corrigiu aqui e o Squad não mexeu
    continua. Ripagem que virou otimização é convertida: só os preços mudam e o trabalho segue sozinho."""
    if task.get('task_type') not in ('ripagem', 'otimizacao'):
        return
    with LOCK:
        demand = load().get(did)
        if not demand or demand.get('tipo_trabalho') not in ('ripagem', 'otimizacao'):
            return
        values = _squad_values(task)
        before = demand.get('squad_dados')
        edited = demand.get('editados') or {}
        changes = {}
        for key, value in values.items():
            if before is not None:
                moved = value != before.get(key)
            else:
                # Demanda anterior a esta leitura: compara com a local, sem desfazer o que o editor corrigiu.
                moved = value != demand.get(key) and (key not in edited or key in ('tipo_trabalho', 'oferta'))
            if moved and (value or key == 'produto_antigo'):
                changes[key] = value
        if changes.get('tipo_trabalho') == 'ripagem' and demand.get('otimizacao_detectada') and before is None:
            changes.pop('tipo_trabalho')  # o app viu que a VSL já fala do produto novo: continua só preços
        if 'oferta' in changes and before is None and changes.get('tipo_trabalho') != 'otimizacao':
            changes.pop('oferta')
        if changes.get('tipo_trabalho') == 'ripagem':
            changes['otimizacao_detectada'] = False
        if changes or before != values:
            demands = load()
            demands[did].update(changes, squad_dados=values, atualizado=_now())
            save(demands)
        demand = load()[did]
    if changes:
        try:
            from . import squad as S
            S.save_setup(task)
        except (OSError, ValueError, KeyError):
            pass
    if demand.get('tipo_trabalho') == 'otimizacao' and values['tipo_trabalho'] == 'otimizacao':
        convert_later(did)
    elif 'tipo_trabalho' in changes and project_dir(demand):
        # Otimização que virou ripagem já começada: as menções do produto precisam ser buscadas do zero.
        _block(did, 'squad', 'No Squad esta task virou ripagem. Clique em Recomeçar para buscar as menções do produto.')


SQUAD_FOLLOW_EVERY_S = 60
_FOLLOW = {'at': 0.0}


def follow_squad_tasks():
    """Relê as tasks do Squad das VSLs em andamento (no máximo a cada minuto, em segundo plano)."""
    with LOCK:
        if time.monotonic() - _FOLLOW['at'] < SQUAD_FOLLOW_EVERY_S:
            return
        _FOLLOW['at'] = time.monotonic()
        working = any(did.startswith('squad-') and d.get('tipo_trabalho') in ('ripagem', 'otimizacao') and not d.get('arquivada')
                      for did, d in load().items())
    if working:
        threading.Thread(target=_follow_now, daemon=True, name='squad-acompanhar').start()


def _follow_now():
    from . import squad as S
    try:
        _track_reviews(S.demands()['tasks'])
    except Exception:  # noqa: BLE001 - sem conexão com o Squad: tenta na próxima leitura
        pass


_CONVERTING = set()


def convert_later(did):
    """Converte em segundo plano: espera o que estiver rodando no projeto parar antes de mexer nos arquivos."""
    demand = load().get(did) or {}
    out = project_dir(demand)
    if not out:
        return  # ainda transcrevendo: ao terminar, a transcrição já segue como otimização
    from . import automatico as AUTO, otimizacao as OT
    if OT.active(out) or not AUTO.load(out):
        return
    with LOCK:
        if did in _CONVERTING:
            return
        _CONVERTING.add(did)
    threading.Thread(target=_convert, args=(did, out), daemon=True, name=f'otimizacao-{did}').start()


def _convert(did, out, wait_s=120):
    try:
        to_prices(did, out, wait_s)
    except Exception:  # noqa: BLE001 - a próxima leitura do Squad tenta de novo
        pass
    finally:
        with LOCK:
            _CONVERTING.discard(did)


CONVERTED_MESSAGE = 'No Squad esta task virou otimização: só os preços e kits mudam.'


def to_prices(did, out, wait_s=0):
    """Transforma a ripagem já começada em otimização de preços, guardando o que tinha sido feito."""
    from . import automatico as AUTO, nome_produto as NP, otimizacao as OT, trocas as T
    out = Path(out)
    state = AUTO.load(out)
    if not state or OT.active(out):
        return False
    if state.get('estado') == 'concluido' or (_plan(out).get('entrega') or {}).get('xml'):
        _block(did, 'squad', 'No Squad esta task virou otimização depois da entrega. Clique em Recomeçar para refazer só os preços.')
        return False
    was_running = bool(AUTO.active(out))
    if was_running:
        AUTO.pause(out)
    deadline = time.time() + wait_s
    while AUTO.jobs_for(out):
        if time.time() >= deadline:
            return False
        time.sleep(1)
    demand = load().get(did) or {}
    product = demand.get('produto_novo') or state.get('produto') or 'Otimização de preços'
    backup = out / 'trocas' / '_antes_da_otimizacao'
    with T.LOCK:
        state = AUTO.load(out)
        # Falas, ofertas e takes da ripagem saem do caminho (guardados): a otimização monta tudo de novo.
        for file, kept in ((T.plan_path(out), 'plano.json'), (out / 'trocas' / 'ofertas.json', 'ofertas.json'),
                           (out / 'precos_TROCA.json', 'precos_TROCA.json'),
                           (out / 'trocas' / 'visuais' / 'plano.json', 'visuais_plano.json')):
            if file.exists():
                backup.mkdir(parents=True, exist_ok=True)
                file.replace(backup / kept)
        config = dict(state.get('config') or {}, pasta='', demanda=demand.get('oferta') or (state.get('config') or {}).get('demanda', ''))
        config['forma'] = {'ativo': False}
        for key in ('falhas_voz', 'entrega', 'repetir_fala', 'aguardando_nome'):
            state.pop(key, None)
        resume = not state.get('pausa_manual') and not demand.get('arquivada') and not demand.get('pausa_manual')
        state.update(config=config, fase='textos', textos=False, estado='pausado')
        T.write(AUTO.path(out), state)
    NP.to_prices(out, product, {'esteira': did})
    update(did, bloqueio=None)
    with T.LOCK:
        state = AUTO.load(out)
        state['mensagem'] = CONVERTED_MESSAGE + (' Continuando sozinho.' if resume else ' Clique em Continuar para seguir.')
        T.write(AUTO.path(out), state)
    if resume:
        try:
            AUTO.submit(out)
        except ValueError:
            pass
    return True


def start_squad(task_id, profile=None, preparo=False):
    """Converte os dados da task em uma demanda local estável antes de iniciar.

    preparo=True: veio da opção 'Preparar sozinho'. Transcreve dentro dos limites e para antes das vozes."""
    from . import squad as S, squad_fluxo as SF
    row, people = S.raw(task_id)
    did = 'squad-' + row['id']
    kind = row.get('task_type')
    if kind not in ('ripagem', 'otimizacao', 'ml'):
        raise ValueError('A task precisa indicar ripagem, otimização ou ML.')
    setup, identity = S.project_setup(row), SF.identity(row, people)
    with LOCK:
        existing = load().get(did)
        if not existing:
            fields = {'titulo': row.get('name'), 'produto_novo': setup['produto_novo'],
                      'produto_antigo': setup['produto_antigo'], 'link da vsl': S.material_url(row),
                      'prazo': row.get('deadline'), 'numero da vsl': row.get('vsl_number'),
                      'copy': identity['copy'], 'modo de uso': row.get('modo_uso'),
                      'description': row.get('creation_obs') or ''}
            if kind != 'ml':
                S.save_setup(row)
            add(fields, 'squad', did)
            update(did, squad_identidade=identity, tipo_trabalho=kind, iniciado_epoch=time.time(), squad_dados=_squad_values(row),
                   **({'preparo_automatico': True} if preparo else {}))
            if kind == 'ml':
                update(did, ml_task={'ml_cut': row.get('ml_cut'), 'name': row.get('name')})
            else:
                from .squad_fluxo import price_task
                offer = price_task(setup.get('tabela'))
                if offer:
                    set_fields(did, {'oferta': offer})
    if kind == 'ml':
        return _public(start_ml(did, row, people))
    return _public(open_demand(did, profile=profile))


def start_ml(did, row=None, people=None, cuts=None):
    from . import demandas as D, ml_core as M, squad as S, squad_fluxo as SF
    with LOCK:
        demand = load().get(did)
        if not demand or demand.get('tipo_trabalho') != 'ml':
            raise ValueError('Demanda de microlead não encontrada.')
        previous = M.JOBS.get(demand.get('ml_job'))
        if previous and previous.status in ('na_fila', 'executando', 'concluido'):
            return view(did, demand)
        if row is None:
            row, people = S.raw(demand['squad_identidade']['id'])
        saved = demand.get('ml_task') or {}
        edited = cuts if isinstance(cuts, dict) else saved.get('ml_cut')
        if isinstance(edited, dict):
            original = row.get('ml_cut') or {}
            row = dict(row, ml_cut={key: {**(original.get(key) or {}),
                                         **{field: str((edited.get(key) or {}).get(field, '')).strip()[:20]
                                            for field in ('from', 'to')}}
                                     for key in ('start', 'end')})
        update(did, ml_task={'ml_cut': row.get('ml_cut'), 'name': row.get('name')})
        files = {k: v for k, v in (demand.get('ml_arquivos') or {}).items() if v and Path(v).is_file()}
        try:
            plan = SF.ml_plan(row, people, {'entrega': 'ambos', 'arquivos': files})
            job = D.submit(plan)
        except ValueError as error:
            return _block(did, 'ml', str(error))
        update(did, ml_job=job.id, bloqueio=None)
        return view(did)


def ml_view(demand, info):
    from . import ml_core as M
    job = M.JOBS.get(demand.get('ml_job'))
    cut = (demand.get('ml_task') or {}).get('ml_cut') or {}
    files = demand.get('ml_arquivos') or {}
    # Os dois vídeos da ML: link da task (para abrir no navegador) e o arquivo escolhido aqui, se houver.
    videos = [{'papel': role, 'rotulo': label, 'link': str((cut.get(side) or {}).get('link') or ''),
               'arquivo': ((demand.get('ml_nomes') or {}).get(role) or Path(files[role]).name)
               if files.get(role) and Path(files[role]).is_file() else ''}
              for role, side, label in (('inicio', 'start', 'Vídeo da abertura (ML)'), ('fim', 'end', 'VSL base'))]
    base = info | {'etapas': [], 'progresso': 0, 'ml_cortes': cut or None, 'ml_videos': videos}
    if job and job.status in ('na_fila', 'executando'):
        return base | {'status': 'processando', 'mensagem': job.step, 'progresso': round(100 * job.pct),
                       'acao': None}
    if job and job.status == 'concluido':
        result = (job.result or {}).get('versoes') or []
        return base | {'status': 'concluida', 'mensagem': 'Microlead pronta.', 'progresso': 100,
                       'ml_entrega': [{k: row[k] for k in ('arquivo', 'xml', 'aviso_pitch', 'erro_validacao') if row.get(k)}
                                      for row in result], 'acao': {'tipo': 'salvar-ml', 'rotulo': 'Salvar vídeo'}}
    error = (demand.get('bloqueio') or {}).get('mensagem') or (job.error if job else '')
    chosen = [v['rotulo'] for v in videos if v['arquivo']]
    idle = ('Vídeo escolhido: ' + ' e '.join(chosen) + '. Confira os trechos e clique em Montar microlead.' if chosen
            else 'Monte a microlead com os trechos da task.')
    return base | {'status': 'pendencia' if error else 'nova', 'mensagem': error or idle,
                   'acao': {'tipo': 'montar-ml', 'rotulo': 'Montar microlead'}}


def set_fields(did, values):
    allowed = {'produto_novo', 'produto_antigo', 'vsl_url', 'video_local', 'oferta', 'modo_uso', 'titulo', 'prazo', 'squad', 'demanda',
               'troca_uso', 'forma_origem', 'forma_destino', 'uso_novo', 'speakers'}
    if not isinstance(values, dict) or not values or any(k not in allowed for k in values):
        raise ValueError('Informe somente os dados da demanda.')
    clean = {k: re.sub(r'\s+', ' ', str(v or '')).strip()[:1000 if k == 'uso_novo' else 400] for k, v in values.items()}
    usage = _usage_answer(clean) if 'troca_uso' in clean else {}
    if not usage and any(k in clean for k in ('forma_origem', 'forma_destino', 'uso_novo')):
        raise ValueError('Responda em que forma é o produto novo.')
    if 'vsl_url' in clean and clean['vsl_url'] and not URL.fullmatch(clean['vsl_url']):
        raise ValueError('Cole o link completo da VSL.')
    if 'video_local' in clean and clean['video_local'] and not Path(clean['video_local']).is_absolute():
        raise ValueError('Informe o caminho completo do vídeo.')
    with LOCK:
        current = load().get(did)
        if not current:
            raise ValueError('Demanda não encontrada.')
        edited = dict(current.get('editados') or {}, **{k: True for k in clean}, **{k: True for k in usage})
        if 'modo_uso' in clean:
            clean['forma'] = form_change(clean['modo_uso'])
            clean['troca_uso'] = 'sim' if clean['forma'] else current.get('troca_uso')
        saved = update(did, **clean, **usage, editados=edited, bloqueio=None)
        if usage.get('troca_uso') == 'auto' and saved.get('produto_novo'):
            # Respondida uma vez: as próximas VSLs deste produto, de qualquer editor, não perguntam.
            from . import fichas as FI
            try:
                if not product_form(saved['produto_novo']):
                    FI.save(saved['produto_novo'], {'forma': usage['forma']['destino'], 'uso_novo': usage['uso_novo']})
            except (OSError, ValueError):
                pass
        return saved


def archive(did, value=True):
    """Tira a demanda da tela inicial. Se ela estava andando sozinha, pausa: arquivada não gasta créditos."""
    demand = update(did, arquivada=bool(value))
    out = project_dir(demand) if value else None
    if out:
        from . import automatico as AUTO
        try:
            AUTO.hold(out)
        except (OSError, ValueError):
            pass
    return demand


_SYNC = {'at': 0.0, 'erro': ''}


def sync_sources(force=False):
    """Lê a pasta compartilhada e o feed do squad. Rápido: arquivos sem mudança não são relidos."""
    if not force and time.monotonic() - _SYNC['at'] < 20:
        return _SYNC['erro']
    _SYNC['at'] = time.monotonic()
    follow_squad_tasks()
    prefs = preferences()
    errors = []
    folder = prefs['pasta_demandas']
    # Na primeira leitura de uma pasta ou endereço, o que já estava lá é histórico: aparece em Novas e
    # só começa com um clique. Demandas que chegam depois começam sozinhas (auto=True).
    seen_sources = _read(ROOT / 'fontes.json', {})
    if folder:
        root = Path(folder)
        if not root.is_dir():
            errors.append('A pasta de demandas do squad não foi encontrada.')
        else:
            known = load()
            first = seen_sources.get('pasta') != str(root)
            for file in sorted(root.iterdir())[:500]:
                if file.suffix.lower() not in TEXT_SOURCES or file.name.startswith('.') or not file.is_file():
                    continue
                did = 'p' + _digest(str(file.resolve()))
                try:
                    stamp = file.stat().st_mtime_ns
                    if known.get(did, {}).get('fonte_mtime') == stamp:
                        continue
                    if file.stat().st_size > 200_000:
                        continue
                    content = file.read_text(encoding='utf-8', errors='replace')
                    record = add(json.loads(content) if file.suffix.lower() == '.json' else content, 'pasta', did)
                    if not record.get('titulo') or record['titulo'] == record.get('demanda'):
                        record = update(did, titulo=record.get('titulo') or file.stem)
                    update(did, fonte_mtime=stamp, arquivo_demanda=str(file), **({} if did in known else {'auto': not first}))
                except (OSError, ValueError):
                    continue
            seen_sources['pasta'] = str(root)
    url = prefs['feed_url']
    if url:
        try:
            import requests
            response = requests.get(url, timeout=(5, 10), headers={'Accept': 'application/json', 'User-Agent': 'RipagemMaker'})
            response.raise_for_status()
            rows = response.json()
            rows = rows.get('demandas') or rows.get('tasks') or rows.get('items') if isinstance(rows, dict) else rows
            known, first = load(), seen_sources.get('feed') != url
            for row in (rows or [])[:500]:
                if not isinstance(row, dict):
                    continue
                key = str(row.get('id') or row.get('codigo') or row.get('demanda') or '')
                did = 'f' + _digest(url, key or json.dumps(row, sort_keys=True))
                try:
                    add(row, 'feed', did)
                    if did not in known:
                        update(did, auto=not first)
                except ValueError:
                    continue
            seen_sources['feed'] = url
        except Exception:  # noqa: BLE001 - feed opcional não pode derrubar a tela
            errors.append('Não foi possível ler o endereço de demandas do squad.')
    try:
        _write(ROOT / 'fontes.json', seen_sources)
    except OSError:
        pass
    _SYNC['erro'] = ' '.join(errors)
    return _SYNC['erro']


def views():
    """Estado de cada demanda, calculado uma vez por consulta: a lista e o início automático usam o mesmo.
    Uma demanda com arquivo danificado fica com o erro no lugar do estado e não esconde as outras."""
    found = {}
    for did, demand in load().items():
        try:
            found[did] = view(did, demand)
        except Exception as error:  # noqa: BLE001
            found[did] = error
    return found


def auto_candidates(states=None):
    """Demandas que chegaram pela pasta ou pelo endereço do squad e ainda não começaram."""
    prefs = preferences()
    if not prefs['iniciar_automaticamente']:
        return []
    states = views() if states is None else states
    demands = load()
    running = 0
    waiting = []
    root = AT.roots(demands)
    for did, demand in demands.items():
        if demand.get('arquivada'):
            continue
        state = states.get(did)
        if state is None or isinstance(state, Exception):
            continue
        status = state['status']
        if status in ('baixando', 'preparando', 'transcrevendo'):
            running += 1
        elif status == 'nova' and not demand.get('bloqueio') and (demand.get('auto') or _due_soon(demand)) \
                and not AT.newer_exists(did, demands, root):
            waiting.append(did)
    # A entrega mais próxima começa primeiro.
    waiting.sort(key=lambda did: _deadline_key(demands[did].get('prazo')))
    return waiting[:max(0, min(AUTO_STARTS_PER_SYNC, MAX_RUNNING_STARTS - running))]


def _due_soon(demand):
    """Prazo entre ontem e amanhã: mesmo vinda da primeira leitura da pasta, não é histórico, é o trabalho do dia."""
    days = deadline_days(demand.get('prazo'))
    return days is not None and -1 <= days <= 1


def auto_start(ids, profile=None):
    """Começa sozinho: lê a task, baixa a VSL e transcreve (ou para numa pendência que só o editor resolve)."""
    for did in ids:
        try:
            open_demand(did, profile=profile)
        except (OSError, ValueError, RuntimeError) as error:
            try:
                update(did, bloqueio={'tipo': 'erro', 'mensagem': str(error)[:300]})
            except ValueError:
                pass


# ------------------------------------------------------------------ consumo
def _month():
    return datetime.now().strftime('%Y-%m')


def usage():
    data = _read(_usage_file(), {})
    return float(data.get(_month(), 0) or 0)


def record_usage(minutes):
    with LOCK:
        data = _read(_usage_file(), {})
        data[_month()] = round(float(data.get(_month(), 0) or 0) + max(0.0, float(minutes)), 2)
        _write(_usage_file(), data)


def check_limits(minutes, prefs=None):
    prefs = prefs or preferences()
    per_video = prefs['limite_minutos_video']
    if per_video and minutes > per_video:
        return f'O vídeo tem {minutes:.0f} min e o limite por vídeo é {per_video:.0f} min. Ajuste o limite em Ajustes → Automação.'
    monthly = prefs['limite_minutos_mes']
    used = usage()
    if monthly and used + minutes > monthly:
        return f'Limite mensal de transcrição: {used:.0f} de {monthly:.0f} min usados. Este vídeo tem {minutes:.0f} min. Ajuste em Ajustes → Automação.'
    return ''


# ------------------------------------------------------------------ localizar vídeo e pasta de takes
def _words(text):
    return [w for w in re.findall(r'[a-z0-9]+', _norm(text)) if len(w) > 1]


def _media_files(folder, max_depth=3, max_entries=20000, max_seconds=4.0):
    """Vídeos da pasta de VSLs, com limite de profundidade, de itens e de tempo: pasta do Drive ou da rede não trava o app."""
    import os
    found, seen, start = [], 0, time.monotonic()
    base = Path(folder)
    for current, dirs, names in os.walk(base, onerror=lambda _e: None):
        depth = len(Path(current).relative_to(base).parts)
        dirs[:] = [] if depth >= max_depth else [d for d in dirs if not d.startswith('.')]
        for name in names:
            seen += 1
            if not name.startswith('.') and Path(name).suffix.lower() in MEDIA:
                found.append(Path(current) / name)
        if seen >= max_entries or len(found) >= 5000 or time.monotonic() - start > max_seconds:
            break
    return found


def find_video(demand, prefs=None):
    """Caminho informado na task ou arquivo da pasta de VSLs cujo nome contém o código ou o título da demanda."""
    local = demand.get('video_local')
    if local and Path(local).is_file():
        return Path(local)
    prefs = prefs or preferences()
    folder = prefs['pasta_vsls']
    if not folder or not Path(folder).is_dir():
        return None
    keys = [k for k in (demand.get('demanda'), demand.get('titulo')) if k]
    if not keys:
        return None
    best, score = None, 0
    files = _media_files(folder)
    for file in files:
        name = _norm(file.stem)
        for index, key in enumerate(keys):
            words = _words(key)
            if not words:
                continue
            if index == 0 and _norm(key).strip('#') and re.search(r'(?<![a-z0-9])' + re.escape(_norm(key).strip('#')) + r'(?![a-z0-9])', name):
                current = 100
            else:
                hits = sum(1 for w in words if re.search(r'(?<![a-z0-9])' + re.escape(w) + r'(?![a-z0-9])', name))
                current = hits * 10 if hits == len(words) and len(words) >= 2 else 0
            if current > score:
                best, score = file, current
    return best


def find_takes(demand, prefs=None):
    """Subpasta da pasta raiz de takes com o nome do produto novo. Sem correspondência única, não escolhe."""
    prefs = prefs or preferences()
    root, product = prefs['pasta_takes'], _norm(demand.get('produto_novo'))
    if not root or not product or not Path(root).is_dir():
        return ''
    target = re.sub(r'[^a-z0-9]', '', product)
    # Pasta já escolhida para este produto por alguém da equipe: vale se existir com o mesmo nome aqui.
    from . import fichas as FI
    try:
        known = (FI.get(demand.get('produto_novo') or '') or {}).get('pasta_takes')
    except (OSError, ValueError):
        known = None
    if known and (Path(root) / known).is_dir():
        return str((Path(root) / known).resolve())
    matches = []
    try:
        for folder in Path(root).iterdir():
            if folder.is_dir() and not folder.name.startswith('.'):
                name = re.sub(r'[^a-z0-9]', '', _norm(folder.name))
                if target and (name == target or name.startswith(target) or target in name):
                    matches.append(folder)
    except OSError:
        return ''
    exact = [f for f in matches if re.sub(r'[^a-z0-9]', '', _norm(f.name)) == target]
    chosen = exact if exact else matches
    if len(chosen) == 1:
        return str(chosen[0].resolve())
    if chosen:
        return ''
    # Produto sem pasta própria (ainda sem takes gravados): usa a pasta de UGC/genéricos da raiz, se houver uma só.
    try:
        generic = [f for f in Path(root).iterdir() if f.is_dir() and re.fullmatch(r'(?:takes? )?(?:ugc|genericos?|gerais?|geral|apoio|depoimentos?)',
                                                                                     _norm(f.name).replace('_', ' ').strip())]
    except OSError:
        return ''
    return str(generic[0].resolve()) if len(generic) == 1 else ''


# ------------------------------------------------------------------ iniciar ou retomar
def automatic_config(demand, prefs):
    from . import formas as FORMS
    form = demand.get('forma') or {}
    if form.get('origem') and form.get('destino') and not (demand.get('uso_novo') or form.get('uso_novo')):
        # O modo de uso já respondido para este produto (ficha) vale para as próximas VSLs dele.
        from . import fichas as FI
        try:
            known = FI.usage_for(demand.get('produto_novo') or '', form.get('destino'))
        except (OSError, ValueError):
            known = {}
        form = dict(form, **{k: v for k, v in known.items() if not form.get(k)})
    try:
        form = FORMS.normalize({**form, 'ativo': True, 'uso_novo': str(demand.get('uso_novo') or form.get('uso_novo') or '')[:1000]}) if form.get('origem') and form.get('destino') else {'ativo': False}
    except ValueError:
        form = {'ativo': False}
    return {'fluxo_squad': bool(demand.get('squad_identidade')), 'pasta': demand.get('pasta_takes') or ('' if demand.get('tipo_trabalho') == 'otimizacao' else find_takes(demand, prefs)), 'demanda': demand.get('oferta', ''),
            'forma': form, 'vozes': dict(prefs['vozes']), 'autoriza': True,
            'forma_nova': (demand.get('forma') or {}).get('destino') or '', 'manter_uso': demand.get('troca_uso') == 'nao',
            'renderizar_video': prefs['renderizar_video'], 'pasta_opcional': True, 'confirmar_precos': prefs['confirmar_precos'],
            'escolher_vozes': prefs['escolher_vozes'],
            # Preparada sozinha: as vozes gastam créditos e esperam o editor, salvo se ele liberou tudo nos Ajustes.
            'aguardar_vozes': bool(demand.get('preparo_automatico') and not prefs['autoriza_consumo'] and not demand.get('autorizado'))}


def prices_only(demand):
    return demand.get('tipo_trabalho') == 'otimizacao' or (bool(demand.get('oferta')) and not demand.get('produto_novo'))


def reuse_candidate(did, video):
    """Projeto anterior com a transcrição deste mesmo vídeo, enquanto o editor ainda não decidiu se reaproveita."""
    demand = load().get(did) or {}
    if demand.get('reaproveitar') is not None:
        return None
    from . import projetos as PROJ
    try:
        found = PROJ.same_video(video, prices_only(demand), preferences().get('idioma') or '')
    except (OSError, ValueError):
        return None
    if found and demand.get('pasta') and found['pasta'] == demand['pasta']:
        return None
    return found


def reuse_message(found):
    day = (found.get('criado') or '')[:10]
    day = '/'.join(reversed(day.split('-'))) if day else ''
    return (f'Esta VSL já foi transcrita no projeto “{found["nome"]}”' + (f' ({day})' if day else '') +
            '. Reaproveitar a transcrição e a leitura da imagem? Textos, vozes, takes e XML são feitos de novo para esta demanda.')


def reusing(demand):
    choice = demand.get('reaproveitar') or {}
    return choice.get('caminho') if choice.get('usar') and choice.get('caminho') and Path(choice['caminho'], 'transcricao_bruta.json').is_file() else None


def form_conflict(demand):
    """A ficha da equipe diz uma forma e a demanda outra: (forma da ficha, forma da demanda) até o editor decidir."""
    destino = (demand.get('forma') or {}).get('destino')
    if not destino or demand.get('forma_conferida') == destino:
        return None
    from . import fichas as FI
    try:
        sheet = (FI.get(demand.get('produto_novo') or '') or {}).get('forma')
    except (OSError, ValueError):
        return None
    return (sheet, destino) if sheet and sheet != destino else None


def resolve_form_conflict(did, choice):
    """Dois botões: vale a forma da demanda (a ficha é corrigida) ou a da ficha (a troca de forma desta VSL muda)."""
    from . import fichas as FI
    with LOCK:
        demand = load().get(did)
        if not demand:
            raise ValueError('Demanda não encontrada.')
        conflict = form_conflict(demand)
        if not conflict:
            return update(did, bloqueio=None)
        sheet, destino = conflict
        if choice == 'demanda':
            FI.save(demand.get('produto_novo') or '', {'forma': destino})
            return update(did, forma_conferida=destino, bloqueio=None)
        if choice != 'ficha':
            raise ValueError('Escolha a forma do produto novo.')
        origem = (demand.get('forma') or {}).get('origem')
        form = {'origem': origem, 'destino': sheet} if origem and origem != sheet else {}
        edited = dict(demand.get('editados') or {}, forma=True)
        return update(did, forma=form, forma_conferida=sheet, editados=edited, bloqueio=None)


def _block(did, kind, message, **extra):
    before = ((load().get(did) or {}).get('bloqueio') or {}).get('tipo')
    update(did, bloqueio={'tipo': kind, 'mensagem': message, **extra})
    if before != kind:  # a mesma parada relida não conta de novo
        from . import telemetria
        telemetria.demand_stopped(did, kind)
    return view(did)


def open_demand(did, authorize=False, profile=None):
    """Um clique: cria ou retoma o projeto da demanda e dispara o próximo passo possível sozinho."""
    with LOCK:
        demand = load().get(did)
        if not demand:
            raise ValueError('Demanda não encontrada.')
        if demand.get('pausa_manual'):
            return view(did)
        if authorize:
            demand = update(did, autorizado=True, bloqueio=None if (demand.get('bloqueio') or {}).get('tipo') in ('autorizacao', 'iniciar') else demand.get('bloqueio'))
        current = view(did)
        if current['status'] in ('transcrevendo', 'baixando', 'preparando', 'processando', 'concluida') or demand.get('pasta') and current.get('pasta_existe'):
            _resume_if_possible(current)
            return view(did)
        prefs = preferences()
        missing = missing_fields(demand)
        if missing:
            guess = product_suggestion(demand, prefs)
            missing = [m | ({'sugestao': guess} if m['campo'] == 'produto_novo' and guess else {}) for m in missing]
            # Baixar não depende do produto: a VSL já desce enquanto o editor responde.
            if demand.get('vsl_url') and not find_video(demand, prefs) and current['status'] not in ('baixando', 'preparando'):
                start_prepare(did, url=demand['vsl_url'], profile=profile)
            fields = [m['campo'] for m in missing]
            return _block(did, 'dados', 'Qual é o produto novo desta VSL?' if fields == ['produto_novo'] else USAGE_QUESTION if fields == ['troca_uso']
                          else 'Antes de começar, responda as perguntas abaixo.' if 'troca_uso' in fields
                          else 'Falta ' + ', '.join(m['rotulo'].lower() for m in missing) + ' na demanda.', campos=missing)
        conflict = form_conflict(demand)
        if conflict:
            sheet, destino = conflict
            return _block(did, 'ficha-forma', f"A ficha de {demand.get('produto_novo')} diz {_form_label(sheet)}, mas a demanda diz "
                          f"{_form_label(destino)}. Qual é a forma do produto novo nesta VSL?", ficha=sheet, demanda=destino)
        if not prefs['iniciar_automaticamente'] and not (authorize or demand.get('autorizado') or _preparing(demand, prefs)):
            return _block(did, 'iniciar', 'A automação está configurada para começar só quando você pedir.')
        video = find_video(demand, prefs)
        if not may_spend(demand, prefs):
            # Baixar não gasta créditos: a VSL já desce enquanto o editor autoriza a transcrição.
            if not video and demand.get('vsl_url'):
                start_prepare(did, url=demand['vsl_url'], profile=profile)
            return _block(did, 'autorizacao', AUTH_MESSAGE)
        if video:
            try:
                from . import trocas as T
                limit = check_limits(T.probe(video)['duration'] / 60, prefs)
            except (OSError, ValueError, KeyError) as error:
                return _block(did, 'video', 'Não consegui ler o vídeo da VSL (' + str(error)[:160] + '). Selecione outro arquivo.')
            reuse = reuse_candidate(did, video)
            if reuse:
                return _block(did, 'reaproveitar', reuse_message(reuse), projeto=reuse)
            if limit and not reusing(demand):
                return _block(did, 'limite', limit)
            return start_prepare(did, video=video, profile=profile)
        if demand.get('vsl_url'):
            return start_prepare(did, url=demand['vsl_url'], profile=profile)
        return _block(did, 'video', 'Não encontrei o vídeo original desta VSL.')


AUTH_MESSAGE = ('Autorize o uso de créditos para começar. A transcrição usa o AssemblyAI e as vozes usam o serviço '
                'configurado em Ajustes.')


def may_spend(demand, prefs=None):
    prefs = prefs or preferences()
    return bool(prefs['autoriza_consumo'] or demand.get('autorizado') or _preparing(demand, prefs))


def _preparing(demand, prefs):
    """Task que chegou com 'Preparar sozinho' ligado: a transcrição vale como autorizada (dentro dos limites)."""
    return bool(prefs['preparar_ao_chegar'] and demand.get('preparo_automatico'))


def product_suggestion(demand, prefs=None):
    """Produto que o app já conhece (pasta de takes ou outra demanda) citado no título ou no texto da task. Só um: senão, nenhum."""
    prefs = prefs or preferences()
    text = ' ' + re.sub(r'[^a-z0-9]+', ' ', _norm(URL.sub(' ', ' '.join([demand.get('titulo', ''), demand.get('texto', '')])))) + ' '
    known = set()
    root = prefs.get('pasta_takes')
    try:
        if root and Path(root).is_dir():
            known.update(f.name for f in Path(root).iterdir() if f.is_dir() and not f.name.startswith('.'))
    except OSError:
        pass
    known.update(d.get('produto_novo', '') for d in load().values())
    known.update(d.get('produto_antigo', '') for d in load().values())
    found = {}
    for name in known:
        key = re.sub(r'[^a-z0-9]+', ' ', _norm(name)).strip()
        if len(key) >= 3 and not re.fullmatch(r'(?:takes? )?(?:ugc|genericos?|gerais?|geral|apoio|depoimentos?)', key) and ' ' + key + ' ' in text:
            found.setdefault(key, name.strip())
    # Um nome que contém outro ("Golden Brain Pro" e "Golden Brain") fica com o mais longo.
    keys = [k for k in found if not any(k != o and k in o for o in found)]
    return found[keys[0]] if len(keys) == 1 else ''


def _ready(demand):
    return not demand.get('pausa_manual') and may_spend(demand) and not missing_fields(demand)


def _resume_if_possible(state):
    """Projeto pausado sem pendência humana (app fechado no meio): continua sozinho."""
    out = state.get('_out')
    if not out or state['status'] != 'revisao' or not state.get('retomavel'):
        return
    from . import automatico as AUTO
    try:
        AUTO.submit(out)
    except ValueError:
        pass


def start_prepare(did, video=None, url=None, profile=None):
    """Cópia ou download do vídeo numa fila própria: a tela responde na hora e não espera renders de outros projetos."""
    from . import ml_core as M

    def run(job, demanda=None):
        if url:
            vid = download_video(job, url)
            meta = M.read_meta(vid) or {}
            try:
                source = M.vdir(vid) / meta.get('arquivo', 'original.mp4')
                reuse = reuse_candidate(did, source)
                if _ready(load().get(did) or {}) and not reuse:
                    start_from_file(did, source, copy=False, profile=profile, job=job)
                else:
                    # Sem autorização ou sem o produto novo ainda: o vídeo fica guardado e a transcrição começa
                    # quando o editor responder.
                    keep = ROOT / 'videos' / (did + (source.suffix.lower() or '.mp4'))
                    keep.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(source), str(keep))
                    demand = load().get(did) or {}
                    update(did, video_local=str(keep), editados=dict(demand.get('editados') or {}, video_local=True))
                    if reuse:
                        # Mesma VSL já transcrita em outro projeto: o editor decide antes de gastar outra transcrição.
                        _block(did, 'reaproveitar', reuse_message(reuse), projeto=reuse)
                    elif _ready(load().get(did) or {}):
                        start_from_file(did, keep, copy=True, profile=profile, job=job)
            finally:
                shutil.rmtree(M.vdir(vid), ignore_errors=True)
        else:
            job.step = 'Copiando o vídeo da VSL para o projeto'
            # Cópia: o original do editor (ou o enviado pela tela) fica intacto até a transcrição terminar.
            start_from_file(did, video, copy=True, profile=profile, job=job)
        return {'demanda': did}

    title = 'Baixando a VSL da demanda' if url else 'Preparando o vídeo da VSL'
    update(did, transcricao_job=None, bloqueio=None)
    job = M.submit('esteira_preparar', title, run, 'esteira', dedupe_key='esteira:' + did, demanda=did)
    update(did, preparo_job=job.id)
    return view(did)


def download_video(job, url):
    """Drive, link direto e HLS pelo baixador do app; Dropbox vira link direto; páginas de player pelo yt-dlp."""
    from urllib.parse import urlparse, urlencode, parse_qsl, urlunparse
    from . import demandas as D, ml_core as M
    parts = urlparse(url)
    if (parts.hostname or '').endswith('dropbox.com'):
        query = dict(parse_qsl(parts.query))
        query.pop('dl', None)
        url = urlunparse(parts._replace(query=urlencode({**query, 'dl': '1'})))
    try:
        return D.download(job, url, 'vídeo da VSL')
    except ValueError as error:
        if 'HTML' not in str(error) or 'drive.google.com' in url:
            raise
        try:
            import yt_dlp
        except ImportError:
            raise error from None
    D.check_url(url)
    job.step = 'Procurando o vídeo na página do link'
    vid = uuid.uuid4().hex[:10]
    folder = M.vdir(vid)
    folder.mkdir(parents=True)
    options = {'quiet': True, 'no_warnings': True, 'noprogress': True, 'noplaylist': True,
               'outtmpl': str(folder / 'original.%(ext)s'), 'format': 'bv*+ba/b', 'merge_output_format': 'mp4',
               'ffmpeg_location': str(Path(M.FFMPEG).parent) if Path(M.FFMPEG).is_absolute() else None}

    def progress(info):
        if job.cancel:
            raise M.Cancelled()
        total = info.get('total_bytes') or info.get('total_bytes_estimate')
        if total and info.get('downloaded_bytes'):
            job.pct = min(.99, info['downloaded_bytes'] / total)
            job.step = f'Baixando a VSL · {round(job.pct * 100)}%'
    try:
        with yt_dlp.YoutubeDL({k: v for k, v in options.items() if v is not None} | {'progress_hooks': [progress]}) as y:
            y.download([url])
        files = sorted(p for p in folder.iterdir() if p.suffix.lower() in MEDIA)
        if not files:
            raise ValueError('O link não tem um vídeo que o app consiga baixar. Envie o arquivo da VSL.')
        info = M.probe(files[0])
        M.write_meta(vid, id=vid, nome=f'Download {vid}', arquivo=files[0].name, criado=M.now(), status='importado', probe=info, confirmado={})
        return vid
    except M.Cancelled:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    except Exception:  # noqa: BLE001 - qualquer falha do yt-dlp vira pendência clara
        shutil.rmtree(folder, ignore_errors=True)
        raise ValueError('O link da VSL abre uma página, não o vídeo. Libere o download do arquivo ou envie o vídeo.') from None


def start_from_file(did, source, copy=True, profile=None, job=None, name=None):
    """Prepara o arquivo e chama a mesma transcrição do fluxo manual, já com o modo automático."""
    from . import automatico as AUTO, identidade_entrega as ID, trocas as T
    if STARTER is None or UPLOADS is None:
        raise RuntimeError('O processamento local ainda está iniciando. Tente novamente em instantes.')
    demand = load()[did]
    prefs = preferences()
    source = Path(source)
    info = T.probe(source)
    if not info['video']:
        raise ValueError('O arquivo da VSL precisa ter vídeo e áudio.')
    minutes = info['duration'] / 60
    reuse = reusing(demand)
    limit = None if reuse else check_limits(minutes, prefs)
    if limit:
        raise ValueError(limit)
    UPLOADS.mkdir(parents=True, exist_ok=True)
    dest = UPLOADS / f'{uuid.uuid4().hex}{source.suffix.lower() or ".mp4"}'
    if copy:
        shutil.copy2(source, dest)
    else:
        shutil.move(str(source), str(dest))
    only_prices = prices_only(demand)
    config = automatic_config(demand, prefs)
    try:
        automatic = AUTO.validate(config, only_prices)
    except ValueError:
        dest.unlink(missing_ok=True)
        raise
    product = demand.get('produto_antigo') or ''
    prod = {'product': product or (demand['produto_novo'] if only_prices else ''), 'aliases': '',
            'novo': demand.get('produto_novo') or product, 'cut': True, 'auto_visual': True,
            'otimizacao': only_prices, 'precos_segunda_metade': only_prices, 'automatico': automatic, 'editor_profile': profile,
            'esteira': did, 'studio_started': demand.get('iniciado_epoch')}
    if reuse:
        prod['reaproveitar'] = reuse
    identity = demand.get('squad_identidade')
    if identity:
        prod.update(squad=identity['id'], squad_identidade=identity)
    if only_prices:
        prod['product'] = demand.get('produto_novo') or prod['product'] or 'Otimização de preços'
        prod['novo'] = prod['product']
    number = demand.get('numero_vsl') or ''
    try:
        prod['nomenclatura'] = ID.for_new_project({'numero_vsl': number if re.fullmatch(r'\d{1,3}', number) else '',
                                                   'copy': demand.get('copy', '')[:80],
                                                   'editor': (identity or {}).get('editor') or '',
                                                   'pitch_manual': (identity or {}).get('pitch') or ''}, profile)
    except ValueError:
        prod['nomenclatura'] = ID.for_new_project({}, profile)
    try:
        with LOCK:
            if (load().get(did) or {}).get('pausa_manual') or (job and job.cancel):
                if not copy:
                    keep = ROOT / 'videos' / (did + dest.suffix)
                    keep.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(dest), str(keep))
                    update(did, video_local=str(keep))
                else:
                    dest.unlink(missing_ok=True)
                from .ml_core import Cancelled
                raise Cancelled()
            speakers = expected_speakers(demand)
            jid = STARTER(dest, name or source.name, prefs['idioma'], prod, **({'speakers': speakers} if speakers else {}))
            update(did, transcricao_job=jid, bloqueio=None, iniciada=_now(), duracao_minutos=round(minutes, 1),
                   video_origem=str(source) if copy else demand.get('vsl_url', ''))
    except (ValueError, RuntimeError, OSError):
        dest.unlink(missing_ok=True)
        raise
    if not reuse:
        record_usage(minutes)  # reaproveitada não gasta minutos de transcrição
    return view(did)


def _takes_folder(folder):
    from . import visuais as VIS
    folder = str(folder or '').strip()
    if not folder or not Path(folder).is_absolute() or not Path(folder).is_dir():
        raise ValueError('Escolha uma pasta de takes que exista neste computador.')
    if not VIS.inventory(folder):
        raise ValueError('A pasta dos takes está vazia ou não contém materiais compatíveis.')
    return str(Path(folder).resolve())


def _use_takes(out, folder):
    from . import automatico as AUTO, trocas as T
    with T.LOCK:
        state = AUTO.load(out)
        if state:
            state['config']['pasta'] = folder
            T.write(AUTO.path(out), state)
    try:
        AUTO.submit(out)
    except ValueError:
        pass


def provide_takes(did, folder):
    """Pendência de takes: guarda a pasta na demanda e retoma o modo automático."""
    demand = update(did, pasta_takes=_takes_folder(folder))
    from . import fichas as FI
    try:
        FI.remember_takes(demand.get('produto_novo') or '', demand['pasta_takes'])
    except (OSError, ValueError):
        pass
    out = project_dir(demand)
    if out:
        _use_takes(out, demand['pasta_takes'])
    return view(did)


def resume(did, profile=None):
    from . import automatico as AUTO
    with LOCK:
        demand = load().get(did)
        if not demand:
            raise ValueError('Demanda não encontrada.')
        out = project_dir(demand)
        if out:
            AUTO.release_voices(out)
            update(did, pausa_manual=False)
            return view(did)
        if demand.get('pausa_manual'):
            from . import ml_core as M
            prep = M.JOBS.get(demand.get('preparo_job'))
            if prep and prep.status in ('na_fila', 'executando'):
                raise ValueError('Aguarde a interrupção terminar antes de continuar.')
            update(did, pausa_manual=False)
        return open_demand(did, profile=profile)


def pause(did):
    from . import automatico as AUTO, ml_core as M
    with LOCK:
        demand = load().get(did)
        if not demand:
            raise ValueError('Demanda não encontrada.')
        out = project_dir(demand)
        if out:
            AUTO.pause(out)
        elif demand.get('tipo_trabalho') != 'ml':
            update(did, pausa_manual=True)
            prep = M.JOBS.get(demand.get('preparo_job'))
            if prep and prep.status in ('na_fila', 'executando'):
                M.cancel_job(prep.id)
        return view(did)


def initialize_transcribed(did, out, config, product, name_pending=False):
    from . import automatico as AUTO
    with LOCK:
        demand = load().get(did) or {}
        AUTO.initialize(out, config, product, paused=bool(demand.get('pausa_manual')), hold=bool(demand.get('arquivada')),
                        name_pending=name_pending)
        if demand:
            update(did, pasta=out.name)


# ------------------------------------------------------------------ estado
def resume_after_voice_key():
    """Chave de voz nova salva em Ajustes: retoma sozinho as VSLs que pararam por recusa da conta (chave, créditos)."""
    from . import automatico as AUTO, projetos as PROJ
    # VSL arquivada não volta a andar sozinha (nem pela lista de projetos, que inclui as da esteira).
    demands = load().values()
    folders = {project_dir(d) for d in demands if not d.get('arquivada')}
    try:
        folders |= {Path(p['caminho']) for p in PROJ.listing() if not PROJ.read_meta(Path(p['caminho'])).get('arquivado')}
    except (OSError, ValueError, KeyError):
        pass
    archived = {Path(out).resolve() for out in (project_dir(d) for d in demands if d.get('arquivada')) if out}
    folders = {out for out in folders if out and Path(out).resolve() not in archived}
    resumed = 0
    for out in folders:
        if not out:
            continue
        try:
            state = AUTO.load(out)
            stored = list((state.get('falhas_voz') or {}).values())
            stopped = state.get('estado') == 'pausado' and not state.get('pausa_manual') and (
                AUTO.account_error(state.get('mensagem')) or (stored and all(AUTO.account_error(e) for e in stored)))
            if stopped and not AUTO.active(out):
                AUTO.submit(out)
                resumed += 1
        except (OSError, ValueError):
            continue
    return resumed


def project_dir(demand):
    folder = demand.get('pasta')
    if not folder:
        return None
    try:
        out = STORAGE.job_folder(folder)
    except ValueError:
        return None
    return out if out.is_dir() else None


def _transcription(demand):
    jid = demand.get('transcricao_job')
    if not jid or TRANSCRIPTIONS is None:
        return None
    return TRANSCRIPTIONS.get(jid)


def _link_project(did, demand):
    """Quando a transcrição termina, a pasta criada passa a ser o projeto da demanda."""
    job = _transcription(demand)
    if job and job.get('status') == 'done' and job.get('folder') and not demand.get('pasta'):
        demand = update(did, pasta=job['folder'])
        try:
            from . import projetos as PROJ
            out = project_dir(demand)
            if out:
                PROJ.write_meta(out, demanda=did, demanda_codigo=demand.get('demanda', ''), squad=demand.get('squad', ''))
        except OSError:
            pass
    return demand


def _plan(out):
    try:
        data = json.loads((Path(out) / 'trocas' / 'plano.json').read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def stages(out, auto_state=None, detailed=False):
    """Etapas verificáveis a partir dos arquivos do projeto (nada é marcado sem evidência salva)."""
    out = Path(out)
    plan = _plan(out)
    rows = plan.get('itens') if isinstance(plan.get('itens'), list) else []
    rows = [r for r in rows if isinstance(r, dict)]
    approved = [r for r in rows if r.get('aprovado')]
    prices = bool(plan.get('somente_valores'))
    auto_state = auto_state or {}
    done = {'video': (out / 'transcricao_bruta.json').is_file() or any(out.glob('_fonte.*')),
            'transcricao': (out / 'transcricao_bruta.json').is_file()}
    done['produto_antigo'] = bool(plan.get('produto')) or prices
    done['produto_novo'] = bool(plan.get('produto_novo')) or prices
    speakers = plan.get('speakers')
    done['speakers'] = bool(speakers) and not any(r.get('speaker_pendente') or r.get('speaker') == 'A_CONFIRMAR' for r in approved)
    candidates = [r for r in rows if not r.get('mencao_descartada') and str(r.get('novo', '')).strip() != str(r.get('original', '')).strip()]
    done['mencoes'] = bool(rows)
    texts_ready = bool(approved) and not any(r.get('forma_pendente') and not r.get('forma_confirmada') for r in approved)
    done['textos'] = texts_ready and (auto_state.get('textos', True) is not False)
    with_audio = [r for r in approved if isinstance(r.get('audio'), dict) and r['audio'].get('fit') and (out / r['audio']['fit']).is_file()]
    done['falas'] = bool(approved) and len(with_audio) == len(approved) and all(r['audio'].get('aprovado') for r in with_audio)
    visual = _read(out / 'trocas' / 'visuais' / 'plano.json', {})
    done['takes'] = bool(visual.get('prepared') or visual.get('sem_takes'))
    delivery = plan.get('entrega') if isinstance(plan.get('entrega'), dict) else {}
    done['entrega'] = bool(delivery.get('xml') or (auto_state.get('entrega') and auto_state.get('estado') == 'concluido'))
    details = {
        'produto_antigo': plan.get('produto', '') if not prices else 'Somente preços e kits',
        'produto_novo': plan.get('produto_novo', '') if not prices else '',
        'speakers': ', '.join(map(str, speakers or [])) if isinstance(speakers, list) else '',
        'mencoes': f'{len(candidates)} fala(s) para trocar' if rows else '',
        'textos': f'{len(approved)} texto(s) adaptado(s)' if approved else '',
        'falas': f'{len(with_audio)} de {len(approved)} áudio(s)' if approved else '',
    }
    result = []
    for key, label, weight in STAGES:
        result.append({'chave': key, 'rotulo': label, 'peso': weight, 'feito': bool(done.get(key)), 'detalhe': details.get(key, '')})
    return result


def _progress(rows, partial=0.0):
    total = sum(r['peso'] for r in rows)
    value = sum(r['peso'] for r in rows if r['feito'])
    running = next((r for r in rows if not r['feito']), None)
    if running and partial:
        value += running['peso'] * max(0.0, min(1.0, partial))
    return round(100 * value / total) if total else 0


def _base_stages(video=False, transcribing_pct=None):
    rows = [{'chave': k, 'rotulo': l, 'peso': w, 'feito': False, 'detalhe': ''} for k, l, w in STAGES]
    rows[0]['feito'] = video
    return rows


def view(did, demand=None, *, detailed=False):
    state = _view(did, demand, detailed=detailed)
    if not did.startswith('squad-'):
        return state
    demand = load().get(did) or demand or {}  # _view pode ter acabado de ligar a pasta do projeto
    if squad_prevision_pending(did, demand, state):
        state['squad_previsao'] = {'task_id': did[len('squad-'):], 'troca_uso': usage_answer(demand)}
    return state


def squad_prevision_pending(did, demand, state):
    """Task do Squad: a previsão é enviada depois da transcrição, com as menções já contadas pelo app."""
    return (did.startswith('squad-') and demand.get('tipo_trabalho') in ('ripagem', 'otimizacao') and not demand.get('previsao_enviada')
            and bool(demand.get('pasta')) and bool(state.get('pasta_existe')))


def prevision_sent(task_id):
    """Chamado quando a previsão chega ao Squad (pela tela da VSL ou pela página do Squad)."""
    did = 'squad-' + str(task_id)
    with LOCK:
        if did in load():
            update(did, previsao_enviada=_now())


def _view(did, demand=None, *, detailed=False):
    demand = demand or load().get(did)
    if not demand:
        raise ValueError('Demanda não encontrada.')
    demand = _link_project(did, demand)
    info = {k: demand.get(k, '') for k in ('id', 'titulo', 'demanda', 'squad', 'produto_novo', 'produto_antigo', 'prazo',
                                            'oferta', 'modo_uso', 'instrucoes', 'vsl_url', 'video_local', 'origem', 'pasta', 'criado', 'atualizado')}
    info.update(arquivada=bool(demand.get('arquivada')), tipo='demanda',
                tipo_trabalho=demand.get('tipo_trabalho'), funil=(demand.get('squad_identidade') or {}).get('tarefa', {}).get('funnel'),
                duracao_minutos=demand.get('duracao_minutos'))
    if demand.get('tipo_trabalho') == 'ml':
        return ml_view(demand, info)
    out = project_dir(demand)
    info['pasta_existe'] = bool(out)
    block = demand.get('bloqueio')
    if out:
        state = info | project_state(out, detailed=detailed)
        from . import automatico as AUTO
        found = (AUTO.load(out) or {}).get('forma_automatica')
        prices = AUTO.load(out) or {}
        if prices.get('precos_iguais'):
            state['precos_conferidos'] = 'A VSL já vende pelos preços da task'
        elif prices.get('precos_confirmados'):
            count = prices['precos_confirmados']
            state['precos_conferidos'] = f'{count} fala{"s" if count > 1 else ""} conferida{"s" if count > 1 else ""} pelo app com a task'
        if prices.get('speakers_corrigidos'):
            from .quem_fala import summary
            state['speakers_conferidos'] = summary(prices['speakers_corrigidos'])
        if prices.get('vozes_escolhidas'):
            from .vozes_auto import summary
            state['vozes_conferidas'] = summary(prices['vozes_escolhidas'])
        if found:
            names = {o['valor']: o['rotulo'] for o in form_options()}
            state['modo_uso'] = f"{names[found['origem']]} → {names[found['destino']].lower()} (o app percebeu na VSL)"
        if demand.get('squad_status') == 'em_ajustes':
            from . import ciclo_revisao as CR
            back = CR.last_return(out)
            if back:
                state['retorno_revisao'] = {k: back[k] for k in ('nota', 'rotulos', 'alteracoes')}
        return state
    job = _transcription(demand)
    from . import ml_core as M
    prep = M.JOBS.get(demand.get('preparo_job') or '')
    if demand.get('pausa_manual'):
        stopping = bool(prep and prep.status in ('na_fila', 'executando'))
        transcribing = bool(job and job.get('status') == 'running')
        return info | {'status': 'revisao', 'mensagem': (
            'Pausa solicitada. A transcrição em andamento será salva antes de parar.'
            if transcribing else 'Interrompendo o preparo…' if stopping else 'Processamento interrompido. Continue quando quiser.'),
            'etapas': _base_stages(transcribing), 'progresso': 0,
            'acao': None if stopping else {'tipo': 'retomar', 'rotulo': 'Continuar processamento'}}
    if job and job.get('status') == 'running':
        rows = _base_stages(True)
        pct = float(job.get('pct') or 0) / 100
        return info | {'status': 'transcrevendo', 'mensagem': job.get('step') or 'Transcrevendo', 'etapas': rows,
                       'progresso': _progress(rows, pct), 'acao': {'tipo': 'pausar', 'rotulo': 'Parar após a transcrição'}}
    if job and job.get('status') == 'error':
        return info | {'status': 'erro', 'mensagem': job.get('step') or 'A transcrição falhou.', 'etapas': _base_stages(True),
                       'progresso': 5, 'acao': {'tipo': 'reiniciar', 'rotulo': 'Tentar novamente'}}
    if demand.get('transcricao_job') and not job and not demand.get('pasta'):
        block = block or {'tipo': 'interrompida', 'mensagem': 'A transcrição foi interrompida quando o app fechou.'}
    if prep and prep.status in ('na_fila', 'executando'):
        rows = _base_stages(False)
        downloading = prep.title.startswith('Baixando')
        waiting = (block or {}).get('tipo') == 'autorizacao' and not may_spend(demand)
        if (block or {}).get('tipo') == 'dados' and missing_fields(demand):
            return info | {'status': 'pendencia', 'mensagem': block.get('mensagem', ''), 'etapas': rows, 'progresso': round(5 * (prep.pct or 0)),
                           'acao': {'tipo': 'dados', 'rotulo': 'Continuar', 'campos': block.get('campos') or []},
                           'aviso': 'A VSL já está baixando. Responda e o app continua sozinho.',
                           'secundaria': {'tipo': 'pausar', 'rotulo': 'Interromper'}}
        return info | {'status': 'baixando' if downloading else 'preparando', 'mensagem': prep.step or prep.title, 'etapas': rows,
                       'progresso': round(5 * (prep.pct or 0)),
                       'acao': {'tipo': 'autorizar', 'rotulo': 'Autorizar transcrição'} if waiting else {'tipo': 'pausar', 'rotulo': 'Interromper'},
                       'secundaria': {'tipo': 'pausar', 'rotulo': 'Interromper'} if waiting else None,
                       'aviso': 'Enquanto a VSL baixa, autorize os créditos para a transcrição começar sozinha no fim do download.' if waiting else ''}
    if prep and prep.status == 'erro' and not demand.get('transcricao_job'):
        block = {'tipo': 'erro', 'mensagem': prep.error or 'Não foi possível preparar o vídeo da VSL.'}
    rows = _base_stages(bool(demand.get('video_local') and Path(demand['video_local']).is_file()))
    if block:
        action = {
            'dados': {'tipo': 'dados', 'rotulo': 'Continuar', 'campos': block.get('campos') or []},
            'autorizacao': {'tipo': 'autorizar', 'rotulo': 'Autorizar e iniciar'},
            'iniciar': {'tipo': 'autorizar', 'rotulo': 'Iniciar processamento'},
            'video': {'tipo': 'video', 'rotulo': 'Selecionar vídeo da VSL'},
            'limite': {'tipo': 'ajustes', 'rotulo': 'Ajustar limites'},
            'interrompida': {'tipo': 'reiniciar', 'rotulo': 'Retomar transcrição'},
            'reaproveitar': {'tipo': 'reaproveitar', 'rotulo': 'Reaproveitar'},
        }.get(block.get('tipo'), {'tipo': 'reiniciar', 'rotulo': 'Tentar novamente'})
        if block.get('tipo') == 'reaproveitar':
            return info | {'status': 'pendencia', 'mensagem': block.get('mensagem', ''), 'etapas': rows, 'progresso': 0, 'acao': action,
                           'secundaria': {'tipo': 'transcrever-de-novo', 'rotulo': 'Transcrever de novo'}}
        if block.get('tipo') == 'erro':
            text = block.get('mensagem', '')
            if 'ID de voz' in text or 'Voice ID' in text:
                # As vozes da demanda vêm de Ajustes → Automação. Repetir sem corrigir dá o mesmo erro.
                return info | {'status': 'erro', 'mensagem': text, 'etapas': rows, 'progresso': 0,
                               'acao': {'tipo': 'ajustes', 'rotulo': 'Corrigir vozes em Ajustes'},
                               'secundaria': {'tipo': 'reiniciar', 'rotulo': 'Tentar novamente'}}
            return info | {'status': 'erro', 'mensagem': text, 'etapas': rows, 'progresso': 0, 'acao': action,
                           'secundaria': {'tipo': 'video', 'rotulo': 'Selecionar outro vídeo'}}
        if block.get('tipo') == 'ficha-forma':
            return info | {'status': 'pendencia', 'mensagem': block.get('mensagem', ''), 'etapas': rows, 'progresso': 0,
                           'acao': {'tipo': 'forma-demanda', 'rotulo': 'É ' + _form_label(block.get('demanda')) + ', como na demanda'},
                           'secundaria': {'tipo': 'forma-ficha', 'rotulo': 'É ' + _form_label(block.get('ficha')) + ', como na ficha'}}
        return info | {'status': 'pendencia', 'mensagem': block.get('mensagem', ''), 'etapas': rows, 'progresso': 0, 'acao': action}
    return info | {'status': 'nova', 'mensagem': 'Pronta para começar.', 'etapas': rows, 'progresso': 0,
                   'acao': {'tipo': 'abrir', 'rotulo': 'Começar'}}


FINAL_EXPORT = 'Exporte o vídeo final do Premiere na pasta "Exportações do Premiere" do projeto: o app confere sozinho.'


def _final_check(out):
    """Depois da entrega: o vídeo exportado na pasta do projeto é conferido sozinho (áudio, imagem e legenda)."""
    from . import exportacoes as EXP
    final = EXP.watch(out)
    state = final.get('estado')
    folder = {'tipo': 'abrir-exportacoes', 'rotulo': 'Abrir pasta de exportação'}
    if state == 'aguardando':
        return {'mensagem': 'Entrega pronta. ' + FINAL_EXPORT, 'conferencia_final': final, 'secundaria': folder}
    if state in ('recebendo', 'conferindo'):
        return {'mensagem': 'Conferindo o vídeo exportado: áudio, imagem e legenda.', 'conferencia_final': final}
    if state == 'aprovado':
        return {'mensagem': 'Vídeo final conferido, nenhum ponto encontrado. Pronta para enviar à revisão.', 'conferencia_final': final}
    if state == 'pontos':
        count = final.get('pontos', 0)
        return {'status': 'revisao', 'fase': 'entrega', 'retomavel': False, 'revisao': None, 'conferencia_final': final,
                'mensagem': f'A conferência do vídeo final achou {count} ponto{"s" if count != 1 else ""}. '
                            'Corrija no Premiere e exporte de novo na mesma pasta.',
                'acao': {'tipo': 'relatorio-final', 'rotulo': 'Ver pontos', 'arquivo': final.get('relatorio', '')},
                'secundaria': folder}
    if state == 'erro':
        return {'mensagem': 'Não consegui conferir o vídeo exportado. Exporte de novo na pasta "Exportações do Premiere".',
                'conferencia_final': final, 'secundaria': folder}
    return {}


def _form_label(form):
    from . import formas as F
    return (F.FORMS.get(form or '', {}).get('pt') or ('produto novo',))[0]


def set_new_usage(out, usage):
    """Modo de uso do produto novo, respondido uma vez: readapta todas as frases com ele e guarda na ficha."""
    from . import automatico as AUTO, fichas as FI, trocas as T
    usage = re.sub(r'\s+', ' ', str(usage or '')).strip()
    if not 5 <= len(usage) <= 500:
        raise ValueError('Escreva como se usa o produto novo (5 a 500 caracteres). Ex.: Chew two gummies a day.')
    plan = T.load(out)
    form = dict(plan.get('forma') or {})
    if not form.get('ativo'):
        raise ValueError('Esta VSL não troca o modo de uso.')
    form['uso_novo'] = usage
    plan = T.build(out, plan['produto'], plan.get('incluir_precos', False), form)
    with T.LOCK:
        state = AUTO.load(out)
        if state:
            state['config']['forma'] = plan['forma']
            T.write(AUTO.path(out), state)
    try:
        FI.from_form(plan.get('produto_novo') or plan['produto'], plan['forma'])
    except (OSError, ValueError):
        pass
    return plan


def _usage_issues(plan, row, text):
    """Mesmas checagens da confirmação no estúdio (resíduo e reescrita), para mostrar antes de confirmar."""
    from . import formas, trocas as T
    config = plan.get('forma') or {}
    if not config.get('ativo'):
        return []
    issues = list(T.form_residue(row, text, config))
    if not issues and not formas.kept(text, config):
        issue = formas.rewrite_issue(row['original'], text, config, current=row.get('base_novo'),
                                     offer_context=row.get('forma_oferta', False)) or formas.study_issue(text, config, row.get('forma_bloco'))
        if issue:
            issues.append(issue)
    return issues


_AUTO_RESUMED = set()


def _auto_retry(out, raw, auto, message):
    """O que o app pode repetir sozinho não vira botão: falha passageira com nova tentativa marcada
    e execução interrompida porque o app fechou. A tela mostra só que está continuando."""
    from . import automatico as AUTO
    if auto.get('estado') != 'pausado' or raw.get('pausa_manual'):
        return None
    if raw.get('falha_passageira') and raw.get('nova_tentativa_em'):
        started = AUTO.retry_due(out)
        return {'status': 'processando', 'mensagem': 'Continuando sozinho.' if started else message,
                'acao': None, 'secundaria': None, 'revisao': None}
    interrupted = message.startswith('A execução foi interrompida')
    if interrupted and str(out) not in _AUTO_RESUMED:
        # Uma vez por abertura do app: se parar de novo, a tela volta a oferecer "Continuar".
        _AUTO_RESUMED.add(str(out))
        try:
            AUTO.submit(out)
        except ValueError:
            return None
        return {'status': 'processando', 'mensagem': 'Continuando de onde parou.', 'acao': None, 'secundaria': None, 'revisao': None}
    return None


NAME_TITLE = 'Confirme o nome do produto antigo antes de o app buscar as frases.'


def _name_review(out, plan, raw, *, so_visual=False):
    """Cartão único 'Confirme o produto antigo' (mesmo desenho da tela manual)."""
    from . import automatico as AUTO, nome_produto as NP, projetos as PROJ
    suggestion = NP.public(out)
    new = (suggestion or {}).get('novo') or plan.get('produto_novo') or PROJ.read_meta(out).get('produto_novo', '')
    if suggestion:
        return suggestion | {'tipo': 'identificar', 'titulo': NAME_TITLE, 'confirmar_nome': True, 'novo': new}
    if AUTO.waiting_name(raw):
        # Sugestão perdida (arquivo apagado): o mesmo cartão, com o nome em branco.
        return {'tipo': 'identificar', 'titulo': NAME_TITLE, 'confirmar_nome': True, 'origem': 'detectado', 'nome': '',
                'grafias': [], 'opcoes': [], 'exemplos': [], 'novo': new}
    name = plan.get('produto') or (raw or {}).get('produto', '')
    spellings = NP.clean_spellings(plan.get('produto_aliases', ''), name)
    review = {'tipo': 'identificar', 'titulo': 'Confirme o nome do produto antigo para a busca na imagem.' if so_visual
              else 'Confira o nome do produto na VSL.', 'nome': name, 'origem': 'atual', 'grafias': spellings,
              'opcoes': [{'texto': s, 'marcada': True} for s in spellings], 'exemplos': [], 'novo': new,
              # Campos antigos: telas abertas antes da atualização continuam funcionando.
              'produto': name, 'aliases': plan.get('produto_aliases', '')}
    if so_visual:
        review['so_visual'] = True
    return review


def _card_folder(card_id):
    if str(card_id).startswith('projeto:'):
        out = STORAGE.job_folder(str(card_id).split(':', 1)[1])
    else:
        out = project_dir(load().get(card_id) or {})
    if not out or not STORAGE.is_job(out):
        raise ValueError('Projeto não encontrado.')
    return out


def product_card(card_id):
    """Aba Produto: o nome usado, as grafias e as frases onde ele aparece."""
    from . import nome_produto as NP, otimizacao as OT
    out = _card_folder(card_id)
    if OT.active(out):
        raise ValueError('Esta VSL só ajusta preços: não há produto para trocar.')
    card = NP.current(out)
    if card is None:
        raise ValueError('A transcrição desta VSL ainda não terminou.')
    return card


def confirm_product(card_id, name, spellings=()):
    """O editor conferiu (ou corrigiu) o produto antigo: busca as frases de novo e o trabalho continua sozinho.

    Falas que não mudam ficam como estavam (com o áudio); só as novas ou diferentes entram na lista."""
    from . import automatico as AUTO, nome_produto as NP
    out = _card_folder(card_id)
    result = NP.confirm(out, name, list(spellings or []), None)
    state = AUTO.load(out)
    if (not result.get('automatico_retomado') and state and state.get('estado') != 'concluido'
            and not state.get('pausa_manual') and not result.get('otimizacao')):
        try:
            AUTO.submit(out)
        except ValueError:
            pass
    return {'produto': result.get('produto'), 'frases': len(result.get('frases') or []), 'otimizacao': bool(result.get('otimizacao'))}


def delivery_audit_review(out, message, plan):
    from . import conferencia_uso as CU, conferencia_mencoes as CM, falas_visuais as FV, trocas as T
    usage = 'com o modo de uso antigo sem decisão' in message
    mentions = 'do produto antigo sem substituição concluída' in message
    if not (usage or mentions):
        return None
    pending = (CU if usage else CM).scan(out, plan)['pendencias']
    if not pending:
        return None
    rows = {r['id']: r for r in plan['itens']}
    visual = FV.view(out)['itens'] if mentions and any(p['id_fala'] not in rows for p in pending) else []

    def card(item):
        row = rows.get(item['id_fala'], {})
        candidate = None if row else next((r for r in visual if r.get('origem_evidencia') == 'transcricao_integral'
                                           and r['inicio_ms'] <= item['inicio_ms'] < r['fim_ms']), None)
        if usage and not row:
            from . import formas
            draft = formas.adapt(item['texto'], CU.config(plan))[0]
        else:
            draft = (candidate or row).get('novo', item['texto'])
        return {'id': item['id'], 'inicio_ms': (candidate or row or item)['inicio_ms'],
                'fim_ms': (candidate or row or item)['fim_ms'], 'original': (candidate or row).get('original', item['texto']),
                'novo': draft, 'speaker': (candidate or row).get('speaker', item.get('speaker')),
                'motivo': ' · '.join(item['motivos']) if usage else 'Menção do produto antigo em ' + item['termo'],
                'pode_corrigir': usage or bool(row or candidate)}
    source = '_fonte' + T.source(out).suffix
    return {'tipo': 'pendencia-entrega', 'categoria': 'uso' if usage else 'mencao', 'fonte': source,
            'total': len(pending), 'speakers': [sp for sp in plan['speakers'] if sp != 'A_CONFIRMAR'],
            'itens': [card(item) for item in pending[:60]]}


def decide_delivery_audit(out, body):
    """Uma resposta, ou todas as do cartão em `respostas`. Uma correção pode resolver outra pendência da mesma fala."""
    answers = body['respostas'] if isinstance(body.get('respostas'), list) else [body]
    if not answers or not all(isinstance(a, dict) for a in answers):
        raise ValueError('Responda os trechos antes de continuar.')
    for number, answer in enumerate(answers):
        try:
            _decide_delivery_item(out, answer, optional=len(answers) > 1)
        except ValueError as error:
            if number:
                raise ValueError(f'{number} de {len(answers)} respostas já foram salvas. Confira a próxima: {error}') from None
            raise


def _decide_delivery_item(out, body, optional=False):
    from . import automatico as AUTO, conferencia_uso as CU, conferencia_mencoes as CM, falas_visuais as FV, trocas as T
    with T.LOCK:
        state = AUTO.load(out)
        if state.get('fase') != 'entrega' or AUTO.active(out):
            raise ValueError('A pendência mudou. Atualize a VSL.')
        plan = T.load(out)
        review = delivery_audit_review(out, state.get('mensagem', ''), plan)
        card = next((c for c in review['itens'] if c['id'] == body.get('pendencia')), None) if review else None
        if card is None:
            if optional:
                return  # a correção anterior já resolveu este trecho
            raise ValueError('A pendência mudou. Atualize a VSL.')
        usage = review['categoria'] == 'uso'
        audit = (CU if usage else CM).scan(out, plan)
        item = next(p for p in audit['pendencias'] if p['id'] == card['id'])
        if body.get('decisao') == 'manter':
            reason = str(body.get('motivo') or '').strip()
            if not 10 <= len(reason) <= 500:
                raise ValueError('Explique em 10 a 500 caracteres por que o trecho pode ficar como está.')
            if usage:
                CU.dismiss(out, item['id'], reason)
            else:
                CM.dismiss(out, item['inicio_ms'], item['fim_ms'], reason)
            return
        if body.get('decisao') != 'corrigir' or not card['pode_corrigir']:
            raise ValueError('Escolha como resolver este trecho.')
        text = str(body.get('texto') or '').strip()
        speaker = body.get('speaker')
        if not text or len(text) > 8000 or speaker not in review['speakers']:
            raise ValueError('Confira o texto e escolha o speaker.')
        if not usage and CM.old_name_in_text(text, audit['aliases'], plan['produto_novo']):
            raise ValueError('O texto corrigido ainda contém o nome antigo.')
        if usage and T.form_residue({'forma_detectada': True}, text, CU.config(plan)):
            raise ValueError('O texto corrigido ainda contém o modo de uso antigo.')
        rid = item['id_fala']
        if not rid and usage:
            rid = CU.include(out, item['id'])['id_fala']
        elif not rid:
            visual = FV.view(out)
            candidate = next((r for r in visual['itens'] if r.get('origem_evidencia') == 'transcricao_integral'
                              and r['inicio_ms'] <= item['inicio_ms'] < r['fim_ms']), None)
            if not candidate:
                raise ValueError('A sugestão mudou. Atualize a VSL.')
            rid = FV.review(out, {'id': candidate['id'], 'base': visual['base'], 'acao': 'adicionar',
                                  'confirmou_audio': True, 'novo': text, 'speaker': speaker})['id_fala']
        updates = {'id': rid, 'novo': text, 'speaker': speaker, 'aprovado': True, 'confirmar_speaker': True}
        if usage:
            updates['forma_confirmada'] = True
        T.save(out, [updates])


def project_state(out, detailed=False):
    """Estado de um projeto (com ou sem demanda): andamento real e a única próxima ação."""
    from . import automatico as AUTO, nome_produto as NP
    out = Path(out)
    raw = AUTO.load(out)
    auto = AUTO.view(out) if raw else {'ativo': False}
    rows = stages(out, raw)
    plan = _plan(out)
    result = {'pasta': out.name, '_out': out, 'etapas': rows, 'progresso': _progress(rows), 'automatico': auto.get('ativo', False)}
    if detailed:
        result['estimativa'] = estimates(out, plan)
        from . import otimizacao as OT
        if (out / 'transcricao_bruta.json').is_file() and not OT.active(out):
            result['produto_atual'] = plan.get('produto') or ''  # aba Produto da tela da VSL
    if (NP.pending(out) or AUTO.waiting_name(raw)) and not auto.get('job'):
        # Antes de buscar as frases, o editor confirma o nome (vale para projetos com ou sem piloto automático).
        review = _name_review(out, plan, raw)
        return result | {'status': 'revisao', 'fase': 'textos', 'mensagem': review.pop('titulo'), 'retomavel': False,
                         'aguardando_nome': True, 'revisao': review, 'secundaria': None,
                         'acao': {'tipo': 'identificar', 'rotulo': 'Confirmar e buscar'}}
    if auto.get('ativo'):
        phase = auto.get('fase') or 'textos'
        if auto['estado'] in ('preparando', 'executando') and auto.get('job'):
            return result | {'status': 'processando', 'mensagem': auto['job'].get('passo') or auto['mensagem'], 'acao': {'tipo': 'pausar', 'rotulo': 'Pausar'}}
        if auto['estado'] == 'concluido' and not auto.get('entrega'):
            # A montagem mudou depois da entrega: não mostrar "Entrega pronta" sem arquivo para baixar.
            return result | {'status': 'revisao', 'fase': phase, 'retomavel': False, 'revisao': None, 'secundaria': None,
                             'mensagem': auto.get('mensagem') or 'A montagem mudou. Prepare uma nova entrega.',
                             'acao': {'tipo': 'estudio', 'rotulo': 'Preparar nova entrega', 'etapa': 6}}
        if auto['estado'] == 'concluido':
            delivery = auto.get('entrega') or {}
            report = _read(out / delivery['json'], {}) if detailed and delivery.get('json') else {}
            markers = [{'inicio_ms': row.get('start', 0), 'motivo': row.get('motivo', 'Ajuste de cobertura')}
                       for row in report.get('ajustes_manuais_autorizados') or []]
            markers += [{'inicio_ms': row.get('inicio_ms', 0), 'motivo': 'Áudio original mantido · corrigir no Premiere'}
                        for row in report.get('pendencias_audio_aceitas') or []]
            markers += [{'inicio_ms': round(row['premiere_inicio_s'] * 1000) if isinstance(row.get('premiere_inicio_s'), (int, float)) else row.get('inicio_ms', 0),
                         'motivo': 'Produto antigo visível'} for row in report.get('pendencias_visuais') or []]
            done = result | {'marcacoes': markers} | {'status': 'concluida', 'mensagem': 'Entrega pronta.', 'entrega': auto.get('entrega'), 'progresso': 100,
                                                     'acao': {'tipo': 'baixar', 'rotulo': 'Baixar entrega'}}
            return done | _final_check(out)
        if raw.get('preparada') and AUTO.waiting_voices(raw):
            verify = raw.get('voz_verificar') or []
            ahead = f' Antes, verifique no ElevenLabs a voz de: {", ".join(verify)}.' if verify else ''
            return result | {'status': 'revisao', 'fase': 'vozes', 'preparada': True, 'retomavel': False, 'revisao': None,
                             'secundaria': None, 'mensagem': (auto.get('mensagem') or AUTO.PREPARED_MESSAGE) + ahead,
                             'acao': {'tipo': 'gerar-vozes', 'rotulo': 'Gerar vozes e continuar'}}
        message = auto.get('mensagem') or ''
        waiting = _auto_retry(out, raw, auto, message)
        if waiting:
            return result | waiting
        # Pausa antiga em que todas as falas falharam pela conta do serviço de voz (ex.: HTTP 401):
        # é um ajuste só, em Ajustes → Integrações, e não uma gravação por trecho.
        if message.startswith('Não foi possível gerar esta fala'):
            stored = list((raw.get('falhas_voz') or {}).values())
            if stored and all(AUTO.account_error(error) for error in stored):
                message = stored[0]
        takes_folder = phase == 'takes' and ('pasta dos takes' in message.lower() or 'não contém imagens ou vídeos compatíveis' in message.lower())
        # Interrompida sem pendência humana (app fechado no meio): pode continuar sozinha.
        resumable = message.startswith('A execução foi interrompida') and not raw.get('pausa_manual')
        review = None if takes_folder or resumable or raw.get('pausa_manual') else review_for(out, message)
        if not review and phase in ('textos', 'vozes') and not (resumable or raw.get('pausa_manual')):
            # A mensagem pode descrever outra falha (ex. kits divergentes). Use o plano salvo.
            if plan:
                for key in ('grafia aproximada', 'modo de uso pendentes', 'speaker a confirmar'):
                    review = review_for(out, key, plan=plan)
                    if review:
                        break
            if not review and phase == 'textos':
                review = _kit_review(raw)
                if review and (out / 'trocas/ofertas.json').exists():
                    review = None
                if review:
                    source = out / 'transcricao_bruta.json'
                    if source.is_file():
                        review['originais'] = _original_kits(source, source.stat().st_mtime_ns)
                if not review and not plan.get('somente_valores') and (
                        'produto original em falas' in message.lower() or 'nenhuma fala para trocar' in message.lower()):
                    review = _name_review(out, plan, raw)
        if not review and phase == 'takes' and 'produto original em falas' in message.lower() and not plan.get('somente_valores'):
            review = _name_review(out, plan, raw, so_visual=True)
        if phase == 'entrega' and not raw.get('pausa_manual') and (
                audit := SAVED.get(out, 'entrega:' + message, lambda: delivery_audit_review(out, message, plan))):
            from . import trocas as T
            saved = T.flow_state(out) if plan.get('entrega_revisao') else {}
            if audit['categoria'] == 'mencao' and saved.get('entrega_revisao_atual'):
                return result | {'status': 'revisao', 'fase': phase,
                                 'mensagem': 'XML de revisão pronto. Confira as pendências marcadas no Premiere.',
                                 'entrega': saved['entrega_revisao'],
                                 'acao': {'tipo': 'baixar-revisao', 'rotulo': 'Salvar XML de revisão'},
                                 'secundaria': {'tipo': 'retomar', 'rotulo': 'Tentar entrega completa'}}
            return result | {'status': 'revisao', 'fase': phase, 'revisao': audit,
                             'mensagem': f'Confira as pendências da entrega ({audit["total"]} restantes).',
                             'acao': {'tipo': 'pendencia-entrega', 'rotulo': 'Corrigir e continuar'},
                             'secundaria': {'tipo': 'xml-revisao', 'rotulo': 'Entregar com pendências marcadas'}
                             if audit['categoria'] == 'mencao' else None}
        if phase == 'entrega' and message.startswith('Há ') and 'do produto antigo sem substituição concluída' in message:
            from . import trocas as T
            saved = T.flow_state(out) if plan.get('entrega_revisao') else {}
            if saved.get('entrega_revisao_atual'):
                return result | {'status': 'revisao', 'fase': phase,
                                 'mensagem': 'XML de revisão pronto. Confira as pendências marcadas no Premiere.',
                                 'entrega': saved['entrega_revisao'],
                                 'acao': {'tipo': 'baixar-revisao', 'rotulo': 'Salvar XML de revisão'},
                                 'secundaria': {'tipo': 'retomar', 'rotulo': 'Tentar entrega completa'}}
            return result | {'status': 'revisao', 'fase': phase, 'mensagem': message,
                             'acao': {'tipo': 'xml-revisao', 'rotulo': 'Entregar com pendências marcadas'},
                             'secundaria': {'tipo': 'retomar', 'rotulo': 'Tentar novamente'}}
        # Erros que só o editor resolve nos Ajustes: repetir sozinho dá o mesmo erro.
        account = not review and AUTO.account_error(message)
        labels = {'precos': 'Salvar e continuar', 'sobreposicao': 'Confirmar fala', 'alerta-roteiro': 'Salvar e continuar', 'speakers': 'Confirmar speakers', 'kits': 'Confirmar kits', 'identificar': 'Confirmar e buscar', 'modo-uso': 'Confirmar adaptação'}
        action = ({'tipo': 'takes', 'rotulo': 'Escolher takes'} if takes_folder else
                  {'tipo': 'ajustes', 'rotulo': 'Abrir Ajustes → Integrações'} if account else
                  {'tipo': 'regenerar', 'rotulo': 'Regenerar trecho'} if review and review['tipo'] == 'falha-voz' else
                  {'tipo': review['tipo'], 'rotulo': labels.get(review['tipo'], 'Confirmar e continuar')} if review else
                  {'tipo': 'retomar', 'rotulo': 'Continuar' if resumable or raw.get('pausa_manual') else 'Tentar novamente'})
        return result | {'status': 'revisao', 'mensagem': review.pop('titulo') if review else message, 'fase': phase,
                         'acao': action, 'retomavel': resumable, 'revisao': review,
                         'secundaria': {'tipo': 'retomar', 'rotulo': 'Tentar novamente'} if account else None}
    delivery = plan.get('entrega') if isinstance(plan.get('entrega'), dict) else {}
    if delivery.get('xml'):
        return result | {'status': 'concluida', 'mensagem': 'Entregue.', 'progresso': 100, 'entrega': delivery,
                         'acao': {'tipo': 'estudio', 'rotulo': 'Abrir entrega', 'etapa': 6}}
    step = 3 if plan else 2
    return result | {'status': 'revisao', 'mensagem': 'Projeto aberto no modo manual. Continue de onde parou.',
                     'acao': {'tipo': 'estudio', 'rotulo': 'Abrir estúdio completo', 'etapa': step}}


def estimates(out, plan):
    # Faixas de planejamento independentes do relógio da edição.
    from . import automatico as AUTO
    source = _read(Path(out) / 'resumo.json', {})
    duration = (source.get('recorte_transcricao') or {}).get('duracao_original_s')
    selected = AUTO.candidates(plan) if plan.get("itens") else []
    missing_audio = sum(not row.get('audio', {}).get('fit') for row in selected)
    pending = sum(bool(row.get('speaker_pendente') or row.get('speaker') == 'A_CONFIRMAR'
                       or (row.get('forma_pendente') and not row.get('forma_confirmada'))
                       or (row.get('mencoes_revisar') and not row.get('aprovado'))) for row in selected)
    process = [max(1, round(missing_audio / 10)), max(2, round(missing_audio / 3))] if missing_audio else None
    return {'duracao_minutos': round(duration / 60, 1) if isinstance(duration, (int, float)) else None,
            'mencoes': sum(bool(row.get('mencoes') or row.get('mencoes_revisar') or
                                (plan.get('produto') and re.search(r'(?<!\w)' + re.escape(plan['produto']) + r'(?!\w)', row['original'], re.I)))
                           for row in selected),
            'falas': len(selected), 'gerar': missing_audio, 'pendencias': pending,
            'processamento_min': process, 'revisao_min': [max(1, (pending + 2) // 3), max(2, pending)] if pending else None}


@lru_cache(maxsize=32)
def _original_kits(source, modified):
    """Use only explicit offer blocks as suggestions. Single-bottle price comparisons can be misleading."""
    from . import ofertas, valores
    try:
        blocks = ofertas.blocks(json.loads(source.read_text()), valores.RX_PRICE, valores.price_key)
        amounts = sorted({b['quantidade'] for b in blocks})
        return amounts if len(amounts) == 3 else []
    except (OSError, KeyError, TypeError, ValueError):
        return []


def _kit_review(state):
    from . import kits_otimizacao as kits
    message = state.get('mensagem', '')
    if not message.startswith('A VSL oferece ') or 'não está na task' not in message:
        return None
    try:
        task = kits.parse_task(state['config']['demanda'])
    except (KeyError, ValueError):
        return None
    if len(task['kits']) != 3:
        return None
    return {'tipo': 'kits', 'titulo': 'Quais kits da VSL correspondem à nova oferta?',
            'aviso': 'Uma referência a preço por unidade pode indicar outro kit. Confira as quantidades antes de aplicar a oferta.', 'kits': task['kits'],
            'moeda': task.get('moeda_informada') or ''}


def _confirm_kits(out, body):
    from . import automatico as auto, ofertas, otimizacao, valores
    state = auto.load(out)
    review = _kit_review(state)
    if (not review or state.get('estado') != 'pausado' or auto.active(out)
            or (out / 'trocas/ofertas.json').exists() or body.get('kits') != review['kits']):
        raise ValueError('A oferta mudou. Atualize a VSL antes de confirmar.')
    old = body.get('originais')
    if not isinstance(old, list) or len(old) != 3 or not all(re.fullmatch(r'[1-9][0-9]?', str(q)) for q in old):
        raise ValueError('Informe as três quantidades originais, de 1 a 99.')
    def column(name):
        return '/'.join(('' if name == 'quantidade' else review['moeda']) + str(k[name]) for k in review['kits'])
    demand = ('/'.join(map(str, old)) + ' para ' + column('quantidade') +
              ' (' + column('unitario') + ' - ' + column('total') + ')')
    combined = not otimizacao.active(out)
    result = ofertas.preview(out, dict(state['config'], demanda=demand), valores.RX_PRICE, valores.price_key, combined=combined)
    ofertas.apply(out, result, combined=combined)


def _overlap(plan):
    selected = sorted((r for r in plan.get('itens', []) if r.get('aprovado')), key=lambda r: r['inicio_ms'])
    return next(((a, b) for a, b in zip(selected, selected[1:]) if a['fim_ms'] > b['inicio_ms']), None)


def _resolve_overlap(out, body):
    from . import trocas as T
    plan = T.load(out)
    pair = _overlap(plan)
    if not pair or body.get('ids') != [row['id'] for row in pair]:
        raise ValueError('As falas sobrepostas mudaram. Atualize a VSL.')
    keep = next((row for row in pair if row['id'] == body.get('manter')), None)
    if keep is None:
        raise ValueError('Escolha qual fala deve ficar.')
    other = next(row for row in pair if row is not keep)
    other.update(aprovado=False, sobreposicao_resolvida=True)
    plan['revisao'] = None
    plan.pop('previa', None)
    T.write(T.plan_path(out), plan)


def _resolve_script_alerts(out, body):
    """Todas as respostas do cartão de uma vez. Textos são validados antes: ou tudo entra, ou nada muda."""
    from . import coerencia as CO, trocas as T
    answers = body['alertas'] if isinstance(body.get('alertas'), list) else [body]
    known = {row['id']: row for row in CO.check(out, T.load(out))['pendencias']}
    if not answers or not all(isinstance(a, dict) and a.get('alerta') in known for a in answers):
        raise ValueError('O alerta mudou. Atualize a VSL.')
    for answer in answers:
        _check_script_answer(known[answer['alerta']], answer)
    for answer in answers:
        first = known[answer['alerta']]
        # Uma frase com dois motivos aparece uma vez só no cartão: a resposta vale para os dois.
        same = [a for a in known.values() if (a['inicio_ms'], a['texto']) == (first['inicio_ms'], first['texto'])]
        for alert in same if answer.get('decisao') == 'manter' else [first]:
            _resolve_script_alert(out, dict(answer, alerta=alert['id']), alert)


def _check_script_answer(alert, body):
    if body.get('decisao') == 'manter':
        if not 10 <= len(str(body.get('motivo') or 'Trecho mantido pelo editor na revisão da VSL.').strip()) <= 300:
            raise ValueError('Explique em 10 a 300 caracteres por que o trecho pode ficar.')
        return
    text = str(body.get('texto') or '').strip()
    if body.get('decisao') != 'editar' or not text or len(text) > 8000 or text == alert['texto']:
        raise ValueError('Edite o texto ou confirme por que o trecho pode ficar.')


def _resolve_script_alert(out, body, alert):
    from . import coerencia as CO, editorial, trocas as T
    plan = T.load(out)
    if body.get('decisao') == 'manter':
        CO.ignore(out, alert['id'], str(body.get('motivo') or 'Trecho mantido pelo editor na revisão da VSL.').strip())
        return
    text = str(body.get('texto') or '').strip()
    if alert['id_fala']:
        T.save(out, [{'id': alert['id_fala'], 'novo': text}])
        return
    start, end = alert['inicio_ms'], alert['fim_ms']
    raw = json.loads((out / 'transcricao_bruta.json').read_text())
    speaker, pending, notice = editorial.speaker_info({'start': start, 'end': end}, raw)
    if speaker not in plan['speakers']:
        speaker = 'A_CONFIRMAR'
        plan['speakers'].append(speaker)
    row = {'id': T.digest([start, end, alert['texto'], 'revisao_roteiro']), 'inicio_ms': start, 'fim_ms': end,
           'original': alert['texto'], 'novo': text, 'base_novo': text, 'speaker': speaker,
           'speaker_pendente': pending or speaker == 'A_CONFIRMAR', 'speaker_aviso': notice,
           'origem': 'revisao_roteiro', 'aprovado': True, 'duracao_s': (end - start) / 1000}
    plan['itens'].append(row)
    plan.setdefault('recuperadas_visuais', []).append({
        'start': start, 'end': end, 'text': alert['texto'], 'novo': text, 'speaker': speaker,
        'origem': 'revisao_roteiro', 'produto_novo': plan.get('produto_novo'),
    })
    plan['itens'].sort(key=lambda item: item['inicio_ms'])
    plan['revisao'] = None
    plan.pop('previa', None)
    T.write(T.plan_path(out), plan)


def review_for(out, message, *, plan=None):
    """Pendências comuns que o editor resolve na própria tela da VSL, sem abrir o estúdio."""
    from . import automatico as AUTO, trocas as T
    try:
        if plan is None:
            plan = T.load(out)
    except (OSError, ValueError):
        return None
    source = ''
    try:
        source = str(Path(T.source(out)).relative_to(out))
    except (OSError, ValueError, AttributeError):
        pass
    if 'frases aprovadas sobrepostas' in message.lower():
        pair = _overlap(plan)
        if pair:
            suggested = max(pair, key=lambda row: row['fim_ms'] - row['inicio_ms'])
            return {'tipo': 'sobreposicao', 'titulo': 'Duas falas ocupam o mesmo trecho.', 'fonte': source,
                    'sugestao': suggested['id'] if all(suggested['inicio_ms'] <= r['inicio_ms'] and
                                                       suggested['fim_ms'] >= r['fim_ms'] for r in pair) else '',
                    'itens': [{key: r.get(key) for key in ('id', 'inicio_ms', 'fim_ms', 'novo', 'original_audio')}
                              for r in pair]}
    if 'a checagem final encontrou' in message.lower():
        from . import coerencia as CO
        pending = SAVED.get(out, 'roteiro', lambda: CO.check(out, plan))['pendencias']
        if pending:
            rows = {r['id']: r for r in plan['itens']}
            phrases = {}
            for alert in pending:
                entry = phrases.setdefault((alert['inicio_ms'], alert['texto']), dict(alert))
                if entry['id'] != alert['id']:
                    entry['motivo'] += ' ' + alert['motivo']
            items = [alert | {'original': rows.get(alert['id_fala'], {}).get('original', alert['texto']),
                              'audio': rows.get(alert['id_fala'], {}).get('original_audio') or ''} for alert in phrases.values()]
            count = len(items)
            return {'tipo': 'alerta-roteiro', 'titulo': f'Confira {count} trecho{"s" if count > 1 else ""} do roteiro.',
                    'fonte': source, 'itens': items[:60]}
    if message.startswith('Não foi possível gerar esta fala'):
        state = AUTO.load(out)
        failures = AUTO.pending_voice_failures(out, plan, state.get('falhas_voz') or {})
        rows = sorted((row for row in plan['itens'] if row['id'] in failures), key=lambda row: row['inicio_ms'])
        if rows:
            row = rows[0]
            from . import relatorio_ripagem as report
            recent = report.voice_failure_events(out)
            current_failures = [event for event in recent if event['id_fala'] == row['id']]
            http = re.search(r'HTTP\s+(\d{3})', failures[row['id']])
            affected = sum(bool(re.search(r'HTTP\s+' + http[1] + r'\b', error))
                           for error in failures.values()) if http else 0
            return {'tipo': 'falha-voz', 'titulo': 'Uma fala precisa de gravação.', 'fonte': source,
                    'total_falhas': len(rows), 'lote': T.digest(sorted(failures)),
                    'tentativas_com_falha': len(current_failures),
                    'http': http[1] if http else None, 'falas_mesmo_erro': affected, 'itens': [
                {'id': row['id'], 'inicio_ms': row['inicio_ms'], 'fim_ms': row['fim_ms'],
                 'original': row['original'], 'audio': _original_audio(out, row),
                 'novo': row['novo'], 'erro': failures[row['id']]}]}
    if 'oferta requer conferência' in message.lower():
        rows = [row for row in AUTO.candidates(plan) if AUTO.offer_row(plan, row) and not row.get('aprovado')]
        # Só as falas em dúvida: as que bateram com a tabela da task já foram conferidas pelo app (oferta_auto.py).
        from . import oferta_auto as OA
        checked = OA.saved(out)
        doubts, sure = checked.get('duvidas') or {}, set(checked.get('confirmadas') or [])
        ready = sum(row['id'] in sure for row in rows)
        rows = [row for row in rows if row['id'] not in sure] or rows
        if rows:
            return {'tipo': 'oferta', 'titulo': 'Confira os preços nos trechos da oferta.', 'fonte': source,
                    'conferidas': ready if any(row['id'] in doubts for row in rows) else 0,
                    'itens': [{'id': row['id'], 'inicio_ms': row['inicio_ms'], 'fim_ms': row['fim_ms'],
                               'original': row['original'], 'novo': row['novo'], 'audio': row.get('original_audio') or '',
                               'motivos': doubts.get(row['id'], [])}
                              for row in rows][:30]}
    form = plan.get('forma') or {}
    approval_issues = {r['id']: issue for r in plan['itens'] if r.get('aprovado')
                       and (issue := T.approval_usage_issue(r, form))}
    usage_message = message.lower()
    if ('modo de uso pendentes' in usage_message or 'modo de uso requer' in usage_message
            or (usage_message.startswith('falta adaptar') and 'modo de uso' in usage_message)
            or message in approval_issues.values()):
        pending_ids = {row['id'] for row in AUTO.candidates(plan)
                       if row.get('forma_pendente') and not row.get('forma_confirmada')}
        pending_ids.update(approval_issues)
        pending = [row for row in plan['itens'] if row['id'] in pending_ids]
        if pending:
            # O que a checagem já achou aparece no próprio trecho, antes de confirmar. Os trechos com aviso vêm
            # primeiro; os limpos podem ser confirmados de uma vez.
            from . import fichas as FI
            memory = {(r['original'], r['base']): r['final'] for r in FI.adaptations_for(plan)}
            items = []
            for row in pending[:30]:
                base = row.get('base_novo') or row['original']
                learned = memory.get((row['original'], base)) if row['novo'] == base else None
                text = learned or row['novo']
                items.append({'id': row['id'], 'inicio_ms': row['inicio_ms'], 'fim_ms': row['fim_ms'],
                              'original': row['original'], 'novo': text, 'audio': row.get('original_audio') or '',
                              'sugestao_aprendida': bool(learned and learned != row['novo']),
                              'residuos': _usage_issues(plan, row, text)})
            items.sort(key=lambda x: (not x['residuos'], x['inicio_ms']))
            form = plan.get('forma') or {}
            # Sem o modo de uso do produto novo, cada dose vira uma pergunta: pergunta uma vez só.
            ask = not (form.get('uso_novo') or '').strip() and any(x['residuos'] for x in items)
            return {'tipo': 'modo-uso', 'titulo': 'Confira a adaptação de modo de uso.', 'fonte': source,
                    'perguntar_uso': ask, 'forma_nova': _form_label(form.get('destino')), 'itens': items}
    if 'grafia aproximada' in message:
        rows = [r for r in AUTO.candidates(plan) if r.get('mencoes_revisar') and not r.get('aprovado') and not r.get('mencao_descartada')]
        if not rows:
            return None
        count = len(rows)
        return {'tipo': 'mencoes', 'titulo': f'Confirme {count} trecho{"s" if count > 1 else ""} com uma palavra parecida com o produto antigo.', 'fonte': source, 'produto_antigo': plan.get('produto', ''), 'produto_novo': plan.get('produto_novo', ''),
                'itens': [{'id': r['id'], 'inicio_ms': r['inicio_ms'], 'fim_ms': r['fim_ms'], 'original': r['original'],
                           'novo': r.get('novo', ''), 'mencoes': [str(m) for m in r['mencoes_revisar']][:6],
                           'audio': r.get('original_audio') or ''} for r in rows[:40]]}
    speakers_all = [sp for sp in plan.get('speakers') or [] if sp != 'A_CONFIRMAR']
    samples = plan.get('samples') or {}
    speaker_list = [{'speaker': sp, 'amostra': _speaker_sample(out, samples, sp)} for sp in speakers_all]
    if 'speaker a confirmar' in message.lower():
        rows = [r for r in plan['itens'] if r.get('aprovado') and (r.get('speaker') == 'A_CONFIRMAR' or r.get('speaker_pendente'))]
        if not rows:
            return None
        from . import editorial as ED
        count = len(rows)
        return {'tipo': 'speakers', 'titulo': f'Confirme quem fala em {count} trecho{"s" if count > 1 else ""}.', 'fonte': source,
                'speakers': speaker_list, 'novos_disponiveis': ED.next_speakers(speakers_all, min(count, 60)),
                'itens': [{'id': r['id'], 'inicio_ms': r['inicio_ms'], 'fim_ms': r['fim_ms'], 'original': r['original'],
                           'sugestao': next((sp for sp in (r.get('speaker_sugerido'), r.get('speaker')) if sp in speakers_all), ''), 'aviso': r.get('speaker_aviso') or '',
                           'audio': r.get('original_audio') or ''} for r in rows[:60]]}
    match = re.match(r'Defina a voz para speaker (.+?) em ', message)
    if match:
        speakers = [x.strip() for x in match[1].split(',') if x.strip()]
        samples = plan.get('samples') or {}
        saved = preferences()['vozes']
        state = AUTO.load(out) or {}
        try:
            from . import experiencia as XP
            provider = XP.preferences(out).get('provider') or 'elevenlabs'
        except Exception:
            provider = 'elevenlabs'
        config = state.get('config') or {}
        refused = set(config.get('clone_recusado') or [])
        guidance = message.split(' em Gerar falas por speaker. ', 1)[-1]
        rejected = refused | (set(speakers) if 'não encontrou o Voice ID' in guidance else set())
        previous = _project_voices(out, plan)
        from . import comparar_amostras as CA
        notes = CA.ler(out, samples)
        doubts = state.get('duvidas_voz') or {}
        short = set()
        for names in re.findall(r'curta demais para clonar a voz de: ([^.]*)',guidance):
            short.update(s.strip() for s in names.split(','))
        loops={sp for sp in short & refused if provider=='elevenlabs'
               and 0 < float(samples.get(sp,{}).get('duracao_s') or 0) < 15
               and (Path(out)/samples[sp]['arquivo']).is_file()
               and sp not in config.get('loop_15_recusado',[])}
        suggestions = {}
        for sp in (short & refused) - loops:
            for other in CA.parecidos(notes, sp):
                voice = _valid_voice((config.get('vozes') or {}).get(other))
                if other not in refused and voice and voice != previous.get(sp) and voice != CLONE:
                    suggestions[sp]=(other,voice)
                    break
        # A voz desta pessoa já existe na conta e só falta a verificação: fica escolhida, sem ID para copiar.
        held = {sp: d['verificar'] for sp, d in doubts.items() if sp in speakers and d.get('verificar')}
        # Dúvida da escolha automática: mostra o motivo e deixa ouvir o speaker que lembra esta voz.
        near = {sp: d['parecido'] for sp, d in doubts.items() if sp in speakers and sp not in suggestions and d.get('parecido')}
        lenders = [sp for sp in plan.get('speakers') or [] if sp != 'A_CONFIRMAR' and sp not in refused and sp not in speakers
                   and (_valid_voice((config.get('vozes') or {}).get(sp)) or (samples.get(sp) or {}).get('arquivo'))]
        pending_counts = {sp: 0 for sp in refused.intersection(speakers)}
        for row in plan['itens']:
            sp = row['speaker']
            if sp in pending_counts and row.get('aprovado') and not AUTO.ready_audio(out, plan, row):
                pending_counts[sp] += 1
        return {'tipo': 'vozes', 'provider': provider, 'motivo': guidance if rejected else '', 'titulo': (('Só esta voz ficou em dúvida. ' if len(speakers) == 1 else f'Só estas {len(speakers)} vozes ficaram em dúvida. ')
                           + ('O app já escolheu as outras.' if state.get('vozes_escolhidas') else 'Ouça e escolha.')
                           if set(speakers) <= doubts.keys() and not rejected else f'{len(loops)} amostra(s) serão repetidas até 15 s. Confira e continue.' if loops else f'{len(speakers)} vozes para revisar · {len(suggestions)} sugestões. Confira antes de gerar.'),
                'speakers': [{'speaker': sp, 'amostra': _speaker_sample(out, samples, sp),
                              'clonavel': bool((samples.get(sp) or {}).get('arquivo') and (Path(out) / samples[sp]['arquivo']).is_file())
                                          and (sp not in refused or sp in loops) and not held.get(sp),
                              'verificar': (doubts.get(sp) or {}).get('nome') or '' if held.get(sp) else '',
                              'loop15': sp in loops,
                              'referencia': suggestions.get(sp, (near.get(sp, ''),))[0],
                              'comparar': _speaker_sample(out, samples, suggestions[sp][0] if sp in suggestions else near[sp])
                                          if sp in suggestions or sp in near else '',
                              'duvida': sp in doubts and sp not in rejected,
                              'iguais': sorted(lenders, key=lambda other: (other != near.get(sp), other)),
                              'atual': held[sp] if held.get(sp) else suggestions.get(sp, ('',''))[1] if sp in rejected else _valid_voice(config.get('vozes', {}).get(sp)) or _valid_voice(saved.get(sp)),
                              'aviso': doubts[sp]['motivo'] if held.get(sp) else 'Usar a voz deste speaker em loop de 15 s somente para clonagem.' if sp in loops else (f"Amostra curta ({samples.get(sp,{}).get('duracao_s',0):.1f} s). " +
                                        (f"Voz semelhante ao speaker {suggestions[sp][0]}. Compare antes de confirmar." if sp in suggestions else "Escolha uma voz ou mantenha o áudio original.")) if sp in short else guidance if sp in rejected
                                       else (doubts.get(sp) or {}).get('motivo', '')}
                             | ({'voz_recusada': previous[sp]} if sp in rejected and previous.get(sp) else {})
                             | ({'pendentes': pending_counts[sp]} if pending_counts.get(sp) else {})
                             for sp in speakers]}
    if message.startswith('Não consegui confirmar todos os preços no áudio'):
        rows = [r for r in plan['itens'] if isinstance(r.get('audio'), dict) and r['audio'].get('fit') and 'preco_ouvido' in r['audio']]
        if not rows:
            return None
        return {'tipo': 'precos', 'titulo': f'Ouça {len(rows)} fala{"s" if len(rows) > 1 else ""} de preço que o app não conseguiu confirmar.',
                'itens': [{'id': r['id'], 'novo': r['novo'], 'audio': r['audio']['fit'], 'hash': r['audio'].get('texto_hash', ''),
                           'ouvido': r['audio']['preco_ouvido'], 'inicio_ms': r['inicio_ms']} for r in rows[:20]]}
    if message.startswith('Um áudio tem alertas'):
        rows = [r for r in plan['itens'] if r.get('aprovado') and isinstance(r.get('audio'), dict) and r['audio'].get('fit')
                and not r['audio'].get('aprovado') and (r['audio'].get('analise') or {}).get('alertas')]
        if not rows:
            return None
        return {'tipo': 'audios', 'titulo': f'Ouça {len(rows)} fala{"s" if len(rows) > 1 else ""} nova{"s" if len(rows) > 1 else ""} que a conferência marcou.',
                'speakers': speaker_list, 'itens': [{'id': r['id'], 'novo': r['novo'], 'audio': r['audio']['fit'], 'hash': r['audio'].get('texto_hash', ''),
                                             'speaker': r.get('speaker', ''), 'inicio_ms': r['inicio_ms'], 'original': r['original'],
                                             'alertas': [_audio_alert(a) for a in r['audio']['analise']['alertas']][:4]} for r in rows[:20]]}
    return None


def _audio_alert(alert):
    """Frase pronta do alerta da fala: repetição no fim ou divergência com o texto aprovado."""
    if not isinstance(alert, dict):
        return str(alert)
    if alert.get('tipo') == 'possivel_repeticao_final':
        return f'Possível repetição: “{alert.get("texto", "")}”'
    return str(alert.get('texto') or alert.get('tipo') or '')


def apply_review(out, action, body):
    """Grava a revisão feita na tela da VSL com as mesmas regras do estúdio e retoma o modo automático."""
    result = _apply_review(out, action, body)
    from . import ciclo_revisao as CR
    try:
        CR.record_decision(out, action)
    except OSError:
        pass
    return result


def _apply_review(out, action, body):
    from . import automatico as AUTO, trocas as T
    if action == 'pendencia-entrega':
        decide_delivery_audit(out, body)
    elif action in ('pular-fala', 'pular-falhas'):
        with T.LOCK:
            state = AUTO.load(out)
            review = review_for(out, state.get('mensagem', ''))
            if (body.get('aceita_audio_original') is not True or AUTO.active(out)
                    or not review or review['tipo'] != 'falha-voz'
                    or body.get('trecho') != review['itens'][0]['id']):
                raise ValueError('Confirme a pendência exibida antes de pular.')
            plan = T.load(out)
            failures = AUTO.pending_voice_failures(out, plan, state.get('falhas_voz') or {})
            ids = {body['trecho']}
            if action == 'pular-falhas':
                if len(failures) < 3 or body.get('lote') != T.digest(sorted(failures)):
                    raise ValueError('As falhas pendentes mudaram. Atualize a VSL e confira a lista.')
                ids = failures.keys()
            for row in plan['itens']:
                if row['id'] in ids:
                    row.update(aprovado=False, falha_voz_aceita=failures[row['id']])
            plan['revisao'] = None
            plan.pop('previa', None)
            T.write(T.plan_path(out), plan)
            for rid in ids:
                state['falhas_voz'].pop(rid, None)
            state.pop('repetir_fala', None)
            T.write(AUTO.path(out), state)
    elif action == 'pular-voz-recusada':
        with T.LOCK:
            state = AUTO.load(out)
            review = review_for(out, (state or {}).get('mensagem', '')) if state else None
            speaker = body.get('speaker')
            if (body.get('aceita_audio_original') is not True or AUTO.active(out)
                    or not review or review['tipo'] != 'vozes'
                    or not any(sp['speaker'] == speaker and sp.get('pendentes') for sp in review['speakers'])):
                raise ValueError('Confirme a voz recusada antes de manter o áudio original.')
            plan = T.load(out)
            failures = state.get('falhas_voz') or {}
            for row in plan['itens']:
                if row['speaker'] == speaker and row.get('aprovado') and not AUTO.ready_audio(out, plan, row):
                    row.update(aprovado=False, falha_voz_aceita=state['mensagem'])
                    failures.pop(row['id'], None)
            plan['revisao'] = None
            plan.pop('previa', None)
            T.write(T.plan_path(out), plan)
            state['falhas_voz'] = failures
            state.pop('repetir_fala', None)
            T.write(AUTO.path(out), state)
    elif action in ('sobreposicao', 'alerta-roteiro'):
        with T.LOCK:
            if AUTO.active(out):
                raise ValueError('Aguarde o processamento terminar.')
            if action == 'sobreposicao':
                _resolve_overlap(out, body)
            else:
                _resolve_script_alerts(out, body)
    elif action == 'identificar':
        from . import deteccao_visual as visual, nome_produto as NP, otimizacao, projetos as PROJ
        if NP.pending(out) or AUTO.waiting_name(AUTO.load(out)):
            # Nome sugerido pelo app (ou da task sem confirmação na transcrição): a mesma confirmação da tela manual.
            # Ela busca as frases, refaz o plano e continua sozinha (arquivada ou pausada por você continua parada).
            NP.confirm(out, body.get('nome') or body.get('produto'),
                       body['grafias'] if 'grafias' in body else body.get('aliases', ''), body.get('novo') or None)
            return
        if 'nome' in body:
            body = {'produto': NP.clean_name(body.get('nome')), 'novo': body.get('novo') or '',
                    'aliases': ', '.join(NP.clean_spellings(body.get('grafias') or [], body.get('nome')))}
        product, aliases, new = (str(body.get(k) or '').strip() for k in ('produto', 'aliases', 'novo'))
        # O produto novo vem da demanda ou do projeto: o cartão não pede esse nome de novo.
        new = new or _plan(out).get('produto_novo') or PROJ.read_meta(out).get('produto_novo', '')
        if not product or not new or product.casefold() == new.casefold() or max(map(len, (product, aliases, new))) > 400:
            raise ValueError('Confira os nomes original e novo.')
        with T.LOCK:
            state = AUTO.load(out)
            if not state or state.get('fase') not in ('textos', 'takes') or AUTO.active(out) or otimizacao.active(out):
                raise ValueError('A etapa mudou. Atualize a VSL.')
            if state.get('fase') == 'takes':
                # Falas já prontas: só libera a busca na imagem, sem refazer o plano das falas.
                current = (_plan(out).get('produto') or state.get('produto') or '').strip()
                if current and product.casefold() != current.casefold():
                    raise ValueError('As falas já foram feitas com o produto ' + current + '. Para trocar o nome, volte às falas no estúdio.')
                visual.confirm_product(out, product, aliases)
            else:
                raw = json.loads((out / 'transcricao_bruta.json').read_text())
                SEARCH_PRODUCT(out, raw, product, aliases, new, False, 0)
                T.build(out, product, _plan(out).get('incluir_precos', False))
                visual.confirm_product(out, product, aliases)
                state.update(produto=product, textos=False)
                T.write(AUTO.path(out), state)
    elif action == 'kits':
        with T.LOCK:
            _confirm_kits(out, body)
    elif action == 'mencoes':
        decisions = body.get('decisoes')
        if not isinstance(decisions, dict) or not decisions or not all(isinstance(v, bool) for v in decisions.values()):
            raise ValueError('Marque, em cada trecho, se é o produto antigo ou não.')
        plan = T.save(out, [{'id': rid, 'aprovado': True} if keep else {'id': rid, 'mencao_descartada': True} for rid, keep in decisions.items()])
        from . import relatorio_ripagem as report
        report.record_review_decisions(out, [
            {'id': row['id'], 'etapa': 'mencoes', 'decisao': 'manter_original',
             'inicio_ms': row['inicio_ms'], 'fim_ms': row['fim_ms'], 'texto': row['original'],
             'sugestao': row.get('base_novo'), 'termos_sugeridos': row.get('mencoes_revisar', []),
             'motivo_registrado': 'Editor indicou que a menção não corresponde ao produto.'}
            for row in plan['itens'] if decisions.get(row['id']) is False
        ])
        if any(decisions.values()) and plan.get('produto'):
            from . import deteccao_visual as DV
            if DV.load(out).get('nome_confirmado') is False:
                DV.confirm_product(out, plan['produto'], plan.get('produto_aliases', ''))
    elif action == 'oferta':
        with T.LOCK:
            if AUTO.active(out):
                raise ValueError('Aguarde o processamento terminar.')
            review = review_for(out, 'oferta requer conferência')
            texts, keep = body.get('textos'), body.get('manter', [])
            if (not review or not isinstance(texts, dict) or not isinstance(keep, list)
                    or not all(isinstance(rid, str) for rid in keep) or not (texts or keep)
                    or texts.keys() & set(keep)):
                raise ValueError('Escolha entre aplicar a adaptação ou manter o original.')
            available = {row['id']: row['original'] for row in review['itens']}
            if (texts.keys() | set(keep)) - available.keys():
                raise ValueError('A revisão da oferta mudou. Atualize a VSL.')
            updates = [{'id': rid, 'novo': text, 'aprovado': True} for rid, text in texts.items()]
            updates.extend({'id': rid, 'novo': available[rid], 'aprovado': False} for rid in keep)
            plan = T.save(out, updates)
            for row in plan['itens']:
                if row['id'] in keep:
                    row['oferta_original_mantida'] = True
            if keep:
                T.write(T.plan_path(out), plan)
                from . import relatorio_ripagem as report
                report.record_review_decisions(out, [
                    {'id': row['id'], 'etapa': 'oferta', 'decisao': 'manter_original',
                     'inicio_ms': row['inicio_ms'], 'fim_ms': row['fim_ms'], 'texto': row['original'],
                     'sugestao': row['novo'], 'motivo_registrado': 'Editor escolheu manter o áudio original.'}
                    for row in review['itens'] if row['id'] in keep
                ])
    elif action == 'modo-uso' and str(body.get('uso_novo') or '').strip():
        set_new_usage(out, body['uso_novo'])
    elif action == 'modo-uso':
        texts = body.get('textos')
        reasons = body.get('justificativas') or {}
        if not isinstance(texts, dict) or not texts or not all(isinstance(text, str) and text.strip() for text in texts.values()):
            raise ValueError('Confira o texto de cada adaptação para continuar.')
        if not isinstance(reasons, dict):
            raise ValueError('Justificativa inválida.')
        review = review_for(out, 'modo de uso pendentes')
        if not review or texts.keys() - {row['id'] for row in review['itens']}:
            raise ValueError('A revisão de modo de uso mudou. Atualize a VSL.')
        # Confere trecho a trecho antes de gravar: o erro diz qual trecho e o que fazer (reescrever ou justificar).
        order = [row['id'] for row in review['itens']]
        plan = T.load(out)
        rows = {row['id']: row for row in plan['itens']}
        updates = []
        for rid in sorted(texts, key=order.index):
            text, reason = texts[rid].strip(), str(reasons.get(rid) or '').strip()
            where = f'Trecho {order.index(rid) + 1} de {len(order)}: '
            if reason and not 10 <= len(reason) <= 500:
                raise ValueError(where + 'escreva a justificativa em 10 a 500 caracteres.')
            issues = [] if reason else _usage_issues(plan, rows[rid], text)
            # A confirmação explícita de um texto reescrito pelo editor valida apenas o procedimento
            # deste trecho. Dose, mecanismo e resíduo da forma antiga continuam na conferência.
            if (body.get('confirma_procedimento_editado') is True and text != rows[rid]['novo'].strip()
                    and issues == ['A fala inclui um procedimento sem orientação confirmada para o produto novo.']):
                reason = 'Editor confirmou o procedimento no texto que adaptou neste trecho.'
                issues = []
            if issues:
                raise ValueError(where + 'ainda há sinais do modo de uso antigo. ' + ' '.join(issues)
                                 + ' Reescreva a frase ou, se estiver correta, justifique abaixo para confirmar.')
            updates.append({'id': rid, 'novo': text, 'forma_confirmada': True} | ({'forma_justificativa': reason} if reason else {}))
        T.save(out, updates)
    elif action == 'vozes':
        voices = body.get('vozes')
        orig = body.get('originais',[])
        if not isinstance(orig,list) or any(not isinstance(x,str) for x in orig):
            raise ValueError('Seleção de originais inválida.')
        if not isinstance(voices, dict) or not (voices or orig) or any(
                not re.fullmatch(r'[A-Za-z0-9_-]{1,32}', str(k)) or not isinstance(v, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,200}', v.strip())
                for k, v in voices.items()):
            raise ValueError('Escolha a voz de cada speaker.')
        voices = {k: v.strip() for k, v in voices.items()}
        # CLONAR: o app cria a voz a partir da amostra do próprio speaker, sem ID para copiar.
        cloned = sorted(k for k, v in voices.items() if v == CLONE)
        same = {k: v[len(SAME_VOICE):] for k, v in voices.items() if v.startswith(SAME_VOICE)}
        chosen = {k: v for k, v in voices.items() if v != CLONE and k not in same}
        from . import vozes as VOICES
        for speaker, voice in chosen.items():
            problem = VOICES.voice_id_problem(voice)
            if problem:
                raise ValueError(f'Speaker {speaker}: {problem}. Escolha a voz na lista da sua conta.')
        doubts = (AUTO.load(out) or {}).get('duvidas_voz') or {}
        waiting = {sp: v for sp, v in chosen.items() if (doubts.get(sp) or {}).get('verificar') == v}
        if waiting:
            try:
                account = VOICES.voice_status('elevenlabs', set(waiting.values()))
            except (OSError, ValueError):
                account = {}
            still = sorted(sp for sp, v in waiting.items() if (account.get(v) or {}).get('verificar'))
            if still:
                raise ValueError('O ElevenLabs ainda pede a verificação da voz do speaker ' + ', '.join(still) +
                                 '. Conclua em My Voices e clique de novo, ou escolha outra voz.')
        if cloned:
            samples = T.load(out).get('samples') or {}
            missing = [sp for sp in cloned if not (samples.get(sp) or {}).get('arquivo') or not (Path(out) / samples[sp]['arquivo']).is_file()]
            if missing:
                raise ValueError('Ainda não há amostra do speaker ' + ', '.join(missing) + ' para clonar. Escolha uma voz da sua conta.')
        with T.LOCK:
            state = AUTO.load(out)
            if not state:
                raise ValueError('Este projeto não está no modo automático.')
            lent = {}
            if same:
                # A voz emprestada vem pronta do outro speaker ou é clonada da amostra dele na geração.
                from .vozes_auto import owner
                links = {k: v for k, v in (state['config'].get('mesma_voz') or {}).items() if k not in voices} | same
                samples = T.load(out).get('samples') or {}
                ready = _project_voices(out, T.load(out)) | chosen
                for speaker in same:
                    source = owner(links, speaker)
                    if source in same or not _valid_voice(ready.get(source)) and not (
                            source not in (state['config'].get('clone_recusado') or []) and (samples.get(source) or {}).get('arquivo') and (Path(out) / samples[source]['arquivo']).is_file()):
                        raise ValueError(f'O speaker {same[speaker]} ainda não tem voz para emprestar ao {speaker}. Escolha outra.')
                    lent[speaker] = source
                    if not _valid_voice(ready.get(source)):
                        cloned = sorted({*cloned, source})
            if orig:
                review=review_for(out,state.get('mensagem','')) or {}
                allowed={x['speaker'] for x in review.get('speakers',[]) if x.get('pendentes')}
                if AUTO.active(out) or body.get('aceita_audio_original') is not True or not set(orig)<=allowed or set(orig)&voices.keys():
                    raise ValueError('Confirme os trechos que devem permanecer originais.')
                plan=T.load(out)
                for row in plan['itens']:
                    if row['speaker'] in orig and row.get('aprovado') and not AUTO.ready_audio(out,plan,row):
                        row.update(aprovado=False,falha_voz_aceita=state['mensagem'])
                        state.setdefault('falhas_voz',{}).pop(row['id'],None)
                plan['revisao']=None
                plan.pop('previa',None)
                state.pop('repetir_fala',None)
                T.write(T.plan_path(out),plan)
            current = {k: v for k, v in (state['config'].get('vozes') or {}).items() if k not in cloned and k not in lent}
            state['config']['vozes'] = dict(current, **chosen)
            state['config']['clonar'] = sorted(set(state['config'].get('clonar') or []) - set(chosen) - set(lent) | set(cloned))
            if lent or state['config'].get('mesma_voz'):
                state['config']['mesma_voz'] = {k: v for k, v in (state['config'].get('mesma_voz') or {}).items() if k not in voices} | lent
            T.write(AUTO.path(out), state)
            plan = T.load(out) if T.plan_path(out).is_file() else {}
            saved = (plan.get('preferencias_voz') or {}).get('voices')
            if isinstance(saved, dict) and (chosen.keys() | set(cloned) | lent.keys()) & saved.keys():
                for speaker in saved.keys() & (chosen.keys() | set(cloned) | lent.keys()):
                    saved[speaker] = chosen.get(speaker, '')
                T.write(T.plan_path(out), plan)
        keep = body.get('padrao')
        keep = chosen if keep is True else {k: v for k, v in chosen.items() if isinstance(keep, list) and k in keep}
        if keep:
            preferences({'vozes': dict(preferences()['vozes'], **keep)})
    elif action == 'precos':
        decisions = body.get('decisoes')
        if not isinstance(decisions, dict) or not decisions or any(v not in ('ok', 'gerar') for v in decisions.values()):
            raise ValueError('Ouça cada fala e diga se o preço está certo ou se deve ser gerado de novo.')
        hashes = body.get('hashes') or {}
        with T.LOCK:
            plan = T.load(out)
            rows = {r['id']: r for r in plan['itens']}
            if decisions.keys() - rows.keys():
                raise ValueError('Uma fala mudou. Atualize a VSL.')
            for rid, choice in decisions.items():
                audio = rows[rid].get('audio') or {}
                if hashes.get(rid) and hashes[rid] != audio.get('texto_hash'):
                    raise ValueError('O texto de uma fala mudou. Atualize a VSL.')
                audio.pop('preco_ouvido', None)
                if choice == 'ok':
                    audio['preco_conferido'] = audio.get('texto_hash', '')
                else:
                    # Sem o áudio encaixado, a etapa de vozes gera esta fala de novo ao continuar.
                    rows[rid]['audio'] = {}
            T.write(T.plan_path(out), plan)
    elif action == 'audios':
        approve = body.get('aprovar') or {}
        moves = body.get('speaker') or {}
        again = body.get('gerar') or []
        if not isinstance(approve, dict) or not isinstance(moves, dict) or not isinstance(again, list) or not (approve or moves or again):
            raise ValueError('Ouça cada fala e diga se está certa, se é outro speaker ou se deve ser gerada de novo.')
        for rid, expected in approve.items():
            T.approve_audio(out, rid, str(expected))
        _assign_speakers(out, moves)
        if again:
            _discard_audio(out, again)
    elif action == 'speakers':
        chosen = body.get('speakers')
        if not isinstance(chosen, dict) or not chosen:
            raise ValueError('Escolha quem fala em cada trecho.')
        _assign_speakers(out, chosen, body.get('novos', []))
    else:
        raise ValueError('Ação inválida.')
    AUTO.submit(out)


def _project_voices(out, plan):
    """Voz que a geração usa em cada speaker: a da automação, trocada pela salva na etapa Falas."""
    from . import automatico as AUTO
    config = (AUTO.load(out) or {}).get('config') or {}
    saved = (plan.get('preferencias_voz') or {}).get('voices') or {}
    return dict(config.get('vozes') or {}, **{k: v for k, v in saved.items() if isinstance(v, str) and v.strip()})


def _discard_audio(out, ids):
    """Fala marcada para gerar de novo: o áudio vai para o histórico e a esteira gera outro ao continuar."""
    import copy
    from . import trocas as T
    with T.LOCK:
        plan = T.load(out)
        rows = {row['id']: row for row in plan['itens']}
        if any(not isinstance(rid, str) or rid not in rows for rid in ids):
            raise ValueError('Há uma frase desconhecida.')
        for rid in ids:
            row = rows[rid]
            if row.get('audio'):
                row.setdefault('historico_audio', []).append(copy.deepcopy(row.pop('audio')))
        plan['revisao'] = None
        plan.pop('previa', None)
        T.write(T.plan_path(out), plan)


def _assign_speakers(out, chosen, new=None):
    """Confirma os speakers e preserva no histórico o áudio de uma voz substituída."""
    from . import editorial as ED, trocas as T
    new = [] if new is None else new
    with T.LOCK:
        plan = T.load(out)
        existing = [sp for sp in plan.get('speakers') or [] if sp != 'A_CONFIRMAR']
        if not isinstance(new, list) or len(new) > 60 or new != ED.next_speakers(existing, len(new)):
            raise ValueError('A lista de speakers mudou. Atualize a VSL antes de confirmar.')
        if chosen.keys() - {row['id'] for row in plan['itens']}:
            raise ValueError('Há uma frase desconhecida.')
        groups = {}
        for rid, speaker in chosen.items():
            if speaker not in existing + new:
                raise ValueError('Escolha um dos speakers desta VSL.')
            groups.setdefault(speaker, []).append(rid)
        for speaker, ids in groups.items():
            ED.assign(out, {'speaker': speaker, 'ids': ids})


SEARCH_PRODUCT = None
REVIEWS = {'pendencia-entrega', 'pular-voz-recusada', 'pular-fala', 'pular-falhas', 'sobreposicao', 'alerta-roteiro', 'identificar', 'kits', 'mencoes', 'vozes', 'audios', 'speakers', 'modo-uso', 'oferta', 'precos'}


def _public(state):
    return {k: v for k, v in state.items() if not k.startswith('_')}


def board(states=None):
    """Lista única: demandas e projetos, o que precisa de ação humana primeiro."""
    from . import projetos as PROJ
    warning = sync_sources()
    cards, linked = [], set()
    for state in (views() if states is None else states).values():
        if isinstance(state, Exception):
            import traceback
            traceback.print_exception(state)
            continue
        if state.get('pasta'):
            linked.add(state['pasta'])
        cards.append(_public(state))
    for project in PROJ.listing():
        if project['pasta'] in linked:
            continue
        meta = PROJ.read_meta(Path(project['caminho']))
        try:
            state = project_state(project['caminho'])
        except Exception:
            import traceback
            traceback.print_exc()
            continue
        cards.append(_public(state) | {'id': 'projeto:' + project['pasta'], 'tipo': 'projeto', 'titulo': project['nome'],
                                       'produto_novo': project.get('produto_novo') or project.get('produto', ''),
                                       'demanda': meta.get('demanda_codigo', ''), 'squad': meta.get('squad', ''), 'prazo': '',
                                       'atualizado': datetime.fromtimestamp(project['atualizado']).isoformat(timespec='seconds'),
                                       'arquivada': bool(meta.get('arquivado')), 'em_uso': project['em_uso']})
    today = date.today()
    demands = load()
    AT.group(cards, demands)
    for card in cards:
        found = deadline_date(card.get('prazo'), today)
        card['prazo_data'] = found.isoformat() if found else ''
        card['prazo_dias'] = None if found is None else (found - today).days
        # Chegou hoje e não é histórico da primeira leitura da pasta: entra no "Hoje" mesmo sem prazo escrito.
        demand = demands.get(card['id']) or {}
        card['recebida_hoje'] = bool(demand) and str(demand.get('criado', ''))[:10] == today.isoformat() and (
            demand.get('origem') == 'colada' or bool(demand.get('auto')))
    cards.sort(key=lambda c: (c.get('arquivada', False), PRIORITY.get(c['status'], 9), _deadline_key(c.get('prazo')),
                              -_timestamp(c.get('atualizado'))))
    return {'itens': cards, 'aviso': warning, 'fontes': {k: bool(preferences()[k]) for k in ('pasta_demandas', 'feed_url')}}


def _timestamp(value):
    try:
        return datetime.fromisoformat(str(value)).timestamp()
    except (TypeError, ValueError):
        return 0


MONTHS = {'jan': 1, 'fev': 2, 'mar': 3, 'abr': 4, 'mai': 5, 'jun': 6, 'jul': 7, 'ago': 8, 'set': 9, 'out': 10, 'nov': 11, 'dez': 12,
          'feb': 2, 'apr': 4, 'may': 5, 'aug': 8, 'sep': 9, 'oct': 10, 'dec': 12}


def deadline_date(value, today=None):
    """Data do prazo escrito na task: 12/12, 12/12/2026, 2026-12-12, 12 de dezembro, hoje, amanhã. Sem data clara: None."""
    today = today or date.today()
    text = _norm(value)
    if not text:
        return None
    for word, delta in (('anteontem', -2), ('depois de amanha', 2), ('amanha', 1), ('ontem', -1), ('hoje', 0)):
        if re.search(r'\b' + word + r'\b', text):
            return today + timedelta(days=delta)
    found = None
    match = re.search(r'\b(\d{4})-(\d{1,2})-(\d{1,2})', text)
    if match:
        found = (int(match[3]), int(match[2]), int(match[1]))
    else:
        match = re.search(r'\b(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{2,4}))?\b', text)
        if match:
            found = (int(match[1]), int(match[2]), match[3] and int(match[3]))
        else:
            match = re.search(r'\b(\d{1,2})(?: de)? ([a-z]{3})[a-z]*\.?(?: de)?(?: (\d{4}))?', text)
            if match and match[2] in MONTHS:
                found = (int(match[1]), MONTHS[match[2]], match[3] and int(match[3]))
    if not found:
        return None
    day, month, year = found
    if year and year < 100:
        year += 2000
    try:
        if year:
            return date(year, month, day)
        guess = date(today.year, month, day)
    except ValueError:
        return None
    # Sem ano: "05/01" lido em dezembro é o janeiro que vem, não um prazo de onze meses atrás.
    if (today - guess).days > 60:
        try:
            guess = date(today.year + 1, month, day)
        except ValueError:
            return None
    return guess


def deadline_days(value, today=None):
    """Dias até o prazo: 0 é hoje, negativo é atrasado, None sem prazo."""
    today = today or date.today()
    found = deadline_date(value, today)
    return None if found is None else (found - today).days


def _deadline_key(value):
    found = deadline_date(value)
    return found.isoformat() if found else '9999'


def detail(card_id):
    if card_id.startswith('projeto:'):
        from . import projetos as PROJ
        out = STORAGE.job_folder(card_id.split(':', 1)[1])
        if not STORAGE.is_job(out):
            raise ValueError('Projeto não encontrado.')
        meta = PROJ.read_meta(out)
        summary = PROJ.summary(out)
        state = project_state(out)
        return _public(state) | {'id': card_id, 'tipo': 'projeto', 'titulo': summary['nome'], 'mostrar_ferramentas': preferences()['mostrar_ferramentas'],
                                 'produto_novo': summary.get('produto_novo') or summary.get('produto', ''),
                                 'demanda': meta.get('demanda_codigo', ''), 'squad': meta.get('squad', ''), 'prazo': ''}
    return _public(view(card_id, detailed=True)) | {'mostrar_ferramentas': preferences()['mostrar_ferramentas']}


def _original_audio(out, row):
    relative = row.get('original_audio')
    if relative:
        root = Path(out).resolve()
        path = (root / relative).resolve()
        if path.is_relative_to(root) and path.is_file():
            return path.relative_to(root).as_posix()
    return ''


def reveal_original_speech(card_id, row_id):
    import subprocess
    import tempfile
    from . import ml_core as M, sistema, trocas as T

    out = (STORAGE.job_folder(card_id.split(':', 1)[1]) if card_id.startswith('projeto:')
           else project_dir(load().get(card_id) or {}))
    if not out or not STORAGE.is_job(out):
        raise ValueError('Projeto não encontrado.')
    row = next((r for r in T.load(out)['itens'] if r['id'] == row_id), None)
    if not row:
        raise ValueError('Fala não encontrada.')
    relative = _original_audio(out, row)
    if relative:
        target = out / relative
    else:
        source = T.source(out)
        start, end = row['inicio_ms'], row['fim_ms']
        if not 0 <= start < end:
            raise ValueError('O intervalo desta fala está inválido.')
        folder = out / 'trocas' / 'originais'
        folder.mkdir(parents=True, exist_ok=True)
        signature = T.digest([start, end, T.source_identity(source)])
        target = folder / f'Original_{start // 60000:02d}-{start // 1000 % 60:02d}_{signature}.wav'
        if not target.is_file():
            with tempfile.NamedTemporaryFile(dir=folder, suffix='.wav', delete=False) as temp:
                temporary = Path(temp.name)
            try:
                subprocess.run([M.FFMPEG, '-nostdin', '-y', '-v', 'error', '-ss', str(start / 1000),
                                '-i', str(source), '-t', str((end - start) / 1000),
                                '-map', '0:a:0', '-c:a', 'pcm_s16le', str(temporary)],
                               capture_output=True, check=True, timeout=45)
                if temporary.stat().st_size <= 80:
                    raise ValueError('O trecho original não contém áudio.')
                temporary.replace(target)
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
                raise ValueError('Não foi possível extrair o áudio original deste trecho.') from error
            finally:
                temporary.unlink(missing_ok=True)
    sistema.abrir(target, revelar=True)
    return {'arquivo': target.relative_to(out).as_posix()}


def regenerate_vsl(card_id, mode, profile=None):
    """Cria uma nova VSL sem reutilizar o identificador nem modificar o trabalho de origem."""
    from . import automatico as AUTO, projetos as PROJ, squad as SQ, trocas as T
    if mode not in ('duplicar', 'recomecar'):
        raise ValueError('Escolha duplicar ou recomeçar.')
    original = {} if card_id.startswith('projeto:') else load().get(card_id) or {}
    out = STORAGE.job_folder(card_id.split(':', 1)[1]) if card_id.startswith('projeto:') else project_dir(original)
    if not out or not STORAGE.is_job(out):
        raise ValueError('Projeto não encontrado.')
    source = T.source(out)
    plan, state = _plan(out), AUTO.load(out)
    config = state.get('config') or {}
    meta = PROJ.read_meta(out)
    did = uuid.uuid4().hex[:12]
    name = original.get('titulo') or meta.get('nome') or out.name
    name = name + ' · Cópia' if mode == 'duplicar' else AT.base_title(name) + AT.SUFFIX
    demand = {key: original[key] for key in ('oferta', 'modo_uso', 'forma', 'uso_novo', 'pasta_takes',
                                               'numero_vsl', 'copy', 'tipo_trabalho') if key in original}
    demand.update(id=did, titulo=name, origem='local', criado=_now(), atualizado=_now(),
                  produto_antigo=plan.get('produto') or original.get('produto_antigo') or meta.get('produto', ''),
                  produto_novo=plan.get('produto_novo') or original.get('produto_novo') or meta.get('produto_novo', ''),
                  video_local=str(source), autorizado=False)
    if config.get('demanda'):
        demand['oferta'] = config['demanda']
    if plan.get('somente_valores'):
        demand['tipo_trabalho'] = 'otimizacao'
    form = plan.get('forma') or config.get('forma') or {}
    if form.get('ativo'):
        demand.update(forma=form, uso_novo=form.get('uso_novo', ''))
    if mode == 'recomecar':
        if original:
            demand['tentativa_de'] = original['id']
        with LOCK:
            save(load() | {did: demand | {'bloqueio': {'tipo': 'autorizacao', 'mensagem': AUTH_MESSAGE}}})
        return _public(view(did))

    clone = out.with_name(out.name[:120] + '_copia_' + did)
    with T.LOCK:
        if AUTO.jobs_for(out):
            raise ValueError('Aguarde o processamento terminar antes de duplicar a VSL.')
        try:
            shutil.copytree(out, clone, ignore=shutil.ignore_patterns('*.xml', '*.prproj', SQ.SETUP, 'squad_task.json'))
            PROJ._rewrite_paths(clone, out, clone)
            PROJ.write_meta(clone, nome=name, criado=_now(), demanda=did, demanda_codigo='', squad='', arquivado=False)
            copied_plan = _plan(clone)
            if copied_plan:
                for key in ('entrega', 'entrega_revisao', 'previa'):
                    copied_plan.pop(key, None)
                T.write(T.plan_path(clone), copied_plan)
            copied_auto = AUTO.load(clone)
            if copied_auto:
                copied_auto.update(estado='pausado', pausa_manual=True, entrega=None,
                                   mensagem='Cópia criada. Continue quando quiser.')
                copied_auto.pop('repetir_fala', None)
                T.write(AUTO.path(clone), copied_auto)
            demand.update(pasta=clone.name, video_local=str(T.source(clone)))
            with LOCK:
                save(load() | {did: demand})
        except BaseException:
            shutil.rmtree(clone, ignore_errors=True)
            raise
    return _public(view(did))


def act(card_id, action, body=None, profile=None):
    """Ações da tela da VSL. Cada uma resolve uma pendência e devolve o novo estado."""
    body = body or {}
    if action == 'regerar-vsl':
        return regenerate_vsl(card_id, body.get('modo'), profile)
    if action == 'xml-revisao':
        from . import automatico as AUTO, trocas as T
        if body.get('aceita_audio_original') is not True:
            raise ValueError('Confirme que aceita manter o áudio original nos trechos marcados.')
        out = (STORAGE.job_folder(card_id.split(':', 1)[1]) if card_id.startswith('projeto:')
               else project_dir(load().get(card_id) or {}))
        if not out or not STORAGE.is_job(out):
            raise ValueError('Projeto não encontrado.')
        with T.LOCK:
            state = project_state(out)
            actions = (state.get('acao') or {}, state.get('secundaria') or {})
            if AUTO.jobs_for(out) or not any(a.get('tipo') == 'xml-revisao' for a in actions):
                raise ValueError('A pendência mudou. Atualize a VSL antes de exportar.')
            T.fast_delivery_job(T.M.Job('entrega-rapida', 'XML de revisão', None), out, True,
                                revisao_pendencias=True)
        return detail(card_id)
    if card_id.startswith('projeto:'):
        from . import automatico as AUTO
        out = STORAGE.job_folder(card_id.split(':', 1)[1])
        if not STORAGE.is_job(out):
            raise ValueError('Projeto não encontrado.')
        if action in REVIEWS:
            apply_review(out, action, body)
        elif action in ('retomar', 'gerar-vozes'):
            AUTO.release_voices(out)
        elif action == 'pausar':
            AUTO.pause(out)
        elif action == 'takes':
            # Projeto aberto fora da esteira (sem demanda): a pasta vai direto para o modo automático.
            _use_takes(out, _takes_folder(body.get('pasta')))
        elif action == 'arquivar':
            from . import projetos as PROJ
            value = body.get('valor', True) is not False
            PROJ.write_meta(out, arquivado=value)
            if value:
                AUTO.hold(out)
        else:
            raise ValueError('Ação indisponível para este projeto.')
        return detail(card_id)
    if action == 'montar-ml':
        return _public(start_ml(card_id, cuts=body.get('cortes')))
    if action == 'regenerar':
        from . import automatico as AUTO, trocas as T
        out = project_dir(load().get(card_id) or {})
        if not out or AUTO.active(out):
            raise ValueError('Aguarde o processamento desta VSL terminar.')
        with T.LOCK:
            review = review_for(out, 'Não foi possível gerar esta fala')
            if not review or review['itens'][0]['id'] != body.get('trecho'):
                raise ValueError('A fala pendente mudou. Atualize a VSL.')
            state = AUTO.load(out)
            state['repetir_fala'] = body['trecho']
            T.write(AUTO.path(out), state)
        AUTO.submit(out)
        return _public(view(card_id))
    if action in ('abrir', 'reiniciar'):
        if action == 'reiniciar':
            update(card_id, transcricao_job=None, preparo_job=None, bloqueio=None)
        return _public(open_demand(card_id, profile=profile))
    if action == 'autorizar':
        return _public(open_demand(card_id, authorize=True, profile=profile))
    if action in ('reaproveitar', 'transcrever-de-novo'):
        found = ((load().get(card_id) or {}).get('bloqueio') or {}).get('projeto') or {}
        use = action == 'reaproveitar'
        if use and not found.get('caminho'):
            raise ValueError('O projeto anterior não foi encontrado. Abra a VSL de novo.')
        update(card_id, reaproveitar={'usar': use, 'caminho': found.get('caminho', '') if use else '', 'pasta': found.get('pasta', '')}, bloqueio=None)
        return _public(open_demand(card_id, profile=profile))
    if action == 'previsao-enviada':
        # A task já saiu de "A iniciar" no Squad (previsão enviada pelo site ou por outra tela).
        prevision_sent(card_id[len('squad-'):] if card_id.startswith('squad-') else card_id)
        return _public(view(card_id))
    if action == 'dados':
        set_fields(card_id, body.get('valores') or {})
        return _public(open_demand(card_id, profile=profile))
    if action == 'takes':
        return _public(provide_takes(card_id, body.get('pasta')))
    if action in ('forma-demanda', 'forma-ficha'):
        resolve_form_conflict(card_id, action.split('-')[1])
        return _public(open_demand(card_id, profile=profile))
    if action in REVIEWS:
        out = project_dir(load().get(card_id) or {})
        if not out:
            raise ValueError('O projeto desta VSL ainda não existe.')
        apply_review(out, action, body)
        return _public(view(card_id))
    if action in ('retomar', 'gerar-vozes'):
        return _public(resume(card_id, profile=profile))
    if action == 'pausar':
        return _public(pause(card_id))
    if action == 'arquivar':
        archive(card_id, body.get('valor', True) is not False)
        return _public(view(card_id))
    if action == 'video_local':
        path = Path(str(body.get('caminho') or '').strip())
        if not path.is_absolute() or not path.is_file() or path.suffix.lower() not in MEDIA:
            raise ValueError('Escolha um arquivo de vídeo que exista neste computador.')
        set_fields(card_id, {'video_local': str(path)})
        return _public(open_demand(card_id, profile=profile))
    raise ValueError('Ação inválida.')


def receive_ml_video(did, role, stream, length, name):
    """Vídeo da ML escolhido no computador (o link da task não baixou): fica guardado e a montagem usa ele."""
    from .uploads import receive
    demand = load().get(did)
    if not demand or demand.get('tipo_trabalho') != 'ml':
        raise ValueError('Demanda de microlead não encontrada.')
    if role not in ('inicio', 'fim'):
        raise ValueError('Escolha o vídeo da abertura ou da VSL base.')
    suffix = Path(name).suffix.lower()
    if suffix not in MEDIA:
        raise ValueError('Envie o vídeo (mp4, mov, m4v, mkv ou webm).')
    keep = ROOT / 'videos' / f'{did}-ml-{role}{suffix}'
    keep.parent.mkdir(parents=True, exist_ok=True)
    tmp = keep.with_name(keep.stem + '.' + uuid.uuid4().hex + suffix)
    try:
        receive(stream, length, tmp)
        for old in keep.parent.glob(f'{did}-ml-{role}.*'):
            if old.suffix.lower() in MEDIA and old not in (keep, tmp):
                old.unlink(missing_ok=True)
        tmp.replace(keep)
    finally:
        tmp.unlink(missing_ok=True)
    # O erro da montagem anterior (link que não baixou) deixa de valer: a próxima montagem usa o arquivo.
    update(did, ml_arquivos=dict(demand.get('ml_arquivos') or {}, **{role: str(keep)}),
           ml_nomes=dict(demand.get('ml_nomes') or {}, **{role: Path(name).name[:120]}), bloqueio=None, ml_job=None)
    return view(did)


def receive_video(did, stream, length, name, profile=None):
    """Upload do vídeo pela tela da VSL (quando não foi localizado sozinho). Segue o mesmo caminho do clique na demanda."""
    from .uploads import receive
    if did not in load():
        raise ValueError('Demanda não encontrada.')
    suffix = Path(name).suffix.lower()
    if suffix not in MEDIA:
        raise ValueError('Envie o vídeo da VSL (mp4, mov, m4v, mkv ou webm).')
    keep = ROOT / 'videos' / (did + suffix)
    keep.parent.mkdir(parents=True, exist_ok=True)
    tmp = keep.with_name(keep.stem + '.' + uuid.uuid4().hex + suffix)
    try:
        receive(stream, length, tmp)
        tmp.replace(keep)
    finally:
        tmp.unlink(missing_ok=True)
    update(did, video_local=str(keep), editados=dict(load()[did].get('editados') or {}, video_local=True),
           transcricao_job=None, preparo_job=None, bloqueio=None)
    return _public(open_demand(did, profile=profile))


def transcription_done(did, folder):
    """Chamado pelo app.py ao fim da transcrição: liga a pasta criada à demanda e apaga a cópia enviada."""
    try:
        demand = update(did, pasta=folder)
    except ValueError:
        return
    copy = demand.get('video_local')
    if copy and Path(copy).resolve().is_relative_to((ROOT / 'videos').resolve()):
        Path(copy).unlink(missing_ok=True)
    try:
        from . import projetos as PROJ
        out = project_dir(demand)
        if out:
            PROJ.write_meta(out, demanda=did, demanda_codigo=demand.get('demanda', ''), squad=demand.get('squad', ''))
    except OSError:
        pass
