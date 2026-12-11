const BASE = import.meta.env.VITE_API_URL || "http://localhost:8010";

function qs(obj) {
  const p = new URLSearchParams();
  Object.entries(obj || {}).forEach(([k, v]) => {
    if (v) p.set(k, v);
  });
  const s = p.toString();
  return s ? `?${s}` : "";
}

function parseErrorText(text, statusText, status) {
  if (!text) return statusText || `HTTP ${status}`;
  try {
    const data = JSON.parse(text);
    if (typeof data?.detail === "string") return data.detail;
    if (Array.isArray(data?.detail) && data.detail.length > 0) {
      return data.detail
        .map((err) => {
          const field = Array.isArray(err.loc) ? err.loc[err.loc.length - 1] : null;
          return field ? `${field}: ${err.msg}` : err.msg;
        })
        .join("; ");
    }
  } catch {}
  return text;
}

async function request(path, opts) {
  const res = await fetch(BASE + path, opts);
  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText);
    throw new Error(parseErrorText(text, res.statusText, res.status));
  }
  return res.json();
}

export const getSummary = (q) => request(`/api/summary${qs(q)}`);
export const getPace = (month) => request(`/api/pace${qs({ month })}`);
export const getSales = (q) => request(`/api/sales${qs(q)}`);
export const getFilters = () => request(`/api/filters`);

export const createSale = (body) =>
  request(`/api/sales`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

export const deleteSale = (id) => request(`/api/sales/${id}`, { method: "DELETE" });

export const upsertTarget = (month, target_amount) =>
  request(`/api/targets/${month}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ target_amount }),
  });
