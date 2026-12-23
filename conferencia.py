"""Confere notas fiscais (XML de NF-e) contra pedidos e contratos."""
import argparse
import csv
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

BASE = Path(__file__).parent
DADOS = BASE / "dados"
NS = {"n": "http://www.portalfiscal.inf.br/nfe"}
DIAS_ALERTA = 60


def so_digitos(valor):
    return re.sub(r"\D", "", valor or "")


def para_decimal(valor):
    texto = (valor or "").replace("R$", "").strip()
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", texto):
        texto = texto.replace(".", "")  # 1.200 é mil e duzentos
    try:
        return Decimal(texto)
    except InvalidOperation:
        return None


def em_reais(valor):
    return "R$ " + f"{valor:,.2f}".translate(str.maketrans(",.", ".,"))


def ler_csv(caminho):
    with open(caminho, encoding="utf-8-sig", newline="") as arquivo:
        return list(csv.DictReader(arquivo))


def ler_nota(caminho):
    raiz = ET.parse(caminho).getroot()

    def campo(rota):
        return raiz.findtext(rota, default="", namespaces=NS).strip()

    inf_nfe = raiz.find(".//n:infNFe", namespaces=NS)
    id_inf = inf_nfe.attrib.get("Id", "") if inf_nfe is not None else ""
    chave = so_digitos(campo(".//n:protNFe/n:infProt/n:chNFe") or id_inf)

    emissao = campo(".//n:ide/n:dhEmi") or campo(".//n:ide/n:dEmi")

    pedidos_itens = {
        el.text.strip()
        for el in raiz.findall(".//n:det/n:prod/n:xPed", namespaces=NS)
        if el.text and el.text.strip()
    }
    # sem pedido no cabeçalho, só vale o dos itens se for um único
    pedido = campo(".//n:compra/n:xPed") or (
        min(pedidos_itens) if len(pedidos_itens) == 1 else "")

    return {
        "arquivo": caminho.name,
        "chave": chave,
        "serie": campo(".//n:ide/n:serie").lstrip("0") or "0",
        "numero": campo(".//n:ide/n:nNF").lstrip("0") or "0",
        "cnpj": so_digitos(campo(".//n:emit/n:CNPJ")),
        "cnpj_dest": so_digitos(campo(".//n:dest/n:CNPJ")),
        "fornecedor": campo(".//n:emit/n:xNome"),
        "data_emissao": date.fromisoformat(emissao[:10]) if emissao else None,
        "valor": para_decimal(campo(".//n:ICMSTot/n:vNF")),
        "pedido": pedido,
        "pedidos_itens": pedidos_itens,
        "finalidade": campo(".//n:ide/n:finNFe"),
        "c_stat": campo(".//n:protNFe/n:infProt/n:cStat"),
    }


def conferir_notas(notas, pedidos, contratos, hoje, cnpj_empresa=None,
                   tolerancia=Decimal("0.00")):
    por_numero = {p["pedido"].strip(): p for p in pedidos}
    por_cnpj = defaultdict(list)
    for c in contratos:
        por_cnpj[so_digitos(c["cnpj"])].append(c)

    vistas = set()
    resultado = []

    for nota in notas:
        problemas = []

        if nota["c_stat"] and nota["c_stat"] not in {"100", "150"}:
            problemas.append(f"nota não autorizada (cStat {nota['c_stat']})")

        if nota["finalidade"] and nota["finalidade"] != "1":
            problemas.append(
                f"finalidade especial (finNFe {nota['finalidade']})")

        if cnpj_empresa and nota["cnpj_dest"] != so_digitos(cnpj_empresa):
            problemas.append("CNPJ destinatário divergente")

        chave = nota["chave"] or (
            nota["cnpj"], nota["serie"], nota["numero"])
        if chave in vistas:
            problemas.append("nota duplicada")
        vistas.add(chave)

        pedido = por_numero.get(nota["pedido"])
        if len(nota["pedidos_itens"]) > 1 and not nota["pedido"]:
            numeros = ", ".join(sorted(nota["pedidos_itens"]))
            problemas.append(f"múltiplos pedidos na nota ({numeros})")
        elif pedido is None:
            problemas.append("pedido não encontrado")
        else:
            if so_digitos(pedido["cnpj"]) != nota["cnpj"]:
                problemas.append("CNPJ diferente do pedido")
            esperado = para_decimal(pedido["valor"])
            if nota["valor"] is None or esperado is None:
                problemas.append("valor ilegível na nota ou no pedido")
            elif abs(nota["valor"] - esperado) > tolerancia:
                diferenca = em_reais(nota["valor"] - esperado)
                problemas.append(f"diferença de {diferenca} no valor")

        ref_data = nota["data_emissao"] or hoje
        vigente = any(
            (not c.get("inicio")
             or date.fromisoformat(c["inicio"]) <= ref_data)
            and ref_data <= date.fromisoformat(c["fim"])
            for c in por_cnpj.get(nota["cnpj"], [])
        )
        if not vigente:
            problemas.append("fornecedor sem contrato vigente na emissão")

        resultado.append({**nota, "problemas": problemas})

    return resultado


def contratos_em_alerta(contratos, hoje):
    prazos = (((date.fromisoformat(c["fim"]) - hoje).days, c)
              for c in contratos)
    return sorted((p for p in prazos if p[0] <= DIAS_ALERTA),
                  key=lambda p: p[0])


def montar_resumo(notas, alertas, hoje):
    com_problema = [n for n in notas if n["problemas"]]
    retido = sum((n["valor"] or Decimal("0")) for n in com_problema)
    linhas = [
        f"# Conferência de {hoje:%d/%m/%Y}",
        "",
        f"Notas lidas: {len(notas)} | Com pendência: {len(com_problema)}",
        f"Valor das notas com pendência: {em_reais(retido)}",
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
        situacao = (f"vence em {dias} dias" if dias >= 0
                    else f"vencido há {-dias} dias")
        linhas.append(f"- {c['fornecedor']} ({c['objeto']}): {situacao}")
    if not alertas:
        linhas.append("- Nenhum")
    return "\n".join(linhas) + "\n"


def salvar_relatorio(notas, caminho):
    # ; e BOM para o Excel em português abrir direto
    with open(caminho, "w", encoding="utf-8-sig", newline="") as arquivo:
        saida = csv.writer(arquivo, delimiter=";")
        saida.writerow(["Nota", "Fornecedor", "Valor", "Status", "Pendências"])
        for n in notas:
            valor = "" if n["valor"] is None else f"{n['valor']:.2f}"
            saida.writerow([
                n["numero"], n["fornecedor"], valor.replace(".", ","),
                "Revisar" if n["problemas"] else "OK",
                "; ".join(n["problemas"]),
            ])


def main(cnpj_empresa=None):
    hoje = date.today()
    pedidos = ler_csv(DADOS / "pedidos.csv")
    contratos = ler_csv(DADOS / "contratos.csv")
    notas = [ler_nota(c) for c in sorted((DADOS / "notas").glob("*.xml"))]
    conferidas = conferir_notas(notas, pedidos, contratos, hoje,
                                cnpj_empresa=cnpj_empresa)

    resumo = montar_resumo(
        conferidas, contratos_em_alerta(contratos, hoje), hoje)
    (BASE / "resumo.md").write_text(resumo, encoding="utf-8")
    salvar_relatorio(conferidas, BASE / "relatorio.csv")
    print(resumo)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cnpj", help="CNPJ da empresa que recebe as notas")
    main(parser.parse_args().cnpj)