"""Etapa Speaker em cena → avatar HeyGen (HeyGen falso: nada sai deste computador)."""
import json
import math
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from plataforma import avatares as AV, ml_core as M, montagem as MT, trocas as T

TERMO = 'Confirmo que a pessoa que aparece na imagem autorizou, por contrato, o uso da sua imagem e da sua voz para gerar este vídeo com avatar.'


def dims(file):
    text = subprocess.check_output([M.FFPROBE, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height', '-of', 'json', str(file)])
    stream = json.loads(text)['streams'][0]
    return stream['width'], stream['height']


def ffmpeg(*args):
    subprocess.run([M.FFMPEG, '-y', '-v', 'error', *map(str, args)], check=True)


class FakeHeyGen:
    """Mesma API pública de plataforma/heygen.py; o 'vídeo do HeyGen' é feito localmente com o áudio enviado."""
    TERMO = TERMO
    TERMO_VERSAO = '1'
    ENGINES = {'heygen-avatar-6-turbo': 'Avatar 6 Turbo', 'heygen-avatar-6': 'Avatar 6 Pro'}
    DEFAULT_ENGINE = 'heygen-avatar-6-turbo'

    def __init__(self):
        self.connected = True
        self.offset_ms = 0
        self.cut_s = 0
        self.size = '320x180'
        self.calls = []
        self.fail_after_create = None
        self.seen_during_poll = None
        self.out = None

    def slot_for(self, profile):
        return 'heygen' if not profile else 'heygen:' + str(profile.get('id') or profile.get('email'))

    def status(self, slot):
        return {'conectado': self.connected, 'login': {'estado': None, 'url': None, 'erro': None}}

    def engines(self, slot=None):
        return [{'id': k, 'nome': v, 'resolucoes': ['720p', '1080p'], 'menos_movimento': k == 'heygen-avatar-6'} for k, v in self.ENGINES.items()]

    RESOLUTION_FACTOR = {'4k': 2.0}

    def rate(self, engine, resolution=None):
        return (40.0 if engine == 'heygen-avatar-6' else 20.0) * self.RESOLUTION_FACTOR.get(resolution, 1)

    def estimate(self, seconds, engine, copies=1, resolution=None):
        return copies * max(1, math.ceil(seconds / 60 * self.rate(engine, resolution)))

    def _video(self, audio, dest):
        duration = T.probe(audio)['duration'] + .3 - self.cut_s
        shift = f'adelay={self.offset_ms}:all=1' if self.offset_ms >= 0 else f'atrim=start={-self.offset_ms / 1000},asetpts=PTS-STARTPTS'
        ffmpeg('-f', 'lavfi', '-i', f'color=red:s={self.size}:r=30:d={duration}', '-i', audio,
               '-filter_complex', f'[1:a]{shift},apad[a]', '-map', '0:v', '-map', '[a]', '-t', duration,
               '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', dest)

    def generate(self, job, slot, image, audio, dest, *, engine, aspect, resolution, less_motion=False, title='', on_created=None):
        self.calls.append({'slot': slot, 'image': Path(image), 'image_size': dims(image), 'audio': Path(audio),
                           'engine': engine, 'aspect': aspect, 'resolution': resolution, 'less_motion': less_motion, 'title': title})
        on_created('vid_123')
        if self.out is not None:
            self.seen_during_poll = json.loads(AV.path(self.out).read_text())
        if self.fail_after_create:
            raise self.fail_after_create
        self._video(audio, dest)
        return {'video_id': 'vid_123', 'arquivo': str(dest), 'creditos_antes': 100.0, 'creditos_depois': 98.0, 'creditos_usados': 2.0}

    def resume(self, job, slot, video_id, dest):
        self.calls.append({'resume': video_id, 'slot': slot})
        self._video(self.audio_for_resume, dest)
        return {'video_id': video_id, 'arquivo': str(dest), 'creditos_antes': None, 'creditos_depois': None, 'creditos_usados': None}


class AvatarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        root = Path(cls.temp.name)
        cls.source = root / 'source.mp4'
        ffmpeg('-f', 'lavfi', '-i', 'color=blue:s=160x90:r=25:d=8', '-f', 'lavfi', '-i', 'sine=frequency=220:duration=8',
               '-c:v', 'libx264', '-c:a', 'aac', '-shortest', cls.source)
        cls.noise = {}
        for seconds in (2, 3):
            cls.noise[seconds] = root / f'noise{seconds}.wav'
            ffmpeg('-f', 'lavfi', '-i', f'anoisesrc=d={seconds}:c=white:seed={seconds}:a=0.3', cls.noise[seconds])

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        guard = patch.object(MT, 'margin_ms', return_value=0)
        guard.start()
        self.addCleanup(guard.stop)
        self.case = tempfile.TemporaryDirectory()
        self.addCleanup(self.case.cleanup)
        self.out = Path(self.case.name)
        shutil.copy(self.source, self.out / '_fonte.mp4')
        phrases = [{'n': 1, 'start': 1000, 'end': 3000, 'text': 'Oldbrand works.', 'novo': 'Newbrand works.', 'speaker': 'A'},
                   {'n': 2, 'start': 5000, 'end': 7000, 'text': 'Try it today.', 'novo': 'Try Newbrand today.', 'speaker': 'B'}]
        (self.out / 'frases_TEST.json').write_text(json.dumps({'produto': 'Oldbrand', 'produto_novo': 'Newbrand', 'frases': phrases}))
        raw = {'words': [{'text': 'Oldbrand', 'start': 1000, 'end': 1200, 'speaker': 'A'}, {'text': 'Try', 'start': 5000, 'end': 5200, 'speaker': 'B'}],
               'utterances': [{'speaker': 'A', 'start': 0, 'end': 3500}, {'speaker': 'B', 'start': 4000, 'end': 8000}]}
        (self.out / 'transcricao_bruta.json').write_text(json.dumps(raw))
        plan = T.build(self.out, 'Oldbrand')
        plan['modo_duracao'] = 'fixo'
        T.write(T.plan_path(self.out), plan)
        self.fake = FakeHeyGen()
        self.fake.out = self.out
        heygen = patch.object(AV, '_H', return_value=self.fake)
        heygen.start()
        self.addCleanup(heygen.stop)
        self.submitted = []
        self.rows = [r['id'] for r in T.load(self.out)['itens']]

    # ---------- ajudantes ----------
    def job(self):
        return M.Job('teste', 'Teste', None)

    def add_audio(self, lengths=(2, 2)):
        T.save(self.out, [{'id': rid, 'aprovado': True} for rid in self.rows])
        for row, seconds in zip(T.load(self.out)['itens'], lengths):
            self.record(row, seconds)

    def record(self, row, seconds):
        folder = self.out / 'trocas/raw'
        folder.mkdir(parents=True, exist_ok=True)
        file = folder / f'{row["id"]}_{seconds}_{len(list(folder.iterdir()))}.wav'
        shutil.copy(self.noise[seconds], file)
        audio = T.fit(self.job(), self.out, row, file)
        T.record_audio(self.out, row['id'], audio)
        T.approve_audio(self.out, row['id'], audio['texto_hash'])

    def ready(self, rid=None, speaker='A'):
        rid = rid or self.rows[0]
        AV.authorize(self.out, speaker, True, 'editor@example.com')
        AV.mark(self.out, rid, True)
        return rid

    def fake_submit(self, kind, title, fn, qname, dedupe_key=None, **params):
        job = M.Job(kind, title, fn, **params)
        self.submitted.append({'kind': kind, 'queue': qname, 'dedupe': dedupe_key, 'job': job, 'params': params})
        return job

    def generate(self, rids=None, engine='heygen-avatar-6-turbo', run=True, **extra):
        rids = rids or [self.rows[0]]
        cost = AV.estimate(self.out, rids, engine)
        with patch.object(M, 'submit', side_effect=self.fake_submit):
            job = AV.submit_generate(self.out, rids, {'motor': engine, 'resolucao': '1080p', 'autoriza_creditos': cost, **extra}, 'heygen:7', 'editor@example.com')
        if run:
            job.result = job.fn(job, **job.params)
        return job

    def approve(self, rid=None):
        rid = rid or self.rows[0]
        line = next(l for l in AV.state(self.out)['linhas'] if l['id'] == rid)
        AV.approve(self.out, rid, line['assinatura'])

    def frame_count(self, file):
        text = subprocess.check_output([M.FFPROBE, '-v', 'error', '-count_frames', '-select_streams', 'v:0', '-show_entries',
                                        'stream=nb_read_frames,width,height', '-of', 'json', str(file)])
        return json.loads(text)['streams'][0]

    def pixel(self, file, at):
        rgb = subprocess.check_output([M.FFMPEG, '-v', 'error', '-ss', str(at), '-i', str(file), '-frames:v', '1', '-vf', 'scale=1:1',
                                       '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
        return tuple(rgb[:3])

    # ---------- candidatos e dicas ----------
    def test_candidates_hints_and_estimates(self):
        state = AV.state(self.out)
        self.assertEqual(state['linhas'], [])
        T.save(self.out, [{'id': rid, 'aprovado': True} for rid in self.rows])
        state = AV.state(self.out)
        self.assertEqual([l['candidata'] for l in state['linhas']], [False, False])
        self.add_audio()
        from plataforma import deteccao_visual as DV, visuais as VIS, broll as BR
        cache = DV.folder(self.out) / ('ocr_' + DV.source_key(self.out))
        cache.mkdir(parents=True)
        DV.unit_file(cache, 0.0).write_text(json.dumps({'t': 1.5, 'd': 30.0}) + '\n' + json.dumps({'t': 6.0, 'd': 3.0}) + '\n')
        VIS.write(self.out, {'incluir': True, 'cobrir_falas': True})
        with patch.object(BR, 'approved', return_value=[{'inicio_ms': 5500, 'fim_ms': 6500}]), \
                patch.object(VIS, 'first_product_mention', return_value=4000):
            state = AV.state(self.out)
        first, second = state['linhas']
        self.assertTrue(first['candidata'] and second['candidata'])
        self.assertEqual((first['frames'], first['duracao_s']), (50, 2.0))
        self.assertTrue(first['mencao_produto'])
        self.assertFalse(second['mencao_produto'])
        self.assertEqual([h['tipo'] for h in first['dicas']], ['corte_de_cena'])
        self.assertEqual({h['tipo'] for h in second['dicas']}, {'coberta_broll', 'coberta_v2'})
        self.assertEqual(first['creditos'], {'heygen-avatar-6-turbo': 1, 'heygen-avatar-6': 2})
        self.assertEqual(first['quadro_ms'], 1000)
        self.assertEqual(state['termo'], TERMO)
        self.assertEqual([s['speaker'] for s in state['speakers']], ['A', 'B'])
        self.assertFalse(any(s['autorizado'] for s in state['speakers']))
        self.assertEqual(state['proporcao'], '16:9')
        self.assertTrue(first['original_url'].endswith('_fonte.mp4#t=1.000,3.000'))
        # Nada marcado em cena: nada selecionado para gerar.
        self.assertEqual(state['selecao']['linhas'], [])
        AV.mark(self.out, first['id'], True)
        selection = AV.state(self.out)['selecao']
        self.assertEqual((selection['linhas'], selection['creditos']['heygen-avatar-6']), ([first['id']], 2))
        p = T.load(self.out)
        p['itens'][0]['speaker_pendente'] = True
        T.write(T.plan_path(self.out), p)
        self.assertIn('speaker_pendente', [h['tipo'] for h in AV.state(self.out)['linhas'][0]['dicas']])

    def test_frames_and_still_choice(self):
        self.add_audio()
        rid = self.rows[0]
        result = AV.frames(self.out, rid)
        self.assertEqual([q['ms'] for q in result['quadros']], [700, 1000, 1300, 2000])
        for q in result['quadros']:
            file = self.out / q['url'].split('/', 3)[3]
            self.assertTrue(file.is_file(), q)
            self.assertEqual(dims(file)[1], 180)
        with self.assertRaisesRegex(ValueError, 'dentro desta fala'):
            AV.mark(self.out, rid, True, 7000)
        rec = AV.mark(self.out, rid, True, 1300)
        still = self.out / rec['quadro']
        self.assertTrue(still.is_file() and still.suffix == '.png')
        self.assertEqual(dims(still), (160, 90))
        self.assertEqual(AV.state(self.out)['linhas'][0]['quadro_ms'], 1300)

    # ---------- autorização e créditos ----------
    def test_consent_connection_and_credit_authorization(self):
        self.add_audio()
        rid = self.rows[0]
        options = {'motor': 'heygen-avatar-6-turbo', 'resolucao': '1080p', 'autoriza_creditos': 1}
        with patch.object(M, 'submit', side_effect=self.fake_submit):
            with self.assertRaisesRegex(ValueError, 'Speaker em cena'):
                AV.submit_generate(self.out, [rid], options, 'heygen', '')
            AV.mark(self.out, rid, True)
            with self.assertRaisesRegex(ValueError, 'autorizou, por contrato'):
                AV.submit_generate(self.out, [rid], options, 'heygen', '')
            with self.assertRaisesRegex(ValueError, 'autorização'):
                AV.authorize(self.out, 'A', 'sim')
            with self.assertRaisesRegex(ValueError, 'speaker'):
                AV.authorize(self.out, 'Z', True)
            AV.authorize(self.out, 'A', True, 'editor@example.com')
            auth = AV.load(self.out)['autorizacoes']['A']
            self.assertEqual((auth['autorizado'], auth['editor'], auth['termo']), (True, 'editor@example.com', '1'))
            self.assertTrue(auth['confirmado_em'])
            for wrong in (2, 0, True, '1', None):
                with self.assertRaisesRegex(ValueError, 'O custo mudou'):
                    AV.submit_generate(self.out, [rid], dict(options, autoriza_creditos=wrong), 'heygen', '')
            with self.assertRaisesRegex(ValueError, 'O custo mudou'):
                AV.submit_generate(self.out, [rid], dict(options, motor='heygen-avatar-6'), 'heygen', '')
            with self.assertRaisesRegex(ValueError, 'motor'):
                AV.submit_generate(self.out, [rid], dict(options, motor='avatar_iv'), 'heygen', '')
            self.fake.connected = False
            with self.assertRaisesRegex(ValueError, 'Conecte sua conta HeyGen'):
                AV.submit_generate(self.out, [rid], options, 'heygen', '')
            self.fake.connected = True
            # Fala de outro speaker ainda sem autorização.
            AV.mark(self.out, self.rows[1], True)
            with self.assertRaisesRegex(ValueError, 'Speaker B'):
                AV.submit_generate(self.out, self.rows, dict(options, autoriza_creditos=2), 'heygen', '')
            job = AV.submit_generate(self.out, [rid], options, 'heygen:7', 'editor@example.com')
        self.assertEqual(self.submitted[-1]['kind'], 'avatar')
        self.assertEqual(self.submitted[-1]['queue'], 'avatar')
        self.assertEqual(self.submitted[-1]['dedupe'], str(self.out) + ':avatar')
        params = json.dumps(job.to_dict()['params'])
        self.assertNotIn('token', params.lower())
        self.assertEqual(job.params['creditos'], 1)
        # Revogar a autorização bloqueia a geração seguinte.
        AV.authorize(self.out, 'A', False)
        with patch.object(M, 'submit', side_effect=self.fake_submit), self.assertRaisesRegex(ValueError, 'autorizou'):
            AV.submit_generate(self.out, [rid], options, 'heygen', '')
        # Fala sem áudio aprovado não é candidata.
        AV.authorize(self.out, 'A', True)
        p = T.load(self.out)
        p['itens'][0]['audio']['aprovado'] = False
        T.write(T.plan_path(self.out), p)
        with patch.object(M, 'submit', side_effect=self.fake_submit), self.assertRaisesRegex(ValueError, 'áudio atual aprovado'):
            AV.submit_generate(self.out, [rid], options, 'heygen', '')

    # ---------- geração, encaixe e aprovação ----------
    def test_generation_conform_sync_and_approval(self):
        self.add_audio()
        rid = self.ready()
        job = self.generate()
        call = self.fake.calls[0]
        self.assertEqual((call['slot'], call['aspect'], call['resolution'], call['engine'], call['less_motion']),
                         ('heygen:7', '16:9', '1080p', 'heygen-avatar-6-turbo', False))
        self.assertEqual(call['image_size'], (160, 90))
        self.assertEqual(call['audio'], self.out / T.load(self.out)['itens'][0]['audio']['fit'])
        # O id do vídeo foi gravado antes da espera (para retomar sem pagar de novo).
        during = self.fake.seen_during_poll['linhas'][rid]
        self.assertEqual((during['status'], during['video_id']), ('gerando', 'vid_123'))
        rec = AV.load(self.out)['linhas'][rid]
        self.assertEqual(rec['status'], 'pronto')
        self.assertFalse(rec['aprovado'])
        self.assertEqual(rec['arquivo'], 'trocas/avatares/001_Speaker_A_Newbrand_AVATAR.mp4')
        self.assertEqual(rec['bruto'], 'trocas/avatares/brutos/heygen_vid_123.mp4')
        self.assertEqual((rec['creditos_usados'], rec['creditos_estimados'], rec['frames'], rec['video_id']), (2.0, 1, 50, 'vid_123'))
        self.assertLessEqual(abs(rec['sincronia_ms']), 2)
        info = self.frame_count(self.out / rec['arquivo'])
        self.assertEqual((int(info['nb_read_frames']), info['width'], info['height']), (50, 160, 90))
        self.assertGreater(self.pixel(self.out / rec['arquivo'], 1)[0], 180)
        self.assertNotIn('.parcial.', rec['arquivo'])
        self.assertFalse(list((self.out / 'trocas/avatares').rglob('*.parcial.*')))
        self.assertEqual(job.result['gerados'][0]['id'], rid)
        # Nunca aprovado sozinho; só com a assinatura do take que o editor viu.
        self.assertEqual(AV.approved_takes(self.out), {})
        with self.assertRaisesRegex(ValueError, 'mudou desde'):
            AV.approve(self.out, rid, 'outra')
        with self.assertRaisesRegex(ValueError, 'take atual'):
            self.generate(run=False)
        self.approve()
        self.assertEqual(AV.approved_takes(self.out), {rid: self.out / rec['arquivo']})
        line = AV.state(self.out)['linhas'][0]
        self.assertTrue(line['aprovado'] and line['atual'])
        self.assertTrue(line['take_url'].endswith('/trocas/avatares/001_Speaker_A_Newbrand_AVATAR.mp4'))
        # Arquivo trocado por fora invalida a aprovação.
        take = self.out / rec['arquivo']
        take.write_bytes(take.read_bytes() + b'\0')
        self.assertEqual(AV.approved_takes(self.out), {})

    def test_sync_measurement_shift_and_rejection(self):
        self.add_audio()
        rid = self.ready()
        self.fake.offset_ms = 120
        self.generate()
        rec = AV.load(self.out)['linhas'][rid]
        self.assertAlmostEqual(rec['sincronia_ms'], 120, delta=3)
        self.assertEqual(int(self.frame_count(self.out / rec['arquivo'])['nb_read_frames']), 50)
        AV.redo(self.out, rid)
        self.fake.offset_ms = -80
        self.generate()
        rec = AV.load(self.out)['linhas'][rid]
        self.assertAlmostEqual(rec['sincronia_ms'], -80, delta=3)
        self.assertEqual(int(self.frame_count(self.out / rec['arquivo'])['nb_read_frames']), 50)
        AV.redo(self.out, rid)
        self.fake.offset_ms = 0
        self.fake.cut_s = 1.2
        with self.assertRaisesRegex(ValueError, 'Nenhum take'):
            self.generate()
        self.assertIn('mais curto', AV.load(self.out)['linhas'][rid]['erro'])
        AV.redo(self.out, rid)
        self.fake.cut_s = 0
        self.fake.offset_ms = 500
        with self.assertRaisesRegex(ValueError, 'Nenhum take'):
            self.generate()
        rec = AV.load(self.out)['linhas'][rid]
        self.assertEqual(rec['status'], 'erro')
        self.assertIn('Fora de sincronia', rec['erro'])
        self.assertFalse(AV.state(self.out)['linhas'][0]['retomavel'])

    def test_non_16_9_source_is_padded_and_cropped_back(self):
        ffmpeg('-f', 'lavfi', '-i', 'color=blue:s=120x90:r=25:d=8', '-f', 'lavfi', '-i', 'sine=frequency=220:duration=8',
               '-c:v', 'libx264', '-c:a', 'aac', '-shortest', self.out / '_fonte.mp4')
        self.assertEqual(AV._aspect(120, 90), ('16:9', {'w': 120, 'h': 90, 'x': 20, 'y': 0, 'W': 160, 'H': 90}))
        self.assertEqual(AV._aspect(1920, 1080), ('16:9', None))
        self.assertEqual(AV._aspect(1080, 1920), ('9:16', None))
        self.assertEqual(AV._aspect(1080, 1350)[0], '9:16')
        self.add_audio()
        rid = self.ready()
        self.generate()
        self.assertEqual(self.fake.calls[0]['image_size'], (160, 90))
        rec = AV.load(self.out)['linhas'][rid]
        info = self.frame_count(self.out / rec['arquivo'])
        self.assertEqual((info['width'], info['height']), (120, 90))

    def test_rows_fail_independently_and_resume(self):
        self.add_audio()
        rid = self.ready()
        self.fake.fail_after_create = RuntimeError('O HeyGen demorou demais para terminar o vídeo.')
        with self.assertRaisesRegex(ValueError, 'Nenhum take'):
            self.generate()
        rec = AV.load(self.out)['linhas'][rid]
        self.assertEqual((rec['status'], rec['video_id']), ('erro', 'vid_123'))
        line = AV.state(self.out)['linhas'][0]
        self.assertTrue(line['retomavel'])
        self.fake.audio_for_resume = self.out / rec['audio_fit']
        with patch.object(M, 'submit', side_effect=self.fake_submit):
            with self.assertRaisesRegex(ValueError, 'Retomar'):
                self.generate(run=False)
            with self.assertRaisesRegex(ValueError, 'retomar'):
                AV.submit_resume(self.out, self.rows[1], 'heygen')
            job = AV.submit_resume(self.out, rid, 'heygen:7')
        self.assertEqual((self.submitted[-1]['kind'], self.submitted[-1]['queue']), ('avatar', 'avatar'))
        job.fn(job, **job.params)
        self.assertEqual(self.fake.calls[-1], {'resume': 'vid_123', 'slot': 'heygen:7'})
        rec = AV.load(self.out)['linhas'][rid]
        self.assertEqual((rec['status'], rec['aprovado']), ('pronto', False))
        self.assertEqual(len(self.fake.calls), 2)
        # Interrompido (app fechado durante a espera): aparece para retomar e bloqueia a entrega.
        AV.redo(self.out, rid)
        AV._update(self.out, rid, status='gerando', video_id='vid_999')
        self.assertEqual(AV.state(self.out)['linhas'][0]['status'], 'interrompido')
        self.assertTrue(any('interrompido' in p for p in AV.problems(self.out)))
        # Uma fala com erro não impede a próxima.
        AV.redo(self.out, rid)
        self.fake.fail_after_create = None
        AV.authorize(self.out, 'B', True)
        AV.mark(self.out, self.rows[1], True)
        attempts = []

        def first_fails(*args, **kwargs):
            attempts.append(1)
            if len(attempts) == 1:
                raise ValueError('Imagem recusada pelo HeyGen.')
            return FakeHeyGen.generate(self.fake, *args, **kwargs)

        with patch.object(self.fake, 'generate', side_effect=first_fails):
            job = self.generate(self.rows)
        self.assertEqual([e['erro'] for e in job.result['erros']], ['Imagem recusada pelo HeyGen.'])
        self.assertEqual([g['id'] for g in job.result['gerados']], [self.rows[1]])
        records = AV.load(self.out)['linhas']
        self.assertEqual((records[self.rows[0]]['status'], records[self.rows[1]]['status']), ('erro', 'pronto'))

    def test_cancel_before_video_creation(self):
        self.add_audio()
        rid = self.ready()
        with patch.object(self.fake, 'generate', side_effect=M.Cancelled()):
            with self.assertRaises(M.Cancelled):
                self.generate()
        self.assertEqual(AV.load(self.out)['linhas'][rid]['status'], 'cancelado')

    def test_cancelled_job_still_blocks_redo_until_thread_ends(self):
        self.add_audio()
        rid = self.ready()
        self.generate()
        job = M.Job('avatar', 'Avatar', None, out=str(self.out))
        job.status, job.cancel = 'executando', True
        M.JOBS[job.id] = job
        self.addCleanup(M.JOBS.pop, job.id, None)
        self.assertIs(AV._active_job(self.out), job)
        for action in (AV.redo, AV.discard):
            with self.assertRaisesRegex(ValueError, ''):
                action(self.out, rid)
        job.status = 'cancelado'
        self.assertIsNone(AV._active_job(self.out))

    # ---------- validade ----------
    def test_stale_after_audio_change_and_redo_discard(self):
        self.add_audio()
        rid = self.ready()
        self.generate()
        self.approve()
        self.assertTrue(AV.approved_takes(self.out))
        self.record(T.load(self.out)['itens'][0], 2)
        self.assertEqual(AV.approved_takes(self.out), {})
        line = AV.state(self.out)['linhas'][0]
        self.assertTrue(line['desatualizado'])
        self.assertFalse(line['aprovado'])
        self.assertEqual(AV.problems(self.out), ['Avatar HeyGen da fala 1 ficou desatualizado: gere de novo ou descarte.'])
        with self.assertRaisesRegex(ValueError, 'desatualizado'):
            AV.approve(self.out, rid, AV.load(self.out)['linhas'][rid]['assinatura'])
        # Refazer guarda o take anterior no histórico e mantém a escolha do quadro.
        old = AV.load(self.out)['linhas'][rid]['arquivo']
        rec = AV.redo(self.out, rid)
        self.assertEqual(rec['historico'][-1]['arquivo'], old)
        self.assertTrue(rec['em_cena'])
        self.assertNotIn('arquivo', rec)
        self.assertEqual(AV.problems(self.out), [])
        self.generate()
        rec = AV.load(self.out)['linhas'][rid]
        self.assertEqual(rec['arquivo'], 'trocas/avatares/001_Speaker_A_Newbrand_AVATAR_V02.mp4')
        self.assertEqual(AV.problems(self.out), ['Avatar HeyGen da fala 1 gerado e não aprovado: aprove ou descarte.'])
        AV.discard(self.out, rid)
        self.assertEqual(AV.load(self.out)['linhas'][rid]['status'], 'descartado')
        self.assertEqual(AV.problems(self.out), [])
        self.assertTrue((self.out / rec['arquivo']).is_file())

    def test_source_change_makes_take_stale(self):
        self.add_audio()
        self.ready()
        self.generate()
        self.approve()
        ffmpeg('-f', 'lavfi', '-i', 'color=green:s=160x90:r=25:d=8', '-f', 'lavfi', '-i', 'sine=frequency=220:duration=8',
               '-c:v', 'libx264', '-c:a', 'aac', '-shortest', self.out / '_fonte.mp4')
        self.assertEqual(AV.approved_takes(self.out), {})

    # ---------- entrega ----------
    def video_tracks(self, result):
        tree = ET.parse(self.out / result['xml'])
        return tree, tree.findall('.//sequence/media/video/track')

    def test_xml_track_marker_manifest_and_signature_fixed(self):
        self.add_audio()
        rid = self.ready()
        base = T.preview_signature(self.out)
        self.generate()
        self.assertEqual(T.preview_signature(self.out), base)
        result = T.export_xml(self.out)
        self.assertEqual(len(self.video_tracks(result)[1]), 1)
        self.assertEqual(result['avatares'], 0)
        self.approve()
        signed = T.preview_signature(self.out)
        self.assertNotEqual(signed, base)
        result = T.export_xml(self.out)
        tree, tracks = self.video_tracks(result)
        self.assertEqual(len(tracks), 2)
        clips = tracks[1].findall('clipitem')
        self.assertEqual([(c.get('id'), int(c.findtext('start')), int(c.findtext('end')), int(c.findtext('in'))) for c in clips], [('avatar-0', 25, 75, 0)])
        self.assertTrue(clips[0].find('file/pathurl').text.endswith('001_Speaker_A_Newbrand_AVATAR.mp4'))
        self.assertIsNone(clips[0].find('file/media/audio'))
        markers = [m.findtext('name') for m in tree.findall('.//sequence/marker')]
        self.assertIn('AVATAR HEYGEN · Speaker A', markers)
        # A3 continua com a fala nova no mesmo lugar; o XML não ganhou trilha de áudio.
        audio = tree.findall('.//sequence/media/audio/track')
        self.assertEqual(len(audio), 3)
        self.assertEqual([int(c.findtext('start')) for c in audio[2].findall('clipitem')], [25, 125])
        manifest = json.loads((self.out / result['json']).read_text())
        self.assertEqual(manifest['avatar_heygen'][0]['fala'], rid)
        self.assertEqual(manifest['avatar_heygen'][0]['arquivo'], 'trocas/avatares/001_Speaker_A_Newbrand_AVATAR.mp4')
        self.assertEqual((manifest['avatar_heygen'][0]['inicio_frame'], manifest['avatar_heygen'][0]['fim_frame']), (25, 75))
        self.assertEqual(result['avatares'], 1)
        # Prévia (duração fixa) mostra o avatar por cima.
        preview = T.preview_job(self.job(), self.out)
        self.assertEqual(preview['assinatura'], signed)
        self.assertGreater(self.pixel(self.out / preview['arquivo'], 2.0)[0], 150)
        AV.discard(self.out, rid)
        self.assertEqual(T.preview_signature(self.out), base)

    def test_xml_and_preview_with_expansion(self):
        p = T.load(self.out)
        p['modo_duracao'] = 'expandir'
        T.write(T.plan_path(self.out), p)
        self.add_audio((3, 2))
        rid = self.ready()
        self.generate()
        self.assertEqual(AV.load(self.out)['linhas'][rid]['frames'], 75)
        self.approve()
        result = T.export_xml(self.out)
        tree, tracks = self.video_tracks(result)
        clips = tracks[-1].findall('clipitem')
        self.assertEqual([(int(c.findtext('start')), int(c.findtext('end'))) for c in clips], [(25, 100)])
        self.assertEqual(int(self.frame_count(self.out / AV.load(self.out)['linhas'][rid]['arquivo'])['nb_read_frames']), 75)
        preview = T.preview_job(self.job(), self.out)
        self.assertGreater(self.pixel(self.out / preview['arquivo'], 3.5)[0], 150)
        self.assertLess(self.pixel(self.out / preview['arquivo'], .5)[0], 100)
        # O vídeo com legenda usa a mesma composição.
        from plataforma import legendas_video as LV
        montage = LV.Montage(self.job(), self.out)
        command = montage.command(0, montage.frames, self.out / 'x.ass', self.out / 'x.mp4')
        self.assertIn(str(self.out / AV.load(self.out)['linhas'][rid]['arquivo']), command)

    def test_coverage_excludes_avatar_rows(self):
        from plataforma import visuais as VIS, deteccao_visual as DV
        self.add_audio()
        rid = self.ready()
        self.generate()
        VIS.write(self.out, {'incluir': True, 'cobrir_falas': True})
        with patch.object(VIS, 'first_product_mention', return_value=0):
            before = DV.fala_windows(self.out)
            policy = VIS.coverage_policy(self.out)
            rows = VIS._covered_mentions(self.out, {'mentions': [], 'cobrir_falas': True}, T.load(self.out), policy)
            self.assertEqual(len(before), 2)
            self.assertNotIn('avatares', policy)
            self.assertEqual(len([r for r in rows if r.get('fala')]), 2)
            self.approve()
            after = DV.fala_windows(self.out)
            policy = VIS.coverage_policy(self.out)
            rows = VIS._covered_mentions(self.out, {'mentions': [], 'cobrir_falas': True}, T.load(self.out), policy)
        self.assertEqual(len(after), 1)
        self.assertEqual(after[0][0], 5000 - __import__('plataforma.armazenamento', fromlist=['x']).visual_margin_ms())
        self.assertEqual(policy['avatares'], AV.signature(self.out))
        self.assertEqual([r['fala'] for r in rows if r.get('fala')], [self.rows[1]])

    def test_finalizacao_lists_avatar_problem(self):
        from plataforma import finalizacao as F
        self.add_audio()
        self.ready()
        self.generate()
        problems = F.state(self.out)['pendencias']
        self.assertIn('Avatar HeyGen da fala 1 gerado e não aprovado: aprove ou descarte.', problems)
        self.approve()
        self.assertFalse(any('Avatar HeyGen' in p for p in F.state(self.out)['pendencias']))

    def test_fast_delivery_never_approves_avatar(self):
        from plataforma import visuais as VIS
        self.add_audio()
        rid = self.ready()
        self.generate()
        VIS.save(self.out, {'sem_takes': True})
        before = AV.path(self.out).read_bytes()
        result = T.fast_delivery_job(self.job(), self.out, True)
        self.assertEqual(AV.path(self.out).read_bytes(), before)
        self.assertFalse(AV.load(self.out)['linhas'][rid]['aprovado'])
        self.assertEqual(result['avatares'], 0)
        self.assertEqual(len(self.video_tracks(result)[1]), 1)

    def test_takes_are_protected_from_cleanup(self):
        from plataforma import projetos as PR
        self.add_audio()
        rid = self.ready()
        self.generate()
        used = PR.references(self.out)
        rec = AV.load(self.out)['linhas'][rid]
        for rel in (rec['arquivo'], rec['bruto'], rec['quadro']):
            self.assertIn(PR.key((self.out / rel).resolve()), used)
            self.assertNotIn('expansoes', rel)

    # ---------- rotas ----------
    def test_routes_use_editor_account_and_profile(self):
        from plataforma import trocas_api as TA
        self.add_audio()
        handler = SimpleNamespace(editor_profile={'id': 7, 'email': 'ana@example.com'})
        state = TA._avatar(handler, self.out, 'avatar-autorizar', {'speaker': 'A', 'autorizado': True})
        self.assertTrue(state['speakers'][0]['autorizado'])
        self.assertEqual(AV.load(self.out)['autorizacoes']['A']['editor'], 'ana@example.com')
        TA._avatar(handler, self.out, 'avatar-marcar', {'id': self.rows[0], 'em_cena': True})
        frames = TA._avatar(handler, self.out, 'avatar-quadros', {'id': self.rows[0]})
        self.assertEqual(len(frames['quadros']), 4)
        with patch.object(M, 'submit', side_effect=self.fake_submit):
            with self.assertRaisesRegex(ValueError, 'O custo mudou'):
                TA._avatar(handler, self.out, 'avatar-gerar', {'ids': [self.rows[0]], 'motor': 'heygen-avatar-6-turbo', 'autoriza_creditos': 9})
            job = TA._avatar(handler, self.out, 'avatar-gerar', {'ids': [self.rows[0]], 'motor': 'heygen-avatar-6-turbo', 'autoriza_creditos': 1})
        self.assertEqual(job['kind'], 'avatar')
        queued = self.submitted[-1]['job']
        queued.fn(queued, **queued.params)
        self.assertEqual(self.fake.calls[0]['slot'], 'heygen:7')
        signature = next(l for l in TA._avatar(handler, self.out, 'avatar-estado', {})['linhas'] if l['id'] == self.rows[0])['assinatura']
        state = TA._avatar(handler, self.out, 'avatar-aprovar', {'id': self.rows[0], 'assinatura': signature})
        self.assertTrue(state['linhas'][0]['aprovado'])
        state = TA._avatar(SimpleNamespace(), self.out, 'avatar-refazer', {'id': self.rows[0]})
        self.assertIsNone(state['linhas'][0]['status'])
        with self.assertRaisesRegex(ValueError, 'desconhecida'):
            TA._avatar(handler, self.out, 'avatar-qualquer', {})


if __name__ == '__main__':
    unittest.main()
