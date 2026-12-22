import unittest
from datetime import date
from decimal import Decimal

from conferencia import conferir_notas, contratos_em_alerta

HOJE = date(2026, 12, 22)
PEDIDOS = [{"pedido": "PC-1", "cnpj": "111", "valor": "100.00"}]
CONTRATOS = [{"cnpj": "111", "fim": "2027-12-31"}]


def nota(**mudancas):
    base = {"numero": "1", "cnpj": "111",
            "valor": Decimal("100.00"), "pedido": "PC-1"}
    return {**base, **mudancas}


def problemas(*notas):
    resultado = conferir_notas(notas, PEDIDOS, CONTRATOS, HOJE)
    return resultado[-1]["problemas"]


class TesteConferencia(unittest.TestCase):
    def test_nota_correta(self):
        self.assertEqual(problemas(nota()), [])

    def test_valor_divergente(self):
        self.assertEqual(problemas(nota(valor=Decimal("150.00"))),
                         ["diferença de R$ 50.00 no valor"])

    def test_pedido_inexistente(self):
        self.assertIn("pedido não encontrado", problemas(nota(pedido="X")))

    def test_nota_duplicada(self):
        self.assertIn("nota duplicada", problemas(nota(), nota()))

    def test_alerta_somente_ate_60_dias(self):
        contratos = [{"fim": "2027-01-21"}, {"fim": "2027-12-31"}]
        self.assertEqual(len(contratos_em_alerta(contratos, HOJE)), 1)


if __name__ == "__main__":
    unittest.main()
