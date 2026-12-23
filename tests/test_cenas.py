"""Cena parecida com o produto novo. O Google é falso: nada sai deste computador e nada é cobrado."""
import base64
import json
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import requests

from plataforma import cenas as CE, credenciais as C, deteccao_visual as D, google_midia as G, ml_core as M, montagem as MT, trocas as T, visuais as VIS

DESC = {'tem_pessoa': True, 'menor_de_idade': False, 'resumo_pt': 'Mulher segura o pote perto do rosto.',
        'pessoa': 'woman around 50, short grey hair, green sweater', 'acao': 'right hand holds the Oldbrand bottle next to the cheek',
        'movimento': 'she tilts the product towards the camera', 'enquadramento': 'close-up at eye level', 'cenario': 'bright kitchen',
        'luz': 'soft window light from the left', 'estilo': 'phone selfie'}


def ffmpeg(*args):
    subprocess.run([M.FFMPEG, '-y', '-v', 'error', *map(str, args)], check=True)


class Reply:
    def __init__(self, data, code=200, content=b''):
        self.data, self.status_code, self.content, self.ok = data, code, content, code < 400

    def json(self): return self.data
    def __enter__(self): return self
    def __exit__(self, *a): return False


class FakeGoogle:
    """Mesmo formato REST da Interactions API (steps → model_output → content)."""

    def __init__(self, picture, movie):
        self.picture, self.movie = picture, movie
        self.posts, self.gets, self.deleted = [], [], []
        self.desc = dict(DESC)
        self.background, self.polls, self.fail_post, self.failed = True, 1, None, None
        self.on_poll = None

    def output(self, kind, content, **extra):
        return {'id': 'v1_abc', 'status': 'completed', 'steps': [{'type': 'thought'}, {'type': 'model_output', 'content': [{'type': kind, **content}]}], **extra}

    def post(self, url, headers=None, json=None, timeout=None):
        self.posts.append({'url': url, 'headers': headers, 'json': json})
        if self.fail_post:
            raise self.fail_post
        model = json['model']
        if model == G.READ_MODEL:
            import json as J
            return Reply(self.output('text', {'text': J.dumps(self.desc)}))
        if model == G.IMAGE_MODEL:
            return Reply(self.output('image', {'mime_type': 'image/jpeg', 'data': base64.b64encode(self.picture).decode()}))
        if json.get('background') and not self.background:
            return Reply({'error': {'message': 'background is not supported for this model'}}, 400)
        if json.get('background'):
            return Reply({'id': 'v1_abc', 'status': 'in_progress'})
        return Reply(self.video())

    def video(self): return self.output('video', {'mime_type': 'video/mp4', 'data': base64.b64encode(self.movie).decode()})

    def get(self, url, headers=None, timeout=None, params=None):
        self.gets.append(url)
        if self.on_poll:
            self.on_poll()
        if len(self.gets) < self.polls:
            return Reply({'id': 'v1_abc', 'status': 'in_progress'})
        return Reply(self.failed or self.video())

    def delete(self, url, headers=None, timeout=None):
        self.deleted.append(url)
        return Reply({})


class CenaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        root = Path(cls.temp.name)
        cls.source = root / 'source.mp4'
        ffmpeg('-f', 'lavfi', '-i', 'color=blue:s=160x90:r=25:d=12', '-f', 'lavfi', '-i', 'sine=frequency=220:duration=12',
               '-c:v', 'libx264', '-c:a', 'aac', '-shortest', cls.source)
        cls.voice = {}
        for seconds in (2, 3):
            cls.voice[seconds] = root / f'voz{seconds}.wav'
            ffmpeg('-f', 'lavfi', '-i', f'anoisesrc=d={seconds}:c=white:seed={seconds}:a=0.3', cls.voice[seconds])
        ffmpeg('-f', 'lavfi', '-i', 'color=red:s=320x180', '-frames:v', '1', root / 'img.jpg')
        ffmpeg('-f', 'lavfi', '-i', 'color=red:s=320x180:r=24:d=4', '-f', 'lavfi', '-i', 'sine=duration=4', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', root / 'v.mp4')
        cls.picture, cls.movie = (root / 'img.jpg').read_bytes(), (root / 'v.mp4').read_bytes()
        cls.library = root / 'takes'
        cls.library.mkdir()
        ffmpeg('-f', 'lavfi', '-i', 'color=green:s=200x300', '-frames:v', '1', cls.library / 'PRODUTO pote.png')
        ffmpeg('-f', 'lavfi', '-i', 'color=green:s=160x90:r=25:d=2', '-pix_fmt', 'yuv420p', cls.library / 'PRODUTO mesa - H.mp4')

    @classmethod
    def tearDownClass(cls): cls.temp.cleanup()

    def setUp(self):
        for target in (patch.object(MT, 'margin_ms', return_value=0), patch('plataforma.armazenamento.visual_margin_ms', return_value=0)):
            target.start()
            self.addCleanup(target.stop)
        self.case = tempfile.TemporaryDirectory()
        self.addCleanup(self.case.cleanup)
        self.out = Path(self.case.name) / 'VSL'
        self.out.mkdir()
        shutil.copy(self.source, self.out / '_fonte.mp4')
        phrases = [{'n': 1, 'start': 1000, 'end': 3000, 'text': 'Oldbrand works.', 'novo': 'Newbrand works.', 'speaker': 'A'},
                   {'n': 2, 'start': 9000, 'end': 11000, 'text': 'Try it today.', 'novo': 'Try Newbrand today.', 'speaker': 'A'}]
        (self.out / 'frases_TEST.json').write_text(json.dumps({'produto': 'Oldbrand', 'produto_novo': 'Newbrand', 'frases': phrases}))
        (self.out / 'transcricao_bruta.json').write_text(json.dumps({
            'words': [{'text': 'Oldbrand', 'start': 1000, 'end': 1200, 'speaker': 'A'}, {'text': 'Try', 'start': 9000, 'end': 9200, 'speaker': 'A'}],
            'utterances': [{'speaker': 'A', 'start': 0, 'end': 12000}]}))
        plan = T.build(self.out, 'Oldbrand')
        plan['modo_duracao'] = 'fixo'
        T.write(T.plan_path(self.out), plan)
        self.rows = [r['id'] for r in T.load(self.out)['itens']]
        VIS.scan(self.job(), self.out, self.library)
        D.add_manual(self.out, {'inicio_ms': 4000, 'fim_ms': 6000})
        self.cena = D.view(self.out)['intervalos'][0]['id']
        self.google = FakeGoogle(self.picture, self.movie)
        self.secret = 'chave_paga_de_teste'
        for target in (patch.object(G.requests, 'post', side_effect=self.google.post), patch.object(G.requests, 'get', side_effect=self.google.get),
                       patch.object(G.requests, 'delete', side_effect=self.google.delete), patch.object(G, 'POLL_S', 0),
                       patch.object(C.store, 'get', side_effect=lambda p: self.secret if p == G.PROVIDER else None)):
            target.start()
            self.addCleanup(target.stop)
        self.jobs = []
        submit = patch.object(M, 'submit', side_effect=self.fake_submit)
        submit.start()
        self.addCleanup(submit.stop)

    # ---------- ajudantes ----------
    def job(self): return M.Job('teste', 'Teste', None)

    def fake_submit(self, kind, title, fn, qname, dedupe_key=None, **params):
        self.assertIn(qname, M.QUEUES)
        self.assertNotIn(self.secret, json.dumps(params) + title + str(dedupe_key))
        job = M.Job(kind, title, fn, **params)
        self.jobs.append(job)
        return job

    def run_job(self, job): return job.fn(job, **job.params)

    def read(self): return self.run_job(CE.submit_read(self.out, self.cena, {'autoriza_envio': True}))

    def product(self): return CE.state(self.out, self.cena)['produtos'][0]['id']

    def image(self, **changes):
        self.read()
        CE.save(self.out, self.cena, {'produto': self.product(), **changes})
        state = self.run_job(CE.submit_image(self.out, self.cena, {'autoriza_centavos': G.IMAGE_CENTS}))
        return CE.approve_image(self.out, self.cena, state['imagens'][-1]['id'])

    def video(self, seconds=4):
        self.image()
        return self.run_job(CE.submit_video(self.out, self.cena, {'segundos': seconds, 'autoriza_centavos': G.video_cents(seconds)}))

    def approve(self):
        state = self.video()
        return CE.approve(self.out, self.cena, state['video']['assinatura'])

    def add_audio(self, seconds=2):
        T.save(self.out, [{'id': rid, 'aprovado': True} for rid in self.rows])
        for row in T.load(self.out)['itens']:
            raw = self.out / 'trocas/raw' / (row['id'] + '.wav')
            raw.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(self.voice[seconds], raw)
            audio = T.fit(self.job(), self.out, row, raw)
            T.record_audio(self.out, row['id'], audio)
            T.approve_audio(self.out, row['id'], audio['texto_hash'])

    def pixel(self, file, at):
        return tuple(subprocess.check_output([M.FFMPEG, '-v', 'error', '-ss', str(at), '-i', str(file), '-frames:v', '1', '-vf', 'scale=1:1',
                                              '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])[:3])

    def scene_clips(self):
        result = T.export_xml(self.out)
        root = ET.parse(self.out / result['xml']).getroot()
        clips = [c for c in root.findall('.//sequence/media/video/track/clipitem') if c.get('id').startswith('cena-')]
        return result, root, [tuple(int(c.findtext(k)) for k in ('start', 'end', 'in', 'out')) for c in clips]

    # ---------- leitura ----------
    def test_reading_needs_permission_and_hides_old_name(self):
        with self.assertRaisesRegex(ValueError, 'Autorize o envio'):
            CE.submit_read(self.out, self.cena, {})
        self.assertEqual(self.google.posts, [])
        state = self.read()
        sent = self.google.posts[0]
        self.assertEqual((sent['url'], sent['headers']['x-goog-api-key'], sent['json']['store']), (G.BASE + 'interactions', self.secret, False))
        self.assertEqual([p['type'] for p in sent['json']['input']], ['image', 'image', 'image', 'text'])
        self.assertEqual(state['resumo'], DESC['resumo_pt'])
        self.assertNotIn('oldbrand', (state['prompt_imagem'] + state['prompt_video']).lower())
        self.assertIn('fictional adult', state['prompt_imagem'])
        self.assertIn('no scene cuts', state['prompt_video'])
        self.assertEqual(state['gasto']['centavos'], 0)

    def test_missing_key_stops_before_any_request(self):
        self.secret = None
        with self.assertRaisesRegex(ValueError, 'Cole a chave do Google'):
            CE.submit_read(self.out, self.cena, {'autoriza_envio': True})
        self.assertFalse(CE.state(self.out, self.cena)['chave'])
        self.assertEqual((self.google.posts, self.jobs), ([], []))

    def test_frames_stay_inside_the_sighting(self):
        frames = CE.frames(self.out, self.cena)['quadros']
        self.assertEqual([f['ms'] for f in frames], [4200, 4600, 5000, 5400, 5800])
        self.assertTrue(all((self.out / f['url'].split('/', 3)[3]).is_file() for f in frames))
        with self.assertRaisesRegex(ValueError, 'dentro desta aparição'):
            CE.submit_read(self.out, self.cena, {'autoriza_envio': True, 'quadro_ms': 9000})

    # ---------- imagem ----------
    def test_image_only_with_the_exact_price(self):
        self.read()
        CE.save(self.out, self.cena, {'produto': self.product()})
        before = len(self.google.posts)
        for wrong in (None, True, '4', 3, 0, 4.0):
            with self.assertRaisesRegex(ValueError, 'O custo mudou'):
                CE.submit_image(self.out, self.cena, {'autoriza_centavos': wrong})
        self.assertEqual(len(self.google.posts), before)

    def test_similar_person_sends_only_the_product_photo(self):
        CE.save(self.out, self.cena, {'ajuste_imagem': 'blusa azul'})
        state = self.image()
        sent = self.google.posts[-1]['json']
        self.assertEqual([p['type'] for p in sent['input']], ['image', 'text'])
        self.assertIn('blusa azul', sent['input'][-1]['text'])
        self.assertEqual(sent['response_format'], {'type': 'image', 'mime_type': 'image/jpeg', 'aspect_ratio': '16:9', 'image_size': '1K'})
        self.assertEqual((state['gasto']['centavos'], state['gasto']['imagens']), (4, 1))
        self.assertEqual(state['imagem'], state['imagens'][0]['id'])

    def test_same_person_needs_consent_and_never_a_minor(self):
        with self.assertRaisesRegex(ValueError, 'autorizou o uso da imagem'):
            self.image(modo='mesma')
        state = self.image(modo='mesma', autoriza_pessoa=True, editor='editor@example.com')
        self.assertTrue(state['autorizado'])
        self.assertEqual([p['type'] for p in self.google.posts[-1]['json']['input']], ['image', 'image', 'text'])
        self.assertIn('Replace only the product', self.google.posts[-1]['json']['input'][-1]['text'])
        self.google.desc['menor_de_idade'] = True
        with self.assertRaisesRegex(ValueError, 'menor de idade'):
            self.image()
        self.assertNotIn(DESC['pessoa'], CE.save(self.out, self.cena, {'modo': 'parecida'})['prompt_imagem'])

    def test_lost_answer_is_uncertain_and_never_repeated(self):
        self.read()
        CE.save(self.out, self.cena, {'produto': self.product()})
        self.google.fail_post = requests.ReadTimeout()
        before = len(self.google.posts)
        with self.assertRaisesRegex(ValueError, 'Pode ter sido cobrado'):
            self.run_job(CE.submit_image(self.out, self.cena, {'autoriza_centavos': 4}))
        state = CE.state(self.out, self.cena)
        self.assertEqual(len(self.google.posts) - before, 1)
        self.assertEqual((state['gasto']['centavos'], state['gasto']['incerto_centavos']), (0, 4))
        self.assertIn('Pode ter sido cobrado', state['imagem_erro'])

    # ---------- vídeo ----------
    def test_video_needs_approved_image_price_and_length(self):
        self.read()
        with self.assertRaisesRegex(ValueError, 'Aprove uma imagem'):
            CE.submit_video(self.out, self.cena, {'segundos': 4, 'autoriza_centavos': G.video_cents(4)})
        for seconds in (2, 16, '4', None, True):
            with self.assertRaisesRegex(ValueError, 'Escolha entre 3 e 15'):
                CE.submit_video(self.out, self.cena, {'segundos': seconds, 'autoriza_centavos': 1})
        with self.assertRaisesRegex(ValueError, 'O custo mudou'):
            CE.submit_video(self.out, self.cena, {'segundos': 5, 'autoriza_centavos': G.video_cents(4)})

    def test_video_is_conformed_and_waits_for_approval(self):
        self.google.on_poll = lambda: self.assertEqual(CE.load(self.out)['cenas'][self.cena]['video']['interacao'], 'v1_abc')
        state = self.video()
        sent = next(p['json'] for p in self.google.posts if p['json']['model'] == G.VIDEO_MODEL)
        self.assertEqual(sent['response_format'], {'type': 'video', 'aspect_ratio': '16:9', 'resolution': '720p', 'duration': '4s'})
        self.assertTrue(sent['background'])
        self.assertEqual(state['video']['status'], 'pronto')
        self.assertFalse(state['video']['aprovado'])
        record = CE.load(self.out)['cenas'][self.cena]['video']
        info = T.probe(self.out / record['arquivo'], False)
        self.assertEqual((info['width'], info['height'], info['fps'], info['has_audio'], record['frames']), (160, 90, 25, False, 100))
        self.assertEqual(self.google.deleted, [G.BASE + 'interactions/v1_abc'])
        self.assertEqual(state['gasto']['centavos'], 4 + G.video_cents(4))
        self.assertEqual(CE.layout(self.out, [], 25), [])
        self.assertTrue(any('Aprove ou descarte a cena' in p for p in CE.problems(self.out)))
        with self.assertRaisesRegex(ValueError, 'Assista de novo'):
            CE.approve(self.out, self.cena, 'outra')

    def test_video_without_background_uses_the_same_request(self):
        self.google.background = False
        state = self.video()
        videos = [p['json'] for p in self.google.posts if p['json']['model'] == G.VIDEO_MODEL]
        self.assertEqual([v.get('background') for v in videos], [True, None])
        self.assertEqual((state['video']['status'], self.google.gets), ('pronto', []))

    def test_interrupted_video_is_fetched_without_paying_again(self):
        self.image()
        job = CE.submit_video(self.out, self.cena, {'segundos': 4, 'autoriza_centavos': G.video_cents(4)})
        self.google.polls = 99
        self.google.on_poll = lambda: setattr(job, 'cancel', True)
        with self.assertRaises(M.Cancelled):
            self.run_job(job)
        state = CE.state(self.out, self.cena)
        self.assertTrue(state['video']['retomavel'])
        self.assertIn('pode ser cobrado', state['video']['erro'])
        # O pedido parado aparece no gasto antes de o vídeo chegar, e não conta duas vezes depois.
        self.assertEqual((state['gasto']['videos'], state['gasto']['incerto_centavos']), (0, G.video_cents(4)))
        self.google.polls, self.google.on_poll, posts = 0, None, len(self.google.posts)
        state = self.run_job(CE.submit_resume(self.out, self.cena))
        self.assertEqual((state['video']['status'], len(self.google.posts), state['gasto']['videos']), ('pronto', posts, 1))
        self.assertEqual((state['gasto']['centavos'], state['gasto']['incerto_centavos']), (G.IMAGE_CENTS + G.video_cents(4), 0))
        with self.assertRaisesRegex(ValueError, 'Não há vídeo pedido'):
            CE.submit_resume(self.out, self.cena)

    def test_abandoned_request_stays_in_the_bill(self):
        self.image()
        job = CE.submit_video(self.out, self.cena, {'segundos': 4, 'autoriza_centavos': G.video_cents(4)})
        self.assertEqual(CE.state(self.out, self.cena)['gasto']['incerto_centavos'], 0)
        self.google.polls = 99
        self.google.on_poll = lambda: setattr(job, 'cancel', True)
        with self.assertRaises(M.Cancelled):
            self.run_job(job)
        state = CE.discard(self.out, self.cena)
        self.assertEqual(state['gasto']['incerto_centavos'], G.video_cents(4))

    def test_request_stopped_before_sending_costs_nothing(self):
        self.image()
        posts = len(self.google.posts)
        CE._update_video(self.out, self.cena, status='preparando', centavos=G.video_cents(4))
        state = CE.state(self.out, self.cena)
        self.assertEqual((state['gasto']['incerto_centavos'], len(self.google.posts)), (0, posts))
        self.assertIn('Nada foi cobrado', state['video']['erro'])
        CE._update_video(self.out, self.cena, status='enviando')
        state = CE.state(self.out, self.cena)
        self.assertEqual(state['gasto']['incerto_centavos'], G.video_cents(4))
        self.assertIn('Google AI Studio', state['video']['erro'])

    def test_refused_video_explains_and_does_not_charge(self):
        self.google.failed = {'id': 'v1_abc', 'status': 'failed', 'errors': [{'code': 'x', 'message': 'blocked by policy'}]}
        with self.assertRaisesRegex(ValueError, 'blocked by policy'):
            self.video()
        state = CE.state(self.out, self.cena)
        self.assertEqual((state['video']['status'], state['video']['retomavel'], state['gasto']['videos']), ('erro', False, 0))

    def test_video_by_google_address_only(self):
        job, target = self.job(), self.out / 'x.mp4'
        for address in ('https://evil.example.com/v1beta/files/abc:download', 'files/../../x', ''):
            with self.assertRaisesRegex(ValueError, 'endereço de vídeo desconhecido'):
                G.save_video('k', self.google.output('video', {'uri': address}), target, job)
        with patch.object(G.requests, 'get', side_effect=[Reply({'state': 'ACTIVE'}), Reply({}, content=self.movie)]) as get:
            G.save_video('k', self.google.output('video', {'uri': 'https://' + G.HOST + '/v1beta/files/abc-1:download?alt=media'}), target, job)
        self.assertEqual([c.args[0] for c in get.call_args_list], [G.BASE + 'files/abc-1', G.BASE + 'files/abc-1:download'])
        self.assertEqual(target.read_bytes(), self.movie)

    # ---------- montagem ----------
    def test_scene_enters_only_in_its_window(self):
        self.add_audio()
        VIS.save(self.out, {'sem_takes': True})
        before = T.preview_signature(self.out)
        self.approve()
        self.assertNotEqual(T.preview_signature(self.out), before)
        result, root, clips = self.scene_clips()
        self.assertEqual(clips, [(100, 150, 0, 50)])
        self.assertEqual(result['cenas'], 1)
        self.assertIn('CENA GERADA · produto novo', [m.findtext('name') for m in root.iter('marker')])
        self.assertIn('06 · Cenas geradas', [b.findtext('name') for b in root.iter('bin')])
        scenes = json.loads((self.out / result['json']).read_text())['cenas_geradas']
        self.assertEqual([(s['inicio_final'], s['fim_final']) for s in scenes], [(100, 150)])
        CE.discard(self.out, self.cena)
        self.assertEqual(T.preview_signature(self.out), before)
        self.assertEqual(self.scene_clips()[2], [])

    def test_scene_follows_longer_speech_and_shows_in_renders(self):
        plan = T.load(self.out)
        plan['modo_duracao'] = 'expandir'
        T.write(T.plan_path(self.out), plan)
        self.add_audio(3)
        VIS.save(self.out, {'sem_takes': True})
        D.review(self.out, {'itens': [{'id': self.cena, 'inicio_ms': 3000, 'fim_ms': 5000}]})
        self.approve()
        extra = MT.edits(self.out, T.load(self.out)['itens'], T.probe(self.out / '_fonte.mp4'))[0]['extra']
        self.assertGreater(extra, 0)
        self.assertEqual(self.scene_clips()[2], [(75 + extra, 125 + extra, 0, 50)])
        preview = T.preview_job(self.job(), self.out)
        # A prévia do 1º trecho começa em 0 s: antes da cena é azul, na cena é vermelho.
        self.assertGreater(self.pixel(self.out / preview['arquivo'], (75 + extra) / 25 + .4)[0], 150)
        self.assertLess(self.pixel(self.out / preview['arquivo'], .5)[0], 100)
        from plataforma import legendas_video as LV
        montage = LV.Montage(self.job(), self.out)
        command = montage.command(0, montage.frames, self.out / 'x.ass', self.out / 'x.mp4')
        self.assertIn(str(self.out / CE.load(self.out)['cenas'][self.cena]['video']['arquivo']), command)

    def test_closed_margins_do_not_skip_scene_frames(self):
        self.add_audio()
        VIS.save(self.out, {'sem_takes': True})
        D.review(self.out, {'itens': [{'id': self.cena, 'inicio_ms': 7500, 'fim_ms': 10500}]})
        self.approve()
        with patch.object(MT, 'margin_ms', return_value=200):
            changes = MT.edits(self.out, T.load(self.out)['itens'], T.probe(self.out / '_fonte.mp4'))
            scene = CE.layout(self.out, changes, 25)[0]
            _, _, clips = self.scene_clips()
        self.assertEqual(clips, [(scene['inicio'], scene['fim'], 0, scene['fim'] - scene['inicio'])])
        self.assertEqual(len(scene['pecas']), 2)
        self.assertEqual(scene['pecas'][1]['in'], scene['pecas'][0]['end'] - scene['pecas'][0]['start'])

    def test_approved_scene_counts_as_coverage(self):
        self.add_audio()
        with patch.object(VIS, 'first_product_mention', return_value=0):
            gaps = VIS.coverage_gaps(self.out, VIS.load(self.out), [])
            self.assertEqual([(p['inicio_ms'], p['fim_ms']) for g in gaps for p in g['frestas']], [(4000, 6000)])
            self.approve()
            self.assertEqual(VIS.coverage_gaps(self.out, VIS.load(self.out), []), [])
            D.review(self.out, {'itens': [{'id': self.cena, 'inicio_ms': 4000, 'fim_ms': 9000}]})
            gaps = VIS.coverage_gaps(self.out, VIS.load(self.out), [])
            self.assertEqual([(p['inicio_ms'], p['fim_ms']) for g in gaps for p in g['frestas']], [(8000, 9000)])

    def test_discarded_sighting_or_new_source_removes_the_scene(self):
        self.add_audio()
        self.approve()
        self.assertEqual(len(CE.approved(self.out)), 1)
        self.assertEqual(D.view(self.out)['intervalos'][0]['cena'], 'aprovada')
        D.review(self.out, {'itens': [{'id': self.cena, 'status': 'descartado'}]})
        self.assertEqual(CE.approved(self.out), [])
        with self.assertRaisesRegex(ValueError, 'descartada'):
            CE.state(self.out, self.cena)

    def test_keep_copies_to_the_library_as_product(self):
        self.approve()
        library = Path(self.case.name) / 'takes'
        shutil.copytree(self.library, library)
        VIS.scan(self.job(), self.out, library)
        kept = Path(CE.keep(self.out, self.cena)['video']['guardado'])
        self.assertTrue(kept.is_file() and kept.is_relative_to(library.resolve()))
        info = VIS.material_info(kept.relative_to(library.resolve()))
        self.assertEqual((info['categoria'], info['formato'], info['kit']), ('produto', 'H', None))
        CE.keep(self.out, self.cena)
        self.assertEqual(len(list(kept.parent.iterdir())), 1)

    def test_routes_match_the_module(self):
        from plataforma import trocas_api as API
        handler = SimpleNamespace(editor_profile={'email': 'editor@example.com'})
        self.assertEqual(API._scene(handler, self.out, 'cena-estado', {'id': self.cena})['id'], self.cena)
        state = API._scene(handler, self.out, 'cena-salvar', {'id': self.cena, 'autoriza_pessoa': True})
        self.assertTrue(state['autorizado'])
        self.assertEqual(CE.load(self.out)['cenas'][self.cena]['autorizacao']['editor'], 'editor@example.com')
        with self.assertRaisesRegex(ValueError, 'desconhecida'):
            API._scene(handler, self.out, 'cena-outra', {'id': self.cena})


if __name__ == '__main__':
    unittest.main()
