"""Valores por extenso só no texto enviado ao serviço de voz."""
import unittest
from unittest.mock import patch

from plataforma import editorial as E, fala_texto as F


class SpeakableTests(unittest.TestCase):
    def test_english_dollars(self):
        self.assertEqual(F.speakable('That works out to $49 a bottle, for a total of $294.'),
                         'That works out to forty-nine dollars a bottle, for a total of two hundred ninety-four dollars.')
        self.assertEqual(F.speakable('Only $1,297 today, or $49.95 each, $1 shipping.'),
                         'Only one thousand two hundred ninety-seven dollars today, or forty-nine dollars and ninety-five cents each, one dollar shipping.')

    def test_portuguese(self):
        self.assertEqual(F.speakable('Por apenas R$ 197,90 cada frasco.'), 'Por apenas cento e noventa e sete reais e noventa centavos cada frasco.')
        self.assertEqual(F.speakable('Você paga $59 por pote, R$ 1.500 no total, R$ 100 de frete.'),
                         'Você paga cinquenta e nove dólares por pote, mil e quinhentos reais no total, cem reais de frete.')
        self.assertEqual(F.pt(2105), 'dois mil e cento e cinco'.replace('mil e cento', 'mil cento'))

    def test_without_symbol_or_spanish_stays(self):
        for text in ('I am 49 years old.', 'Cuesta $49 por botella.', 'Six bottles for 49 dollars.'):
            self.assertEqual(F.speakable(text), text)

    def test_editorial_keeps_pronunciation_and_spells_values(self):
        plan = {'produto_novo': 'Glycowise', 'editorial': {'pronuncia': 'Glyco-wise'}}
        self.assertEqual(E.speakable(plan, 'Glycowise is $49.'), 'Glyco-wise is forty-nine dollars.')
        self.assertEqual(E.pronunciation(plan, 'Glycowise is $49.'), 'Glyco-wise is $49.')


if __name__ == '__main__':
    unittest.main()
