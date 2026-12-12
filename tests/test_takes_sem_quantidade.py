"""Preenchimento automático dos takes: fala sem quantidade vira UGC e quantidade sem take vira take genérico."""
import unittest
from contextlib import ExitStack
from unittest.mock import patch

from plataforma import fechamento as FC, montagem as MT, takes_completos as TC, trocas as T, visuais as V, workflow as W


def asset(aid, categoria, kit=None, uso='produto', duration=1.0):
    return {'id': aid, 'kind': 'video', 'categoria': categoria, 'kit': kit, 'uso': uso, 'duration': duration}


def mention(mid, start, end, kit=None, **extra):
    return dict({'id': mid, 'start': start, 'end': end, 'kit': kit, 'text': mid}, **extra)


class FallbackTests(unittest.TestCase):
    def run_schedule(self, assets, rows, **state):
        state = dict({'modo_takes': 'encaixar', 'assets': assets}, **state)
        with ExitStack() as stack:
            stack.enter_context(patch.object(W, 'require_takes'))
            stack.enter_context(patch.object(T, 'source', return_value='fonte.mp4'))
            stack.enter_context(patch.object(T, 'probe', return_value={'fps': 10, 'duration': 60}))
            stack.enter_context(patch.object(T, 'load', return_value={'itens': []}))
            stack.enter_context(patch.object(MT, 'edits', return_value=[]))
            stack.enter_context(patch.object(V, 'covered_mentions', return_value=rows))
            stack.enter_context(patch.object(V, 'first_product_mention', return_value=0))
            stack.enter_context(patch.object(V, 'write'))
            return TC.schedule('/projeto', state, seed=7)

    def by_mention(self, state):
        groups = {}
        for segment in state['segments']:
            groups.setdefault(segment['mention'], []).append(segment)
        return groups

    def test_speech_without_quantity_uses_ugc_and_varies(self):
        assets = [asset('ugc1', 'ugc', uso='depoimento'), asset('ugc2', 'ugc', uso='depoimento'), asset('ugc3', 'ugc', uso='depoimento'),
                  asset('k6', 'potes', kit=6)]
        state = self.run_schedule(assets, [mention('m1', 1000, 4000), mention('m2', 8000, 11000)])
        self.assertFalse(state['issues'])
        used = [s['asset'] for s in state['segments']]
        self.assertTrue(set(used) <= {'ugc1', 'ugc2', 'ugc3'})
        self.assertGreater(len(set(used)), 1)
        for a, b in zip(state['segments'], state['segments'][1:]):
            self.assertNotEqual(a['asset'], b['asset'])
        self.assertTrue(all(s['sorteio_produto'] for s in state['segments']))
        self.assertFalse(state['fallbacks'])

    def test_quantity_without_take_uses_generic_and_notes_it(self):
        assets = [asset('k3', 'potes', kit=3), asset('ugc1', 'ugc', uso='depoimento'), asset('est', 'estoque', uso='apoio'),
                  asset('seta', 'seta', uso='apoio')]
        state = self.run_schedule(assets, [mention('m6', 1000, 4000, kit=6), mention('m3', 8000, 9000, kit=3)])
        self.assertFalse(state['issues'])
        groups = self.by_mention(state)
        self.assertTrue({s['asset'] for s in groups['m6']} <= {'ugc1', 'est'})
        self.assertTrue(all(s['substituto'] == 'generico' and s['kit_detectado'] == 6 for s in groups['m6']))
        self.assertEqual({s['asset'] for s in groups['m3']}, {'k3'})
        self.assertEqual([(n['mention'], n['substituto']) for n in state['fallbacks']], [('m6', 'generico')])
        self.assertNotIn('seta', [s['asset'] for s in state['segments']])

    def test_without_ugc_speech_uses_any_product_take(self):
        state = self.run_schedule([asset('k3', 'potes', kit=3), asset('k6', 'potes', kit=6)], [mention('m1', 1000, 3000)])
        self.assertFalse(state['issues'])
        self.assertTrue({s['asset'] for s in state['segments']} <= {'k3', 'k6'})
        self.assertEqual(state['fallbacks'][0]['substituto'], 'produto')

    def test_folder_with_a_freely_named_still_covers_the_requested_window(self):
        asset_image = dict(asset('DSC_0007', 'outro'), kind='imagem')
        state = self.run_schedule([asset_image], [mention('m1', 1000, 4000)], nomes_livres=True)
        self.assertFalse(state['issues'])
        self.assertEqual([(s['asset'], s['start_frame'], s['end_frame']) for s in state['segments']],
                         [('DSC_0007', 10, 40)])

    def test_nothing_to_cover_stays_an_issue_without_inventing(self):
        state = self.run_schedule([asset('seta', 'seta', uso='apoio'), asset('k3', 'potes', kit=3)], [mention('m6', 1000, 3000, kit=6)])
        self.assertEqual([i['mention'] for i in state['issues']], ['m6'])
        self.assertFalse(state['segments'])


if __name__ == '__main__':
    unittest.main()
