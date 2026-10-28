import { useEffect, useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

type Scores = {
  games: number | null;
  accuracy: number | null;
  brier: number | null;
  log_loss: number | null;
  expected_calibration_error: number | null;
};
type Forward = {
  games: number;
  week_clusters: number;
  ready: boolean;
  frozen: boolean;
  improvement: boolean;
  candidate_metrics: Scores | null;
  champion_metrics: Scores | null;
  paired_brier_interval: number[] | null;
  alpha_budget: number;
  last_observation_cutoff?: string;
};
type Pattern = {
  name: string;
  hypothesis: string;
  games: number;
  effect: number | null;
  interval_95: number[] | null;
  holm_adjusted_p?: number;
  exploratory: boolean;
  improves_champion: boolean | null;
};
type Model = {
  version: string;
  league: string;
  status: string;
  origin: string;
  created_at: string;
  metadata: {
    selected_family: string;
    dataset_version?: string;
    trained_at: string;
    labels_available_through: string;
    feature_version: string;
    validated: boolean;
    pooled_metrics: Scores;
    patterns?: { findings: Pattern[]; limits: string[] };
  };
  evidence: {
    recommended?: boolean;
    reason?: string;
    forward_evaluation?: Forward | null;
    checks?: Record<string, boolean>;
  };
};
type Champion = { version: string; generation: number };
type State = {
  enabled: boolean;
  worker_alive: boolean;
  heartbeat: string | null;
  last_collection: string | null;
  last_training_attempt: string | null;
  next_evaluation: string | null;
  error: string | null;
  champions: Record<string, Champion | null>;
  models: Model[];
  checkpoints: {
    league: string;
    games: number;
    new_games: number;
    dataset_version: string;
  }[];
  jobs: {
    id: string;
    league: string;
    status: string;
    attempts: number;
    error: string | null;
    created_at: string;
  }[];
  history: {
    id: number;
    at: string;
    action: string;
    league: string | null;
    version: string | null;
    actor: string;
  }[];
  shadow_observations: number;
  successful_promotions: number;
  verified_forward_recommendations: number;
  job_totals: Record<string, number>;
  champion_history?: {
    at: string;
    league: string;
    version: string;
    action: string;
    scores: Scores;
  }[];
  daily_history?: {
    at: string;
    jobs: { completed: number };
    analytics?: {
      successful_promotions: number;
      shadow_snapshots: number;
      paired_model_games: number;
    };
  }[];
  providers: { feeds: { source: string; status: string; error?: string }[] };
  policy: {
    forward_min_games: number;
    forward_min_weeks: number;
    max_shadow_models_per_league: number;
    training_timeout_seconds: number;
  };
};
const number = (v: number | null | undefined) =>
  v == null ? "Unavailable" : v.toFixed(4);
const pct = (v: number | null | undefined) =>
  v == null ? "Unavailable" : `${(v * 100).toFixed(2)}%`;
const time = (v: string | null | undefined) =>
  v ? new Date(v).toLocaleString() : "Unavailable";

export default function LearningPanel({
  token,
  request,
}: {
  token: string;
  request: (path: string, body?: unknown) => Promise<unknown>;
}) {
  const [state, setState] = useState<State | null>(null),
    [error, setError] = useState(""),
    [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false),
    [selected, setSelected] = useState<string | null>(null),
    [reviewed, setReviewed] = useState(false),
    [reason, setReason] = useState("");
  const [metric, setMetric] = useState<keyof Scores>("brier"),
    [chartLeague, setChartLeague] = useState("NFL");
  async function refresh() {
    const response = await fetch("/api/learning");
    if (!response.ok)
      throw new Error(
        "AI learning status unavailable; check the research worker",
      );
    setState(await response.json());
  }
  useEffect(() => {
    let active = true;
    const update = async () => {
      try {
        const r = await fetch("/api/learning");
        if (!r.ok) throw new Error("AI learning status unavailable");
        const s = await r.json();
        if (active) setState(s);
      } catch (e) {
        if (active)
          setError(
            e instanceof Error ? e.message : "Learning status unavailable",
          );
      }
    };
    void update();
    const id = setInterval(update, 15000);
    return () => {
      active = false;
      clearInterval(id);
    };
  }, []);
  async function action(path: string, body: unknown, message: string) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await request(path, body);
      await refresh();
      setNotice(message);
      setReviewed(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Research action rejected");
    } finally {
      setBusy(false);
    }
  }
  const model = state?.models.find((m) => m.version === selected);
  const champion = model ? state?.champions[model.league] : null;
  const decide = (kind: "approve" | "reject" | "rollback") => {
    if (!model || !champion) return;
    void action(
      `/learning/models/${encodeURIComponent(model.version)}/decision`,
      {
        action: kind,
        expected_champion: champion.version,
        expected_generation: champion.generation,
        reason,
      },
      "Server verified and recorded the model decision. Paper authority and emergency halt are unchanged.",
    );
  };
  const recentHistory = (state?.history || [])
    .filter(
      (e) =>
        e.league === chartLeague &&
        [
          "champion_bootstrap",
          "promotion_approved",
          "rollback_approved",
        ].includes(e.action),
    )
    .slice()
    .reverse()
    .map((e) => ({
      time: time(e.at),
      version: e.version,
      value:
        state?.models.find((m) => m.version === e.version)?.metadata
          .pooled_metrics[metric] ?? null,
    }));
  const history = state?.champion_history
    ? state.champion_history
        .filter((e) => e.league === chartLeague)
        .slice()
        .reverse()
        .map((e) => ({
          time: time(e.at),
          version: e.version,
          value: e.scores[metric],
        }))
    : recentHistory;
  const throughput = (state?.daily_history || [])
    .slice()
    .reverse()
    .map((r) => ({
      time: time(r.at),
      completed: r.jobs.completed,
      promotions: r.analytics?.successful_promotions ?? null,
      shadows: r.analytics?.shadow_snapshots ?? null,
      paired_games: r.analytics?.paired_model_games ?? null,
    }));
  const challenges = (state?.models || [])
    .filter((m) => m.origin === "challenger" && m.league === chartLeague)
    .slice()
    .reverse()
    .map((m) => ({
      time: time(m.created_at),
      version: m.version,
      value: m.metadata.pooled_metrics[metric],
    }));
  const forward = (state?.models || [])
    .filter(
      (m) =>
        m.league === chartLeague &&
        m.evidence.forward_evaluation?.candidate_metrics,
    )
    .map((m) => ({
      time: time(m.evidence.forward_evaluation?.last_observation_cutoff),
      version: m.version,
      value: m.evidence.forward_evaluation?.candidate_metrics?.[metric] ?? null,
    }));
  return (
    <section className="card my-6" aria-label="AI Learning">
      <h2 className="text-xl">AI Learning</h2>
      <p className="text-sm text-slate-400 mt-2">
        Bounded autonomous research and shadow predictions. Champions remain
        stable until a verified manual approval. Research cannot clear an
        emergency halt or authorize paper trades.
      </p>
      {error && (
        <p role="alert" className="mt-3 text-red-300">
          {error}
        </p>
      )}
      {notice && (
        <p role="status" className="mt-3 text-emerald-300">
          {notice}
        </p>
      )}
      {state && (
        <>
          <div className="flex flex-wrap items-center gap-3 mt-4">
            <button
              role="switch"
              aria-label="Autonomous research"
              aria-checked={state.enabled}
              disabled={!token || busy || !state.worker_alive}
              onClick={() =>
                void action(
                  "/learning/control",
                  { enabled: !state.enabled },
                  "Research setting saved. An active training job may finish its safe checkpoint.",
                )
              }
            >
              Research {state.enabled ? "ON" : "OFF"}
            </button>
            <span>
              Worker {state.worker_alive ? "healthy" : "unavailable"} ·
              heartbeat {time(state.heartbeat)}
            </span>
            <button
              disabled={!token || busy}
              onClick={() =>
                void action(
                  "/learning/collect",
                  {},
                  "Data checkpoint collected; model and paper authority unchanged.",
                )
              }
            >
              Collect research data
            </button>
            {["NFL", "NBA"].map((l) => (
              <button
                key={l}
                disabled={!token || busy || !state.champions[l]}
                onClick={() =>
                  void action(
                    `/learning/train/${l}`,
                    {},
                    "Bounded challenger request queued or existing identical job returned. No model activated.",
                  )
                }
              >
                Queue {l} challenger
              </button>
            ))}
            <button
              disabled={!token || busy}
              onClick={() =>
                void action(
                  "/learning/evaluate",
                  {},
                  "Paired forward evidence checked; no automatic activation.",
                )
              }
            >
              Review forward evidence
            </button>
          </div>
          <p className="mt-3 text-xs">
            Last collection {time(state.last_collection)} · last training
            attempt {time(state.last_training_attempt)} · next scheduled
            evaluation {time(state.next_evaluation)}.
          </p>
          <p className="mt-2 text-xs">
            Completed jobs {state.job_totals.completed ?? "Unavailable"} ·
            failed jobs {state.job_totals.failed ?? "Unavailable"} · verified
            forward recommendations{" "}
            {state.verified_forward_recommendations ?? "Unavailable"} · approved
            promotions {state.successful_promotions ?? "Unavailable"} · shadow
            snapshots {state.shadow_observations}.
          </p>
          <p className="mt-2 text-xs text-slate-400">
            Pausing research stops new work; current safe checkpoints may
            finish. Paper START/STOP is independent. Missing metrics display
            Unavailable. Improvement and profitability are not guaranteed.
          </p>
          {state.error && (
            <p className="mt-2 text-amber-300">Research error: {state.error}</p>
          )}
          <div className="grid gap-3 md:grid-cols-2 mt-4">
            {["NFL", "NBA"].map((l) => {
              const c = state.champions[l];
              const m = state.models.find((m) => m.version === c?.version);
              return (
                <article
                  key={l}
                  className="rounded border border-slate-700 p-4"
                  aria-label={`${l} learning champion`}
                >
                  <h3>{l} champion</h3>
                  <p className="text-xs break-all mt-2">
                    {c?.version || "Unavailable"}
                  </p>
                  <p className="text-sm mt-2">
                    Accuracy {pct(m?.metadata.pooled_metrics.accuracy)} · Brier{" "}
                    {number(m?.metadata.pooled_metrics.brier)} · log loss{" "}
                    {number(m?.metadata.pooled_metrics.log_loss)} · calibration
                    error{" "}
                    {pct(m?.metadata.pooled_metrics.expected_calibration_error)}
                  </p>
                  <p className="text-xs mt-2">
                    Training labels through{" "}
                    {time(m?.metadata.labels_available_through)}. Historical
                    diagnostic scores; live data completeness is checked
                    separately.
                  </p>
                  {state.checkpoints
                    .filter((p) => p.league === l)
                    .map((p) => (
                      <p className="text-xs mt-2" key={p.league}>
                        {p.games} collected final games · {p.new_games} newly
                        seen since training checkpoint · dataset{" "}
                        {p.dataset_version.slice(0, 12)}
                      </p>
                    ))}
                </article>
              );
            })}
          </div>
          <h3 className="mt-5">Challengers & model review</h3>
          <p className="text-xs mt-2 text-slate-400">
            Recommendation requires at least {state.policy.forward_min_games}{" "}
            unique verified forward games and {state.policy.forward_min_weeks}{" "}
            week clusters. Historical score improvements alone cannot qualify.
            Up to {state.policy.max_shadow_models_per_league} models per league
            collect shadows within the resource budget.
          </p>
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr>
                  {[
                    "Version / algorithm",
                    "Historical games / accuracy",
                    "Brier / log loss / calibration",
                    "Forward sample / status",
                    "Review",
                  ].map((h) => (
                    <th key={h}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {state.models
                  .filter(
                    (m) =>
                      m.origin === "challenger" || m.status === "superseded",
                  )
                  .map((m) => (
                    <tr key={m.version}>
                      <td>
                        {m.league} · {m.metadata.selected_family}
                        <p className="text-xs break-all">{m.version}</p>
                        <p className="text-xs">
                          Dataset{" "}
                          {m.metadata.dataset_version?.slice(0, 12) ||
                            "Unavailable"}
                        </p>
                      </td>
                      <td>
                        {m.metadata.pooled_metrics.games ?? "Unavailable"} /{" "}
                        {pct(m.metadata.pooled_metrics.accuracy)}
                      </td>
                      <td>
                        {number(m.metadata.pooled_metrics.brier)} /{" "}
                        {number(m.metadata.pooled_metrics.log_loss)} /{" "}
                        {pct(
                          m.metadata.pooled_metrics.expected_calibration_error,
                        )}
                      </td>
                      <td>
                        {m.evidence.forward_evaluation?.games ?? 0} verified
                        games · {m.status}
                        <p className="text-xs">
                          {m.evidence.reason || "See archived evidence"}
                        </p>
                      </td>
                      <td>
                        <button
                          onClick={() => {
                            setSelected(m.version);
                            setReviewed(false);
                            setReason("");
                          }}
                        >
                          Review {m.version}
                        </button>
                      </td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
          {!state.models.some((m) => m.origin === "challenger") && (
            <p className="mt-3 text-slate-400">
              No challenger experiments have completed.
            </p>
          )}
          {model && (
            <div
              className="rounded border border-slate-700 p-4 mt-3"
              role="region"
              aria-label="Challenger evidence"
            >
              <h4 className="break-all">{model.version}</h4>
              <p className="text-sm mt-2">
                Status: {model.status}. {model.evidence.reason}
              </p>
              <p className="text-xs mt-2">
                Forward candidate Brier{" "}
                {number(
                  model.evidence.forward_evaluation?.candidate_metrics?.brier,
                )}{" "}
                / champion{" "}
                {number(
                  model.evidence.forward_evaluation?.champion_metrics?.brier,
                )}
                . Paired Brier interval{" "}
                {model.evidence.forward_evaluation?.paired_brier_interval
                  ?.map((v) => v.toFixed(5))
                  .join(" to ") ?? "Unavailable"}
                .
              </p>
              <p className="text-xs mt-2">
                {model.evidence.forward_evaluation?.frozen
                  ? "Review window frozen; evidence is not reused for tuning."
                  : "Forward review window incomplete; automatic recommendation unavailable."}
              </p>
              {Object.entries(model.evidence.checks || {}).map(([k, v]) => (
                <p className="text-xs" key={k}>
                  {k.replaceAll("_", " ")}: {v ? "passed" : "not established"}
                </p>
              ))}
              <label className="block mt-3 text-sm">
                <input
                  type="checkbox"
                  checked={reviewed}
                  onChange={(e) => setReviewed(e.target.checked)}
                />{" "}
                I reviewed the evidence and intend this manual model decision.
              </label>
              <input
                aria-label="Learning decision reason"
                className="block my-3 w-full"
                placeholder="Reason for approval, rejection or rollback"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
              />
              <div className="flex flex-wrap gap-3">
                <button
                  disabled={
                    !token ||
                    busy ||
                    !reviewed ||
                    reason.trim().length < 3 ||
                    model.status !== "recommended" ||
                    !model.evidence.recommended
                  }
                  onClick={() => decide("approve")}
                >
                  Approve champion promotion
                </button>
                <button
                  disabled={
                    !token ||
                    busy ||
                    !reviewed ||
                    reason.trim().length < 3 ||
                    !["shadow", "recommended"].includes(model.status)
                  }
                  onClick={() => decide("reject")}
                >
                  Reject challenger
                </button>
                <button
                  disabled={
                    !token ||
                    busy ||
                    !reviewed ||
                    reason.trim().length < 3 ||
                    model.status !== "superseded"
                  }
                  onClick={() => decide("rollback")}
                >
                  Roll back to this champion
                </button>
              </div>
              <p className="text-xs mt-2 text-slate-400">
                The server rechecks integrity, evidence and champion generation.
                Failure retains the existing champion. A model decision does not
                START paper trading or clear its halt.
              </p>
              <h4 className="mt-4">Exploratory feature research</h4>
              {model.metadata.patterns?.findings.map((p) => (
                <p className="text-xs mt-2" key={p.name}>
                  {p.hypothesis} · {p.games} games · estimated win-rate
                  difference {pct(p.effect)} · interval{" "}
                  {p.interval_95?.map(pct).join(" to ") ?? "Unavailable"} · Holm
                  adjusted p {number(p.holm_adjusted_p)}. Champion improvement:{" "}
                  {p.improves_champion === null
                    ? "not established"
                    : String(p.improves_champion)}
                  .
                </p>
              ))}
              <p className="text-xs mt-2 text-slate-400">
                Exploratory associations are not causal or profitability
                evidence. Missing injury, lineup and weather features are not
                invented.
              </p>
            </div>
          )}
          <div className="flex flex-wrap gap-3 mt-5 items-center">
            <h3>Learning history</h3>
            <select
              aria-label="Learning chart sport"
              value={chartLeague}
              onChange={(e) => setChartLeague(e.target.value)}
            >
              {["NFL", "NBA"].map((l) => (
                <option key={l}>{l}</option>
              ))}
            </select>
            <select
              aria-label="Learning chart metric"
              value={metric}
              onChange={(e) => setMetric(e.target.value as keyof Scores)}
            >
              {[
                "brier",
                "log_loss",
                "accuracy",
                "expected_calibration_error",
                "games",
              ].map((m) => (
                <option key={m}>{m}</option>
              ))}
            </select>
          </div>
          <div className="grid gap-4 lg:grid-cols-3 mt-3">
            {[
              ["Champion historical diagnostics", history],
              ["Challenger historical diagnostics", challenges],
              ["Untouched forward review", forward],
            ].map(([name, data]) => {
              const series = data as {
                time: string;
                version: string | null;
                value: number | null;
              }[];
              return (
                <div key={String(name)}>
                  <h4 className="text-sm">{String(name)}</h4>
                  {series.some((s) => s.value != null) ? (
                    <div className="h-48">
                      <ResponsiveContainer width="100%" height="100%">
                        <LineChart data={series}>
                          <CartesianGrid stroke="#334155" />
                          <XAxis dataKey="time" hide />
                          <YAxis domain={["auto", "auto"]} />
                          <Tooltip />
                          <Line
                            dataKey="value"
                            stroke="#38bdf8"
                            connectNulls={false}
                          />
                        </LineChart>
                      </ResponsiveContainer>
                    </div>
                  ) : (
                    <p className="my-5 text-sm text-slate-400">
                      Unavailable: no verified metric history.
                    </p>
                  )}
                </div>
              );
            })}
          </div>
          <p className="text-xs text-slate-400">
            Historical diagnostics across versions use different test windows;
            their trend alone does not prove improvement. Forward comparisons
            remain separate. Existing simulated paper results appear in the
            paper performance panel.
          </p>
          <div className="grid gap-4 md:grid-cols-2 mt-4">
            {[
              {
                title: "Completed jobs and approved promotions",
                a: "completed",
                b: "promotions",
              },
              {
                title: "Shadow snapshots and resolved model/game pairs",
                a: "shadows",
                b: "paired_games",
              },
            ].map((chart) => (
              <div key={chart.title}>
                <h4 className="text-sm">{chart.title}</h4>
                {throughput.length ? (
                  <div className="h-48">
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={throughput}>
                        <CartesianGrid stroke="#334155" />
                        <XAxis dataKey="time" hide />
                        <YAxis />
                        <Tooltip />
                        <Line
                          dataKey={chart.a}
                          stroke="#38bdf8"
                          connectNulls={false}
                        />
                        <Line
                          dataKey={chart.b}
                          stroke="#34d399"
                          connectNulls={false}
                        />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                ) : (
                  <p className="text-sm my-5 text-slate-400">
                    Unavailable: no daily research checkpoints.
                  </p>
                )}
              </div>
            ))}
          </div>
          <p className="text-xs text-slate-400">
            Daily checkpoints are actual measurements and may lag current
            totals. Model/game pairs can share the same games across
            challengers; they are not independent game samples. Full history
            remains in persistent storage.
          </p>
          <details className="mt-4">
            <summary>Training jobs, failures & decisions</summary>
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr>
                    <th>League / job</th>
                    <th>Status</th>
                    <th>Attempts</th>
                    <th>Failure</th>
                  </tr>
                </thead>
                <tbody>
                  {state.jobs.map((j) => (
                    <tr key={j.id}>
                      <td>
                        {j.league} · {j.id.slice(0, 12)}
                      </td>
                      <td>{j.status}</td>
                      <td>{j.attempts}</td>
                      <td>{j.error || "None recorded"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {state.history.map((e) => (
              <p className="text-xs mt-2" key={e.id}>
                {time(e.at)} · {e.league || "research"} · {e.action} ·{" "}
                {e.version || ""}
              </p>
            ))}
          </details>
          <details className="mt-4 text-xs">
            <summary>Recorded provider availability</summary>
            {state.providers.feeds.map((p, i) => (
              <p className="mt-2" key={i}>
                {p.source}: {p.status}
                {p.error ? ` · ${p.error}` : ""}
              </p>
            ))}
          </details>
        </>
      )}
    </section>
  );
}
