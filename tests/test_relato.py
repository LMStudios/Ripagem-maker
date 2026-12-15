"""Relatar problema: texto pronto para o suporte, sem chaves, e-mails nem caminhos."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from plataforma import automatico as A, esteira as E, ml_core as M, relato as R, trocas as T


class RelatoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name) / 'FUNIL VSL 19 MOD - EREGUMMY'
        refused = 'A chave do serviço de voz é inválida. Atualize a chave em Ajustes → Integrações. (HTTP 401 · invalid_api_key)'
        T.write(T.plan_path(self.out), {'produto': 'Eregummy', 'produto_novo': 'Novagummy', 'itens': [
            {'id': 'r1', 'aprovado': True, 'origem': 'produto', 'audio': {'fit': 'a.wav'}},
            {'id': 'r2', 'aprovado': True, 'origem': 'produto'}, {'id': 'r3', 'aprovado': False}]})
        T.write(A.path(self.out), {'estado': 'pausado', 'fase': 'vozes', 'mensagem': refused,
                                   'falhas_voz': {f'r{i}': refused for i in range(18)} | {'x': 'Texto vazio.'}})
        T.write(self.out / 'transcricao_bruta.json', {'words': [{'text': 'Eregummy', 'start': 0, 'end': 10}] * 5,
                                                      'audio_duration': 600})
        self.item = {'titulo': 'FUNIL VSL 19 MOD - EREGUMMY', 'demanda': 'D-19', 'status': 'revisao', 'fase': 'vozes',
                     'automatico': True, 'mensagem': refused, 'acao': {'rotulo': 'Abrir Ajustes → Integrações'},
                     'secundaria': {'rotulo': 'Tentar novamente'},
                     'etapas': [{'rotulo': 'Transcrição', 'feito': True}, {'rotulo': 'Falas', 'feito': False}]}

    def build(self, jobs=None):
        with patch.object(E, 'detail', return_value=self.item), patch.object(R, '_folder', return_value=self.out), \
                patch.object(M, 'JOBS', jobs or {}):
            return R.build('projeto:x')['texto']

    def test_report_has_what_support_needs(self):
        job = M.Job('esteira_auto', 'Automático', None, out=str(self.out))
        job.status, job.step, job.error = 'erro', 'Gerando falas', 'HTTP 401 em /v1/text-to-speech'
        text = self.build({job.id: job})
        for expected in ('Ripagem Maker', 'FUNIL VSL 19 MOD - EREGUMMY', 'etapa vozes', 'HTTP 401', '× 18',
                         'Abrir Ajustes → Integrações', 'Produto antigo: Eregummy', '2 aprovadas · 1 com áudio',
                         '5 palavras · 10.0 min', 'Transcrição ✓ → Falas', 'Gerando falas'):
            self.assertIn(expected, text)

    def test_report_never_carries_keys_emails_or_paths(self):
        self.item['mensagem'] = ('Falhou com xi-api-key: sk_abcdef0123456789abcdef em C:\\Users\\Thomas\\Videos\\vsl.mp4 '
                                 'e /Users/luiz/Desktop/vsl.mp4, avise thomas@example.com')
        text = self.build()
        for secret in ('sk_abcdef0123456789abcdef', 'Thomas\\Videos', '/Users/luiz', 'thomas@example.com', self.tmp.name):
            self.assertNotIn(secret, text)
        self.assertIn('[caminho]', text)
        self.assertNotIn('Eregummy Eregummy', text)  # o texto da transcrição não vai, só contagens


if __name__ == '__main__':
    unittest.main()
