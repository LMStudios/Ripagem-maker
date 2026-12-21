"""Executor da skill /ripagem: estado, cortes, prévia, XML e tela de revisão.

Usa mídia sintética (FFmpeg) e uma transcrição pronta; a voz local usa o `say` do macOS e os
testes que dependem dela são pulados em outros sistemas.
"""
import json
import subprocess
import threading
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from plataforma.executor import adaptadores as AD
from plataforma.executor import estado as EST
from plataforma.executor import legenda_gravada as LG
from plataforma.executor import pipeline as PL
from plataforma.ml_core import FFMPEG

precisa_voz = pytest.mark.skipif(not AD.voz_local_disponivel(), reason='voz local (macOS say) indisponível')


@pytest.fixture(autouse=True)
def _pasta_isolada(tmp_path, monkeypatch):
    monkeypatch.setenv('RIPAGEM_EXECUTOR_DIR', str(tmp_path / 'executor'))


@pytest.fixture(autouse=True)
def _sem_ocr(request, monkeypatch):
    """A leitura da legenda gravada (OCR) só roda nos testes que pedem `legenda_real`."""
    if 'legenda_real' not in request.fixturenames:
        monkeypatch.setattr(LG, 'disponivel', lambda: False)


@pytest.fixture
def legenda_real():
    if not LG.disponivel():
        pytest.skip('RapidOCR indisponível')


def _palavras(texto, inicio=0.5, passo=0.4):
    out, t = [], inicio
    for w in texto.split():
        out.append({'w': w, 's': round(t, 3), 'e': round(t + passo - 0.05, 3), 'p': 0.98})
        t += passo
    return out


@pytest.fixture
def midia(tmp_path):
    video = tmp_path / 'vsl teste.mp4'
    subprocess.run([FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=size=640x360:rate=30:duration=8',
                    '-f', 'lavfi', '-i', 'sine=frequency=330:duration=8', '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
                    '-c:a', 'aac', '-shortest', str(video)], check=True)
    transcricao = tmp_path / 'transcricao.json'
    # "Glycoreset Pro" (nome novo) aparece completo uma vez; "Glycoreset" isolado continua visível.
    texto = 'Try Glycoreset Pro today. Many people asked about Glycoreset and why it works.'
    transcricao.write_text(json.dumps({'language': 'en', 'words': _palavras(texto)}), encoding='utf-8')
    return video, transcricao


def _cartela(texto_linhas, destino, w=640, h=360):
    """Legenda no estilo de VSL: caixa preta arredondada, texto branco em negrito, centralizada embaixo."""
    from PIL import Image, ImageDraw, ImageFont
    fonte = next(c for c in ['/System/Library/Fonts/Supplemental/Arial Bold.ttf', 'C:/Windows/Fonts/arialbd.ttf']
                 if Path(c).exists())
    f = ImageFont.truetype(fonte, 26)
    img = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    larg = max(f.getlength(t) for t in texto_linhas)
    d.rounded_rectangle([w / 2 - larg / 2 - 18, 240, w / 2 + larg / 2 + 18, 240 + 34 * len(texto_linhas) + 16],
                        radius=8, fill=(0, 0, 0, 255))
    for i, t in enumerate(texto_linhas):
        d.text((w / 2, 240 + 8 + 17 + 34 * i), t, font=f, fill=(255, 255, 255, 255), anchor='mm')
    img.save(destino)
    return destino


@pytest.fixture
def midia_legendada(tmp_path, midia):
    """O mesmo vídeo com legendas gravadas: uma com o nome novo (protegido) e outra com o antigo, nos quadros 102–149."""
    _, transcricao = midia
    video = tmp_path / 'vsl legendada.mp4'
    a = _cartela(['Try Glycoreset Pro', 'today.'], tmp_path / 'a.png')
    b = _cartela(['asked about Glycoreset', 'and why it works.'], tmp_path / 'b.png')
    subprocess.run([FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'gradients=size=640x360:rate=30:duration=8:speed=0.02',
                    '-i', str(a), '-i', str(b), '-f', 'lavfi', '-i', 'sine=frequency=330:duration=8',
                    '-filter_complex', "[0:v][1:v]overlay=enable='between(n,15,44)'[x];"
                                       "[x][2:v]overlay=enable='between(n,102,149)',format=yuv420p[v]",
                    '-map', '[v]', '-map', '3:a', '-c:v', 'libx264', '-crf', '14', '-c:a', 'aac', '-shortest', str(video)],
                   check=True)
    return video, transcricao


def _eventos_etapas(pid, desde):
    return [e['etapa'] for e in EST.eventos(pid)[desde:] if e['tipo'] == 'etapa_iniciada']


# ------------------------------------------------------------------ regras sem mídia

def test_nome_novo_completo_protegido_e_antigo_isolado_visivel():
    palavras = _palavras('Try Glycoreset Pro today. Many people asked about Glycoreset and why it works.')
    achados = PL.localizar(palavras, 'Glycoreset', 'Glycoreset Pro')
    assert [' '.join(w['w'] for w in palavras[a:a + n]) for a, n, _ in achados] == ['Glycoreset']


def test_decisao_sobre_versao_antiga_e_rejeitada(midia):
    video, transcricao = midia
    pid = PL.iniciar(video=video, produto_antigo='Glycoreset', produto_novo='Glycoreset Pro', transcricao=transcricao)
    EST.alterar(pid, lambda e: e['pendencias'].append({'id': 'p-1', 'trecho': 'x', 'substituto': 'y',
                                                       'texto_novo': '[y]', 'tempo': {'inicio': 1, 'fim': 2}}))
    versao = EST.ler(pid)['versao']
    EST.decidir(pid, 'p-1', 'aprovar', versao=versao)
    with pytest.raises(EST.Conflito):
        EST.decidir(pid, 'p-1', 'manter_original', versao=versao)


def test_sem_simulacao_e_recusado(midia):
    with pytest.raises(ValueError):
        PL.iniciar(video=midia[0], produto_antigo='A', produto_novo='B', simulacao=False)


def test_acesso_por_token_com_prazo(midia):
    pid = PL.iniciar(video=midia[0], produto_antigo='A', produto_novo='B')
    token = EST.criar_acesso(pid, horas=1)
    assert EST.acesso_valido(pid, token)
    assert not EST.acesso_valido(pid, token + 'x')
    outro = PL.iniciar(video=midia[0], produto_antigo='A', produto_novo='B')
    assert not EST.acesso_valido(outro, token)  # o token vale só para o próprio projeto
    EST.alterar(pid, lambda e: e['acessos'][0].update(expira=time.time() - 1))
    assert not EST.acesso_valido(pid, token)
    assert 'hash' in EST.ler(pid)['acessos'][0] and token not in json.dumps(EST.ler(pid))


# ------------------------------------------------------------------ fluxo completo

@precisa_voz
def test_fluxo_completo_previa_decisao_xml_e_reuso(midia):
    video, transcricao = midia
    original_antes = video.read_bytes()
    pid = PL.iniciar(video=video, produto_antigo='Glycoreset', produto_novo='Glycoreset Pro',
                     transcricao=transcricao, inicio=0.0, fim=7.0)
    estado = PL.executar(pid)
    assert estado['estado'] == 'aguardando_revisao'
    assert video.read_bytes() == original_antes  # original intocado
    assert [p['trecho'] for p in estado['pendencias']] == ['Glycoreset']
    assert estado['simulacao'] and estado['custo']['chamadas_pagas'] == 0
    assert estado['dependencias']['voz']['status'] == 'simulada'
    assert estado['dependencias']['google_flow']['status'] == 'pendente'

    # Prévia real, com a mesma duração da fonte (tolerância de um quadro).
    previa = AD.sondar(estado['saidas']['previa'])
    assert abs(previa['duracao'] - estado['fonte']['duracao']) <= 1 / 30 + 0.03

    from plataforma.executor import cortes as CT
    assert CT.contagem(estado['cortes']) == {'V1': 1, 'A1': 2, 'A2': 1, 'V2': 1}

    # Retomar sem mudanças não refaz nenhuma etapa.
    n = len(EST.eventos(pid))
    PL.executar(pid)
    assert _eventos_etapas(pid, n) == []

    p = estado['pendencias'][0]
    with pytest.raises(RuntimeError):
        PL.exportar(pid)  # pendência aberta
    EST.decidir(pid, p['id'], 'aprovar', versao=EST.ler(pid)['versao'])
    assert EST.ler(pid)['estado'] == 'pronto_para_render'
    final = PL.exportar(pid)  # XML opcional: não muda o estado da entrega
    assert final['estado'] == 'pronto_para_render'
    xml = Path(final['saidas']['xml'])
    seq = ET.parse(xml).getroot().find('sequence')
    urls = {f.findtext('pathurl') for f in seq.iter('file') if f.findtext('pathurl')}
    assert len(urls) == 3  # recorte, pote e voz: cada clipe com a sua mídia
    assert final['saidas']['conferencia_xml'] == {'clipes': {'V1': 1, 'V2': 1, 'A1': 2, 'A2': 1}, 'marcadores': 1}
    assert 'xml_salvo_em' in final['medicao']


@precisa_voz
def test_corrigir_texto_refaz_so_a_voz_e_derivados(midia):
    video, transcricao = midia
    pid = PL.iniciar(video=video, produto_antigo='Glycoreset', produto_novo='Glycoreset Pro', transcricao=transcricao)
    estado = PL.executar(pid)
    p = estado['pendencias'][0]
    n = len(EST.eventos(pid))
    texto = p['texto_novo'].replace('[Glycoreset Pro]', '[Glycoreset Pro drops]')
    EST.decidir(pid, p['id'], 'corrigir', versao=estado['versao'], texto_novo=texto)
    estado = PL.executar(pid)
    assert _eventos_etapas(pid, n) == ['voz', 'legenda', 'montagem', 'previa']
    assert estado['pendencias'][0]['voz']['texto'] == 'Glycoreset Pro drops'
    assert estado['estado'] == 'pronto_para_render'


@precisa_voz
def test_manter_original_tira_voz_e_pote_da_montagem(midia):
    video, transcricao = midia
    pid = PL.iniciar(video=video, produto_antigo='Glycoreset', produto_novo='Glycoreset Pro', transcricao=transcricao)
    estado = PL.executar(pid)
    EST.decidir(pid, estado['pendencias'][0]['id'], 'manter_original', versao=estado['versao'], motivo='nome citado por terceiro')
    estado = PL.executar(pid)
    from plataforma.executor import cortes as CT
    assert CT.contagem(estado['cortes']) == {'V1': 1, 'A1': 1}
    assert estado['pendencias'][0]['motivo'] == 'nome citado por terceiro'


@precisa_voz
def test_entrega_com_pendencias_exige_confirmacao_e_marca(midia):
    video, transcricao = midia
    pid = PL.iniciar(video=video, produto_antigo='Glycoreset', produto_novo='Glycoreset Pro', transcricao=transcricao)
    PL.executar(pid)
    with pytest.raises(RuntimeError, match='confirmação'):
        PL.exportar(pid, com_pendencias=True)
    final = PL.exportar(pid, com_pendencias=True, confirmado=True)
    nomes = [m.findtext('name') for m in ET.parse(final['saidas']['xml']).getroot().find('sequence').findall('marker')]
    assert nomes == ['PENDENTE: Glycoreset']
    assert 'PENDENTE' in Path(final['saidas']['relatorio']).read_text(encoding='utf-8')
    with pytest.raises(RuntimeError, match='confirmação'):
        PL.renderizar_final(pid, com_pendencias=True)


# ------------------------------------------------------------------ servidor

@pytest.fixture
def servidor():
    from plataforma.executor import servidor as SV
    srv = SV.criar_servidor('127.0.0.1', 0)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f'http://127.0.0.1:{srv.server_address[1]}'
    srv.shutdown()
    srv.server_close()


def _pedido(url, token=None, corpo=None, cabecalhos=None):
    h = dict(cabecalhos or {})
    if token:
        h['X-Ripagem-Token'] = token
    dados = json.dumps(corpo).encode() if corpo is not None else None
    if dados:
        h['Content-Type'] = 'application/json'
    req = urllib.request.Request(url, data=dados, headers=h, method='POST' if dados else 'GET')
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)


@precisa_voz
def test_servidor_token_midia_parcial_e_conflito(midia, servidor):
    video, transcricao = midia
    pid = PL.iniciar(video=video, produto_antigo='Glycoreset', produto_novo='Glycoreset Pro', transcricao=transcricao)
    estado = PL.executar(pid)
    token = EST.criar_acesso(pid, horas=1)
    base = f'{servidor}/api/p/{pid}'

    assert _pedido(base + '/estado')[0] == 401
    assert _pedido(base + '/estado', 'errado')[0] == 401
    status, corpo, _ = _pedido(base + '/estado', token)
    assert status == 200
    texto = corpo.decode()
    assert str(EST.raiz()) not in texto and 'token' not in json.loads(texto)  # sem caminhos locais nem segredos

    status, corpo, h = _pedido(base + f'/midia/previa?t={token}', cabecalhos={'Range': 'bytes=0-99'})
    assert status == 206 and len(corpo) == 100 and h['Content-Range'].startswith('bytes 0-99/')

    p = estado['pendencias'][0]
    velha = json.loads(texto)['resumo']['versao']
    assert _pedido(base + '/decisao', token, {'pendencia': p['id'], 'acao': 'aprovar', 'versao': velha})[0] == 200
    status, corpo, _ = _pedido(base + '/decisao', token, {'pendencia': p['id'], 'acao': 'reabrir', 'versao': velha})
    assert status == 409 and json.loads(corpo)['conflito'] is True

    status, corpo, h = _pedido(f'{servidor}/r/{pid}')
    assert status == 200 and b'Ripagem' in corpo and 'no-store' in h['Cache-Control']


# ------------------------------------------------------------------ vídeo final

@pytest.fixture
def fala_perfeita(monkeypatch):
    """A auditoria re-transcreve o MP4 final; nos testes a "fala ouvida" é a transcrição com as trocas aplicadas."""
    from plataforma.executor import srt as SRT

    def ouvir(arquivo, destino, *a, **k):
        pid = Path(arquivo).parent.parent.name
        e = EST.ler(pid)
        base = json.loads(Path(e['transcricao']['arquivo']).read_text(encoding='utf-8'))['words']
        return {'palavras': SRT.palavras_finais(base, e['pendencias'])}
    monkeypatch.setattr(AD, 'transcrever_local', ouvir)


def _pronto(midia):
    video, transcricao = midia[0], midia[1]
    pid = PL.iniciar(video=video, produto_antigo='Glycoreset', produto_novo='Glycoreset Pro', transcricao=transcricao,
                     inicio=0.0, fim=7.0)
    estado = PL.executar(pid)
    EST.decidir(pid, estado['pendencias'][0]['id'], 'aprovar', versao=estado['versao'])
    return pid


@precisa_voz
def test_video_final_preserva_formato_e_passa_na_auditoria(midia, fala_perfeita):
    pid = _pronto(midia)
    final = PL.renderizar_final(pid)
    assert final['estado'] == 'entregue', final['saidas'].get('auditoria')
    info = AD.sondar(final['saidas']['final'])
    fonte = final['fonte']
    assert (info['largura'], info['altura'], info['fps_frac']) == (fonte['largura'], fonte['altura'], fonte['fps_frac'])
    assert abs(info['duracao'] - fonte['duracao']) <= 1 / fonte['fps'] + 0.03
    assert info['audio']
    streams = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type', '-of', 'csv=p=0',
                              final['saidas']['final']], capture_output=True, text=True).stdout.split()
    assert streams == ['video', 'audio']  # a legenda vai gravada na imagem; o SRT é só download
    aud = final['saidas']['auditoria']
    assert aud['status'] == 'aprovada' and aud['medidas']['quadros_conferidos_nos_cortes'] > 0
    assert any('OCR' in n for n in aud['nao_verificado'])  # o que não foi verificado aparece
    srt = Path(final['saidas']['legenda']).read_text(encoding='utf-8')
    assert 'Glycoreset Pro' in srt
    assert 'Auditoria do MP4: aprovada' in Path(final['saidas']['relatorio']).read_text(encoding='utf-8')


@precisa_voz
def test_correcao_refaz_so_segmentos_afetados(midia, fala_perfeita):
    pid = _pronto(midia)
    primeiro = PL.renderizar_final(pid)['render']['final']
    assert primeiro['renderizados'] == len(primeiro['segmentos']) >= 2
    e = EST.ler(pid)
    p = e['pendencias'][0]
    EST.decidir(pid, p['id'], 'corrigir', versao=e['versao'], texto_novo=p['texto_novo'].replace(']', ' drops]'))
    assert 'final' not in EST.ler(pid)['saidas'] and EST.ler(pid)['saidas'].get('final_anterior')
    PL.executar(pid)
    segundo = PL.renderizar_final(pid)
    assert segundo['render']['final']['renderizados'] == 0  # só a voz mudou: vídeo todo reaproveitado
    assert segundo['estado'] == 'entregue'


@precisa_voz
def test_render_interrompido_retoma_do_segmento(midia, fala_perfeita, monkeypatch):
    from plataforma.executor import render as RD
    pid = _pronto(midia)
    original = RD._video_segmento
    chamadas = {'n': 0}

    def cai_no_segundo(*a, **k):
        chamadas['n'] += 1
        if chamadas['n'] == 2:
            raise RuntimeError('queda simulada do FFmpeg')
        return original(*a, **k)
    monkeypatch.setattr(RD, '_video_segmento', cai_no_segundo)
    monkeypatch.setattr(RD, 'codificador', lambda perfil, info, forcar_software=False: ('libx264', ['-c:v', 'libx264', '-preset', 'ultrafast']))
    falhou = PL.renderizar_final(pid)
    assert falhou['estado'] == 'erro' and falhou['erros'][-1]['etapa'] == 'render'
    final = PL.renderizar_final(pid)
    assert final['estado'] == 'entregue'
    assert final['render']['final']['reusados'] == 1  # o primeiro segmento não foi refeito


@precisa_voz
def test_hardware_recusado_cai_para_software(midia, fala_perfeita, monkeypatch):
    from plataforma.executor import render as RD
    pid = _pronto(midia)
    real = RD.codificador

    def com_hw_quebrado(perfil, info, forcar_software=False):
        if perfil == 'final' and not forcar_software:
            return 'hw_falso', ['-c:v', 'codificador_que_nao_existe']
        return real(perfil, info, forcar_software=True)
    monkeypatch.setattr(RD, 'codificador', com_hw_quebrado)
    final = PL.renderizar_final(pid)
    assert final['render']['final']['codificador'] == 'libx264' and final['estado'] == 'entregue'


@precisa_voz
def test_auditoria_acusa_produto_antigo_ainda_audivel(midia, monkeypatch):
    pid = _pronto(midia)
    e = EST.ler(pid)
    original = json.loads(Path(e['transcricao']['arquivo']).read_text(encoding='utf-8'))['words']
    monkeypatch.setattr(AD, 'transcrever_local', lambda arquivo, destino, *a, **k: {'palavras': original})
    final = PL.renderizar_final(pid)
    assert final['estado'] == 'alertas_auditoria'
    tipos = {i['tipo'] for i in final['saidas']['auditoria']['itens'] if i['gravidade'] == 'alerta'}
    assert 'fala' in tipos
    with pytest.raises(ValueError):
        PL.aceitar_auditoria(pid, versao=final['versao'], motivo=' ')
    aceito = PL.aceitar_auditoria(pid, versao=final['versao'], motivo='fala do médico, aprovada pelo cliente')
    assert aceito['estado'] == 'entregue' and aceito['saidas']['auditoria']['aceita']['motivo']


@precisa_voz
def test_download_do_video_final(midia, fala_perfeita, servidor):
    pid = _pronto(midia)
    PL.renderizar_final(pid)
    token = EST.criar_acesso(pid, horas=1)
    base = f'{servidor}/api/p/{pid}'
    assert _pedido(base + '/midia/final?baixar=1')[0] == 401
    status, corpo, h = _pedido(base + f'/midia/final?baixar=1&t={token}')
    assert status == 200 and 'attachment' in h['Content-Disposition'] and h['Content-Disposition'].endswith('.mp4"')
    assert len(corpo) == Path(EST.ler(pid)['saidas']['final']).stat().st_size
    status, corpo, h = _pedido(base + f'/midia/legenda?t={token}')
    assert status == 200 and b'-->' in corpo
    estado = json.loads(_pedido(base + '/estado', token)[1])
    assert estado['final'] and estado['auditoria']['status'] == 'aprovada' and str(EST.raiz()) not in json.dumps(estado)


@precisa_voz
def test_legenda_gravada_trocada_no_estilo_e_no_quadro_exato(midia_legendada, fala_perfeita, legenda_real):
    pid = _pronto(midia_legendada)
    e = EST.ler(pid)
    lg = e['pendencias'][0]['legenda_gravada']
    assert lg['status'] == 'pronta', lg
    q0, q1 = lg['quadros']
    assert abs(q0 - 102) <= 1 and abs(q1 - 149) <= 1  # o mesmo intervalo da legenda original
    assert 'Glycoreset Pro' in ' '.join(lg['texto_novo']) and len(lg['texto_novo']) == 2
    assert lg['estilo']['caixa'] and max(lg['estilo']['cor_caixa']) < 40 and min(lg['estilo']['cor_texto']) > 200
    assert e['dependencias']['legenda_gravada']['status'] == 'validada'
    from plataforma.executor import cortes as CT
    assert CT.contagem(e['cortes']).get('V3') == 1

    final = PL.renderizar_final(pid)
    aud = final['saidas']['auditoria']
    assert not [i for i in aud['itens'] if i['tipo'] in ('legenda_gravada', 'texto_na_imagem')], aud['itens']
    assert aud['medidas']['legenda_gravada_trechos_conferidos'] == 1
    fps, w, h = final['fonte']['fps'], final['fonte']['largura'], final['fonte']['altura']

    def legenda(q):
        img = LG.quadro_n(final['saidas']['final'], q, fps, w, h)
        return [LG._texto(b) for b in LG.blocos(LG.ler(img)) if min(l[3] for l in b) > 200]
    meio = ' '.join(legenda((q0 + q1) // 2))
    assert 'Glycoreset Pro' in meio and LG.contem(meio, 'Glycoreset', 'Glycoreset Pro') is False
    assert legenda(q0 - 1) == [] and legenda(q1 + 1) == []  # entra e sai no mesmo quadro da original

    PL.exportar(pid)
    assert EST.ler(pid)['saidas']['conferencia_xml']['clipes'].get('V3') == 1
