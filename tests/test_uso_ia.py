"""A IA decide de quem é a forma citada; o app confere o texto antes de aceitar."""
import json
import unittest
from unittest.mock import patch

import test_gemini_formas as GT
from plataforma import conferencia_uso as CU, trocas as T, uso_ia as U

DROPS = {'ativo': True, 'origem': 'capsule', 'destino': 'dropper', 'uso_novo': '', 'descricao_nova': ''}
PATCH = dict(DROPS, origem='patch')


def item(text, **extra):
    return dict({'id': 'x', 'fala': True, 'inicio_ms': 0, 'fim_ms': 3000, 'original': text, 'atual': text, 'oferta': False, 'bloco': {}}, **extra)


def answer(decision, owner='nosso produto', text=''):
    return {'decisao': decision, 'de_quem': owner, 'texto': text, 'motivo': 'teste'}


class RulesTests(unittest.TestCase):
    def bad(self, original, text, form=PATCH, product='NOVA'):
        return ' '.join(U.problems(item(original), text, form, product))

    def test_natural_text_in_the_new_form_is_accepted(self):
        self.assertEqual(self.bad('Every single person who wore the patch for 6 months improved.', 'Every single person who took the drops for 6 months improved.'), '')
        self.assertEqual(self.bad('One soft gel.', 'Just your drops.', DROPS), '')

    def test_word_swap_and_leftover_gestures_are_refused(self):
        self.assertIn('dropper', self.bad('Every person who wore the patch improved.', 'Every person who took the dropper improved.'))
        self.assertIn('forma antiga', self.bad('You stick the patch on your arm.', 'You stick the drops on your arm.'))

    def test_invented_dose_lost_price_and_missing_name_are_refused(self):
        self.assertIn('Número', self.bad('Just wear the patch.', 'Just take 12 drops.'))
        self.assertIn('$79', self.bad('Get the box of patches for $79 today.', 'Get the bottle of drops today.'))
        self.assertIn('NOVA', self.bad('Put the NOVA patch on.', 'Take the drops.'))

    def test_size_has_to_fit_the_original_time(self):
        original = 'I gave them the patch with one simple instruction and nothing else at all.'
        self.assertIn('longo demais', self.bad(original, ' '.join(['the drops'] * 20)))
        self.assertIn('curto demais', self.bad(original, 'Take the drops.'))

    def test_testimony_never_says_your_drops(self):
        self.assertIn('nunca "your', self.bad('I kept forgetting, but the patch saved me.', 'I kept forgetting, but your drops saved me.'))
        self.assertIn('nunca "your', self.bad('All they did was take one soft gel.', 'All they did was take your drops.', DROPS))
        self.assertEqual(self.bad('One soft gel every morning.', 'Take your drops.', DROPS), '')

    def test_new_form_cannot_end_up_on_the_worse_side(self):
        self.assertTrue(U.worse_form('It works better than any pill, powder, or drops.', DROPS))
        self.assertFalse(U.worse_form('People needed more than just the drops.', DROPS))


    def test_new_form_leaves_a_simple_list_without_the_api(self):
        clean = lambda text: U.without_new_form(text, DROPS)
        self.assertEqual(clean('It is 300 times more effective than any pill, powder, or drops.'), 'It is 300 times more effective than any pill or powder.')
        self.assertEqual(clean('Better than drops, pills, shots, or powder.'), 'Better than pills, shots, or powder.')
        self.assertEqual(clean('Stronger than pills or drops.'), 'Stronger than pills.')
        self.assertEqual(clean('Better than drops.'), '', 'sem nada para comparar, a IA reescreve')
        self.assertEqual(clean('Better than the drops my doctor gave me last year, or nothing.'), '')


class DecideTests(unittest.TestCase):
    def job(self):
        return type('Job', (), {'cancel': False, 'step': '', 'pct': 0})()

    def decide(self, text, *answers, form=DROPS, **extra):
        calls = []

        def request(batch, *_):
            calls.append(batch[0])
            return {'x': dict(answers[min(len(calls), len(answers)) - 1])}
        result = U.decide(self.job(), [item(text, **extra)], form, 'NOVA', [], 'k', request)['x']
        return result, calls

    def test_other_peoples_pills_keep_the_original_audio(self):
        result, calls = self.decide('He was taking every pill on schedule and got worse.', answer('manter', 'remédios do médico'), comparacao=True)
        self.assertEqual((result['decisao'], result['problemas'], len(calls)), ('manter', [], 1))

    def test_rewriting_a_competitor_as_our_product_is_sent_back(self):
        result, calls = self.decide('Capsules sold in endless videos.', answer('adaptar', 'concorrentes', 'The drops sold in endless videos.'),
                                    answer('manter', 'concorrentes'), comparacao=True)
        self.assertEqual((result['decisao'], result['problemas']), ('manter', []))
        self.assertIn('concorrentes', calls[1]['recusado']['motivo'])

    def test_refused_text_goes_back_with_the_reason_and_stops_at_the_limit(self):
        result, calls = self.decide('Take one soft gel with NOVA.', answer('adaptar', text='Take one soft gel.'))
        self.assertEqual(len(calls), U.ROUNDS)
        self.assertIn('NOVA', calls[1]['recusado']['motivo'])
        self.assertTrue(result['problemas'], 'sobra para o editor com o motivo')

    def test_line_with_only_the_name_never_reaches_the_api(self):
        result, calls = self.decide('NOVA works.', answer('adaptar', text='x'))
        self.assertEqual((result['decisao'], calls), ('manter', []))


class ReadingNoteTests(unittest.TestCase):
    """Frases sem a palavra da forma, apontadas pela leitura do roteiro inteiro (caso GL Patch → gotas)."""
    decide, job = DecideTests.decide, DecideTests.job

    def note(self, kind, problem='x'):
        return {'comparacao': True, 'leitura': {'tipo': kind, 'problema': problem}}

    def test_failed_attempt_with_the_new_form_changes_target(self):
        text = 'I tried liquids, but they were messy and impossible to travel with.'
        result, calls = self.decide(text, answer('adaptar', 'tentativa que falhou', 'I tried liquids, but they were hard to carry.'),
                                    answer('adaptar', 'tentativa que falhou', 'I tried powders, but they were messy and impossible to travel with.'),
                                    form=PATCH, **self.note('critica_nova', 'Fala mal de líquidos; gotas são um líquido.'))
        self.assertEqual((result['decisao'], result['problemas'], len(calls)), ('adaptar', [], 2))
        self.assertIn('powders', result['texto'])
        self.assertIn('gotas são um líquido', calls[0]['problema'])
        self.assertIn('Troque o alvo', calls[1]['recusado']['motivo'])

    def test_promise_only_the_patch_could_make_is_refused(self):
        for text in ('Because it bypasses your gut.', "And because you don't swallow it, there are zero fillers.", 'It skips the stomach acid completely.'):
            self.assertIn('forma antiga', ' '.join(U.problems(item(text), text, PATCH, 'NOVA')), text)
        self.assertEqual(U.problems(item('Because it bypasses your gut.'), "Because it's a simple liquid formula.", PATCH, 'NOVA'), [])
        self.assertEqual(U.problems(item('And you do not have to swallow pills.'), "You don't have to swallow a single pill.", PATCH, 'NOVA'), [])

    def test_keeping_a_flagged_line_is_asked_once_more_and_then_respected(self):
        result, calls = self.decide('David swore he took his capsule at seven.', answer('manter', 'remédio do David'),
                                    form=PATCH, **self.note('so_antiga', 'Cita cápsula.'))
        self.assertEqual((result['decisao'], result['problemas'], len(calls)), ('manter', [], 2))
        self.assertIn('Cita cápsula.', calls[1]['recusado']['motivo'])

    def test_old_form_of_our_product_cannot_be_kept(self):
        """"If we manufacture a patch that beats Ozempic": a IA achava que era do fabricante e mantinha."""
        text = 'If we manufacture a patch that beats Ozempic, they will bankrupt us.'
        result, calls = self.decide(text, answer('manter', 'fabricantes'), answer('manter', 'fabricantes'),
                                    answer('adaptar', text='If we manufacture a formula that beats Ozempic, they will bankrupt us.'),
                                    form=PATCH, **self.note('referencia', 'Cita o adesivo.'))
        self.assertEqual((result['decisao'], result['problemas'], len(calls)), ('adaptar', [], 3))
        self.assertIn('deixa de existir', calls[1]['recusado']['motivo'])
        self.assertFalse(U.old_only('He took every pill.', DROPS), 'comprimido pode ser de qualquer remédio')

    def test_what_failed_never_becomes_our_product(self):
        bad = lambda old, new: ' '.join(U.problems(item(old), new, PATCH, 'NOVA'))
        for old, new in (("The man who couldn't stabilize his sugar with pills walked in.", "The man who couldn't stabilize his sugar with NOVA walked in."),
                         ('With the capsules, we had a 96% success rate.', 'With the drops, we had a 96% success rate.'),
                         ('I struggled with capsules, but NOVA changed the game.', 'I struggled with taking drops, but NOVA changed the game.')):
            self.assertIn('não é o nosso produto', bad(old, new), new)
        for old, new in (('I kept forgetting the pills, but the patch saved me.', 'I kept forgetting the pills, but the drops saved me.'),
                         ('A pill is a sledgehammer.', 'A rigid routine is a sledgehammer.'),
                         ('No swallowing pills, just one patch.', 'No fuss, just your drops.')):
            self.assertNotIn('não é o nosso produto', bad(old, new), new)

    def test_skin_promise_without_the_word_patch_is_found_without_the_ai(self):
        for text in ('It releases the formula drop by drop, nanogram by nanogram, directly into your bloodstream.', 'We removed the digestion.',
                     'It only needs your skin.', 'Because it bypasses your gut.'):
            self.assertTrue(U.unspoken_claim(text, PATCH), text)
        self.assertIsNone(U.unspoken_claim('The sugar in your bloodstream drops.', PATCH))
        self.assertIsNone(U.unspoken_claim('It bypasses your gut.', DROPS), 'cápsula para gotas: a VSL não prometia isso do produto')

    def test_our_product_does_not_enter_the_story_before_the_discovery(self):
        def run(discovery):
            calls = []

            def request(batch, *_):
                calls.append(batch[0])
                return {'x': answer('adaptar', text='You must take your drops for 180 days.') if len(calls) == 1 else answer('manter', 'versão antiga')}
            line = item('You must take it for 180 days.', leitura={'tipo': 'critica_nova', 'problema': 'x'})
            return U.decide(self.job(), [line], PATCH, 'NOVA', [], 'k', request, None, discovery)['x']
        self.assertEqual((run(5000)['decisao'], run(None)['decisao']), ('manter', 'adaptar'))
        self.assertFalse(U.too_early('The patch saved me.', 'The drops saved me.', PATCH, 'NOVA'), 'depoimento no começo já cita o produto')

    def test_repeated_crutch_is_sent_back_once(self):
        calls = []

        def request(batch, *_):
            calls.append(batch)
            return {b['id']: answer('adaptar', text='Because it is a liquid formula you take by mouth.') for b in batch}
        lines = [item('Because it enters through your skin, not your mouth.', id=i, inicio_ms=ms, fim_ms=ms + 900, leitura={'tipo': 'so_antiga', 'problema': 'x'})
                 for i, ms in (('a', 0), ('b', 5000), ('c', 200000))]
        result = U.decide(self.job(), lines, PATCH, 'NOVA', [], 'k', request)
        self.assertEqual([b['id'] for b in calls[1]], ['b'], 'só a repetição próxima volta')
        self.assertEqual(result['b']['problemas'], [], 'na segunda vez aceita: não para o trabalho por estilo')

    def test_word_that_was_never_about_usage_does_not_stop_the_work(self):
        self.assertEqual(U.problems(item('We removed the memory, we removed the digestion, we removed the human error.'),
                                    'We removed the complexity, we removed the friction, we removed the human error.', PATCH, 'NOVA'), [])

    def test_nickname_is_not_replaced_by_the_product_name(self):
        bad = lambda old, new: ' '.join(U.problems(item(old), new, PATCH, 'NOVA'))
        self.assertIn('não escreva "NOVA"', bad('How did she do it with this gelatin trick?', 'How did she do it with NOVA?'))
        self.assertEqual(bad('How did she do it with the patch?', 'How did she do it with NOVA?'), '')
        self.assertEqual(bad('They are fusing it into an adhesive matrix.', 'They are fusing it into NOVA.'), '')

    def test_suspicion_without_a_better_text_keeps_the_original_and_does_not_stop(self):
        worse = answer('adaptar', text='And look, Jenna, these are not ordinary drops.')
        line = 'And look, Jenna, this is not a supplement.'
        result, calls = self.decide(line, worse, form=PATCH, **self.note('so_antiga'))
        self.assertEqual((result['decisao'], result['problemas'], len(calls)), ('manter', [], U.ROUNDS))
        for old in ('Just stick it on and forget it.', 'It goes to work through your skin.', 'It bypasses your gut.'):
            self.assertFalse(U.stands_alone(item(old, **self.note('so_antiga')), PATCH), old + ' não pode ficar calada no vídeo')
        # Crítica que atinge a forma nova não pode ficar: aí sim vai para o editor.
        result, _ = self.decide('I tried liquids, but they were messy.', answer('adaptar', 'tentativa', 'I tried liquids, but they were bad.'),
                                form=PATCH, **self.note('critica_nova'))
        self.assertTrue(result['problemas'])

    def test_answer_that_belongs_to_the_next_line_is_refused(self):
        texts = {'a': 'What capsule is that?', 'b': "It's not the cream, it's this Korean capsule.", 'c': "It's not the cream I advertise, it's this Korean capsule."}
        lines = [item(text, id=i, inicio_ms=ms, fim_ms=ms + 900, leitura={'tipo': 'so_antiga', 'problema': 'x'}) for i, ms, text in (
            ('a', 0, 'Wow, Martha!'), ('b', 1000, 'It exploded, thousands of women asking, what gummy is that?'),
            ('c', 2000, "It's not the cream I advertise, it's this Korean gummy."))]
        calls = []

        def request(batch, *_):
            calls.append({b['id']: b.get('recusado', {}).get('motivo', '') for b in batch})
            return {b['id']: answer('adaptar', text=texts[b['id']]) for b in batch}
        result = U.decide(self.job(), lines, {'ativo': True, 'origem': 'gummy', 'destino': 'capsule'}, 'JELLYGEN', [], 'k', request)
        self.assertEqual(sorted(calls[1]), ['a', 'b'])
        self.assertIn('é de outro trecho', calls[1]['a'])
        self.assertEqual((result['a']['decisao'], result['a']['problemas']), ('manter', []), 'fala que nem cita a forma fica com o áudio original')
        self.assertEqual(result['b']['texto'], '')
        self.assertTrue(result['b']['problemas'], 'essa cita a goma: vai para o editor, nunca com a fala do vizinho')
        self.assertEqual(result['c']['problemas'], [])

    def test_answer_copied_from_a_line_already_solved_is_refused(self):
        line, near = item('Type 5 collagen is destroyed by heat and pressure.'), "It's not a marketing choice that I put the 4 actives in a capsule, Jenna. Boil it."
        self.assertTrue(U.swapped(line, "And it's not a marketing choice that I put the actives in a capsule, Jenna.", [line], near))
        self.assertFalse(U.swapped(item('One soft gel.'), 'Take the formula.', [], 'Every day you take the formula.'), 'frase curta e genérica pode se repetir')

    def test_flaw_shared_with_the_new_form_is_insisted_once(self):
        line = 'He failed because pills have an Achilles heel: digestion and time.'
        better = answer('adaptar', 'tentativa que falhou', 'He failed because pills have an Achilles heel: memory and time.')
        result, calls = self.decide(line, answer('manter', 'tentativa que falhou'), answer('manter', 'tentativa que falhou'), better, form=PATCH, **self.note('critica_nova'))
        self.assertEqual((result['texto'], result['problemas']), (better['texto'], []))
        self.assertIn('também atinge o nosso produto', calls[2]['recusado']['motivo'])
        result, _ = self.decide(line, answer('manter', 'tentativa que falhou'), form=PATCH, **self.note('critica_nova'))
        self.assertEqual((result['decisao'], result['problemas']), ('manter', []), 'insistiu e a IA manteve: não para o trabalho por isso')

    def test_product_name_has_to_be_written_exactly(self):
        form = {'ativo': True, 'origem': 'gummy', 'destino': 'capsule'}
        bad = lambda old, new: ' '.join(U.problems(item(old), new, form, 'JELLYGEN'))
        self.assertIn('não é o nome do produto', bad('Gelogen, less than $2 a day.', 'Jellagen, less than $2 a day.'))
        self.assertEqual(bad('Gelogen, less than $2 a day.', 'JELLYGEN, less than $2 a day.'), '', 'a transcrição errou o nome antigo')

    def test_unchanged_text_is_the_original_audio(self):
        text = 'With the capsules, we had a 96% success rate.'
        result, _ = self.decide(text, answer('adaptar', text=text), form=PATCH, **self.note('comparacao'))
        self.assertEqual((result['decisao'], result['problemas']), ('manter', []))

    def test_new_speed_promise_is_refused(self):
        original = 'But the game changer: because it enters through your skin, it skips the stomach acid.'
        self.assertIn('rapidez', ' '.join(U.problems(item(original), 'But the game changer: because it is a liquid formula, it gets to work right away.', PATCH, 'NOVA')))
        self.assertEqual(U.problems(item('The patch works fast for everyone.'), 'The formula works fast for everyone.', PATCH, 'NOVA'), [])

    def test_ai_knows_if_the_line_comes_before_the_product_appears(self):
        calls = []

        def request(batch, *_):
            calls.extend(batch)
            return {b['id']: answer('manter', 'versão antiga') for b in batch}
        lines = [item('David took his capsule.', id='a', inicio_ms=1000, fim_ms=2000), item('He took his capsule.', id='b', inicio_ms=9000, fim_ms=9900)]
        U.decide(self.job(), lines, PATCH, 'NOVA', [], 'k', request, None, 5000)
        self.assertEqual([c['momento'].split()[0] for c in calls[:2]], ['antes', 'depois'])

    def test_name_line_with_an_old_promise_goes_to_the_ai(self):
        line = 'NOVA removes your routine from the equation.'
        self.assertTrue(U.only_name(item(line), PATCH, 'NOVA'))
        self.assertTrue(U.only_name(item(line, leitura={'tipo': 'referencia', 'problema': 'x'}), PATCH, 'NOVA'))
        self.assertFalse(U.only_name(item(line, leitura={'tipo': 'so_antiga', 'problema': 'x'}), PATCH, 'NOVA'))

    def test_one_argument_travels_in_the_same_request(self):
        at = lambda *seconds: [item('x', id=str(s), inicio_ms=s * 1000, fim_ms=s * 1000 + 900) for s in seconds]
        near, far = at(*range(0, 50, 5)), at(300, 305, 310, 315)
        self.assertEqual([len(b) for b in U.batches(near + far)], [10, 4], 'o segundo raciocínio não é cortado ao meio')
        self.assertEqual([len(b) for b in U.batches(at(0, 100, 200))], [3], 'trechos soltos dividem o pedido')

    def test_context_already_speaks_the_new_form(self):
        words = [{'text': w, 'start': i * 1000, 'end': i * 1000 + 900} for i, w in enumerate('It was on the skin. I found the patch.'.split())]
        first, second = item('It was on the skin.', id='a', inicio_ms=0, fim_ms=4900), item('I found the patch.', id='b', inicio_ms=5000, fim_ms=8900)
        done = {'a': dict(answer('adaptar', text='It was in the form.'), problemas=[])}
        self.assertEqual(U._context(words, [first, second], done)(5000, 8900)[0], 'It was in the form.')
        self.assertEqual(U._context(words, [first, second], {})(5000, 8900)[0], 'It was on the skin.')


class PlanTests(unittest.TestCase):
    setUpClass = classmethod(GT.B.FlowTests.setUpClass.__func__)
    tearDownClass = classmethod(GT.B.FlowTests.tearDownClass.__func__)
    tearDown = GT.GeminiTests.tearDown
    job = GT.GeminiTests.job

    def setUp(self):
        GT.B.FlowTests.setUp(self)
        text = 'Oldbrand works. We put the formula into one tiny soft gel. Doctors gave him more pills. Try Oldbrand.'
        words = [{'text': w, 'start': 1000 + i * 300, 'end': 1250 + i * 300, 'speaker': 'A'} for i, w in enumerate(text.split())]
        (self.out / 'transcricao_bruta.json').write_text(json.dumps({'words': words, 'utterances': [{'speaker': 'A', 'start': 1000, 'end': 8000, 'text': text}]}))
        (self.out / 'frases_TEST.json').write_text(json.dumps({'produto': 'Oldbrand', 'produto_novo': 'Newbrand', 'frases': [
            {'n': 1, 'start': 1000, 'end': 1550, 'text': 'Oldbrand works.', 'novo': 'Newbrand works.', 'speaker': 'A'}]}))
        self.plan = T.build(self.out, 'Oldbrand', False, dict(DROPS))
        self.calls, self.scripts, self.flags = 0, [], {}

    def request(self, batch, *_):
        self.calls += 1
        return {b['id']: answer('adaptar', text='We put the formula into the drops.') if 'soft gel' in b['trecho'] else answer('manter', 'remédios do médico')
                for b in batch}

    def run_ai(self):
        return U.run(self.job(), self.out, 'k', self.request, self.read, self.story)

    def story(self, *_):
        return {'historia': 'O médico criou a fórmula.', 'descoberta': 1}

    def read(self, lines, *_):
        self.scripts.append(lines)
        return {n: note for n, text in enumerate(lines) for part, note in self.flags.items() if part in text}

    def test_lines_without_the_product_name_enter_the_plan_and_survive_a_rebuild(self):
        self.run_ai()
        row = next(r for r in T.load(self.out)['itens'] if 'soft gel' in r['original'])
        self.assertEqual((row['novo'], row['forma_confirmada']), ('We put the formula into the drops.', True))
        self.assertFalse(CU.scan(self.out)['pendencias'] and [p for p in CU.scan(self.out)['pendencias'] if p['status'] != 'fora_da_selecao'])
        used = self.calls
        T.build(self.out, 'Oldbrand')
        self.run_ai()
        row = next(r for r in T.load(self.out)['itens'] if 'soft gel' in r['original'])
        self.assertEqual((row['novo'], self.calls), ('We put the formula into the drops.', used), 'reaproveita sem nova consulta')

    def test_line_without_the_form_word_enters_the_plan_when_the_reading_flags_it(self):
        self.flags = {'Doctors gave him': {'tipo': 'critica_nova', 'problema': 'Fala mal.'}, 'Newbrand works': {'tipo': 'so_antiga', 'problema': 'Promessa antiga.'}}
        base = self.request
        self.request = lambda batch, *a: {**base(batch), **{b['id']: answer('adaptar', text='Doctors gave him more advice.' if 'Doctors' in b['trecho'] else 'Newbrand really works.')
                                                           for b in batch if b.get('problema')}}
        self.run_ai()
        texts = {r['original']: r['novo'] for r in T.load(self.out)['itens']}
        self.assertEqual((texts['Doctors gave him more pills.'], texts['Oldbrand works.']), ('Doctors gave him more advice.', 'Newbrand really works.'))
        self.assertIn('Newbrand works.', self.scripts[0], 'lê com o nome novo do produto')
        self.assertIn('Doctors gave him more advice.', self.scripts[1], 'relê o roteiro já adaptado')
        self.assertFalse(U.pending(self.out), 'roteiro lido uma vez só')

    def test_second_reading_gets_one_more_rewrite(self):
        self.flags = {'into the drops': {'tipo': 'comparacao', 'problema': 'Ainda soa como cápsula.'}}
        base, seen = self.request, []

        def request(batch, *a):
            again = [b for b in batch if b.get('recusado', {}).get('motivo') == 'Ainda soa como cápsula.']
            seen.extend(again)
            return {**base(batch), **{b['id']: answer('adaptar', text='We made the formula liquid.') for b in again}}
        self.request = request
        self.run_ai()
        row = next(r for r in T.load(self.out)['itens'] if 'soft gel' in r['original'])
        self.assertEqual((row['novo'], len(seen)), ('We made the formula liquid.', 1))
        T.build(self.out, 'Oldbrand')
        self.run_ai()
        self.assertEqual(next(r for r in T.load(self.out)['itens'] if 'soft gel' in r['original'])['novo'], 'We made the formula liquid.')

    def test_project_with_voices_is_not_read_again(self):
        plan = T.load(self.out)
        self.assertTrue(U.reading_due(self.out, plan))
        plan['itens'][0]['audio'] = {'arquivo': 'x.mp3'}
        self.assertFalse(U.reading_due(self.out, plan))

    def test_rules_net_does_not_touch_a_project_that_already_has_voices(self):
        plan = T.load(self.out)
        claim = lambda text, form: {'tipo': 'so_antiga', 'problema': 'x'} if text.startswith('Try') else None
        flagged = lambda: [i['original'] for i in U.pending_items(self.out, plan, CU.config(plan)) if i.get('leitura')]
        with patch.object(U, 'unspoken_claim', claim):
            self.assertEqual(flagged(), ['Try Oldbrand.'])
            plan['itens'][0]['audio'] = {'arquivo': 'x.mp3'}
            self.assertEqual(flagged(), [])

    def test_kept_line_is_not_an_alert_in_the_final_check(self):
        from plataforma import coerencia as CO
        self.run_ai()
        self.assertEqual([p['texto'] for p in CO.check(self.out)['pendencias'] if 'pills' in p['texto']], [])

    def test_failure_midway_keeps_what_was_already_decided(self):
        def broken(batch, *args):
            if self.calls:
                raise ValueError('Limite de uso do Gemini atingido no momento (HTTP 429).')
            return self.request(batch, *args)
        with patch.object(U, 'BATCH', 1), self.assertRaisesRegex(ValueError, '429'):
            U.run(self.job(), self.out, 'k', broken, self.read, self.story)
        self.assertEqual(len(U.load(self.out)['itens']), 1)

    def test_delivery_card_answers_every_pending_line_at_once(self):
        from plataforma import automatico as A, esteira as E
        text = 'We put it into one soft gel. Take one soft gel every morning.'
        words = [{'text': w, 'start': 1000 + i * 300, 'end': 1250 + i * 300, 'speaker': 'A'} for i, w in enumerate(text.split())]
        (self.out / 'transcricao_bruta.json').write_text(json.dumps({'words': words, 'utterances': [{'speaker': 'A', 'start': 1000, 'end': 6000, 'text': text}]}))
        (self.out / 'frases_TEST.json').write_text(json.dumps({'produto': 'Oldbrand', 'produto_novo': 'Newbrand', 'frases': []}))
        plan = T.load(self.out)
        plan.update(itens=[], recuperadas_visuais=[], speakers=['A'])
        T.write(T.plan_path(self.out), plan)
        message = 'Há 2 trechos com o modo de uso antigo sem decisão.'
        T.write(A.path(self.out), {'fase': 'entrega', 'estado': 'pausado', 'mensagem': message, 'config': {}})
        card = E.delivery_audit_review(self.out, message, T.load(self.out))
        self.assertEqual((card['total'], len(card['itens'])), (2, 2))
        first, second = card['itens']
        answers = [{'pendencia': first['id'], 'decisao': 'corrigir', 'texto': 'We put it into the drops.', 'speaker': 'A'},
                   {'pendencia': second['id'], 'decisao': 'manter', 'motivo': 'curto'}]
        with self.assertRaisesRegex(ValueError, '1 de 2 respostas já foram salvas'):
            E.decide_delivery_audit(self.out, {'respostas': answers})
        answers[1]['motivo'] = 'Fala de outro produto citado na história.'
        E.decide_delivery_audit(self.out, {'respostas': answers})
        self.assertEqual([p['status'] for p in CU.scan(self.out)['pendencias'] if p['status'] != 'sem_audio'], [])
        self.assertEqual([r['novo'] for r in T.load(self.out)['itens']], ['We put it into the drops.'])


if __name__ == '__main__':
    unittest.main()
