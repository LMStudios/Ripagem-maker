"""Coordenador: único responsável por gravar a montagem.

`executar(pid)` percorre as etapas na ordem e pula as já concluídas com a mesma chave de entrada
(entrada + configuração + versão). Entre etapas confere pausa e cancelamento; um erro fica
registrado com a etapa e a retomada continua dela, sem refazer o que já valia.
"""
import json
import os
import shutil
import time
import traceback
from pathlib import Path

from .. import mencoes as MN
from ..ml_core import FFMPEG
from . import VERSAO_EXECUTOR
from . import adaptadores as AD
from . import auditoria as AUD
from . import cortes as CT
from . import legenda_gravada as LG
from . import render as RD
from . import srt as SRT
from . import estado as EST

CONTEXTO_PALAVRAS = 8


class Interrompido(Exception):
    pass


def iniciar(*, video, produto_antigo, produto_novo, inicio=None, fim=None, transcricao=None,
            referencia_pote=None, voz=None, simulacao=True, teto_usd=0.0, modo='troca', origem='cli'):
    video = Path(video).expanduser()
    if not video.is_file():
        raise FileNotFoundError(f'Vídeo não encontrado: {video}')
    if not str(produto_antigo or '').strip() or not str(produto_novo or '').strip():
        raise ValueError('Informe o produto antigo e o produto novo.')
    if not simulacao:
        raise ValueError('Esta versão do executor roda só em modo de simulação (sem chamadas pagas).')
    recorte = None
    if inicio is not None or fim is not None:
        recorte = {'inicio': float(inicio or 0), 'fim': float(fim) if fim is not None else None}
        if recorte['fim'] is not None and recorte['fim'] <= recorte['inicio']:
            raise ValueError('O fim do recorte precisa ser depois do início.')
    estado = EST.criar(fonte=video, produto_antigo=produto_antigo.strip(), produto_novo=produto_novo.strip(),
                       modo=modo, simulacao=simulacao, teto_usd=teto_usd, recorte=recorte,
                       transcricao=str(Path(transcricao).expanduser()) if transcricao else None,
                       referencia_pote=str(Path(referencia_pote).expanduser()) if referencia_pote else None,
                       voz=voz, origem=origem)
    return estado['id']


def _conferir_controle(pid):
    estado = EST.ler(pid)
    if estado['controle'].get('cancelar'):
        raise Interrompido('cancelado')
    if estado['controle'].get('pausar'):
        raise Interrompido('pausado')
    return estado


def _etapa(pid, nome, chave, fn):
    """Roda `fn(estado) -> mudanças` se a etapa não estiver concluída com a mesma chave."""
    estado = _conferir_controle(pid)
    if EST.reutilizavel(estado, nome, chave):
        return estado
    EST.alterar(pid, lambda e: (EST.marcar_etapa(e, nome, 'executando'),
                                e.update(estado='renderizando' if e['estado'] == 'renderizando' else 'executando')),
                evento=('etapa_iniciada', {'etapa': nome}))
    t0 = time.time()
    aplicar = fn(EST.ler(pid))
    gasto = round(time.time() - t0, 2)

    def concluir(e):
        aplicar(e)
        EST.marcar_etapa(e, nome, 'concluida', chave=chave, segundos=gasto)
        e['medicao']['trabalho_ativo_s'] = round(e['medicao'].get('trabalho_ativo_s', 0) + gasto, 2)

    return EST.alterar(pid, concluir, evento=('etapa_concluida', {'etapa': nome, 'segundos': gasto}))


# ------------------------------------------------------------------ etapas

def _entrada(pid):
    def fn(estado):
        pasta = EST.pasta(pid) / 'fonte'
        pasta.mkdir(exist_ok=True)
        pedido = estado['pedido']
        original = Path(pedido['fonte'])
        identidade = EST.identidade_conteudo(original)
        recorte = pedido.get('recorte')
        arquivo = pasta / ('recorte' + original.suffix.lower() if recorte else 'original' + original.suffix.lower())
        if recorte:
            cmd = [FFMPEG, '-v', 'error', '-y', '-ss', f'{recorte["inicio"]:.3f}', '-i', str(original)]
            if recorte['fim'] is not None:
                cmd += ['-t', f'{recorte["fim"] - recorte["inicio"]:.3f}']
            AD.rodar(cmd + ['-c:v', 'libx264', '-preset', 'fast', '-crf', '16', '-pix_fmt', 'yuv420p',
                            '-c:a', 'pcm_s16le', '-ar', '48000', arquivo.with_suffix('.mov').as_posix()])
            arquivo = arquivo.with_suffix('.mov')
        else:
            # Sem recorte o original é só referenciado (nunca copiado nem alterado).
            arquivo = original
        if arquivo != original:
            os.chmod(arquivo, 0o444)  # cópia de trabalho imutável
        info = AD.sondar(arquivo)
        info_original = AD.sondar(original) if arquivo != original else info
        proxy = pasta / 'proxy.mp4'
        AD.rodar([FFMPEG, '-v', 'error', '-y', '-i', str(arquivo), '-vf', 'scale=-2:540', '-c:v', 'libx264',
                  '-preset', 'veryfast', '-crf', '28', '-g', str(max(1, round(info['fps'] or 30))),
                  '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart', str(proxy)])
        pinfo = AD.sondar(proxy)
        if abs(pinfo['duracao'] - info['duracao']) > 1.5 / max(info['fps'], 1):
            raise RuntimeError(f'Proxy fora de sincronia: {pinfo["duracao"]:.3f}s contra {info["duracao"]:.3f}s.')

        def aplicar(e):
            e['fonte'] = {'original': str(original), 'identidade_original': identidade,
                          'recorte': recorte, 'arquivo': str(arquivo),
                          'sha256': EST.sha256_arquivo(arquivo) if arquivo != original else None,
                          'duracao': info['duracao'], 'fps': info['fps'], 'fps_frac': info.get('fps_frac'),
                          'bitrate_video': info_original.get('bitrate_video'), 'largura': info['largura'],
                          'altura': info['altura'], 'canais': info['canais'],
                          'proxy': str(proxy), 'proxy_largura': pinfo['largura'], 'proxy_altura': pinfo['altura']}
            EST.dependencia(e, 'ffmpeg', 'validada', 'recorte, proxy e sondagem')
        return aplicar

    pedido = EST.ler(pid)['pedido']
    original = Path(pedido['fonte'])
    chave = EST.digest('entrada', VERSAO_EXECUTOR, EST.identidade_conteudo(original), pedido.get('recorte'))
    return _etapa(pid, 'entrada', chave, fn)


def _transcricao(pid):
    def fn(estado):
        pedido, fonte = estado['pedido'], estado['fonte']
        destino = EST.pasta(pid) / 'transcricao.json'
        if pedido.get('transcricao'):
            r = fonte.get('recorte') or {}
            res = AD.transcricao_de_arquivo(pedido['transcricao'], r.get('inicio', 0.0), r.get('fim'))
        else:
            t0 = time.time()
            res = AD.transcrever_local(fonte['arquivo'], destino)
            res['segundos'] = round(time.time() - t0, 1)
        destino.write_text(json.dumps({'words': res['palavras'], 'language': res['idioma']}, ensure_ascii=False),
                           encoding='utf-8')

        def aplicar(e):
            e['transcricao'] = {k: v for k, v in res.items() if k != 'palavras'} | {
                'arquivo': str(destino), 'palavras': len(res['palavras'])}
            EST.dependencia(e, 'transcricao', res['status'], res['motor'] or '')
            EST.dependencia(e, 'speakers', 'validada' if res['speakers'] else 'pendente',
                            'Whisper local não separa speakers; AssemblyAI (pago) ou importação resolvem.')
        return aplicar

    e = EST.ler(pid)
    chave = EST.digest('transcricao', e['fonte'].get('sha256') or e['fonte'].get('identidade_original'),
                       e['fonte'].get('recorte'), e['pedido'].get('transcricao'))
    return _etapa(pid, 'transcricao', chave, fn)


def localizar(palavras, produto_antigo, produto_novo):
    """Menções do produto antigo, protegendo antes o nome novo completo.

    Ex.: novo "Glycoreset Pro" e antigo "Glycoreset": "Glycoreset Pro" é protegido e não vira pendência,
    mas um "Glycoreset" isolado continua visível."""
    protegidos = set()
    for a, n, sc in MN.timed_spans(palavras, [produto_novo], approximate=False):
        protegidos.update(range(a, a + n))
    achados = []
    for a, n, sc in MN.timed_spans(palavras, [produto_antigo]):
        if set(range(a, a + n)) & protegidos:
            continue
        achados.append((a, n, sc))
    return achados


def _pontuacao(texto):
    final = ''
    while texto and texto[-1] in ',.;:!?…':
        final = texto[-1] + final
        texto = texto[:-1]
    return final


def _roteiro(pid):
    def fn(estado):
        dados = json.loads(Path(estado['transcricao']['arquivo']).read_text(encoding='utf-8'))
        palavras = dados['words']
        antigo, novo = estado['pedido']['produto_antigo'], estado['pedido']['produto_novo']
        anteriores = {p['id']: p for p in estado['pendencias']}
        pendencias = []
        for a, n, sc in localizar(palavras, antigo, novo):
            trecho_palavras = palavras[a:a + n]
            trecho = ' '.join(w['w'] for w in trecho_palavras)
            sufixo = _pontuacao(trecho_palavras[-1]['w'])
            substituto = novo + sufixo
            antes = ' '.join(w['w'] for w in palavras[max(0, a - CONTEXTO_PALAVRAS):a])
            depois = ' '.join(w['w'] for w in palavras[a + n:a + n + CONTEXTO_PALAVRAS])
            inicio, fim = trecho_palavras[0]['s'], trecho_palavras[-1]['e']
            pid_p = 'p-' + EST.digest(estado['fonte'].get('sha256'), round(inicio * 1000), trecho)[:8]
            velha = anteriores.get(pid_p) or {}
            motivo = None if sc >= 1.0 else f'Grafia aproximada ({sc:.2f}): confirme que é o produto antigo.'
            pendencias.append(velha | {
                'id': pid_p, 'tipo': 'nome_produto', 'versao_regra': EST.VERSAO_REGRA,
                'tempo': {'inicio': round(inicio, 3), 'fim': round(fim, 3)},
                'tempo_final': {'inicio': round(inicio, 3), 'fim': round(fim, 3)},
                'speaker': trecho_palavras[0].get('speaker') or 'não identificado',
                'trecho': trecho, 'substituto': velha.get('substituto') or substituto,
                'texto_original': f'{antes} [{trecho}] {depois}'.strip(),
                'texto_novo': velha.get('texto_novo') or f'{antes} [{substituto}] {depois}'.strip(),
                'confianca': sc, 'motivo_revisao': motivo,
                'evidencia': {'fonte': 'transcricao', 'palavras': [a, a + n],
                              'probabilidade_media': round(sum(w.get('p', 1) for w in trecho_palavras) / n, 3)},
            })

        def aplicar(e):
            e['pendencias'] = pendencias
        return aplicar

    e = EST.ler(pid)
    chave = EST.digest('roteiro', EST.VERSAO_REGRA, e['etapas']['transcricao'].get('chave'),
                       e['pedido']['produto_antigo'], e['pedido']['produto_novo'])
    return _etapa(pid, 'roteiro', chave, fn)


def _texto_voz(p):
    """Texto falado: o que estiver entre colchetes no texto novo; sem colchetes, o substituto."""
    t = p.get('texto_novo') or ''
    if '[' in t and ']' in t:
        return t[t.index('[') + 1:t.index(']')].strip()
    return p['substituto']


def _voz(pid):
    def fn(estado):
        pasta = EST.pasta(pid) / 'vozes'
        pasta.mkdir(exist_ok=True)
        idioma = estado['transcricao'].get('idioma') or 'en'
        resultados, falhas = {}, {}
        for p in estado['pendencias']:
            texto = _texto_voz(p).rstrip(',.;:!?…')
            chave = EST.digest('voz', AD.VERSAO_VOZ_LOCAL, texto, estado['pedido'].get('voz'), p['tempo'])
            atual = p.get('voz') or {}
            if atual.get('chave') == chave and atual.get('arquivo') and Path(atual['arquivo']).exists():
                continue  # reutiliza: mesmo texto, mesma voz, mesmo encaixe
            try:
                bruto = AD.gerar_voz_local(texto, pasta / f'{p["id"]}-bruto.wav', idioma, estado['pedido'].get('voz'))
                alvo = p['tempo']['fim'] - p['tempo']['inicio']
                ajuste = AD.ajustar_duracao(bruto['arquivo'], pasta / f'{p["id"]}.wav', alvo)
                resultados[p['id']] = {**bruto, 'arquivo': str(pasta / f'{p["id"]}.wav'), 'texto': texto,
                                       'chave': chave, 'duracao_s': ajuste['final_s'], 'ajuste': ajuste,
                                       'gerada_em': EST.agora()}
            except Exception as erro:  # noqa: BLE001 - uma voz que falha não para as demais
                falhas[p['id']] = str(erro)[-300:]

        def aplicar(e):
            for p in e['pendencias']:
                if p['id'] in resultados:
                    p['voz'] = resultados[p['id']]
                    if not resultados[p['id']]['ajuste']['cabe']:
                        p['motivo_revisao'] = ((p.get('motivo_revisao') or '') + ' Voz nova não coube no trecho; confira o encaixe.').strip()
                if p['id'] in falhas:
                    p['voz'] = {'status': 'falhou', 'erro': falhas[p['id']]}
            EST.dependencia(e, 'voz', 'simulada', 'voz do sistema (macOS say) no lugar do ElevenLabs')
            el = AD.elevenlabs_status()
            EST.dependencia(e, 'elevenlabs', el['status'], el['detalhe'])
        return aplicar

    e = EST.ler(pid)
    chave = EST.digest('voz', AD.VERSAO_VOZ_LOCAL, [(p['id'], _texto_voz(p)) for p in e['pendencias']], e['pedido'].get('voz'))
    return _etapa(pid, 'voz', chave, fn)


def _visual(pid):
    def fn(estado):
        pasta = EST.pasta(pid) / 'pote'
        pasta.mkdir(exist_ok=True)
        f = estado['fonte']
        cartao = AD.cartao_pote(estado['pedido']['produto_novo'], pasta / 'pote-novo.png', f['largura'], f['altura'],
                                estado['pedido'].get('referencia_pote'))
        clipes = {}
        for p in estado['pendencias']:
            dur = p['tempo']['fim'] - p['tempo']['inicio'] + 2 * CT.MARGEM_POTE_S
            clipes[p['id']] = AD.clipe_pote(cartao['imagem'], pasta / f'{p["id"]}.mov', dur, f['fps'])

        def aplicar(e):
            for p in e['pendencias']:
                p['pote'] = {'imagem': cartao['imagem'], 'clipe': clipes.get(p['id']), 'status': cartao['status'],
                             'provedor': cartao['provedor'], 'sintetico': cartao['status'] == 'simulada'}
            EST.dependencia(e, 'pote', cartao['status'], cartao['provedor'])
            fl = AD.flow_status()
            EST.dependencia(e, 'google_flow', fl['status'], fl['detalhe'])
        return aplicar

    e = EST.ler(pid)
    chave = EST.digest('visual', AD.VERSAO_POTE_LOCAL, e['pedido'].get('referencia_pote'), e['pedido']['produto_novo'],
                       [(p['id'], p['tempo']) for p in e['pendencias']])
    return _etapa(pid, 'visual', chave, fn)


def _legenda(pid):
    """Troca o bloco da legenda gravada que mostra o produto antigo por um bloco no mesmo estilo."""
    def fn(estado):
        if not LG.disponivel():
            return lambda e: EST.dependencia(e, 'legenda_gravada', 'pendente', 'RapidOCR indisponível: legenda gravada não lida.')
        pasta = EST.pasta(pid) / 'legenda'
        pasta.mkdir(exist_ok=True)
        f = estado['fonte']
        info = {'fps': f['fps'], 'largura': f['largura'], 'altura': f['altura'], 'duracao': f['duracao']}
        antigo = estado['pedido']['produto_antigo']
        resultados = {}
        for p in estado['pendencias']:
            r = LG.preparar(f['arquivo'], info, p, antigo, p['substituto'].rstrip(',.;:!?…'), pasta,
                            proteger=estado['pedido']['produto_novo'])
            if r.get('status') == 'pronta':
                r['imagem_sha'] = EST.sha256_arquivo(r['imagem'])[:16]  # redesenho com o mesmo nome refaz o render
                r['clipe'] = AD.clipe_pote(r['imagem'], pasta / f'{p["id"]}-legenda.mov', r['fim'] - r['inicio'], f['fps'])
            resultados[p['id']] = r

        def aplicar(e):
            for p in e['pendencias']:
                p['legenda_gravada'] = resultados.get(p['id'])
            prontas = [r for r in resultados.values() if r.get('status') == 'pronta']
            fontes = sorted({r['estilo']['fonte'][2] for r in prontas})
            EST.dependencia(e, 'legenda_gravada', 'validada',
                            f'{len(prontas)} bloco(s) refeito(s) no estilo original' + (f' ({", ".join(fontes)})' if fontes else '')
                            + (f'; {len(resultados) - len(prontas)} trecho(s) sem legenda gravada' if len(prontas) < len(resultados) else ''))
        return aplicar

    e = EST.ler(pid)
    chave = EST.digest('legenda', LG.VERSAO, e['fonte'].get('sha256') or e['fonte'].get('identidade_original'),
                       [(p['id'], p['tempo'], p['substituto']) for p in e['pendencias']])
    return _etapa(pid, 'legenda', chave, fn)


def _assinatura_montagem(e):
    return [(p['id'], p.get('decisao'), (p.get('voz') or {}).get('chave'), (p.get('pote') or {}).get('clipe'),
             (p.get('legenda_gravada') or {}).get('imagem_sha'), (p.get('legenda_gravada') or {}).get('quadros'))
            for p in e['pendencias']]


def _montagem(pid):
    def fn(estado):
        cortes = CT.montar(estado)

        def aplicar(e):
            if e.get('cortes') is not None and e['cortes'] != cortes:
                # Montagem nova: o vídeo final e a auditoria anteriores deixam de valer.
                EST.invalidar(e, 'render', 'auditoria')
                EST.final_desatualizado(e)
            e['cortes'] = cortes
        return aplicar
    e = EST.ler(pid)
    return _etapa(pid, 'montagem', EST.digest('montagem', VERSAO_EXECUTOR, _assinatura_montagem(e)), fn)


def _previa(pid):
    """Prévia leve pelo mesmo motor do vídeo final (perfil 'previa', sobre o proxy)."""
    def fn(estado):
        man = RD.renderizar(estado, 'previa', EST.pasta(pid) / 'render', controle=lambda: _conferir_controle(pid))
        antiga = estado['saidas'].get('previa')

        def aplicar(e):
            e['saidas']['previa'] = man['arquivo']
            e.setdefault('render', {})['previa'] = {k: man[k] for k in ('segmentos', 'codificador', 'reusados', 'renderizados')}
            if antiga and antiga != man['arquivo']:
                Path(antiga).unlink(missing_ok=True)
        return aplicar
    e = EST.ler(pid)
    return _etapa(pid, 'previa', EST.digest('previa', VERSAO_EXECUTOR, RD.VERSAO_RENDER, e['cortes']), fn)


def _estado_pos_revisao(e):
    pend = EST.contadores(e)['pendente']
    aud = (e.get('saidas') or {}).get('auditoria') or {}
    if pend and not e.get('entrega_com_pendencias'):
        return 'aguardando_revisao'
    if e['etapas']['auditoria'].get('status') == 'concluida':
        return 'entregue' if aud.get('status') == 'aprovada' or aud.get('aceita') else 'alertas_auditoria'
    return 'aguardando_revisao' if pend else 'pronto_para_render'


def _revisao(pid):
    def aplicar(e):
        pend = EST.contadores(e)['pendente']
        EST.marcar_etapa(e, 'revisao', 'aguardando' if pend else 'concluida')
        e['etapa'] = 'revisao'
        e['estado'] = _estado_pos_revisao(e)
    return EST.alterar(pid, aplicar, evento=('revisao', {}))


def _registrar_falha(pid, erro):
    if isinstance(erro, Interrompido):
        return EST.alterar(pid, lambda e: e.update(estado=str(erro)), evento=(str(erro), {}))
    detalhe = ''.join(traceback.format_exception_only(type(erro), erro)).strip()[-800:]

    def falhou(e):
        etapa = next((k for k, _ in EST.ETAPAS if (e['etapas'].get(k) or {}).get('status') == 'executando'), e['etapa'])
        EST.marcar_etapa(e, etapa, 'erro', erro=detalhe)
        e['estado'] = 'erro'
        e['erros'].append({'etapa': etapa, 'erro': detalhe, 'em': EST.agora()})
    return EST.alterar(pid, falhou, evento=('erro', {'erro': detalhe}))


def executar(pid):
    """Roda ou retoma o projeto até a revisão. Nunca recomeça o que já foi feito com a mesma entrada.
    Se o editor já tinha pedido o render, continua até o vídeo final."""
    with EST.execucao_exclusiva(pid):
        estado = _executar(pid)
    if estado.get('render_pedido') and estado['estado'] in ('pronto_para_render', 'aguardando_revisao'):
        return renderizar_final(pid, **estado['render_pedido'])
    return estado


def _executar(pid):
    EST.alterar(pid, lambda e: e['controle'].update(pausar=False, cancelar=False))
    try:
        for etapa in (_entrada, _transcricao, _roteiro, _voz, _visual, _legenda, _montagem, _previa):
            etapa(pid)
        return _revisao(pid)
    except Exception as erro:  # noqa: BLE001 - registrado e devolvido ao editor
        return _registrar_falha(pid, erro)


def pausar(pid):
    return EST.alterar(pid, lambda e: (e['controle'].update(pausar=True),
                                       e.update(estado='pausado') if e['estado'] in ('na_fila',) else None),
                       evento=('pausa_pedida', {}))


def cancelar(pid):
    return EST.alterar(pid, lambda e: (e['controle'].update(cancelar=True),
                                       e.update(estado='cancelado') if e['estado'] not in ('executando', 'renderizando') else None),
                       evento=('cancelamento_pedido', {}))


# ------------------------------------------------------------------ vídeo final

def _render(pid):
    def fn(estado):
        saidas = EST.pasta(pid) / 'saidas'
        saidas.mkdir(exist_ok=True)
        palavras = json.loads(Path(estado['transcricao']['arquivo']).read_text(encoding='utf-8'))['words']
        texto = SRT.gerar(palavras, estado['pendencias'], estado['fonte']['duracao'])
        legenda = saidas / f'legenda-{EST.digest(texto)[:10]}.srt'
        legenda.write_text(texto, encoding='utf-8')

        def progresso(info):
            EST.alterar(pid, lambda e: e.update(progresso_render=info))

        man = RD.renderizar(estado, 'final', EST.pasta(pid) / 'render', controle=lambda: _conferir_controle(pid),
                            progresso=progresso)
        anteriores = [estado['saidas'].get(k) for k in ('final', 'final_anterior', 'legenda')]

        def aplicar(e):
            e['saidas'].update(final=man['arquivo'], legenda=str(legenda))
            e['saidas'].pop('final_anterior', None)
            e['saidas'].pop('auditoria', None)
            e.setdefault('render', {})['final'] = {k: man[k] for k in ('segmentos', 'codificador', 'reusados', 'renderizados', 'quadros', 'fps')}
            e.pop('progresso_render', None)
            EST.dependencia(e, 'render', 'validada', f'FFmpeg {man["codificador"]}, {len(man["segmentos"])} segmentos, '
                                                     f'{man["reusados"]} reaproveitados')
            for velho in anteriores:
                if velho and velho not in (man['arquivo'], str(legenda)):
                    Path(velho).unlink(missing_ok=True)
        return aplicar

    e = EST.ler(pid)
    chave = EST.digest('render', RD.VERSAO_RENDER, e['cortes'], e['fonte'].get('sha256') or e['fonte'].get('identidade_original'),
                       [(p['id'], p.get('decisao'), (p.get('voz') or {}).get('texto')) for p in e['pendencias']])
    return _etapa(pid, 'render', chave, fn)


def _auditoria(pid):
    def fn(estado):
        resultado = AUD.auditar(estado, estado['saidas']['final'], estado['saidas'].get('legenda'),
                                pasta=EST.pasta(pid) / 'saidas')

        def aplicar(e):
            e['saidas']['auditoria'] = resultado
            EST.dependencia(e, 'auditoria_fala', 'validada' if not any('Fala' in n for n in resultado['nao_verificado'])
                            else 'falhou', 'Whisper local sobre o MP4 final')
            EST.dependencia(e, 'auditoria_imagem_ocr', 'pendente',
                            'OCR confere o texto gravado perto de cada troca; varrer o vídeo inteiro (rótulos e potes) ainda não roda')
        return aplicar
    e = EST.ler(pid)
    return _etapa(pid, 'auditoria', EST.digest('auditoria', AUD.VERSAO_AUDITORIA, e['saidas'].get('final')), fn)


def _concluir_entrega(pid):
    def aplicar(e):
        e['estado'] = _estado_pos_revisao(e)
        e['etapa'] = 'auditoria'
        e.pop('render_pedido', None)
        e['medicao']['tempo_total_s'] = round(time.time() - e['medicao']['inicio'], 1)
        e['medicao']['final_em'] = EST.agora()
    estado = EST.alterar(pid, aplicar, evento=('video_final', {'auditoria': (EST.ler(pid)['saidas'].get('auditoria') or {}).get('status')}))
    _gravar_relatorio(pid)
    return EST.ler(pid)


def renderizar_final(pid, *, com_pendencias=False, confirmado=False, responsavel='editor'):
    """Aprovar e renderizar: vídeo final na qualidade da original, legenda e auditoria do MP4."""
    estado = EST.ler(pid)
    if estado['estado'] in ('na_fila', 'executando', 'renderizando'):
        # O editor aprovou enquanto a montagem atualizava: fica pedido e roda quando ela terminar.
        EST.alterar(pid, lambda e: e.update(render_pedido={'com_pendencias': com_pendencias, 'confirmado': confirmado,
                                                           'responsavel': responsavel}),
                    evento=('render_pedido', {'responsavel': responsavel}))
        return EST.ler(pid)
    if estado['etapas']['previa'].get('status') != 'concluida':
        raise RuntimeError('A montagem ainda não está pronta: rode /ripagem retomar antes de renderizar.')
    abertas = [p for p in estado['pendencias'] if not p.get('decisao')]
    if abertas and not com_pendencias:
        raise RuntimeError(f'{len(abertas)} pendência(s) sem decisão. Decida na revisão ou renderize com pendências marcadas.')
    if abertas and not confirmado:
        raise RuntimeError('Renderizar com pendências exige confirmação explícita (--confirmo).')
    faltando = [c['midia'] for c in estado['cortes'] if not Path(c['midia']).exists()]
    if faltando:
        raise RuntimeError('Mídias essenciais ausentes: ' + ', '.join(faltando[:5]))
    with EST.execucao_exclusiva(pid):
        EST.alterar(pid, lambda e: (e.update(estado='renderizando', entrega_com_pendencias=bool(abertas)),
                                    e['controle'].update(pausar=False, cancelar=False)),
                    evento=('render_iniciado', {'responsavel': responsavel, 'com_pendencias': len(abertas)}))
        try:
            _render(pid)
            _auditoria(pid)
        except Exception as erro:  # noqa: BLE001
            if isinstance(erro, Interrompido) and str(erro) == 'pausado':
                # Retomar continua o render do segmento em que parou.
                EST.alterar(pid, lambda e: e.update(render_pedido={'com_pendencias': com_pendencias, 'confirmado': confirmado,
                                                                   'responsavel': responsavel}))
            return _registrar_falha(pid, erro)
        return _concluir_entrega(pid)


def aceitar_auditoria(pid, *, versao, motivo, responsavel='editor'):
    if not str(motivo or '').strip():
        raise ValueError('Informe o motivo para aceitar os alertas da auditoria.')

    def aplicar(e):
        if e['estado'] != 'alertas_auditoria':
            raise RuntimeError('Não há alertas de auditoria a aceitar.')
        e['saidas']['auditoria']['aceita'] = {'motivo': motivo, 'responsavel': responsavel, 'em': EST.agora()}
        e['medicao']['intervencoes_humanas'] += 1
        e['estado'] = 'entregue'
    estado = EST.alterar(pid, aplicar, versao=versao, evento=('auditoria_aceita', {'motivo': motivo, 'responsavel': responsavel}))
    _gravar_relatorio(pid)
    return estado


# ------------------------------------------------------------------ XML opcional

def exportar(pid, *, com_pendencias=False, confirmado=False, responsavel='editor'):
    """XML FCP7 opcional, da mesma lista de cortes do vídeo final. Não muda o estado da entrega."""
    estado = EST.ler(pid)
    if estado['estado'] in ('na_fila', 'executando', 'renderizando'):
        raise RuntimeError('O executor ainda está atualizando a montagem. Aguarde e tente de novo.')
    if estado['etapas']['previa'].get('status') != 'concluida':
        raise RuntimeError('A montagem ainda não está pronta: rode /ripagem retomar antes de exportar.')
    abertas = [p for p in estado['pendencias'] if not p.get('decisao')]
    if abertas and not com_pendencias:
        raise RuntimeError(f'{len(abertas)} pendência(s) sem decisão. Decida na revisão ou entregue com pendências marcadas.')
    if abertas and not confirmado:
        raise RuntimeError('Entregar com pendências exige confirmação explícita (--confirmo).')
    faltando = [c['midia'] for c in estado['cortes'] if not Path(c['midia']).exists()]
    if faltando:
        raise RuntimeError('Mídias essenciais ausentes: ' + ', '.join(faltando[:5]))
    pasta = EST.pasta(pid) / 'saidas'
    pasta.mkdir(exist_ok=True)
    nome = f'{estado["id"]}-{estado["revisao"]}-v{estado["versao"]}'
    xml = pasta / f'{nome}.xml'
    conferencia = CT.exportar_xml(estado, xml, com_pendencias=com_pendencias)
    if com_pendencias and conferencia['marcadores'] < len(abertas):
        raise RuntimeError('Nem toda pendência aceita ganhou marcador no XML.')
    (pasta / f'{nome}-mapa-midias.json').write_text(CT.mapa_midias(estado), encoding='utf-8')

    def aplicar(e):
        e['saidas'].update(xml=str(xml), mapa_midias=str(pasta / f'{nome}-mapa-midias.json'), conferencia_xml=conferencia)
        e['medicao']['xml_salvo_em'] = EST.agora()
    estado = EST.alterar(pid, aplicar, evento=('xml_salvo', {'xml': str(xml), 'com_pendencias': len(abertas),
                                                             'conferencia': conferencia, 'responsavel': responsavel}))
    _gravar_relatorio(pid)
    return EST.ler(pid)


def _gravar_relatorio(pid):
    estado = EST.ler(pid)
    caminho = EST.pasta(pid) / 'saidas' / f'{pid}-relatorio.md'
    caminho.parent.mkdir(exist_ok=True)
    caminho.write_text(_relatorio(estado), encoding='utf-8')
    if estado['saidas'].get('relatorio') != str(caminho):
        EST.alterar(pid, lambda e: e['saidas'].update(relatorio=str(caminho)))
    return caminho


def _relatorio(estado):
    c = EST.contadores(estado)
    s = estado['saidas']
    m = estado['medicao']
    linhas = [f'# Relatório {estado["id"]} ({estado["revisao"]})', '',
              f'- Produto: {estado["pedido"]["produto_antigo"]} → {estado["pedido"]["produto_novo"]}',
              f'- Fonte: {estado["fonte"].get("original")}' + (f' (recorte {estado["fonte"]["recorte"]})' if estado['fonte'].get('recorte') else ''),
              f'- Formato: {estado["fonte"].get("largura")}x{estado["fonte"].get("altura")} · {estado["fonte"].get("fps")} fps · {estado["fonte"].get("duracao", 0):.2f} s',
              f'- Modo de simulação: {"sim" if estado["simulacao"] else "não"} · custo US$ {estado["custo"]["gasto_usd"]:.2f}',
              f'- Estado: {estado["estado"]}',
              f'- Trechos: {c["detectado"]} detectados, {c["substituido"]} substituídos, {c["conferido"]} conferidos, {c["pendente"]} pendentes',
              f'- Intervenções humanas: {m["intervencoes_humanas"]} · trabalho do executor: {m.get("trabalho_ativo_s", 0)} s'
              + (f' · tempo total: {m["tempo_total_s"]} s' if m.get('tempo_total_s') else '')]
    render = (estado.get('render') or {}).get('final')
    if s.get('final'):
        linhas.append(f'- Vídeo final: {Path(s["final"]).name} ({render["codificador"]}, {len(render["segmentos"])} segmentos, '
                      f'{render["reusados"]} reaproveitados)')
    if s.get('xml'):
        linhas.append(f'- XML opcional: {Path(s["xml"]).name} · clipes {s.get("conferencia_xml", {}).get("clipes")}')
    aud = s.get('auditoria')
    if aud:
        linhas += ['', f'## Auditoria do MP4: {aud["status"]}' + (' (alertas aceitos)' if aud.get('aceita') else ''), '']
        linhas += [f'- [{i["gravidade"]}] {i["tipo"]}' + (f' em {i["tempo"]:.2f}s' if i.get('tempo') is not None else '')
                   + f': {i["detalhe"]}' for i in aud['itens']] or ['- Nenhum problema encontrado.']
        if aud.get('aceita'):
            linhas.append(f'- Aceito por {aud["aceita"]["responsavel"]}: {aud["aceita"]["motivo"]}')
        linhas += ['', 'Não verificado:'] + [f'- {n}' for n in aud['nao_verificado']]
        linhas.append(f'- Medidas: `{json.dumps(aud["medidas"], ensure_ascii=False)}`')
    linhas += ['', '## Dependências', '']
    linhas += [f'- {k}: **{v["status"]}** {v.get("detalhe") or ""}' for k, v in estado['dependencias'].items()]
    linhas += ['', '## Trechos', '']
    for p in estado['pendencias']:
        sint = []
        if (p.get('voz') or {}).get('status') == 'simulada':
            sint.append('voz simulada')
        if (p.get('pote') or {}).get('sintetico'):
            sint.append('pote sintético')
        linhas.append(f'- {p["id"]} {p["tempo"]["inicio"]:.2f}–{p["tempo"]["fim"]:.2f}s "{p["trecho"]}" → "{p["substituto"]}": '
                      f'{p.get("decisao") or "PENDENTE (aceita na entrega)"}'
                      + (f' — {p["motivo"]}' if p.get('motivo') else '') + (f' [{", ".join(sint)}]' if sint else ''))
    return '\n'.join(linhas) + '\n'
