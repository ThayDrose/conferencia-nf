"""Confere notas fiscais (XML de NF-e) contra pedidos e contratos."""
import argparse
import csv
import re
import xml.etree.ElementTree as ET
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
    """Converte texto em Decimal. Devolve None se não der para ler."""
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
    texto = f"{valor:,.2f}"
    return "R$ " + texto.replace(",", "_").replace(".", ",").replace("_", ".")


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

    pedido_cab = campo(".//n:compra/n:xPed")
    pedidos_itens = {
        el.text.strip()
        for el in raiz.findall(".//n:det/n:prod/n:xPed", namespaces=NS)
        if el.text and el.text.strip()
    }
    pedido = pedido_cab or (
        next(iter(pedidos_itens)) if len(pedidos_itens) == 1 else "")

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
    pedidos_por_numero = {p["pedido"].strip(): p for p in pedidos}
    contratos_por_cnpj = {}
    for c in contratos:
        contratos_por_cnpj.setdefault(so_digitos(c["cnpj"]), []).append(c)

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

        id_unico = nota["chave"] or (
            nota["cnpj"], nota["serie"], nota["numero"])
        if id_unico in vistas:
            problemas.append("nota duplicada")
        vistas.add(id_unico)

        pedido = pedidos_por_numero.get(nota["pedido"])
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
            for c in contratos_por_cnpj.get(nota["cnpj"], [])
        )
        if not vigente:
            problemas.append("fornecedor sem contrato vigente na emissão")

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
    """CSV com ; e acentuação que o Excel em português abre direto."""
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