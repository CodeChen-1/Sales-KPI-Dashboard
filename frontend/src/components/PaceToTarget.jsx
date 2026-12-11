import React from "react";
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

export default function PaceToTarget({ pace, month, hasSliceFilter }) {
  if (!month) {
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
          <div className="pace-value">{rm(pace.target, "N/A")}</div>
          <div className="pace-label">Target</div>
        </div>
        <div className="pace-stat">
          <div className={`pace-value pace-diff ${pace.status}`}>
            {signedDiff || "N/A"}
          </div>
          <div className="pace-label">Pace vs target</div>
        </div>
      </div>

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
