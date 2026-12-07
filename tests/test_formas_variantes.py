"""Variações de fala, pontuação e contexto que não existiam na matriz original."""

import random
import unicodedata
import unittest
from itertools import permutations

from formas_matrix_cases import IMPLICIT_USE, LANGS, NOUNS
from plataforma import formas as F
from test_formas_continuacao import words


SCENE = {
    'spray': ('The paint spray is on the shelf.', 'O spray de cabelo está na mesa.', 'El spray para el pelo está aquí.'),
    'patch': ('The software patch is ready.', 'Os adesivos decorativos chegaram.', 'Instalamos parches de seguridad.'),
    'dropper': ('Raindrops and drops of rain hit the window.', 'As gotas de chuva cobriram o vidro.', 'Las gotas de lluvia mojaron la ventana.'),
    'capsule': ('The time capsule is buried.', 'Separei as cápsulas de café.', 'Abrimos la cápsula del tiempo.'),
    'powder': ('Find the baking powder.', 'O sabão em pó está na área de serviço.', 'El polvo de maquillaje está en el baño.'),
    'gummy': ('The child gave a gummy smile.', 'Tenho goma de mascar.', 'Ella compró gomitas para el pelo.'),
    'liquid': ('Wash with liquid soap.', 'O detergente líquido acabou.', 'El jabón líquido está junto al lavabo.'),
}
SPLIT = {
    'spray': (('Press the.', 'Nozzle.'), ('Pressione a.', 'Válvula.'), ('Presiona la.', 'Boquilla.')),
    'patch': (('Peel off the protective.', 'Backing.'), ('Retire a película.', 'Protetora.'), ('Quita la protección.', 'Adhesiva.')),
    'dropper': (('Squeeze the rubber.', 'Bulb.'), ('Aperte a.', 'Pipeta.'), ('Aprieta la pera.', 'De goma.')),
    'capsule': (('Swallow it.', 'Whole.'), ('Engula sem.', 'Mastigar.'), ('Trágala sin.', 'Masticar.')),
    'powder': (('Dissolve it in.', 'Water.'), ('Dissolva em.', 'Água.'), ('Disuélvelo en.', 'Agua.')),
    'gummy': (('Chew it.', 'Thoroughly.'), ('Mastigue.', 'Bem.'), ('Mastícala.', 'Despacio.')),
    'liquid': (('Pour it into the.', 'Dosing cup.'), ('Meça a dose com o.', 'Copo dosador.'), ('Mide la dosis con el.', 'Vaso dosificador.')),
}
BRAND = ('Take {name} on an empty stomach.', 'Use {name} em jejum.', 'Toma {name} en ayunas.')
CTA = ('We offer {name} at no extra cost.', 'O preço de {name} é o mesmo.', 'El envío de {name} sigue gratis.')
SCENE_TIMING = ('I check my inbox every day.', 'Eu passeio todos os dias.', 'Camino cada día.')
TARGET_REFERENCE = ('There is no extra charge for {}.', 'Não há custo adicional para {}.', 'No hay costo extra para {}.')
TARGET_DENIED = ('There are no {}.', 'Não use {}.', 'Nunca uses {}.')
DOSE_NOTATION = ('Keep this for 3×/day.', 'Aplique 3x/dia.', 'Úsalo 3 x al día.')
CLEAN = ('Use the confirmed product.', 'Use o produto confirmado.', 'Usa el producto confirmado.')
NEW_METHOD = ('Chew it thoroughly.', 'Mastigue bem.', 'Mastícala despacio.')
SPOKEN = {
    'spray': ('Prime the actuator', 'Pressione a válvula', 'Presione la boquilla'),
    'patch': ('Peel away its plastic liner', 'Pressione o lado adesivo', 'Quita la protección adhesiva'),
    'dropper': ('Fill the pipette', 'Aperte a pipeta', 'Apretar la pipeta'),
    'capsule': ('Swallow it with a full glass of water', 'Engula inteira', 'Trágala entera'),
    'powder': ('Stir it until it dissolves', 'Mexa até dissolver', 'Remueve hasta que se disuelva'),
    'gummy': ('Chew them like candy', 'Mastigue bem', 'Mastícalas bien'),
    'liquid': ('Fill the measuring cap', 'Encha o copo dosador', 'Llena el vaso dosificador'),
}
DIRECTIONS = tuple(permutations(F.FORMS, 2))
STRESS_VARIANTS = 40


def transcript(parts, *, lang=None):
    return {'words': words(parts), 'language_code': lang}


def varied(text):
    return (text, text.upper(), text.rstrip('.'), '   '.join(text.split()), unicodedata.normalize('NFD', text))


class VariationsAcrossForms(unittest.TestCase):
    def test_seeded_transcript_stress(self):
        rng = random.Random(31623)
        speakers = ('A','B','C')
        for origin, destination in DIRECTIONS:
            for i, lang in enumerate(LANGS):
                config = F.normalize({'ativo':True,'origem':origin,'destino':destination,'uso_novo':CLEAN[i]})
                for iteration in range(STRESS_VARIANTS):
                    with self.subTest(origin=origin,destination=destination,lang=lang,iteration=iteration):
                        phrase = ''.join(c.upper() if rng.randrange(3)==0 else c for c in SPOKEN[origin][i])
                        cue = unicodedata.normalize(rng.choice(('NFD','NFC')),phrase)+rng.choice(('.', '!', '…'))
                        speaker, other = rng.sample(speakers,2)
                        scene = SCENE[origin][i]
                        raw = transcript([(scene,other),(cue,speaker),(scene,other)],lang=lang)
                        tokens = raw['words']
                        offset = iteration*2117
                        for token in tokens:
                            token['start']+=offset
                            token['end']+=offset
                        start = len(scene.split())
                        stop = start+len(cue.split())-1
                        rows = F.augment([],raw,config,[],'')
                        actual = [(r['start'],r['end'],r['speaker'],r['novo'],r['forma_pendente']) for r in rows]
                        self.assertEqual(actual,[(tokens[start]['start'],tokens[stop]['end'],speaker,CLEAN[i],False)])

    def test_pronounced_instructions_and_transcription_formats(self):
        for origin, destination in DIRECTIONS:
            for i, lang in enumerate(LANGS):
                config = F.normalize({'ativo': True, 'origem': origin, 'destino': destination, 'uso_novo': CLEAN[i]})
                for number, example in enumerate(varied(IMPLICIT_USE[origin][i])):
                    with self.subTest(origin=origin, destination=destination, lang=lang, number=number):
                        self.assertTrue(F.match(example, config))
                        self.assertEqual(F.adapt(example, config)[0], CLEAN[i])
                        self.assertIn('original', F.rewrite_issue(CLEAN[i], CLEAN[i]+' '+example, config))

    def test_independent_scenes_are_preserved_with_and_without_brand(self):
        for origin, destination in DIRECTIONS:
            for i, lang in enumerate(LANGS):
                config = F.normalize({'ativo': True, 'origem': origin, 'destino': destination})
                alias = NOUNS[origin][lang][0]
                scene = SCENE[origin][i]
                for sample in (scene, scene.upper(), 'Oldbrand Demo. '+scene):
                    with self.subTest(origin=origin, destination=destination, lang=lang, sample=sample):
                        data = transcript([(sample,'A')],lang=lang)
                        self.assertEqual(F.augment([],data,config,['Oldbrand Demo'],'Newbrand Demo'),[])
                        self.assertEqual(F.adapt(sample,config),(sample,[]))
                        self.assertEqual(F.rewrite_issue(alias,sample,config),'')
                with self.subTest(origin=origin, destination=destination, lang=lang, mixed=True):
                    old = NOUNS[origin][lang][0]
                    new = NOUNS[destination][lang][0]
                    text = {'en':'Our product contains {}.', 'pt':'Nosso produto contém {}.', 'es':'Nuestro producto contiene {}.'}[lang]
                    self.assertEqual(F.adapt(scene+' '+text.format(old),config)[0],scene+' '+text.format(new))

    def test_split_transcript_keeps_full_interval_and_never_joins_speakers(self):
        for origin, destination in DIRECTIONS:
            for i, lang in enumerate(LANGS):
                config = F.normalize({'ativo': True, 'origem': origin, 'destino': destination, 'uso_novo': CLEAN[i]})
                first, second = SPLIT[origin][i]
                for speaker, gap in (('A', 0), ('B', 0), ('A', 4000)):
                    with self.subTest(origin=origin, destination=destination, lang=lang, speaker=speaker, gap=gap):
                        raw = transcript([(first,'A'),(second,speaker)],lang=lang)
                        for token in raw['words'][len(first.split()):]:
                            token['start']+=gap
                            token['end']+=gap
                        rows = F.augment([],raw,config,[],'')
                        if speaker=='A' and gap==0:
                            self.assertEqual(len(rows),1)
                            row = rows[0]
                            self.assertEqual((row['text'],row['speaker']),(first+' '+second,'A'))
                            self.assertEqual((row['start'],row['end']),(raw['words'][0]['start'],raw['words'][-1]['end']))
                            self.assertTrue(row['forma_pendente'])
                            self.assertIn('original',F.rewrite_issue('',row['text'],config))
                        else:
                            self.assertFalse(any(row.get('forma_bloco',{}).get('aviso')==F.SPLIT_REVIEW for row in rows))

    def test_brand_only_dose_is_adapted_and_nearby_general_schedule_does_not_leak(self):
        for origin, destination in DIRECTIONS:
            for i, lang in enumerate(LANGS):
                config = F.normalize({'ativo': True, 'origem': origin, 'destino': destination, 'uso_novo': CLEAN[i]})
                brand = BRAND[i].format(name='Old-Brand')
                scene = SCENE_TIMING[i]
                for original in (brand,brand.replace('Old-Brand','Old Brand')):
                    with self.subTest(origin=origin, destination=destination, lang=lang, original=original):
                        raw = transcript([(CTA[i].format(name='Old-Brand'),'A'),(original,'A'),(scene,'A')],lang=lang)
                        rows = F.augment([],raw,config,['Old-Brand'],'Newbrand')
                        self.assertEqual([row['text'] for row in rows],[original])
                        self.assertEqual(rows[0]['novo'],CLEAN[i])
                        self.assertFalse(rows[0]['forma_pendente'])

    def test_negation_guard_distinguishes_a_denial_from_offer_copy(self):
        for origin, destination in DIRECTIONS:
            for i, lang in enumerate(LANGS):
                config = F.normalize({'ativo': True, 'origem': origin, 'destino': destination, 'uso_novo': CLEAN[i]})
                target = NOUNS[destination][lang][1]
                negative = TARGET_DENIED[i].format(target)
                commercial = TARGET_REFERENCE[i].format(target)
                prefix = ('Never ', 'Não ', 'No ')[i]
                with self.subTest(origin=origin, destination=destination, lang=lang):
                    self.assertTrue(F.contradiction(negative,config))
                    self.assertFalse(F.contradiction(commercial,config))
                    self.assertEqual(F.rewrite_issue(commercial,commercial,config),'')
                    self.assertIn('contradição',F.rewrite_issue('',prefix+CLEAN[i],config))
                    self.assertIn('frequência',F.rewrite_issue('',CLEAN[i]+' '+DOSE_NOTATION[i],config))
                    if origin!='gummy':
                        self.assertIn('procedimento',F.rewrite_issue('',CLEAN[i]+' '+NEW_METHOD[i],config))

    def test_full_interval_replaces_clipped_product_mention(self):
        for origin, destination in DIRECTIONS:
            for i, lang in enumerate(LANGS):
                config = F.normalize({'ativo': True, 'origem': origin, 'destino': destination, 'uso_novo': CLEAN[i]})
                head,tail = (('Take Oldbrand.','Before breakfast.'),('Use Oldbrand.','Em jejum.'),('Toma Oldbrand.','En ayunas.'))[i]
                raw = transcript([(head,'A'),(tail,'A')],lang=lang)
                mention = raw['words'][len(head.split())-1]
                row = {'start':mention['start'], 'end':mention['end'], 'text':mention['text'],
                       'novo':'Newbrand.', 'speaker':'A', 'origem':'produto', 'file':'recorte-antigo.wav'}
                with self.subTest(origin=origin, destination=destination, lang=lang):
                    revised, = F.augment([row],raw,config,['Oldbrand'],'Newbrand')
                    self.assertEqual(revised['text'],head+' '+tail)
                    self.assertEqual((revised['start'],revised['end']),(raw['words'][0]['start'],raw['words'][-1]['end']))
                    self.assertEqual(revised['forma_intervalo_anterior'],[row['start'], row['end'], row['text'], row['origem']])
                    self.assertNotIn('file',revised)
                    self.assertTrue(revised['forma_pendente'])

    def test_aliases_and_metadata_in_short_transcriptions(self):
        cases = [
            ('capsule','patch','SOFT-GELS.','en-US','PATCHES.'),
            ('dropper','capsule','CONTA – GOTAS.','pt-BR','CÁPSULA.'),
            ('spray','patch','SPRAY.','es-ES','PARCHE.'),
            ('liquid','patch','LÍQUIDO.','es','PARCHE.'),
            ('capsule','powder','CAPLETS.','en','POWDER.'),
        ]
        for origin, destination, original, language, expected in cases:
            with self.subTest(original=original, language=language):
                config = F.normalize({'ativo': True, 'origem': origin, 'destino': destination})
                raw = transcript([(original,'C')],lang=language)
                raw['utterances']=[{'speaker':'C','words':raw.pop('words')}]
                rows = F.augment([],raw,config,[],'')
                self.assertEqual(len(rows),1)
                self.assertEqual(rows[0]['novo'],expected)
                self.assertEqual(rows[0]['speaker'],'C')


if __name__ == '__main__':
    unittest.main()
