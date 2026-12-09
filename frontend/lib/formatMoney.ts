// Rupee amounts for settlement screens: Indian digit grouping, and a negative amount reads "-Rs 1,50,000" (never "₹-150000").

export function formatRupees(value: string | number): string {
  const amount = Math.round(Number(value));
  if (!Number.isFinite(amount)) return "—";
  const digits = Math.abs(amount).toLocaleString("en-IN", { maximumFractionDigits: 0 });
  return `${amount < 0 ? "-" : ""}Rs ${digits}`;
}

/** Payroll amounts: rupee symbol, Indian digit grouping and always two decimals (₹15,000.00, ₹832.50), so whole and
 * part-rupee amounts read alike and line up in a column. Paise are never hidden from a pay figure. */
export function formatPayAmount(value: string | number): string {
  const amount = Number(value);
  if (!Number.isFinite(amount)) return "—";
  const digits = Math.abs(amount).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return `${amount < 0 ? "-" : ""}₹${digits}`;
}
