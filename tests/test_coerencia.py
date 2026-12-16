"""Checagem final do roteiro, registro de correções e forma do produto no vídeo."""
import json
import os
import tempfile
import unittest
from pathlib import Path

from plataforma import aprendizado as A, coerencia as C, forma_video as FV, trocas as T


def words(sentences, speaker='A'):
    out, t, spans = [], 0, []
    for sentence in sentences:
        start = t
        for w in sentence.split():
            out.append({'text': w, 'start': t, 'end': t + 300, 'speaker': speaker})
            t += 350
        spans.append((start, t - 50))
        t += 1500
    return out, spans


class Base(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.out = Path(self.temp.name) / 'projeto'
        (self.out / 'trocas').mkdir(parents=True)
        self.learn = Path(self.temp.name) / 'aprendizado'
        os.environ['RIPAGEM_APRENDIZADO'] = str(self.learn)
        self.addCleanup(os.environ.pop, 'RIPAGEM_APRENDIZADO', None)

    def script(self, sentences):
        data, self.spans = words(sentences)
        (self.out / 'transcricao_bruta.json').write_text(json.dumps({'words': data}))

    def plan(self, rows=(), forma=None):
        plan = {'produto': 'Old', 'produto_novo': 'New', 'speakers': ['A'], 'forma': forma or {'ativo': False}, 'itens': list(rows)}
        T.write(T.plan_path(self.out), plan)
        return plan

    def row(self, index, novo, approved=True, **kw):
        a, b = self.spans[index]
        original = ' '.join(w['text'] for w in json.loads((self.out / 'transcricao_bruta.json').read_text())['words'] if a <= w['start'] <= b)
        return {'id': 'r%d' % index, 'inicio_ms': a, 'fim_ms': b, 'original': original, 'novo': novo, 'base_novo': novo,
                'speaker': 'A', 'aprovado': approved, **kw}


FORM = {'ativo': True, 'origem': 'dropper', 'destino': 'capsule', 'uso_original': '', 'uso_novo': '', 'descricao_nova': ''}


class FormCoherenceTests(Base):
    def test_uncovered_criticism_of_new_form_blocks(self):
        self.script(['Pills are a waste of money.', 'Our formula is pure.'])
        report = C.check(self.out, self.plan(forma=FORM))
        self.assertEqual([i['tipo'] for i in report['pendencias']], ['forma_nova_criticada'])
        with self.assertRaisesRegex(ValueError, 'checagem final'):
            C.require(self.out)

    def test_approved_rewrite_clears_the_issue(self):
        self.script(['Pills are a waste of money.', 'Our drops are pure.'])
        rows = [self.row(0, 'Drops are a waste of money.'), self.row(1, 'Our capsules are pure.')]
        self.assertEqual(C.check(self.out, self.plan(rows, FORM))['pendencias'], [])
        # Fala não aprovada não entra no vídeo: o trecho original volta a contar.
        rows[1]['aprovado'] = False
        report = C.check(self.out, self.plan(rows, FORM))
        self.assertEqual([i['tipo'] for i in report['pendencias']], ['forma_antiga_como_produto'])

    def test_ignore_is_recorded_and_reversible(self):
        self.script(['Pills are a waste of money.'])
        self.plan(forma=FORM)
        issue = C.check(self.out)['pendencias'][0]
        self.assertEqual(C.ignore(self.out, issue['id'], 'Fala do concorrente')['pendencias'], [])
        from plataforma.relatorio_ripagem import review_decisions
        [event] = review_decisions(self.out)
        self.assertEqual(event['motivo_registrado'], 'Fala do concorrente')
        self.assertEqual(event['inicio_ms'], issue['inicio_ms'])
        self.assertEqual(event['texto'], issue['texto'])
        self.assertTrue(event['timecode_inicio'] and event['decidido_em'])
        self.assertEqual(A.events(['coerencia_ignorada'])[0]['tipo'], 'coerencia_ignorada')
        self.assertEqual(len(C.ignore(self.out, issue['id'], value=False)['pendencias']), 1)
        with self.assertRaises(ValueError):
            C.ignore(self.out, 'desconhecido')

    def test_known_product_form_without_change(self):
        self.script(['Capsules are useless.', 'Our capsules work.'])
        self.plan()
        self.assertEqual(C.check(self.out)['pendencias'], [])
        FV.choose(self.out, {'original': 'capsule'})
        self.assertEqual([i['tipo'] for i in C.check(self.out)['pendencias']], ['forma_nova_criticada'])


class ValueCoherenceTests(Base):
    def offers(self):
        kits = [{'original': 6, 'quantidade': 6, 'unitario': '39', 'total': '234'}]
        a, b = self.spans[0][0], self.spans[1][1]
        data = {'config': {'kits': kits, 'valores_permitidos': ['360']},
                'blocos': [{'start': a, 'end': b, 'quantidade': 6, 'precos_detectados': ['49', '294'], 'preco_detectado': '294'}]}
        T.write(self.out / 'trocas' / 'ofertas.json', data)

    def test_old_and_derived_values(self):
        self.script(['The 6-bottle kit is our best value.', 'That works out to $49 a bottle, for a total of $294.',
                     'You save $300 compared to the regular price.', 'You save $360 today.'])
        self.offers()
        rows = [self.row(1, 'That works out to $39 a bottle, for a total of $234.')]
        report = C.check(self.out, self.plan(rows))
        self.assertEqual([(i['tipo'], i['texto']) for i in report['pendencias']],
                         [('valor_derivado', 'You save $300 compared to the regular price.')])
        rows[0]['aprovado'] = False
        kinds = [i['tipo'] for i in C.check(self.out, self.plan(rows))['pendencias']]
        self.assertEqual(kinds, ['valor_antigo', 'valor_derivado'])


class LearningTests(Base):
    def test_save_records_accepted_and_corrected_rows(self):
        self.script(['Pills are a waste of money.', 'Our drops are pure.'])
        rows = [self.row(0, 'Drops are a waste of money.', False, forma_detectada=True),
                self.row(1, 'Our capsules are pure.', False, forma_detectada=True)]
        self.plan(rows, FORM)
        T.save(self.out, [{'id': 'r0', 'aprovado': True}, {'id': 'r1', 'novo': 'Our capsules are clean.', 'aprovado': True}])
        kinds = [e['tipo'] for e in A.events()]
        self.assertEqual(sorted(kinds), ['forma_aceita', 'forma_corrigida'])
        # Salvar de novo uma frase já aprovada não duplica o exemplo.
        T.save(self.out, [{'id': 'r0', 'aprovado': True}])
        self.assertEqual(len(A.events()), 2)
        self.assertEqual(A.summary()['forma']['taxa_correcao'], 0.5)
        corrected = A.similar('Our drops are so pure', ['forma_corrigida'])
        self.assertEqual(corrected[0]['final'], 'Our capsules are clean.')
        self.assertEqual(corrected[0]['papeis_original'], [{'forma': 'dropper', 'papel': 'produto'}])


class VideoFormTests(Base):
    def test_detection_alert_and_record(self):
        self.script(['Our drops are pure.', 'Put two drops under your tongue every morning.', 'Pills are a waste of money.'])
        state = FV.state(self.out)
        self.assertEqual(state['detectado']['forma'], 'dropper')
        state = FV.choose(self.out, {'original': 'capsule'})
        self.assertIn('conta-gotas', state['alerta'])
        self.assertIn('critica cápsulas', state['aviso_criticas'])
        self.assertEqual(A.events(['forma_do_video'])[0]['detectada'], 'dropper')
        state = FV.choose(self.out, {'original': 'dropper', 'novo': 'capsule'})
        self.assertIsNone(state['alerta'])
        with self.assertRaises(ValueError):
            FV.choose(self.out, {'original': 'nada'})


if __name__ == '__main__':
    unittest.main()


class OldFormSceneTests(Base):
    """Troca de forma: trechos em que a fala original cita a forma antiga viram marcador para B-roll."""

    def test_old_form_mentions_become_markers_even_when_the_speech_was_replaced(self):
        from plataforma import deteccao_visual as DV
        self.script(['This patch changed my life.', 'It works all day.', 'Then I tried other things for months.',
                     'Apply one patch every morning.'])
        rows = [self.row(0, 'This capsule changed my life.')]
        plan = self.plan(rows, forma={'ativo': True, 'origem': 'patch', 'destino': 'capsule'})
        scenes = DV.old_form_scenes(self.out, plan)
        self.assertEqual([s['inicio_ms'] for s in scenes], [self.spans[0][0], self.spans[3][0]])
        self.assertIn('B-roll de cápsula', scenes[0]['motivo'])
        self.assertEqual(DV.old_form_scenes(self.out, self.plan(rows)), [])
