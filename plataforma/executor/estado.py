"""Fonte de verdade de cada projeto do executor.

Um projeto é uma pasta com estado.json (estado atual, gravado de uma vez) e eventos.jsonl
(histórico só de acréscimo). Toda alteração passa por `alterar`, que trava o projeto, confere a
versão esperada e incrementa a versão. Uma decisão tomada sobre uma versão antiga é rejeitada com
`Conflito`, para que duas telas abertas não se sobrescrevam.
"""
import contextlib
import copy
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from ..diagnostico import atomic_text
from . import VERSAO_EXECUTOR

ETAPAS = [
    ('entrada', 'Entrada e proxy'),
    ('transcricao', 'Transcrição'),
    ('roteiro', 'Menções no roteiro'),
    ('voz', 'Vozes'),
    ('visual', 'Pote novo'),
    ('legenda', 'Legenda gravada'),
    ('montagem', 'Lista de cortes'),
    ('previa', 'Prévia'),
    ('revisao', 'Revisão'),
    ('render', 'Render final'),
    ('auditoria', 'Auditoria do MP4'),
]
NOMES_ETAPAS = dict(ETAPAS)

# Estados do projeto. "aguardando_revisao", "pronto_para_render" e "alertas_auditoria" esperam o editor.
ESTADOS = {'na_fila', 'executando', 'aguardando_revisao', 'pronto_para_render', 'renderizando', 'alertas_auditoria',
           'entregue', 'pausado', 'cancelado', 'erro'}
DERIVADAS_DA_MONTAGEM = ('montagem', 'previa', 'render', 'auditoria')
ACOES = {'aprovar', 'corrigir', 'manter_original', 'reabrir'}
DECISAO_POR_ACAO = {'aprovar': 'aprovada', 'corrigir': 'corrigida', 'manter_original': 'mantido_original'}
VERSAO_REGRA = 'troca-nome-1'

_LOCKS = {}
_LOCKS_GUARD = threading.Lock()


class Conflito(RuntimeError):
    """A decisão foi tomada sobre uma versão que já não é a atual."""


class NaoEncontrado(KeyError):
    pass


def agora():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def raiz():
    configurada = os.environ.get('RIPAGEM_EXECUTOR_DIR')
    if configurada:
        return Path(configurada).expanduser()
    from .. import armazenamento as STORAGE
    return STORAGE.PROJECT / 'plataforma' / 'workspace' / 'executor'


def pasta(pid):
    if not re.fullmatch(r'rp-[0-9]{8}-[0-9a-f]{6}', str(pid or '')):
        raise NaoEncontrado(f'Projeto inválido: {pid!r}')
    return raiz() / 'projetos' / pid


def _arquivo(pid):
    return pasta(pid) / 'estado.json'


def digest(*partes):
    texto = json.dumps(partes, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(texto.encode()).hexdigest()[:20]


def sha256_arquivo(path, bloco=1 << 20):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for parte in iter(lambda: f.read(bloco), b''):
            h.update(parte)
    return h.hexdigest()


def identidade_conteudo(path, amostra=8 << 20):
    """Identifica um arquivo grande pelo conteúdo sem ler tudo: tamanho + início, meio e fim."""
    path = Path(path)
    tamanho = path.stat().st_size
    h = hashlib.sha256(str(tamanho).encode())
    with open(path, 'rb') as f:
        for posicao in (0, max(0, tamanho // 2 - amostra // 2), max(0, tamanho - amostra)):
            f.seek(posicao)
            h.update(f.read(amostra))
    return 'amostra-sha256:' + h.hexdigest()


@contextlib.contextmanager
def _trava(pid):
    """Trava entre threads e entre processos (CLI e servidor podem gravar o mesmo projeto)."""
    with _LOCKS_GUARD:
        lock = _LOCKS.setdefault(pid, threading.RLock())
    with lock:
        caminho = pasta(pid) / '.trava'
        caminho.parent.mkdir(parents=True, exist_ok=True)
        with open(caminho, 'a+b') as f:
            if os.name == 'nt':
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
                try:
                    yield
                finally:
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    fcntl.flock(f.fileno(), fcntl.LOCK_UN)


@contextlib.contextmanager
def execucao_exclusiva(pid):
    """Só um coordenador por projeto (CLI e servidor podem pedir ao mesmo tempo)."""
    caminho = pasta(pid) / '.executando'
    with open(caminho, 'a+b') as f:
        try:
            if os.name == 'nt':
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError(f'O projeto {pid} já está sendo executado.') from None
        try:
            yield
        finally:
            if os.name == 'nt':
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)


def ler(pid):
    try:
        return json.loads(_arquivo(pid).read_text(encoding='utf-8'))
    except FileNotFoundError:
        raise NaoEncontrado(f'Projeto {pid} não encontrado.') from None


def _evento(pid, tipo, dados):
    linha = json.dumps({'em': agora(), 'tipo': tipo, **dados}, ensure_ascii=False, default=str)
    with open(pasta(pid) / 'eventos.jsonl', 'a', encoding='utf-8') as f:
        f.write(linha + '\n')


def eventos(pid):
    caminho = pasta(pid) / 'eventos.jsonl'
    if not caminho.exists():
        return []
    return [json.loads(l) for l in caminho.read_text(encoding='utf-8').splitlines() if l.strip()]


def _gravar(pid, estado):
    atomic_text(_arquivo(pid), json.dumps(estado, ensure_ascii=False, indent=1, default=str))


def criar(*, fonte, produto_antigo, produto_novo, modo='troca', simulacao=True, teto_usd=0.0,
          recorte=None, transcricao=None, referencia_pote=None, voz=None, origem='cli'):
    pid = 'rp-' + datetime.now().strftime('%Y%m%d') + '-' + uuid.uuid4().hex[:6]
    estado = {
        'id': pid,
        'revisao': 'r1',
        'versao': 1,
        'versao_executor': VERSAO_EXECUTOR,
        'criado_em': agora(),
        'atualizado_em': agora(),
        'origem': origem,
        'estado': 'na_fila',
        'etapa': 'entrada',
        'controle': {'pausar': False, 'cancelar': False},
        'pedido': {
            'fonte': str(fonte), 'produto_antigo': produto_antigo, 'produto_novo': produto_novo,
            'modo': modo, 'recorte': recorte, 'transcricao': transcricao,
            'referencia_pote': referencia_pote, 'voz': voz,
        },
        'simulacao': bool(simulacao),
        'custo': {'teto_usd': float(teto_usd or 0), 'previsto_usd': 0.0, 'gasto_usd': 0.0,
                  'economia_reuso_usd': 0.0, 'chamadas_pagas': 0},
        'etapas': {k: {'status': 'pendente'} for k, _ in ETAPAS},  # etapas novas entram por setdefault
        'dependencias': {},
        'fonte': {},
        'transcricao': {},
        'pendencias': [],
        'cortes': [],
        'saidas': {},
        'acessos': [],
        'erros': [],
        'medicao': {'inicio': time.time(), 'espera_servico_s': 0.0, 'trabalho_ativo_s': 0.0,
                    'intervencoes_humanas': 0},
    }
    pasta(pid).mkdir(parents=True, exist_ok=False)
    with _trava(pid):
        _gravar(pid, estado)
        _evento(pid, 'criado', {'pedido': estado['pedido'], 'simulacao': estado['simulacao']})
    return estado


def alterar(pid, fn, *, versao=None, evento=None):
    """Lê, aplica `fn(estado)` e grava com versão + 1. Com `versao`, rejeita se ela não for a atual."""
    with _trava(pid):
        estado = ler(pid)
        if versao is not None and int(versao) != estado['versao']:
            raise Conflito(f'O projeto mudou desde que você abriu (versão {versao}, atual {estado["versao"]}). '
                           'Atualize a tela e decida de novo.')
        anterior = copy.deepcopy(estado)
        resultado = fn(estado)
        if estado != anterior:
            estado['versao'] = anterior['versao'] + 1
            estado['atualizado_em'] = agora()
            _gravar(pid, estado)
            if evento:
                _evento(pid, evento[0], {'versao': estado['versao'], **evento[1]})
        return estado if resultado is None else resultado


def listar():
    base = raiz() / 'projetos'
    if not base.exists():
        return []
    projetos = []
    for p in sorted(base.iterdir(), reverse=True):
        try:
            projetos.append(ler(p.name))
        except (NaoEncontrado, json.JSONDecodeError):
            continue
    return projetos


# ------------------------------------------------------------------ etapas e cache

def marcar_etapa(estado, etapa, status, **extra):
    info = estado['etapas'].setdefault(etapa, {})
    info.update(status=status, em=agora(), **extra)
    if status in ('executando', 'erro', 'aguardando'):
        estado['etapa'] = etapa


def reutilizavel(estado, etapa, chave):
    info = estado['etapas'].get(etapa) or {}
    return info.get('status') == 'concluida' and info.get('chave') == chave


def invalidar(estado, *etapas):
    for etapa in etapas:
        info = estado['etapas'].setdefault(etapa, {})
        if info.get('status') == 'concluida':
            info.update(status='pendente', chave=None, invalidada_em=agora())


def final_desatualizado(estado):
    """Se o render final perdeu a validade, o vídeo fica como anterior até o novo render (sem auditoria)."""
    if (estado['etapas'].get('render') or {}).get('status') != 'concluida' and estado['saidas'].get('final'):
        estado['saidas']['final_anterior'] = estado['saidas'].pop('final')
        estado['saidas'].pop('auditoria', None)


def dependencia(estado, nome, status, detalhe=''):
    assert status in ('validada', 'simulada', 'pendente', 'falhou')
    estado['dependencias'][nome] = {'status': status, 'detalhe': detalhe, 'em': agora()}


# ------------------------------------------------------------------ decisões

def contadores(estado):
    pend = estado.get('pendencias') or []
    decididas = [p for p in pend if p.get('decisao')]
    return {
        'detectado': len(pend),
        'substituido': sum(1 for p in pend if p.get('decisao') != 'mantido_original' and (p.get('voz') or {}).get('arquivo')),
        'conferido': len(decididas),
        'pendente': len(pend) - len(decididas),
    }


def decidir(pid, pendencia_id, acao, *, versao, responsavel='editor', motivo='', texto_novo=None):
    if acao not in ACOES:
        raise ValueError(f'Ação inválida: {acao}. Use aprovar, corrigir, manter_original ou reabrir.')
    if acao == 'manter_original' and not str(motivo or '').strip():
        motivo = 'Editor manteve o original.'

    def aplicar(estado):
        if estado['estado'] in ('cancelado',):
            raise RuntimeError('Projeto cancelado: retome antes de decidir.')
        alvo = next((p for p in estado['pendencias'] if p['id'] == pendencia_id), None)
        if alvo is None:
            raise NaoEncontrado(f'Pendência {pendencia_id} não existe neste projeto.')
        historico = alvo.setdefault('historico', [])
        historico.append({k: alvo.get(k) for k in ('decisao', 'texto_novo', 'responsavel', 'decidido_em', 'motivo')})
        estado['medicao']['intervencoes_humanas'] += 1
        if acao == 'reabrir':
            alvo.update(decisao=None, decidido_em=None, responsavel=None, motivo=None)
        elif acao == 'corrigir':
            novo = str(texto_novo or '').strip()
            if not novo:
                raise ValueError('Informe o texto corrigido.')
            mudou = novo != alvo['texto_novo']
            alvo.update(texto_novo=novo, decisao='corrigida', responsavel=responsavel,
                        decidido_em=agora(), motivo=motivo or 'Texto corrigido pelo editor.')
            if '[' in novo and ']' in novo[novo.index('['):]:
                alvo['substituto'] = novo[novo.index('[') + 1:novo.index(']', novo.index('['))].strip()
            if mudou:
                # Mudança de texto invalida só a voz deste trecho e o que deriva dela.
                alvo['voz'] = {'status': 'pendente', 'invalidada_em': agora()}
                invalidar(estado, 'voz', 'legenda', *DERIVADAS_DA_MONTAGEM)
                estado['estado'] = 'na_fila'
        else:
            alvo.update(decisao=DECISAO_POR_ACAO[acao], responsavel=responsavel, decidido_em=agora(),
                        motivo=motivo or None)
            if acao == 'manter_original' or historico[-1].get('decisao') == 'mantido_original':
                invalidar(estado, *DERIVADAS_DA_MONTAGEM)
                estado['estado'] = 'na_fila'
        if acao == 'reabrir' and historico[-1].get('decisao') == 'mantido_original':
            invalidar(estado, *DERIVADAS_DA_MONTAGEM)
            estado['estado'] = 'na_fila'
        if estado['estado'] in ('aguardando_revisao', 'pronto_para_render', 'alertas_auditoria', 'entregue'):
            invalidar(estado, 'render', 'auditoria')
            estado['estado'] = 'pronto_para_render' if contadores(estado)['pendente'] == 0 else 'aguardando_revisao'
        final_desatualizado(estado)
        return None

    return alterar(pid, aplicar, versao=versao,
                   evento=('decisao', {'pendencia': pendencia_id, 'acao': acao, 'responsavel': responsavel,
                                       'motivo': motivo, 'texto_novo': texto_novo}))


# ------------------------------------------------------------------ acesso à revisão

def criar_acesso(pid, horas=24.0, rotulo=''):
    """Gera um token novo só para este projeto. Guarda apenas o hash; o token sai uma vez."""
    token = secrets.token_urlsafe(32)
    registro = {'hash': hashlib.sha256(token.encode()).hexdigest(), 'expira': time.time() + horas * 3600,
                'criado_em': agora(), 'rotulo': rotulo}

    def aplicar(estado):
        estado['acessos'] = [a for a in estado.get('acessos', []) if a['expira'] > time.time()] + [registro]

    alterar(pid, aplicar, evento=('acesso_criado', {'expira_em_h': horas, 'rotulo': rotulo}))
    return token


def acesso_valido(pid, token):
    if not token:
        return False
    try:
        estado = ler(pid)
    except NaoEncontrado:
        return False
    h = hashlib.sha256(str(token).encode()).hexdigest()
    return any(hmac.compare_digest(h, a['hash']) and a['expira'] > time.time() for a in estado.get('acessos', []))


def revogar_acessos(pid):
    alterar(pid, lambda e: e.update(acessos=[]), evento=('acessos_revogados', {}))


# ------------------------------------------------------------------ resumo para a skill

def proxima_acao(estado):
    s = estado['estado']
    c = contadores(estado)
    if s == 'erro':
        ultimo = (estado.get('erros') or [{}])[-1]
        return f'Corrigir o erro em "{NOMES_ETAPAS.get(ultimo.get("etapa"), "?")}" e rodar /ripagem retomar.'
    if s == 'pausado':
        return 'Projeto pausado: /ripagem retomar para continuar.'
    if s == 'cancelado':
        return 'Projeto cancelado. /ripagem retomar reabre a partir da última etapa salva.'
    if s in ('na_fila', 'executando'):
        return 'Aguardar o executor terminar a etapa atual.'
    if s == 'renderizando':
        return 'Aguardar o render final e a auditoria do MP4.'
    if s == 'aguardando_revisao':
        return f'Revisar {c["pendente"]} pendência(s) na tela de revisão.'
    if s == 'pronto_para_render':
        return 'Tudo conferido: "Aprovar e renderizar" na tela ou /ripagem renderizar.'
    if s == 'alertas_auditoria':
        n = ((estado.get('saidas') or {}).get('auditoria') or {}).get('alertas', 0)
        return f'A auditoria do MP4 apontou {n} alerta(s): corrija o trecho ou aceite com motivo.'
    if s == 'entregue':
        return 'Vídeo final pronto: baixe pela tela (o XML do Premiere é opcional).'
    return '—'


def resumo(estado, link=None):
    c = contadores(estado)
    etapas = estado['etapas']
    concluidas = sum(1 for k, _ in ETAPAS if (etapas.get(k) or {}).get('status') == 'concluida')
    abertas = [p for p in estado['pendencias'] if not p.get('decisao')]
    return {
        'projeto': estado['id'],
        'revisao': estado['revisao'],
        'versao': estado['versao'],
        'estado': estado['estado'],
        'etapa': NOMES_ETAPAS.get(estado['etapa'], estado['etapa']),
        'etapas_concluidas': f'{concluidas}/{len(ETAPAS)}',
        'contadores': c,
        'pendencias': [f'{p["id"]} {p["tempo"]["inicio"]:.2f}s "{p["trecho"]}" → "{p["substituto"]}"' for p in abertas],
        'proxima_acao': proxima_acao(estado),
        'link_revisao': link,
        'simulacao': estado['simulacao'],
        'custo': estado['custo'],
        'dependencias': {k: v['status'] for k, v in estado['dependencias'].items()},
        'saidas': estado['saidas'],
    }


def texto_resumo(r):
    c = r['contadores']
    linhas = [
        f'Projeto: {r["projeto"]} ({r["revisao"]}, versão {r["versao"]}){" · SIMULAÇÃO" if r["simulacao"] else ""}',
        f'Estado: {r["estado"]} · Etapa: {r["etapa"]} · Etapas concluídas: {r["etapas_concluidas"]}',
        f'Trechos: {c["detectado"]} detectados · {c["substituido"]} substituídos · {c["conferido"]} conferidos · {c["pendente"]} pendentes',
    ]
    if r['pendencias']:
        linhas.append('Pendências:')
        linhas += [f'  - {p}' for p in r['pendencias'][:10]]
        if len(r['pendencias']) > 10:
            linhas.append(f'  … e mais {len(r["pendencias"]) - 10}')
    custo = r['custo']
    linhas.append(f'Custo: gasto US$ {custo["gasto_usd"]:.2f} · previsto US$ {custo["previsto_usd"]:.2f} · '
                  f'teto US$ {custo["teto_usd"]:.2f} · chamadas pagas {custo["chamadas_pagas"]}')
    if r['dependencias']:
        linhas.append('Dependências: ' + ', '.join(f'{k}={v}' for k, v in r['dependencias'].items()))
    linhas.append(f'Próxima ação: {r["proxima_acao"]}')
    if r.get('link_revisao'):
        linhas.append(f'Revisão: {r["link_revisao"]}')
    if r['saidas'].get('final'):
        aud = r['saidas'].get('auditoria') or {}
        linhas.append(f'Vídeo final: {r["saidas"]["final"]} · auditoria: {aud.get("status", "—")}'
                      + (f' ({aud.get("alertas")} alerta(s))' if aud.get('alertas') else ''))
    if r['saidas'].get('xml'):
        linhas.append(f'XML (opcional): {r["saidas"]["xml"]}')
    return '\n'.join(linhas)
