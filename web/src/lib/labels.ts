import type { DocumentKind, PayableState } from "../api/types";

export interface FieldMeta {
  key: string;
  label: string;
  full?: boolean;
  help?: string;
}

export const INVOICE_FIELDS: FieldMeta[] = [
  { key: "access_key", label: "Chave de acesso", full: true },
  { key: "issuer_cnpj", label: "CNPJ do emitente" },
  { key: "recipient_cnpj", label: "CNPJ do destinatário" },
  { key: "number", label: "Número da nota" },
  { key: "series", label: "Série" },
  {
    key: "issued_at",
    label: "Emissão",
    help: "NF-e em XML: data e hora, como 2018-05-01T10:00:00-03:00. DANFE: só a data, 2018-05-01.",
  },
  { key: "order_reference", label: "Pedido" },
  {
    key: "items_total",
    label: "Soma dos itens (R$)",
    help: "Produtos + frete + seguro + outras despesas + IPI + ICMS ST - desconto.",
  },
  {
    key: "total",
    label: "Total da nota (R$)",
    help: "Use ponto nos centavos, sem separador de milhar: 1234.56",
  },
];

export const BOLETO_FIELDS: FieldMeta[] = [
  { key: "digitable_line", label: "Linha digitável", full: true },
  { key: "beneficiary_cnpj", label: "CNPJ do beneficiário" },
  { key: "order_id", label: "Pedido" },
  {
    key: "installment_number",
    label: "Parcela (ex.: 001)",
    help: "O que vem depois da barra no número do documento: 6/001 é 001.",
  },
  { key: "due_date", label: "Vencimento (AAAA-MM-DD)" },
  {
    key: "amount",
    label: "Valor (R$)",
    help: "Use ponto nos centavos, sem separador de milhar: 1234.56",
  },
];

export const INSTALLMENT_LABELS = {
  number: "Duplicata",
  due_date: "Vencimento (AAAA-MM-DD)",
  amount: "Valor (R$)",
} as const;

export const fieldsOf = (kind: DocumentKind): FieldMeta[] =>
  kind === "nfe" ? INVOICE_FIELDS : BOLETO_FIELDS;

/**
 * Interface hint only: which fields a rule code usually points at, so the form opens on them.
 * The rule itself lives in the API; a wrong hint just means the person opens "all fields".
 */
export const CODE_FIELD_HINTS: Record<string, string[]> = {
  R01: ["issuer_cnpj", "recipient_cnpj", "beneficiary_cnpj"],
  R02: ["access_key"],
  R03: ["access_key", "issuer_cnpj", "series", "number", "issued_at"],
  R04: ["digitable_line"],
  R05: ["amount", "due_date", "digitable_line"],
  R06: ["total", "items_total"],
  R07: ["issued_at"],
  C01: ["order_reference", "order_id", "total", "issuer_cnpj"],
  C02: ["order_id", "installment_number", "amount", "due_date", "beneficiary_cnpj"],
  C03: ["access_key", "digitable_line"],
};

export const PAYABLE_STATES: Record<PayableState, { label: string; tone: string }> = {
  awaiting_boleto: { label: "Aguardando boleto", tone: "neutral" },
  ready: { label: "Pronto", tone: "info" },
  awaiting_approval: { label: "Aguardando aprovação", tone: "warn" },
  approved: { label: "Aprovado", tone: "good" },
  exported: { label: "Exportado", tone: "info" },
  refused: { label: "Recusado", tone: "bad" },
};

export interface DemoUser {
  id: string;
  name: string;
  roleLabel: string;
}

/** Simulated login (T9): the API looks the role up by id, so this list is only a menu. */
export const USERS: DemoUser[] = [
  { id: "u-analyst-1", name: "Ana Analista", roleLabel: "Analista" },
  { id: "u-analyst-2", name: "Bruno Analista", roleLabel: "Analista" },
  { id: "u-manager", name: "Gil Gestor", roleLabel: "Gestor" },
];

/** The API's rule messages are in English; these are the same rules, worded for the person. */
export function explainRule(message: string): string {
  if (message.includes("(I8)")) return "Acima da alçada de analista (I8): peça a um gestor.";
  if (message.includes("(I9)")) return "Bloqueado (I9): quem corrigiu o documento não pode aprovar o título.";
  return message;
}

export const REJECT_REASONS = [
  "Documento duplicado já pago",
  "Fornecedor incorreto",
  "Documento ilegível; solicitar reenvio",
];

export const REFUSE_REASONS = [
  "Divergência comercial com fornecedor",
  "Pedido cancelado posteriormente",
  "Aguardando nota de crédito",
];
