import type { DocumentOut, Installment } from "../api/types";
import { CODE_FIELD_HINTS, fieldsOf, INSTALLMENT_LABELS, type FieldMeta } from "./labels";

export type FormMode = "blank" | "confirm" | "fix";

export const CONFIRMATION_CODE = "CONFIRMATION_REQUIRED";

export function formMode(doc: DocumentOut): FormMode {
  if (!doc.extracted_fields) return "blank";
  const confirming = doc.kind === "nfe" && doc.findings.some((f) => f.code === CONFIRMATION_CODE);
  return confirming ? "confirm" : "fix";
}

export function textOf(value: unknown): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  return JSON.stringify(value);
}

export function readInstallments(doc: DocumentOut): Installment[] {
  const raw = doc.extracted_fields?.installments;
  if (!Array.isArray(raw)) return [];
  return raw.map((row: Record<string, unknown>) => ({
    number: textOf(row.number),
    due_date: textOf(row.due_date),
    amount: textOf(row.amount),
  }));
}

/** Fields that open by default: the ones the findings point at, else everything. */
export function openFields(doc: DocumentOut, mode: FormMode): FieldMeta[] {
  const all = fieldsOf(doc.kind);
  if (mode === "blank") return all;
  const hinted = flaggedKeys(doc);
  const open = all.filter((m) => hinted.has(m.key));
  return mode === "confirm" || open.length > 0 ? open : all;
}

export function flaggedKeys(doc: DocumentOut): Set<string> {
  return new Set(doc.findings.flatMap((f) => CODE_FIELD_HINTS[f.code] ?? []));
}

export function initialValues(doc: DocumentOut): Record<string, string> {
  return Object.fromEntries(
    fieldsOf(doc.kind).map((m) => [m.key, textOf(doc.extracted_fields?.[m.key])]),
  );
}

/**
 * What goes to the API: every field when nothing was read, otherwise only what the person
 * changed. A DANFE being confirmed always sends its installments (the confirmation itself).
 */
export function buildPatch(
  doc: DocumentOut,
  mode: FormMode,
  values: Record<string, string>,
  installments: Installment[],
): Record<string, unknown> {
  const before = initialValues(doc);
  const patch: Record<string, unknown> = {};
  for (const m of fieldsOf(doc.kind)) {
    const value = values[m.key] ?? "";
    if (mode === "blank" || value !== before[m.key]) patch[m.key] = value;
  }
  const original = readInstallments(doc);
  const changed = JSON.stringify(original) !== JSON.stringify(installments);
  if (doc.kind === "nfe" && (mode !== "fix" || changed)) patch.installments = installments;
  return patch;
}

export function blankLabels(
  doc: DocumentOut,
  values: Record<string, string>,
  installments: Installment[],
): string[] {
  const blanks = fieldsOf(doc.kind)
    .filter((m) => !(values[m.key] ?? "").trim())
    .map((m) => m.label);
  if (doc.kind === "nfe") {
    installments.forEach((row, i) => {
      for (const name of ["number", "due_date", "amount"] as const) {
        if (!row[name].trim()) blanks.push(`${INSTALLMENT_LABELS[name]} da duplicata ${String(i + 1)}`);
      }
    });
  }
  return blanks;
}
