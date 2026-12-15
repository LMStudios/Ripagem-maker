import unittest
from itertools import permutations
from formas_matrix_cases import cases,NOUNS,LANGS,IMPLICIT_USE
from plataforma import formas as F

DIRECTIONS = tuple(permutations(F.FORMS, 2))

class AllFormsMatrixTests(unittest.TestCase):
 def test_every_direction_and_language_has_editorial_cases(self):
  rows=cases();self.assertEqual(set(NOUNS),set(F.FORMS))
  self.assertEqual({(r['source'],r['target'],r['lang']) for r in rows},
                   {(source,target,lang) for source,target in DIRECTIONS for lang in LANGS})
  for row in rows:
   with self.subTest(source=row['source'],target=row['target'],lang=row['lang'],kind=row['kind'],text=row['text']):
    text,notes=F.adapt(row['text'],F.normalize(row['config']));self.assertEqual(text,row['expected']);self.assertEqual(F.pending(notes),row['pending'])

class ContextualPronounTests(unittest.TestCase):
 def test_all_directions_with_adjacent_usage_without_product_name(self):
  references={'en':'Our formula contains {form}.','pt':'Nossas fórmulas contêm {form}.','es':'Nuestras fórmulas contienen {form}.'}
  commands={
   'spray':('Aim the nozzle.','Pressione a válvula.','Presiona la boquilla.'),
   'patch':('Apply it to your skin.','Aplique na pele.','Aplícalo en la piel.'),
   'dropper':('Shake it well.','Agite antes de usar.','Agítalo antes de usar.'),
   'capsule':('Swallow it with water.','Engula com água.','Trágala con agua.'),
   'powder':('Mix it with water.','Misture com água.','Disuélvelo en agua.'),
   'gummy':('Chew it slowly.','Mastigue lentamente.','Mastícala lentamente.'),
   'liquid':('Drink it slowly.','Beba aos poucos.','Bébelo lentamente.')}
  for source,target in DIRECTIONS:
   for i,lang in enumerate(('en','pt','es')):
    with self.subTest(source=source,target=target,lang=lang):
     reference=references[lang].format(form=NOUNS[source][lang][0]);command=commands[source][i];words=[]
     for offset,text in ((1000,reference),(3000,command)):
      words.extend({'text':word,'start':offset+n*100,'end':offset+n*100+90,'speaker':'A'} for n,word in enumerate(text.split()))
     config=F.normalize({'ativo':True,'origem':source,'destino':target,'uso_novo':'Confirmed target instructions.'});result=F.augment([],{'words':words},config,[],'Newbrand');row=next((r for r in result if r['start']==3000),None)
     self.assertIsNotNone(row);self.assertEqual(row['novo'],'Confirmed target instructions.');self.assertFalse(row['forma_pendente']);self.assertEqual(row['speaker'],'A');self.assertEqual(row['end'],words[-1]['end'])

 def test_full_transcript_finds_implicit_use_and_marks_dependent_study(self):
  from test_formas_continuacao import words
  studies=('The study assessed {form}.','O estudo avaliou {form}.','El estudio analizó {form}.')
  conclusions=('This proved the point.','Isso comprovou o argumento.','Eso demostró el argumento.')
  unrelated=('Apply for the position.','Aplique o cupom.','Usa el enlace oficial.')
  for source,target in DIRECTIONS:
   for i,lang in enumerate(LANGS):
    with self.subTest(source=source,target=target,lang=lang):
     study=studies[i].format(form=NOUNS[source][lang][0]);implicit=IMPLICIT_USE[source][i]
     blocks=[(study,'A'),(conclusions[i],'B'),(unrelated[i],'C'),(implicit,'D')]
     config=F.normalize({'ativo':True,'origem':source,'destino':target})
     result=F.augment([],{'words':words(blocks)},config,[],'Newbrand')
     self.assertEqual([(r['text'],r['speaker']) for r in result], [blocks[j] for j in (0,1,3)])
     self.assertTrue(all(r['forma_pendente'] for r in result))
     self.assertTrue(all(r['forma_bloco']['aviso']==F.STUDY_REVIEW for r in result[:2]))

import json
import test_trocas_completas as B
from plataforma import trocas as T,gemini_formas as G
from unittest.mock import patch
from types import SimpleNamespace
class SavedPlansMatrixTests(unittest.TestCase):
 setUpClass=classmethod(B.FlowTests.setUpClass.__func__)
 tearDownClass=classmethod(B.FlowTests.tearDownClass.__func__)
 setUp=B.FlowTests.setUp
 tearDown=B.FlowTests.tearDown
 def test_all_directions_saved_plan_preserves_speaker_and_timestamps(self):
  labels=('The Oldbrand formula contains {}.','A fórmula de Oldbrand contém {}.','La fórmula de Oldbrand contiene {}.')
  for source,target in DIRECTIONS:
   for i,lang in enumerate(LANGS):
    with self.subTest(source=source,target=target,lang=lang):
     original=labels[i].format(NOUNS[source][lang][0]);new=original.replace('Oldbrand','Newbrand')
     meta={'produto':'Oldbrand','produto_novo':'Newbrand','frases':[{'n':1,'start':1000,'end':3000,'text':original,'novo':new,'speaker':'A'}]}
     (self.out/'frases_TEST.json').write_text(json.dumps(meta))
     raw={'words':[{'text':w,'start':1000+j*100,'end':1090+j*100,'speaker':'A'} for j,w in enumerate(original.split())]}
     (self.out/'transcricao_bruta.json').write_text(json.dumps(raw))
     result=T.build(self.out,'Oldbrand',form_config={'ativo':True,'origem':source,'destino':target})
     self.assertEqual(len(result['itens']),1);row=result['itens'][0]
     self.assertEqual(row['novo'],labels[i].format(NOUNS[target][lang][0]).replace('Oldbrand','Newbrand'))
     self.assertEqual((row['inicio_ms'],row['fim_ms'],row['speaker']),(1000,3000,'A'))
     self.assertFalse(row['aprovado']);self.assertFalse(row['forma_pendente']);self.assertNotIn('audio',row)

 def test_expanded_form_preserves_old_audio_in_history_after_reopening(self):
  from test_formas_continuacao import words
  raw=words([('Take Oldbrand.','A'),('Before breakfast.','A')]);mention=raw[1]
  phrase={'start':mention['start'],'end':mention['end'],'text':'Oldbrand.','novo':'Newbrand.','speaker':'A'}
  (self.out/'frases_TEST.json').write_text(json.dumps({'produto':'Oldbrand','produto_novo':'Newbrand','frases':[phrase]}))
  (self.out/'transcricao_bruta.json').write_text(json.dumps({'words':raw}))
  previous=T.build(self.out,'Oldbrand');old,=previous['itens']
  old['audio']={'aprovado':True,'fit':'trocas/encaixados/gravacao-anterior.wav'}
  T.write(T.plan_path(self.out),previous)
  config={'ativo':True,'origem':'capsule','destino':'gummy'}
  for form_config in (config,None):
   current,=T.build(self.out,'Oldbrand',form_config=form_config)['itens']
   self.assertEqual(current['original'],'Take Oldbrand. Before breakfast.')
   self.assertNotEqual(current['id'],old['id']);self.assertEqual(current['historico_audio'],[old['audio']])
   self.assertNotIn('audio',current);self.assertTrue(current['forma_pendente'])

class GeminiValidationMatrixTests(unittest.TestCase):
 def test_every_direction_rejects_old_form_and_accepts_clean_suggestion(self):
  labels=('The formula contains {}.','A fórmula contém {}.','La fórmula contiene {}.')
  quantities=('Use once per day.','Use duas vezes ao dia.','Usa dos veces al día.')
  for source,target in DIRECTIONS:
   for i,lang in enumerate(LANGS):
    with self.subTest(source=source,target=target,lang=lang):
     target_label=labels[i].format(NOUNS[target][lang][0]);original=IMPLICIT_USE[source][i]
     suggestions=[labels[i].format(NOUNS[source][lang][0]),original,target_label+' '+quantities[i],target_label]
     data={'itens':[{'id':str(n),'texto':value,'pendente':False,'motivo':'Frase adaptada para teste.'} for n,value in enumerate(suggestions)]}
     response=SimpleNamespace(ok=True,status_code=200,json=lambda:{'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':json.dumps(data)}]}}]})
     config=F.normalize({'ativo':True,'origem':source,'destino':target,'uso_novo':target_label})
     with patch.object(G.requests,'post',return_value=response):
      result=G.request([{'id':str(n),'original':original} for n in range(len(suggestions))],'Newbrand',config,'TEST_ONLY')
     self.assertEqual([r['texto'] for r in result],['','','',target_label])
     self.assertEqual([r['pendente'] for r in result],[True,True,True,False])
     for text in suggestions:
      plan={'forma':config,'itens':[{'aprovado':True,'forma_confirmada':True,'forma_detectada':True,'original':original,'novo':text,'speaker':'A'}]}
      if text==target_label:
       self.assertEqual(T.approved(plan),plan['itens'])
      else:
       with self.assertRaises(ValueError):T.approved(plan)
