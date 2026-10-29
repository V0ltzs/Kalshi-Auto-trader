import { useEffect, useState } from "react";

type Report = {
  status: string;
  observed_at: string;
  mode: string;
  live_enabled: boolean;
  database: {
    healthy: boolean;
    backend: string;
    latency_ms: number | null;
    revisions?: string[];
  };
  workers: {
    workers: {
      name: string;
      phase: string;
      heartbeat: string | null;
      alive: boolean;
      error: string | null;
    }[];
  } | null;
  research: {
    enabled: boolean;
    training_enabled: boolean;
    worker_alive: boolean;
    heartbeat: string | null;
    last_collection: string | null;
    job_totals: Record<string, number>;
  } | null;
  paper: {
    enabled: boolean;
    account_halted: boolean;
    worker_alive: boolean;
  } | null;
  providers:
    | {
        source: string;
        status: string;
        last_check: string | null;
        quota: {
          remaining?: number;
          used?: number;
          last_request_credits?: number;
        } | null;
        retry_at: string | null;
        reason: string | null;
      }[]
    | null;
  models: Record<string, { version: string | null; ready: boolean }> | null;
  forward: {
    genuine_predictions: number;
    genuine_resolved_predictions: number;
    predictions: number;
    unique_games: number;
    unresolved_predictions: number;
    latest_valid_prediction: string | null;
    last_resolved_game_at: string | null;
  } | null;
  comparisons:
    | {
        protocol_id: string;
        league: string;
        challenger: string;
        champion: string;
        requirements: {
          primary_games: number;
          primary_weeks: number;
          holdout_games: number;
          holdout_weeks: number;
        };
        review: {
          status: string;
          primary_games: number;
          holdout_games: number;
          resolved_pairs: number;
          missing_outcome_rate: number;
          statistical_improvement_supported: boolean;
        };
      }[]
    | null;
  backup: {
    created_at?: string;
    at: string;
    status: string;
    backup_id: string;
    restoration_verified?: boolean;
  } | null;
  restoration: {
    at: string;
    status: string;
    artifacts_verified: number;
    financial_rows_unchanged: boolean;
  } | null;
  resources: {
    disk_free_mib: number | null;
    resident_mib: number | null;
    peak_mib: number | null;
    last_ingestion_ms: number | null;
    last_prediction_ms: number | null;
    last_training_seconds: number | null;
    oldest_queued_at: string | null;
  } | null;
  alerts: { severity: string; message: string; action: string }[];
};

const when = (value?: string | null) =>
  value ? new Date(value).toLocaleString() : "Unavailable";
const measured = (value?: number | null, unit = "") =>
  value == null ? "Unavailable" : `${value.toFixed(2)}${unit}`;
const flag = (value?: boolean) =>
  value == null ? "Unavailable" : value ? "ON" : "OFF";

export default function OperationsPanel({
  token,
  request,
}: {
  token: string;
  request: (path: string, body?: unknown) => Promise<unknown>;
}) {
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState("");
  const [actionError, setActionError] = useState("");
  const [busy, setBusy] = useState(false);
  async function refresh() {
    try {
      const response = await fetch("/api/operations");
      if (!response.ok) throw new Error("Operational service unavailable");
      setReport(await response.json());
      setError("");
    } catch {
      setReport(null);
      setError(
        "Operational status unavailable. Cached values do not establish current health.",
      );
    }
  }
  useEffect(() => {
    let active = true;
    const poll = () => {
      if (active) void refresh();
    };
    poll();
    const timer = setInterval(poll, 10000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);
  async function toggleTraining() {
    if (!report?.research || busy) return;
    setBusy(true);
    setActionError("");
    try {
      await request("/learning/training-control", {
        enabled: !report.research.training_enabled,
      });
      await refresh();
    } catch (e) {
      setActionError(
        e instanceof Error ? e.message : "Training control rejected",
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <section
      aria-label="Operations"
      className="my-6 rounded border border-slate-700 bg-slate-900 p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-xl font-bold">Operations and forward evidence</h2>
        <button
          onClick={() => void refresh()}
          className="rounded bg-slate-700 px-3 py-2"
        >
          Refresh operations
        </button>
      </div>
      <p className="my-2 text-sm text-slate-300">
        Paper only. Research, training, paper authority and emergency halt are
        independent. Recovery never authorizes a trade or a model promotion.
      </p>
      {(error || actionError) && (
        <p role="alert" className="my-3 text-rose-300">
          {error || actionError}
        </p>
      )}
      {!report ? (
        <p>Unavailable: waiting for operational evidence.</p>
      ) : (
        <>
          <p className="my-3">
            Operational status:{" "}
            <strong>{error ? "Unavailable" : report.status}</strong> · observed{" "}
            {when(report.observed_at)}
          </p>
          <div className="grid gap-3 md:grid-cols-3">
            <article
              className="rounded bg-slate-800 p-3"
              aria-label="Database and workers"
            >
              <h3 className="font-semibold">Database and workers</h3>
              <p>
                Database: {report.database.backend} ·{" "}
                {report.database.healthy ? "connected" : "UNAVAILABLE"}
              </p>
              <p>
                Database query: {measured(report.database.latency_ms, " ms")}
              </p>
              <p>
                Research: {flag(report.research?.enabled)} · worker{" "}
                {report.research
                  ? report.research.worker_alive
                    ? "alive"
                    : "unavailable"
                  : "Unavailable"}
              </p>
              <p>Research heartbeat: {when(report.research?.heartbeat)}</p>
              <p>Last ingestion: {when(report.research?.last_collection)}</p>
              {report.workers?.workers.map((w) => (
                <p key={w.name}>
                  {w.name}: {w.alive ? w.phase : "unavailable"} ·{" "}
                  {when(w.heartbeat)}
                  {w.error ? ` · ${w.error}` : ""}
                </p>
              ))}
            </article>
            <article
              className="rounded bg-slate-800 p-3"
              aria-label="Execution and training state"
            >
              <h3 className="font-semibold">Execution and training</h3>
              <p>Paper authority: {flag(report.paper?.enabled)}</p>
              <p>
                Emergency halt:{" "}
                {report.paper == null
                  ? "Unavailable"
                  : report.paper.account_halted
                    ? "ACTIVE"
                    : "inactive"}
              </p>
              <p>Live trading: {report.live_enabled ? "ERROR" : "DISABLED"}</p>
              <button
                role="switch"
                aria-label="Challenger training"
                aria-checked={report.research?.training_enabled ?? false}
                disabled={!token || busy || !report.research || !!error}
                onClick={() => void toggleTraining()}
                className="my-2 rounded bg-cyan-800 px-3 py-2 disabled:opacity-40"
              >
                Training {flag(report.research?.training_enabled)}
              </button>
              <p className="text-sm text-slate-300">
                Pause stops new training claims; an in-flight job may finish
                safely. This control never changes paper authority.
              </p>
              <p>
                Training queue:{" "}
                {report.research
                  ? Object.entries(report.research.job_totals)
                      .map(([k, v]) => `${k}: ${v}`)
                      .join(" · ")
                  : "Unavailable"}
              </p>
              {report.models &&
                Object.entries(report.models).map(([league, m]) => (
                  <p key={league}>
                    {league}: {m.version ?? "Unavailable"} ·{" "}
                    {m.ready ? "verified and loaded" : "not ready"}
                  </p>
                ))}
            </article>
            <article
              className="rounded bg-slate-800 p-3"
              aria-label="Backup and measured resources"
            >
              <h3 className="font-semibold">Recovery and resources</h3>
              <p>
                Last backup:{" "}
                {when(report.backup?.created_at ?? report.backup?.at)}
              </p>
              <p>Latest restoration test: {when(report.restoration?.at)}</p>
              <p>
                Restored financial rows:{" "}
                {report.restoration
                  ? report.restoration.financial_rows_unchanged
                    ? "verified unchanged"
                    : "FAILED"
                  : "Unavailable"}
              </p>
              <p>
                Memory resident / peak:{" "}
                {measured(report.resources?.resident_mib, " MiB")} /{" "}
                {measured(report.resources?.peak_mib, " MiB")}
              </p>
              <p>
                Artifact disk free:{" "}
                {measured(report.resources?.disk_free_mib, " MiB")}
              </p>
              <p>
                Ingestion:{" "}
                {measured(report.resources?.last_ingestion_ms, " ms")}
              </p>
              <p>
                Prediction:{" "}
                {measured(report.resources?.last_prediction_ms, " ms")}
              </p>
              <p>
                Training:{" "}
                {measured(report.resources?.last_training_seconds, " s")}
              </p>
              <p>
                Oldest queued job: {when(report.resources?.oldest_queued_at)}
              </p>
            </article>
          </div>
          <h3 className="mt-5 font-semibold">Genuine forward ledger</h3>
          <p>
            Predictions: {report.forward?.genuine_predictions ?? "Unavailable"}{" "}
            · resolved:{" "}
            {report.forward?.genuine_resolved_predictions ?? "Unavailable"} ·
            unique games: {report.forward?.unique_games ?? "Unavailable"}
          </p>
          <p>
            Latest valid prediction:{" "}
            {when(report.forward?.latest_valid_prediction)} · last resolved
            game: {when(report.forward?.last_resolved_game_at)}
          </p>
          <p className="text-sm text-slate-300">
            Shared games and repeated quotes are not independent samples.
            Historical backtests remain separate. Final holdout metrics stay
            unavailable until the predeclared cohort resolves.
          </p>
          {!report.comparisons?.length ? (
            <p>Insufficient evidence: no registered forward comparison.</p>
          ) : (
            report.comparisons.map((c) => (
              <article
                key={c.protocol_id}
                className="my-2 rounded bg-slate-800 p-3"
              >
                <h4>
                  {c.league} · {c.challenger}
                </h4>
                <p>
                  {c.review.status.replaceAll("_", " ")} · primary{" "}
                  {c.review.primary_games}/{c.requirements.primary_games} games
                  across at least {c.requirements.primary_weeks} weeks · final{" "}
                  {c.review.holdout_games}/{c.requirements.holdout_games} across{" "}
                  {c.requirements.holdout_weeks} later weeks
                </p>
                <p>
                  Resolved pairs: {c.review.resolved_pairs} · missing outcomes{" "}
                  {measured(c.review.missing_outcome_rate * 100, "%")}.
                  Improvement{" "}
                  {c.review.statistical_improvement_supported
                    ? "supported for review; manual approval required"
                    : "not established"}
                  .
                </p>
              </article>
            ))
          )}
          <h3 className="mt-5 font-semibold">
            Provider availability and quota
          </h3>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr>
                  <th>Source</th>
                  <th>Status / check</th>
                  <th>Quota remaining / used</th>
                  <th>Action / retry</th>
                </tr>
              </thead>
              <tbody>
                {report.providers?.map((p) => (
                  <tr key={p.source} className="border-t border-slate-700">
                    <td className="p-2">{p.source}</td>
                    <td>
                      {p.status} · {when(p.last_check)}
                    </td>
                    <td>
                      {p.quota?.remaining ?? "Unavailable"} /{" "}
                      {p.quota?.used ?? "Unavailable"}
                    </td>
                    <td>
                      {p.reason ?? "No current error"} · {when(p.retry_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!report.providers && (
              <p>Unavailable: no provider health snapshot.</p>
            )}
          </div>
          {report.alerts.map((a, i) => (
            <p
              key={i}
              className={
                a.severity === "critical"
                  ? "my-2 text-rose-300"
                  : "my-2 text-amber-200"
              }
            >
              {a.severity.toUpperCase()}: {a.message}. {a.action}.
            </p>
          ))}
        </>
      )}
    </section>
  );
}
