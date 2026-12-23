import unittest
from datetime import date
from decimal import Decimal

from conferencia import conferir_notas, contratos_em_alerta, para_decimal

HOJE = date(2026, 12, 22)
PEDIDOS = [{"pedido": "PC-1", "cnpj": "111", "valor": "100.00"}]
CONTRATOS = [{"cnpj": "111", "fim": "2027-12-31"}]


def nota(**mudancas):
    base = {"chave": "", "serie": "1", "numero": "1", "cnpj": "111",
            "cnpj_dest": "999", "data_emissao": HOJE,
            "valor": Decimal("100.00"), "pedido": "PC-1",
            "pedidos_itens": set(), "finalidade": "1", "c_stat": "100"}
    return {**base, **mudancas}


def problemas(*notas, **opcoes):
    resultado = conferir_notas(notas, PEDIDOS, CONTRATOS, HOJE, **opcoes)
    return resultado[-1]["problemas"]


class TesteConferencia(unittest.TestCase):
    def test_nota_correta(self):
        self.assertEqual(problemas(nota()), [])

    def test_valor_divergente(self):
        self.assertEqual(problemas(nota(valor=Decimal("150.00"))),
                         ["diferença de R$ 50,00 no valor"])

    def test_pedido_inexistente(self):
        self.assertIn("pedido não encontrado", problemas(nota(pedido="X")))

    def test_nota_duplicada(self):
        self.assertIn("nota duplicada", problemas(nota(), nota()))

    def test_nota_nao_autorizada(self):
        self.assertIn("nota não autorizada (cStat 101)",
                      problemas(nota(c_stat="101")))

    def test_destinatario_errado(self):
        self.assertIn("CNPJ destinatário divergente",
                      problemas(nota(), cnpj_empresa="888"))

    def test_varios_pedidos_sem_alerta_repetido(self):
        achados = problemas(nota(pedido="", pedidos_itens={"A", "B"}))
        self.assertEqual(achados, ["múltiplos pedidos na nota (A, B)"])

    def test_leitura_de_valores(self):
        self.assertEqual(para_decimal("R$ 1.200,50"), Decimal("1200.50"))
        self.assertEqual(para_decimal("1.200"), Decimal("1200"))
        self.assertIsNone(para_decimal("abc"))

    def test_alerta_somente_ate_60_dias(self):
        contratos = [{"fim": "2027-01-21"}, {"fim": "2027-12-31"}]
        self.assertEqual(len(contratos_em_alerta(contratos, HOJE)), 1)


if __name__ == "__main__":
    unittest.main()