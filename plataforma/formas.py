"""Local suggestions for product-form changes. Never invent doses or instructions."""
import re

from . import formas_sinais as signals

FORMS={
 'spray':{'en':('spray','sprays'),'pt':('spray','sprays'),'es':('spray','sprays'),'pattern':r'sprays?|aeross[oó]is|aerossol|aerosoles?|borrifadas?|pulveriza[çc][oõ]es'},
 'patch':{'en':('patch','patches'),'pt':('adesivo','adesivos'),'es':('parche','parches'),'pattern':r'patch(?:es)?|adesivos?|parches?'},
 'dropper':{'en':('dropper','droppers'),'pt':('conta-gotas','conta-gotas'),'es':('gotero','goteros'),'pattern':r'droppers?|drops?|conta(?:\s*-\s*|\s+)?gotas|gotas?|goteros?'},
 'capsule':{'en':('capsule','capsules'),'pt':('cápsula','cápsulas'),'es':('cápsula','cápsulas'),'pattern':r'capsules?|c[áa]psulas?|pills?|tablets?|comprimidos?|pastillas?|soft[- ]?gels?|caplets?'},
 'powder':{'en':('powder','powder'),'pt':('pó','pó'),'es':('polvo','polvo'),'pattern':r'powders?|p[óo]|polvo'},
 'gummy':{'en':('gummy','gummies'),'pt':('goma','gomas'),'es':('gomita','gomitas'),'pattern':r'gumm(?:y|ies)|gomas?|gomitas?'},
 'liquid':{'en':('liquid','liquid'),'pt':('líquido','líquido'),'es':('líquido','líquido'),'pattern':r'liquids?|l[íi]quidos?'},
}

def normalize(config):
    c=config or {}
    if not c.get('ativo'):return {'ativo':False}
    source,target=c.get('origem'),c.get('destino')
    if source not in FORMS or target not in FORMS:raise ValueError('Escolha a forma original e a nova forma do produto.')
    if source==target:raise ValueError('A forma de origem e a de destino precisam ser diferentes.')
    before=str(c.get('uso_original','')).strip();after=str(c.get('uso_novo','')).strip()
    if before and not after:raise ValueError('Informe a instrução correta do produto novo.')
    if max(len(before),len(after))>1000:raise ValueError('Instrução de uso: máximo de 1000 caracteres.')
    route=str(c.get('via_uso','')).strip()
    if route not in ('','oral','ingerir','sublingual','cutanea'):raise ValueError('Escolha uma via de uso válida.')
    if route and ((target=='patch' and route!='cutanea') or (target not in ('patch','spray') and route=='cutanea')):raise ValueError('Confira a via de uso da forma selecionada.')
    description=str(c.get('descricao_nova','')).strip()
    if len(description)>2000:raise ValueError('Descrição confirmada: máximo de 2000 caracteres.')
    # Dados da ficha do produto novo; só entram na configuração quando preenchidos.
    extra={}
    for key,label in (('embalagem','Conteúdo da embalagem'),('sabor','Sabor e textura')):
        value=str(c.get(key,'')).strip()
        if len(value)>300:raise ValueError(label+': máximo de 300 caracteres.')
        if value:extra[key]=value
    advantages=c.get('vantagens') or []
    if isinstance(advantages,str):advantages=advantages.splitlines()
    if not isinstance(advantages,list):raise ValueError('Vantagens confirmadas: informe uma frase por linha.')
    advantages=[str(a).strip() for a in advantages if str(a).strip()]
    if len(advantages)>20 or any(len(a)>500 for a in advantages):raise ValueError('Vantagens confirmadas: até 20 frases de no máximo 500 caracteres.')
    rival=str(c.get('rival') or '').strip()
    if rival and (rival not in FORMS or rival==target):raise ValueError('A forma criticada no lugar da nova precisa ser outra forma válida.')
    return {'ativo':True,'origem':source,'destino':target,'uso_original':before,'uso_novo':after,'descricao_nova':description,**({'via_uso':route} if route else {}),**({'vantagens':advantages} if advantages else {}),**({'rival':rival} if rival else {}),**extra}

FORM_PATTERNS={name:re.compile(r'(?<!\w)(?:'+form['pattern']+r')(?!\w)',re.I) for name,form in FORMS.items()}

def pattern(config):return FORM_PATTERNS[config['origem']]
def source_label(text,config):return pattern(config).search(signals.product_text(text,config['origem']))


def language(text,word,hint=''):
    # Contexto da frase resolve nomes compartilhados (cápsula, líquido, goma).
    if re.search(r'\b(?:producto|presentaci[oó]n|nuestr[oa]s?|contienen|contiene|es|son|nuev[oa]s?|la|las)\b',text,re.I):return 'es'
    if re.search(r'\b(?:produto|apresenta[çc][aã]o|noss[oa]s?|cont[eéê]m|chegou|você|seu|sua|seus|suas|é|nov[oa]s?|s[aã]o|est[aã]o|com|uma|um)\b',text,re.I):return 'pt'
    if hint in ('en','pt','es'):return hint
    if re.search(r'\b(?:el|los|una|parche|parches|gotero|goteros|gomita|gomitas|polvo|pastillas?)\b',text,re.I):return 'es'
    if re.search(r'\b(?:aplique|tome|adesivos?|gotas?|c[áa]psulas?|comprimidos?|pó|l[íi]quido|gomas?)\b',text,re.I) and not re.fullmatch(r'capsules?',word,re.I):return 'pt'
    return 'en'
SKIN_ROUTE=re.compile(r'\b(?:transdermal|transd[eé]rmic[oa]s?|(?:through|via|on|onto) (?:the|your|my|our) skin|pela pele|atrav[eé]s da pele|sobre a pele|na (?:sua )?pele|a trav[eé]s de la piel|en la piel)\b',re.I)
SUBLINGUAL = r'(?:under|beneath) (?:the|your|my) tongue|(?:debaixo|embaixo) da l[íi]ngua|sob a l[íi]ngua|debajo de (?:la|tu) lengua|sublingual'
SUBLINGUAL_ROUTE = re.compile(r'\b(?:'+SUBLINGUAL+r')\b', re.I)
# Ações e referências que identificam a forma mesmo quando o nome foi omitido.
# Verbos genéricos (usar, tomar, agitar) continuam exigindo contexto próximo.
USAGE = {form: re.compile(r'\b(?:'+cue+r')\b', re.I) for form, cue in {
    'spray': r'(?:press|prime|depress) (?:the |your )?(?:pump|nozzle|actuator)|'
             r'(?:pressione|pressionar|presiona|presione) (?:a |la |el )?(?:v[aá]lvula|bomba|boquilla)|'
             r'(?:aim|point) (?:the )?nozzle|(?:one|two|\d+) (?:puffs?|actuations?) (?:into|in) (?:the|your) mouth|'
             r'(?:borrife|borrifar|pulverize|pulverizar|roc[ií]a(?:lo)?|pulveriza|spritz)\s+(?:it|them|into|on|na|no|en|diretamente|uma|duas|dos|una|\d+)',
    'patch': r'(?:peel|peeling) (?:off |away )?(?:the |its )?(?:protective |plastic |adhesive )?(?:backing|liner)|'
             r'(?:remova|retire|retira|quita) (?:o |a |el |la )?(?:pel[ií]cula|prote[çc][aã]o|protecci[oó]n) (?:protetora|protectora|adesiva|adhesiva)|'
             r'(?:apply|applied|applying|stick|wear)\b[^.!?]{0,55}\b(?:your|the) (?:skin|shoulder|upper arm|wrist)|'
             r'(?:leave|keep) (?:it|them) on (?:for|overnight|all day)|wear (?:it|them) (?:overnight|all day)|wearing (?:it|them)|'
             r'(?:aplique|cole|aplica|apl[ií]cal[oa]|pega)\b[^.!?]{0,45}\b(?:pele|piel)|'
             r'(?:press|pressione|presiona)\b[^.!?]{0,35}\b(?:adhesive side|lado adesivo|lado adhesivo)',
    'dropper': SUBLINGUAL+r'|(?:squeeze|press) (?:the )?(?:rubber )?(?:bulb|pipette)|'
               r'(?:aperte|aprieta|apretar) (?:a |la |el )?(?:pipeta|pera de goma)|'
               r'(?:draw|pull) (?:it|the liquid) (?:up )?into (?:the )?pipette|fill (?:the )?pipette',
    'capsule': r'(?:swallow|swallowed) (?:it |them )?whole|(?:engula|engolir) (?:sem mastigar|inteir[oa]s?)|'
               r'(?:traga|tr[aá]gala|tragar) (?:sin masticar|enter[oa]s?)|'
               r'(?:take|tome|tomar) (?:one|two|three|um|uma|dois|duas|\d+) (?:a day|daily|per day|por dia|ao dia)|'
               r'(?:swallow|engula|engolir|tr[aá]gala|traga) (?:it |them )?(?:with (?:a (?:full )?glass of )?water|com (?:um copo de )?[aá]gua|con (?:un vaso de )?agua)',
    'powder': r'(?:mix|dissolve|stir) (?:it |this )?(?:in|into|with) (?:a glass of |your )?water|'
              r'(?:misture|dissolva) (?:isso )?(?:em|na|com) (?:um copo de )?[aá]gua|'
              r'(?:mezcla|disu[eé]lve(?:l[oa]s?)?) (?:en|con) (?:un vaso de )?agua|'
              r'(?:mix|stir|add|dissolve) [^.!?]{0,30}\b(?:into|to|in) (?:your |the |a )?(?:morning )?(?:coffee|smoothie|milk|juice|shake)|'
              r'stir (?:it )?until (?:it )?dissolves|(?:level|heaping) scoops?|medida rasa|medida colmada|'
              r'(?:misture|mexa) at[eé] dissolver|(?:mezcla|remueve) hasta que se disuelva',
    'gummy': r'(?:chew|chewed) (?:it |them )?(?:thoroughly|slowly|before swallowing)|'
             r'(?:mastigue|mastigar) (?:lentamente|bem|antes de engolir)|chew (?:it |them )?like candy|'
             r'(?:mastica|mast[ií]ca(?:l[oa]s?)?) (?:despacio|lentamente|bien|antes de tragar)',
    'liquid': r'(?:pour|measure) (?:it |the dose )?(?:into|in|with|using) (?:the |a )?(?:measuring cup|measuring cap|dosing cup)|'
              r'(?:me[çc]a|coloque|despeje) (?:a dose )?(?:com|no|na) (?:o |a )?(?:copo dosador|tampa dosadora)|'
              r'(?:mide|vierte) (?:la dosis )?(?:en|con) (?:el |la )?(?:vaso dosificador|tapa dosificadora)|'
              r'(?:drops?|gotas?) (?:into|to|in|em|no) (?:a |um )?(?:glass|copo) (?:of|de) (?:water|[áa]gua|juice|suco)|'
              r'(?:drink|sip) (?:it |them )?slowly|beba aos poucos|b[eé]belo (?:despacio|lentamente)|'
              r'(?:fill|encha|llena) (?:the |o |el )?(?:measuring cap|copo dosador|vaso dosificador)',
}.items()}


def implicit_usage(text, config):
    source = config['origem']
    probe = ' '.join(signals.product_text(text,source).split())
    return bool(USAGE[source].search(probe) or source == 'patch' and SKIN_ROUTE.search(probe))


def usage_across_period(left, right, form):
    """Reconhece uma expressão de uso que começa antes e termina depois do ponto."""
    if not left.endswith('.') or left.endswith('...'):
        return False
    prefix = signals.surface(left[:-1]).rstrip()
    probe = signals.product_text(prefix+' '+right,form)
    return any(m.start()<len(prefix)<m.end() for m in USAGE[form].finditer(probe))


def confirmed_evidence(text, config):
    """Texto livre e fatos confirmados, mantendo apenas termos inteiros e ignorando caixa/espaços."""
    remaining = ' '.join(text.casefold().split())
    confirmed = [' '.join(config.get(key, '').casefold().split()).strip(' .!?')
                 for key in ('uso_novo', 'descricao_nova')]
    for value in sorted(filter(None, confirmed), key=len, reverse=True):
        remaining = re.sub(r'(?<!\w)'+re.escape(value)+r'(?!\w)', ' ', remaining)
    return remaining


DENIAL = (r'(?:\b(?:no|without|sem|sin)\s+(?:(?:any|more|nenhum[as]?|ningun[ao]s?)\s+)?|'
          r'\b(?:no need to|do not|don[\'’]t|does not|not|never|n[aã]o|nunca|no)\s+(?:ever\s+)?'
          r'(?:(?:use|take|swallow|wear|apply|drink|need|uses|takes|wears|usar|use|tome|tomar|aplique|vestir|toma|usa)\s+)?)')
ARTICLE = r'(?:(?:a|an|the|any|your|my|um|uma|o|a|as|os|el|la|los|las|un|una)\s+)?'
NEGATED_ACTION = re.compile(r'\b(?:do not|don[\'’]t|never|n[aã]o|nunca|no)\s+(?:ever\s+)?$', re.I)


def negated_confirmation(text,config):
    probe = ' '.join(signals.surface(text).casefold().split())
    use = ' '.join(signals.surface(config.get('uso_novo','')).casefold().split()).strip(' .!?')
    if not use:
        return False
    return any(NEGATED_ACTION.search(probe[:m.start()])
               for m in re.finditer(r'(?<!\w)'+re.escape(use)+r'(?!\w)',probe))
# Evidência específica da conversão adesivo → cápsula.
PATCH_RESIDUE = re.compile(
    r'\b(?:synthetic skin|skin heat|(?:heat|warmth) (?:of|from) (?:the|your) skin|skin model|'
    r'itch(?:y|iness|ing|es)?|skin irritation|oxidi[sz]\w*[^.!?]{0,85}\bskin|'
    r'(?:skip|bypass|avoid)\w*[^.!?]{0,45}\b(?:stomach|digestive system)|'
    r'(?:stomach(?: acid)?|digestive system)[^.!?]{0,65}\b(?:destroy|break down|degrad|neutraliz)\w*|'
    r'(?:destroy|degrad)\w*[^.!?]{0,60}\b(?:in|by) (?:the|your) stomach|'
    r'(?:put on|wear|peel off|stick on|apply)\s+(?:(?:a|the|your|those|these|first|one)\s+){0,3}(?:capsules?|pills?)|'
    r'pele sint[eé]tica|calor da pele|coceira|irrita[çc][aã]o na pele|'
    r'(?:pula|evita|ignora)\w*[^.!?]{0,30}\best[oô]mago|est[oô]mago[^.!?]{0,45}\bdestr[oó]\w*|'
    r'piel sint[eé]tica|calor de la piel|picaz[oó]n)\b', re.I)
PATCH_SKIN_CLAIM = re.compile(
    r'\b(?:synthetic skin|(?:heat|warmth) (?:of|from) (?:the|your) skin|skin heat|'
    r'pele sint[eé]tica|calor da pele|piel sint[eé]tica|calor de la piel)\b', re.I)
UNRELATED_OBJECT = re.compile(r'\b(?:bikinis?|swimsuits?|bathing suits?|biqu[ií]nis?|mai[oô]s?|trajes? de ba[ñn]o)\b', re.I)
BOX = re.compile(r'\b(?:boxes|box|caixas?|cajas?)\b', re.I)
OFFER = re.compile(
    r'[$€£]|\b(?:per box|por caixa|por caja|sealed box|caixa lacrada|caja sellada|'
    r'buy|order|purchase|kit|bundle|offer|shipping|delivery|refund|money.back|checkout|cost|price|'
    r'compr[ae]|pedido|oferta|frete|envio|entrega|reembolso|pre[çc]o|precio)\b', re.I)
UNRELATED_BOX = re.compile(
    r'\b(?:check(?:box|\s+(?:(?:this|the|a)\s+)?box)|tick\s+(?:the |a )?box|'
    r'think(?:ing)? outside the box|(?:inbox|mailbox|box office)|(?:box|boxes) of (?:chocolates?|cereal|tissues)|'
    r'caixa de (?:correio|sele[çc][aã]o|entrada)|caja de (?:correo|selecci[oó]n))\b', re.I)


def patch_to_capsule(config):
    return config.get('origem') == 'patch' and config.get('destino') == 'capsule'


def patch_residue(text, config):
    return config.get('origem')=='patch' and bool(
        PATCH_SKIN_CLAIM.search(text) or patch_to_capsule(config) and PATCH_RESIDUE.search(text))


def packaging(text, config, *, offer_context=False):
    if not patch_to_capsule(config) or UNRELATED_BOX.search(text):
        return text
    if not (offer_context or OFFER.search(text)):
        return text
    replacements = {'box':'bottle', 'boxes':'bottles', 'caixa':'frasco', 'caixas':'frascos',
                    'caja':'frasco', 'cajas':'frascos'}
    def replace(match):
        word = match[0]
        new = replacements[word.lower()]
        return new.upper() if word.isupper() else new.capitalize() if word.istitle() else new
    changed = BOX.sub(replace, text)
    if changed != text:
        changed = re.sub(r'\b(a|uma|da|na|las|la)\s+(?=frasco(?:s)?\b)',
                         lambda m: {'a':'o','uma':'um','da':'do','na':'no','las':'los','la':'el'}[m[1].lower()]+' ',
                         changed, flags=re.I)
        changed = re.sub(r'\b(frascos?)\s+(lacradas?|selladas?)\b',
                         lambda m: m[1]+' '+re.sub(r'a(s?)$',r'o\1',m[2]), changed, flags=re.I)
    return changed


BROKEN_TRANSCRIPT = re.compile(r'\b(?:take|took|taken)\s+(?:the\s+)?capsules?\s*[,;]\s*the\s+show\b', re.I)
MONEY = re.compile(r'(?:US\$|R\$|[$€£])\s*\d[\d.,]*|\b\d[\d.,]*\s*(?:dollars?|d[oó]lares?|euros?|reais)\b', re.I)
PACK_QTY = re.compile(r'\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten|twelve)\s*[- ]\s*(?:box(?:es)?|bottles?|frascos?)\b', re.I)
QTY_WORDS = {name:str(number) for number,name in enumerate(
    ('','one','two','three','four','five','six','seven','eight','nine','ten'),0) if name} | {'twelve':'12'}


def _without_old_rivals(text,config):
    from . import papeis as P
    for mention in reversed(P.analyze(text,learned=False)):
        if mention['forma']==config['origem'] and mention['papel']=='rival':
            a,b=mention['inicio'],mention['fim']
            text=text[:a]+' '*(b-a)+text[b:]
    return text


def rewrite_issue(original, revised, config, *, current=None, offer_context=False):
    route = config.get('via_uso')
    if (patch_residue(revised,config) or SKIN_ROUTE.search(revised) and route in ('oral','ingerir','sublingual')
            or SUBLINGUAL_ROUTE.search(revised) and route in ('ingerir','cutanea')):
        return 'A fala ainda contém instrução ou mecanismo incompatível com a forma nova.'
    unconfirmed = confirmed_evidence(revised, config)
    method = SUBLINGUAL_ROUTE.sub(' ', unconfirmed) if route=='sublingual' else unconfirmed
    if route=='cutanea' and config['origem']=='patch':
        method = SKIN_ROUTE.sub(' ', method)
    parts = re.split(r'(?<=\.)\s+', method.strip())
    residual = any(usage_across_period(left,right,config['origem']) for left,right in zip(parts,parts[1:]))
    if source_label(_without_old_rivals(unconfirmed,config),config) or implicit_usage(method, config) or residual or contradiction(unconfirmed, config) or negated_confirmation(revised,config):
        return 'Ainda há modo de uso original ou contradição com a forma nova na fala.'
    if DOSE.search(unconfirmed) or signals.TIMING.search(unconfirmed):
        return 'Há dose, frequência ou duração fora da orientação confirmada. Use a instrução confirmada do produto novo ou retire esse detalhe.'
    if SPECIFIC_CLAIM.search(unconfirmed):
        return 'A fala atribui ao produto novo absorção, liberação ou outro mecanismo sem descrição confirmada.'
    if any(implicit_usage(method,{'origem':form}) for form in FORMS):
        return 'A fala inclui um procedimento sem orientação confirmada para o produto novo.'
    if BROKEN_TRANSCRIPT.search(revised):
        return 'O texto está truncado ou incoerente. Ouça a fala original e corrija a transcrição.'
    original_objects = {match[0].casefold() for match in UNRELATED_OBJECT.finditer(original)}
    if original_objects and not original_objects <= {match[0].casefold() for match in UNRELATED_OBJECT.finditer(revised)}:
        return 'A adaptação alterou um objeto da cena que não pertence ao produto.'
    if packaging(revised,config,offer_context=offer_context)!=revised:
        return 'Ainda há referência à caixa na oferta.'
    reference = current if current is not None else original
    if OFFER.search(reference) or offer_context:
        amounts = lambda value: sorted(re.sub(r'\s+','',m[0]).casefold() for m in MONEY.finditer(value))
        quantities = lambda value: sorted(QTY_WORDS.get(q.casefold(),q) for q in PACK_QTY.findall(value))
        if amounts(reference)!=amounts(revised) or quantities(reference)!=quantities(revised):
            return 'A adaptação alterou valores ou quantidades da oferta já configurada.'
    return ''


def denies_form(text,form):
    return bool(FORM_DENIAL[form].search(signals.product_text(text,form)))


FORM_DENIAL = {form:re.compile(DENIAL+ARTICLE+r'(?:'+value['pattern']+r')(?!\w)', re.I)
               for form,value in FORMS.items()}


def contradiction(text,config):
    return denies_form(text,config['destino'])

def match(text,config):
    label = source_label(text,config)
    if UNRELATED_OBJECT.search(text) and not label:
        return False
    return bool(patch_residue(text,config) or packaging(text,config)!=text or contradiction(text,config)
                or label or implicit_usage(text,config)
                or (config.get('uso_original') and config['uso_original'].casefold() in text.casefold()))

def lexical(text,config,*,lang_hint='',keep_take=False):
    if not config.get('ativo') or not source_label(text,config):return text,[]
    notes=[];original=signals.surface(text)
    locations={m.span() for m in pattern(config).finditer(signals.product_text(original,config['origem']))}
    def replace(m):
        word=m[0]
        if m.span() not in locations:return word
        lang=language(original,word,lang_hint)
        plural=bool(re.fullmatch(r'patches|adesivos|parches|droppers|drops|gotas|goteros|capsules|c[áa]psulas|pills|tablets|comprimidos|pastillas|soft[- ]?gels|caplets|gummies|gomas|gomitas|sprays|aerossóis|aerosoles|borrifadas|pulverizações',word,re.I))
        if word.casefold().startswith('conta'):plural=bool(re.search(r'\b(?:os|esses|estes|aqueles|v[aá]rios|dois|tr[eê]s|seis)\s*$',original[:m.start()],re.I))
        value=FORMS[config['destino']][lang][int(plural)]
        return value.upper() if word.isupper() else value[0].upper()+value[1:] if word[0].isupper() else value
    text=pattern(config).sub(replace,original)
    # Common topical wording can be generalized without inventing oral dosage.
    if config['origem']=='patch' and config['destino']!='patch':
        text=re.sub(r'\b(?:apply|wear|stick|put on)\b(?=\s+(?:it|them)\b)','use',text,flags=re.I)
        text=re.sub(r'\b(apply|wear|stick|put on)\b(?=\s+(?:(?:a|an|the|your|this|one|single)\s+)?(?:dropper|capsule|powder|gummy|liquid))','use',text,flags=re.I)
        text=re.sub(r'\s+(?:directly\s+)?(?:on|to|onto)\s+(?:your|the)\s+skin\b','',text,flags=re.I)
        text=re.sub(r'\b(?:aplique|cole|vista)\b(?=\s+(?:(?:o|a|seu|sua|um|uma)\s+)?(?:conta-gotas|cápsula|pó|goma|líquido))','use',text,flags=re.I)
        text=re.sub(r'\s+(?:diretamente\s+)?(?:na|sobre a)\s+(?:sua\s+)?pele\b','',text,flags=re.I)
    target=FORMS[config['destino']]
    en='|'.join(re.escape(w) for w in set(target['en']))
    pt='|'.join(re.escape(w) for w in set(target['pt']))
    text=re.sub(r'\b(?:'+('' if keep_take else 'take|')+r'swallow|drink|apply|wear|mix)\b(?=\s+(?:(?:a|an|the|your|this|one|single|two|three)\s+)?(?:'+en+r')\b)','use',text,flags=re.I)
    text=re.sub(r'\ban\s+(?=(?:'+en+r')\b)','a ',text,flags=re.I)
    if config['destino'] in ('powder','liquid'):text=re.sub(r'\ba\s+(?=(?:'+en+r')\b)','the ',text,flags=re.I)
    first=source_label(original,config);lang=language(original,first[0],lang_hint)
    gender={'pt':{'o':'a','os':'as','um':'uma','uns':'umas','seu':'sua','seus':'suas','este':'esta','estes':'estas','esse':'essa','esses':'essas'},'es':{'el':'la','los':'las','un':'una','unos':'unas','este':'esta','estos':'estas','ese':'esa','esos':'esas'}}
    if lang in gender:
        pairs=gender[lang] if config['destino'] in ('capsule','gummy') else {v:k for k,v in gender[lang].items()}
        noun='|'.join(re.escape(w) for w in set(target[lang]))
        for before,after in pairs.items():text=re.sub(r'\b'+before+r'(?=\s+(?:'+noun+r')\b)',lambda m:after.upper() if m[0].isupper() and len(m[0])>1 else after.capitalize() if m[0][0].isupper() else after,text,flags=re.I)
    if original and original[0].isupper() and text:text=text[0].upper()+text[1:]
    if text!=original:notes.append('Conferir a frase adaptada e a forma de uso do produto novo.')
    if re.search(r'\b(?:\d+|one|two|three|six|daily|day|hours?|mg|ml|dose|doses|dia|vezes|meses|months?)\b',original,re.I):notes.append('Quantidade, frequência ou duração presentes: confira com a instrução real do novo produto; nenhuma dose foi calculada.')
    if re.search(r'\b(?:transdermal|skin|pele|sublingual|swallow|engolir|dissolv\w*|mix|mistur\w*|absorp\w*)\b',text,re.I):notes.append('Há referência a aplicação, absorção ou mecanismo que precisa de revisão manual.')
    return text,list(dict.fromkeys(notes))

# Instruções e mecanismos exigem reescrita da frase, não troca isolada de substantivo.
INSTRUCTIONS={
 'spray':r'\bpress (?:the )?pump\b|\bspray\s+(?:it|them|the|your|once|twice|directly|into|on)\b|\b(?:spraying|sprayed|spritz|pump|pumps|shake|shaking|borrife|borrifar|pulverize|pulverizar|agite|agitar|roc[ií]a(?:lo)?|pulveriza)\b',
 'patch':r'\b(?:apply|applying|applied|wear|wearing|worn|stick|sticking|stuck|peel|peeling|peeled|remove|removing|removed|replace|replacing|replaced|put\s+(?:it|them|on)|aplique|aplicar|cole|cola|colar|retire|retirar|troque|trocar|pegue|coloque|colocar|aplica|aplicar|ponte|retira)\b|\b(?:on|onto|to)\s+(?:your|the)\s+skin\b|\b(?:na|sobre a|en la)\s+(?:sua\s+)?(?:pele|piel)\b',
 'dropper':r'\b(?:drops?\s+(?:under|on|into)\s+(?:(?:the|your|a)\s+)?(?:tongue|mouth|water|glass|drink|juice|coffee|tea)|drip|dripping|dripped|put|coloque|administered|take|taking|taken|use|using|used|shake|shaking|shaken|tome|tomar|pingue|pingar|agite|agitar|use|usar|toma|tomar|ag[ií]ta(?:l[oa]s?)?)\b|under (?:the|your) tongue|(?:debaixo|embaixo) da l[íi]ngua|sublingual',
 'capsule':r'\b(?:take|taking|taken|swallow|swallowing|swallowed|tome|tomar|engula|engolir|toma|tr[aá]ga(?:l[oa]s?)?|tragar)\b',
 'powder':r'\b(?:mix|mixing|mixed|dissolve|dissolving|dissolved|stir|stirring|stirred|scoop|scoops|misture|misturar|dissolva|dissolver|beba|beber|mezcla|mezclar|disu[eé]lve(?:l[oa]s?)?)\b',
 'gummy':r'\b(?:take|taking|taken|chew|chewing|chewed|tome|tomar|mastigue|mastigar|mast[ií]ca(?:l[oa]s?)?|masticar)\b',
 'liquid':r'\b(?:take|taking|drink|drinking|mix|mixing|tome|tomar|beba|beber|misture|misturar|b[eé]be(?:l[oa]s?)?|beber|mezcla)\b',
}
MECHANISM=re.compile(r'\b(?:transdermal|transdérmic[oa]|transdermic[oa]|absorp\w*|absor[çc][aã]o|absorb\w*|bloodstream|corrente sangu[ií]nea|torrente sangu[ií]neo|bypass\w*|digestive|digestivo|skin|pele|piel|wearable|gelatin|gelatina|waterproof|imperme[aá]vel|adhesive|adhesiv[oa]|(?:camada|tecnologia|material)\s+adesiv[oa]|nicotine|nicotina|hormone|horm[oô]nio|stomach|est[oô]mago|sublingual|layers?.{0,45}(?:dissolv|releas)|releas\w*.{0,60}(?:throughout the day|different times|all day)|camadas?.{0,45}(?:dissolv|libera)|slow.release|release.{0,25}hours|libera.{0,25}horas)\b',re.I)
SPECIFIC_CLAIM = re.compile(
    r'\b(?:absorp\w*|absorb\w*|absor[çc][aã]o|nanograms?|multi.layer|bloodstream|corrente sangu[ií]nea|'
    r'torrente sangu[ií]neo|(?:continuous|prolonged|sustained|slow|timed)[ -]release|'
    r'layers?[^.!?]{0,45}(?:dissolv|releas)\w*|releas\w*[^.!?]{0,70}(?:hours?|throughout the day|all day))\b', re.I)
QUANTITY = (r'(?:\d+(?:[.,/]\d+)?|[¼½¾]|half(?:\s+an?)?|meia?|medi[oa]|one|two|three|four|five|six|seven|eight|nine|ten|'
            r'um|uma|dois|duas|tr[eê]s|un|una|dos|tres)')
UNIT = (r'(?:mcg|[µμ]g|mg|ml|hours?|horas?|times?|vez(?:es)?|drops?|gotas?|pills?|tablets?|comprimidos?|pastillas?|'
        r'capsules?|c[aá]psulas?|soft[- ]?gels?|caplets?|patch(?:es)?|adesivos?|parches?|gumm(?:y|ies)|gomitas?|gomas?|'
        r'scoops?|sprays?|puffs?|actuations?|pumps?|borrifadas?|pulveriza[çc][oõ]es)')
DOSE = re.compile(
    r'(?<!\w)(?:'+QUANTITY+r'\s*[-‐–]?\s*(?:(?:quick|small|tiny|little|easy|simple|short|full|big|large|single|pequen[oa]s?|r[aá]pid[oa]s?|simples)\s+){0,2}'+UNIT+r'|\d+\s*[x×]\s*(?:/\s*)?(?:a[o l]?\s+)?(?:d[ií]a|day|week|semana)|'
    r'once(?!\s+(?:and\s+for\s+all|upon a time)\b)|twice|daily(?!\s+routine\b)|per (?:day|week)|'
    r'(?:every|each) (?:day|morning|night|evening)|por d[ií]a|ao dia|todos (?:os|los) d[ií]as|cada d[ií]a|al d[ií]a|24.hour)\b', re.I)
# Continuações de uma instrução (só contam ao lado de uma frase de modo de uso já captada).
FOLLOWUP={
 'spray':r'\b(?:press (?:the )?pump|into (?:the|your) mouth|hold (?:it|the spray)|agite|borrife|pulverize|presione|roc[ií]a)\b',
 'dropper':r'\b(?:swallow\w*|hold (?:it|them|the (?:liquid|drops?))|wait\s+\w+\s+(?:seconds?|minutes?)|segure|engula|espere\s+\w+\s+segundos?|trague)\b',
 'patch':r'\b(?:sticks?|stays? (?:on|put)|leave (?:it|them) on|keep (?:it|them) on|(?:in|during) the shower|remove (?:it|them)|take (?:it|them) off|after \w+ hours|deixe (?:o|os) adesivos?|no banho|retire (?:o|os)|tire (?:o|os))\b',
 'capsule':r'\b(?:with (?:a |an )?(?:full )?(?:glass of )?water|with (?:a |your )?meals?|before (?:breakfast|bed|meals?)|com (?:um )?(?:copo de )?[áa]gua|com as refei[çc][õo]es|antes (?:do caf[ée]|de dormir))\b',
 'powder':r'\b(?:scoops?|glass of water|shake (?:it|well)|stir|copo de [áa]gua|agite|mexa)\b',
 'gummy':r'\b(?:chew\w*|mastigue)\b',
 'liquid':r'\b(?:sip|drink (?:it|them)|beba|tome (?:um )?gole)\b',
}
GENERIC_FOLLOW = re.compile(
    r'^(?:(?:and|then|just|only|depois|apenas|luego|solo)\s+)*'
    r'(?:do (?:this|it)|repeat (?:this|it)|(?:every|each) (?:morning|night|evening|day)|before (?:bed|sleep)|'
    r'fa[çc]a isso|repita|toda (?:manh[ãa]|noite)|todo dia|todos os dias|antes de dormir|hazlo|rep[ií]telo|cada (?:d[ií]a|ma[ñn]ana|noche)|al acostarse)\b', re.I)
CHECKOUT_ACTION = re.compile(
    r'\b(?:use|using|used|appl(?:y|ied|ying)|put|usar|usando|aplique|aplicar|'
    r'coloque|colocar|utilize|utilizar|usa|aplica|introduce)\s+'
    r'(?:(?:the|this|that|our|your|a|an|o|os|as|este|esta|esse|essa|el|la|los|las|tu)\s+)?'
    r'(?:(?:secure|official|direct|special|discount|promo|promotional|coupon|'
    r'segur[oa]|oficial|diret[oa]|especial|promocional|direct[oa])\s+){0,3}'
    r'(?:links?|website|site|bot[aã]o|button|codes?|c[oó]digos?|cupo(?:m|ns)|coupons?|'
    r'enlaces?|sitio|bot[oó]n|cup[oó]n)\b|\btak(?:e|ing) advantage of\b',
    re.I,
)

def followup(text,config):
    """Frase que só continua a instrução antiga (engolir, segurar, repetir…), sem a palavra da forma."""
    text = signals.surface(text.strip())
    if OFFER.search(text) or CHECKOUT_ACTION.search(text) or UNRELATED_OBJECT.search(text) or NARRATIVE_USE.search(text):
        return False
    dose = DOSE.search(text)
    dose_fragment = dose and re.fullmatch(r'(?:(?:and|then|only|just|for|wait|por|s[oó]|apenas|solo|durante)\s+)*',text[:dose.start()],re.I)
    timing = signals.TIMING.match(text)
    cue = re.search(FOLLOWUP[config['origem']],signals.product_text(text,config['origem']),re.I)
    standalone_cue = cue and re.fullmatch(r'(?:(?:and|then|next|it|even|depois|agora|luego|incluso)\s+)*',text[:cue.start()],re.I)
    return bool(contextual_instruction(text,config) or dose_fragment or timing or GENERIC_FOLLOW.search(text) or standalone_cue)


CONTEXT_ACTION = re.compile(
    r'^(?:(?:and|then|next|simply|just|please|depois|ent[aã]o|agora|apenas|luego|despu[eé]s|solo)\s+)*'
    r'(?:(?:[\w-]+\s+){0,2}(?:it|them|isso|isto|(?:the|a|o|el|la) (?:bottle|frasco))\b|'
    r'(?:agite|ag[ií]ta(?:l[oa]s?)?) antes de usar\b|[\w-]+[.!]?$)', re.I)
NARRATIVE_USE = re.compile(
    r'\b(?:I|we|he|she|they) (?:used|applied|took|drank|wore|chewed|mixed|sprayed|swallowed)\b|'
    r'\b(?:eu|n[oó]s|ela|ele) (?:usei|apliquei|tomei|bebi|mastiguei|borrifei)\b|'
    r'\b(?:yo|ella|[eé]l) (?:us[eé]|apliqu[eé]|tom[eé]|beb[ií]|mastiqu[eé]|roci[eé])\b', re.I)


def contextual_instruction(text, config):
    text = signals.surface(text.strip())
    return bool(signals.NEAR_ACTION.match(text) and (DOSE.search(text) or signals.TIMING.search(text))
                or CONTEXT_ACTION.search(text) and instruction(text,config))

PENDING='Adaptação completa pendente: informe a instrução/descrição confirmada do produto novo ou reescreva e confirme esta frase. Não será enviada para gerar voz enquanto estiver pendente.'

PACKAGING_PENDING='Quantidade por embalagem ou duração do frasco: confirme o conteúdo do produto novo e reescreva a frase. Não será enviada para gerar voz enquanto estiver pendente.'
SENSORY_PENDING='Sabor, textura ou característica física da forma antiga: confirme se vale para o produto novo e reescreva a frase. Não será enviada para gerar voz enquanto estiver pendente.'
RESIDUE_PENDING='A frase adaptada ainda tem sinais da instrução antiga. Reescreva e confirme antes de gerar voz.'
PENDING_NOTES={PENDING,PACKAGING_PENDING,SENSORY_PENDING,RESIDUE_PENDING}
PACKAGING=re.compile(r'\b(?:bottles?|jars?|box(?:es)?|packs?|supply|frascos?|potes?|caixas?|embalage(?:m|ns)|suprimento|botes?|envases?|suministro)\b|\b\d+[- ](?:day|dias?|d[ií]as)\b',re.I)
SENSORY=re.compile(r'\b(?:tastes?|tasty|tasting|flavou?rs?|flavou?red|delicious|yummy|candy|sweet|sour|aftertaste|texture|chewy|smells?|scent|sabor(?:es|oso|osa)?|gosto|gostos[oa]|delicios[oa]s?|doce|bala|textura|cheiro|aroma|sabroso|dulce|olor)\b',re.I)

def _clean_probe(text,config):
    probe=text
    # Textos confirmados pelo usuário são a fonte de verdade e não contam como resíduo.
    for confirmed in (config.get('uso_novo'),config.get('descricao_nova')):
        if confirmed and confirmed.strip():probe=re.sub(re.escape(finish(confirmed.strip())[:-1]),' ',probe,flags=re.I)
    return CHECKOUT_ACTION.sub(' ',probe)

GENERIC_VERB=re.compile(r'(?:use|uses|using|used|usar|usa|use|usando|utilize|utilizar)',re.I)
def _hits(regex,text,config,shared=()):
    # Verbos genéricos (take, tome) também servem à forma nova: só contam quando não pertencem a ela.
    found=[]
    for m in (regex.finditer(text) if isinstance(regex,re.Pattern) else re.finditer(regex,text,re.I)):
        if GENERIC_VERB.fullmatch(m[0]) or any(other and (other.search(m[0]) if isinstance(other,re.Pattern) else re.search(other,m[0],re.I)) for other in shared):continue
        found.append(m[0])
    return found

def residue(text,config):
    """Motivos pelos quais o texto final ainda carrega o modo de uso antigo. Lista vazia = limpo."""
    if not config or not config.get('ativo') or not text:return []
    source,target=config['origem'],config['destino']
    probe=' '.join(part for part in re.split(r'(?<=[.!?])\s+',text) if not kept(part,config))
    probe=_clean_probe(probe,config);reasons=[]
    target_rules=(INSTRUCTIONS.get(target),USAGE.get(target),FOLLOWUP.get(target),r'(?<!\w)(?:'+FORMS[target]['pattern']+r')(?!\w)')
    old=[w for w in pattern(config).findall(_without_old_rivals(probe,config)) if not re.fullmatch(FORMS[target]['pattern'],w,re.I)]
    if old:reasons.append('Ainda cita a forma antiga: '+', '.join(dict.fromkeys(w.lower() for w in old))+'.')
    if config.get('uso_original') and config['uso_original'].casefold() in probe.casefold():reasons.append('Ainda contém o trecho exato da orientação antiga.')
    verbs=_hits(INSTRUCTIONS[source],instruction_probe(probe),config,target_rules)+_hits(USAGE.get(source,r'(?!)'),probe,config,target_rules)+_hits(FOLLOWUP.get(source,r'(?!)'),probe,config,target_rules)
    if verbs:reasons.append('Ainda tem instrução de uso da forma antiga: '+', '.join(dict.fromkeys(v.lower() for v in verbs))+'.')
    if source=='patch' and target not in ('patch','spray') and SKIN_ROUTE.search(probe):reasons.append('Ainda fala em aplicação pela pele.')
    # Quantidades que aparecem na instrução, descrição ou embalagem confirmadas não contam como resíduo.
    confirmed=' '.join(str(config.get(k,'')) for k in ('uso_novo','descricao_nova','embalagem')).casefold()
    tokens=set(re.findall(r'\w+',confirmed))
    def known(dose):
        if dose.casefold() in confirmed:return True
        numbers=re.findall(r'\d+(?:[.,]\d+)?|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|um|uma|dois|duas|tr[eê]s|un|una|dos|tres)\b',dose,re.I)
        return bool(numbers) and all(n.casefold() in tokens for n in numbers)
    doses=[m[0] for m in DOSE.finditer(probe) if not known(m[0])]
    if doses:reasons.append('Dose, quantidade ou frequência fora da instrução confirmada: '+', '.join(dict.fromkeys(d.lower() for d in doses))+'.')
    return reasons

def finish(text):
    value=text.strip()
    return value if not value or re.search(r'[.!?][\"\')\]]*$',value) else value+'.'

def instruction_probe(text):
    # Navegação e compra podem aparecer ao lado do modo de uso na mesma fala.
    probe=CHECKOUT_ACTION.sub(' ',text)
    probe=re.sub(r'\bput(?:ting)?\s+an\s+end\s+to\b','',probe,flags=re.I)
    probe=re.sub(r'\btake(?:s|n|ing)?\s+(?:a\s+(?:(?:closer|good|quick)\s+)?look|(?:our|your|the)\s+\w+\s+to\s+the\s+next\s+level)\b','',probe,flags=re.I)
    return re.sub(r'\b(?:a|the|our|your)\s+mix\s+of\b','',probe,flags=re.I)

def instruction(text,config):return bool(re.search(INSTRUCTIONS[config['origem']],instruction_probe(text),re.I))

def route_adaptation(text,config):
    """Rota confirmada permite mudar uma pergunta de aplicação sem inventar efeito."""
    route=config.get('via_uso');phrases={'oral':'orally','ingerir':'by mouth','sublingual':'under the tongue'}
    if config.get('origem')!='patch' or route not in phrases:return None
    clean=text.strip()
    simple=re.fullmatch(r'(?P<prefix>So what if|What if) (?P<actor>I|we) (?P<verb>applied|apply|used|use|administered|administer) (?P<owner>my|our|the|this) formula (?:through|via|on|onto) (?:the|my|our|your) skin\?',clean,re.I)
    if simple:
        verb='used' if simple['verb'].lower() in ('applied','used','administered') else 'use'
        return f"{simple['prefix']} {simple['actor']} {verb} {simple['owner']} formula {phrases[route]}?"
    if re.fullmatch(r'transdermal absorption[.!]?',clean,re.I):return 'Sublingual administration.' if route=='sublingual' else 'Oral administration.'
    variants={
        'pt':(r'(?P<prefix>E se|Então e se) (?P<actor>eu|nós) (?P<verb>aplicasse|aplicássemos) (?P<owner>minha|nossa|a) fórmula (?:pela|através da|sobre a) pele\?',{'oral':'por via oral','ingerir':'por ingestão','sublingual':'sob a língua'}),
        'es':(r'(?P<prefix>Y si|¿Y si) (?P<actor>yo|nosotros) (?P<verb>aplicara|aplicáramos) (?P<owner>mi|nuestra|la) fórmula (?:a través de la|en la) piel\?',{'oral':'por vía oral','ingerir':'por ingestión','sublingual':'debajo de la lengua'})}
    for lang,(pattern_,routes) in variants.items():
        m=re.fullmatch(pattern_,clean,re.I)
        if m:return f"{m['prefix']} {m['actor']} {'usasse' if m['actor'].lower()=='eu' else 'usássemos' if lang=='pt' else 'usara' if m['actor'].lower()=='yo' else 'usáramos'} {m['owner']} {'fórmula'} {routes[route]}?"
    return None

# A forma antiga negada ("No pill, nothing.", "nunca mais tomar comprimido") ou de outro produto
# ("those blue pills", "sleeping pills") fala contra a forma, não do produto: a frase fica como está.
NEG_SOURCE=r'\b(?:no|not|never|without|nor|neither|no more|n[aã]o|sem|nunca|nem|sin|ni)\b(?:\W+\w+){0,4}?\W+(?:more\s+|mais\s+|m[aá]s\s+)?'
OTHER_SOURCE=(r'\b(?:blue|red|white|yellow|little|tiny|other|those|prescription|sleeping|sleep|diet|weight[- ]loss|chemical|synthetic|dangerous|expensive|cheap|generic|pharmacy|ED|erection|boner|viagra|cialis|'
 r'tried|every|any|all (?:the|those|kinds of|sorts of)|kinds of|azu(?:l|is)|vermelh[oa]s?|outr[oa]s?|aquel[ea]s|daquel[ea]s|rem[eé]dios?|farm[aá]cia|qu[ií]mic[oa]s?|sint[eé]tic[oa]s?|perigos[oa]s?|car[oa]s?|baratas?|gen[eé]ric[oa]s?|para dormir|otr[oa]s|aquell[oa]s|azules|rojas?)\s+(?:\w+\s+)?')
OTHER_AFTER=r'\s+(?:for (?:years|decades|months|a long time)|that (?:never|didn.t|don.t) work|like|such as|for (?:sleep|erection|ED|weight)|from (?:the|your) (?:pharmacy|doctor)|como (?:o |a )?viagra|de farm[aá]cia|para dormir)\b'
KEPT='Mantida: a forma antiga aparece negada ou como outro produto/concorrente, então a frase não fala do produto novo.'
def kept(sentence,config):
    source=r'(?<!\w)(?:'+FORMS[config['origem']]['pattern']+r')(?!\w)'
    if not pattern(config).search(sentence) or instruction(sentence,config) and not re.search(NEG_SOURCE+source,sentence,re.I):return False
    hits=list(pattern(config).finditer(sentence));safe=0
    for m in hits:
        before=sentence[:m.start()];after=sentence[m.end():]
        if re.search(NEG_SOURCE+r'$',before,re.I) or re.search(OTHER_SOURCE+r'$',before,re.I) or re.match(OTHER_AFTER,after,re.I):safe+=1
    return safe==len(hits)

OLD_RIVAL_KEPT='Crítica à forma antiga mantida: o produto não usa mais essa forma.'

def advantage(config,state):
    """Próxima vantagem confirmada, sem repetir enquanto houver outra disponível."""
    options=config.get('vantagens') or []
    if not options:return None
    used=state.setdefault('vantagens_usadas',0) if state is not None else 0
    if state is not None:state['vantagens_usadas']=used+1
    return options[used%len(options)]

INLINE='Forma e quantidade trocadas dentro da frase, mantendo o restante da fala original. Confira a frequência e a aplicação.'
INLINE_WORDS=10
def bare_dose(usage,config):
    """"One gummy" é só a quantidade, não uma instrução: nunca pode virar a fala inteira."""
    return bool(re.fullmatch(r'(?:(?:'+QUANTITY+r'|an?)\s+)?(?:[\w-]+\s+)?(?:'+FORMS[config['destino']]['pattern']+r')\s*[.!]?',str(usage).strip(),re.I))

def inline_usage(sentence,config,lang_hint=''):
    """Troca a forma (e a quantidade confirmada) sem perder o resto da frase."""
    amount=re.search(r'(?<!\w)'+QUANTITY+r'\s+(?:'+FORMS[config['destino']]['pattern']+r')(?!\w)',config.get('uso_novo',''),re.I)
    text=signals.surface(sentence)
    if amount:
        def replace(m):
            value=amount[0].lower()
            return value[0].upper()+value[1:] if m[0][0].isupper() else value
        text=re.sub(r'(?<!\w)(?:'+QUANTITY+r'|an?)\s+(?:(?:small|tiny|little|easy|simple|single|quick)\s+)?(?:'+FORMS[config['origem']]['pattern']+r')(?!\w)',replace,text,flags=re.I)
    return lexical(text,config,lang_hint=lang_hint,keep_take=True)[0]

def adapt(text,config,state=None,*,brands=None,lang_hint=''):
    if not config.get('ativo'):return text,[]
    from . import papeis as P
    # Frases inteiras são substituídas por orientações confirmadas, sem herdar dose/rota antigas.
    parts=re.split(r'(?<!\b[Dd][Rr]\.)(?<!\b[Ss][Rr]\.)(?<!\b[A-Z]\.)(?<=[.!?])\s+',text);result=[];notes=[];flagged=[];inline=[]
    rivals=(state or {}).get('rivais') or ()
    for sentence in parts:
        if ' '.join(sentence.split()) in rivals:result.append(sentence);notes.append(RIVAL_KEPT);continue
        if kept(sentence,config) and not P.criticizes(sentence,config['destino']):result.append(sentence);notes.append(KEPT);continue
        label=source_label(sentence,config)
        named=signals.brand_instruction(sentence,brands,DOSE)
        if UNRELATED_OBJECT.search(sentence) and not label and not named:
            result.append(sentence);continue
        if patch_residue(sentence,config) or (patch_to_capsule(config) and BROKEN_TRANSCRIPT.search(sentence)):
            # Clipping a scientific claim out of context can reverse the sales argument.
            result.append(sentence);notes.append(PENDING);continue
        if STUDY.search(sentence) and (label or named or implicit_usage(sentence,config)):
            result.append(sentence);notes.extend((STUDY_REVIEW, PENDING));continue
        packed=packaging(sentence,config)
        if packed!=sentence:
            sentence=packed
            notes.append('Embalagem da oferta atualizada para frasco, preservando preços e quantidades.')
        route_text=route_adaptation(sentence,config)
        if route_text is not None:result.append(route_text);notes.append('Via de uso confirmada aplicada, preservando o tipo de frase, sem dose nem alegação de absorção.');continue
        contextual=contextual_instruction(sentence,config)
        has_instruction=named or contextual or instruction(sentence,config) or implicit_usage(sentence,config)
        mechanism=bool(MECHANISM.search(sentence))
        matched=match(sentence,config)
        quantified=bool(DOSE.search(sentence) or signals.TIMING.search(sentence)) and (matched or named)
        roles=P.analyze(sentence)
        # "Contém sem X"/"no X" contradiz a composição do produto: segue a regra de contradição já existente.
        resolved=None if contradiction(sentence,config) else P.resolve(sentence,config,(state or {}).get('palavras'))
        if resolved is not None:
            changed,note,waiting=resolved
            # A crítica à forma nova nunca passa; instrução ou dose do produto seguem a reescrita completa abaixo.
            if waiting or not (has_instruction or quantified):
                result.append(sentence if waiting else changed);notes.append(note);continue
        elif roles and not has_instruction and not quantified and all(m['papel']=='rival' for m in roles if m['forma']==config['origem']) and any(m['forma']==config['origem'] for m in roles):
            result.append(sentence);notes.append(OLD_RIVAL_KEPT);continue
        exact=bool(config.get('uso_original') and config['uso_original'].casefold() in sentence.casefold())
        if exact:
            changed=re.sub(re.escape(config['uso_original']),lambda _:config['uso_novo'],sentence,flags=re.I)
            # Confirmação exata protege a orientação nova; verifica resíduos apenas no restante.
            remaining=re.sub(re.escape(config['uso_original']),'',sentence,flags=re.I)
            if match(remaining,config) or followup(remaining,config) or signals.TIMING.search(remaining):
                result.append(sentence);notes.append(PENDING);continue
            result.append(changed);notes.append('Instrução específica substituída pela orientação confirmada.');continue
        target_present=FORM_PATTERNS[config['destino']].search(signals.product_text(sentence,config['destino']))
        if target_present and not matched and not named:result.append(sentence);continue
        relevant=matched or named or contextual
        incompatible=contradiction(sentence,config) or denies_form(sentence,config['origem'])
        if relevant and not has_instruction and quantified and PACKAGING.search(sentence):
            result.append(sentence);notes.append(PACKAGING_PENDING)
            if config.get('embalagem'):notes.append('Conteúdo confirmado do produto novo: '+config['embalagem'])
            continue
        if relevant and not has_instruction and not mechanism and SENSORY.search(sentence):
            result.append(sentence);notes.append(SENSORY_PENDING)
            if config.get('sabor'):notes.append('Sabor/textura confirmados do produto novo: '+config['sabor'])
            continue
        if relevant and (has_instruction or mechanism or quantified or incompatible):
            if OFFER.search(sentence) or UNRELATED_OBJECT.search(sentence) or '?' in sentence or NARRATIVE_USE.search(sentence):
                result.append(sentence);notes.append(PENDING);continue
            # Instruções podem conter a rota antiga (pele/língua); ela é retirada junto da frase.
            description=config.get('descricao_nova','').strip();usage=config.get('uso_novo','').strip()
            scientific=bool(re.search(r'transderm|absorp|absor[çc]|absorb|bloodstream|corrente sangu|bypass|digestiv|nicotin|hormon|slow.release',sentence,re.I))
            replacement=description if scientific or incompatible or (mechanism and not has_instruction) else usage
            if replacement==description and not incompatible:replacement=advantage(config,state) or description
            if replacement and replacement==usage:
                # Frase com mais conteúdo que a instrução (ou instrução que é só a quantidade): substituir tudo
                # apagaria o argumento e deixaria segundos de silêncio no lugar da fala.
                words=len(sentence.split());bare=bare_dose(usage,config)
                if bare or label and words>=INLINE_WORDS and len(usage.split())*2<words:
                    changed=inline_usage(sentence,config,lang_hint) if label else sentence
                    inline.append(len(result));result.append(changed)
                    if changed!=sentence:notes.append(INLINE)
                    if changed==sentence or mechanism or residue(changed,config) or rewrite_issue(sentence,changed,config):notes.append(PENDING)
                    continue
            if replacement:
                kind='a descrição confirmada' if replacement==description else 'o modo de uso confirmado' if replacement==usage else 'uma vantagem confirmada'
                result.append(finish(replacement));notes.append('Frase inteira reescrita com '+kind+' do produto novo. A dose, frequência e aplicação antigas não foram reaproveitadas.')
            else:
                # Preserva uma frase legível para editar, em vez de criar uma instrução híbrida.
                result.append(sentence);notes.append(PENDING)
            continue
        changed,local_notes=lexical(sentence,config,lang_hint=lang_hint)
        if changed!=sentence and residue(changed,config):
            # A troca de palavra não pode produzir uma instrução híbrida (ex.: "two quick capsules").
            flagged.append(len(result));result.append(sentence);notes.append(RESIDUE_PENDING);continue
        result.append(changed);notes.extend(local_notes)
    if inline and any(i not in inline and r==s and followup(s,config) for i,(s,r) in enumerate(zip(parts,result))):notes.append(PENDING)
    return _drop_continuations(parts,result,notes,config,flagged)

CONTINUATION='Continuação da instrução antiga retirada: o modo de uso confirmado já cobre esta parte.'
def _drop_continuations(parts,result,notes,config,flagged=()):
    # Uma instrução substituída não pode deixar o resto da instrução antiga ("segure…", "depois engula") nem repetir o modo novo.
    usage=finish(config.get('uso_novo','')) if config.get('uso_novo') else None;description=finish(config.get('descricao_nova','')) if config.get('descricao_nova') else None
    confirmed={usage,description,*(finish(a) for a in config.get('vantagens') or [])}-{None}
    replaced=[bool(r) and r!=s and r in confirmed for s,r in zip(parts,result)]
    loose=[r==s and followup(s,config) and not source_label(s,config) for s,r in zip(parts,result)]
    drop=[False]*len(parts)
    # Em cadeia, para frente e para trás a partir de cada instrução substituída.
    for order in (range(len(parts)),range(len(parts)-1,-1,-1)):
        block=False
        for i in order:
            if replaced[i]:block=True
            elif loose[i] and block:drop[i]=True
            else:block=False
    # Continuações que saem junto com a instrução substituída não deixam pendência.
    if flagged and all(drop[i] for i in flagged):notes=[n for n in notes if n!=RESIDUE_PENDING]
    keep=[]
    for i,text in enumerate(result):
        if drop[i] or (replaced[i] and keep and keep[-1]==text):notes.append(CONTINUATION);continue
        keep.append(text)
    return ' '.join(keep) or ' '.join(result),list(dict.fromkeys(notes))

def pending(notes):
    from .papeis import RIVAL_PENDING
    return any(note in PENDING_NOTES or note.startswith(RIVAL_PENDING) for note in notes)

def relevant(text,config):
    """Frase que cita a forma antiga ou critica a forma nova."""
    from .papeis import criticizes
    return bool(match(text,config) or criticizes(text,config['destino']))
def split_sentences(words):
    """Frases da transcrição: quebra na pontuação final e na troca de speaker."""
    result=[];current=[]
    for word in words:
        if current and word.get('speaker')!=current[-1].get('speaker'):result.append(current);current=[]
        current.append(word)
        if re.search(r'[.!?]["\')\]]*$',word['text']) and word['text'].lower() not in {'dr.','mr.','mrs.','u.s.','etc.'}:result.append(current);current=[]
    if current:result.append(current)
    return result

STUDY = re.compile(r'\b(?:study|trial|research(?:ers)?|experiment|laboratory|mit|synthetic skin|estudo|pesquisa|experimento|estudio|investigaci[oó]n)\b',re.I)
DEPENDENT_CLAIM = re.compile(
    r'\b(?:that(?:[’\x27]s| is) how (?:we|they) (?:proved|confirmed|showed)|'
    r'this (?:proved|confirmed|showed|demonstrated)|(?:these|those|the) results? (?:proved|showed|confirmed|demonstrated)|'
    r'(?:that|this) (?:study|research|experiment|test|finding)|(?:based on|thanks to) (?:that|this|these)|'
    r'and (?:that|this)(?:[’\x27]s| is) why|what (?:we|they) found|as a result|'
    r'foi assim que (?:comprovamos|provamos|demonstramos)|(?:isso|isto) (?:comprovou|provou|demonstrou)|'
    r'(?:esses|os) resultados (?:comprovaram|mostraram|demonstraram)|por isso|esse estudo|como resultado|'
    r'(?:eso|esto) (?:prob[oó]|demostr[oó]|confirm[oó])|(?:esos|los) resultados (?:demostraron|confirmaron)|'
    r'(?:ese|este) estudio|por eso)\b',re.I)
VISUAL_PATCH = re.compile(r'\b(?:patch(?:es)?|adhesives?|adesivos?|parches?|(?:synthetic )?skin|pele|piel)\b',re.I)
STUDY_REVIEW = 'Confira uma fonte específica sobre o produto novo ou retire a referência ao estudo, seu resultado e a conclusão que depende dele.'
CONTEXT_REVIEW = 'Esta fala depende da explicação anterior. Revise o argumento e use somente os dados confirmados do modo de uso novo.'
SPLIT_REVIEW = 'A transcrição dividiu a instrução em partes. Ouça o trecho completo e confirme a adaptação antes de gerar voz.'


def study_issue(revised, config, block):
    text = confirmed_evidence(revised, config)
    if block and block.get('aviso')==STUDY_REVIEW and (STUDY.search(text) or DEPENDENT_CLAIM.search(text)):
        return STUDY_REVIEW
    return ''


def review_blocks(sentences, texts, config):
    """Locate nearby dependent statements while retaining their own speakers and times."""
    result = {}
    for anchor, text in enumerate(texts):
        study = bool(STUDY.search(text))
        evidence = source_label(text,config) or implicit_usage(text,config)
        if not (patch_residue(text,config) or study and (evidence or config['origem']=='patch' and VISUAL_PATCH.search(text))):
            continue
        selected = [anchor]
        for direction in (-1, 1):
            for distance in range(1, 4):
                index = anchor + direction * distance
                if not 0 <= index < len(texts):
                    break
                earlier, later = sorted((index, index-direction))
                gap = sentences[later][0]['start'] - sentences[earlier][-1]['end']
                neighbor = texts[index]
                if gap > 5000 or UNRELATED_OBJECT.search(neighbor) or OFFER.search(neighbor):
                    break
                if not (DEPENDENT_CLAIM.search(neighbor) or STUDY.search(neighbor) or patch_residue(neighbor,config)):
                    break
                selected.append(index)
        first,last=min(selected),max(selected)
        reason=STUDY_REVIEW if any(STUDY.search(texts[i]) for i in selected) else CONTEXT_REVIEW
        for index in selected:
            if index not in result or reason==STUDY_REVIEW:
                result[index]={'inicio_ms':sentences[first][0]['start'],'fim_ms':sentences[last][-1]['end'],
                               'texto':' '.join(texts[first:last+1]),'aviso':reason,
                               'imagem':bool(VISUAL_PATCH.search(texts[index]) if config['origem']=='patch'
                                             else source_label(texts[index],config))}
    return result


def join_broken_instructions(sentences,config,brands):
    """Reúne só quando um sinal de uso conhecido atravessa um ponto inserido pelo ASR."""
    joined, split_positions = [], set()
    for right in sentences:
        left = joined[-1] if joined else None
        if left and left[-1].get('speaker')==right[0].get('speaker') and right[0]['start']-left[-1]['end']<1300:
            first = ' '.join(word['text'] for word in left).strip()
            second = ' '.join(word['text'] for word in right).strip()
            split_timing = (first.endswith('.') and signals.TIMING.fullmatch(second.rstrip('.'))
                            and not signals.brand_instruction(first,brands,DOSE)
                            and signals.brand_instruction(first[:-1]+' '+second,brands,DOSE))
            if usage_across_period(first,second,config['origem']) or split_timing:
                joined[-1] = left+right
                split_positions.add(len(joined)-1)
                continue
        joined.append(right)
    return joined,split_positions


def extend_product_phrase(row, sentence, swap):
    """Inclui a oração inteira quando o recorte anterior contém só a menção."""
    if row.get('origem')!='produto' or row.get('mencoes_revisar'):
        return
    if row.get('speaker') not in (None,sentence[0].get('speaker')):
        return
    start,end=sentence[0]['start'],sentence[-1]['end']
    if not (start<=row['start']<row['end']<=end and (row['start'],row['end'])!=(start,end)):
        return
    center=[word for word in sentence if row['start']<=word['start'] and word['end']<=row['end']]
    if not center or (center[0]['start'],center[-1]['end'])!=(row['start'],row['end']):
        return
    if ' '.join(word['text'] for word in center)!=row['text']:
        return
    left=' '.join(word['text'] for word in sentence if word['end']<=row['start'])
    right=' '.join(word['text'] for word in sentence if word['start']>=row['end'])
    row['forma_intervalo_anterior']=[row['start'],row['end'],row['text'],row['origem']]
    row.update(start=start,end=end,text=' '.join(w['text'] for w in sentence),
               novo=' '.join(filter(None,(swap(left),row.get('novo') or row['text'],swap(right)))))
    row.pop('file',None)


# Remédios e concorrentes citados na história ("he took Viagra… then he took the pill"): a forma
# que vem depois, sem o nome do produto, fala do concorrente e não do produto.
RIVAL_NAMES=re.compile(r'\b(?:viagra|cialis|levitra|sildenafil|tadalafil|ozempic|wegovy|mounjaro|metformin|statins?|xanax|ambien|'
    r'prescriptions?|prescri[cç](?:[aã]o|[oõ]es)|receitas?|pharmac\w*|farm[aá]c\w*|drugs?|medications?|medicamentos?|medicinas?|rem[eé]dios?|'
    r'blue pills?|little blue|p[ií]lulas? azu(?:l|is)|pastillas? azul(?:es)?)\b',re.I)
# A forma do próprio produto costuma vir apresentada: "this capsule", "one gummy", "a tiny capsule".
OWN_FORM=re.compile(r'\b(?:this|these|our|my|one|a|an|single|esta|este|estas|estes|nossa|nosso|nossas|nossos|minha|meu|uma|um|una|un|esta|nuestra|nuestro)\s+(?:\w+\s+){0,2}$',re.I)
DEFINITE=re.compile(r'\b(?:the|that|those|o|os|as|essa|esse|essas|esses|aquel[ea]s?|el|los|las|ese|esa|esos|esas)\s+(?:\w+\s+)?$',re.I)
RIVAL_KEPT='Mantida: a forma citada aqui é de outro remédio ou concorrente, não do produto.'


def rival_reference(texts,sentences,index,config,product=None,first_ms=None):
    """A forma antiga desta frase fala de outro remédio (citado na frase ou logo antes) ou aparece antes da
    apresentação do produto sem ser apresentada como dele. Nesses casos a frase não é do produto."""
    from .papeis import HERO, _clauses
    text=texts[index]
    hits=list(pattern(config).finditer(text))
    if not hits or (product is not None and product.search(text)):return False
    if any(HERO.search(text[:m.start()]) for m in hits):return False
    clauses=_clauses(text)
    def clause(m):return next((text[a:b] for a,b in clauses if a<=m.start()<b),text)
    if all(RIVAL_NAMES.search(clause(m)) for m in hits):return True
    # Antes da apresentação, só a forma apresentada como do produto ("this/one capsule") é dele.
    if first_ms is not None and sentences[index][-1]['end']<=first_ms and not any(OWN_FORM.search(text[:m.start()]) for m in hits):
        return True
    if all(DEFINITE.search(text[:m.start()]) for m in hits):
        for j in (index-1,index-2):
            if j<0 or sentences[index][0]['start']-sentences[j][-1]['end']>8000:break
            if product is not None and product.search(texts[j]):break
            if RIVAL_NAMES.search(texts[j]):return True
    return False


def first_product_ms(rows,texts,sentences,product):
    """Início da primeira menção ao produto (troca de nome ou nome na transcrição); None se não houver."""
    starts=[r['start'] for r in rows if r.get('origem') in ('produto','produto_e_preco')]
    if product is not None:
        starts+=[sentence[0]['start'] for text,sentence in zip(texts,sentences) if product.search(text)]
    return min(starts) if starts else None


def augment(phrases,raw,config,old_names,new_name):
    if not config.get('ativo'):return phrases
    from .mencoes import transcript_words
    rows=[dict(r) for r in phrases]
    old_brands=signals.name_pattern(old_names)
    words=transcript_words(raw);sentences=[];current=[]
    for word in words:
        if current and (word.get('speaker')!=current[-1].get('speaker') or word['start']-current[-1]['end']>=2500):
            sentences.append(current)
            current=[]
        current.append(word)
        if re.search(r'[.!?]["\')\]]*$',word['text']) and word['text'].lower() not in {'dr.','mr.','mrs.','u.s.','etc.'}:sentences.append(current);current=[]
    if current:sentences.append(current)
    sentences, splits=join_broken_instructions(sentences,config,old_brands)
    texts=[' '.join(w['text'] for w in sentence) for sentence in sentences]
    blocks=review_blocks(sentences,texts,config)
    for index in splits:
        sentence=sentences[index]
        blocks.setdefault(index,{'inicio_ms':sentence[0]['start'],'fim_ms':sentence[-1]['end'],
                                 'texto':texts[index],'aviso':SPLIT_REVIEW,'imagem':False})
    brands=signals.name_pattern([*old_names,new_name])
    lang=str(raw.get('language_code') or raw.get('language') or '').lower().split('-')[0].split('_')[0]
    named=[signals.brand_instruction(text,old_brands,DOSE) for text in texts]
    implicit=[implicit_usage(text,config) for text in texts]
    first=first_product_ms(rows,texts,sentences,old_brands)
    rival=[not named[i] and rival_reference(texts,sentences,i,config,old_brands,first) for i in range(len(texts))]
    plain=[not rival[i] and (i in blocks or relevant(t,config) or named[i]
           or (patch_to_capsule(config) and BROKEN_TRANSCRIPT.search(t))) for i,t in enumerate(texts)]
    # Carry offer context only to neighboring sentences with the same speaker.
    commerce=[bool(OFFER.search(t) and not UNRELATED_BOX.search(t)) for t in texts]
    # Only already detected rows can seed usage through a timeline overlap.
    known=sorted((r for r in rows if match(r.get('novo') or r['text'],config)),key=lambda r:r['start'])
    usage=plain.copy()
    pos=0
    for i,sentence in enumerate(sentences):
        start,end=sentence[0]['start'],sentence[-1]['end']
        while pos<len(known) and known[pos]['end']<=start:pos+=1
        usage[i]=usage[i] or (pos<len(known) and known[pos]['start']<end)
    context=[False]*len(sentences)
    def near(i,j):
        if not 0<=j<len(sentences) or sentences[j][0].get('speaker')!=sentences[i][0].get('speaker'):return False
        earlier,later=sorted((i,j))
        return sentences[later][0]['start']-sentences[earlier][-1]['end']<2500
    packages=[packaging(text,config,offer_context=any(near(i,j) and commerce[j] for j in (i-1,i+1)))
              for i,text in enumerate(texts)]
    for i,text in enumerate(texts):
        if rival[i]:usage[i]=False;continue
        if packages[i]!=text:usage[i]=True
        if UNRELATED_OBJECT.search(text) and not plain[i]:continue
        if not usage[i] and contextual_instruction(text,config) and any(near(i,j) and plain[j] for j in (i-1,i+1)):
            usage[i]=True
    follows=[not usage[i] and not UNRELATED_OBJECT.search(t) and followup(t,config) for i,t in enumerate(texts)]
    for order,step in ((range(len(texts)),-1),(range(len(texts)-1,-1,-1),1)):
        for i in order:
            j=i+step
            if follows[i] and near(i,j) and (usage[j] or context[j]):context[i]=True
    def swapped(text):
        changed=text
        if new_name:
            for name in sorted(filter(None,old_names),key=len,reverse=True):changed=re.sub(r'(?<!\w)'+re.escape(name)+r'(?!\w)',lambda _:new_name,changed,flags=re.I)
        return changed
    for index,sentence in enumerate(sentences):
        text=texts[index]
        if not usage[index] and not context[index]:continue
        a,b=sentence[0]['start'],sentence[-1]['end']
        overlapping=[r for r in rows if r['start']<b and r['end']>a]
        if overlapping:
            if len(overlapping)==1 and (index in splits or named[index] or implicit[index]):
                extend_product_phrase(overlapping[0],sentence,swapped)
            for row in overlapping:
                row['forma_detectada']=True
                if index in blocks:row['forma_bloco']=blocks[index]
                if packages[index]!=text:
                    row['forma_oferta']=True
            continue
        if context[index] and not usage[index]:
            # Continuação sem a palavra da forma: entra na frase de uso vizinha para sair junto com ela.
            previous=next((r for r in rows if r.get('forma_detectada') and r['end']<=a and a-r['end']<2500 and r.get('speaker')==sentence[0].get('speaker')),None)
            following=None if previous else next((r for r in rows if r.get('forma_detectada') and r['start']>=b and r['start']-b<2500 and r.get('speaker')==sentence[0].get('speaker')),None)
            target=previous or following
            if target and not any(r is not target and r['start']<max(b,target['end']) and r['end']>min(a,target['start']) for r in rows):
                if previous:target.update(end=b,text=target['text']+' '+text,novo=(target.get('novo') or target['text'])+' '+swapped(text))
                else:target.update(start=a,text=text+' '+target['text'],novo=swapped(text)+' '+(target.get('novo') or target['text']))
                target['forma_contexto']=True;continue
        rows.append({'start':a,'end':b,'text':text,'novo':swapped(text),'speaker':sentence[0].get('speaker'),'origem':'forma','forma_detectada':True,'forma_oferta':packages[index]!=text,'forma_contexto_isolado':context[index] and not usage[index]})
        if index in blocks:rows[-1]['forma_bloco']=blocks[index]
        rows.sort(key=lambda r:r['start'])
    from .papeis import preferred_words
    state={'palavras':preferred_words(texts),'rivais':{' '.join(texts[i].split()) for i in range(len(texts)) if rival[i]}}
    for row in rows:
        if row.get('forma_detectada') or relevant(row.get('novo') or row['text'],config):
            revised=row.get('novo') or row['text']
            row['forma_sem_adaptacao']=revised
            row['novo'],row['forma_avisos']=adapt(revised,config,state,brands=brands,lang_hint=lang);row['forma_detectada']=True
            if row.get('forma_oferta'):
                row['novo']=packaging(row['novo'],config,offer_context=True)
                row['forma_avisos']=list(dict.fromkeys(row['forma_avisos']+['Confira embalagem, quantidade e valores da oferta.']))
            if row.pop('forma_contexto_isolado',False) and not row['forma_avisos']:row['forma_avisos']=[PENDING]
            if row.get('forma_bloco',{}).get('aviso') in (STUDY_REVIEW,SPLIT_REVIEW) or (row.get('forma_bloco') and row['novo']==revised):
                row['forma_avisos']=list(dict.fromkeys([*row['forma_avisos'],PENDING]))
            row['forma_pendente']=pending(row['forma_avisos'])
    return sorted(rows,key=lambda r:r['start'])
