import React, { useEffect, useState } from "react";
import * as api from "../api.js";
import { rm, pct } from "../format.js";

const STATUS_LABELS = {
  on_track: "On Track",
  at_risk: "At Risk",
  na: "N/A",
};

function formatSignedRm(n) {
  if (n == null) return null;
  const num = Number(n);
  if (!Number.isFinite(num)) return null;
  const sign = num > 0 ? "+" : num < 0 ? "-" : "";
  return `${sign}${rm(Math.abs(num))}`;
}

export default function PaceToTarget({ pace, month, hasSliceFilter, onTargetUpdated }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState(null);

  useEffect(() => {
    setEditing(false);
    setSaveError(null);
  }, [month]);

  if (!month) {
    const startEdit = () => {
    setDraft(pace.target != null ? String(pace.target) : "");
    setSaveError(null);
    setEditing(true);
  };

  const cancelEdit = () => {
    setEditing(false);
    setSaveError(null);
  };

  const submitTarget = async (e) => {
    e.preventDefault();
    const amount = Number(draft);
    if (!Number.isFinite(amount) || amount <= 0) {
      setSaveError("Target must be greater than 0.");
      return;
    }
    setSaving(true);
    setSaveError(null);
    try {
      await api.upsertTarget(pace.month, amount);
      setEditing(false);
      await onTargetUpdated?.();
    } catch (err) {
      setSaveError(err.message || "Failed to update target");
    } finally {
      setSaving(false);
    }
  };

  return (
      <div className="panel pace-panel">
        <div className="pace-header">
          <h2>Pace to Target</h2>
        </div>
        <p className="muted">Select a specific month to view Pace to Target.</p>
      </div>
    );
  }

  if (!pace) return null;

  const signedDiff = formatSignedRm(pace.pace_diff_rm);
  const barWidth =
    pace.pace_pct != null && Number.isFinite(Number(pace.pace_pct))
      ? Math.max(0, Math.min(100, Number(pace.pace_pct)))
      : 0;

  const startEdit = () => {
    setDraft(pace.target != null ? String(pace.target) : "");
    setSaveError(null);
    setEditing(true);
  };

  const cancelEdit = () => {
    setEditing(false);
    setSaveError(null);
  };

  const submitTarget = async (e) => {
    e.preventDefault();
    const amount = Number(draft);
    if (!Number.isFinite(amount) || amount <= 0) {
      setSaveError("Target must be greater than 0.");
      return;
    }
    setSaving(true);
    setSaveError(null);
    try {
      await api.upsertTarget(pace.month, amount);
      setEditing(false);
      await onTargetUpdated?.();
    } catch (err) {
      setSaveError(err.message || "Failed to update target");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="panel pace-panel">
      <div className="pace-header">
        <div className="pace-title-group">
          <h2>Pace to Target · {pace.month}</h2>
          {hasSliceFilter && (
            <span className="pace-note">
              Whole-month pace — ignores category/channel filters
            </span>
          )}
        </div>
        <span className={`pace-status ${pace.status}`}>
          {STATUS_LABELS[pace.status] || "N/A"}
        </span>
      </div>

      <div className="pace-grid">
        <div className="pace-stat">
          <div className="pace-value">{rm(pace.mtd_revenue, "N/A")}</div>
          <div className="pace-label">Month-to-date</div>
        </div>
        <div className="pace-stat">
          <div className="pace-value">
            {pace.days_elapsed} / {pace.days_in_month}
          </div>
          <div className="pace-label">Days elapsed</div>
        </div>
        <div className="pace-stat">
          <div className="pace-value">{rm(pace.projected_revenue, "N/A")}</div>
          <div className="pace-label">
            {pace.period_status === "past" ? "Actual total" : "Projected month-end"}
          </div>
        </div>
        <div className="pace-stat">
          {editing ? (
            <form className="pace-target-form" onSubmit={submitTarget}>
              <input
                type="number"
                step="0.01"
                min="0.01"
                className="pace-target-input"
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Escape") cancelEdit();
                }}
                disabled={saving}
                autoFocus
                required
              />
              <div className="pace-target-actions">
                <button type="submit" className="pace-save-btn" disabled={saving}>
                  {saving ? "…" : "Save"}
                </button>
                <button
                  type="button"
                  className="link-btn"
                  onClick={cancelEdit}
                  disabled={saving}
                >
                  Cancel
                </button>
              </div>
            </form>
          ) : (
            <div className="pace-value">{rm(pace.target, "N/A")}</div>
          )}
          <div className="pace-label-row">
            <span className="pace-label">Target</span>
            {!editing && (
              <button type="button" className="link-btn pace-edit-btn" onClick={startEdit}>
                {pace.target != null ? "Edit" : "Set"}
              </button>
            )}
          </div>
        </div>
        <div className="pace-stat">
          <div className={`pace-value pace-diff ${pace.status}`}>
            {signedDiff || "N/A"}
          </div>
          <div className="pace-label">Pace vs target</div>
        </div>
      </div>

      {saveError && <div className="error pace-error">{saveError}</div>}

      <div className="pace-bar-row">
        <div className="pace-bar-track">
          <div
            className={`pace-bar-fill ${pace.status}`}
            style={{ width: `${barWidth}%` }}
          />
        </div>
        <span className={`pace-bar-pct ${pace.status}`}>
          {pct(pace.pace_pct, "N/A")}
        </span>
      </div>
    </div>
  );
}
