#!/usr/bin/env python3
"""
Transcrição + Fatiador de Speakers (AssemblyAI)

Roda um servidor local (só na sua máquina) com uma página onde você:
  1. arrasta um áudio/vídeo,
  2. o app transcreve no AssemblyAI com diarização (speaker labels),
  3. entrega transcrição (.txt, .srt, .json) e fatia cada fala por speaker
     (um arquivo por fala + um arquivo com todas as falas do speaker emendadas),
  4. oferece ZIP do projeto sob demanda.

Uso:  python3 app.py        (abre http://localhost:8765 no navegador)
Requisitos: python3 + requests + ffmpeg/ffprobe no PATH.
A chave fica em .env ao lado deste arquivo:  ASSEMBLYAI_API_KEY=...
"""
import html
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from collections import Counter
import webbrowser
from datetime import datetime
from decimal import Decimal
from difflib import SequenceMatcher
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

# Windows pode iniciar com cp1252 mesmo quando o log é um arquivo UTF-8.
# Configure os streams antes de qualquer aviso e propague aos processos Python.
for _stream in (sys.stdout,sys.stderr):
    if _stream is not None and hasattr(_stream,'reconfigure'):
        _stream.reconfigure(encoding='utf-8',errors='backslashreplace')
os.environ['PYTHONIOENCODING']='utf-8'
# Windows: FFmpeg, ffprobe e outros programas de linha de comando nunca abrem uma janela de terminal.
# Algumas chamadas já pediam isso uma a uma; esta regra vale para todas, inclusive as de bibliotecas.
if os.name=='nt' and not getattr(subprocess.Popen,'_ripagem_hidden',False):
    _popen_init=subprocess.Popen.__init__
    def _hidden_popen(self,*args,**kwargs):
        if not kwargs.get('creationflags'):
            kwargs['creationflags']=subprocess.CREATE_NO_WINDOW
        _popen_init(self,*args,**kwargs)
    subprocess.Popen.__init__=_hidden_popen
    subprocess.Popen._ripagem_hidden=True
from plataforma import diagnostico as _DIAG
from plataforma import sem_janela
sem_janela.install()
_DIAG.protect_streams()

import requests

from plataforma import armazenamento as STORAGE
from plataforma import recorte_audio as RECORTE
from plataforma import equipe_api as EQUIPE_API
from plataforma import trocas_api as TROCAS_API
from plataforma import api as PLATAFORMA  # painel novo + Microlead/Body (tudo local)

BASE = Path(__file__).resolve().parent
RUNTIME_VERSION=PLATAFORMA.RUNTIME_VERSION
OUT_ROOT = STORAGE.current("fatiador")
UPLOADS = BASE / ".uploads"
PORT = int(os.environ.get("PORT", 8765))
API = "https://api.assemblyai.com/v2"
FFMPEG = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"

JOBS = {}  # id -> estado do processamento


# ---------------------------------------------------------------- utilidades
def api_key():
    from plataforma import credenciais
    return credenciais.key()


def ts_srt(ms):
    return f"{ms//3600000:02d}:{ms//60000%60:02d}:{ms//1000%60:02d},{ms%1000:03d}"


def ts_short(ms):
    s = ms // 1000
    return f"{s//60:02d}m{s%60:02d}s"


def slug(text, n=40):
    t = re.sub(r"[^\w\s-]", "", text, flags=re.UNICODE).strip()
    t = re.sub(r"\s+", "_", t)
    return t[:n].rstrip("_") or "fala"


_TIMELINE = {}  # jid -> [(passo, instante)] para o relatório de uso


def set_state(jid, **kw):
    if 'step' in kw:
        from plataforma.telemetria import step_label
        label = step_label(kw['step'])
        timeline = _TIMELINE.setdefault(jid, [])
        if label and (not timeline or timeline[-1][0] != label):
            timeline.append((label, time.time()))
    JOBS[jid].update(kw)


def _record_transcription(jid, status, started, out=None, audio_s=None, provider=None, error=None):
    try:
        from plataforma import telemetria
        steps = _TIMELINE.pop(jid, [])
        end = time.time()
        timeline = [{'passo': label, 'segundos': round((steps[i + 1][1] if i + 1 < len(steps) else end) - at, 2)}
                    for i, (label, at) in enumerate(steps)]
        telemetria.record('tarefa', {'tipo_tarefa': 'transcricao', 'titulo': 'Transcrição e separação de falas', 'estado': status,
                                     'espera_s': 0, 'duracao_s': round(time.monotonic() - started, 2), 'passos': timeline[-40:],
                                     'audio_s': round(audio_s) if audio_s else None, 'servico': provider,
                                     'erro': telemetria.error_category(error) if error else None}, out=out, stage='transcricao')
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------- detecção do produto
def _dict_words():
    f = Path("/usr/share/dict/words")
    if not f.exists():
        return set()
    return {w.strip() for w in f.read_text(errors="ignore").splitlines() if w and w[0].islower()}


DICT = _dict_words()


def _proper_names():
    f = Path("/usr/share/dict/words")
    if not f.exists():
        return set()
    lines = [w.strip() for w in f.read_text(errors="ignore").splitlines() if w.strip()]
    low = {w for w in lines if w[0].islower()}
    return {w.lower() for w in lines if w[0].isupper() and w.lower() not in low}


NAMES = _proper_names()
STOP_CAPS = set("""i i'm i'll i've i'd american americans usa us fda gmp amazon omron johns hopkins university association
heart big pharma god oz sanjay gupta mehmet monday tuesday wednesday thursday friday saturday sunday january february
march april may june july august september october november december ohio michigan texas florida virginia california
new york america english spanish dr doctor mr mrs ms ok yes no the harvard stanford mayo clinic jama ai tv icu usa's states united buy now""".split())


def merge_spellings(aliases, extra):
    """Junta grafias (texto separado por vírgula + lista), sem repetir."""
    from plataforma.mencoes import compact
    seen, result = set(), []
    for name in [*re.split(r"[,;\n]+", str(aliases or "")), *extra]:
        name = name.strip()
        if name and compact(name) not in seen:
            seen.add(compact(name))
            result.append(name)
    return result


def detect_product(d):
    """Acha o nome do produto pelo contexto de produto na fala, igual no Mac e no Windows
    (ver plataforma/produto_detectado.py). Devolve {product, aliases, alternativas, confirmar}."""
    from plataforma.mencoes import transcript_words
    from plataforma import produto_detectado as PD
    raw_words = transcript_words(d)
    if not raw_words:
        return None
    ranked = PD.rank(raw_words)
    if not ranked:
        return None
    top = ranked[0]
    keys = set(top['chaves'])
    examples = []
    for phrase in sentences(raw_words):
        text = ' '.join(w['text'] for w in phrase)
        if any(k in norm(text).replace(' ', '') for k in keys):
            examples.append({'inicio_ms': phrase[0]['start'], 'texto': text})
            if len(examples) == 3:
                break
    return {"exemplos": examples, "product": top["nome"], "aliases": ", ".join(top["grafias"]), "mencoes": top["mencoes"],
            "confirmar": PD.needs_confirmation(ranked),
            "alternativas": [{"nome": g["nome"], "mencoes": g["mencoes"]} for g in ranked[1:5]]}


# ---------------------------------------------------------------- frases com o produto
ABBR = {"dr.", "mr.", "mrs.", "ms.", "vs.", "st.", "jr.", "sr.", "u.s.", "no.", "etc."}


def norm(t):
    return re.sub(r"[^a-z0-9]", "", t.lower())


def sentences(words):
    """Frases orais a partir das palavras do AssemblyAI (quebra em .?! e troca de speaker)."""
    out, cur = [], []
    for w in words:
        if cur and w.get("speaker") != cur[-1].get("speaker"):
            out.append(cur); cur = []
        cur.append(w)
        t = w["text"]
        if re.search(r"[.?!][\"')\]]*$", t) and t.lower() not in ABBR and not re.fullmatch(r"[A-Za-z]\.", t):
            out.append(cur); cur = []
    if cur:
        out.append(cur)
    return out


def match_spans(toks, names):
    from plataforma.mencoes import spans
    return spans(toks, names, approximate=False)


def swap_name(sw, picks, novo):
    out, k = [], 0
    starts = {i: size for i, size, _ in picks}
    while k < len(sw):
        if k in starts:
            size = starts[k]
            first, last = sw[k]["text"], sw[k + size - 1]["text"]
            lead = re.match(r"^[^\w$]*", first).group(0)
            trail = re.search(r"[^\w%$]*$", last).group(0)
            out.append(f"{lead}{novo}{trail}")
            k += size
        else:
            out.append(sw[k]["text"]); k += 1
    from plataforma.mencoes import fix_article
    return fix_article(" ".join(out), [" ".join(w["text"].strip(".,!?;:\"'()") for w in sw[i:i + size]) for i, size, _ in picks], novo)


def find_phrases(d, product, aliases="", novo=""):
    from plataforma import mencoes as MC
    names = MC.names(product, aliases)
    res = []
    params = dict(field="text", time="start", end="end", max_pause=850)
    protect_new = novo and MC.compact(novo) not in {MC.compact(n) for n in names}
    words = MC.transcript_words(d)
    from plataforma.produto_detectado import review_variants
    review_names = review_variants(words, names)
    groups = sentences(words)
    # Nome dito em partes (“Gluco. Trust. Pro.”) une as frases que ele atravessa.
    bridges = MC.bridged_spans(words, names, **params)
    if bridges:
        index = {id(w): g for g, group in enumerate(groups) for w in group}
        merged = []
        spans_by_group = {}
        for i, size, _ in bridges:
            a, b = index[id(words[i])], index[id(words[i + size - 1])]
            spans_by_group[a] = max(spans_by_group.get(a, a), b)
        g = 0
        while g < len(groups):
            last = spans_by_group.get(g, g)
            k = g
            while k < last:
                k += 1
                last = max(last, spans_by_group.get(k, k))
            merged.append([w for group in groups[g:last + 1] for w in group])
            g = last + 1
        groups = merged
    for sw in groups:
        picks = MC.timed_spans(sw, names, **params)
        if review_names:
            occupied = {j for i, size, _ in picks for j in range(i, i + size)}
            recovered = MC.timed_spans(sw, review_names, approximate=False, **params)
            picks = sorted(picks + [(i, size, .78) for i, size, _ in recovered
                                    if not occupied.intersection(range(i, i + size))])
        if protect_new:
            protected = {j for i, size, _ in MC.timed_spans(sw, [novo], approximate=False, **params)
                         for j in range(i,i+size)}
            picks = [(i,size,score) for i,size,score in picks if not protected.intersection(range(i,i+size))]
        if not picks:
            continue
        voices = Counter(w.get("speaker") for w in sw if w.get("speaker"))
        item = {"n": len(res) + 1, "speaker": (voices.most_common(1)[0][0] if voices else None) or "A", "start": sw[0]["start"],
                "end": sw[-1]["end"], "text": " ".join(w["text"] for w in sw), "mencoes": len(picks), "primeira_mencao_ms": sw[picks[0][0]]["start"]}
        variants = [" ".join(w["text"] for w in sw[i:i + size]) for i, size, score in picks if score < 1]
        if variants:
            item["mencoes_revisar"] = variants
        if novo:
            item["novo"] = swap_name(sw, picks, novo)
            exact_picks = [p for p in picks if p[2] == 1]
            if variants and exact_picks:
                item["novo_sem_sugestoes"] = swap_name(sw, exact_picks, novo)
                item["novo_com_sugestoes"] = item["novo"]
        res.append(item)
    n = len(res)
    m = RECORTE.metrics(res, float(d.get("audio_duration") or 0))
    resumo = f"[PRODUTO: {product.upper()}]\n\nFrases com o produto: {n}"
    review_count = sum(bool(r.get("mencoes_revisar")) for r in res)
    if review_count:
        resumo += f" · {review_count} com grafias prováveis para conferir"
    if (d.get("recorte_transcricao") or {}).get("inicio_ms", 0) > 0:
        resumo += "\nBusca parcial: a primeira metade não foi transcrita."
    if n and m["duracao_vsl_ms"]:
        resumo += f"\nPrimeira menção: {ts_short(m['primeira_mencao_ms'])}\nJanela de troca até o fim da VSL: {ts_short(m['janela_troca_ms'])}\nSoma das frases a substituir: {ts_short(m['soma_frases_ms'])}"
    elif not n:
        resumo += "\nNenhuma menção encontrada no trecho analisado. Confira o nome e, se necessário, transcreva o vídeo inteiro."
    return res, resumo


def cut_wav_then_mp3(src, a_ms, b_ms, dst, pad_ms):
    a, b = max(0, a_ms - pad_ms) / 1000, (b_ms + pad_ms) / 1000
    subprocess.run([FFMPEG, "-y", "-v", "error", "-ss", f"{a:.3f}", "-i", str(src), "-t", f"{b-a:.3f}",
                    "-vn", "-ac", "2", "-ar", "44100", "-c:a", "libmp3lame", "-q:a", "2", str(dst)], check=True)


def write_phrases(out, d, product, aliases, novo, do_cut, pad_ms, progress=None):
    res, resumo = find_phrases(d, product, aliases, novo)
    tag = slug(product, 30).upper()
    lines = "\n".join(f"{r['n']}. {r['text']}" for r in res)
    (out / f"frases_{tag}.txt").write_text(f"{resumo}\n\n{lines}\n")
    if novo:
        (out / f"frases_{tag}_NOVO_{slug(novo, 30)}.txt").write_text(
            "\n".join(f"{r['n']}. [Speaker {r['speaker']}] {r['novo']}" for r in res) + "\n")
    src = next(iter(out.glob("_fonte.*")), None)
    folder = out / f"FRASES_{tag}"
    if do_cut and src and res:
        folder.mkdir(exist_ok=True)
    for r in res:
        if do_cut and src:
            if progress:
                progress(r["n"], len(res))
            name = f"{r['n']:03d}_speaker{r['speaker']}_{ts_short(r['start'])}.mp3"
            cut_wav_then_mp3(src, r["start"], r["end"], folder / name, pad_ms)
            r["file"] = f"{folder.name}/{name}"
    (out / f"frases_{tag}.json").write_text(json.dumps({"produto": product, "produto_aliases": aliases, "produto_novo": novo or None,
                                                       "resumo": resumo, "frases": res, "metricas": RECORTE.metrics(res, float(d.get("audio_duration") or 0))}, ensure_ascii=False, indent=2))
    return res, resumo


def export_fatiador_premiere(out, d, phrases, product, aliases="", include_prices=False, fps=30):
    """Exporta a seleção do Fatiador, sem retranscrever nem passar pela revisão."""
    from plataforma import validacao as V
    selected = [dict(p, origem="produto") for p in phrases]
    prices = out / "precos_TROCA.json"
    if include_prices and prices.exists():
        selected += [dict(p, origem="preco_kit") for p in json.loads(prices.read_text()).get("frases", [])]
    names = V.terms([product] + [a.strip() for a in aliases.split(",") if a.strip()])
    items = []
    for n, phrase in enumerate(sorted(selected, key=lambda p: p["start"]), 1):
        text = V.norm(phrase["text"])
        exact = phrase["origem"] == "preco_kit" or any((" " + a + " ") in (" " + text + " ") for a in names)
        a, b = phrase["start"], phrase["end"]
        items.append(phrase | {"n": n, "tl_in": a, "tl_out": b, "status": "ok" if exact else "revisar"})
    tag = slug(product, 30).upper() or "TRECHOS"
    prefix = "fatiador_" + tag
    exports = {"json": prefix + ".json", "jsx": prefix + "_marcadores.jsx", "cortes_jsx": prefix + "_cortes.jsx"}
    script = jsx_premiere(items).replace("__FPS__", str(fps))
    (out / exports["jsx"]).write_text(script)
    (out / exports["cortes_jsx"]).write_text(script.replace('MODE: "MARCADORES"', 'MODE: "CORTAR"', 1))
    # O script existente corta somente áudio em A1; o arquivo de cortes deixa isso explícito.
    words = [{"w": w["text"], "s": w["start"] / 1000, "e": w["end"] / 1000} for w in d.get("words", [])]
    analysis = V.analyze(words, [])
    analysis["resquicios"] = [{"inicio": i["tl_in"] / 1000, "fim": i["tl_out"] / 1000,
        "texto": i["text"], "termo": product if i["origem"] == "produto" else "preço/kit",
        "tipo": "produto_antigo" if i["status"] == "ok" else "produto_possivel",
        "status": "encontrado" if i["status"] == "ok" else "revisar"} for i in items]
    source = next(iter(out.glob("_fonte.*")), None)
    if source:
        try:
            info = V.M.probe(source)
        except RuntimeError:
            info = None  # Fonte somente de áudio: JSON/JSX continuam disponíveis.
        if info:
            report = V.export(analysis, source, info, uuid.uuid4().hex[:10])
            for kind in ("xml", "cortes"):
                from plataforma.nomes_arquivos import write_xml
                import xml.etree.ElementTree as ET
                tree = ET.parse(V.M.OUT_DIR / report["exports"][kind])
                filename = write_xml(tree.getroot(), out, product, "Cortes de video e audio" if kind == "cortes" else "Marcadores").name
                exports[kind] = filename
    payload = {"produto": product, "origem": "Fatiador e troca de potes", "unidade": "milissegundos",
               "referencia": "Início do arquivo original. Para uma timeline editada, use Alinhar com a timeline.",
               "itens": items, "exports": exports, "pitch": analysis["pitch"],
               "instrucoes": "JSX de cortes: fatia áudio A1 usando QE, sem remoção ou ripple. Confira sequência e trilha. XML com cortes: sequência nova, vídeo e áudio divididos. Menções aproximadas só recebem marcadores."}
    (out / exports["json"]).write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    return payload


# ---------------------------------------------------------------- troca de preços e kits (sem IA)
NUMW = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
        "ten": 10, "eleven": 11, "twelve": 12, "um": 1, "uma": 1, "dois": 2, "duas": 2, "três": 3, "tres": 3,
        "quatro": 4, "cinco": 5, "seis": 6, "sete": 7, "oito": 8, "nove": 9, "dez": 10, "doze": 12}
WNUM_EN = {v: k for k, v in list(NUMW.items())[:12]}
KIT_NOUN = r"(?:bottles?|jars?|kits?|packs?|packages?|boxes|box|pouch(?:es)?|months?|units?|potes?|frascos?|caixas?|meses|m[eê]s)"
from plataforma.valores import RX_PRICE, currency, format_amount, input_amount, price_key
RX_QTY = re.compile(r"\b(?P<n>\d{1,2}|" + "|".join(NUMW) + r")(?P<sep>[\s-])(?P<adj>(?:free|extra|more|bonus|additional|full|grátis|gratuitos?)\s)?(?P<noun>" + KIT_NOUN + r")\b", re.I)
RX_BARE = re.compile(r"(?<![\w$.,-])(?<!phase )(?<!step )(?<!number )(?P<n>\d{1,2}|" + "|".join(NUMW) + r")(?![\w%-]|\.\d|,\d)"
                     r"(?!\s?(?:pm|am|p\.m|a\.m|%|weeks?|days?|months?|years?|hours?|minutes?|seconds?|times|x|insulin|shots?|pounds?|kg|lbs?|steps?|phases?|percent)\b)", re.I)
RX_UNIT = re.compile(r"^\W{0,3}(?:per|a|each|for each|/)\s?(?:bottle|jar|unit|kit|pack|month|frasco|pote|unidade)|^\W{0,3}each\b|^\W{0,3}cada\b", re.I)
KIT_CTX = re.compile(r"\b(?:bottles?|jars?|kits?|packs?|packages?|supply|order|price|discount|save|only|pay|free|potes?|frascos?|pre[çc]o)\b", re.I)


def _price_key(m):
    return price_key(m)


def _family(noun):
    n = noun.lower()
    if re.match(r"(month|mes|mês)", n):
        return "meses"
    if re.match(r"(kit|pack|package|box|caixa)", n):
        return "kits"
    return "frascos"


def _qty_val(t):
    return int(t) if t.isdigit() else NUMW.get(t.lower())


def detect_prices(d, start=None):
    """Valores e quantidades de kit citados na fala, com o contexto de cada um."""
    from plataforma import otimizacao as OT
    vals, qtys, kits, frs = {}, {}, [], []
    for sw in sentences(OT.price_words(d, start)):
        text = " ".join(w["text"] for w in sw)
        pm, qm = list(RX_PRICE.finditer(text)), list(RX_QTY.finditer(text))
        if not pm and (start is not None or not qm):
            continue
        kit_ctx = bool(qm) or bool(KIT_CTX.search(text))
        for m in pm:
            k = _price_key(m)
            symbol = currency(m)
            key = symbol+k if start is not None else k
            v = vals.setdefault(key, {"valor": k, "vezes": 0, "kit": False, "por_unidade": False, "exemplo": text[:160]})
            if start is not None:
                v.update(chave=key, moeda=symbol)
            v["vezes"] += 1
            v["kit"] = v["kit"] or kit_ctx
            if RX_UNIT.search(text[m.end():m.end() + 22]):
                v["por_unidade"] = True
        for m in qm if start is None else ():
            q = _qty_val(m.group("n"))
            if q is None:
                continue
            fam = _family(m.group("noun"))
            x = qtys.setdefault(f"{q}|{fam}", {"chave": f"{q}|{fam}", "qtd": q, "tipo": fam, "vezes": 0,
                                               "exemplo": text[:160], "formas": []})
            x["vezes"] += 1
            if m.group(0) not in x["formas"]:
                x["formas"].append(m.group(0))
            # preço mais próximo na mesma frase = provável preço deste kit
            if pm and fam != "meses":
                near = min(pm, key=lambda p: abs(p.start() - m.start()))
                kits.append({"qtd": q, "preco": _price_key(near),
                             "por_unidade": bool(RX_UNIT.search(text[near.end():near.end() + 22])), "frase": text[:160]})
        frs.append({"speaker": sw[0].get("speaker") or "A", "start": sw[0]["start"], "end": sw[-1]["end"], "text": text})
    seen, uniq = set(), []
    for k in kits:
        key = (k["qtd"], k["preco"], k["por_unidade"])
        if key not in seen:
            seen.add(key); uniq.append(k)
    return {"valores": sorted(vals.values(), key=lambda v: (not v["kit"], -v["vezes"])),
            "quantidades": sorted(qtys.values(), key=lambda q: (q["tipo"] == "meses", q["tipo"], q["qtd"])), "kits": uniq,
            "frases_com_valor": len(frs), "inicio_precos_ms": start}


def _fmt_new_price(orig, new):
    new = format_amount(new, currency(orig))
    if orig.group("brl") or orig.group("brl_word"):
        return f"R${new}" if orig.group("brl") else f"{new} {orig.group('brl_word')}"
    if orig.group("cur"):
        return f"{orig.group('cur')}{new}"
    return f"{new} {orig.group('word') or orig.group('spoken_currency')}"


KITS_TASK_LINE = re.compile(r'^\s*(?:valores\s*:)?\s*\d{1,2}\s*/', re.I)


def swap_prices(text, mapa_p, mapa_q):
    changed = []

    def rp(m):
        k = _price_key(m)
        value = str(mapa_p.get(currency(m)+k, mapa_p.get(k)) or "").strip()
        if not value:
            return m.group(0)
        new, symbol = input_amount(value)
        if symbol and symbol != currency(m):
            raise ValueError(f"A moeda de {value} é diferente da original ({m.group(0)}).")
        if Decimal(new) == Decimal(k):
            return m.group(0)
        out = _fmt_new_price(m, new)
        changed.append(f"{m.group(0)} → {out}")
        return out

    def rq(m):
        q = _qty_val(m.group("n"))
        new = (mapa_q.get(f"{q}|{_family(m.group('noun'))}") or "").strip()
        if q is None or not new or not new.isdigit() or int(new) == q:
            return m.group(0)
        n = int(new)
        num = m.group("n")
        word = num if num.isdigit() else None
        if word is None:
            w = WNUM_EN.get(n, str(n)) if num.lower() in WNUM_EN.values() else str(n)
            num_out = w.capitalize() if num[0].isupper() else w
        else:
            num_out = str(n)
        noun = m.group("noun")
        if m.group("sep") == " ":  # "3 bottles" ↔ "1 bottle"; com hífen ("6-bottle") fica no singular
            if n == 1 and noun.lower().endswith("s") and not noun.lower().endswith("ss"):
                noun = noun[:-1]
            elif n != 1 and not noun.lower().endswith("s"):
                noun = noun + "s"
        out = f"{num_out}{m.group('sep')}{m.group('adj') or ''}{noun}"
        changed.append(f"{m.group(0)} → {out}")
        return out

    original = text
    text = RX_PRICE.sub(rp, text)
    text = RX_QTY.sub(rq, text)
    olds = {int(k.split("|")[0]) for k, v in mapa_q.items() if (v or "").strip() and k.split("|")[1] != "meses"}
    rest = RX_PRICE.sub(" ", RX_QTY.sub(" ", original))
    revisar = [m.group(0) for m in RX_BARE.finditer(rest) if _qty_val(m.group("n")) in olds]
    return text, changed, revisar


def write_prices(out, d, mapa_p, mapa_q, do_cut, pad_ms=120, ignorar=()):
    from plataforma import otimizacao as OT
    only_values=OT.active(out)
    start=OT.price_start(out)
    if start is not None and mapa_q:
        raise ValueError('Nesta otimização você pode alterar apenas os preços da segunda metade.')
    res, ign, prev_ch = [], {int(x) for x in ignorar or []}, False
    for sw in sentences(OT.price_words(d,start)):
        text = " ".join(w["text"] for w in sw)
        new, ch, rev = swap_prices(text, mapa_p, mapa_q)
        # número solto só vira alerta em frase de oferta ou logo depois de uma frase que teve troca de kit
        if rev and not (ch or prev_ch or KIT_CTX.search(text)):
            rev = []
        prev_ch = bool(ch)
        if int(sw[0]["start"]) in ign:
            continue
        if ch or (rev and not only_values):
            res.append({"n": len(res) + 1, "speaker": sw[0].get("speaker") or "A", "start": sw[0]["start"],
                        "end": sw[-1]["end"], "text": text, "novo": new, "trocas": ch,
                        "revisar": [f"“{r}” pode ser quantidade de kit — confira" for r in rev]})
    n = len(res)
    nrev = sum(1 for r in res if r["revisar"])
    heading = '[PREÇOS DA SEGUNDA METADE]' if start is not None else '[TROCA DE PREÇOS E KITS]'
    resumo = (f"{heading}\n\nQuantas frases: {n}\n\nTempo estimado: {math.ceil(n / 15) + 1 if n else 0} horas"
              + (f"\n\nPara revisar à mão: {nrev}" if nrev else ""))
    (out / "precos_TROCA.txt").write_text(resumo + "\n\n" + "\n".join(f"{r['n']}. {r['text']}" for r in res) + "\n")
    (out / "precos_TROCA_NOVO.txt").write_text("\n".join(f"{r['n']}. [Speaker {r['speaker']}] {r['novo']}" for r in res) + "\n")
    src = next(iter(out.glob("_fonte.*")), None)
    aviso = None
    if do_cut and res:
        if src:
            folder = out / "FRASES_PRECOS"
            if folder.exists():
                shutil.rmtree(folder)
            folder.mkdir()
            for r in res:
                name = f"{r['n']:03d}_speaker{r['speaker']}_{ts_short(r['start'])}.mp3"
                padding = pad_ms if start is None else min(pad_ms, r['start']-start)
                cut_wav_then_mp3(src, r["start"], r["end"], folder / name, padding)
                r["file"] = f"FRASES_PRECOS/{name}"
        else:
            aviso = "Esta transcrição é antiga e não guardou o áudio original — transcreva de novo para cortar as frases."
    from plataforma.diagnostico import atomic_text
    payload = {"mapa_precos": mapa_p, "mapa_qtd": mapa_q, "resumo": resumo, "frases": res}
    if start is not None:
        payload.update(inicio_precos_ms=start, ignorar=sorted(ign))
    atomic_text(out / "precos_TROCA.json", json.dumps(payload, ensure_ascii=False, indent=2))
    return res, resumo, aviso


# ---------------------------------------------------------------- alinhar com a timeline do Premiere
def parse_srt(text):
    cues = []
    for b in re.split(r"\n\s*\n", text.replace("\r", "").strip()):
        ls = [l for l in b.strip().split("\n") if l.strip()]
        k = next((i for i, l in enumerate(ls) if "-->" in l), None)
        if k is None:
            continue
        m = re.search(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", ls[k])
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        a = ((g[0] * 60 + g[1]) * 60 + g[2]) * 1000 + g[3]
        z = ((g[4] * 60 + g[5]) * 60 + g[6]) * 1000 + g[7]
        txt = re.sub(r"<[^>]+>|\[[^\]]*\]", " ", " ".join(ls[k + 1:]))
        cues.append((a, z, txt))
    return cues


def srt_word_stream(cues):
    toks, times = [], []
    for a, z, txt in cues:
        ws = txt.split()
        tot = sum(len(w) for w in ws) or 1
        cum = 0
        for w in ws:
            n = norm(w)
            mid = a + (cum + len(w) / 2) / tot * (z - a)
            cum += len(w)
            if n:
                toks.append(n); times.append(mid)
    return toks, times


def tc(ms, fps):
    """Timecode HH:MM:SS:FF (com drop-frame ';' para 29.97/59.94)."""
    drop = abs(fps - 29.97) < 0.01 or abs(fps - 59.94) < 0.01
    nom = round(fps)
    frames = int(round(ms / 1000 * fps))
    if drop:
        d = 2 if nom == 30 else 4
        per10, per1 = nom * 600 - d * 9, nom * 60 - d
        q, r = divmod(frames, per10)
        frames += d * 9 * q + (d * ((r - d) // per1) if r > d else 0)
    f = frames % nom; sec = frames // nom
    sep = ";" if drop else ":"
    return f"{sec//3600:02d}:{sec//60%60:02d}:{sec%60:02d}{sep}{f:02d}"


def align_to_timeline(d, phrases, srt_text, fps):
    cues = parse_srt(srt_text)
    if not cues:
        raise ValueError("Não consegui ler esse .srt (confira se é o arquivo exportado do Premiere).")
    s_tok, s_t = srt_word_stream(cues)
    words = [w for w in d["words"] if norm(w["text"])]
    a_tok = [norm(w["text"]) for w in words]
    a_mid = [(w["start"] + w["end"]) / 2 for w in words]
    sm = SequenceMatcher(None, a_tok, s_tok, autojunk=False)
    pairs = []  # (índice da palavra no áudio, offset timeline - áudio em ms)
    for blk in sm.get_matching_blocks():
        for k in range(blk.size):
            pairs.append((blk.a + k, s_t[blk.b + k] - a_mid[blk.a + k]))
    pairs.sort()
    import bisect, statistics
    idx = [p[0] for p in pairs]
    out = []
    for ph in phrases:
        i0 = next((i for i, w in enumerate(words) if w["start"] >= ph["start"] - 2), 0)
        i1 = max(i for i, w in enumerate(words) if w["end"] <= ph["end"] + 2)
        inside = [o for i, o in pairs[bisect.bisect_left(idx, i0):bisect.bisect_right(idx, i1)]]
        conf = len(inside) / max(1, i1 - i0 + 1)
        if inside:
            off = statistics.median(inside)
        else:  # frase não achada no SRT: usa o deslocamento do trecho vizinho mais próximo
            j = bisect.bisect_left(idx, i0)
            near = [pairs[k][1] for k in (j - 1, j) if 0 <= k < len(pairs)]
            off = near[0] if len(near) == 1 else min(near, key=lambda o: abs(o)) if near else 0
        t_in, t_out = ph["start"] + off, ph["end"] + off
        status = "ok" if conf >= 0.6 else ("revisar" if conf >= 0.25 else "nao_encontrada")
        out.append({**{k: ph[k] for k in ("n", "speaker", "text") if k in ph}, "novo": ph.get("novo"),
                    "file": ph.get("file"), "audio_in": ph["start"], "audio_out": ph["end"],
                    "tl_in": max(0, round(t_in)), "tl_out": max(0, round(t_out)), "offset_ms": round(off),
                    "tc_in": tc(max(0, t_in), fps), "tc_out": tc(max(0, t_out), fps),
                    "confianca": round(conf, 2), "status": status})
    return out, round(sm.ratio(), 3)


def jsx_premiere(items):
    data = json.dumps([{"n": i["n"], "inS": round(i["tl_in"] / 1000, 3), "outS": round(i["tl_out"] / 1000, 3),
                        "label": f"TROCA {i['n']:03d} · {i['text'][:60]}", "novo": i.get("novo") or "",
                        "status": i["status"]} for i in items], ensure_ascii=False)
    return """// ============================================================================
// TROCA DE POTES — gerado pelo Fatiador de Speakers  (ExtendScript para Premiere Pro)
// Abra a SEQUÊNCIA da VSL no Premiere e rode este arquivo.
//
// MODE:
//   "MARCADORES"  -> só cria um marcador com duração em cada frase (não altera nada). COMECE POR AQUI.
//   "CORTAR"      -> corta (razor) o início e o fim de cada frase nas trilhas de áudio CUT_TRACKS.
//   "TROCAR"      -> corta, tira o áudio antigo (sem ripple) e coloca o áudio novo do MiniMax no lugar.
// Faça "Salvar como" do projeto antes de usar CORTAR/TROCAR. Cmd+Z desfaz.
// ============================================================================
var CFG = {
  MODE: "MARCADORES",
  AUDIO_TRACK: 0,          // trilha de áudio que recebe o áudio novo (0 = A1, 1 = A2, ...)
  CUT_TRACKS: [0],         // trilhas de áudio onde o trecho antigo é cortado/removido
  AUDIO_DIR: "",           // pasta com os áudios novos (001_..., 002_...). Vazio = o script pergunta.
  INCLUIR_REVISAR: false,  // true = também processa frases com alinhamento incerto
  TOL: 0.06                // tolerância em segundos para achar o trecho cortado
};
var ITEMS = __DATA__;
var FPS_TC = __FPS__;      // frame rate usado só para montar o timecode do corte

(function () {
  var seq = app.project.activeSequence;
  if (!seq) { alert("Abra a sequência da VSL e rode de novo."); return; }
  var log = [], feitos = 0;
  function pad3(n) { return (n < 10 ? "00" : (n < 100 ? "0" : "")) + n; }
  function p2(x) { return (x < 10 ? "0" : "") + x; }
  function tcOf(sec) {                      // timecode HH:MM:SS:FF (drop-frame em 29.97/59.94)
    var fps = FPS_TC, nom = Math.round(fps), fr = Math.round(sec * fps);
    var drop = (Math.abs(fps - 29.97) < 0.01 || Math.abs(fps - 59.94) < 0.01);
    if (drop) { var d = (nom === 30) ? 2 : 4, per10 = nom * 600 - d * 9, per1 = nom * 60 - d;
      var q = Math.floor(fr / per10), r = fr % per10;
      fr += d * 9 * q + (r > d ? d * Math.floor((r - d) / per1) : 0); }
    var s = Math.floor(fr / nom);
    return p2(Math.floor(s / 3600)) + ":" + p2(Math.floor(s / 60) % 60) + ":" + p2(s % 60) + (drop ? ";" : ":") + p2(fr % nom);
  }
  function usable(it) {
    if (it.status === "nao_encontrada") return false;
    if (it.status === "revisar" && !CFG.INCLUIR_REVISAR) return false;
    return true;
  }

  // ---------------- MARCADORES (sempre) ----------------
  for (var i = 0; i < ITEMS.length; i++) {
    var it = ITEMS[i];
    if (it.status === "nao_encontrada") { log.push(pad3(it.n) + ": não encontrada na timeline (pulada)"); continue; }
    var m = seq.markers.createMarker(it.inS);
    m.name = it.label;
    m.comments = (it.novo ? "NOVO: " + it.novo : "") + (it.status === "revisar" ? "  [REVISAR: alinhamento incerto]" : "");
    try { var t = new Time(); t.seconds = it.outS; m.end = t; } catch (e) {}
    feitos++;
  }

  // ---------------- CORTAR / TROCAR ----------------
  if (CFG.MODE === "CORTAR" || CFG.MODE === "TROCAR") {
    app.enableQE();
    var q = qe.project.getActiveSequence();
    var folder = null;
    if (CFG.MODE === "TROCAR") {
      folder = CFG.AUDIO_DIR ? new Folder(CFG.AUDIO_DIR) : Folder.selectDialog("Escolha a pasta com os áudios novos (001_..., 002_...)");
      if (!folder) { alert("Nenhuma pasta escolhida. Só os marcadores foram criados."); return; }
    }
    var cortadas = 0, trocadas = 0;
    for (var j = ITEMS.length - 1; j >= 0; j--) {      // do fim para o começo: o que já foi feito não desloca o que falta
      var x = ITEMS[j];
      if (!usable(x)) continue;
      // 1) razor no início e no fim, nas trilhas de áudio escolhidas
      var pts = [tcOf(x.inS), tcOf(x.outS)];
      for (var k = 0; k < pts.length; k++)
        for (var c = 0; c < CFG.CUT_TRACKS.length; c++)
          try { q.getAudioTrackAt(CFG.CUT_TRACKS[c]).razor(pts[k]); } catch (e) { log.push(pad3(x.n) + ": razor falhou (" + e + ")"); }
      cortadas++;
      if (CFG.MODE !== "TROCAR") continue;
      // 2) tira o áudio antigo (sem ripple) nas trilhas de corte
      for (var c2 = 0; c2 < CFG.CUT_TRACKS.length; c2++) {
        var tr = seq.audioTracks[CFG.CUT_TRACKS[c2]];
        for (var n = tr.clips.numItems - 1; n >= 0; n--) {
          var ci = tr.clips[n];
          if (ci.start.seconds >= x.inS - CFG.TOL && ci.end.seconds <= x.outS + CFG.TOL) { try { ci.remove(false, false); } catch (e) { log.push(pad3(x.n) + ": não removeu o trecho antigo"); } }
        }
      }
      // 3) acha o áudio novo, importa e coloca no ponto de entrada
      var files = folder.getFiles(pad3(x.n) + "_*");
      var f = null;
      for (var z = 0; z < files.length; z++) if (/\\.(mp3|wav|m4a|aif|aiff)$/i.test(files[z].name)) { f = files[z]; break; }
      if (!f) { log.push(pad3(x.n) + ": áudio novo não encontrado na pasta"); continue; }
      app.project.importFiles([f.fsName], true, app.project.getInsertionBin(), false);
      var item = null, kids = app.project.rootItem.children;
      for (var y = kids.numItems - 1; y >= 0; y--) if (kids[y].name === f.name || kids[y].name === f.name.replace(/\\.[^.]+$/, "")) { item = kids[y]; break; }
      if (!item) { log.push(pad3(x.n) + ": não consegui importar " + f.name); continue; }
      var dest = seq.audioTracks[CFG.AUDIO_TRACK];
      try { dest.overwriteClip(item, x.inS); } catch (e1) { try { var tt = new Time(); tt.seconds = x.inS; dest.overwriteClip(item, tt); } catch (e2) { log.push(pad3(x.n) + ": não colocou o áudio novo"); continue; } }
      try { var dur = item.getOutPoint().seconds - item.getInPoint().seconds; if (dur > (x.outS - x.inS) + 0.25) log.push(pad3(x.n) + ": áudio novo é " + (dur - (x.outS - x.inS)).toFixed(1) + "s mais longo que o espaço (pode cobrir o trecho seguinte)"); } catch (e3) {}
      trocadas++;
    }
    log.unshift("Marcadores: " + feitos + " | cortadas: " + cortadas + (CFG.MODE === "TROCAR" ? " | áudios trocados: " + trocadas : ""));
  } else {
    log.unshift("Marcadores criados: " + feitos + " (nenhum corte feito; troque CFG.MODE para CORTAR ou TROCAR).");
  }
  $.writeln(log.join("\\n"));
  alert(log.join("\\n"));
})();
""".replace("__DATA__", data)


# ---------------------------------------------------------------- pipeline
TRANSCRIPTION_MAX_WAIT_S = 3 * 3600


def resume_transcript(h, resume_key):
    """Devolve o ID de uma transcrição já enviada com o mesmo áudio e opções, se ainda servir."""
    from plataforma import transcricoes_pendentes as PEND
    tid = PEND.get(resume_key)
    if not tid:
        return None
    try:
        r = requests.get(f"{API}/transcript/{tid}", headers=h, timeout=60)
        if r.status_code == 200 and r.json().get("status") in ("queued", "processing", "completed"):
            return tid
    except (requests.RequestException, ValueError):
        # Sem rede agora: tenta de novo na consulta normal, sem perder o ID guardado.
        return tid
    PEND.forget(resume_key)
    return None


def transcribe(jid, src, lang, speakers, keyterms=(), resume_key=None):
    from plataforma import transcricoes_pendentes as PEND
    key = api_key()
    h = {"authorization": key}

    tid = resume_transcript(h, resume_key)
    if tid:
        set_state(jid, step="Retomando a transcrição já enviada ao AssemblyAI…", pct=10)
    else:
        tid = start_transcript(jid, h, src, lang, speakers, keyterms)
        PEND.remember(resume_key, tid)

    t0 = time.time()
    while True:
        r = requests.get(f"{API}/transcript/{tid}", headers=h, timeout=60)
        r.raise_for_status()
        d = r.json()
        if d["status"] == "completed":
            return d
        if d["status"] == "error":
            PEND.forget(resume_key)
            raise RuntimeError(f"AssemblyAI: {d.get('error')}")
        el = int(time.time() - t0)
        if el > TRANSCRIPTION_MAX_WAIT_S:
            raise RuntimeError("O AssemblyAI não terminou a transcrição em 3 horas. Envie o mesmo arquivo de novo para retomar sem pagar outra transcrição.")
        set_state(jid, step=f"Transcrevendo e separando speakers… ({el}s)",
                  pct=min(10 + el // 3, 60))
        time.sleep(3)


def start_transcript(jid, h, src, lang, speakers, keyterms=()):
    set_state(jid, step="Enviando arquivo para o AssemblyAI…", pct=5)
    with open(src, "rb") as f:
        r = requests.post(f"{API}/upload", headers=h, data=f, timeout=600)
    r.raise_for_status()
    url = r.json()["upload_url"]

    payload = {"audio_url": url, "speaker_labels": True, "punctuate": True, "format_text": True}
    if keyterms:
        payload["keyterms_prompt"] = list(keyterms)
    if lang and lang != "auto":
        payload["language_code"] = lang
    else:
        payload["language_detection"] = True
    if speakers:
        payload["speakers_expected"] = int(speakers)
    else:
        # sem número informado: exige pelo menos 2 vozes, senão áudios com narrador dominante
        # (depoimentos curtos) saem como um speaker só
        payload["speaker_options"] = {"min_speakers_expected": 2, "max_speakers_expected": 10}
    r = requests.post(f"{API}/transcript", headers={**h, "content-type": "application/json"},
                      json=payload, timeout=60)
    r.raise_for_status()
    return r.json()["id"]


def build_srt(utts, max_chars=84, max_ms=6000):
    """Legendas a partir das palavras de cada fala, quebrando por tamanho/tempo/pontuação."""
    cues = []
    for u in utts:
        cur = []
        for w in u.get("words", []):
            cur.append(w)
            text = " ".join(x["text"] for x in cur)
            dur = cur[-1]["end"] - cur[0]["start"]
            if len(text) >= max_chars or dur >= max_ms or re.search(r"[.?!]$", w["text"]) and len(text) > 25:
                cues.append((cur[0]["start"], cur[-1]["end"], u["speaker"], text)); cur = []
        if cur:
            cues.append((cur[0]["start"], cur[-1]["end"], u["speaker"], " ".join(x["text"] for x in cur)))
    out = []
    for i, (a, b, spk, t) in enumerate(cues, 1):
        out.append(f"{i}\n{ts_srt(a)} --> {ts_srt(b)}\n[{spk}] {t}\n")
    return "\n".join(out)


def split_utt(u, max_ms):
    """Divide uma fala em trechos de no máximo max_ms, cortando de preferência no fim de frase
    ou na maior pausa; nunca no meio de uma palavra. max_ms<=0 => fala inteira."""
    words = u.get("words") or []
    whole = [{"speaker": u["speaker"], "start": u["start"], "end": u["end"], "text": u["text"]}]
    if max_ms <= 0 or u["end"] - u["start"] <= max_ms or not words:
        return whole
    pieces, i = [], 0
    while i < len(words):
        start = words[i]["start"]
        if words[-1]["end"] - start <= max_ms:
            j = len(words)
        else:
            lim = max(k for k in range(i, len(words)) if words[k]["end"] - start <= max_ms) if words[i]["end"] - start <= max_ms else i
            cand = range(i, lim + 1)
            half = [k for k in cand if words[k]["end"] - start >= max_ms * 0.5]
            sent = [k for k in half if re.search(r"[.?!]$", words[k]["text"])]
            if sent:
                k = sent[-1]
            elif half and lim + 1 < len(words):
                k = max(half, key=lambda k: words[k + 1]["start"] - words[k]["end"] if k + 1 < len(words) else 0)
            else:
                k = lim
            j = k + 1
        seg = words[i:j]
        pieces.append({"speaker": u["speaker"], "start": seg[0]["start"], "end": seg[-1]["end"],
                       "text": " ".join(w["text"] for w in seg)})
        i = j
    if len(pieces) > 1 and pieces[-1]["end"] - pieces[-1]["start"] < 1500:  # sobra minúscula: cola no anterior
        last = pieces.pop(); pieces[-1]["end"] = last["end"]; pieces[-1]["text"] += " " + last["text"]
    return pieces


def cut(src, a_ms, b_ms, dst, pad_ms):
    a = max(0, a_ms - pad_ms) / 1000
    b = (b_ms + pad_ms) / 1000
    subprocess.run([FFMPEG, "-y", "-v", "error", "-ss", f"{a:.3f}", "-to", f"{b:.3f}", "-i", str(src),
                    "-vn", "-ac", "2", "-ar", "44100", "-c:a", "libmp3lame", "-q:a", "2", str(dst)],
                   check=True)


def concat(files, dst):
    lst = dst.with_suffix(".txt")
    lst.write_text("".join(f"file '{str(f).replace(chr(39), chr(39)+chr(92)+chr(39)+chr(39))}'\n" for f in files))
    subprocess.run([FFMPEG, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-c:a", "libmp3lame", "-q:a", "2", str(dst)], check=True)
    lst.unlink()


def start_project_file(src, name, prod):
    return start_transcription(src, name, "auto", prod)


from plataforma import squad_fluxo as _SQUAD_FLUXO  # noqa: E402
_SQUAD_FLUXO.PROJECT_STARTER, _SQUAD_FLUXO.UPLOADS = start_project_file, UPLOADS


def reuse_project(out, video, old):
    """Transcrição e leitura da imagem de um projeto anterior com o mesmo vídeo (o editor confirmou).

    Devolve a transcrição, ou None para transcrever normalmente quando o projeto anterior não serve mais."""
    from plataforma import projetos as PROJ
    try:
        meta = PROJ.read_meta(old)
        old_id = (meta.get('fonte') or {}).get('id') or (PROJ.video_id(PROJ._source_file(old)) if PROJ._source_file(old) else None)
        if not old_id or old_id != PROJ.video_id(video):
            raise ValueError('o vídeo é diferente')
        transcript = json.loads((old / "transcricao_bruta.json").read_text(encoding="utf-8"))
        if not transcript.get("utterances"):
            raise ValueError('a transcrição anterior está vazia')
    except (OSError, ValueError, TypeError) as error:
        print(f"Aviso: transcrição de {old.name} não reaproveitada ({error}); transcrevendo de novo.", flush=True)
        PROJ.write_meta(out, reaproveitamento={'de': old.name, 'erro': str(error)[:200]})
        return None
    copied = False
    identity = PROJ.source_identity_of(old)
    detection = old / "trocas/visuais/deteccao"
    if identity and identity[0] == video.stat().st_size and detection.is_dir():
        # Mesmo conteúdo: o vídeo novo recebe a mesma identidade (tamanho e data) do anterior, e toda a leitura da imagem
        # (OCR, intervalos e revisões) continua válida sem ler o vídeo de novo.
        os.utime(video, ns=(time.time_ns(), int(identity[1])))
        target = out / "trocas/visuais/deteccao"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(detection, target, dirs_exist_ok=True)
        copied = True
    PROJ.write_meta(out, reaproveitamento={'de': old.name, 'nome': meta.get('nome') or old.name, 'transcricao': True, 'leitura_imagem': copied})
    return transcript


def run_job(jid, src, orig_name, lang, speakers, pad_ms, min_ms, max_ms=0, prod=None, second_half=False, studio_started=None, demo_raw=None):
    started_studio = studio_started or time.time()
    started_wall = time.time()
    notification_start = time.monotonic()
    notification_status = 'erro'
    visual_scan = None
    optimize_prices = bool((prod or {}).get('precos_segunda_metade'))
    second_half = second_half or optimize_prices
    try:
        from plataforma import projetos as PROJ
        original_product = (prod or {}).get('product', '')
        new_product = (prod or {}).get('novo', '')
        folder_hint = original_product or (prod or {}).get('projeto') or Path(orig_name).stem
        out = STORAGE.current("fatiador") / PROJ.folder_name(folder_hint, new_product)
        try:
            out.mkdir(parents=True)
        except FileExistsError:
            out = out.with_name(out.name + '_' + uuid.uuid4().hex[:8])
            out.mkdir(parents=True)
        PROJ.create_meta(out, original_product, new_product)
        if prod and prod.get("squad"):
            from plataforma import squad as SQ
            try:
                SQ.link_project(out, prod["squad"])
                if prod.get('squad_identidade'):
                    _SQUAD_FLUXO.save_task(out, prod['squad_identidade'])
            except (ValueError, OSError) as error:
                print(f"Aviso: não foi possível ligar o projeto à task do Squad: {error}", flush=True)
        video = out / f"_fonte{src.suffix}"
        shutil.move(str(src), str(video))
        reused = None
        if (prod or {}).get('reaproveitar'):
            set_state(jid, step="Reaproveitando a transcrição do projeto anterior…", pct=3)
            reused = reuse_project(out, video, Path(prod['reaproveitar']))
        try:
            PROJ.record_source(out, video, lang, second_half)
        except OSError as error:
            print(f"Aviso: não foi possível identificar o vídeo do projeto: {error}", flush=True)
        if prod is not None and not prod.get('otimizacao') and prod.get('auto_visual', True):
            from plataforma import deteccao_visual as DV
            try:
                visual_scan = DV.start_early(out)
            except (OSError, ValueError):
                # A busca visual completa ainda pode ser iniciada após a transcrição.
                pass
        set_state(jid, step="Extraindo somente o áudio da segunda metade…" if second_half else "Extraindo somente o áudio do arquivo inteiro…", pct=3)
        asr_src, selection = RECORTE.prepare(video, FFMPEG, PLATAFORMA.M.FFPROBE, second_half, target=src.with_suffix(".transcricao.mp3"))
        set_state(jid, recorte_transcricao=selection)
        from plataforma.mencoes import names as product_names
        hints = (prod or {})
        terms = [] if hints.get('otimizacao') else product_names(hints.get('product'), hints.get('aliases'))
        terms = list({t.casefold(): t for t in reversed(terms[:20]) if 3 <= len(t) <= 50}.values())
        if reused is not None:
            # Mesma VSL já transcrita em outro projeto: nada vai ao serviço de transcrição (a transcrição já está nos tempos do vídeo).
            d = reused
        else:
            if demo_raw is not None:
                # Projeto de demonstração: a transcrição já vem pronta e nada é enviado ao serviço.
                set_state(jid, step="Lendo a transcrição de demonstração…", pct=40)
                raw = demo_raw
            else:
                resume_key = None
                try:
                    from plataforma import transcricoes_pendentes as PEND
                    # O vídeo já foi movido para o projeto: a identificação usa o arquivo de lá (antes lia o caminho antigo
                    # e falhava, e a transcrição já paga nunca era reaproveitada ao repetir).
                    resume_key = PEND.fingerprint(video, {"lang": lang, "speakers": speakers, "segunda_metade": bool(second_half), "keyterms": terms})
                except OSError:
                    pass
                raw = transcribe(jid, asr_src, lang, speakers, keyterms=terms, resume_key=resume_key) if terms else transcribe(jid, asr_src, lang, speakers, resume_key=resume_key)
            d = RECORTE.restore_times(raw, selection)
        if demo_raw is not None:
            from plataforma import demonstracao as DEMO
            set_state(jid, step="Preparando os takes de demonstração…", pct=63)
            DEMO.mark(out, (prod or {}).get('demonstracao', 'sintetico'))
        if prod and prod.get("otimizacao"):
            from plataforma import otimizacao as OT
            OT.prepare(out,prod["product"],start=selection['inicio_ms'] if optimize_prices else None)
            title = next((line.strip() for line in str(prod.get("tarefa") or "").splitlines() if line.strip()), "")
            PROJ.write_meta(out, tipo="otimizacao", nome=(title[:120] if title and not KITS_TASK_LINE.match(title)
                                                         else f"{prod['product']} · Otimização"))
        if prod and 'nomenclatura' in prod:
            from plataforma import identidade_entrega as ID
            ID.save(out,prod['nomenclatura'])
            EQUIPE_API.project_created(out,prod.get('editor_profile'),prod['nomenclatura']['editor'])
        utts = d.get("utterances") or []
        if not utts:
            raise RuntimeError("A transcrição voltou sem separação de speakers (áudio curto ou sem fala?).")

        set_state(jid, step="Salvando transcrição…", pct=65)
        from plataforma.diagnostico import atomic_text
        atomic_text(out / "transcricao_bruta.json", json.dumps(d, ensure_ascii=False, indent=2))
        atomic_text(out / "transcricao_speakers.txt",
            "\n\n".join(f"[{ts_short(u['start'])}] [Speaker {u['speaker']}] {u['text']}" for u in utts))
        atomic_text(out / "transcricao_texto_corrido.txt", d.get("text") or "")
        atomic_text(out / "legendas.srt", build_srt(utts))

        # decodifica uma vez para WAV: corte preciso e sem erro do encoder no fim do arquivo
        wav = src.with_suffix(".work.wav")
        if not optimize_prices:
            set_state(jid, step="Preparando áudio para os cortes…", pct=66)
            subprocess.run([FFMPEG, "-y", "-v", "error", "-i", str(asr_src), "-vn", "-ac", "1", "-ar", "24000",
                            "-c:a", "pcm_s16le", str(wav)], check=True)

        speakers_found = sorted({u["speaker"] for u in utts})
        pieces = [] if optimize_prices else [p for u in utts for p in split_utt(u, max_ms)]
        clips, total = [], len(pieces)
        per_spk = {s: [] for s in speakers_found}
        for i, u in enumerate(pieces, 1):
            set_state(jid, step=f"Fatiando trechos… {i}/{total}", pct=65 + int(30 * i / total))
            if u["end"] - u["start"] < min_ms:
                continue
            folder = out / f"SPEAKER_{u['speaker']}"
            folder.mkdir(exist_ok=True)
            name = f"{i:03d}_{ts_short(u['start'])}_{slug(u['text'])}.mp3"
            cut(wav, max(0, u["start"] - selection["inicio_ms"]), max(0, u["end"] - selection["inicio_ms"]), folder / name, pad_ms)
            per_spk[u["speaker"]].append(folder / name)
            clips.append({"n": i, "speaker": u["speaker"], "start": u["start"], "end": u["end"],
                          "text": u["text"], "file": f"SPEAKER_{u['speaker']}/{name}"})

        produto_confirmado = bool((prod or {}).get('product'))
        frases, resumo_f, detectado, confirmar_nome = None, None, None, None
        if prod is not None and not prod.get("otimizacao") and not optimize_prices:
            from plataforma import nome_produto as NP
            squad_prices = ""
            if prod.get("esteira"):
                # A task virou otimização no Squad enquanto a VSL transcrevia: já segue só com os preços.
                from plataforma import esteira as ESTEIRA
                current = ESTEIRA.load().get(prod["esteira"]) or {}
                if current.get("tipo_trabalho") == "otimizacao":
                    squad_prices = current.get("produto_novo") or prod.get("novo") or "Otimização de preços"
                    if isinstance(prod.get("automatico"), dict):
                        prod = {**prod, "automatico": {**prod["automatico"], "pasta": "", "forma": {"ativo": False},
                                                       "demanda": current.get("oferta") or prod["automatico"].get("demanda", "")}}
            if squad_prices or NP.keeps_product(d, prod):
                # A VSL já fala do produto novo (ex.: VSL MOD do próprio funil): nada a trocar, só os preços.
                from plataforma import otimizacao as OT
                set_state(jid, step=("No Squad esta task é otimização" if squad_prices else "A VSL já fala do produto novo")
                          + ": só os preços serão ajustados…", pct=93)
                prod = {**prod, "otimizacao": True, "otimizacao_detectada": not squad_prices,
                        "product": squad_prices or prod["novo"], "novo": squad_prices or prod["novo"], "aliases": ""}
                OT.prepare(out, prod["product"])
                PROJ.write_meta(out, tipo="otimizacao", nome=f"{prod['product']} · Otimização")
                if prod.get("esteira"):
                    from plataforma import esteira as ESTEIRA
                    try:
                        ESTEIRA.update(prod["esteira"], tipo_trabalho="otimizacao", **({} if squad_prices else {"otimizacao_detectada": True}))
                    except ValueError:
                        pass
        if prod is not None and not prod.get("otimizacao"):
            # O nome do produto antigo é conferido com a transcrição ANTES de buscar as frases (todos os fluxos).
            from plataforma import nome_produto as NP
            set_state(jid, step="Conferindo o nome do produto original na transcrição…", pct=93)
            if not prod.get("product"):
                detectado = detect_product(d)
            suggestion, learned = NP.check(d, prod)
            if suggestion:
                # Salva só no fim (depois do estúdio e da busca visual): antes disso o projeto ainda está sendo
                # montado e uma confirmação nesse meio seria desfeita pelo próprio processamento.
                confirmar_nome = NP.waiting_state(prod, suggestion, new_product, pad_ms)
                prod = {**prod, "product": "", "aliases": ""}
                produto_confirmado = False
                PROJ.write_meta(out, nome=PROJ.display_name('', new_product, out.name), produto='')
            elif learned:
                # Grafias já confirmadas deste produto em VSLs anteriores (ficha): entram na busca como o nome.
                prod = {**prod, "aliases": ", ".join(merge_spellings(prod.get("aliases", ""), learned))}
        if prod and prod.get("otimizacao"):
            frases=[]
            resumo_f="Informe os novos preços em Falas." if optimize_prices else (
                f"A VSL já fala de {prod['product']}: só os preços e kits mudam. Informe os valores novos na etapa Falas."
                if prod.get("otimizacao_detectada") else
                "Otimização de preços e kits: informe os valores novos na etapa Falas. Menções ao produto não foram buscadas.")
            if prod.get("tarefa"):
                from plataforma import otimizacao as OT
                set_state(jid, step="Adaptando os preços dos kits da task…", pct=94)
                adapted = OT.adapt_task(out, prod["tarefa"])
                resumo_f = ("Preços dos kits adaptados pela task. Confira o antes e depois e aprove."
                            if adapted.get("adaptado") else "Não consegui adaptar a task automaticamente: " + adapted.get("erro_tarefa", ""))
        elif prod and prod.get("product"):
            set_state(jid, step="Achando as frases com o nome do produto…", pct=94)
            frases, resumo_f = write_phrases(
                out, d, prod["product"], prod.get("aliases", ""), prod.get("novo", ""), prod.get("cut", True), pad_ms,
                progress=lambda i, n: set_state(jid, step=f"Cortando frases do produto… {i}/{n}"))

        set_state(jid, step="Juntando as falas de cada speaker…", pct=96)
        summary = []
        for s, files in per_spk.items():
            dur = sum(c["end"] - c["start"] for c in clips if c["speaker"] == s)
            entry = {"speaker": s, "falas": len(files), "duracao_s": round(dur / 1000, 1), "completo": None}
            if files:
                dst = out / f"SPEAKER_{s}_TODAS_AS_FALAS.mp3"
                concat(files, dst)
                entry["completo"] = dst.name
            summary.append(entry)
        (out / "resumo.json").write_text(json.dumps({"arquivo": orig_name, "idioma": d.get("language_code"),
                                                     "speakers": summary, "falas": clips, "recorte_transcricao": selection},
                                                    ensure_ascii=False, indent=2))
        from plataforma import studio as STUDIO
        STUDIO.create(out, started_studio)
        # Falhas da busca visual não podem converter uma transcrição concluída em erro.
        from plataforma import deteccao_visual as DV, trocas as TROCAS
        try:
            DV.write(out, DV.load(out) | {'automatico': (prod or {}).get('auto_visual', True),
                                         'nome_confirmado': produto_confirmado})
            if prod and not prod.get('otimizacao') and prod.get('product'):
                if not TROCAS.plan_path(out).exists(): TROCAS.build(out, prod['product'])
                if not prod.get('automatico'):DV.automatic(out, prod.get('auto_visual', True))
        except Exception as visual_error:
            from plataforma.diagnostico import redact
            DV.write(out, DV.load(out) | {'auto_erro': redact(str(visual_error))})
        if confirmar_nome:
            from plataforma import nome_produto as NP
            NP.save(out, confirmar_nome)
            confirmar_nome = NP.public(out)
        if prod and prod.get('automatico'):
            from plataforma import automatico as AUTO
            if confirmar_nome:
                from plataforma import nome_produto as NP
                if not NP.pending(out):
                    # Confirmado enquanto o projeto terminava de ser montado: segue com o nome confirmado.
                    confirmar_nome = None
                    prod = {**prod, "product": PROJ.read_meta(out).get('produto', '')}
            try:
                if prod.get('esteira'):
                    from plataforma import esteira as ESTEIRA
                    ESTEIRA.initialize_transcribed(prod['esteira'], out, prod['automatico'], prod.get('product'),
                                                   name_pending=bool(confirmar_nome))
                else:
                    AUTO.initialize(out, prod['automatico'], prod.get('product'), name_pending=bool(confirmar_nome))
            except (OSError, ValueError):
                # A transcrição e a configuração já foram salvas. O projeto pode retomar pela interface.
                pass
        set_state(jid, status="done", step="Pronto!", pct=100, folder=out.name,
                  language=d.get("language_code"), speakers=summary, clips=clips,
                  frases=frases, resumo_frases=resumo_f, produto=(prod or {}).get("product"),
                  produto_aliases=(prod or {}).get("aliases"), detectado=detectado, produto_confirmar=confirmar_nome,
                  produto_novo=(prod or {}).get("novo"),
                  duration=round((d.get("audio_duration") or 0)), recorte_transcricao=selection, metricas=RECORTE.metrics(frases or [], selection["duracao_original_s"]))
        notification_status = 'concluido'
        if (prod or {}).get('esteira'):
            from plataforma import esteira as ESTEIRA
            try:ESTEIRA.transcription_done(prod['esteira'], out.name)
            except OSError:pass
        if (prod or {}).get('editor_profile'):
            try:
                from plataforma import relatorio_ripagem
                relatorio_ripagem.record_operation(out, jid, 'transcricao', notification_status, time.monotonic() - notification_start, inicio=started_wall)
            except OSError:
                pass
    except Exception as e:  # noqa: BLE001
        set_state(jid, status="error", step=str(e), pct=100)
    finally:
        if (prod or {}).get("squad"):
            from plataforma import squad as SQ
            SQ.preparation_ended(prod["squad"])
        if notification_status == 'erro' and visual_scan:
            PLATAFORMA.M.cancel_job(visual_scan.id)
        for f in (src, src.with_suffix(".work.wav"), src.with_suffix(".transcricao.mp3")):
            try:
                f.unlink()
            except OSError:
                pass
        _record_transcription(jid, notification_status, notification_start, out=locals().get('out'),
                              audio_s=(locals().get('d') or {}).get('audio_duration') if isinstance(locals().get('d'), dict) else None,
                              provider='assemblyai',
                              error=JOBS.get(jid, {}).get('step') if notification_status == 'erro' else None)
        if not (prod or {}).get('automatico') or notification_status == 'erro':
            from plataforma import notificacoes
            notificacoes.finished('Transcrição e separação de falas', notification_status, time.monotonic() - notification_start)


def start_transcription(src, name, lang, prod, speakers='', pad=120, min_ms=300):
    """Inicia a transcrição de um arquivo que já passou pela importação local."""
    api_key()
    jid = uuid.uuid4().hex[:10]
    with STORAGE.LOCK:
        if STORAGE.MAINTENANCE:
            raise ValueError('Aguarde a limpeza terminar antes de transcrever.')
        JOBS[jid] = {"status": "running", "step": "Arquivo recebido", "pct": 2, "name": name}
        threading.Thread(target=run_job, args=(jid, Path(src), name, lang, speakers, pad, min_ms, 0, prod, False, prod.get("studio_started") or time.time()), daemon=True).start()
    return jid


def recheck_automatic_mentions(out, plan):
    raw = json.loads((out / 'transcricao_bruta.json').read_text())
    product, aliases, destination = plan['produto'], plan.get('produto_aliases', ''), plan.get('produto_novo', '')
    rows, _ = find_phrases(raw, product, aliases, destination)
    if not any(row.get('mencoes_revisar') for row in rows):
        return plan
    write_phrases(out, raw, product, aliases, destination, False, 0)
    from plataforma import trocas as T
    return T.build(out, product, plan.get('incluir_precos', False))


from plataforma import automatico as AUTOMATICO
AUTOMATICO.RECHECK_MENTIONS = recheck_automatic_mentions
from plataforma import esteira as ESTEIRA, esteira_api as ESTEIRA_API
ESTEIRA.SEARCH_PRODUCT = write_phrases
from plataforma import nome_produto as NOME_PRODUTO
NOME_PRODUTO.SEARCH_PRODUCT = write_phrases
ESTEIRA.STARTER, ESTEIRA.TRANSCRIPTIONS, ESTEIRA.UPLOADS = start_transcription, JOBS, UPLOADS


# ---------------------------------------------------------------- servidor
class _Body:
    """Corpo do pedido. Uma rota que recusa um envio sem lê-lo (arquivo do tipo errado) deixaria bytes no socket: ao fechar,
    o sistema derruba a conexão (no Mac, sempre) e a tela mostra "falha de rede" em vez da mensagem. O resto é descartado."""
    LIMIT = 256 * 1024 * 1024  # acima disso, mais barato deixar a conexão cair do que receber o arquivo inteiro

    def __init__(self, raw, size):
        self.raw, self.left = raw, max(0, size)

    def read(self, n=-1):
        if self.left <= 0:
            return b''
        data = self.raw.read(self.left if n is None or n < 0 else min(n, self.left))
        self.left -= len(data)
        if not data:
            self.left = 0
        return data

    def readline(self, limit=-1):
        if self.left <= 0:
            return b''
        data = self.raw.readline(self.left if limit is None or limit < 0 else min(limit, self.left))
        self.left -= len(data)
        if not data:
            self.left = 0
        return data

    def discard(self):
        if not 0 < self.left <= self.LIMIT:
            return
        try:
            while self.read(1 << 20):
                pass
        except OSError:
            pass

    def __getattr__(self, name):
        return getattr(self.raw, name)


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json"):
        notice = getattr(self, '_task_notice', None)
        if notice:
            self._task_notice = None
            from plataforma import notificacoes
            title, start = notice
            notificacoes.finished(title, 'concluido' if 200 <= code < 300 else 'erro', time.monotonic() - start, body)
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def local_request(self):
        from plataforma.diagnostico import local_request
        if local_request(self.headers, self.server.server_address[1]):return True
        self.send(403, {"erro": "Acesso permitido somente pelo próprio Ripagem Maker neste computador."})
        return False

    def telemetry_report(self, query):
        """Relatório de uso em HTML. fonte=equipe (administrador, via Supabase) ou fonte=local."""
        from urllib.parse import parse_qs
        from datetime import timedelta, timezone as tz
        from plataforma import telemetria, telemetria_relatorio as TR, equipe_auth
        q = parse_qs(query)
        try:
            days = max(1, min(365, int(q.get('dias', ['30'])[0])))
        except ValueError:
            days = 30
        source = q.get('fonte', ['equipe'])[0]
        note = ''
        try:
            if source == 'equipe':
                telemetria.schedule_sync()
                since = (datetime.now(tz.utc) - timedelta(days=days)).isoformat(timespec='seconds')
                data = equipe_auth.get_telemetry(since)
                report = TR.aggregate(data['eventos'], data['nomes'], source='equipe')
            else:
                report = TR.aggregate(telemetria.local_events(days), source='local')
        except equipe_auth.AuthError as error:
            report = TR.aggregate(telemetria.local_events(days), source='local')
            note = str(error)
        page = TR.render(report)
        if note:
            page = page.replace('<main>', '<main><p style="padding:10px 14px;border:1px solid #f2a600;border-radius:8px">'
                                'Mostrando só os dados deste computador: ' + html.escape(note) + '</p>', 1)
        if q.get('formato', [''])[0] == 'json':
            return self.send(200, report)
        return self.send(200, page.encode('utf-8'), 'text/html; charset=utf-8')

    def do_GET(self):
        H._guarded(self, lambda: H._do_GET(self))

    def do_POST(self):
        H._guarded(self, lambda: H._do_POST(self))

    def _guarded(self, handler):
        """Uma rota que quebra responde com uma mensagem, em vez de fechar a conexão sem resposta."""
        raw = self.rfile
        try:
            size = int(self.headers.get('Content-Length', 0) or 0)
        except ValueError:
            size = 0
        self.rfile = body = _Body(raw, size)
        try:
            handler()
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            import traceback
            traceback.print_exc()
            bad_input = isinstance(e, (ValueError, AttributeError, TypeError, KeyError))
            message = str(e) if isinstance(e, ValueError) and str(e) else (
                "Pedido inválido para esta tela." if bad_input else "Erro inesperado no servidor local. Tente de novo.")
            try:
                self.send(400 if bad_input else 500, {"erro": message})
            except Exception:
                pass
        finally:
            self.body_read = size - body.left  # o que a rota leu (o portão de login não lê nada antes de autorizar)
            body.discard()
            self.rfile = raw

    def _do_GET(self):
        if not self.local_request():return
        p = urlparse(self.path)
        if EQUIPE_API.handle(self, 'GET', p.path):return
        if not EQUIPE_API.authorize(self, 'GET', p.path):return
        if ESTEIRA_API.handle(self, 'GET', p.path):return
        from plataforma import squad_api as SQUAD_API
        if SQUAD_API.handle(self, 'GET', p.path + ('?' + p.query if p.query else '')):return
        if p.path == '/api/telemetria/relatorio':
            return self.telemetry_report(p.query)
        from plataforma import ferramentas_api as FERR
        if FERR.handle(self, "GET", lambda: list(JOBS.values())):return
        if p.path == '/api/limpeza':
            from plataforma import limpeza
            return self.send(200,limpeza.status())
        if p.path == '/api/integracoes':
            from plataforma import credenciais
            return self.send(200,credenciais.overview())
        if p.path == '/api/atualizacoes/disponivel':
            from plataforma import atualizacoes, equipe_auth
            try:
                return self.send(200, atualizacoes.available())
            except equipe_auth.AuthError as error:
                return self.send(error.status_code, {'erro': str(error)})
            except ValueError as error:
                return self.send(502, {'erro': str(error)})
        if p.path == '/api/versao':
            from plataforma import atualizacoes
            return self.send(200,atualizacoes.status(runtime=RUNTIME_VERSION))
        if p.path == '/api/assembly-chave':
            from plataforma import credenciais
            return self.send(200,credenciais.status())
        if p.path == "/api/ajustes":
            from plataforma import acelerador_ocr, recursos_leitura, transcricao_gpu
            return self.send(200, STORAGE.status() | {'uso_computador': recursos_leitura.mode(), 'acelerador_ocr': acelerador_ocr.status(), 'transcricao_gpu': transcricao_gpu.status()})
        if p.path == "/api/demonstracao":
            from plataforma import demonstracao as DEMO
            from urllib.parse import parse_qs
            name = (parse_qs(p.query).get('pasta') or [''])[0]
            current = DEMO.existing()
            result = {'demonstracao': False, 'existente': current.name if current else ''}
            if name:
                out = STORAGE.job_folder(name)
                if STORAGE.is_job(out):
                    result |= DEMO.info(out)
            return self.send(200, result)
        if p.path.startswith('/fatiador/visual-media/'):
            try:
                from plataforma import visuais as VIS
                parts=unquote(p.path[len('/fatiador/visual-media/'):]).split('/')
                if len(parts)!=2:raise ValueError('Material inválido.')
                out=STORAGE.job_folder(parts[0])
                if not STORAGE.is_job(out):raise ValueError('Trabalho não encontrado.')
                state=VIS.load(out);asset=next((a for a in state['assets'] if a['id']==parts[1]),None)
                if not asset:raise ValueError('Material não encontrado.')
                file=Path(asset['path']).resolve()
                if not file.is_relative_to(Path(state['root']).resolve()) or not file.is_file():raise ValueError('Material indisponível.')
                return PLATAFORMA._send_file(self,file)
            except (ValueError,KeyError,TypeError) as e:return self.send(404,{'erro':str(e)})
        if p.path == "/fatiador/salvos":
            folders = list(dict.fromkeys(d.name for d in sorted((d for root in STORAGE.roots("fatiador") if root.exists() for d in root.iterdir()), key=lambda d: d.stat().st_mtime, reverse=True)
                       if d.is_dir() and (d / "transcricao_bruta.json").exists() and (d / "resumo.json").exists()))
            details=[]
            from plataforma import trocas as T
            for name in folders[:12]:
                out=STORAGE.job_folder(name)
                try:
                    plan=T.load(out);selected=[r for r in plan['itens'] if r.get('aprovado')];ready=bool(selected) and all(r.get('audio',{}).get('aprovado') for r in selected)
                    details.append({'pasta':name,'produto':plan.get('produto_novo') or plan.get('produto'),'atualizado':out.stat().st_mtime,'etapa':'Takes / entrega' if ready else 'Falas'})
                except (OSError,ValueError,KeyError):details.append({'pasta':name,'produto':name,'etapa':'Transcrição'})
            return self.send(200, {"pastas": folders,"trabalhos":details})
        if p.path == "/fatiador":
            return self.send(200, (BASE / "index.html").read_bytes(), "text/html; charset=utf-8")
        if p.path == "/api/desktop/status":
            from plataforma import ml_core as _desktop_jobs
            active = sum(j.get("status") in ("running", "queued", "processando", "fila") for j in list(JOBS.values()))
            active += sum(j.status in ("na_fila", "fila", "executando", "running", "queued", "processando") for j in list(_desktop_jobs.JOBS.values()))
            from plataforma import atualizacoes
            return self.send(200, {"ativas": active, "atualizacao_pendente": atualizacoes.PENDING})
        if PLATAFORMA.handle(self, "GET"):
            return
        if p.path.startswith("/status/"):
            jid = p.path.split("/")[-1]
            return self.send(200, JOBS.get(jid, {"status": "error", "step": "job não encontrado"}))
        if p.path.startswith("/fatiador/baixar-projeto/"):
            try:
                out = STORAGE.job_folder(unquote(p.path.rsplit("/",1)[1]))
                if not STORAGE.is_job(out):
                    return self.send(404, {"erro": "Projeto não encontrado."})
                target = out.parent / (out.name + ".zip")
                tmp = target.with_name("." + uuid.uuid4().hex + ".zip.tmp")
                try:
                    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_STORED) as z:
                        for entry in out.rglob("*"):
                            if entry.is_file() and not entry.is_symlink() and entry.resolve().is_relative_to(out.resolve()):
                                z.write(entry, entry.relative_to(out))
                    tmp.replace(target)
                finally:
                    tmp.unlink(missing_ok=True)
                return PLATAFORMA._send_file(self, target, download=True)
            except (ValueError, OSError) as e:
                return self.send(400, {"erro": "Não foi possível preparar o ZIP do projeto: " + str(e)})
        if p.path.startswith("/files/"):
            rel = unquote(p.path[len("/files/"):])
            f = STORAGE.resolve("fatiador",rel)
            if not any(f.is_relative_to(root) for root in STORAGE.roots("fatiador")) or not f.is_file():
                return self.send(404, {"erro": "não encontrado"})
            return PLATAFORMA._send_file(self,f,download='dl=1' in (p.query or ''))
        if p.path.startswith("/open/"):
            rel = unquote(p.path[len("/open/"):])
            f = STORAGE.resolve("fatiador",rel)
            if not any(f.is_relative_to(root) for root in STORAGE.roots("fatiador")) or not f.exists():return self.send(404,{'erro':'Pasta ou arquivo não encontrado: '+str(f)})
            try:
                from plataforma.sistema import abrir
                abrir(f)
                return self.send(200,{'ok':True,'arquivo':str(f)})
            except OSError:return self.send(400,{'erro':'Não foi possível abrir. Copie o caminho: '+str(f)})
        self.send(404, {"erro": "rota inválida"})

    def _do_POST(self):
        if not self.local_request():return
        p = urlparse(self.path)
        if EQUIPE_API.handle(self, 'POST', p.path):return
        if not EQUIPE_API.authorize(self, 'POST', p.path):return
        from plataforma import squad_api as SQUAD_API
        if SQUAD_API.handle(self, 'POST', p.path):return
        if p.path == '/api/telemetria':
            try:
                size = int(self.headers.get('Content-Length', 0))
                if not 0 < size <= 512_000:
                    raise ValueError('Lote de eventos inválido.')
                from plataforma import telemetria
                return self.send(200, telemetria.from_browser(json.loads(self.rfile.read(size))))
            except (ValueError, UnicodeError) as e:
                return self.send(400, {'erro': str(e)})
        from plataforma import atualizacoes, notificacoes
        if p.path in notificacoes.SYNC_TASKS:
            self._task_notice = (notificacoes.SYNC_TASKS[p.path], time.monotonic())
        if atualizacoes.PENDING:return self.send(409,{'erro':'Atualização aplicada. Feche e abra o aplicativo antes de continuar.'})
        if p.path == '/upload/check':
            from plataforma.uploads import check
            try:
                size = int(self.headers.get('Content-Length', 0))
                if not 0 < size <= 1024:raise ValueError('Consulta de envio inválida. Selecione o arquivo novamente.')
                body = json.loads(self.rfile.read(size))
                if not isinstance(body, dict):raise ValueError('Consulta de envio inválida.')
                return self.send(200, check(body.get('bytes'), UPLOADS))
            except (ValueError, TypeError, OSError) as error:
                return self.send(400, {'erro': str(error)})
        if p.path in ('/api/atualizar', '/api/atualizacoes/instalar'):
            from plataforma import equipe_auth, limpeza
            def update_wait():
                tasks = [j.title for j in list(PLATAFORMA.M.JOBS.values()) if j.status in ('na_fila', 'executando')]
                tasks.extend('Transcrição' for j in list(JOBS.values()) if j.get('status') == 'running')
                if STORAGE.MAINTENANCE:
                    tasks.append('Manutenção do armazenamento')
                return self.send(409, {'erro': 'Aguardando as tarefas terminarem.', 'aguardar': True,
                                       'tarefas': list(dict.fromkeys(tasks))[:5]})
            try:
                expected = None
                size = int(self.headers.get('Content-Length', 0))
                if p.path.endswith('/instalar'):
                    if not 0 < size <= 1024:
                        raise ValueError('Informe a versão disponível.')
                    body = json.loads(self.rfile.read(size))
                    expected = body.get('versao') if isinstance(body, dict) else None
                    atualizacoes.number(expected)
                    if limpeza.active(legacy=JOBS.values()) or STORAGE.MAINTENANCE:
                        return update_wait()
                    data = atualizacoes.fetch_available(expected)
                else:
                    if not 0 < size <= atualizacoes.MAX_BYTES:
                        raise ValueError('Escolha um ZIP de atualização com até 25 MB.')
                    data = self.rfile.read(size)
                    if len(data) != size:
                        raise ValueError('Upload incompleto.')
                with STORAGE.LOCK:
                    if atualizacoes.PENDING:
                        return self.send(409, {'erro': 'Reabra o aplicativo para concluir a atualização.'})
                    if STORAGE.MAINTENANCE or limpeza.active(legacy=JOBS.values()):
                        return update_wait()
                    STORAGE.MAINTENANCE = True
                    try:
                        result = atualizacoes.apply(data, expected=expected)
                    finally:
                        STORAGE.MAINTENANCE = False
                return self.send(200, result)
            except equipe_auth.AuthError as error:
                return self.send(error.status_code, {'erro': str(error)})
            except (ValueError, OSError) as error:
                return self.send(400, {'erro': str(error)})

        if STORAGE.MAINTENANCE and not (p.path.startswith('/api/ml/job/') and p.path.endswith('/cancelar')):
            return self.send(409,{'erro':'A limpeza está em andamento. Aguarde antes de iniciar ou alterar trabalhos.'})
        if p.path in ('/api/limpeza/analisar','/api/limpeza/executar'):
            from plataforma import limpeza
            try:
                size=int(self.headers.get('Content-Length','0'))
                if size>4096:raise ValueError('Solicitação inválida.')
                body=json.loads(self.rfile.read(size) or b'{}')
                with STORAGE.LOCK:
                    if limpeza.active(legacy=JOBS.values()):raise ValueError('Aguarde as tarefas em andamento antes de analisar ou limpar.')
                    def clean(job):
                        return limpeza.maintenance(job,lambda:limpeza.analyze(job) if p.path.endswith('/analisar') else limpeza.execute(job,body.get('token')),lambda:list(JOBS.values()))
                    job=PLATAFORMA.M.submit('limpeza','Analisar espaço' if p.path.endswith('/analisar') else 'Limpeza segura de materiais',clean,'render')
                return self.send(200,job.to_dict())
            except (ValueError,OSError) as e:return self.send(400,{'erro':str(e)})
        if p.path == '/api/integracoes':
            from plataforma import credenciais as C
            try:
                size=int(self.headers.get('Content-Length',0))
                if not 0<size<=2048:raise ValueError('Solicitação inválida.')
                data=json.loads(self.rfile.read(size));provider=data.get('servico');action=data.get('acao')
                if action=='salvar':
                    result=C.save(data.get('chave'),provider)
                    from plataforma import vozes
                    with vozes.KEY_LOCK:vozes.KEYS.pop(provider,None)
                    # VSLs paradas pela chave ou pelos créditos da voz continuam sozinhas com a chave nova.
                    if provider in ('elevenlabs','minimax'):
                        from plataforma import esteira
                        try:result=dict(result,retomadas=esteira.resume_after_voice_key())
                        except Exception:pass
                elif action=='remover':
                    result=C.remove(provider)
                    from plataforma import vozes
                    with vozes.KEY_LOCK:vozes.KEYS.pop(provider,None)
                elif action=='testar':result=C.test(provider)
                else:raise ValueError('Escolha salvar, remover ou testar.')
                return self.send(200,result)
            except (ValueError,RuntimeError,OSError) as e:return self.send(400,{'erro':str(e)})
        if p.path == '/api/assembly-chave':
            from plataforma import credenciais
            try:
                size=int(self.headers.get('Content-Length',0))
                if not 0<size<=2048:return self.send(400,{'erro':'Requisição inválida.'})
                body=json.loads(self.rfile.read(size))
                return self.send(200,credenciais.save(body.get('chave')))
            except (ValueError,RuntimeError,OSError):
                return self.send(400,{'erro':'Não foi possível salvar. Cole somente a chave do AssemblyAI e confira a permissão de gravação da pasta do app.'})
        if p.path == "/api/ajustes/voz":
            try:
                data=json.loads(self.rfile.read(int(self.headers.get('Content-Length',0) or 0)) or b'{}')
                return self.send(200,STORAGE.save_voice_defaults(data))
            except (ValueError,OSError) as e:return self.send(400,{'erro':str(e)})
        if p.path == "/api/ajustes":
            try:
                busy=lambda:any(j.status in ('na_fila','executando') for j in PLATAFORMA.M.JOBS.values()) or any(j.get('status')=='running' for j in JOBS.values())
                data=json.loads(self.rfile.read(int(self.headers.get('Content-Length',0))) or b'{}')
                if 'uso_computador' in data:
                    # Vale a partir da próxima etapa pesada; a que já está rodando termina como começou.
                    from plataforma import recursos_leitura
                    return self.send(200, STORAGE.status() | {'uso_computador': recursos_leitura.set_mode(data['uso_computador'])})
                if 'acelerador_ocr' in data:
                    # A verificação lê quadros de teste por alguns segundos: roda fora da trava das pastas.
                    from plataforma import acelerador_ocr
                    if not isinstance(data['acelerador_ocr'], bool):raise ValueError('Escolha válida para a placa de vídeo.')
                    if busy():return self.send(409,{'erro':'Aguarde as tarefas em andamento terminarem antes de mudar a leitura da imagem.'})
                    return self.send(200, STORAGE.status() | {'acelerador_ocr': acelerador_ocr.enable(data['acelerador_ocr'])})
                if 'transcricao_gpu' in data:
                    # Download e teste rodam como tarefa; a resposta volta na hora com o estado.
                    from plataforma import transcricao_gpu
                    if not isinstance(data['transcricao_gpu'], bool):raise ValueError('Escolha válida para a placa de vídeo.')
                    return self.send(200, {'transcricao_gpu': transcricao_gpu.enable(data['transcricao_gpu'])})
                with STORAGE.LOCK:
                    if busy():
                        return self.send(409,{'erro':'Aguarde as tarefas em andamento terminarem antes de mudar a pasta.'})
                    result=STORAGE.save_margin(data['margem_fala_ms']) if 'margem_fala_ms' in data else STORAGE.save_visual_margin(data['margem_visual_ms']) if 'margem_visual_ms' in data else STORAGE.save(data.get('pasta_principal',''))
                    PLATAFORMA.M.OUT_DIR=STORAGE.current('montagens');PLATAFORMA.M.VID_DIR=STORAGE.current('videos')
                    return self.send(200,result)
            except (ValueError,OSError) as e:return self.send(400,{'erro':str(e)})
        if ESTEIRA_API.handle(self, 'POST', p.path):return
        if p.path == "/api/demonstracao":
            from plataforma import demonstracao as DEMO
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0) or 0)) or b"{}")
            except ValueError:
                body = {}
            jid = uuid.uuid4().hex[:10]
            prod = {'product': DEMO.PRODUTO, 'aliases': '', 'novo': DEMO.PRODUTO_NOVO, 'cut': True, 'auto_visual': True}

            def prepare_demo():
                try:
                    set_state(jid, step="Criando a VSL de demonstração neste computador…", pct=5)
                    upload, raw, kind, original = DEMO.prepare_upload()
                except Exception as error:  # noqa: BLE001
                    return set_state(jid, status="error", step="Não foi possível criar a demonstração: " + str(error), pct=100)
                run_job(jid, upload, original, 'pt', '', 120, 300, 0, prod | {'demonstracao': kind}, False, time.time(), demo_raw=raw)

            with STORAGE.LOCK:
                if STORAGE.MAINTENANCE:
                    return self.send(409, {'erro': 'Aguarde a limpeza terminar antes de abrir a demonstração.'})
                current = DEMO.existing()
                if current and not body.get('recomecar'):
                    return self.send(200, {'pasta': current.name})
                for job in list(JOBS.values()):
                    if job.get('demonstracao') and job.get('status') == 'running':
                        return self.send(200, {'job': job['id']})
                JOBS[jid] = {"status": "running", "step": "Preparando a demonstração", "pct": 2, "name": "VSL de demonstração", "id": jid, "demonstracao": True}
                threading.Thread(target=prepare_demo, daemon=True).start()
            return self.send(200, {'job': jid})
        from plataforma import ferramentas_api as FERR
        if FERR.handle(self, "POST", lambda: list(JOBS.values())):return
        if p.path.startswith("/api/") and PLATAFORMA.handle(self, "POST"):
            return
        if TROCAS_API.handle(self, p.path, STORAGE.current("fatiador")):
            return
        if p.path == "/fatiador/corrigir-srt":
            try:
                from plataforma import srt_corretor as SRT
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                out = STORAGE.job_folder(body["folder"])
                if not STORAGE.is_job(out):
                    return self.send(404, {"erro": "Trabalho não encontrado. Reabra a transcrição primeiro."})
                result = SRT.correct_project(out, body.get("srt", ""), body.get("product", ""), body.get("novo", ""),
                                             body.get("aliases", ""), body.get("nome", "legendas.srt"))
                return self.send(200, result)
            except (ValueError, KeyError) as e:
                return self.send(400, {"erro": str(e)})
            except Exception as e:
                return self.send(500, {"erro": str(e)})
        if p.path == "/fatiador/reabrir":
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                if not isinstance(body.get("folder"), str) or not body["folder"]:
                    return self.send(400, {"erro": "Escolha o projeto para reabrir."})
                out = STORAGE.job_folder(body["folder"])
                if not STORAGE.is_job(out):
                    return self.send(404, {"erro": "pasta não encontrada"})
                missing = [n for n in ("resumo.json", "transcricao_bruta.json") if not (out / n).is_file()]
                if missing:
                    return self.send(400, {"erro": "Este projeto está incompleto (falta " + ", ".join(missing) + "). Transcreva o arquivo de novo para recriá-lo."})
                summary = json.loads((out / "resumo.json").read_text())
                raw = json.loads((out / "transcricao_bruta.json").read_text())
                from plataforma import projetos as PROJ
                try:PROJ.write_meta(out, aberto_em=time.time())
                except OSError:pass
                jf = max(out.glob("frases_*.json"), key=lambda f: f.stat().st_mtime, default=None)
                phrases = json.loads(jf.read_text()) if jf else {}
                from plataforma import nome_produto as NP
                return self.send(200, {"folder": out.name, "produto_confirmar": NP.public(out), "speakers": summary.get("speakers", []),
                    "clips": summary.get("falas", []), "language": raw.get("language_code"),
                    "duration": raw.get("audio_duration", 0), "recorte_transcricao": raw.get("recorte_transcricao"), "produto": phrases.get("produto", ""),
                    "produto_novo": phrases.get("produto_novo", ""), "produto_aliases": phrases.get("produto_aliases", ""), "frases": phrases.get("frases", []),
                    "resumo_frases": phrases.get("resumo", ""), "metricas": RECORTE.metrics(phrases.get("frases", []), float(raw.get("audio_duration") or 0))})
            except Exception as e:
                return self.send(400, {"erro": str(e)})
        if p.path == "/fatiador/premiere":
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                out = STORAGE.job_folder(body["folder"])
                if not STORAGE.is_job(out):
                    return self.send(404, {"erro": "pasta não encontrada"})
                product = body.get("product", "").strip()
                if not product:
                    return self.send(400, {"erro": "Informe o produto e identifique os trechos primeiro."})
                jf = out / ("frases_" + slug(product, 30).upper() + ".json")
                if not jf.exists():
                    return self.send(400, {"erro": "Busque os trechos desse produto antes de exportar."})
                d = json.loads((out / "transcricao_bruta.json").read_text())
                fps = float(body.get("fps") or 30)
                if not math.isfinite(fps) or fps <= 0 or fps > 120:
                    return self.send(400, {"erro": "FPS inválido."})
                result = export_fatiador_premiere(out, d, json.loads(jf.read_text())["frases"], product,
                    body.get("aliases", ""), bool(body.get("precos")), fps)
                return self.send(200, result)
            except Exception as e:
                return self.send(500, {"erro": str(e)})
        if p.path == "/alinhar":
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                out = STORAGE.job_folder(body["folder"])
                if not STORAGE.is_job(out):
                    return self.send(404, {"erro": "pasta não encontrada"})
                fps = float(body.get("fps") or 24)
                jf = max(out.glob("frases_*.json"), key=lambda f: f.stat().st_mtime, default=None)
                if not jf:
                    return self.send(400, {"erro": "Ainda não há lista de frases nessa transcrição. Busque o produto primeiro."})
                phrases = json.loads(jf.read_text())["frases"]
                d = json.loads((out / "transcricao_bruta.json").read_text())
                items, sim = align_to_timeline(d, phrases, body["srt"], fps)
                tag = jf.stem.replace("frases_", "")
                csv = "n,speaker,in,out,duracao_s,status,confianca,texto,texto_novo,arquivo\n" + "\n".join(
                    ",".join('"' + str(v).replace('"', '""') + '"' for v in (
                        i["n"], i["speaker"], i["tc_in"], i["tc_out"], round((i["tl_out"] - i["tl_in"]) / 1000, 2),
                        i["status"], i["confianca"], i["text"], i.get("novo") or "", i.get("file") or "")) for i in items)
                (out / f"timeline_{tag}.csv").write_text(csv, encoding="utf-8-sig")
                nom = round(fps)
                (out / f"premiere_{tag}.jsx").write_text(jsx_premiere(items).replace("__FPS__", str(fps)))
                (out / f"timeline_{tag}.json").write_text(json.dumps(items, ensure_ascii=False, indent=2))
                return self.send(200, {"itens": items, "similaridade": sim, "csv": f"timeline_{tag}.csv",
                                       "jsx": f"premiere_{tag}.jsx"})
            except Exception as e:  # noqa: BLE001
                return self.send(500, {"erro": str(e)})
        if p.path == "/upload/link":
            # VSL pelo link da task: baixa para a pasta de envios; o /upload recebe só o token.
            from plataforma import ml_core as MLC, vsl_link as VL
            try:
                body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 20000)) or b"{}")
                url = str(body.get("url", "")).strip()
                from plataforma import demandas as DEM
                DEM.check_url(url)
                job = MLC.submit("vsl_link", "Baixar a VSL do link", VL.download, "render", dedupe_key=url, url=url, uploads=str(UPLOADS))
                return self.send(200, job.to_dict())
            except (ValueError, TypeError) as e:
                return self.send(400, {"erro": str(e)})
        if p.path == "/otimizacao/tarefa":
            # Confere a task colada antes de enviar a VSL: kits, preços, totais e produto do título.
            from plataforma import kits_otimizacao as KITS
            try:
                size = int(self.headers.get("Content-Length", 0))
                if size > 400_000:
                    self.rfile.read(size)
                    return self.send(413, {"erro": "A task colada é grande demais. Cole só o título e a linha de valores dos kits."})
                body = json.loads(self.rfile.read(size) or b"{}")
                text = str(body.get("texto", ""))[:6000]
                if not KITS.is_task(text):
                    return self.send(400, {"erro": "Não encontrei os kits. Use a linha de valores da task, como 1/3/6 → [79-59-35], ou a tabela de potes."})
                from plataforma import entrada_tarefas as ET
                return self.send(200, {**KITS.parse_task(text), "produto": KITS.product(text), "vsl_url": ET._vsl_url(text)})
            except (ValueError, TypeError) as e:
                return self.send(400, {"erro": str(e)})
        if p.path in ("/precos", "/precos/aplicar"):
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                out = STORAGE.job_folder(body["folder"])
                if not STORAGE.is_job(out):
                    return self.send(404, {"erro": "pasta não encontrada"})
                d = json.loads((out / "transcricao_bruta.json").read_text())
                if p.path == "/precos":
                    from plataforma import otimizacao as OT
                    start = OT.price_start(out)
                    detected = detect_prices(d, start)
                    saved = out / 'precos_TROCA.json'
                    detected['precos_preparados'] = saved.is_file()
                    if start is not None and detected['precos_preparados']:
                        previous = json.loads(saved.read_text())
                        if previous.get('inicio_precos_ms') == start:
                            detected.update(precos_salvos=previous.get('mapa_precos', {}), ignorar=previous.get('ignorar', []))
                    return self.send(200, detected)
                from plataforma import automatico as AUTO
                if AUTO.active(out):return self.send(409, {'erro':'Pause a execução automática antes de alterar os preços.'})
                frases, resumo, aviso = write_prices(out, d, body.get("precos", {}), body.get("quantidades", {}),
                                                     bool(body.get("cut", True)), ignorar=body.get("ignorar", []))
                return self.send(200, {"frases": frases, "resumo": resumo, "aviso": aviso})
            except ValueError as e:
                return self.send(400, {"erro": str(e)})
            except Exception as e:  # noqa: BLE001
                return self.send(500, {"erro": str(e)})
        if p.path == "/frases":
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                out = STORAGE.job_folder(body["folder"])
                if not STORAGE.is_job(out):
                    return self.send(404, {"erro": "pasta não encontrada"})
                d = json.loads((out / "transcricao_bruta.json").read_text())
                from plataforma import otimizacao as OT, automatico as AUTO, nome_produto as NP
                if AUTO.active(out):return self.send(409, {'erro':'Pause a execução automática antes de alterar as falas.'})
                if OT.active(out):
                    return self.send(400, {'erro':'Este trabalho altera somente preços e kits. A busca por menções ao produto está desativada.'})
                if NP.pending(out):
                    # Nome ainda não confirmado: a mesma confirmação da esteira (busca, plano e continua sozinho).
                    result = NP.confirm(out, body["product"], body.get("aliases", ""), (body.get("novo") or "").strip() or None)
                    return self.send(200, result | {"metricas": RECORTE.metrics(result["frases"], float(d.get("audio_duration") or 0))})
                product = NP.clean_name(body["product"])
                frases, resumo = write_phrases(out, d, product, body.get("aliases", ""),
                                               (body.get("novo") or "").strip(), bool(body.get("cut", True)), 120)
                from plataforma import deteccao_visual as DV
                DV.confirm_product(out, product, body.get('aliases', ''))
                from plataforma import trocas as T
                resume = False
                with T.LOCK:
                    state = AUTO.load(out)
                    if state and state['estado'] != 'concluido':
                        # Correção do nome no piloto automático: o plano é refeito aqui e a execução continua
                        # sozinha (sem um clique a mais em Continuar). Pausada por você continua pausada.
                        T.build(out, product, T.load(out).get('incluir_precos', False) if T.plan_path(out).exists() else False)
                        state.pop('aguardando_nome', None)
                        resume = not state.get('pausa_manual')
                        state.update(produto=product, fase='textos', estado='pausado', textos=False,
                                     mensagem='Nome atualizado. Continuando sozinho.' if resume else 'Nome atualizado. Clique em Continuar para seguir.')
                        T.write(AUTO.path(out), state)
                resumed = False
                if resume:
                    try:
                        AUTO.submit(out)
                        resumed = True
                    except ValueError:
                        pass
                return self.send(200, {"frases": frases, "resumo": resumo, "automatico_retomado": resumed,
                                       "metricas": RECORTE.metrics(frases, float(d.get("audio_duration") or 0))})
            except ValueError as e:
                return self.send(400, {"erro": str(e)})
            except Exception as e:  # noqa: BLE001
                return self.send(500, {"erro": str(e)})
        if p.path == "/fatiador/produto/confirmar":
            # Cartão "Confirme o produto antigo" do fluxo manual: nome + grafias marcadas.
            try:
                body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0) or 0), 64000)) or b"{}")
                out = STORAGE.job_folder(str(body.get("folder") or ""))
                if not STORAGE.is_job(out):
                    return self.send(404, {"erro": "pasta não encontrada"})
                from plataforma import nome_produto as NP
                result = NP.confirm(out, body.get("nome"), body.get("grafias") or [], None)
                d = json.loads((out / "transcricao_bruta.json").read_text())
                return self.send(200, result | {"metricas": RECORTE.metrics(result["frases"], float(d.get("audio_duration") or 0))})
            except (ValueError, TypeError) as e:
                return self.send(400, {"erro": str(e)})
            except Exception as e:  # noqa: BLE001
                return self.send(500, {"erro": str(e)})
        if p.path != "/upload":
            return self.send(404, {"erro": "rota inválida"})
        name = unquote(self.headers.get("X-Filename", "audio"))
        lang = self.headers.get("X-Lang", "auto")
        spk = self.headers.get("X-Speakers", "")
        pad = int(self.headers.get("X-Pad-Ms", "120") or 120)
        min_ms = int(self.headers.get("X-Min-Ms", "300") or 300)
        max_ms = int(float(self.headers.get("X-Max-S", "0") or 0) * 1000)
        prod = {"product": unquote(self.headers.get("X-Product", "")).strip(),
                "aliases": unquote(self.headers.get("X-Aliases", "")),
                "novo": unquote(self.headers.get("X-New-Product", "")).strip(),
                "cut": self.headers.get("X-Cut-Phrases", "1") == "1", "auto_visual": self.headers.get("X-Auto-Visual", "1") != "0"}
        from plataforma import identidade_entrega as ID
        try:
            prod['nomenclatura']=ID.for_new_project(json.loads(unquote(self.headers.get('X-Nomenclatura','{}'))), self.editor_profile)
            prod['editor_profile']=self.editor_profile
        except (ValueError,TypeError):return self.send(400,{'erro':'Confira os dados da nomenclatura antes de transcrever: número de VSL, copy, editor e pitch manual.'})
        optimization = self.headers.get("X-Optimization", "0")
        prod["otimizacao"] = optimization in ('1', 'half-prices')
        prod["precos_segunda_metade"] = optimization == 'half-prices'
        if prod["otimizacao"]:
            prod["product"] = prod["product"] or prod["novo"] or "Otimização de preços"
            prod["novo"] = prod["product"]
            prod["tarefa"] = unquote(self.headers.get("X-Optimization-Task", ""))[:6000]
            if prod["tarefa"].strip():
                from plataforma import kits_otimizacao as KITS
                try:
                    KITS.parse_task(prod["tarefa"]) if KITS.is_task(prod["tarefa"]) else None
                except ValueError as error:
                    return self.send(400, {"erro": "Confira a task antes de transcrever: " + str(error)})
                if prod["product"] == "Otimização de preços" and KITS.product(prod["tarefa"]):
                    prod["product"] = prod["novo"] = KITS.product(prod["tarefa"])
        auto = self.headers.get('X-Ripagem-Automatica')
        if auto is not None:
            from plataforma import automatico as AUTO
            try:
                if prod['precos_segunda_metade']:raise ValueError('Informe e confira os preços na etapa Falas.')
                if len(auto) > 12000:raise ValueError('A configuração do modo automático é muito longa.')
                if not prod['otimizacao'] and not prod['novo']:raise ValueError('Informe o produto novo antes de iniciar.')
                prod['automatico'] = AUTO.validate(json.loads(unquote(auto)), prod['otimizacao'])
            except (ValueError, TypeError, AttributeError, OSError) as error:
                return self.send(400, {'erro': str(error)})
        UPLOADS.mkdir(exist_ok=True)
        dst = UPLOADS / f"{uuid.uuid4().hex}{Path(name).suffix}"
        from plataforma.uploads import receive
        squad_task = self.headers.get("X-Squad-Material", "").strip()
        squad_link = squad_task or self.headers.get("X-Squad-Task", "").strip()
        if squad_link:
            try:
                prod["squad"] = str(uuid.UUID(squad_link))
                if squad_task:
                    squad_task = prod["squad"]
            except ValueError:
                return self.send(400, {"erro": "Task do Squad inválida."})
        linked = self.headers.get("X-Linked-Source", "")
        try:
            if squad_task:
                from plataforma import squad as SQ
                try:
                    SQ.copy_material(squad_task, dst)
                except SQ.SquadError as error:
                    raise ValueError(str(error)) from error
            elif linked:
                from plataforma import vsl_link as VL
                self.rfile.read(min(int(self.headers.get("Content-Length", 0) or 0), 1024))
                dst = VL.claim(UPLOADS, linked, dst.with_suffix(".mp4"))
            else:
                receive(self.rfile, self.headers.get("Content-Length", 0), dst)
            if auto is not None:
                from plataforma import trocas as T
                if not T.probe(dst)['video']:raise ValueError('Use um vídeo com áudio no modo automático.')
        except (ValueError, OSError, RuntimeError) as error:
            dst.unlink(missing_ok=True)
            return self.send(400, {'erro': str(error)})
        studio_started = time.time()
        try:
            proposed = float(self.headers.get('X-Studio-Start', '0')) / 1000
            if math.isfinite(proposed) and 0 <= studio_started - proposed <= 86400: studio_started = proposed
        except (ValueError, TypeError): pass
        jid = uuid.uuid4().hex[:10]
        with STORAGE.LOCK:
            if STORAGE.MAINTENANCE:
                dst.unlink(missing_ok=True)
                return self.send(409,{'erro':'Aguarde a limpeza terminar antes de transcrever.'})
            JOBS[jid] = {"status": "running", "step": "Arquivo recebido", "pct": 2, "name": name}
            threading.Thread(target=run_job, args=(jid, dst, name, lang, spk, pad, min_ms, max_ms, prod, self.headers.get("X-Second-Half", "0") == "1", studio_started), daemon=True).start()
        self.send(200, {"job": jid})


if __name__ == "__main__":
    OUT_ROOT.mkdir(exist_ok=True)
    try:
        api_key()
    except RuntimeError as e:  # só o fatiador usa a chave; o resto da plataforma é 100% local
        print(f"Aviso: {e} O fatiador vai pedir a chave quando for usado.")
    from plataforma import diagnostico as _DIAG_START
    _DIAG_START.startup()
    # A página carrega ~25 scripts de uma vez; a fila padrão (5) pode recusar conexões e deixar a tela sem parte dos módulos.
    ThreadingHTTPServer.request_queue_size = 64
    try:
        from plataforma import telemetria
        telemetria.start_session()
        telemetria.schedule_sync()
    except Exception:  # noqa: BLE001
        pass
    try:
        # Windows: leitura da imagem pela placa de vídeo (DirectML), testada uma vez depois que o app já abriu.
        from plataforma import acelerador_ocr as _ACEL
        threading.Timer(90, _ACEL.auto_check_once).start()
    except Exception:  # noqa: BLE001
        pass
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    url = f"http://localhost:{PORT}"
    print(f"App rodando em {url}  (Ctrl+C para fechar)", flush=True)
    if not os.environ.get("DRSTUDIO_EMBED"):  # dentro do Ripagem Maker.app a janela é nativa
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    elif os.name != "nt":
        # A janela do app foi encerrada à força (travou, Forçar Encerrar): o motor não fica órfão segurando a porta.
        # Sem isto, a próxima abertura do app no Mac parava em "Feche a versão anterior do Ripagem Maker".
        _parent = os.getppid()
        def _follow_parent():
            while True:
                time.sleep(2)
                if os.getppid() != _parent:
                    print("A janela do app fechou; encerrando o motor local.", flush=True)
                    os._exit(0)
        threading.Thread(target=_follow_parent, name="segue-janela", daemon=True).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
