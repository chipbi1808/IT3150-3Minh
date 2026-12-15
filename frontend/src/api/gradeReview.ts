// Scores use exact units of 0.0001, matching the server's Decimal policy.
export function scoreUnits(value: string): bigint | null {
  if (!/^(0|[1-9][0-9]*)(\.[0-9]+)?$/.test(value)) return null;
  const [whole, fraction = ""] = value.split(".");
  const significant = fraction.replace(/0+$/, "");
  if (significant.length > 4) return null;
  return BigInt(whole) * 10000n + BigInt(significant.padEnd(4, "0"));
}

export function scoreText(units: bigint): string {
  const fraction = (units % 10000n).toString().padStart(4, "0").replace(/0+$/, "");
  return `${units / 10000n}${fraction ? `.${fraction}` : ""}`;
}
