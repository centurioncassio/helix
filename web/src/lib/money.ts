/** Money stays a decimal string end to end (domain.md): sums use integer cents, never float. */

export function toCents(value: string): bigint {
  const match = /^(-?)(\d+)(?:\.(\d{1,2}))?$/.exec(value.trim());
  if (!match) return 0n;
  const [, sign = "", whole = "0", frac = ""] = match;
  const cents = BigInt(whole) * 100n + BigInt(frac.padEnd(2, "0") || "0");
  return sign === "-" ? -cents : cents;
}

export function formatCents(cents: bigint): string {
  const negative = cents < 0n;
  const abs = negative ? -cents : cents;
  const whole = (abs / 100n).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  const frac = (abs % 100n).toString().padStart(2, "0");
  return `${negative ? "-" : ""}R$ ${whole},${frac}`;
}

export function formatBRL(value: string): string {
  return formatCents(toCents(value));
}

export function sumCents(values: string[]): bigint {
  return values.reduce((total, value) => total + toCents(value), 0n);
}
