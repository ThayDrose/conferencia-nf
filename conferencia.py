"""Confere notas fiscais (XML de NF-e) contra pedidos e contratos."""
import csv
import xml.etree.ElementTree as ET
from datetime import date
from decimal import Decimal
from pathlib import Path

BASE = Path(__file__).parent
DADOS = BASE / "dados"
NS = {"n": "http://www.portalfiscal.inf.br/nfe"}
DIAS_ALERTA = 60


def ler_csv(caminho):
    with open(caminho, encoding="utf-8", newline="") as arquivo:
        return list(csv.DictReader(arquivo))


def ler_nota(caminho):
    raiz = ET.parse(caminho).getroot()

    def campo(rota):
        return raiz.findtext(rota, default="", namespaces=NS).strip()

    return {
        "arquivo": caminho.name,
        "numero": campo(".//n:ide/n:nNF"),
        "cnpj": campo(".//n:emit/n:CNPJ"),
        "fornecedor": campo(".//n:emit/n:xNome"),
        "valor": Decimal(campo(".//n:ICMSTot/n:vNF") or "0"),
        "pedido": campo(".//n:compra/n:xPed"),
    }


def conferir_notas(notas, pedidos, contratos, hoje):
    pedidos_por_numero = {p["pedido"]: p for p in pedidos}
    vigentes = {c["cnpj"] for c in contratos
                if date.fromisoformat(c["fim"]) >= hoje}
    vistas = set()
    resultado = []

    for nota in notas:
        problemas = []
        chave = (nota["cnpj"], nota["numero"])
        if chave in vistas:
            problemas.append("nota duplicada")
        vistas.add(chave)

        pedido = pedidos_por_numero.get(nota["pedido"])
        if pedido is None:
            problemas.append("pedido não encontrado")
        else:
            if pedido["cnpj"] != nota["cnpj"]:
                problemas.append("CNPJ diferente do pedido")
            diferenca = nota["valor"] - Decimal(pedido["valor"])
            if diferenca != 0:
                problemas.append(f"diferença de R$ {diferenca:.2f} no valor")

        if nota["cnpj"] not in vigentes:
            problemas.append("fornecedor sem contrato vigente")

        resultado.append({**nota, "problemas": problemas})
    return resultado


def contratos_em_alerta(contratos, hoje):
    alertas = []
    for contrato in contratos:
        dias = (date.fromisoformat(contrato["fim"]) - hoje).days
        if dias <= DIAS_ALERTA:
            alertas.append((dias, contrato))
    return sorted(alertas, key=lambda item: item[0])


def montar_resumo(notas, alertas, hoje):
    com_problema = [n for n in notas if n["problemas"]]
    linhas = [
        f"# Conferência de {hoje:%d/%m/%Y}",
        "",
        f"Notas lidas: {len(notas)} | Com pendência: {len(com_problema)}",
        "",
        "## Pendências",
    ]
    for n in com_problema:
        linhas.append(f"- NF {n['numero']} ({n['fornecedor']}): "
                      f"{'; '.join(n['problemas'])}")
    if not com_problema:
        linhas.append("- Nenhuma")

    linhas += ["", "## Contratos vencidos ou a vencer"]
    for dias, c in alertas:
        situacao = f"vence em {dias} dias" if dias >= 0 else f"vencido há {-dias} dias"
        linhas.append(f"- {c['fornecedor']} ({c['objeto']}): {situacao}")
    if not alertas:
        linhas.append("- Nenhum")
    return "\n".join(linhas) + "\n"


def main():
    hoje = date.today()
    pedidos = ler_csv(DADOS / "pedidos.csv")
    contratos = ler_csv(DADOS / "contratos.csv")
    notas = [ler_nota(c) for c in sorted((DADOS / "notas").glob("*.xml"))]

    resumo = montar_resumo(
        conferir_notas(notas, pedidos, contratos, hoje),
        contratos_em_alerta(contratos, hoje),
        hoje,
    )
    (BASE / "resumo.md").write_text(resumo, encoding="utf-8")
    print(resumo)


if __name__ == "__main__":
    main()
