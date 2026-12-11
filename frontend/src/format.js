export const rm = (n, fallback = "—") => {
  if (n == null) return fallback;
  const num = Number(n);
  if (!Number.isFinite(num)) return fallback;
  return (
    "RM " +
    num.toLocaleString("en-MY", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    })
  );
};

export const pct = (n, fallback = "—") => {
  if (n == null) return fallback;
  const num = Number(n);
  if (!Number.isFinite(num)) return fallback;
  return num.toLocaleString("en-MY", { maximumFractionDigits: 1 }) + "%";
};
