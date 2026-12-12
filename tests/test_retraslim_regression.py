import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from plataforma import editorial as E, formas as F, gemini_formas as G, trocas as T


CONFIG = F.normalize({'ativo': True, 'origem': 'patch', 'destino': 'capsule', 'via_uso': 'oral'})


class RetraSlimRegressionTests(unittest.TestCase):
    def test_offer_and_faq_keep_amounts_and_unrelated_boxes(self):
        for source, expected in (
            ('Order six boxes for $294.', 'Order six bottles for $294.'),
            ('It comes to $49 per box.', 'It comes to $49 per bottle.'),
            ('Can I return a sealed box?', 'Can I return a sealed bottle?'),
            ('Check the box at checkout.', 'Check the box at checkout.'),
        ):
            self.assertEqual(F.adapt(source, CONFIG)[0], expected)
        self.assertTrue(F.rewrite_issue('Order six boxes for $294.',
                                        'Order three bottles for $147.', CONFIG))

    def test_residue_is_found_even_without_the_word_patch(self):
        for text in (
            'Stomach acid destroys 90% of the ingredients.',
            'It skips the stomach completely.',
            'This works with the heat of the skin.',
            'MIT researchers tested it on synthetic skin.',
            'Some people report itching.',
            'The ingredients oxidize before reaching the skin.',
            'Put on the first capsules.',
        ):
            with self.subTest(text=text):
                self.assertTrue(F.match(text, CONFIG))
                self.assertTrue(F.pending(F.adapt(text, CONFIG)[1]))
                self.assertTrue(F.rewrite_issue(text, text, CONFIG))
        self.assertFalse(F.rewrite_issue('MIT tested it on synthetic skin.',
                                         'Slimbound comes in capsule form.', CONFIG))

    def test_unrelated_scene_and_truncated_speech(self):
        original = "Grab that bikini you haven't worn in 8 years."
        self.assertEqual(F.adapt(original, CONFIG), (original, []))
        self.assertTrue(F.rewrite_issue(original, "Grab those capsules you haven't taken in 8 years.", CONFIG))
        self.assertTrue(F.rewrite_issue('I put on the patch.', 'I took the capsule, the Show.', CONFIG))

    def test_gemini_rejects_new_errors_before_application(self):
        cases = [
            ("Grab that bikini you haven't worn in 8 years.", 'Grab those capsules.'),
            ('I put on the patch.', 'I took the capsule, the Show.'),
            ('It used a patch.', 'It skips the stomach completely.'),
            ('Order six boxes for $294.', 'Order three bottles for $147.'),
            ('Order six boxes for $294.', 'Order six bottles for $294.'),
        ]
        items = [{'id':str(i),'original':source,'texto_atual':source}
                 for i,(source,_) in enumerate(cases)]
        replies = [{'id':str(i),'texto':revised,'pendente':False,'motivo':'Revisado.'}
                   for i,(_,revised) in enumerate(cases)]
        payload = {'candidates':[{'finishReason':'STOP','content':{
            'parts':[{'text':json.dumps({'itens':replies})}]}}]}
        response = SimpleNamespace(ok=True,status_code=200,json=lambda:payload)
        with patch.object(G.requests,'post',return_value=response):
            checked = G.request(items,'Slimbound',CONFIG,'TEST_ONLY')
        self.assertEqual([row['pendente'] for row in checked], [True,True,True,True,False])

    def test_context_block_catches_dependent_falas_without_merging_speakers(self):
        dialogue=[
            ('A','MIT researchers tested it on synthetic skin.'),
            ('B',"That's how we proved it."),
            ('B','These results showed how it works.'),
            ('B','Grab that bikini for the beach.'),
        ]
        words=[]
        for i,(speaker,text) in enumerate(dialogue):
            for j,word in enumerate(text.split()):
                words.append({'text':word,'start':i*3000+j*200,'end':i*3000+j*200+150,'speaker':speaker})
        rows=F.augment([],{'words':words},CONFIG,['RetraSlim'],'Slimbound')
        self.assertEqual([r['speaker'] for r in rows],['A','B','B'])
        self.assertTrue(all(r['forma_pendente'] for r in rows))
        self.assertTrue(all(r['forma_bloco']['aviso']==F.STUDY_REVIEW for r in rows))
        self.assertTrue(rows[0]['forma_bloco']['imagem'])
        self.assertFalse(rows[1]['forma_bloco']['imagem'])
        self.assertIn(dialogue[2][1],rows[1]['forma_bloco']['texto'])
        self.assertNotIn('bikini',rows[0]['forma_bloco']['texto'])

    def test_long_scene_requires_more_than_a_minute_of_image(self):
        from plataforma.deteccao_visual import long_scene
        item={'inicio_ms':1000,'fim_ms':61000,'local':'imagem','status':'sugerido'}
        self.assertFalse(long_scene(item))
        self.assertTrue(long_scene(dict(item,fim_ms=61001)))
        self.assertFalse(long_scene(dict(item,fim_ms=61001,local='legenda')))
        self.assertFalse(long_scene(dict(item,fim_ms=61001,status='descartado')))

    def test_mixed_deposition_is_detected_from_utterance_boundaries(self):
        words = [{'text':'I', 'start':0, 'end':300, 'speaker':'A'},
                 {'text':'agree', 'start':300, 'end':800, 'speaker':'A'}]
        utterances = [{'start':0,'end':300,'speaker':'A'}, {'start':300,'end':800,'speaker':'B'}]
        speaker, pending, _ = E.speaker_info({'start':0,'end':800,'speaker':'A'},
                                             {'words':words,'utterances':utterances})
        self.assertTrue(pending)
        self.assertEqual(speaker, E.UNKNOWN)

    def test_existing_approved_text_with_old_mechanism_cannot_generate_voice(self):
        text = 'The capsules skip the stomach.'
        with self.assertRaisesRegex(ValueError, 'mecanismo incompatível'):
            T.approved({'forma':CONFIG,'itens':[{'aprovado':True,'forma_detectada':True,
                       'forma_confirmada':True,'original':text,'novo':text,'speaker':'A'}]})
