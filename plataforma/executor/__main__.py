"""Linha de comando do executor (chamada pela skill /ripagem).

    python3 -m plataforma.executor diagnostico
    python3 -m plataforma.executor iniciar --video V.mp4 --antigo "Produto A" --novo "Produto B" [--inicio 10 --fim 55]
    python3 -m plataforma.executor status [--projeto ID]
    python3 -m plataforma.executor revisar --projeto ID [--horas 24]
    python3 -m plataforma.executor servir [--porta 8790]
    python3 -m plataforma.executor retomar --projeto ID
    python3 -m plataforma.executor decidir --projeto ID --pendencia P --acao aprovar --versao N
    python3 -m plataforma.executor renderizar --projeto ID [--com-pendencias --confirmo]   (vídeo final + auditoria)
    python3 -m plataforma.executor aceitar-auditoria --projeto ID --versao N --motivo "..."
    python3 -m plataforma.executor exportar --projeto ID [--com-pendencias --confirmo]     (XML opcional)
    python3 -m plataforma.executor pausar|cancelar --projeto ID

Toda resposta traz projeto, estado, etapa, contagem, pendências, próxima ação e link (quando houver).
Use --json para saída legível por máquina.
"""
import argparse
import json
import sys

from . import adaptadores as AD
from . import estado as EST
from . import pipeline as PL

PORTA_PADRAO = 8790


def _link(pid, token, base):
    return f'{base.rstrip("/")}/r/{pid}#t={token}'


def _base(args):
    return getattr(args, 'base_url', None) or f'http://127.0.0.1:{getattr(args, "porta", PORTA_PADRAO)}'


def _saida(args, estado, link=None, extra=None):
    r = EST.resumo(estado, link)
    if extra:
        r.update(extra)
    if args.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
    else:
        print(EST.texto_resumo(r))


def _ultimo():
    projetos = EST.listar()
    if not projetos:
        raise SystemExit('Nenhum projeto no executor. Use: iniciar --video ...')
    return projetos[0]['id']


def main(argv=None):
    ap = argparse.ArgumentParser(prog='ripagem-executor', description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--json', action='store_true')
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('diagnostico')
    sub.add_parser('listar')
    p = sub.add_parser('iniciar')
    p.add_argument('--video', required=True)
    p.add_argument('--antigo', required=True, help='nome do produto antigo')
    p.add_argument('--novo', required=True, help='nome do produto novo')
    p.add_argument('--inicio', type=float)
    p.add_argument('--fim', type=float)
    p.add_argument('--transcricao', help='JSON de transcrição existente (words[w,s,e]) para reaproveitar')
    p.add_argument('--referencia', help='imagem aprovada do pote novo')
    p.add_argument('--voz', help='voz local para a simulação (ex.: Samantha)')
    p.add_argument('--teto-usd', type=float, default=0.0)
    p.add_argument('--sem-executar', action='store_true')
    for nome in ('status', 'retomar', 'pausar', 'cancelar'):
        s = sub.add_parser(nome)
        s.add_argument('--projeto')
    r = sub.add_parser('revisar')
    r.add_argument('--projeto')
    r.add_argument('--horas', type=float, default=24.0)
    r.add_argument('--porta', type=int, default=PORTA_PADRAO)
    r.add_argument('--base-url', help='endereço público do túnel, quando houver')
    sv = sub.add_parser('servir')
    sv.add_argument('--porta', type=int, default=PORTA_PADRAO)
    sv.add_argument('--host', default='127.0.0.1')
    d = sub.add_parser('decidir')
    d.add_argument('--projeto', required=True)
    d.add_argument('--pendencia', required=True)
    d.add_argument('--acao', required=True, choices=sorted(EST.ACOES))
    d.add_argument('--versao', type=int, required=True)
    d.add_argument('--texto')
    d.add_argument('--motivo', default='')
    d.add_argument('--responsavel', default='editor (CLI)')
    rd = sub.add_parser('renderizar')
    rd.add_argument('--projeto')
    rd.add_argument('--com-pendencias', action='store_true')
    rd.add_argument('--confirmo', action='store_true')
    aa = sub.add_parser('aceitar-auditoria')
    aa.add_argument('--projeto', required=True)
    aa.add_argument('--versao', type=int, required=True)
    aa.add_argument('--motivo', required=True)
    x = sub.add_parser('exportar')
    x.add_argument('--projeto')
    x.add_argument('--com-pendencias', action='store_true')
    x.add_argument('--confirmo', action='store_true')
    args = ap.parse_args(argv)

    try:
        if args.cmd == 'diagnostico':
            print(json.dumps(AD.diagnostico(), ensure_ascii=False, indent=1))
            return 0
        if args.cmd == 'listar':
            for e in EST.listar():
                c = EST.contadores(e)
                print(f'{e["id"]}  {e["estado"]:<19} {e["pedido"]["produto_antigo"]} → {e["pedido"]["produto_novo"]}  '
                      f'pendentes {c["pendente"]}/{c["detectado"]}')
            return 0
        if args.cmd == 'servir':
            from . import servidor
            servidor.servir(args.host, args.porta)
            return 0
        pid = getattr(args, 'projeto', None)
        if args.cmd == 'iniciar':
            pid = PL.iniciar(video=args.video, produto_antigo=args.antigo, produto_novo=args.novo,
                             inicio=args.inicio, fim=args.fim, transcricao=args.transcricao,
                             referencia_pote=args.referencia, voz=args.voz, teto_usd=args.teto_usd)
            estado = EST.ler(pid) if args.sem_executar else PL.executar(pid)
            _saida(args, estado)
        elif args.cmd == 'status':
            _saida(args, EST.ler(pid or _ultimo()))
        elif args.cmd == 'retomar':
            _saida(args, PL.executar(pid or _ultimo()))
        elif args.cmd == 'pausar':
            _saida(args, PL.pausar(pid or _ultimo()))
        elif args.cmd == 'cancelar':
            _saida(args, PL.cancelar(pid or _ultimo()))
        elif args.cmd == 'revisar':
            pid = pid or _ultimo()
            token = EST.criar_acesso(pid, args.horas, 'cli')
            _saida(args, EST.ler(pid), _link(pid, token, _base(args)),
                   {'aviso_link': f'Link válido por {args.horas:g} h, só para este projeto. '
                                  'Precisa do servidor ativo: python3 -m plataforma.executor servir'})
        elif args.cmd == 'decidir':
            EST.decidir(args.projeto, args.pendencia, args.acao, versao=args.versao,
                        responsavel=args.responsavel, motivo=args.motivo, texto_novo=args.texto)
            estado = EST.ler(args.projeto)
            if estado['estado'] == 'na_fila':
                estado = PL.executar(args.projeto)
            _saida(args, estado)
        elif args.cmd == 'renderizar':
            _saida(args, PL.renderizar_final(pid or _ultimo(), com_pendencias=args.com_pendencias,
                                             confirmado=args.confirmo, responsavel='editor (CLI)'))
        elif args.cmd == 'aceitar-auditoria':
            _saida(args, PL.aceitar_auditoria(args.projeto, versao=args.versao, motivo=args.motivo, responsavel='editor (CLI)'))
        elif args.cmd == 'exportar':
            _saida(args, PL.exportar(pid or _ultimo(), com_pendencias=args.com_pendencias, confirmado=args.confirmo,
                                     responsavel='editor (CLI)'))
        return 0
    except (EST.Conflito, EST.NaoEncontrado, ValueError, RuntimeError, FileNotFoundError) as erro:
        mensagem = erro.args[0] if isinstance(erro, KeyError) and erro.args else str(erro)
        if args.json:
            print(json.dumps({'erro': mensagem, 'tipo': type(erro).__name__}, ensure_ascii=False))
        else:
            print(f'Erro: {mensagem}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
