"""Adaptadores de voz. Chaves ficam somente na memória do processo, nunca nos jobs."""
import re
import threading
import time
import uuid
from pathlib import Path
import requests
from . import ml_core as M
from . import trocas as T
from . import credenciais as C
from . import editorial as E

KEYS={};KEY_LOCK=threading.Lock()
MODELS={'elevenlabs':{'eleven_multilingual_v2','eleven_turbo_v2_5','eleven_v3'},'minimax':{'speech-2.8-hd','speech-2.8-turbo'}}

def voice_id_problem(voice):
    """Motivo pelo qual um ID de voz não pode existir no serviço, ou None.

    IDs do ElevenLabs têm 20 caracteres e os do MiniMax são nomes. Números como
    "1" ou "33" são a posição da voz numa lista e geram HTTP 404 em todas as falas.
    """
    voice=str(voice or '').strip()
    if not voice:return 'está vazio'
    if voice.isdigit():return f'"{voice}" é um número, não um ID de voz'
    if len(voice)<4:return f'"{voice}" é curto demais para ser um ID de voz'
    return None


def configure(provider,key):
    if provider not in MODELS:raise ValueError('Escolha ElevenLabs ou MiniMax.')
    C.save(key,provider)
    with KEY_LOCK:KEYS[provider]=key.strip()
    return {'configurado':True,'servico':provider,'armazenamento':'Cofre do sistema; permanece após fechar e atualizar.'}

def forget():
    for provider in MODELS:C.remove(provider)
    with KEY_LOCK:KEYS.clear()
    return {'configurado':False}


# Novas tentativas automáticas só para falhas passageiras, em que o serviço não gerou o áudio:
# limite de uso (429), erro do servidor (5xx), conexão recusada ou caída e códigos equivalentes do MiniMax.
# Chave inválida, falta de créditos, conteúdo recusado e parâmetros errados nunca são repetidos.
RETRY_DELAYS=(3,8,20)
MAX_WAIT_S=60
MINIMAX_TRANSIENT={1000,1001,1002,1013,1039}


class Transient(ValueError):
    """Falha passageira: a mesma solicitação pode dar certo daqui a pouco."""
    def __init__(self,message,wait=None,status=None):
        super().__init__(message);self.wait=wait;self.status=status


def _retry_after(response):
    value=(getattr(response,'headers',None) or {}).get('Retry-After','')
    try:return max(0.0,float(value))
    except (TypeError,ValueError):return None


class Refused(ValueError):
    """O serviço recusou de vez: repetir o mesmo pedido dá o mesmo erro.

    scope 'voz' vale só para o speaker daquela voz; 'conta' vale para o lote inteiro.
    """
    def __init__(self,message,status=None,code='',scope='voz'):
        super().__init__(message);self.status=status;self.code=code;self.scope=scope


REFUSALS={
    'voice_not_found':('A voz deste speaker não existe na conta do serviço de voz. Confira o Voice ID copiado em My Voices.','voz'),
    'voice_does_not_exist':('A voz deste speaker não existe na conta do serviço de voz. Confira o Voice ID copiado em My Voices.','voz'),
    # A voz existe, mas o ElevenLabs não a usa: a amostra de áudio com que ela foi criada é curta demais.
    # Repetir com a mesma voz dá o mesmo erro; só outra voz (ou a voz recriada com amostra maior) resolve.
    'model_not_found':('O modelo de voz escolhido não está disponível para esta conta. Troque o modelo em Ajustes → Integrações.','conta'),
    'invalid_api_key':('A chave do serviço de voz é inválida. Atualize a chave em Ajustes → Integrações.','conta'),
    'quota_exceeded':('Os créditos do serviço de voz acabaram. Recarregue a conta e tente de novo.','conta'),
    'payment_required':('A conta do serviço de voz precisa de pagamento ou de um plano que permita esta voz.','conta'),
    # Voz clonada que o ElevenLabs só libera depois da verificação (captcha de voz) no site.
    'detected_captcha_voice':('Esta voz exige verificação no ElevenLabs antes de gerar falas. Verifique a voz no site ou escolha outra voz para este speaker.','voz'),
    'voice_sample_too_short':('A amostra é curta demais para clonar esta voz no ElevenLabs. Escolha uma voz existente ou mantenha o áudio original.','voz'),
    'detected_blocked_voice':('O ElevenLabs bloqueou esta voz. Escolha outra voz autorizada para este speaker.','voz'),
    'voice_access_denied':('Esta voz exige verificação no ElevenLabs antes de gerar falas. Verifique a voz no site ou escolha outra voz para este speaker.','voz'),
    'missing_permissions':('A chave do serviço de voz não tem permissão para gerar fala. Crie uma chave com acesso a Text to Speech.','conta'),
}


# Recusas da voz de um speaker que só se resolvem trocando a voz dele (repetir dá o mesmo erro).
UNUSABLE_VOICE=('não existe na conta','não encontrou a voz','amostra é curta demais', 'exige verificação no ElevenLabs', 'bloqueou esta voz')


# O que a recusa diz sobre a voz, para o banco de vozes: '' não serve mais.
VOICE_REFUSED={'voice_not_found':'','voice_does_not_exist':'','voice_sample_too_short':'','detected_captcha_voice':'verificar','voice_access_denied':'verificar','detected_blocked_voice':'bloqueada'}


def unusable_voice(message):
    return any(k in str(message or '') for k in UNUSABLE_VOICE)


def _refusal_code(response):
    try:data=response.json()
    except Exception:return '',''
    detail=data.get('detail') if isinstance(data,dict) else None
    if isinstance(detail,dict):return str(detail.get('status') or detail.get('code') or ''),str(detail.get('message') or '')
    if isinstance(detail,str):return '',detail
    return '',''


def response_ok(response,key):
    if not response.ok:
        status=getattr(response,'status_code',0)
        if status==429:raise Transient('Limite de uso do serviço de voz atingido no momento (HTTP 429).',_retry_after(response),status)
        if status>=500:raise Transient(f'Serviço de voz instável (HTTP {status}).',_retry_after(response),status)
        code,_detail=_refusal_code(response)
        if code in REFUSALS:
            text,scope=REFUSALS[code];raise Refused(f'{text} (HTTP {status} · {code})',status,code,scope)
        if status==401:raise Refused('A chave do serviço de voz é inválida ou expirou (HTTP 401). Atualize a chave em Ajustes → Integrações.',status,code,'conta')
        if status==402:raise Refused('A conta do serviço de voz precisa de créditos ou de outro plano (HTTP 402).',status,code,'conta')
        if status==404:raise Refused('O serviço de voz não encontrou a voz deste speaker (HTTP 404). Confira o Voice ID copiado em My Voices.',status,code,'voz')
        raise Refused(f'Falha no serviço de voz (HTTP {status}{" · "+code if code else ""}). Confira chave, permissões, créditos e disponibilidade do modelo.',status,code,'conta' if status==403 else 'voz')
    return response

def minimax_ok(response,key):
    data=response_ok(response,key).json()
    if data.get('base_resp',{}).get('status_code',0)!=0:
        code=data['base_resp']['status_code']
        if code in MINIMAX_TRANSIENT:raise Transient(f'MiniMax ocupado ou instável no momento (código {code}).',None,429 if code in (1002,1039) else 500)
        raise ValueError(f'MiniMax recusou a solicitação (código {code}). Confira permissões, créditos e voz/modelo selecionados.')
    return data


def retrying(call,job=None,label='Serviço de voz',*,only_rate_limit=False,delays=RETRY_DELAYS,sleep=None):
    """Executa call() repetindo falhas passageiras com espera crescente (ou a pedida pelo serviço).

    only_rate_limit: para chamadas que criam algo na conta (clonagem), repete só quando o pedido
    com certeza não foi processado: limite de uso (429) ou conexão que nem chegou a abrir.
    """
    for attempt in range(len(delays)+1):
        try:return call()
        except (Transient,requests.ConnectionError,requests.Timeout) as error:
            safe=isinstance(error,requests.ConnectTimeout) or getattr(error,'status',None)==429
            if only_rate_limit and not safe:raise
            if attempt==len(delays):
                raise ValueError(f'{error} Tentamos {attempt+1} vezes sem sucesso; tente novamente em alguns minutos.') from None
            wait=min(MAX_WAIT_S,getattr(error,'wait',None) or delays[attempt])
            if job is not None:job.step=f'{label}: nova tentativa em {wait:.0f} s ({attempt+2} de {len(delays)+1})'
            deadline=time.monotonic()+wait
            while time.monotonic()<deadline:
                if job is not None and job.cancel:raise M.Cancelled()
                (sleep or time.sleep)(min(.25,max(0,deadline-time.monotonic())))

def amostra_15s(path, pasta, job=None):
    """Usa só a referência de clonagem, sem alterar o áudio da montagem."""
    import subprocess
    duracao=T.probe(path)['duration']
    if duracao>=15:
        return Path(path)
    if not duracao or duracao<=0:
        raise ValueError('Amostra sem áudio utilizável.')
    destino=Path(pasta)/'amostra-15s.mp3'
    cmd=[M.FFMPEG,'-nostdin','-v','error','-y','-i',str(path),'-map','0:a:0','-af',
         'aresample=44100,aformat=channel_layouts=mono,aloop=loop=-1:size=661500,atrim=end_sample=661500,asetpts=N/SR/TB',
         '-t','15','-c:a','libmp3lame','-b:a','192k',str(destino)]
    if job is not None:
        M.run_proc(job,cmd)
    else:
        subprocess.run(cmd,timeout=45,check=True)
    if T.probe(destino)['duration']<14.99:
        raise ValueError('Não foi possível completar os 15 segundos da amostra.')
    return destino

def clone(provider,key,path,label,job=None):
    if provider=='elevenlabs':
        def add():
            with open(referencia,'rb') as fp:r=requests.post('https://api.elevenlabs.io/v1/voices/add',headers={'xi-api-key':key},data={'name':label,'remove_background_noise':'true'},files=[('files',(Path(path).name,fp,'audio/mpeg'))],timeout=(20,180))
            return response_ok(r,key).json()
        from tempfile import TemporaryDirectory
        with TemporaryDirectory(prefix='ripagem-voz-') as pasta:
            referencia=amostra_15s(path,pasta,job)
            data=retrying(add,job,'Clonagem',only_rate_limit=True)
        voice=data.get('voice_id')
        if not voice:raise ValueError('ElevenLabs não retornou o identificador da voz.')
        if data.get('library_voice_match'):LIBRARY_MATCH.add(voice)
        return voice,bool(data.get('requires_verification'))
    if T.probe(path)['duration']<10:raise ValueError('MiniMax exige pelo menos 10 segundos de amostra deste speaker. Use um ID de voz existente ou outro trecho.')
    headers={'Authorization':'Bearer '+key}
    def upload():
        with open(path,'rb') as fp:r=requests.post('https://api.minimax.io/v1/files/upload',headers=headers,data={'purpose':'voice_clone'},files={'file':(Path(path).name,fp,'audio/mpeg')},timeout=(20,180))
        return minimax_ok(r,key)
    fileid=retrying(upload,job,'Envio da amostra',only_rate_limit=True).get('file',{}).get('file_id')
    if not fileid:raise ValueError('MiniMax não retornou o identificador da amostra.')
    voice='DRStudio'+uuid.uuid4().hex
    retrying(lambda:minimax_ok(requests.post('https://api.minimax.io/v1/voice_clone',headers=headers,json={'file_id':fileid,'voice_id':voice,'need_noise_reduction':False,'need_volume_normalization':False},timeout=(20,180)),key),job,'Clonagem',only_rate_limit=True)
    return voice,False

ACCOUNT_CACHE={};ACCOUNT_TTL=300
LIBRARY_MATCH=set()  # clones que o ElevenLabs reconheceu como voz protegida da Voice Library


def needs_verification(voice):
    check=voice.get('voice_verification') or {}
    return bool(check.get('requires_verification') and not check.get('is_verified'))


def eleven_voices(key):
    """Todas as vozes da conta. A lista simples para de responder acima de 500 vozes: aí vai por páginas."""
    def get(path,params=None):
        return retrying(lambda:response_ok(requests.get('https://api.elevenlabs.io'+path,params=params,headers={'xi-api-key':key},timeout=(15,30)),key),None,'Lista de vozes',delays=(1,3)).json()
    try:return get('/v1/voices').get('voices') or []
    except Refused as error:
        if error.status in (401,402,403) or error.code in REFUSALS:raise
    found=[];token=None
    for _ in range(50):
        page=get('/v2/voices',{'page_size':100,**({'next_page_token':token} if token else {})})
        found+=page.get('voices') or [];token=page.get('next_page_token')
        if not page.get('has_more') or not token:break
    return found


def voice_status(provider,ids):
    """{voz: {nome, verificar}} das vozes que ainda existem na conta. Só consulta: não gasta créditos."""
    account={v['id']:v for v in account_voices(provider,refresh=True)}
    return {i:{'nome':account[i]['nome'],'verificar':bool(account[i].get('verificar'))} for i in ids if i in account}


def account_voices(provider,refresh=False):
    """Vozes da conta do serviço, para escolher pelo nome em vez de colar o ID.

    Cache curto: a lista muda pouco e a tela abre várias vezes por VSL.
    """
    if provider not in MODELS:raise ValueError('Escolha ElevenLabs ou MiniMax.')
    cached=ACCOUNT_CACHE.get(provider)
    if cached and not refresh and time.time()-cached[0]<ACCOUNT_TTL:return cached[1]
    try:key=C.key(provider)
    except RuntimeError as error:raise ValueError(str(error)) from None
    voices=[]
    if provider=='elevenlabs':
        for v in eleven_voices(key):
            if v.get('voice_id'):
                voices.append({'id':v['voice_id'],'nome':str(v.get('name') or v['voice_id']).strip()[:80],
                               'tipo':'clonada' if v.get('category') in ('cloned','professional') else 'biblioteca' if v.get('category')=='premade' else str(v.get('category') or ''),
                               'previa':v.get('preview_url') or '',
                               **({'verificar':True} if needs_verification(v) else {})})
    else:
        data=retrying(lambda:minimax_ok(requests.post('https://api.minimax.io/v1/get_voice',headers={'Authorization':'Bearer '+key},json={'voice_type':'all'},timeout=(15,30)),key),None,'Lista de vozes',delays=(1,3))
        for group,kind in (('voice_cloning','clonada'),('voice_generation','criada'),('system_voice','biblioteca')):
            for v in data.get(group) or []:
                if v.get('voice_id'):voices.append({'id':v['voice_id'],'nome':str(v.get('voice_name') or v['voice_id']).strip()[:80],'tipo':kind,'previa':''})
    order={'clonada':0,'criada':1}
    voices.sort(key=lambda v:(order.get(v['tipo'],2),v['nome'].lower()))
    ACCOUNT_CACHE[provider]=(time.time(),voices)
    return voices


def delete_created(provider,key,voice):
    if provider=='elevenlabs':r=requests.delete('https://api.elevenlabs.io/v1/voices/'+voice,headers={'xi-api-key':key},timeout=(20,60));response_ok(r,key)
    else:
        r=requests.post('https://api.minimax.io/v1/delete_voice',headers={'Authorization':'Bearer '+key},json={'voice_type':'voice_cloning','voice_id':voice},timeout=(20,60));minimax_ok(r,key)

def speech(provider,key,voice,text,model,previous='',following='',job=None):
    return retrying(lambda:_speech(provider,key,voice,text,model,previous,following),job,'Geração de voz')


def _speech(provider,key,voice,text,model,previous='',following=''):
    if provider=='elevenlabs':
        body={'text':text,'model_id':model}
        if model!='eleven_v3':body.update(previous_text=previous[-300:],next_text=following[:300])
        r=requests.post('https://api.elevenlabs.io/v1/text-to-speech/'+voice,params={'output_format':'mp3_44100_128'},headers={'xi-api-key':key},json=body,timeout=(20,180))
        return response_ok(r,key).content
    r=requests.post('https://api.minimax.io/v1/t2a_v2',headers={'Authorization':'Bearer '+key},json={'model':model,'text':text,'stream':False,'output_format':'hex','language_boost':'auto','voice_setting':{'voice_id':voice,'speed':1,'vol':1,'pitch':0},'audio_setting':{'sample_rate':32000,'bitrate':128000,'format':'mp3','channel':1}},timeout=(20,180))
    data=minimax_ok(r,key);encoded=data.get('data',{}).get('audio')
    if not encoded:raise ValueError('MiniMax não retornou áudio.')
    try:return bytes.fromhex(encoded)
    except ValueError:raise ValueError('Resposta de áudio inesperada do MiniMax.')

def selected_rows(plan,options,out=None):
    if 'row_ids' in options:
        ids=options['row_ids']
        if not isinstance(ids,list) or not ids or any(not isinstance(v,str) or not v for v in ids) or len(set(ids))!=len(ids):
            raise ValueError('Informe as frases que devem ser geradas novamente.')
        by_id={r['id']:r for r in plan['itens']}
        if any(rid not in by_id for rid in ids):raise ValueError('Uma das frases não existe mais. Atualize a lista e tente novamente.')
        if any(not by_id[rid]['aprovado'] for rid in ids):raise ValueError('Selecione e aprove o texto desta frase antes de regenerar o áudio.')
        # Pendências de outras frases não ampliam nem bloqueiam esta solicitação.
        plan=dict(plan,itens=[r for r in plan['itens'] if r['id'] in set(ids)])
    if 'row_ids' not in options and options.get('adiar_modo_uso') is True:
        eligible = [r for r in plan['itens'] if not (r.get('forma_pendente') and not r.get('forma_confirmada'))]
        if any(r['aprovado'] for r in plan['itens']) and not any(r['aprovado'] for r in eligible):
            raise ValueError('Todas as falas selecionadas precisam de revisão do modo de uso.')
        plan = dict(plan, itens=eligible)
    rows=T.approved(plan)
    if options.get('somente_pendentes'):
        rows=[r for r in rows if not r.get('audio',{}).get('fit') or r.get('audio',{}).get('texto_hash')!=T.digest([r['novo'],r['speaker']]) or r.get('audio', {}).get('modo_duracao', 'fixo') != plan.get('modo_duracao', 'fixo') or (out is not None and not (Path(out)/r['audio']['fit']).is_file())]
        if not rows:raise ValueError('Nenhuma frase precisa de geração. Os áudios prontos foram preservados.')
    return rows

def validate(out,options):
    provider=options.get('provider');model=options.get('model')
    if provider not in MODELS or model not in MODELS[provider]:raise ValueError('Serviço ou modelo inválido.')
    if not options.get('autoriza_envio'):raise ValueError('Confirme o envio das frases e o consumo de créditos do serviço selecionado.')
    try:key=C.key(provider)
    except RuntimeError as error:raise ValueError(str(error)) from None
    plan=T.load(out);rows=selected_rows(plan,options,out);mapping=options.get('voices',{})
    speakers={r['speaker'] for r in rows}
    if any(not str(mapping.get(s,'')).strip() for s in speakers):
        if not options.get('autoriza_clonagem'):raise ValueError('Confirme que tem autorização para clonar e que ouviu as amostras dos speakers.')
        if any(not mapping.get(s) and s not in plan.get('samples',{}) for s in speakers):raise ValueError('Prepare e ouça as amostras antes de clonar, ou informe um ID de voz para cada speaker.')
    for speaker,voice in mapping.items():
        if voice and not re.fullmatch(r'[A-Za-z0-9_-]{1,256}',str(voice)):raise ValueError('ID de voz inválido.')
        if voice and voice_id_problem(voice):raise ValueError(f'Speaker {speaker}: {voice_id_problem(voice)}. Cole o Voice ID copiado do serviço de voz.')
    return key

def submit(out,options):
    from . import demonstracao as DEMO
    if DEMO.is_demo(out):
        # Projeto de demonstração: falas locais, sem chave, envio ou créditos.
        return DEMO.submit_voices(out,options)
    key=validate(out,options)
    rows=selected_rows(T.load(out),options,out)
    # O segredo é capturado pela função, não colocado nos parâmetros serializados.
    snapshot=T.digest([[r['id'],r['novo'],r['speaker']] for r in rows])
    def run(job,out=out):
        if ('row_ids' in options or options.get('adiar_modo_uso') is True) and T.digest([[r['id'],r['novo'],r['speaker']] for r in selected_rows(T.load(out),options,out)])!=snapshot:
            raise ValueError('A seleção mudou enquanto aguardava na fila. Confira as falas e solicite a geração novamente.')
        T.check_generation_voices(job,out,selected_rows(T.load(out),options,out))
        return generate(job,out,options,key)
    return M.submit('vozes','Regenerar áudio de uma frase' if options.get('row_ids') else 'Gerar falas aprovadas por speaker',run,'render',dedupe_key=T.digest([str(Path(out).resolve()),options,[[r['id'],r['novo'],r['speaker']] for r in rows]]),out=str(out))

def generate(job,out,options,key):
    provider=options['provider'];model=options['model'];plan=T.load(out);rows=selected_rows(plan,options,out)
    from . import banco_vozes as BV, vozes_auto as VA
    heard={}  # (speaker da amostra, voz) -> pronta, verificar ou bloqueada, para o banco de vozes
    same=options.get('mesma_voz') or {};joined=options.get('amostras') or {}
    mapping={s:str(v).strip() for s,v in options.get('voices',{}).items()};created=[];clones={};results=[];warnings=[];blocked={}
    folder=Path(out)/'trocas'/'gerados';folder.mkdir(parents=True,exist_ok=True)
    def progress(stage,row=None):
        job.pct=len(results)/len(rows)
        job.progress={'tipo':'vozes','fase':stage,'processadas':len(results),'total':len(rows),
            'frase':next((n for n,r in enumerate(plan['itens'],1) if row and r['id']==row['id']),None),
            'speaker':row['speaker'] if row else '',
            'erros':sum('erro' in r for r in results),'reutilizadas':sum(r.get('status')=='reutilizado' for r in results)}
    progress('Preparando geração')
    try:
        for i,row in enumerate(rows):
            if job.cancel:raise M.Cancelled()
            # A assinatura segue a pronúncia (áudios antigos continuam válidos); o envio leva os valores por extenso.
            fingerprint=T.digest([row['novo'],E.pronunciation(plan,row['novo']),row['speaker'],provider,model,options.get('voices',{}).get(row['speaker'],''),bool(options.get('autofit',True))])
            spoken=E.speakable(plan,row['novo'])
            audio=row.get('audio',{})
            if not options.get('regenerar') and audio.get('assinatura')==fingerprint and audio.get('fit') and (Path(out)/audio['fit']).exists():
                results.append({'id':row['id'],'status':'reutilizado'});progress('Áudio reutilizado',row);continue
            stage = 'preparar_voz'
            already_blocked = row['speaker'] in blocked or '*' in blocked
            speaker=row['speaker'];source=VA.owner(same,speaker)
            try:
                # Recusa definitiva já vista: não gasta outra chamada que vai dar o mesmo erro.
                if '*' in blocked:raise ValueError(blocked['*'])
                if speaker in blocked:raise ValueError(blocked[speaker])
                voice=mapping.get(speaker)
                if not voice and source in blocked:raise ValueError(blocked[source])
                if not voice and mapping.get(source):
                    # Mesma pessoa de outro speaker: usa o clone dele em vez de criar mais um na conta.
                    voice=mapping[speaker]=clones[speaker]=mapping[source]
                if not voice:
                    sample=joined.get(source) or plan['samples'][source]['arquivo'];job.step='Clonando speaker '+source;progress('Criando voz do speaker',row)
                    voice,verification=clone(provider,key,Path(out)/sample,'DR Studio · Speaker '+source+' · '+job.id,job=job)
                    created.append(voice);mapping[source]=mapping[speaker]=voice;clones[source]=clones[speaker]=voice
                    if verification:
                        heard[source,voice]=BV.VERIFY
                        blocked[source]=blocked[speaker]='Esta voz exige verificação no ElevenLabs. Confira sua conta e informe o ID de uma voz verificada.'
                        raise ValueError(blocked[speaker])
                job.step=f'Gerando frase {i+1} de {len(rows)} · Speaker {speaker}';progress('Gerando áudio',row)
                # Frases selecionadas podem estar minutos distantes: não enviar vizinhos como contexto.
                stage = 'gerar_audio'
                data=speech(provider,key,voice,spoken,model,job=job)
                stage = 'encaixar_audio'
                if job.cancel:raise M.Cancelled()
                path=T.audio_path(out,row,'GERADO','.mp3');path.write_bytes(data);progress('Conferindo duração e ajustando áudio',row)
                audio=T.fit(job,out,row,path,options.get('autofit',True),trim_edges=True);audio.update(assinatura=fingerprint,provider=provider,model=model,voice_id=voice,texto_enviado=spoken,contexto_usado=False)
                T.record_audio(out,row['id'],audio,preserve_ready=True);results.append({'id':row['id'],'status':audio['status']});heard[source,voice]=BV.READY
            except M.Cancelled:raise
            except Exception as error:
                message=str(error).replace(key,'[chave omitida]')
                if isinstance(error,Refused) and error.code in VOICE_REFUSED and mapping.get(speaker):
                    heard[source,mapping[speaker]]=VOICE_REFUSED[error.code]
                if isinstance(error,Refused) and not already_blocked:
                    if error.scope=='conta':blocked['*']=message
                    else:
                        blocked[speaker]=message
                        if not options.get('voices',{}).get(speaker):blocked[source]=message
                results.append({'id':row['id'],'speaker':row['speaker'],'erro':message})
                if not already_blocked:
                    from . import relatorio_ripagem as report
                    report.record_voice_failure(out, row, spoken, provider, model, stage, message)
            progress('Frase processada',row)
            job.result={'resultados':results,'avisos':warnings}
    finally:
        progress('Finalizando vozes')
        if options.get('excluir_clones'):
            for voice in created:
                try:delete_created(provider,key,voice)
                except Exception:warnings.append('Não foi possível excluir um clone criado nesta geração. Confira a lista de vozes na sua conta: '+voice)
        for (speaker,voice),situation in heard.items():
            if options.get('excluir_clones') and voice in created:continue
            if situation!=BV.READY:BV.refused(provider,voice,situation)
            sample=joined.get(speaker) or (plan.get('samples') or {}).get(speaker,{}).get('arquivo')
            if situation and sample and (situation==BV.READY or voice in created):
                BV.remember(out,provider,voice,sample,speaker,situation,'clonada' if voice in created else 'escolhida',library=voice in LIBRARY_MATCH)
        if created and not options.get('excluir_clones'):warnings.append('Clones criados nesta geração foram mantidos na sua conta: '+', '.join(created))
    job.step='Geração concluída — ouça e aprove os áudios' if not any('erro' in r for r in results) else 'Geração encerrada com frases pendentes — confira os erros'
    progress('Concluído' if not any('erro' in r for r in results) else 'Concluído com pendências')
    return {'resultados':results,'avisos':warnings,'vozes_criadas':clones,'cobranca':'As gerações usam créditos da conta; novas tentativas podem ser cobradas.'}


def sample(out,options):
    provider=options.get('provider');model=options.get('model');voice=str(options.get('voice','')).strip()
    if provider not in MODELS or model not in MODELS[provider]:raise ValueError('Escolha serviço e modelo válidos.')
    if not options.get('autoriza_envio'):raise ValueError('Autorize o consumo de créditos para gerar a amostra.')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,256}',voice):raise ValueError('Informe um ID de voz existente para o teste de pronúncia.')
    plan=T.load(out);text=str(options.get('texto','')).strip() or plan['produto_novo']
    if len(text)>250:raise ValueError('A amostra deve ter até 250 caracteres.')
    spoken=E.speakable(plan,text)
    try:key=C.key(provider)
    except RuntimeError as error:raise ValueError(str(error)) from None
    def run(job):
        target=Path(out)/'trocas'/'amostras'/('PRONUNCIA_'+uuid.uuid4().hex[:8]+'.mp3');target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(speech(provider,key,voice,spoken,model,job=job))
        with T.LOCK:
            current=T.load(out);current['voz_teste']={'arquivo':str(target.relative_to(out)),'texto':text,'texto_enviado':spoken,'provider':provider,'voice_id':voice};T.write(T.plan_path(out),current)
        job.step='Amostra pronta — ouça antes de gerar o lote';return {'arquivo':str(target.relative_to(out))}
    return M.submit('pronuncia','Testar pronúncia com créditos',run,'render')
