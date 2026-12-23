"""Confere quem fala em cada trecho a regravar e corrige o speaker quando a voz deixa claro.

A transcrição põe depoimentos curtos no speaker do narrador; regravados assim, saem com a voz da pessoa errada.
Aqui a voz de cada fala é comparada (no próprio computador, comparar_amostras.py) com a voz principal de cada
speaker. Se não combina, as frases vizinhas da mesma voz dizem quem é: outro speaker da VSL ou uma pessoa nova,
que ganha letra própria e a amostra das frases dela. Medido em cinco VSLs (263 falas): a pessoa certa fica acima
de 0,75 e outra pessoa abaixo de 0,63, e as falas que o editor tinha separado à mão saíram com as mesmas pessoas.

O que o editor confirmou e o que já tem áudio gerado nunca muda.
"""
import json
import tempfile
from pathlib import Path

import numpy as np

from . import comparar_amostras as CA, ml_core as M, perfil_voz as PV

FILE = 'trocas/pessoas.json'
VERSION = 'voz-3'     # conferência que marcou a fala; a anterior (voz-2) é refeita
WARNED = 'voz-3-aviso'  # só avisada no fluxo manual: a automação ainda pode corrigir
SAME = .68            # voz juntada das frases vizinhas: daqui para cima é a mesma pessoa (diferentes: até .63)
ALONE = .6            # uma fala sozinha com esta nota já confirma o próprio speaker (com menos de 2 s, basta OWN)
OWN = CA.TOGETHER     # frases vizinhas que se juntam para formar a voz da pessoa
CLEARER = .15         # outro speaker precisa ganhar por esta folga
SHORT_S = 1.5         # fala curta demais para decidir sozinha
REACH_S = 45          # até onde procurar frases da mesma voz
UNKNOWN = 'A_CONFIRMAR'
VOICE_NOTICES = ('A voz deste trecho', 'Há vozes parecidas', 'A fala é curta demais')  # avisos desta conferência e da anterior
OTHER_NOTICE = 'A voz deste trecho parece ser do speaker {}, não do {}. Ouça o original e confirme a pessoa.'
NEW_NOTICE = 'A voz deste trecho não combina com nenhum speaker. Pode ser outra pessoa: ouça o original e confirme quem fala.'
ALIKE_NOTICE = 'A voz deste trecho lembra a do speaker {}, mas pode ser outra pessoa. Compare com a amostra e confirme quem fala.'
SHORT_NOTICE = 'A fala é curta demais para o app reconhecer a voz. Ouça o original e confirme quem fala.'


# ------------------------------------------------------------------ pessoas já separadas
def _read(out):
    return json.loads((Path(out) / 'transcricao_bruta.json').read_text(encoding='utf-8')).get('utterances') or []


def _stamp(utterances):
    from .trocas import digest
    return digest([[u.get('start'), u.get('end'), u.get('speaker')] for u in utterances])


def people(out, utterances=None):
    """Pessoas que o app separou, {speaker: [[início, duração], ...]}. Vazio se a VSL foi transcrita de novo."""
    try:
        data = json.loads((Path(out) / FILE).read_text(encoding='utf-8'))
        return data['pessoas'] if data['transcricao'] == _stamp(_read(out) if utterances is None else utterances) else {}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


# ------------------------------------------------------------------ áudio e vozes
class Track:
    """Áudio da VSL inteira em 16 kHz num arquivo temporário: ler cada frase não abre o vídeo de novo."""

    def __init__(self, job, src):
        self.job, self.cache, self.data = job, {}, None
        self.folder = tempfile.TemporaryDirectory(prefix='ripagem-fala-', ignore_cleanup_errors=True)
        file = Path(self.folder.name) / 'voz.raw'
        try:
            M.run_proc(job, [M.FFMPEG, '-nostdin', '-y', '-v', 'error', '-i', str(src), '-map', '0:a:0', '-vn',
                             '-ac', '1', '-ar', str(PV.SR), '-f', 's16le', str(file)])
            self.data = np.memmap(file, dtype='<i2', mode='r')
        except BaseException:
            self.folder.cleanup()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.data = None
        self.folder.cleanup()

    def voice(self, start, length, most=12):
        if self.job.cancel:
            raise M.Cancelled()
        length = min(length, most)
        key = round(start, 2), round(length, 2)
        if key not in self.cache:
            piece = self.data[max(0, int(start * PV.SR)):int((start + length) * PV.SR)]
            self.cache[key] = CA.vector(np.asarray(piece, dtype=np.float32) / 32768, self.job)
        return self.cache[key]


def sentences(utterances):
    """Frases da transcrição, [(início, fim)] em segundos: cortadas na pontuação e nas pausas."""
    found = []
    for speech in utterances:
        group = []
        for word in speech.get('words') or []:
            if word.get('start') is None or word.get('end') is None:
                continue
            if group and word['start'] - group[-1]['end'] > 600:
                found.append(group)
                group = []
            group.append(word)
            if str(word.get('text') or '')[-1:] in '.?!' and word['end'] - group[0]['start'] >= SHORT_S * 1000:
                found.append(group)
                group = []
        if group:
            found.append(group)
    return sorted((g[0]['start'] / 1000, g[-1]['end'] / 1000) for g in found)


def _center(members):
    total = np.sum([voice * min(length, 10) for _, length, voice in members], axis=0)
    return total / max(float(np.linalg.norm(total)), 1e-6)


def main_voice(track, spans):
    """Voz de quem mais fala entre os trechos de um speaker (ele pode ter depoimentos no meio)."""
    heard = [(start, length, track.voice(start, length)) for start, length in sorted(spans, key=lambda s: -s[1])[:25] if length >= SHORT_S]
    heard = [item for item in heard if item[2] is not None]
    if not heard:
        return None
    table = np.array([voice for *_, voice in heard])
    weights = np.array([min(length, 60) for _, length, _ in heard])
    seed = int(np.argmax(((table @ table.T) >= OWN) @ weights))
    return _center([item for item, near in zip(heard, table @ table[seed]) if near >= ALONE])


def person(track, start, length, phrases, speech):
    """(voz, trechos) de quem fala em um trecho, juntando as frases vizinhas da mesma voz.

    `speech`: início e fim da fala da transcrição em volta do trecho. Uma frase curta demais para ter timbre só pega
    emprestada a voz das frases coladas nela dentro dessa fala: “And with Gelagen?” é da apresentadora, embora a
    convidada fale antes e depois. (None, []) sem voz para ouvir.
    """
    end = start + length
    before = [(a, b - a) for a, b in phrases if b <= start + .2 and a >= start - REACH_S and b - a >= 1][::-1]
    after = [(a, b - a) for a, b in phrases if a >= end - .2 and b <= end + REACH_S and b - a >= 1]
    own = track.voice(start, length)
    members = [(start, length, own)] if own is not None else []
    if length < SHORT_S:
        close = [span for side in (before[:1], after[:1]) for span in side
                 if span[0] >= speech[0] - .2 and sum(span) <= speech[1] + .2 and min(abs(start - sum(span)), abs(span[0] - end)) <= 1]
        heard = [(*span, track.voice(*span)) for span in close]
        heard = [item for item in heard if item[2] is not None]
        if len(heard) == 2 and float(heard[0][2] @ heard[1][2]) < OWN:
            heard = []  # a fala junta duas pessoas e a frase curta pode ser de qualquer uma
        members = heard or members
    if not members:
        return None, []
    center = _center(members)
    for side in (before, after):
        misses = 0
        for span in side:
            if any(span == (a, b) for a, b, _ in members):
                continue
            voice = track.voice(*span)
            if voice is not None and float(voice @ center) >= OWN:
                members.append((*span, voice))
                center, misses = _center(members), 0
            else:
                misses += 1
                if misses == 2:
                    break
    return center, [(a, b) for a, b, _ in members]


def excerpts(job, out, plan, utterances, speakers):
    """{speaker: trechos para a amostra} de quem não tem letra na transcrição, os mais longos primeiro.

    Valem os trechos guardados quando o app separou a pessoa. Para o speaker criado pelo editor, as frases vizinhas
    com a mesma voz das falas dele: a fala sozinha tem 2 ou 3 segundos e não dá para clonar.
    """
    from . import trocas as T
    found = {s: spans for s, spans in people(out, utterances).items() if s in speakers}
    rows = [r for r in plan['itens'] if r['speaker'] in speakers and r['speaker'] not in found and not r.get('speaker_pendente')]
    if rows:
        try:
            CA.ensure_model(job)
            phrases, heard = sentences(utterances), {}
            with Track(job, T.source(out)) as track:
                for row in rows:
                    start, length = row['inicio_ms'] / 1000, row['duracao_s']
                    _, spans = person(track, start, length, phrases, _speech(row, utterances))
                    heard.setdefault(row['speaker'], []).extend((*span, None) for span in [(start, length), *spans])
            found |= {s: _apart(members) for s, members in heard.items()}
        except M.Cancelled:
            raise
        except Exception:  # noqa: BLE001 - sem o comparador, a amostra é só a fala confirmada
            pass
    result = {}
    for speaker, spans in found.items():
        total, chosen = 0, []
        for start, length in sorted(spans, key=lambda x: -x[1]):
            if length >= .5 and total < 60:
                chosen.append((start, min(length, 60 - total)))
                total += chosen[-1][1]
        result[speaker] = chosen
    return result


def _speech(row, utterances):
    """Início e fim da fala da transcrição em volta de um trecho."""
    around = next((u for u in utterances if u['start'] <= row['inicio_ms'] + 200 and u['end'] >= row['fim_ms'] - 200), None)
    return (around['start'] / 1000, around['end'] / 1000) if around else (row['inicio_ms'] / 1000, row['fim_ms'] / 1000)


# ------------------------------------------------------------------ decisão
def _one_person(track, row, utterances):
    """Trecho com mais de um speaker nas palavras: é uma pessoa só quando todas as partes têm a mesma voz."""
    parts = []
    words = sorted((w for u in utterances for w in u.get('words') or []
                    if w.get('start') is not None and w['start'] < row['fim_ms'] and w['end'] > row['inicio_ms']), key=lambda w: w['start'])
    for word in words:
        if parts and parts[-1][0] == word.get('speaker'):
            parts[-1][2] = word['end']
        else:
            parts.append([word.get('speaker'), word['start'], word['end']])
    voices = [track.voice(a / 1000, (b - a) / 1000) for _, a, b in parts]
    return bool(voices) and all(v is not None for v in voices) and min(float(a @ b) for a in voices for b in voices) >= OWN


def decide(track, rows, utterances, known, speakers):
    """{id: (speaker, aviso)} e as pessoas novas {speaker: trechos}. Aviso vazio quer dizer certeza."""
    from . import editorial as ED
    phrases = sentences(utterances)
    voices = {}
    for speaker in sorted({str(u['speaker']) for u in utterances if u.get('speaker')}):
        voices[speaker] = main_voice(track, [PV.utterance_bounds(u) for u in utterances if str(u.get('speaker')) == speaker])
    for speaker, spans in known.items():
        voices[speaker] = main_voice(track, spans)
    voices = {speaker: voice for speaker, voice in voices.items() if voice is not None}
    result, new = {}, []
    for row in rows:
        speaker, start, length = row['speaker'], row['inicio_ms'] / 1000, row['duracao_s']
        if speaker == UNKNOWN and not _one_person(track, row, utterances):
            result[row['id']] = (UNKNOWN, row.get('speaker_aviso') or SHORT_NOTICE)
            continue  # duas pessoas no mesmo trecho: só o editor resolve
        heard = track.voice(start, length)
        notes = {s: float(heard @ v) for s, v in voices.items()} if heard is not None else {}
        best = max(notes, key=notes.get, default='')
        if notes.get(speaker, 0) >= (ALONE if length >= 2 else OWN) and notes[best] - notes[speaker] < CLEARER:
            result[row['id']] = (speaker, '')
            continue
        center, spans = person(track, start, length, phrases, _speech(row, utterances))
        if center is None:
            # Sem voz para comparar: vale a transcrição, se ela souber quem é.
            result[row['id']] = (speaker, SHORT_NOTICE if speaker == UNKNOWN else '')
            continue
        notes = {s: float(center @ v) for s, v in voices.items()}
        best = max(notes, key=notes.get, default='')
        if notes.get(speaker, 0) >= SAME and notes[best] - notes[speaker] < CLEARER:
            best = speaker
        if best and notes[best] >= SAME:
            result[row['id']] = (best, '')
        elif best and notes[best] >= OWN:
            result[row['id']] = (best, OTHER_NOTICE.format(best, speaker) if speaker not in (best, UNKNOWN) else ALIKE_NOTICE.format(best))
        elif sum(size for _, size in spans) < SHORT_S:
            result[row['id']] = (speaker, SHORT_NOTICE)  # um segundo de voz não basta para dizer que é outra pessoa
        else:
            near = max(new, key=lambda p: float(p['voz'] @ center), default=None)
            members = [(*span, track.voice(*span)) for span in spans]
            if near is not None and float(near['voz'] @ center) >= SAME:
                near['membros'] += [m for m in members if m[:2] not in {x[:2] for x in near['membros']}]
                near['voz'] = _center(near['membros'])
                near['falas'].append(row['id'])
            else:
                new.append({'voz': center, 'membros': members, 'falas': [row['id']]})
    letters = ED.next_speakers(speakers, len(new))
    for letter, item in zip(letters, new):
        for rid in item['falas']:
            result[rid] = (letter, '')
    return result, {letter: _apart(item['membros']) for letter, item in zip(letters, new)}


def _apart(members):
    """Trechos sem repetição nem sobreposição, em ordem de tempo."""
    chosen = []
    for start, length, _ in sorted(members, key=lambda m: -m[1]):
        if all(start + length <= a + .05 or start >= a + b - .05 for a, b in chosen):
            chosen.append((start, length))
    return [[round(a, 3), round(b, 3)] for a, b in sorted(chosen)]


def _pending(row, apply):
    if row.get('mencao_descartada') or apply and not row.get('aprovado') or row.get('speaker_confirmado'):
        return False
    if (row.get('audio') or {}).get('fit') or not row.get('duracao_s'):
        return False  # já gerada: mudar o speaker cobraria outra geração sem o editor pedir
    if row.get('speaker') != UNKNOWN and row.get('speaker_pendente') and not str(row.get('speaker_aviso') or '').startswith(VOICE_NOTICES):
        return False
    return row.get('voz_conferida') != row.get('speaker') or row.get('voz_versao') not in ((VERSION,) if apply else (VERSION, WARNED))


def resolve(job, out, apply=True, only=None):
    """Confere as falas ainda não conferidas. None quando o comparador não está disponível.

    apply: corrige o speaker; senão só marca a fala para o editor, com a sugestão (fluxo manual).
    Devolve {'mudou': [{id, inicio_ms, de, para, nova}], 'duvidas': [ids]}.
    """
    from . import trocas as T
    out = Path(out)
    plan = T.load(out)
    rows = [r for r in plan['itens'] if (only is None or r['id'] in only) and _pending(r, apply)]
    if not rows:
        return {'mudou': [], 'duvidas': []}
    try:
        spoken = _read(out)
        utterances = [u for u in spoken if u.get('start') is not None and u.get('end') is not None]
        if not utterances:
            return None
        CA.ensure_model(job)
        job.step = 'Conferindo quem fala em cada trecho'
        # Letras que não vêm da transcrição: as que o app separou e as que o editor criou.
        labels = {str(u.get('speaker')) for u in utterances}
        separated = people(out, spoken)
        known = dict(separated)
        for row in plan['itens']:
            if row['speaker'] not in labels | {UNKNOWN} and row['speaker'] not in separated:
                known.setdefault(row['speaker'], []).append([row['inicio_ms'] / 1000, row['duracao_s']])
        with Track(job, T.source(out)) as track:
            found, new = decide(track, rows, utterances, known, set(plan['speakers']) | labels | set(separated))
    except M.Cancelled:
        raise
    except Exception as error:  # noqa: BLE001 - sem rede, sem o motor ou áudio ilegível: segue a conferência antiga
        if hasattr(job, 'log'):
            job.log.append(f'Comparador de vozes indisponível, usando a conferência antiga: {error}')
        return None
    moved, doubts = [], []
    with T.LOCK:
        plan = T.load(out)
        kept = {}
        for row in plan['itens']:
            if row['id'] not in found or not _pending(row, apply):
                continue
            speaker, notice = found[row['id']]
            before = row['speaker']
            row.update(voz_conferida=before, voz_versao=VERSION)
            if not notice and speaker == before:
                row.update(speaker_pendente=False, speaker_aviso='')
                row.pop('speaker_sugerido', None)
            elif apply and not notice:
                row.update(speaker=speaker, speaker_de=before, speaker_pendente=False, speaker_aviso='', voz_conferida=speaker)
                row.pop('speaker_sugerido', None)
                moved.append({'id': row['id'], 'inicio_ms': row['inicio_ms'], 'de': before, 'para': speaker, 'nova': speaker in new})
                if speaker in new:
                    kept[speaker] = new[speaker]
            else:
                stranger = speaker in new
                if not notice:
                    row['voz_versao'] = WARNED
                row.update(speaker_pendente=True, speaker_aviso=notice or (NEW_NOTICE if stranger else ALIKE_NOTICE.format(speaker) if before == UNKNOWN else
                                                                     OTHER_NOTICE.format(speaker, before)))
                suggestion = before if stranger else speaker
                if suggestion != UNKNOWN:
                    row['speaker_sugerido'] = suggestion
                doubts.append(row['id'])
        if moved or doubts:
            plan['revisao'] = None
            plan.pop('previa', None)
        if moved:
            used = {r['speaker'] for r in plan['itens']}
            plan['speakers'] = sorted((set(plan['speakers']) - {UNKNOWN}) | used)
            # A amostra antiga podia ter a voz de quem saiu; a importada pelo editor fica.
            for speaker in {m['de'] for m in moved}:
                if (plan.get('samples') or {}).get(speaker, {}).get('origem') != 'importada':
                    (plan.get('samples') or {}).pop(speaker, None)
        if kept:
            T.write(out / FILE, {'transcricao': _stamp(spoken), 'pessoas': separated | kept})
        T.write(T.plan_path(out), plan)
    return {'mudou': moved, 'duvidas': doubts}


def summary(moved):
    """“21 falas corrigidas · 14 pessoas separadas: 37:14 A → Q, ...” para a tela da VSL."""
    if not moved:
        return ''
    clock = lambda ms: f'{ms // 60000}:{ms // 1000 % 60:02d}'
    people_count = len({m['para'] for m in moved if m.get('nova')})
    text = f'{len(moved)} fala{"s" if len(moved) > 1 else ""} corrigida{"s" if len(moved) > 1 else ""}'
    if people_count:
        text += f' · {people_count} pessoa{"s" if people_count > 1 else ""} separada{"s" if people_count > 1 else ""}'
    listed = ', '.join(f'{clock(m["inicio_ms"])} {"?" if m["de"] == UNKNOWN else m["de"]} → {m["para"]}' for m in sorted(moved, key=lambda m: m['inicio_ms'])[:8])
    return f'{text}: {listed}' + (f' e mais {len(moved) - 8}' if len(moved) > 8 else '')
