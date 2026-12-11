import React, { useCallback, useEffect, useState } from "react";
import * as api from "./api.js";
import FilterBar from "./components/FilterBar.jsx";
import KpiCards from "./components/KpiCards.jsx";
import PaceToTarget from "./components/PaceToTarget.jsx";
import Breakdown from "./components/Breakdown.jsx";
import AddSaleForm from "./components/AddSaleForm.jsx";
import SalesTable from "./components/SalesTable.jsx";

function currentMonth() {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kuala_Lumpur",
    year: "numeric",
    month: "2-digit",
  }).formatToParts(new Date());
  const y = parts.find((p) => p.type === "year")?.value;
  const m = parts.find((p) => p.type === "month")?.value;
  return `${y}-${m}`;
}

function nextMonth(ym) {
  const [yStr, mStr] = ym.split("-");
  let y = Number(yStr);
  let m = Number(mStr) + 1;
  if (m > 12) {
    m = 1;
    y += 1;
  }
  return `${y}-${String(m).padStart(2, "0")}`;
}

export default function App() {
  const [filters, setFilters] = useState({ month: currentMonth(), category: "", channel: "" });
  const [options, setOptions] = useState({ categories: [], channels: [], months: [] });
  const [summary, setSummary] = useState(null);
  const [pace, setPace] = useState(null);
  const [sales, setSales] = useState([]);
  const [error, setError] = useState(null);

  const loadFilters = useCallback(async () => {
    try {
      const f = await api.getFilters();
      const upcoming = nextMonth(currentMonth());
      const months = Array.from(new Set([upcoming, ...(f.months || [])])).sort((a, b) =>
        b.localeCompare(a)
      );
      setOptions({ ...f, months });
    } catch {}
  }, []);

  const load = useCallback(async () => {
    try {
      setError(null);
      const [s, list, p] = await Promise.all([
        api.getSummary(filters),
        api.getSales(filters),
        filters.month ? api.getPace(filters.month) : Promise.resolve(null),
      ]);
      setSummary(s);
      setSales(list);
      setPace(p);
    } catch (e) {
      setError(String(e.message || e));
    }
  }, [filters]);

  const reloadAll = useCallback(() => {
    load();
    loadFilters();
  }, [load, loadFilters]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    loadFilters();
  }, [loadFilters]);

  return (
    <div className="app">
      <header className="app-header">
        <h1>Sales KPI Dashboard</h1>
        <p className="subtitle">Ops finance overview · all amounts in RM</p>
      </header>

      {error && <div className="error">API error: {error}</div>}

      <FilterBar filters={filters} options={options} onChange={setFilters} />

      {summary && <KpiCards summary={summary} />}

      <PaceToTarget
        pace={pace}
        month={filters.month}
        hasSliceFilter={Boolean(filters.category || filters.channel)}
        onTargetUpdated={load}
      />

      {summary && (
        <div className="grid-2">
          <Breakdown title="Revenue by Category" rows={summary.by_category} labelKey="category" />
          <Breakdown title="Revenue by Channel" rows={summary.by_channel} labelKey="channel" />
        </div>
      )}

      <AddSaleForm options={options} onCreated={reloadAll} />

      <SalesTable sales={sales} onDeleted={reloadAll} />
    </div>
  );
}
