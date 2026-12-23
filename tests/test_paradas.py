"""O relatório de uso diz onde as VSLs param, quanto esperam e quantas chegam à entrega."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from plataforma import automatico as A, esteira as E, paradas as P, telemetria as TEL, telemetria_relatorio as TR

P1, P2 = '11111111-1111-4111-8111-111111111111', '22222222-2222-4222-8222-222222222222'


def run(when, project=P1, **data):
    return {'id': when, 'usuario': 'u1', 'quando': when, 'sessao': 's', 'tipo': 'tarefa', 'etapa': 'ripagem_automatica', 'projeto_id': project,
            'dados': {'tipo_tarefa': 'ripagem_automatica', 'estado': 'concluido', 'duracao_s': 60, 'espera_s': 0, **data},
            'versao_app': '3.42.0', 'sistema': 'macOS'}


class ReasonTests(unittest.TestCase):
    def test_real_messages(self):
        cases = {
            A.NAME_MESSAGE: 'nome_produto',
            'Há menções com grafia aproximada. Confira os trechos marcados em Falas e selecione as menções corretas antes de retomar.': 'grafia',
            'O modo de uso requer conferência antes de gerar as falas.': 'modo_uso',
            'A oferta requer conferência antes de gerar as falas.': 'oferta',
            'Defina a voz para speaker A em Gerar falas por speaker. As vozes de A exigem verificação no ElevenLabs. Verifique-as no site.': 'voz_verificacao',
            'Defina a voz para speaker B em Gerar falas por speaker. As amostras locais estão disponíveis.': 'voz_escolher',
            'Não foi possível gerar esta fala depois de novas tentativas (HTTP 500).': 'falha_voz',
            'Escolha a pasta dos takes deste produto para montar as sobreposições.': 'takes',
            'Há 5 menção(ões) do produto antigo sem substituição concluída na transcrição.': 'mencao',
            'Limite diário do Gemini atingido.': 'ia_limite',
            'Algo que ninguém previu': 'outro',
        }
        for message, expected in cases.items():
            self.assertEqual(P.reason(message), expected, message)

    def test_outcomes(self):
        self.assertEqual(P.outcome({'xml': 'a.xml'}), {'resultado': 'entregue'})
        self.assertEqual(P.outcome({'preparada': True, 'fase': 'vozes'})['resultado'], 'preparada')
        self.assertEqual(P.outcome({'pendencia': 'sem internet', 'fase': 'vozes', 'nova_tentativa_em': 1})['resultado'], 'tenta_de_novo')
        self.assertEqual(P.outcome({'pendencia': A.NAME_MESSAGE, 'fase': 'textos'}), {'resultado': 'parou', 'fase': 'textos', 'motivo': 'nome_produto'})
        self.assertTrue(all(kind in P.LABELS for kind, _ in P.BLOCKS.values()))


class RecordTests(unittest.TestCase):
    def test_the_job_says_how_it_ended_without_text_from_the_vsl(self):
        job = SimpleNamespace(kind=A.KIND, title='Ripagem automática', status='concluido', created=0, started=1, finished=61, error=None, params={},
                              result={'pendencia': 'Defina a voz para speaker A. Texto da "fala secreta"', 'fase': 'vozes'})
        with patch.object(TEL, 'record') as record:
            TEL.job_finished(job)
        data = record.call_args.args[1]
        self.assertEqual((data['resultado'], data['motivo'], data['fase']), ('parou', 'voz_escolher', 'vozes'))
        self.assertNotIn('secreta', str(data))

    def test_a_demand_stopped_before_the_project_counts_once(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(E, 'ROOT', Path(tmp)), patch.object(TEL, 'record') as record:
            E.save({'d1': {'id': 'd1', 'titulo': 'VSL do cliente', 'origem': 'local'}})
            E._block('d1', 'video', 'Não encontrei o vídeo original desta VSL.')
            E._block('d1', 'video', 'Não encontrei o vídeo original desta VSL.')
            self.assertEqual(record.call_count, 1)
            self.assertEqual(record.call_args.args[1]['motivo'], 'video')
            self.assertNotIn('cliente', str(record.call_args))


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.report = TR.aggregate([
            run('2026-12-23T10:00:00+00:00', resultado='parou', motivo='voz_verificacao'),
            run('2026-12-23T11:01:00+00:00', resultado='parou', motivo='oferta'),
            run('2026-12-23T11:10:00+00:00', resultado='entregue'),
            run('2026-12-23T12:00:00+00:00', P2, resultado='parou', motivo='voz_verificacao'),
            run('2026-12-20T12:00:00+00:00', '33333333-3333-4333-8333-333333333333'),  # versão antiga, sem registro do resultado
            {'id': 'x', 'quando': '2026-12-23T09:00:00+00:00', 'tipo': 'aviso', 'dados': {'tipo_aviso': 'parada', 'motivo': 'video', 'vsl': 'abc'}},
        ])

    def test_where_vsls_stop_and_for_how_long(self):
        stops = {s['motivo']: s for s in self.report['paradas']}
        self.assertEqual((stops['voz_verificacao']['vsls'], stops['voz_verificacao']['vezes'], stops['voz_verificacao']['abertas']), (2, 2, 1))
        self.assertEqual(stops['voz_verificacao']['espera_total_s'], 3600, 'uma hora entre parar e retomar, sem contar o processamento')
        self.assertEqual((stops['video']['vsls'], stops['video']['vezes']), (1, 1))
        self.assertEqual(self.report['paradas'][0]['motivo'], 'voz_verificacao')
        self.assertEqual(self.report['entregas'], {'entregues': 1, 'com_registro': 2})
        self.assertFalse(self.report['avisos'], 'parada não é chamada lenta')

    def test_page_shows_it(self):
        page = TR.render(self.report)
        for text in ('Onde as VSLs param', 'O ElevenLabs pediu para verificar a voz', '1 de 2 VSL(s)', 'Falta o vídeo original', 'Entregue'):
            self.assertIn(text, page)
        self.assertIn('ainda não há VSL com esse registro', TR.render(TR.aggregate([])))


if __name__ == '__main__':
    unittest.main()
