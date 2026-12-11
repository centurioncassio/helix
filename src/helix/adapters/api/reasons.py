"""Rule code -> business wording (ADR-0009 codes, plus the worker failure codes)."""

REASONS: dict[str, str] = {
    "R01": "CNPJ inválido: o número não passa na conferência do dígito verificador.",
    "R02": "Chave de acesso da NF-e inválida: tamanho ou dígito verificador não confere.",
    "R03": "Dados da NF-e divergem da chave de acesso (emitente, série, número ou mês).",
    "R04": "Linha digitável do boleto inválida: os dígitos verificadores não conferem.",
    "R05": "Valor ou vencimento impressos no boleto divergem da linha digitável.",
    "R06": "Os valores não fecham: a soma dos itens ou das duplicatas difere do total da NF-e.",
    "R07": "Datas incoerentes: emissão antes da compra ou vencimento antes da emissão.",
    "R08": "Campo obrigatório ausente, em formato inválido ou número de duplicata repetido.",
    "C01": "NF-e não confere com o pedido: pedido inexistente, outro fornecedor ou valor.",
    "C02": "Boleto não casa com a duplicata (fornecedor, valor ou vencimento) ou já há boleto.",
    "C03": "Documento já registrado antes (chave de acesso ou linha digitável repetida).",
    "CONFIRMATION_REQUIRED": "DANFE escaneada lida por IA: confira no documento o número, o "
    "vencimento e o valor de cada duplicata; confirme ou corrija.",
    "EXTRACTION_FAILED": "Não foi possível ler o documento após várias tentativas.",
    "PROCESSING_FAILED": "Falha ao processar o documento após várias tentativas.",
}

UNKNOWN_REASON = "Motivo não catalogado; veja o detalhe técnico."


def business_reason(code: str) -> str:
    return REASONS.get(code, UNKNOWN_REASON)
