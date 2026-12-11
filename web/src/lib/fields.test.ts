import type { DocumentOut } from "../api/types";
import { buildPatch, formMode, initialValues, openFields, readInstallments } from "./fields";

function doc(overrides: Partial<DocumentOut>): DocumentOut {
  return {
    id: "d1",
    kind: "nfe",
    format: "xml",
    state: "exception",
    content_hash: "h",
    original_name: "n.xml",
    size_bytes: 1,
    received_at: "2026-01-01T00:00:00",
    attempts: 0,
    findings: [{ code: "R06", severity: "error", reason: "r", motive: "m" }],
    extracted_fields: {
      total: "10.00",
      items_total: "9.00",
      installments: [{ number: "001", due_date: "2026-02-01", amount: "10.00" }],
    },
    ...overrides,
  };
}

describe("correction patch", () => {
  it("sends only the field the person changed", () => {
    const d = doc({});
    const values = { ...initialValues(d), total: "9.00" };
    expect(buildPatch(d, formMode(d), values, readInstallments(d))).toEqual({ total: "9.00" });
  });

  it("sends nothing when nothing changed", () => {
    const d = doc({});
    expect(buildPatch(d, formMode(d), initialValues(d), readInstallments(d))).toEqual({});
  });

  it("always sends the installments of a DANFE being confirmed", () => {
    const d = doc({
      format: "pdf",
      findings: [{ code: "CONFIRMATION_REQUIRED", severity: "error", reason: "r", motive: "m" }],
    });
    expect(formMode(d)).toBe("confirm");
    const patch = buildPatch(d, "confirm", initialValues(d), readInstallments(d));
    expect(patch).toEqual({ installments: readInstallments(d) });
  });

  it("sends every field when nothing was read", () => {
    const d = doc({ kind: "boleto", format: "pdf", extracted_fields: null });
    expect(formMode(d)).toBe("blank");
    const values = { ...initialValues(d), amount: "5.00" };
    const patch = buildPatch(d, "blank", values, []);
    expect(Object.keys(patch).sort()).toEqual(
      ["amount", "beneficiary_cnpj", "digitable_line", "due_date", "installment_number", "order_id"],
    );
  });

  it("opens the fields the findings point at, and every field when none matches", () => {
    expect(openFields(doc({}), "fix").map((m) => m.key)).toEqual(["items_total", "total"]);
    const unknown = doc({ findings: [{ code: "X99", severity: "error", reason: "r", motive: "m" }] });
    expect(openFields(unknown, "fix").length).toBe(9);
  });
});
