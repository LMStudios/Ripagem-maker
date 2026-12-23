"""Recomeços da mesma VSL ficam recolhidos na tentativa atual, sem esconder trabalho em andamento nem entrega pronta."""
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from plataforma import armazenamento as STORAGE, esteira as E, tentativas as AT


def demand(did, title, when, product='NOVA', **more):
    return did, {'id': did, 'titulo': title, 'produto_novo': product, 'criado': when, 'atualizado': when, 'origem': 'local', **more}


def cards(demands, **status):
    return [{'id': did, 'titulo': d['titulo'], 'status': status.get(did, 'nova'), 'progresso': 0, 'mensagem': '', 'prazo': d.get('prazo', ''),
             'arquivada': bool(d.get('arquivada'))} for did, d in demands.items()]


class GroupTests(unittest.TestCase):
    def setUp(self):
        self.demands = dict([
            demand('a', 'VSL 3', '2026-12-20T10:00:00', prazo='22/12/2026'),
            demand('b', 'VSL 3 · Novo início', '2026-12-20T12:00:00'),
            demand('c', 'VSL 3 · Novo início · Novo início', '2026-12-20T13:00:00'),
            demand('d', 'VSL 3 · Novo início', '2026-12-20T15:00:00'),
            demand('copia', 'VSL 3 · Cópia', '2026-12-20T16:00:00'),
            demand('outro', 'VSL 3 · Novo início', '2026-12-20T16:00:00', product='OUTRO'),
        ])

    def by_id(self, **status):
        return {c['id']: c for c in AT.group(cards(self.demands, **status), self.demands)}

    def test_newest_attempt_represents_the_vsl(self):
        found = self.by_id()
        self.assertEqual((found['d']['titulo'], found['d']['tentativa']), ('VSL 3', 4))
        self.assertEqual([c['id'] for c in found['d']['anteriores']], ['c', 'b', 'a'])
        self.assertTrue(all(found[x]['anterior_de'] == 'd' for x in 'abc'))
        self.assertEqual(found['d']['prazo'], '22/12/2026', 'o prazo da task continua valendo')
        for loose in ('copia', 'outro'):
            self.assertNotIn('anterior_de', found[loose])

    def test_running_and_delivered_are_never_hidden(self):
        found = self.by_id(b='processando', c='transcrevendo', a='concluida')
        self.assertNotIn('anterior_de', found['a'])
        self.assertEqual(found['d']['anterior_de'], 'c')
        self.assertNotIn('anterior_de', found['b'])

    def test_archived_stay_out(self):
        self.demands['a']['arquivada'] = True
        found = self.by_id()
        self.assertEqual(len(found['d']['anteriores']), 2)
        self.assertEqual(found['d']['prazo'], '22/12/2026', 'arquivar as anteriores não tira o prazo da atual')
        for did in 'bc':
            self.demands[did]['arquivada'] = True
        found = self.by_id()
        self.assertEqual((found['d']['titulo'], found['d']['tentativa'], found['d']['anteriores'], found['d']['prazo']), ('VSL 3', 4, [], '22/12/2026'))

    def test_link_survives_a_new_name(self):
        self.demands['d'].update(titulo='Nome trocado', tentativa_de='b')
        self.assertEqual(self.by_id()['d']['tentativa'], 4)

    def test_two_vsls_with_the_same_name_are_not_mixed(self):
        self.demands.update([demand('a2', 'VSL 3', '2026-12-20T11:00:00')])
        self.assertFalse(any('anterior_de' in c for c in self.by_id().values()))

    def test_broken_link_does_not_loop(self):
        self.demands['a']['tentativa_de'], self.demands['b']['tentativa_de'] = 'b', 'a'
        self.assertEqual(len(AT.roots(self.demands)), len(self.demands))


class FlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name).resolve()
        (root / 'projetos').mkdir()
        for patcher in (patch.object(E, 'ROOT', root / 'esteira'), patch.object(E, 'follow_squad_tasks', lambda: None),
                        patch.object(STORAGE, 'roots', return_value=[root / 'projetos'])):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_restarted_vsl_does_not_start_again_by_itself(self):
        today = date.today().strftime('%d/%m/%Y')
        first = dict([demand('a', 'VSL 3', '2026-12-20T10:00:00', prazo=today)])
        with patch.object(E, 'preferences', return_value=E.DEFAULTS | {'iniciar_automaticamente': True}):
            E.save(first)
            self.assertEqual(E.auto_candidates(), ['a'])
            E.save(first | dict([demand('b', 'VSL 3 · Novo início', '2026-12-20T12:00:00', tentativa_de='a')]))
            self.assertEqual(E.auto_candidates(), [])
            shown = [c for c in E.board()['itens'] if not c.get('anterior_de')]
        self.assertEqual([(c['id'], c['prazo_dias']) for c in shown], [('b', 0)])

    def test_restarting_a_restart_keeps_one_suffix_and_the_link(self):
        out = STORAGE.roots('fatiador')[0] / 'p'
        (out / 'trocas').mkdir(parents=True)
        (out / 'transcricao_bruta.json').write_text('{}')
        (out / '_fonte.mp4').write_bytes(b'x')
        E.save(dict([demand('b', 'VSL 3 · Novo início', '2026-12-20T12:00:00', pasta='p')]))
        with patch.object(E.STORAGE, 'job_folder', return_value=out), patch.object(E, 'project_dir', side_effect=lambda d: out if d.get('pasta') else None):
            new = E.regenerate_vsl('b', 'recomecar')
        saved = E.load()[new['id']]
        self.assertEqual((saved['titulo'], saved['tentativa_de']), ('VSL 3 · Novo início', 'b'))


if __name__ == '__main__':
    unittest.main()
