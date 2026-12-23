import os

# O onnxruntime (leitura visual, trilha e comparador de vozes) envia telemetria à Microsoft, e o envio na saída
# às vezes derruba o processo ao fechar. Precisa valer antes de ele ser carregado, inclusive nos processos filhos.
os.environ.setdefault('ORT_DISABLE_TELEMETRY', '1')
