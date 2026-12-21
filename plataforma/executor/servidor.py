"""Servidor da tela de revisão.

Escuta em 127.0.0.1 por padrão. O acesso é por link com token do próprio projeto (hash guardado no
estado, prazo definido). O token vai no fragmento da URL (#t=...), que o navegador não envia em
requisições nem grava em logs de servidores; a página o repassa no cabeçalho X-Ripagem-Token e,
para o <video>, como parâmetro da mídia. Para acesso de fora, use um túnel iniciado pelo executor;
nunca abra a porta deste servidor direto para a internet.
"""
import json
import mimetypes
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import estado as EST
from . import pipeline as PL

PAGINA = Path(__file__).resolve().parent / 'revisao.html'
LIMITE_CORPO = 32_000
_EXECUCOES = {}
_EXECUCOES_LOCK = threading.Lock()


def executar_em_segundo_plano(pid, fn=None, **kwargs):
    fn = fn or PL.executar
    with _EXECUCOES_LOCK:
        t = _EXECUCOES.get(pid)
        if t and t.is_alive():
            return False

        def rodar():
            try:
                fn(pid, **kwargs)
            except RuntimeError as erro:
                # Outro coordenador já está executando: o pedido de render fica registrado e roda depois.
                if fn is PL.renderizar_final and 'já está sendo executado' in str(erro):
                    EST.alterar(pid, lambda e: e.update(render_pedido=kwargs))

        t = threading.Thread(target=rodar, name=f'executor-{pid}', daemon=True)
        _EXECUCOES[pid] = t
        t.start()
        return True


def publico(estado):
    """O que a tela recebe: sem tokens, sem caminhos completos do computador."""
    def nome(c):
        return Path(c).name if c else None
    pend = []
    for p in estado['pendencias']:
        pend.append({k: p.get(k) for k in ('id', 'tipo', 'tempo', 'tempo_final', 'speaker', 'trecho', 'substituto',
                                           'texto_original', 'texto_novo', 'confianca', 'motivo_revisao', 'decisao',
                                           'responsavel', 'decidido_em', 'motivo', 'evidencia', 'versao_regra')}
                    | {'voz': {k: (p.get('voz') or {}).get(k) for k in ('status', 'provedor', 'voz', 'duracao_s', 'erro')},
                       'pote': {k: (p.get('pote') or {}).get(k) for k in ('status', 'provedor', 'sintetico')},
                       'legenda': {'status': (p.get('legenda_gravada') or {}).get('status'),
                                   'quadros': (p.get('legenda_gravada') or {}).get('quadros'),
                                   'texto_original': (p.get('legenda_gravada') or {}).get('texto_original'),
                                   'texto_novo': (p.get('legenda_gravada') or {}).get('texto_novo'),
                                   'fonte': (((p.get('legenda_gravada') or {}).get('estilo') or {}).get('fonte') or [None] * 3)[2]},
                       'historico': len(p.get('historico') or [])})
    saidas = estado.get('saidas') or {}
    resumo = EST.resumo(estado)
    resumo['saidas'] = {k: (Path(v).name if isinstance(v, str) else v) for k, v in saidas.items()}
    return {
        'resumo': resumo,
        'produto_antigo': estado['pedido']['produto_antigo'],
        'produto_novo': estado['pedido']['produto_novo'],
        'duracao': (estado.get('fonte') or {}).get('duracao'),
        'fps': (estado.get('fonte') or {}).get('fps'),
        'pendencias': pend,
        'cortes': [{k: c.get(k) for k in ('id', 'faixa', 'tipo', 'inicio', 'fim', 'pendencia')} | {'arquivo': nome(c.get('midia'))}
                   for c in estado.get('cortes') or []],
        'midias': {'original': bool((estado.get('fonte') or {}).get('proxy')), 'previa': bool(saidas.get('previa')),
                   'final': bool(saidas.get('final')), 'legenda': bool(saidas.get('legenda'))},
        'previa_versao': nome(saidas.get('previa')),
        'final': nome(saidas.get('final')),
        'final_anterior': nome(saidas.get('final_anterior')),
        'legenda': nome(saidas.get('legenda')),
        'auditoria': saidas.get('auditoria'),
        'progresso_render': estado.get('progresso_render'),
        'render_pedido': bool(estado.get('render_pedido')),
        'render': {k: {'codificador': v.get('codificador'), 'segmentos': len(v.get('segmentos') or []),
                       'reusados': v.get('reusados'), 'renderizados': v.get('renderizados')}
                   for k, v in (estado.get('render') or {}).items()},
        'xml': nome(saidas.get('xml')),
        'conferencia_xml': saidas.get('conferencia_xml'),
        'etapas': [{'id': k, 'nome': n, 'status': (estado['etapas'].get(k) or {}).get('status')} for k, n in EST.ETAPAS],
        'erros': estado.get('erros', [])[-3:],
    }


class Handler(BaseHTTPRequestHandler):
    server_version = 'RipagemExecutor/0.1'

    def log_message(self, fmt, *args):  # sem tokens nem caminhos no terminal
        return

    def _cabecalhos_seguranca(self):
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Frame-Options', 'DENY')

    def _json(self, code, data):
        corpo = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(corpo)))
        self._cabecalhos_seguranca()
        self.end_headers()
        self.wfile.write(corpo)

    def _corpo(self):
        n = int(self.headers.get('Content-Length') or 0)
        if n > LIMITE_CORPO:
            raise ValueError('Pedido grande demais.')
        dados = json.loads(self.rfile.read(n) or b'{}')
        if not isinstance(dados, dict):
            raise ValueError('Corpo inválido.')
        return dados

    def _autorizado(self, pid):
        url = urlsplit(self.path)
        token = self.headers.get('X-Ripagem-Token') or (parse_qs(url.query).get('t') or [''])[0]
        return EST.acesso_valido(pid, token)

    def do_GET(self):
        url = urlsplit(self.path)
        m = re.fullmatch(r'/r/(rp-[0-9]{8}-[0-9a-f]{6})', url.path)
        if m:
            # A página em si não tem dados; sem token válido ela só mostra o aviso de acesso.
            corpo = PAGINA.read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(corpo)))
            self.send_header('Content-Security-Policy', "default-src 'self'; media-src 'self' blob:; "
                             "style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; img-src 'self' data:")
            self._cabecalhos_seguranca()
            self.end_headers()
            self.wfile.write(corpo)
            return
        m = re.fullmatch(r'/api/p/(rp-[0-9]{8}-[0-9a-f]{6})/(estado|midia/(original|previa|final|legenda))', url.path)
        if not m:
            return self._json(404, {'erro': 'Endereço inválido.'})
        pid = m.group(1)
        if not self._autorizado(pid):
            return self._json(401, {'erro': 'Link inválido ou vencido. Peça um novo com /ripagem revisar.'})
        estado = EST.ler(pid)
        if m.group(2) == 'estado':
            return self._json(200, publico(estado))
        tipo = m.group(3)
        alvo = estado['fonte'].get('proxy') if tipo == 'original' else estado['saidas'].get(tipo)
        if not alvo or not Path(alvo).exists():
            return self._json(404, {'erro': 'Mídia ainda não está pronta.'})
        baixar = None
        if parse_qs(url.query).get('baixar') or tipo == 'legenda':
            base = re.sub(r'[^A-Za-z0-9._-]+', '-', estado['pedido']['produto_novo']).strip('-') or 'video'
            baixar = f'{base}-{pid}{Path(alvo).suffix}'
        self._arquivo(Path(alvo), baixar)

    def _arquivo(self, caminho, baixar=None):
        """Envia mídia com suporte a Range (o Safari do celular exige para tocar e avançar)."""
        tamanho = caminho.stat().st_size
        inicio, fim = 0, tamanho - 1
        faixa = self.headers.get('Range')
        parcial = False
        if faixa:
            m = re.fullmatch(r'bytes=(\d*)-(\d*)', faixa.strip())
            if not m or (not m.group(1) and not m.group(2)):
                self.send_response(416)
                self.send_header('Content-Range', f'bytes */{tamanho}')
                self.end_headers()
                return
            if m.group(1):
                inicio = int(m.group(1))
                fim = min(int(m.group(2)), tamanho - 1) if m.group(2) else tamanho - 1
            else:
                inicio = max(0, tamanho - int(m.group(2)))
            if inicio > fim or inicio >= tamanho:
                self.send_response(416)
                self.send_header('Content-Range', f'bytes */{tamanho}')
                self.end_headers()
                return
            parcial = True
        self.send_response(206 if parcial else 200)
        self.send_header('Content-Type', mimetypes.guess_type(caminho.name)[0] or 'application/octet-stream')
        self.send_header('Accept-Ranges', 'bytes')
        if baixar:
            self.send_header('Content-Disposition', f'attachment; filename="{baixar}"')
        self.send_header('Content-Length', str(fim - inicio + 1))
        if parcial:
            self.send_header('Content-Range', f'bytes {inicio}-{fim}/{tamanho}')
        self._cabecalhos_seguranca()
        self.end_headers()
        with open(caminho, 'rb') as f:
            f.seek(inicio)
            restante = fim - inicio + 1
            while restante > 0:
                bloco = f.read(min(1 << 16, restante))
                if not bloco:
                    break
                try:
                    self.wfile.write(bloco)
                except (BrokenPipeError, ConnectionResetError):
                    return
                restante -= len(bloco)

    def do_POST(self):
        url = urlsplit(self.path)
        m = re.fullmatch(r'/api/p/(rp-[0-9]{8}-[0-9a-f]{6})/(decisao|exportar|pausar|retomar|renderizar|aceitar_auditoria)', url.path)
        if not m:
            return self._json(404, {'erro': 'Endereço inválido.'})
        pid, acao = m.groups()
        if not self._autorizado(pid):
            return self._json(401, {'erro': 'Link inválido ou vencido. Peça um novo com /ripagem revisar.'})
        try:
            corpo = self._corpo()
            responsavel = str(corpo.get('responsavel') or 'editor (tela)')[:80]
            if acao == 'decisao':
                EST.decidir(pid, str(corpo.get('pendencia', '')), str(corpo.get('acao', '')),
                            versao=int(corpo.get('versao', -1)), responsavel=responsavel,
                            motivo=str(corpo.get('motivo') or '')[:500], texto_novo=corpo.get('texto_novo'))
                if EST.ler(pid)['estado'] == 'na_fila':
                    executar_em_segundo_plano(pid)
            elif acao == 'exportar':
                PL.exportar(pid, com_pendencias=bool(corpo.get('com_pendencias')),
                            confirmado=bool(corpo.get('confirmo')), responsavel=responsavel)
            elif acao == 'renderizar':
                atual = EST.ler(pid)
                abertas = EST.contadores(atual)['pendente']
                if abertas and not (corpo.get('com_pendencias') and corpo.get('confirmo')):
                    raise RuntimeError(f'{abertas} pendência(s) sem decisão. Decida ou confirme a entrega com pendências marcadas.')
                executar_em_segundo_plano(pid, PL.renderizar_final, com_pendencias=bool(corpo.get('com_pendencias')),
                                          confirmado=bool(corpo.get('confirmo')), responsavel=responsavel)
                time.sleep(0.3)
            elif acao == 'aceitar_auditoria':
                PL.aceitar_auditoria(pid, versao=int(corpo.get('versao', -1)), motivo=str(corpo.get('motivo') or '')[:500],
                                     responsavel=responsavel)
            elif acao == 'pausar':
                PL.pausar(pid)
            elif acao == 'retomar':
                executar_em_segundo_plano(pid)
            return self._json(200, publico(EST.ler(pid)))
        except EST.Conflito as erro:
            return self._json(409, {'erro': str(erro), 'conflito': True, 'estado': publico(EST.ler(pid))})
        except EST.NaoEncontrado as erro:
            return self._json(404, {'erro': erro.args[0] if erro.args else 'Não encontrado.'})
        except (ValueError, TypeError) as erro:
            return self._json(400, {'erro': str(erro)})
        except RuntimeError as erro:
            return self._json(409, {'erro': str(erro)})


def criar_servidor(host='127.0.0.1', porta=8790):
    return ThreadingHTTPServer((host, porta), Handler)


def servir(host='127.0.0.1', porta=8790):
    srv = criar_servidor(host, porta)
    if host not in ('127.0.0.1', 'localhost', '::1'):
        print(f'Aviso: servidor ouvindo em {host}. Prefira 127.0.0.1 com túnel iniciado pelo executor.', flush=True)
    print(f'Revisão em http://{host}:{porta}/r/<projeto>#t=<token> (gere o link com: revisar --projeto ID)', flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
