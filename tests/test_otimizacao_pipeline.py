"""Price-only upload must never invoke product detection or product-phrase slicing."""
import io,json,shutil,subprocess,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from xml.etree import ElementTree as ET
import app
import test_trocas_completas as base
from plataforma import ml_core as M,montagem as MT,otimizacao as OT,trocas as T,trocas_api as API

class OptimizationPipelineTests(unittest.TestCase):
 setUpClass=classmethod(base.FlowTests.setUpClass.__func__)
 tearDownClass=classmethod(base.FlowTests.tearDownClass.__func__)
 def test_only_price_identification_even_with_product_names_present(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);src=root/'upload.mp4';shutil.copy2(self.source,src)
   data={'words':[{'text':'GlycoWise','start':1000,'end':1500,'speaker':'A'},{'text':'$49.','start':2000,'end':2500,'speaker':'A'}],
         'utterances':[{'text':'GlycoWise $49.','start':1000,'end':2500,'speaker':'A'}],'audio_duration':8,'language_code':'en'}
   selection={'inicio_ms':0,'fim_ms':8000,'duracao_original_s':8,'segunda_metade':False}
   states=[]
   with patch.object(app.RECORTE,'prepare',side_effect=lambda video,*args,**kwargs:(video,selection)),patch.object(app.RECORTE,'restore_times',return_value=data),patch.object(app,'transcribe',return_value=data),patch.object(app,'set_state',side_effect=lambda jid,**kw:states.append(kw)),patch.object(app.STORAGE,'current',return_value=root),patch.object(app,'detect_product',side_effect=AssertionError('Product identification is forbidden')),patch.object(app,'write_phrases',side_effect=AssertionError('Product cutting is forbidden')):
    app.run_job('test',src,'GlycoWise.mp4','en','',0,10,prod={'product':'GlycoWise','novo':'GlycoWise','otimizacao':True},second_half=False)
   self.assertEqual(states[-1]['status'],'done',states[-1])
   out=root/states[-1]['folder'];self.assertTrue(OT.active(out))
   self.assertEqual(states[-1]['frases'],[])
   self.assertEqual(T.build(out,'GlycoWise')['itens'],[])
   app.write_prices(out,data,{'49':'29'},{},False)
   plan=T.build(out,'GlycoWise');self.assertEqual(len(plan['itens']),1)
   self.assertEqual(plan['itens'][0]['novo'],'GlycoWise $29.')
 def test_requested_136_target_matrix(self):
  for old,new,mapping in [
   ('2 bottles at $79 each, $158 total.','1 bottle at $59 each, $59 total.',{'79':'59','158':'59'}),
   ('3 bottles at $59 each, $177 total.','3 bottles at $39 each, $117 total.',{'59':'39','177':'117'}),
   ('6 bottles at $49 each, $294 total.','6 bottles at $29 each, $174 total.',{'49':'29','294':'174'})]:
   with self.subTest(old=old):self.assertEqual(app.swap_prices(old,mapping,{'2|frascos':'1'})[0],new)

 def test_unrelated_type_two_is_not_a_price_or_kit_change(self):
  with tempfile.TemporaryDirectory() as tmp:
   out=Path(tmp);OT.prepare(out,'GlycoWise')
   words=[]
   for index,text in enumerate(['Type','2','diabetes.','Buy','two','bottles.']):
    words.append({'text':text,'start':index*300,'end':index*300+250,'speaker':'A'})
   rows,_,_=app.write_prices(out,{'words':words},{},{'2|frascos':'1'},False)
   self.assertEqual(len(rows),1);self.assertEqual(rows[0]['novo'],'Buy one bottle.')

 def test_price_optimization_upload_forces_half_and_keeps_original_timeline(self):
  from plataforma import visuais as V
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);src=root/'upload.mp4';shutil.copy2(self.source,src)
   raw={'words':[{'text':'Buy','start':0,'end':120,'speaker':'A'},
                 {'text':'$49.','start':150,'end':450,'speaker':'A'}],
        'utterances':[{'text':'Buy $49.','start':0,'end':450,'speaker':'A'}],'language_code':'en'}
   states=[]
   with patch.object(app,'transcribe',return_value=raw) as transcribe, \
        patch.object(app,'set_state',side_effect=lambda jid,**kw:states.append(kw)), \
        patch.object(app.STORAGE,'current',return_value=root), \
        patch.object(app,'detect_product',side_effect=AssertionError('unexpected product scan')), \
        patch.object(app,'split_utt',side_effect=AssertionError('unexpected full speaker slicing')):
    app.run_job('test',src,'VSL pronta.mp4','en','',120,300,
                prod={'product':'GlycoWise','novo':'GlycoWise','otimizacao':True,'precos_segunda_metade':True})
   self.assertEqual(states[-1]['status'],'done',states[-1])
   self.assertTrue(transcribe.call_args.args[1].name.endswith('.transcricao.mp3'))
   out=root/states[-1]['folder']
   data=json.loads((out/'transcricao_bruta.json').read_text())
   self.assertEqual(OT.state(out)['inicio_precos_ms'],4000)
   self.assertEqual(data['words'][0]['start'],4000)
   self.assertEqual(data['recorte_transcricao']['duracao_enviada_s'],4)
   self.assertEqual(T.probe(T.source(out))['duration'],8)
   self.assertTrue(V.load(out)['sem_takes'])

 def test_price_detection_edit_and_reopening_respect_boundary_and_currency(self):
  from plataforma import ofertas
  with tempfile.TemporaryDirectory() as tmp:
   out=Path(tmp);shutil.copy2(self.source,out/'_fonte.mp4')
   OT.prepare(out,'GlycoWise',start=4000)
   def word(text,start,end):return {'text':text,'start':start,'end':end,'speaker':'A'}
   raw={'words':[word('$49.',1000,1200),word('$89.',3900,4050),word('$49.',4000,4250),
                 word('Three',4400,4600),word('bottles',4630,4850),word('R$49.',4900,5100),
                 word('Two',5500,5650),word('kits.',5700,5850)]}
   (out/'transcricao_bruta.json').write_text(json.dumps(raw))
   detected=app.detect_prices(raw,OT.price_start(out))
   self.assertEqual({p['chave']:p['vezes'] for p in detected['valores']},{'$49':1,'R$49':1})
   self.assertEqual(detected['quantidades'],[])
   with self.assertRaisesRegex(ValueError,'apenas os preços'):
    app.write_prices(out,raw,{}, {'3|frascos':'1'},False)
   with self.assertRaisesRegex(ValueError,'quantidades dos kits'):
    ofertas.preview(out,{},app.RX_PRICE,app._price_key)
   rows,_,_=app.write_prices(out,raw,{'$49':'$39','R$49':'R$ 59,90'},{},False)
   self.assertEqual([(row['start'],row['novo']) for row in rows],[(4000,'$39.'),(4400,'Three bottles R$59,90.')])
   stored=out/'precos_TROCA.json';data=json.loads(stored.read_text())
   self.assertEqual(data['inicio_precos_ms'],4000)
   self.assertEqual(data['mapa_precos'],{'$49':'$39','R$49':'R$ 59,90'})
   data['frases'].insert(0,{'start':1000,'end':1200,'text':'$49.','novo':'$39.','speaker':'A'})
   stored.write_text(json.dumps(data))
   plan=T.build(out,'GlycoWise')
   self.assertEqual(plan['inicio_precos_ms'],4000)
   self.assertEqual([row['inicio_ms'] for row in plan['itens']],[4000,4400])
   self.assertEqual(plan['modo_duracao'],'expandir')
   self.assertEqual(T.load(out)['inicio_precos_ms'],4000)

 def test_long_import_expands_new_and_recovers_existing_price_projects(self):
  with tempfile.TemporaryDirectory() as tmp:
   source=Path(tmp)/'external.wav'
   subprocess.run([M.FFMPEG,'-y','-v','error','-f','lavfi','-i','sine=frequency=440:duration=3.4',str(source)],check=True)
   recording=source.read_bytes()
   for existing in (False,True):
    with self.subTest(existing=existing):
     out=Path(tmp)/f'work-{existing}';out.mkdir();shutil.copy2(self.source,out/'_fonte.mp4')
     OT.prepare(out,'GlycoWise',start=4000)
     (out/'resumo.json').write_text('{}')
     T.write(out/'transcricao_bruta.json',{'words':[{'text':'$49.','start':4000,'end':6370,'speaker':'A'}]})
     T.write(out/'precos_TROCA.json',{'frases':[{'start':4000,'end':6370,'text':'$49.','novo':'$39.','speaker':'A'}]})
     plan=T.build(out,'GlycoWise')
     if existing:
      plan['modo_duracao']='fixo';T.write(T.plan_path(out),plan)
      plan=T.build(out,'GlycoWise')
      self.assertEqual(plan['modo_duracao'],'fixo')
     row,=plan['itens']
     T.save(out,[{'id':row['id'],'aprovado':True}])
     request=SimpleNamespace(rfile=io.BytesIO(recording),headers={
      'Content-Length':str(len(recording)),'X-Folder':out.name,'X-Row':row['id'],'X-Filename':source.name})
     request.send=lambda status,result:setattr(request,'result',(status,result))
     def run_upload(kind,title,fn,queue,**params):
      result=fn(M.Job(kind,title,params),**params)
      return SimpleNamespace(to_dict=lambda:result)
     with patch.object(M,'submit',side_effect=run_upload):
      self.assertTrue(API.handle(request,'/fatiador/trocas/audio-upload',out.parent))
     self.assertEqual(request.result[0],200,request.result)
     audio=T.load(out)['itens'][0]['audio']
     raw=out/audio['raw']
     if existing:
      self.assertEqual(audio['status'],'regenerar_longo')
      self.assertIsNone(audio['fit'])
      T.duration_job(M.Job('duracao','Preparo local',None),out,'expandir')
      audio=T.load(out)['itens'][0]['audio']
     self.assertEqual(audio['provider'],'arquivo_importado')
     self.assertEqual(audio['status'],'espaco_ampliado')
     self.assertEqual(raw.read_bytes(),recording)
     self.assertAlmostEqual(T.probe(out/audio['fit'])['duration'],3.4,delta=.001)
     T.approve_audio(out,row['id'],audio['texto_hash'])
     with patch.object(MT,'margin_ms',return_value=0):
      delivery=T.export_xml(out)
     seq=ET.parse(out/delivery['xml']).find('.//sequence')
     clip,=seq.findall('media/audio/track')[2].findall('clipitem')
     self.assertEqual((clip.findtext('start'),clip.findtext('end')),('100','185'))
     self.assertEqual(int(seq.findtext('duration')),226)
