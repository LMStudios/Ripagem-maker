"""Esteira de demandas: leitura da task, início sem cliques extras, pendências e andamento real."""
import json
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from plataforma import armazenamento as STORAGE, automatico as A, esteira as E, ml_core as M, trocas as T

TASK = """VSL 12 - Emagrecimento lead nova
Squad: Ripagem 2
ID: RIP-482
Produto antigo: Glucoshield
Produto novo: Glycowise
Link da VSL: https://drive.google.com/file/d/abc123/view
Modo de uso: cápsulas para gotas
Oferta: 2/3/6 para 1/3/6 ($59/$39/$29 - $59/$117/$174)
Prazo: 12/12/2026
Obs: manter a trilha original
"""


def make_video(path, seconds=2):
    subprocess.run([M.FFMPEG, '-y', '-v', 'error', '-f', 'lavfi', '-i', f'color=black:s=160x90:r=25:d={seconds}',
                    '-f', 'lavfi', '-i', f'sine=frequency=440:duration={seconds}', '-shortest',
                    '-c:v', 'libx264', '-c:a', 'aac', str(path)], check=True)


class ParseTests(unittest.TestCase):
    def test_squad_task_fields_are_read_without_inventing(self):
        d = E.parse_task(TASK)
        self.assertEqual(d['squad'], 'Ripagem 2')
        self.assertEqual(d['demanda'], 'RIP-482')
        self.assertEqual(d['produto_antigo'], 'Glucoshield')
        self.assertEqual(d['produto_novo'], 'Glycowise')
        self.assertEqual(d['vsl_url'], 'https://drive.google.com/file/d/abc123/view')
        self.assertEqual(d['forma'], {'origem': 'capsule', 'destino': 'dropper'})
        self.assertIn('2/3/6', d['oferta'])
        self.assertEqual(d['prazo'], '12/12/2026')
        self.assertEqual(d['instrucoes'], 'manter a trilha original')
        self.assertEqual(d['titulo'], 'VSL 12 - Emagrecimento lead nova')
        self.assertEqual(d['video_local'], '')

    def test_plain_product_is_the_new_product_and_missing_stays_empty(self):
        d = E.parse_task('Produto: Hemoprime\nVSL: https://example.com/v.mp4')
        self.assertEqual(d['produto_novo'], 'Hemoprime')
        self.assertEqual(d['produto_antigo'], '')
        self.assertEqual(d['squad'], '')
        self.assertEqual(d['vsl_url'], 'https://example.com/v.mp4')

    def test_json_task_and_local_path(self):
        d = E.parse_task(json.dumps({'id': 'T-9', 'titulo': 'VSL 3', 'produto_novo': 'Nova', 'arquivo': '/videos/vsl 3.mp4'}))
        self.assertEqual((d['demanda'], d['produto_novo'], d['video_local']), ('T-9', 'Nova', '/videos/vsl 3.mp4'))

    def test_ambiguous_form_change_is_not_guessed(self):
        self.assertEqual(E.form_change('trocar a forma'), {})
        self.assertEqual(E.form_change('spray para spray'), {})


class FlowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.patches = [patch.object(STORAGE, 'CONFIG', self.root / 'ajustes.json'), patch.object(E, 'ROOT', self.root / 'esteira'),
                        patch.object(E, 'UPLOADS', self.root / 'uploads'), patch.object(E, 'TRANSCRIPTIONS', {}),
                        patch.object(E, 'STARTER', self.fake_start)]
        for item in self.patches:
            item.start()
        self.started = []
        E._SYNC['at'] = 0

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def fake_start(self, src, name, lang, prod):
        self.started.append((Path(src), name, lang, prod))
        jid = 'j' + str(len(self.started))
        E.TRANSCRIPTIONS[jid] = {'status': 'running', 'step': 'Transcrevendo', 'pct': 40}
        return jid

    def wait_prepare(self, did):
        for _ in range(200):
            state = E.view(did)
            if state['status'] not in ('preparando', 'baixando'):
                return state
            time.sleep(.05)
        self.fail('preparo não terminou')

    def test_one_click_needs_authorization_then_starts_with_automatic_config(self):
        vsls = self.root / 'vsls'
        vsls.mkdir()
        make_video(vsls / 'RIP-482 versao final.mp4')
        E.preferences({'pasta_vsls': str(vsls), 'vozes': 'A=voz_a'})
        did = E.add(TASK)['id']
        state = E.act(did, 'abrir')
        self.assertEqual(state['status'], 'pendencia')
        self.assertEqual(state['acao']['tipo'], 'autorizar')
        self.assertFalse(self.started)
        E.act(did, 'autorizar')
        state = self.wait_prepare(did)
        self.assertEqual(state['status'], 'transcrevendo')
        self.assertGreater(state['progresso'], 5)
        src, name, lang, prod = self.started[0]
        self.assertTrue(src.is_file())
        self.assertTrue((vsls / 'RIP-482 versao final.mp4').is_file(), 'o original do editor não pode ser movido')
        self.assertEqual((prod['product'], prod['novo'], prod['esteira']), ('Glucoshield', 'Glycowise', did))
        self.assertEqual(prod['automatico']['vozes'], {'A': 'voz_a'})
        self.assertEqual(prod['automatico']['pasta'], '')
        self.assertEqual(prod['automatico']['forma']['destino'], 'dropper')
        self.assertGreater(E.usage(), 0)
        # Novo clique enquanto transcreve não inicia outra transcrição.
        E.act(did, 'abrir')
        self.assertEqual(len(self.started), 1)

    def test_missing_video_and_missing_product_ask_only_what_is_needed(self):
        E.preferences({'autoriza_consumo': True})
        did = E.add('VSL 7 da Ana\nSquad: Alfa')['id']
        state = E.act(did, 'abrir')
        self.assertEqual(state['acao']['tipo'], 'dados')
        self.assertEqual([c['campo'] for c in state['acao']['campos']], ['produto_novo'])
        state = E.act(did, 'dados', {'valores': {'produto_novo': 'Nova'}})
        self.assertEqual(state['acao']['tipo'], 'video')
        self.assertFalse(self.started)

    def test_monthly_limit_blocks_before_consuming(self):
        video = self.root / 'v.mp4'
        make_video(video, 3)
        E.preferences({'autoriza_consumo': True, 'limite_minutos_mes': 0.01})
        did = E.add(f'Produto novo: Nova\nArquivo: {video}')['id']
        state = E.act(did, 'abrir')
        self.assertEqual(state['acao']['tipo'], 'ajustes')
        self.assertIn('Limite mensal', state['mensagem'])
        self.assertFalse(self.started)

    def test_transcription_done_links_project_and_shows_real_stages(self):
        E.preferences({'autoriza_consumo': True})
        video = self.root / 'v.mp4'
        make_video(video)
        did = E.add(f'Produto novo: Nova\nArquivo: {video}')['id']
        E.act(did, 'abrir')
        self.wait_prepare(did)
        projects = self.root / 'Fatiador'
        out = projects / 'Velho_para_Nova'
        out.mkdir(parents=True)
        (out / 'transcricao_bruta.json').write_text('{}')
        T.write(T.plan_path(out), {'produto': 'Velho', 'produto_novo': 'Nova', 'speakers': ['A'],
                                   'itens': [{'id': '1', 'aprovado': True, 'original': 'Velho', 'novo': 'Nova', 'speaker': 'A'}]})
        T.write(A.path(out), {'config': {'pasta': ''}, 'estado': 'pausado', 'fase': 'takes', 'textos': True,
                              'mensagem': 'Escolha a pasta dos takes deste produto para montar as sobreposições.'})
        with patch.object(STORAGE, 'roots', return_value=[projects.resolve()]):
            E.transcription_done(did, out.name)
            state = E.detail(did)
            self.assertEqual(state['status'], 'revisao')
            self.assertEqual(state['acao']['tipo'], 'takes')
            done = {s['chave']: s['feito'] for s in state['etapas']}
            self.assertTrue(done['transcricao'] and done['produto_antigo'] and done['textos'])
            self.assertFalse(done['falas'] or done['takes'] or done['entrega'])
            self.assertTrue(0 < state['progresso'] < 100)
            board = E.board()['itens']
            self.assertEqual(board[0]['id'], did)
            self.assertFalse(any(c['id'] == 'projeto:' + out.name for c in board), 'projeto da demanda não aparece duplicado')

    def test_shared_folder_source(self):
        inbox = self.root / 'inbox'
        inbox.mkdir()
        (inbox / 'task-1.txt').write_text(TASK, encoding='utf-8')
        E.preferences({'pasta_demandas': str(inbox)})
        E.sync_sources(force=True)
        rows = list(E.load().values())
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['origem'], 'pasta')
        # Edição do editor prevalece sobre a releitura do arquivo.
        E.set_fields(rows[0]['id'], {'produto_novo': 'Outro'})
        (inbox / 'task-1.txt').write_text(TASK + '\n', encoding='utf-8')
        E.sync_sources(force=True)
        self.assertEqual(E.load()[rows[0]['id']]['produto_novo'], 'Outro')

    def test_takes_folder_matches_product_subfolder_only_when_unique(self):
        takes = self.root / 'takes'
        (takes / 'GLYCOWISE').mkdir(parents=True)
        (takes / 'Outro').mkdir()
        E.preferences({'pasta_takes': str(takes)})
        self.assertEqual(E.find_takes({'produto_novo': 'Glycowise'}), str((takes / 'GLYCOWISE').resolve()))
        self.assertEqual(E.find_takes({'produto_novo': 'Inexistente'}), '')

    def test_automatic_validation_accepts_missing_takes_folder_only_when_optional(self):
        with self.assertRaises(ValueError):
            A.validate({'pasta': '', 'autoriza': True}, False)
        self.assertEqual(A.validate({'pasta': '', 'autoriza': True, 'pasta_opcional': True}, False)['pasta'], '')


if __name__ == '__main__':
    unittest.main()
