import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from plataforma import ocr_worker as W


class FakeEngine:
    def __init__(self, params):
        self.params = params

    def __call__(self, image):
        if self.params.get('EngineConfig.onnxruntime.use_coreml'):
            raise RuntimeError('[ONNXRuntimeError] : 1 : FAIL : Failed to create MLModel')
        return None


class LateFailEngine(FakeEngine):
    calls = 0

    def __call__(self, image):
        if self.params.get('EngineConfig.onnxruntime.use_coreml'):
            LateFailEngine.calls += 1
            if LateFailEngine.calls > 1:
                raise RuntimeError('Failed to create MLModel')
        return 'lido'


class OcrFallbackTests(unittest.TestCase):
    def test_coreml_failure_mid_run_reads_on_cpu(self):
        with mock.patch.dict(sys.modules, {'rapidocr': types.SimpleNamespace(RapidOCR=LateFailEngine)}):
            engine = W.make_engine(2, 'coreml')
            self.assertEqual(engine('quadro'), 'lido')
        self.assertNotIn('EngineConfig.onnxruntime.use_coreml', engine.params)

    def test_coreml_failure_falls_back_to_cpu(self):
        with mock.patch.dict(sys.modules, {'rapidocr': types.SimpleNamespace(RapidOCR=FakeEngine)}):
            engine = W.make_engine(2, 'coreml')
        self.assertNotIn('EngineConfig.onnxruntime.use_coreml', engine.params)

    def test_cpu_requested_builds_cpu_engine(self):
        with mock.patch.dict(sys.modules, {'rapidocr': types.SimpleNamespace(RapidOCR=FakeEngine)}):
            engine = W.make_engine(2)
        self.assertNotIn('EngineConfig.onnxruntime.use_coreml', engine.params)


if __name__ == '__main__':
    unittest.main()
