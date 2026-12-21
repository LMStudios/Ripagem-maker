"""Nome do produto antigo conferido com a transcrição ANTES de buscar as frases.

A transcrição pode escrever o nome falado de outro jeito ("Eregummy" vira "Arigami", "Origami"…).
Buscar com o nome errado troca trechos errados ou deixa trechos de fora. Por isso, em todo fluxo
(manual, piloto automático, esteira, Squad, preparar sozinho):

  - nome não informado: o app sugere o nome que ouviu, com as outras grafias, e espera o editor confirmar;
  - nome informado (digitado, task do Squad): o app confere se a transcrição escreve esse nome. Se não
    escreve, ou se escreve com confiança outro nome bem mais vezes, pergunta antes de buscar.

A sugestão fica salva em <projeto>/produto_confirmar.json (sobrevive a fechar o app e reabrir o projeto)
e some quando o editor confirma. A confirmação é uma só (confirm) para a tela manual e para a esteira.
"""
import json
import os
import re
import uuid
from pathlib import Path

from . import mencoes as MC
from . import produto_detectado as PD

FILE = 'produto_confirmar.json'
MAX_NAME = 80
MAX_SPELLINGS = 20
# write_phrases do app.py (busca e grava as frases); ligado pelo app.py ao iniciar.
SEARCH_PRODUCT = None


# ------------------------------------------------------------------ arquivo da pendência
def path(out):
    return Path(out) / FILE


def load(out):
    try:
        data = json.loads(path(out).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def pending(out):
    return load(out) is not None


def save(out, suggestion):
    target = path(out)
    tmp = target.with_name('.' + target.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        tmp.write_text(json.dumps(suggestion, ensure_ascii=False, indent=1), encoding='utf-8')
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)
    return suggestion


def clear(out):
    path(out).unlink(missing_ok=True)


def public(out):
    """Sugestão para as telas: o que foi salvo e os botões de grafia já marcados ou não."""
    data = load(out)
    if not data:
        return None
    return {k: data.get(k) for k in ('nome', 'grafias', 'mencoes', 'exemplos', 'alternativas', 'origem', 'ouvido', 'fonte', 'novo')} \
        | {'opcoes': chips(data)}


# ------------------------------------------------------------------ leitura da transcrição
_END = re.compile(r"[.?!][\"')\]]*$")
_EDGE = re.compile(r"""^(["'(\[]*)(.*?)([.,;:!?"')\]]*)$""", re.S)
_ABBR = {"dr.", "mr.", "mrs.", "ms.", "vs.", "st.", "jr.", "sr.", "u.s.", "no.", "etc."}


def _sentences(words):
    out, current = [], []
    for w in words:
        if current and w.get('speaker') != current[-1].get('speaker'):
            out.append(current)
            current = []
        current.append(w)
        text = str(w.get('text', ''))
        if _END.search(text) and text.lower() not in _ABBR and not re.fullmatch(r'[A-Za-z]\.', text):
            out.append(current)
            current = []
    if current:
        out.append(current)
    return out


def _tokens(words):
    return [str(w.get('text', '')) for w in words]


def exact_spans(words, names):
    """Trechos (início, tamanho) em que um dos nomes aparece escrito igual (ignora maiúsculas, espaços e pontuação)."""
    names = [n for n in names if MC.compact(n)]
    if not names or not words:
        return []
    return [(i, size) for i, size, _ in MC.spans(_tokens(words), names, approximate=False)]


def exact_hits(words, names):
    return len(exact_spans(words, names))


def examples(words, names, limit=3):
    """Até `limit` frases com o nome, com o trecho do nome destacado: [{inicio_ms, texto, partes:[[texto, destaque]]}]."""
    found = []
    for sentence in _sentences(words):
        spans = exact_spans(sentence, names)
        if not spans:
            continue
        marked = {j for i, size in spans for j in range(i, i + size)}
        parts = []

        def put(text, hit):
            if not text:
                return
            if parts and parts[-1][1] == hit:
                parts[-1][0] += text
            else:
                parts.append([text, hit])
        for k, w in enumerate(sentence):
            text = str(w.get('text', ''))
            hit = k in marked
            if k:
                # O espaço entre as palavras só fica dentro do destaque entre duas palavras destacadas.
                put(' ', hit and (k - 1) in marked)
            if hit:
                # Pontuação colada ao nome ("Arigami.") fica fora do destaque.
                m = _EDGE.match(text)
                lead, word, tail = m.groups() if m and m.group(2) else ('', text, '')
                put(lead, False)
                put(word, True)
                put(tail, False)
            else:
                put(text, False)
        found.append({'inicio_ms': int(sentence[0].get('start') or 0), 'texto': ' '.join(_tokens(sentence)), 'partes': parts})
        if len(found) == limit:
            break
    return found


def _spellings(candidate):
    return list(dict.fromkeys([candidate['nome'], *candidate.get('grafias', [])]))


def _extra_keys(candidate):
    """Chaves do grupo (ex.: erigami escrito só em minúsculas) que não aparecem entre as grafias mostradas."""
    shown = {MC.compact(s) for s in _spellings(candidate)}
    return [k for k in candidate.get('chaves', []) if k and k not in shown]


def heard(words, candidate):
    """O que a transcrição escreveu para um candidato do detector: nome, outras grafias, menções e exemplos."""
    spelled = _spellings(candidate)
    extra = _extra_keys(candidate)
    return {'nome': candidate['nome'], 'grafias': spelled[1:], 'mencoes': int(candidate.get('mencoes') or 0),
            'exemplos': examples(words, spelled + extra), 'chaves': extra}


def _alternative(candidate):
    """Outro nome que o detector agrupou: o botão dele busca o grupo inteiro (ex.: Arigami, Origami e Erigami)."""
    return {'nome': candidate['nome'], 'mencoes': int(candidate.get('mencoes') or 0),
            'grafias': _spellings(candidate)[1:], 'chaves': _extra_keys(candidate)}


def _similar_names(a_names, b_names):
    keys_a = [MC.compact(n) for n in a_names if MC.compact(n)]
    keys_b = [MC.compact(n) for n in b_names if MC.compact(n)]
    return any(PD._similar(a, b) for a in keys_a for b in keys_b)


def _ficha_spellings(product):
    """Grafias já confirmadas deste produto em VSLs anteriores (ficha da equipe, cópia local)."""
    try:
        from . import fichas as FI
        return list((FI.get(product) or {}).get('grafias') or [])
    except Exception:  # noqa: BLE001 - a ficha é ajuda: sem ela, vale só o nome informado
        return []


def _known_product(spellings):
    """Produto de uma ficha que já tem estas grafias confirmadas (ex.: Arigami → Eregummy)."""
    try:
        from . import fichas as FI
        wanted = {MC.compact(s) for s in spellings if MC.compact(s)}
        folder = FI.root()
        if not wanted or not folder.is_dir():
            return ''
        for file in sorted(folder.glob('*.json'))[:500]:
            try:
                data = FI.clean(json.loads(file.read_text(encoding='utf-8')))
            except (OSError, ValueError):
                continue
            learned = {MC.compact(s) for s in data.get('grafias') or []}
            if data.get('produto') and wanted & learned:
                return data['produto']
    except Exception:  # noqa: BLE001
        return ''
    return ''


def _same_product(a_names, b_names):
    """Mesmo produto escrito de outro jeito (Erehoney/EreHoney/Erahoney). Mais estrito que o agrupamento do
    detector: "GlucoTrust" e "GlucoTrust Pro" são produtos diferentes."""
    from difflib import SequenceMatcher
    for a in {MC.compact(n) for n in a_names if MC.compact(n)}:
        for b in {MC.compact(n) for n in b_names if MC.compact(n)}:
            if a == b or (min(len(a), len(b)) >= 5 and PD._sound(a) == PD._sound(b)):
                return True
            if min(len(a), len(b)) >= 6 and abs(len(a) - len(b)) <= 2 and SequenceMatcher(None, a, b, autojunk=False).ratio() >= .86:
                return True
    return False


def keeps_product(d, prod):
    """A VSL já fala do produto novo (ex.: VSL "MOD" do próprio funil): o trabalho é só ajustar os preços.

    Vale quando o produto antigo informado é o novo, ou, sem nome informado, quando o produto mais falado na
    transcrição é o novo. Nesses casos não há produto para trocar nem nome para confirmar."""
    if prod is None or prod.get('otimizacao') or prod.get('demonstracao'):
        return False
    novo = str(prod.get('novo') or '').strip()
    if not MC.compact(novo):
        return False
    product = str(prod.get('product') or '').strip()
    if product:
        return _same_product(MC.names(product, prod.get('aliases', '')), [novo])
    words = MC.transcript_words(d)
    ranked = PD.rank(words) if words else []
    if not ranked:
        return False
    top = ranked[0]
    return int(top.get('mencoes') or 0) >= 2 and _same_product(_spellings(top), [novo])


def suggest(d):
    """Sugestão quando o nome não foi informado: nunca aceita sozinho, o editor confirma."""
    words = MC.transcript_words(d)
    ranked = PD.rank(words) if words else []
    if not ranked:
        return {'origem': 'detectado', 'nome': '', 'grafias': [], 'mencoes': 0, 'exemplos': [], 'alternativas': []}
    top = ranked[0]
    info = heard(words, top)
    known = _known_product(_spellings(top))
    suggestion = {'origem': 'detectado', 'nome': info['nome'], 'grafias': info['grafias'], 'mencoes': info['mencoes'],
                  'exemplos': info['exemplos'], 'chaves': info['chaves'],
                  'alternativas': [_alternative(r) for r in ranked[1:5]]}
    if known and MC.compact(known) != MC.compact(info['nome']):
        # Uma VSL anterior já confirmou que este nome ouvido é o produto da ficha.
        suggestion.update(nome=known, grafias=_spellings(top), ficha=True)
    return suggestion


def check(d, prod):
    """Confere o nome antes da busca. Devolve (sugestão ou None, grafias da ficha achadas na transcrição).

    Sugestão None: segue como antes (nome corroborado pela transcrição, otimização ou sem produto)."""
    if prod is None or prod.get('otimizacao') or prod.get('demonstracao'):
        return None, []
    product = str(prod.get('product') or '').strip()
    if not product:
        return suggest(d), []
    words = MC.transcript_words(d)
    given = MC.names(product, prod.get('aliases', ''))
    learned = [s for s in _ficha_spellings(product) if MC.compact(s) not in {MC.compact(n) for n in given}]
    learned = [s for s in learned if exact_hits(words, [s])]
    hits = exact_hits(words, given + learned)
    ranked = PD.rank(words) if words else []
    top = ranked[0] if ranked else None
    different = bool(top and not _similar_names(_spellings(top) + list(top.get('chaves', [])), given + learned)
                     and top['mencoes'] > hits and not PD.needs_confirmation(ranked))
    if not ((hits == 0 and words) or different):
        return None, learned
    heard_name = None
    given_keys = {MC.compact(n) for n in given}
    if top and any(MC.compact(s) not in given_keys for s in _spellings(top)):
        heard_name = heard(words, top)
        # Marcada por padrão só quando é o mesmo nome escrito de outro jeito ou um nome que o app ouviu com confiança.
        heard_name['marcar'] = _similar_names(_spellings(top), given) or not PD.needs_confirmation(ranked)
    suggestion = {'origem': 'demanda', 'nome': product, 'grafias': [a for a in given[1:]], 'mencoes': hits,
                  'exemplos': examples(words, given + learned), 'ouvido': heard_name,
                  'alternativas': [_alternative(r) for r in ranked[1:5]
                                   if not heard_name or r['nome'] != heard_name['nome']] if ranked else []}
    return suggestion, learned


def current(out):
    """Aba Produto: o nome do produto antigo que o app usa, quantas vezes a transcrição o escreveu e como.

    Serve para conferir (e corrigir) o nome a qualquer momento, não só quando o app pergunta. Com uma confirmação
    pendente, devolve a mesma sugestão do cartão de confirmação."""
    from . import projetos as PROJ, trocas as T
    out = Path(out)
    waiting = public(out)
    if waiting:
        return waiting | {'pendente': True}
    try:
        d = json.loads((out / 'transcricao_bruta.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    plan = T.load(out) if T.plan_path(out).exists() else {}
    meta = PROJ.read_meta(out)
    name = str(plan.get('produto') or meta.get('produto') or '').strip()
    words = MC.transcript_words(d)
    ranked = PD.rank(words) if words else []
    given = MC.names(name, plan.get('produto_aliases', '')) if name else []
    given_keys = {MC.compact(n) for n in given}
    if given:
        top = next((r for r in ranked if _similar_names(_spellings(r) + list(r.get('chaves', [])), given)), None)
    else:
        top = ranked[0] if ranked else None
        name = top['nome'] if top else ''
        given = [name] if name else []
    heard_name = None
    if top and any(MC.compact(s) not in given_keys for s in _spellings(top)):
        heard_name = heard(words, top) | {'marcar': True}
    suggestion = {'origem': 'atual', 'nome': name, 'grafias': given[1:], 'mencoes': exact_hits(words, given) if given else 0,
                  'exemplos': examples(words, given) if given else [], 'ouvido': heard_name,
                  'alternativas': [_alternative(r) for r in ranked[:5] if r is not top][:4],
                  'novo': plan.get('produto_novo') or meta.get('produto_novo', '')}
    return suggestion | {'opcoes': chips(suggestion)}


def chips(suggestion):
    """Grafias mostradas como botões: as do grupo (e as que a transcrição escreveu) marcadas; alternativas desmarcadas.

    O nome sugerido também é um botão marcado (escondido enquanto o campo mostra esse mesmo nome): quando o editor
    corrige o nome (Arigami → Eregummy), o que a transcrição escreveu continua na busca."""
    seen, result = set(), []

    def add(text, checked, count=None, group=(), own=False):
        key = MC.compact(text)
        if not key or key in seen:
            return
        seen.add(key)
        entry = {'texto': text, 'marcada': checked}
        if count:
            entry['mencoes'] = count
        group = [g for g in group if MC.compact(g) and MC.compact(g) != key]
        if group:
            entry['grupo'] = group
        if own:
            entry['nome'] = True
        result.append(entry)
    add(suggestion.get('nome') or '', True, suggestion.get('mencoes'), own=True)
    heard_name = suggestion.get('ouvido') or {}
    if heard_name:
        checked = heard_name.get('marcar', True) is not False
        add(heard_name.get('nome', ''), checked, heard_name.get('mencoes'))
        for s in heard_name.get('grafias') or []:
            add(s, checked)
    for s in suggestion.get('grafias') or []:
        add(s, True)
    for alt in suggestion.get('alternativas') or []:
        add(alt.get('nome', ''), False, alt.get('mencoes'), alt.get('grafias') or ())
    return result


def chip_values(chip):
    """O que um botão marcado manda para a busca: a grafia e, num grupo, as outras grafias dele."""
    return [chip['texto'], *chip.get('grupo', [])]


def _hidden_keys(saved, selected):
    """Chaves dos grupos escolhidos que não aparecem como botão (grafias além das mostradas)."""
    chosen = {MC.compact(s) for s in selected if MC.compact(s)}
    groups = [saved] + [saved.get('ouvido') or {}] + list(saved.get('alternativas') or [])
    keys = []
    for group in groups:
        names = [group.get('nome') or '', *(group.get('grafias') or [])]
        if group.get('chaves') and chosen & {MC.compact(n) for n in names if n}:
            keys.extend(group['chaves'])
    return keys


def waiting_state(prod, suggestion, new_product='', pad_ms=120):
    """Dados salvos com a sugestão: o que a confirmação precisa para buscar sem perguntar de novo."""
    source = 'task' if (prod or {}).get('squad') or (prod or {}).get('esteira') else 'voce'
    automatic = bool((prod or {}).get('automatico'))
    try:
        pad = max(0, min(int(pad_ms), 2000))
    except (TypeError, ValueError):
        pad = 120
    # O piloto automático (esteira, Squad, painel) não usa os cortes de cada frase: a confirmação não corta nada.
    return suggestion | {'novo': new_product or '', 'cortar': bool((prod or {}).get('cut', True)) and not automatic,
                         'pad_ms': pad, 'fonte': source, 'automatico': automatic,
                         'esteira': str((prod or {}).get('esteira') or '')}


# ------------------------------------------------------------------ confirmação (única para todas as telas)
def clean_name(value):
    name = re.sub(r'\s+', ' ', str(value or '')).strip()
    if not 2 <= len(name) <= MAX_NAME:
        raise ValueError('Escreva o nome do produto antigo (2 a 80 caracteres).')
    return name


def clean_spellings(values, name=''):
    if isinstance(values, str):
        values = re.split(r'[,;\n]+', values)
    if not isinstance(values, (list, tuple)):
        raise ValueError('Grafias inválidas.')
    # Um botão de grupo pode mandar "Arigami, Origami, Erigami" num valor só.
    values = [part for value in values for part in (re.split(r'[,;\n]+', value) if isinstance(value, str) else [value])]
    seen, result = {MC.compact(name)}, []
    for value in values:
        text = re.sub(r'\s+', ' ', str(value or '')).strip() if isinstance(value, (str, int, float)) else ''
        key = MC.compact(text)
        if not key or key in seen or len(text) > MAX_NAME or MC.is_drug(text):
            continue
        seen.add(key)
        result.append(text)
    return result[:MAX_SPELLINGS]


def to_prices(out, product, saved=None):
    """Transforma o trabalho em otimização de preços (a VSL já fala do produto novo) e segue sozinho."""
    from . import automatico as AUTO, otimizacao as OT, projetos as PROJ, trocas as T
    out = Path(out)
    OT.prepare(out, product)
    PROJ.write_meta(out, tipo='otimizacao', nome=f'{product} · Otimização', produto=product)
    clear(out)
    did = (saved or {}).get('esteira') or PROJ.read_meta(out).get('esteira')
    if did:
        try:
            from . import esteira
            esteira.update(did, tipo_trabalho='otimizacao', otimizacao_detectada=True)
        except (ValueError, OSError):
            pass
    resume = False
    with T.LOCK:
        state = AUTO.load(out)
        if state and state.get('estado') != 'concluido':
            resume = bool(state.pop('aguardando_nome', False)) and not state.get('pausa_manual')
            state.update(produto=product, textos=False)
            state['mensagem'] = ('É o produto novo: só os preços serão ajustados. Continuando sozinho.' if resume
                                 else 'É o produto novo: só os preços serão ajustados. Clique em Continuar para seguir.')
            T.write(AUTO.path(out), state)
    resumed = False
    if resume:
        try:
            AUTO.submit(out)
            resumed = True
        except ValueError:
            pass
    return {'frases': [], 'resumo': f'A VSL já fala de {product}: só os preços e kits mudam.', 'produto': product,
            'produto_aliases': '', 'produto_novo': product, 'otimizacao': True, 'automatico_retomado': resumed}


def confirm(out, nome, grafias=(), novo=None):
    """O editor confirmou o nome: busca as frases com ele e as grafias marcadas e continua sozinho.

    Usada pela tela manual, pelo piloto automático e pela esteira. Devolve {frases, resumo, produto, ...}."""
    from . import automatico as AUTO, deteccao_visual as DV, otimizacao as OT, projetos as PROJ, trocas as T
    out = Path(out)
    nome = clean_name(nome)
    grafias = clean_spellings(grafias, nome)
    saved = load(out) or {}
    if OT.active(out):
        raise ValueError('Este trabalho altera somente preços e kits. A busca por menções ao produto está desativada.')
    if AUTO.active(out):
        raise ValueError('Aguarde o processamento desta VSL terminar.')
    meta = PROJ.read_meta(out)
    plan = T.load(out) if T.plan_path(out).exists() else {}
    novo = re.sub(r'\s+', ' ', str(novo or saved.get('novo') or plan.get('produto_novo') or meta.get('produto_novo') or '')).strip()
    if novo and _same_product([nome], [novo]):
        # O editor confirmou que a VSL já fala do produto novo: não há o que trocar, só os preços.
        return to_prices(out, novo, saved)
    search = SEARCH_PRODUCT
    if search is None:
        from . import esteira
        search = esteira.SEARCH_PRODUCT
    if search is None:
        raise RuntimeError('O processamento local ainda está iniciando. Tente novamente em instantes.')
    hidden = clean_spellings(_hidden_keys(saved, [nome, *grafias]), nome) if saved else []
    aliases = ', '.join(dict.fromkeys(grafias + [k for k in hidden if MC.compact(k) not in {MC.compact(g) for g in grafias}]))
    raw = json.loads((out / 'transcricao_bruta.json').read_text(encoding='utf-8'))
    automatic = bool(saved.get('automatico')) or bool(AUTO.load(out))
    # Cortar o áudio de cada frase só no fluxo manual (o piloto automático não usa esses cortes).
    cut = bool(saved.get('cortar', False)) and not automatic
    frases, resumo = search(out, raw, nome, aliases, novo, cut, int(saved.get('pad_ms', 120) or 0))
    with T.LOCK:
        T.build(out, nome, plan.get('incluir_precos', False))
        DV.confirm_product(out, nome, aliases)
        PROJ.write_meta(out, nome=PROJ.display_name(nome, novo or meta.get('produto_novo', ''), out.name), produto=nome)
        clear(out)
        state = AUTO.load(out)
        resume = False
        if state and state.get('estado') != 'concluido':
            resume = bool(state.pop('aguardando_nome', False)) and not state.get('pausa_manual')
            state.update(produto=nome, textos=False)
            if resume:
                state.update(estado='pausado', mensagem='Nome confirmado. Continuando sozinho.')
            elif state.get('mensagem') == AUTO.NAME_MESSAGE:
                # Pausada por você (ou arquivada): o nome já vale, mas a execução só segue quando você mandar.
                state['mensagem'] = 'Nome confirmado. Clique em Continuar para seguir.'
            T.write(AUTO.path(out), state)
    try:
        from . import fichas as FI
        if grafias:
            FI.learn_spellings(nome, grafias)
    except Exception:  # noqa: BLE001 - aprender é ajuda: a confirmação já valeu
        pass
    resumed = False
    if resume:
        try:
            AUTO.submit(out)
            resumed = True
        except ValueError:
            pass
    elif not state and not automatic:
        # Fluxo manual: a busca do produto na imagem começa como quando o nome já vinha informado.
        try:
            DV.automatic(out)
        except Exception:  # noqa: BLE001 - a busca visual pode ser pedida depois na etapa Takes
            pass
    return {'frases': frases, 'resumo': resumo, 'produto': nome, 'produto_aliases': aliases, 'produto_novo': novo,
            'automatico_retomado': resumed}
