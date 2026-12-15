#!/usr/bin/env python3
"""
Transcrição LOCAL (sem internet, sem API) — roda como processo separado para poder ser cancelada.

Uso: asr_worker.py <audio_16k_mono.wav> <saida.json> --engine mlx|fw --lang auto|en|pt|... [--cuts 180.2,361.0]
Imprime no stdout linhas "PROGRESS <0..1>" e "STEP <texto>" para o processo pai.

Modo serviço: asr_worker.py --serve
  Mantém o modelo carregado entre transcrições. Lê uma solicitação JSON por linha no stdin
  ({"wav", "out", "engine", "lang", "cuts"}) e responde com as mesmas linhas PROGRESS/STEP,
  terminando cada uma com "DONE <n>" ou "ERROR <mensagem>". Encerra quando o stdin fecha.

Motores:
  mlx  -> mlx-whisper (large-v3-turbo) na GPU do Apple Silicon. Padrão: mais rápido e mais preciso aqui.
  fw   -> faster-whisper. Na CPU (int8) por padrão; na placa NVIDIA (float16) quando o app passa
          RIPAGEM_ASR_GPU=1. Se a placa falhar, a mesma transcrição continua na CPU.

O processo roda com prioridade abaixo do normal: o computador continua respondendo enquanto transcreve.

Verificação da placa: asr_worker.py --verificar-gpu imprime um JSON com {"disponivel", "segundos", "erro"}.
"""
import argparse
import glob
import json
import os
import sys
import time
import wave

import numpy as np

SR = 16000
MLX_MODEL = "mlx-community/whisper-large-v3-turbo"


def say(kind, value):
    print(f"{kind} {value}", flush=True)


def load_wav(path):
    with wave.open(path, "rb") as w:
        if w.getframerate() != SR or w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise SystemExit("O WAV precisa ser 16 kHz, mono, 16 bits (o app gera assim).")
        raw = w.readframes(w.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def clean_words(words):
    out = []
    for w in words:
        raw = w["w"]
        t = raw.strip()
        if not t:
            continue
        # o Whisper parte palavras em pedaços ("$10" + ",000"); pedaço sem espaço inicial continua a palavra anterior
        if out and not raw[:1].isspace() and w["s"] - out[-1]["e"] < 0.3:
            out[-1]["w"] += t
            out[-1]["e"] = round(max(out[-1]["e"], w["e"]), 3)
            continue
        if w["e"] <= w["s"]:
            continue
        if out and w["s"] < out[-1]["e"]:  # sobreposição mínima entre blocos
            w["s"] = out[-1]["e"]
            if w["e"] <= w["s"]:
                continue
        out.append({"w": t, "s": round(w["s"], 3), "e": round(w["e"], 3), "p": round(w.get("p", 1.0), 3)})
    return out


def run_mlx(audio, lang, cuts):
    import mlx_whisper
    total = len(audio) / SR
    bounds = [0.0] + [c for c in cuts if 0 < c < total] + [total]
    words, detected = [], None
    for k in range(len(bounds) - 1):
        a, b = bounds[k], bounds[k + 1]
        say("STEP", f"Transcrevendo localmente (GPU) — bloco {k + 1}/{len(bounds) - 1}")
        chunk = audio[int(a * SR):int(b * SR)]
        if len(chunk) < SR * 0.3:
            continue
        use_lang = None if (lang == "auto" and detected is None) else (detected or lang)
        r = mlx_whisper.transcribe(chunk, path_or_hf_repo=MLX_MODEL, word_timestamps=True,
                                   language=use_lang, condition_on_previous_text=False, verbose=None)
        detected = detected or r.get("language") or (lang if lang != "auto" else None)
        for seg in r.get("segments", []):
            for w in seg.get("words", []):
                words.append({"w": w["word"], "s": float(w["start"]) + a, "e": float(w["end"]) + a,
                              "p": float(w.get("probability", 1.0))})
        say("PROGRESS", round(b / total, 4))
    return clean_words(words), detected or lang


MODELS = {}  # faster-whisper já carregados neste processo (modo serviço)
GPU = {"falhou": None}  # depois de uma falha da placa, este processo fica na CPU


def lower_priority():
    """Transcrever não pode travar o computador: os outros programas passam na frente."""
    try:
        if sys.platform == "win32":
            import ctypes
            kernel = ctypes.windll.kernel32
            kernel.SetPriorityClass(kernel.GetCurrentProcess(), 0x4000)  # BELOW_NORMAL_PRIORITY_CLASS
        else:
            os.nice(5)
    except Exception:  # noqa: BLE001 - sem permissão, segue na prioridade normal
        pass


def cuda_dirs():
    """No Windows, as DLLs da NVIDIA ficam na pasta baixada pelo app ou num pacote nvidia-* instalado."""
    found = []
    folder = os.environ.get("RIPAGEM_CUDA_DIR")
    if folder and os.path.isdir(folder):
        found.append(folder)
    for base in sys.path:
        found += [d for d in glob.glob(os.path.join(base, "nvidia", "*", "bin")) if os.path.isdir(d)]
    if sys.platform == "win32":
        for d in found:
            try:
                os.add_dll_directory(d)
            except OSError:
                pass
        os.environ["PATH"] = os.pathsep.join(found + [os.environ.get("PATH", "")])
    return found


def gpu_wanted():
    return os.environ.get("RIPAGEM_ASR_GPU") == "1" and not GPU["falhou"]


def load_gpu(model_name):
    import ctranslate2
    from faster_whisper import WhisperModel
    cuda_dirs()
    if ctranslate2.get_cuda_device_count() < 1:
        raise RuntimeError("Nenhuma placa NVIDIA disponível para o CTranslate2.")
    kinds = ctranslate2.get_supported_compute_types("cuda")
    return WhisperModel(model_name, device="cuda", compute_type="float16" if "float16" in kinds else "auto")


def fw_model(model_name, gpu):
    key = (model_name, gpu)
    m = MODELS.get(key)
    if m is None:
        from faster_whisper import WhisperModel
        say("STEP", f"Carregando faster-whisper ({model_name}, {'placa de vídeo' if gpu else 'CPU'})")
        m = MODELS[key] = load_gpu(model_name) if gpu else WhisperModel(model_name, device="cpu", compute_type="int8")
    return m


def fw_pass(m, audio, lang, where):
    total = len(audio) / SR
    segs, info = m.transcribe(audio, word_timestamps=True, language=None if lang == "auto" else lang,
                              vad_filter=True)
    words = []
    say("STEP", f"Transcrevendo localmente ({where})")
    for s in segs:
        for w in s.words or []:
            words.append({"w": w.word, "s": float(w.start), "e": float(w.end), "p": float(w.probability)})
        say("PROGRESS", round(min(1.0, s.end / total), 4))
    return clean_words(words), info.language


def run_fw(audio, lang):
    model_name = "small.en" if lang == "en" else "medium"
    if gpu_wanted():
        try:
            return fw_pass(fw_model(model_name, True), audio, lang, "placa de vídeo")
        except Exception as e:  # noqa: BLE001 - DLL ausente, driver antigo, memória da placa cheia
            GPU["falhou"] = str(e).replace("\n", " ")[:300] or type(e).__name__
            MODELS.pop((model_name, True), None)
            say("STEP", f"A placa de vídeo falhou ({GPU['falhou']}). Continuando no processador.")
            say("PROGRESS", 0.0)
    return fw_pass(fw_model(model_name, False), audio, lang, "CPU")


def verify_gpu():
    """Carrega o modelo na placa e transcreve 2 s de áudio: confirma DLLs, driver e memória de uma vez."""
    result = {"disponivel": False, "segundos": None, "erro": None, "pastas": len(cuda_dirs())}
    try:
        start = time.monotonic()
        m = load_gpu("medium")
        segs, _ = m.transcribe(np.zeros(SR * 2, dtype=np.float32), language="pt", vad_filter=False)
        list(segs)
        result.update(disponivel=True, segundos=round(time.monotonic() - start, 2))
    except Exception as e:  # noqa: BLE001
        result["erro"] = str(e).replace("\n", " ")[:400] or type(e).__name__
    return result


def transcribe(wav, out, engine="mlx", lang="auto", cuts=()):
    audio = load_wav(wav)
    if engine == "mlx":
        try:
            import mlx_whisper  # noqa: F401
        except Exception:
            engine = "fw"
            say("STEP", "MLX indisponível — usando faster-whisper (CPU)")
    if engine == "mlx":
        words, detected = run_mlx(audio, lang, list(cuts))
    else:
        words, detected = run_fw(audio, lang)
    with open(out, "w", encoding="utf-8") as fp:
        json.dump({"engine": engine, "model": MLX_MODEL if engine == "mlx" else "faster-whisper",
                   "placa_de_video": engine == "mlx" or bool(gpu_wanted()),
                   "language": detected, "words": words}, fp, ensure_ascii=False)
    say("PROGRESS", 1.0)
    say("DONE", len(words))


def serve():
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            request = json.loads(line)
            transcribe(request["wav"], request["out"], request.get("engine", "mlx"), request.get("lang", "auto"),
                       [float(c) for c in request.get("cuts", [])])
        except SystemExit as e:
            say("ERROR", e.code if isinstance(e.code, str) else "Falha na transcrição.")
        except Exception as e:  # noqa: BLE001
            say("ERROR", str(e).replace("\n", " ") or type(e).__name__)


def main():
    lower_priority()
    if "--verificar-gpu" in sys.argv[1:]:
        print(json.dumps(verify_gpu(), ensure_ascii=False), flush=True)
        return
    if "--serve" in sys.argv[1:]:
        serve()
        return
    ap = argparse.ArgumentParser()
    ap.add_argument("wav")
    ap.add_argument("out")
    ap.add_argument("--engine", default="mlx")
    ap.add_argument("--lang", default="auto")
    ap.add_argument("--cuts", default="")
    a = ap.parse_args()
    transcribe(a.wav, a.out, a.engine, a.lang, [float(x) for x in a.cuts.split(",") if x.strip()])


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:  # noqa: BLE001
        print(f"ERROR {e}", flush=True)
        sys.exit(1)
