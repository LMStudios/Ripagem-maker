import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from plataforma import lote_vozes as LV
from plataforma import ml_core as M


class FakeJob:
    def __init__(self):
        self.id, self.cancel, self.step, self.pct, self.progress = 'job1', False, '', 0, {}


def body(**extra):
    data = {'texto': 'Primeira fala\n\n[cta] Clique no botão\nTerceira fala', 'provider': 'elevenlabs',
            'model': 'eleven_multilingual_v2', 'voz': 'abc123', 'autoriza_envio': True}
    data.update(extra)
    return data


class LoteVozesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        patches = [patch.object(LV.C, 'key', return_value='SEGREDO'),
                   patch('plataforma.armazenamento.tool_relative', return_value='Audios em lote/x')]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def test_parse_lines_names_and_limits(self):
        items = LV.parse(' a  b \r\n\n[gancho]  Olá  mundo\n[]x\n')
        self.assertEqual(items, [{'nome': '', 'texto': 'a b'}, {'nome': 'gancho', 'texto': 'Olá mundo'}, {'nome': '', 'texto': '[]x'}])
        with self.assertRaises(ValueError):
            LV.parse('\n  \n')
        with self.assertRaises(ValueError):
            LV.parse('\n'.join(['x'] * (LV.MAX_LINES + 1)))
        self.assertEqual(LV.file_name(3, {'nome': '', 'texto': 'Ação já!'}, 120), '003_Acao_ja.mp3')

    def test_validation(self):
        with self.assertRaisesRegex(ValueError, 'créditos'):
            LV.normalize(body(autoriza_envio=False), self.folder)
        with self.assertRaisesRegex(ValueError, 'amostra'):
            LV.normalize(body(voz=''), self.folder)
        (self.folder / 'voz.wav').write_bytes(b'x')
        with self.assertRaisesRegex(ValueError, 'autorização'):
            LV.normalize(body(voz='', amostra='voz.wav'), self.folder)
        with self.assertRaisesRegex(ValueError, 'ID de voz'):
            LV.normalize(body(voz='a b'), self.folder)
        with self.assertRaisesRegex(ValueError, 'modelo'):
            LV.normalize(body(model='speech-2.8-hd'), self.folder)
        with self.assertRaisesRegex(ValueError, '3000'):
            LV.normalize(body(model='eleven_v3', texto='x' * 3001), self.folder)
        with self.assertRaisesRegex(ValueError, 'refazer'):
            LV.normalize(body(somente=[4]), self.folder)
        options, key = LV.normalize(body(somente=[2, 2, 1]), self.folder)
        self.assertEqual(options['somente'], [1, 2])
        self.assertNotIn('SEGREDO', json.dumps(options))

    def test_generates_each_line_and_isolates_errors(self):
        options, key = LV.normalize(body(), self.folder)
        calls = []

        def speech(provider, k, voice, text, model):
            calls.append(text)
            if text == 'Terceira fala':
                raise ValueError('falhou com chave SEGREDO')
            return b'ID3audio'
        with patch.object(LV.V, 'speech', side_effect=speech):
            result = LV.run(FakeJob(), self.folder, options, key)
        self.assertEqual(calls, ['Primeira fala', 'Clique no botão', 'Terceira fala'])
        names = [r.get('arquivo') for r in result['itens']]
        self.assertEqual(names, ['01_Primeira_fala.mp3', '02_cta.mp3', None])
        self.assertTrue((self.folder / '02_cta.mp3').is_file())
        self.assertEqual(result['itens'][2]['status'], 'erro')
        self.assertNotIn('SEGREDO', json.dumps(result) + (self.folder / LV.STATE).read_text())

        # Refazer só a fala com erro: as outras não são regeradas nem cobradas.
        options, key = LV.normalize(body(somente=[3]), self.folder)
        with patch.object(LV.V, 'speech', return_value=b'ok') as speech:
            result = LV.run(FakeJob(), self.folder, options, key)
        self.assertEqual(speech.call_count, 1)
        self.assertEqual([r['status'] for r in result['itens']], ['gerada'] * 3)
        # Refazer uma que já existia cria nova versão, sem sobrescrever.
        options, key = LV.normalize(body(somente=[1]), self.folder)
        with patch.object(LV.V, 'speech', return_value=b'v2'):
            result = LV.run(FakeJob(), self.folder, options, key)
        self.assertEqual(result['itens'][0]['arquivo'], '01_Primeira_fala_v2.mp3')
        self.assertEqual((self.folder / '01_Primeira_fala.mp3').read_bytes(), b'ID3audio')

    def test_edited_line_is_not_kept_from_old_state(self):
        options, key = LV.normalize(body(), self.folder)
        with patch.object(LV.V, 'speech', return_value=b'a'):
            LV.run(FakeJob(), self.folder, options, key)
        options, key = LV.normalize(body(texto='Primeira fala\nOutra fala\nTerceira fala', somente=[1]), self.folder)
        with patch.object(LV.V, 'speech', return_value=b'b'):
            result = LV.run(FakeJob(), self.folder, options, key)
        self.assertEqual(result['itens'][1]['status'], 'nao_gerada')
        self.assertEqual(result['itens'][2]['status'], 'gerada')

    def test_clone_once_reuse_and_delete(self):
        (self.folder / 'voz.wav').write_bytes(b'x')
        options, key = LV.normalize(body(voz='', amostra='voz.wav', autoriza_clonagem=True), self.folder)
        sample = self.folder / 'amostra.mp3'
        sample.write_bytes(b'mp3')
        with patch.object(LV, 'prepare_sample', return_value=sample), \
             patch.object(LV.V, 'clone', return_value=('clone1', False)) as clone, \
             patch.object(LV.V, 'speech', return_value=b'a') as speech:
            result = LV.run(FakeJob(), self.folder, options, key)
            self.assertEqual(clone.call_count, 1)
            self.assertEqual({c.args[2] for c in speech.call_args_list}, {'clone1'})
            self.assertEqual(result['voz'], 'clone1')
            options, key = LV.normalize(body(voz='', amostra='voz.wav', autoriza_clonagem=True, somente=[2], excluir_clone=True), self.folder)
            with patch.object(LV.V, 'delete_created') as delete:
                result = LV.run(FakeJob(), self.folder, options, key)
            self.assertEqual(clone.call_count, 1)  # reaproveitou o clone
            delete.assert_called_once_with('elevenlabs', 'SEGREDO', 'clone1')
        self.assertEqual(LV.load_state(self.folder)['clone'], {})
        self.assertEqual(result['voz'], '')

    def test_clone_requiring_verification_fails_all_and_persists(self):
        (self.folder / 'voz.wav').write_bytes(b'x')
        options, key = LV.normalize(body(voz='', amostra='voz.wav', autoriza_clonagem=True, excluir_clone=True), self.folder)
        with patch.object(LV, 'prepare_sample', return_value=self.folder / 'voz.wav'), \
             patch.object(LV.V, 'clone', return_value=('c9', True)), patch.object(LV.V, 'delete_created') as delete, \
             patch.object(LV.V, 'speech') as speech:
            with self.assertRaisesRegex(ValueError, 'verificação'):
                LV.run(FakeJob(), self.folder, options, key)
        speech.assert_not_called()
        delete.assert_not_called()  # a mensagem pede para verificar a voz: ela precisa continuar existindo
        state = LV.load_state(self.folder)
        self.assertEqual([r['status'] for r in state['itens']], ['erro'] * 3)
        self.assertIn('c9', state['itens'][0]['erro'])
        self.assertEqual(state['clone'], {})  # não reaproveita um clone ainda não verificado

    def test_model_change_and_inserted_line_never_overwrite_or_lose_audio(self):
        options, key = LV.normalize(body(texto='Primeira fala\nSegunda fala'), self.folder)
        with patch.object(LV.V, 'speech', return_value=b'v1'):
            LV.run(FakeJob(), self.folder, options, key)
        options, key = LV.normalize(body(texto='Primeira fala\nSegunda fala', model='eleven_turbo_v2_5'), self.folder)
        with patch.object(LV.V, 'speech', return_value=b'v2'):
            result = LV.run(FakeJob(), self.folder, options, key)
        self.assertEqual((self.folder / '01_Primeira_fala.mp3').read_bytes(), b'v1')
        self.assertEqual(result['itens'][0]['arquivo'], '01_Primeira_fala_v2.mp3')
        # Linha nova no topo: as antigas mudam de número mas continuam com o áudio.
        options, key = LV.normalize(body(texto='Nova abertura\nPrimeira fala\nSegunda fala', somente=[1]), self.folder)
        with patch.object(LV.V, 'speech', return_value=b'v3') as speech:
            result = LV.run(FakeJob(), self.folder, options, key)
        self.assertEqual(speech.call_count, 1)
        self.assertEqual([(r['n'], r['status']) for r in result['itens']], [(1, 'gerada'), (2, 'gerada'), (3, 'gerada')])
        self.assertEqual(result['itens'][1]['arquivo'], '01_Primeira_fala_v2.mp3')
        self.assertEqual(LV.package(self.folder, [r['arquivo'] for r in result['itens']])['quantidade'], 3)

    def test_generate_missing_only_skips_existing_audio(self):
        options, key = LV.normalize(body(), self.folder)
        with patch.object(LV.V, 'speech', side_effect=lambda *a: b'' if a[3] == 'Terceira fala' else b'a'):
            LV.run(FakeJob(), self.folder, options, key)
        options, key = LV.normalize(body(texto='Primeira fala\n[cta] Clique no botão\nTerceira fala\nQuarta fala', so_faltantes=True), self.folder)
        with patch.object(LV.V, 'speech', return_value=b'b') as speech:
            result = LV.run(FakeJob(), self.folder, options, key)
        self.assertEqual([c.args[3] for c in speech.call_args_list], ['Terceira fala', 'Quarta fala'])
        self.assertEqual([r['status'] for r in result['itens']], ['gerada'] * 4)

    def test_id_mode_keeps_previous_clone_remembered(self):
        (self.folder / 'voz.wav').write_bytes(b'x')
        options, key = LV.normalize(body(voz='', amostra='voz.wav', autoriza_clonagem=True), self.folder)
        with patch.object(LV, 'prepare_sample', return_value=self.folder / 'voz.wav'), \
             patch.object(LV.V, 'clone', return_value=('clone1', False)) as clone, patch.object(LV.V, 'speech', return_value=b'a'):
            LV.run(FakeJob(), self.folder, options, key)
            options, key = LV.normalize(body(somente=[1]), self.folder)  # rodada com ID de voz
            LV.run(FakeJob(), self.folder, options, key)
            options, key = LV.normalize(body(voz='', amostra='voz.wav', autoriza_clonagem=True, somente=[2]), self.folder)
            LV.run(FakeJob(), self.folder, options, key)
        self.assertEqual(clone.call_count, 1)

    def test_cancel_keeps_finished_files(self):
        options, key = LV.normalize(body(), self.folder)
        job = FakeJob()

        def speech(*a):
            job.cancel = True
            return b'a'
        with patch.object(LV.V, 'speech', side_effect=speech):
            with self.assertRaises(M.Cancelled):
                LV.run(job, self.folder, options, key)
        state = LV.load_state(self.folder)['itens']
        self.assertEqual(state[0]['status'], 'gerada')
        self.assertEqual(state[1]['erro'], 'Cancelada.')

    def test_zip_only_known_files(self):
        options, key = LV.normalize(body(), self.folder)
        with patch.object(LV.V, 'speech', return_value=b'a'):
            LV.run(FakeJob(), self.folder, options, key)
        (self.folder / 'outro.mp3').write_bytes(b'x')
        z = LV.package(self.folder, ['01_Primeira_fala.mp3', '../../etc/passwd', 'outro.mp3', '02_cta.mp3', '02_cta.mp3'])
        self.assertEqual(z['quantidade'], 2)
        with zipfile.ZipFile(self.folder / z['arquivo']) as f:
            self.assertEqual(f.namelist(), ['01_Primeira_fala.mp3', '02_cta.mp3'])
        with self.assertRaises(ValueError):
            LV.package(self.folder, ['outro.mp3'])
        with self.assertRaises(ValueError):
            LV.package(self.folder, 'x')


if __name__ == '__main__':
    unittest.main()
