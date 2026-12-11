import { formatBRL, formatCents, sumCents, toCents } from "./money";

describe("money", () => {
  it("reads decimal strings as exact cents", () => {
    expect(toCents("1234.56")).toBe(123456n);
    expect(toCents("0.1")).toBe(10n);
    expect(toCents("7")).toBe(700n);
    expect(toCents("-2.50")).toBe(-250n);
  });

  it("sums without the float error of 0.1 + 0.2", () => {
    expect(sumCents(["0.10", "0.20"])).toBe(30n);
    expect(formatCents(sumCents(["0.10", "0.20"]))).toBe("R$ 0,30");
  });

  it("formats in reais with thousands separators", () => {
    expect(formatBRL("1063.19")).toBe("R$ 1.063,19");
    expect(formatBRL("1234567.8")).toBe("R$ 1.234.567,80");
  });
});
