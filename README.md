# Conferência de notas fiscais de TI

Lê XMLs de NF-e, compara com pedidos e contratos e gera um resumo para o gestor.

## O que aponta
- Diferença de valor ou de CNPJ em relação ao pedido
- Pedido não encontrado e nota duplicada
- Fornecedor sem contrato vigente
- Contratos vencidos ou que vencem em até 60 dias

## Como rodar
Requer Python 3.8 ou superior, sem bibliotecas externas.

    python conferencia.py

O resultado aparece no terminal e em `resumo.md`.

## Limites
Os dados são fictícios e os XMLs são simplificados. Notas de serviço (NFS-e)
têm outro layout e ainda não são lidas.
