"""Escolhe a voz de cada speaker sem o editor quando a amostra permite.

Quem tem amostra boa ganha a própria voz (clonada da VSL). Amostra curta usa a voz de outro speaker que seja
comprovadamente a mesma pessoa. Sem nenhum, a própria amostra ainda serve a partir de alguns segundos. O que
sobra é dúvida: só esses speakers vão para o editor, com o motivo. Quem já teve voz em outra VSL usa a mesma
(banco_vozes). Nada aqui envia áudio nem gasta créditos;
a clonagem acontece na geração, com a autorização já dada para o projeto.
"""
import hashlib
from pathlib import Path

from . import banco_vozes as BV, comparar_amostras as CA, ml_core as M, trocas as T

GOOD_S = 15                                   # daqui para cima a amostra basta sozinha
LEAST_S = {'elevenlabs': 4, 'minimax': 10}    # menos que isto não copia a voz com segurança (o MiniMax recusa)


def owner(same, speaker):
    """Speaker que dá a voz, seguindo “mesma voz que” até o fim."""
    seen = set()
    while speaker in same and speaker not in seen:
        seen.add(speaker)
        speaker = same[speaker]
    return speaker


def seconds(value):
    return f'{value:.1f}'.replace('.', ',') + ' s'


def choose(speakers, lengths, notes, voices, refused=(), blocked=(), provider='elevenlabs'):
    """(próprias, mesma voz, dúvidas) para os speakers sem voz.

    lengths: segundos de amostra; voices: speakers que já têm voz; refused: o serviço recusou a voz deles;
    blocked: recusados por verificação ou bloqueio, o que vale para a pessoa e não só para a amostra.
    """
    least = LEAST_S.get(provider, 10)
    own, same, doubts = set(), {}, {}

    def length(speaker):
        return lengths.get(speaker) or 0

    def available(speaker):
        return bool(voices.get(speaker)) or speaker in own or (
            speaker not in refused and speaker not in speakers and length(speaker) >= least)

    for speaker in sorted(speakers, key=lambda s: (s in refused, -length(s), s)):
        alike = [o for o in CA.parecidos(notes, speaker) if o != speaker]
        cloneable = speaker not in refused and length(speaker) > 0 and not any(o in blocked for o in alike)
        if cloneable and length(speaker) >= GOOD_S:
            own.add(speaker)
            continue
        sources = {owner(same, o) for o in alike} - {speaker}
        sources = sorted((o for o in sources if available(o)), key=lambda o: (not voices.get(o), -length(o), o))
        if sources:
            same[speaker] = sources[0]
            if not voices.get(sources[0]):
                own.add(sources[0])
            continue
        # As amostras da mesma pessoa são juntadas antes de clonar.
        together = length(speaker) + sum(length(o) for o in alike if o in speakers and o not in refused)
        if cloneable and notes.get(speaker) is not None and together >= least:
            own.add(speaker)
            continue
        doubts[speaker] = _doubt(speaker, length(speaker), notes, refused, blocked, alike, available)
    return own, same, doubts


def _doubt(speaker, length, notes, refused, blocked, alike, available):
    near = next((o for o in CA.parecidos(notes, speaker, CA.ALIKE) if available(o)), '')
    held = next((o for o in alike if o in blocked), '')
    if speaker in refused:
        reason = 'O serviço de voz recusou a voz deste speaker e nenhum outro é a mesma pessoa.'
    elif held:
        reason = f'É a mesma pessoa do speaker {held}, e o serviço de voz não liberou essa voz.'
    elif not length:
        reason = 'Não achei um trecho limpo deste speaker na VSL para copiar a voz.'
    elif not notes:
        reason = f'Só há {seconds(length)} de fala deste speaker, e a comparação de vozes não está disponível agora.'
    else:
        reason = f'Só há {seconds(length)} de fala deste speaker: pouco para copiar a voz com segurança.'
        if not near:
            reason += ' Ela não parece com a de nenhum outro.'
    if near:
        reason += f' Ela lembra a do speaker {near}, mas não dá para afirmar que é a mesma pessoa.'
    return {'motivo': reason, 'parecido': near}


def _known_doubt(waiting, stopped):
    """A pessoa já tem voz na conta, mas ela não pode ser usada: não cria outra para contornar."""
    if waiting:
        reason = (f'É a mesma pessoa da VSL {waiting["vsl"]}. A voz dela já está na sua conta com o nome “{waiting["nome"]}”, '
                  'mas o ElevenLabs pede a verificação antes de gerar. Verifique em My Voices e continue, ou escolha outra voz.')
        if waiting.get('biblioteca'):
            reason += ' O ElevenLabs reconheceu esta voz na Voice Library: adicionar a de lá também resolve.'
        return {'motivo': reason, 'parecido': '', 'verificar': waiting['voz'], 'nome': waiting['nome']}
    return {'motivo': f'É a mesma pessoa da VSL {stopped["vsl"]}, e o ElevenLabs bloqueou a voz dela. Escolha outra voz autorizada.', 'parecido': ''}


def join(job, out, speaker, others, samples):
    """Junta as amostras curtas da mesma pessoa em uma só, para o clone ter mais voz real."""
    files = [Path(out) / samples[s]['arquivo'] for s in [speaker, *others]]
    target = Path(out) / 'trocas' / 'amostras' / ('juntas_' + hashlib.sha256(
        repr([(str(f.name), f.stat().st_size) for f in files]).encode()).hexdigest()[:20] + '.mp3')
    if not target.is_file():
        command = [M.FFMPEG, '-y', '-v', 'error']
        for file in files:
            command += ['-i', str(file)]
        parts = ''.join(f'[{i}:a:0]aresample=44100,aformat=channel_layouts=mono[a{i}];' for i in range(len(files)))
        M.run_proc(job, command + ['-filter_complex', parts + ''.join(f'[a{i}]' for i in range(len(files)))
                                   + f'concat=n={len(files)}:v=0:a=1[a]', '-map', '[a]', '-t', '60',
                                   '-c:a', 'libmp3lame', '-b:a', '128k', str(target)])
    return str(target.relative_to(out))


def decide(job, out, config, speakers, voices, provider):
    """Resolve os speakers sem voz e anota a escolha em `config`. Devolve (escolhas, dúvidas)."""
    samples = {s: v for s, v in (T.load(out).get('samples') or {}).items()
               if v.get('arquivo') and (Path(out) / v['arquivo']).is_file()}
    lengths = {s: float(v.get('duracao_s') or T.probe(Path(out) / v['arquivo'])['duration']) for s, v in samples.items()}
    notes = CA.comparar(out, samples, job) if len(samples) > 1 else {s: {} for s in samples}
    refused, blocked = set(config.get('clone_recusado') or []), set(config.get('voz_bloqueada') or [])
    # Quem já teve voz pronta em outra VSL usa a mesma: nenhum clone novo na conta.
    ready, waiting, stopped = BV.recognise(job, out, samples, speakers, provider, set(config.get('banco_recusado') or []))
    if ready:
        speakers = set(speakers) - ready.keys()
        config['vozes'] = dict(config.get('vozes') or {}, **{s: e['voz'] for s, e in ready.items()})
        voices = dict(voices, **{s: e['voz'] for s, e in ready.items()})
        refused, blocked = refused - ready.keys(), blocked - ready.keys()
        config.update(clone_recusado=sorted(refused), voz_bloqueada=sorted(blocked))
    held = waiting.keys() | stopped.keys()
    own, same, doubts = choose(set(speakers), lengths, notes, voices, refused | held, blocked | held, provider)
    for speaker in held & doubts.keys():
        doubts[speaker] = _known_doubt(waiting.get(speaker), stopped.get(speaker))
    config['clonar'] = sorted((set(config.get('clonar') or []) - set(speakers) - ready.keys()) | own)
    config['mesma_voz'] = {s: o for s, o in (config.get('mesma_voz') or {}).items() if s not in speakers and s not in ready} | same
    joined = dict(config.get('amostras_juntas') or {})
    for speaker in own:
        joined.pop(speaker, None)
        others = [s for s in CA.parecidos(notes, speaker) if owner(same, s) == speaker]
        if lengths[speaker] < GOOD_S and others:
            joined[speaker] = join(job, out, speaker, others, samples)
    config['amostras_juntas'] = joined
    chosen = {s: {'modo': 'propria', 'amostra_s': round(lengths[s], 1)} for s in own}
    chosen |= {s: {'modo': 'mesma', 'de': o} for s, o in same.items()}
    chosen |= {s: {'modo': 'banco', 'de': e.get('vsl') or 'outra VSL', 'voz': e['voz']} for s, e in ready.items()}
    return chosen, doubts


def held(doubts):
    """Speakers cuja voz já existe na conta e só espera a verificação do ElevenLabs."""
    return sorted(s for s, d in (doubts or {}).items() if d.get('verificar'))


def summary(chosen):
    """“voz própria: A, C · mesma voz do A: L, M · voz já usada em VSL 03: D” para a tela da VSL."""
    groups = {}
    for speaker, item in sorted((chosen or {}).items()):
        name = {'mesma': f'mesma voz do {item.get("de")}', 'banco': f'voz já usada em {item.get("de")}'}.get(item.get('modo'), 'voz própria')
        groups.setdefault(name, []).append(speaker)
    return ' · '.join(f'{name}: {", ".join(who)}' for name, who in sorted(groups.items(), key=lambda g: g[0] != 'voz própria'))
