import { useEffect, useState } from "react";
import {
  ResponsiveContainer,
  ComposedChart,
  Line,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
} from "recharts";

type Score = {
  accuracy: number;
  brier: number;
  log_loss: number;
  games: number;
};
type Bin = {
  low: number;
  high: number;
  games: number;
  mean_probability: number | null;
  observed_win_rate: number | null;
  exact_binomial_95: { lower: number; upper: number };
  sparse: boolean;
};
type Model = {
  model_version: string;
  selected_family?: string;
  validated: boolean;
  active_features?: string[];
  pooled_metrics?: Score;
  probability_ranges?: { bins: Bin[] };
  promotion?: {
    candidate_promoted: boolean;
    candidate_metrics: Score;
    legacy_metrics: Score;
    paired_week_bootstrap_brier_difference_95: number[] | null;
  };
  walk_forward: {
    test_seasons: number[];
    candidates?: Record<string, Score>;
  }[];
  known_limits?: string[];
};
type Report = {
  window_days: number;
  elapsed_days: number;
  window_elapsed: boolean;
  decisions: number;
  books: number;
  conservative_95_decisions: number;
  net_roi_2_percent_decisions: number;
  all_gates_decisions: number;
  rejected_decisions: number;
  average_conservative_net_roi: string | null;
  average_one_contract_fee: string | null;
  last_prediction: string | null;
  historical_roi: string | null;
  historical_net_profit: string | null;
  rejection_categories: { category: string; decisions: number }[];
  models: { models: Record<string, Model> };
  providers: { feeds: { source: string; status: string; error?: string }[] };
  forward_model_evaluation: {
    models: { model_version: string; predictions: number; brier: number }[];
    score_conflicts_excluded: number;
  };
  current_worker_failures: number;
  recorded_worker_failures_in_window: number;
};
type Item = {
  key: string;
  ticker: string;
  side: string;
  league: string;
  market: { title: string };
  observed_at: string;
  snapshot_age_seconds: number;
  model_version: string;
  model_probability: string | null;
  conservative_probability: string;
  price: string | null;
  ev: { expected_roi: string; fees: string } | null;
  liquidity: number;
  reasons: string[];
  forecast: { validated: boolean; provisional: boolean };
  eligible_at_observation: boolean;
};
const percent = (v: string | number | null | undefined) =>
  v == null ? "Unavailable" : `${(100 * Number(v)).toFixed(1)}%`;
const metric = (v: number | null | undefined) =>
  v == null ? "Unavailable" : v.toFixed(4);
const dollars = (v: string | null | undefined) =>
  v == null ? "Unavailable" : `$${Number(v).toFixed(4)}`;

export default function ResearchPanel() {
  const [report, setReport] = useState<Report | null>(null);
  const [items, setItems] = useState<Item[]>([]);
  const [total, setTotal] = useState(0);
  const [days, setDays] = useState("7"),
    [minimum, setMinimum] = useState("0.85");
  const [league, setLeague] = useState("ALL"),
    [sort, setSort] = useState("probability");
  const [search, setSearch] = useState(""),
    [rejection, setRejection] = useState("ALL");
  const [error, setError] = useState("");
  useEffect(() => {
    let current = true;
    const controller = new AbortController();
    async function update() {
      try {
        const query = new URLSearchParams({
          minimum_probability: minimum,
          league,
          sort,
          search,
          rejection,
        });
        const responses = await Promise.all([
          fetch(`/api/research/observation?days=${days}`, {
            signal: controller.signal,
          }),
          fetch(`/api/research/watchlist?${query}`, {
            signal: controller.signal,
          }),
        ]);
        if (responses.some((r) => !r.ok))
          throw new Error(
            "Research reporting unavailable; check backend health",
          );
        const [r, w] = await Promise.all(responses.map((r) => r.json()));
        if (current) {
          setReport(r);
          setItems(w.items);
          setTotal(w.total);
          setError("");
        }
      } catch (err) {
        if (current)
          setError(err instanceof Error ? err.message : "Research unavailable");
      }
    }
    void update();
    const interval = setInterval(update, 15000);
    return () => {
      current = false;
      controller.abort();
      clearInterval(interval);
    };
  }, [days, minimum, league, sort, search, rejection]);
  return (
    <section aria-label="Model research" className="card my-6">
      <h2 className="text-xl">Model quality & forward observation</h2>
      <p className="mt-2 text-sm text-slate-400">
        Independent sports forecasts. Historical classification scores do not
        establish trading profitability. Automatic PAPER trades still require
        95% conservative probability, 2% net ROI and every risk check.
      </p>
      {error && (
        <p role="alert" className="mt-3 text-red-300">
          {error}
        </p>
      )}
      {report && (
        <>
          <div className="grid gap-4 lg:grid-cols-2 mt-4">
            {["NFL", "NBA"].map((league) => {
              const m = report.models.models[league];
              const bins = m?.probability_ranges?.bins || [];
              return (
                <article
                  className="rounded border border-slate-700 p-4"
                  key={league}
                  aria-label={`${league} model research`}
                >
                  <h3>
                    {league} · {m?.selected_family || "Model unavailable"}
                  </h3>
                  {m ? (
                    <>
                      <p
                        className="break-all mt-2 text-xs"
                        data-testid={`${league}-research-version`}
                      >
                        {m.model_version}
                      </p>
                      <p className="mt-2 text-sm">
                        Validation:{" "}
                        {m.validated
                          ? "general calibration passed; confidence gates separate"
                          : "provisional"}
                      </p>
                      <p
                        className="text-sm"
                        data-testid={`${league}-research-scores`}
                      >
                        Held-out games{" "}
                        {m.pooled_metrics?.games ?? "Unavailable"} · accuracy{" "}
                        {percent(m.pooled_metrics?.accuracy)} · Brier{" "}
                        {metric(m.pooled_metrics?.brier)} · log loss{" "}
                        {metric(m.pooled_metrics?.log_loss)}
                      </p>
                      {m.promotion && (
                        <div className="mt-3 text-sm">
                          <p>
                            {m.promotion.candidate_promoted
                              ? "Nested candidate promoted for forward observation"
                              : "Established ensemble retained; candidate improvement not established"}
                          </p>
                          <p>
                            Shadow Brier{" "}
                            {metric(m.promotion.candidate_metrics.brier)} /
                            established{" "}
                            {metric(m.promotion.legacy_metrics.brier)}. Paired
                            week difference 95% interval{" "}
                            {m.promotion.paired_week_bootstrap_brier_difference_95
                              ?.map((v) => v.toFixed(4))
                              .join(" to ") ?? "Unavailable"}
                            .
                          </p>
                          <p className="text-xs text-slate-400">
                            Comparison seasons were used for promotion
                            decisions. Future untouched observations are still
                            required.
                          </p>
                        </div>
                      )}
                      {bins.length > 0 && (
                        <>
                          <div
                            className="h-56 mt-3"
                            aria-label={`${league} held-out calibration chart`}
                          >
                            <ResponsiveContainer width="100%" height="100%">
                              <ComposedChart
                                data={bins.map((b) => ({
                                  range: `${b.low * 100}–${b.high * 100}%`,
                                  games: b.games,
                                  predicted: b.mean_probability,
                                  observed: b.observed_win_rate,
                                }))}
                              >
                                <CartesianGrid stroke="#334155" />
                                <XAxis
                                  dataKey="range"
                                  tick={{ fontSize: 10 }}
                                />
                                <YAxis yAxisId="probability" domain={[0, 1]} />
                                <YAxis yAxisId="count" orientation="right" />
                                <Tooltip />
                                <Bar
                                  dataKey="games"
                                  yAxisId="count"
                                  fill="#334155"
                                />
                                <Line
                                  dataKey="predicted"
                                  yAxisId="probability"
                                  stroke="#38bdf8"
                                  connectNulls={false}
                                />
                                <Line
                                  dataKey="observed"
                                  yAxisId="probability"
                                  stroke="#34d399"
                                  connectNulls={false}
                                />
                              </ComposedChart>
                            </ResponsiveContainer>
                          </div>
                          <div className="overflow-x-auto">
                            <table>
                              <thead>
                                <tr>
                                  <th>Predicted range</th>
                                  <th>Games</th>
                                  <th>Win rate</th>
                                  <th>Exact 95% interval</th>
                                </tr>
                              </thead>
                              <tbody>
                                {bins.map((b) => (
                                  <tr key={b.low}>
                                    <td>
                                      {percent(b.low)}–{percent(b.high)}
                                    </td>
                                    <td>
                                      {b.games}
                                      {b.sparse ? " · sparse" : ""}
                                    </td>
                                    <td>{percent(b.observed_win_rate)}</td>
                                    <td>
                                      {b.games
                                        ? `${percent(b.exact_binomial_95.lower)}–${percent(b.exact_binomial_95.upper)}`
                                        : "Unavailable"}
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                          <p className="text-xs text-slate-400">
                            One favorite per game. Exact intervals assume
                            independence; recurring teams and model selection
                            limit their interpretation. Sparse high-confidence
                            samples remain unqualified.
                          </p>
                        </>
                      )}
                      <details className="mt-3 text-xs">
                        <summary>
                          Features, model comparisons & limitations
                        </summary>
                        <p>
                          Active inputs:{" "}
                          {m.active_features?.join(", ") ||
                            "See versioned model metadata"}
                          .
                        </p>
                        {m.walk_forward.map((fold, i) => (
                          <div key={i} className="mt-2">
                            <p>Test season {fold.test_seasons.join(", ")}</p>
                            {Object.entries(fold.candidates || {}).map(
                              ([name, score]) => (
                                <p key={name}>
                                  {name}: Brier {metric(score.brier)}, log loss{" "}
                                  {metric(score.log_loss)}, accuracy{" "}
                                  {percent(score.accuracy)}
                                </p>
                              ),
                            )}
                          </div>
                        ))}
                        {m.known_limits?.map((s) => (
                          <p key={s} className="mt-1">
                            {s}
                          </p>
                        ))}
                      </details>
                    </>
                  ) : (
                    <p>
                      No trusted restored model is available. Forecasts fail
                      closed.
                    </p>
                  )}
                </article>
              );
            })}
          </div>
          <div className="flex flex-wrap gap-3 items-center mt-5">
            <h3>Observation window</h3>
            <select
              aria-label="Research observation window"
              value={days}
              onChange={(e) => setDays(e.target.value)}
            >
              {[7, 14, 30].map((d) => (
                <option value={d} key={d}>
                  {d} days
                </option>
              ))}
            </select>
          </div>
          <p className="text-sm mt-2">
            {report.elapsed_days.toFixed(2)} elapsed days ·{" "}
            {report.window_elapsed
              ? "Window elapsed; check recorded coverage"
              : "Insufficient elapsed history"}
            . Elapsed time alone does not prove continuous observation.
          </p>
          <p className="text-sm mt-2">
            {report.decisions} side/snapshot decisions · {report.books} books ·{" "}
            {report.rejected_decisions} rejected ·{" "}
            {report.conservative_95_decisions} conservative 95% ·{" "}
            {report.net_roi_2_percent_decisions} net ROI ≥2% ·{" "}
            {report.all_gates_decisions} passed all gates at observation.
          </p>
          <p className="text-sm mt-2">
            Average conservative net ROI{" "}
            {percent(report.average_conservative_net_roi)} · estimated
            one-contract fee {dollars(report.average_one_contract_fee)}.
          </p>
          <p data-testid="research-historical-roi" className="text-sm mt-2">
            Historical executable ROI: {percent(report.historical_roi)} ·
            historical net profit: {dollars(report.historical_net_profit)}.
          </p>
          <p className="text-xs mt-2">
            Last prediction:{" "}
            {report.last_prediction
              ? new Date(report.last_prediction).toLocaleString()
              : "Unavailable"}
            . Verified forward model samples:{" "}
            {report.forward_model_evaluation.models.reduce(
              (a, m) => a + m.predictions,
              0,
            )}
            . Score conflicts excluded:{" "}
            {report.forward_model_evaluation.score_conflicts_excluded}.
          </p>
          <p className="text-xs mt-2">
            Worker failures recorded in this window:{" "}
            {report.recorded_worker_failures_in_window}; currently failing
            workers: {report.current_worker_failures}.
          </p>
          <div className="text-xs mt-2">
            Primary rejection counts:{" "}
            {report.rejection_categories
              .map((r) => `${r.category}: ${r.decisions}`)
              .join(" · ") || "No observations"}
          </div>
          <details className="mt-3 text-xs">
            <summary>Provider readiness</summary>
            {report.providers.feeds.map((p, i) => (
              <p className="mt-1" key={i}>
                {p.source}: {p.status}
                {p.error ? ` · ${p.error}` : ""}
              </p>
            ))}
            <p className="mt-2">
              Missing licensed odds and unconfirmed production injury
              entitlement remain unavailable. Missing inputs are never invented.
            </p>
          </details>
        </>
      )}
      <h3 className="mt-6">Observation-only watchlist</h3>
      <p className="text-xs mt-2">
        Filters use central model probabilities and never authorize orders.
        Recorded prices and eligibility can be stale; every paper execution
        requires fresh checks.
      </p>
      <div className="flex flex-wrap gap-3 mt-3">
        <select
          aria-label="Research probability filter"
          value={minimum}
          onChange={(e) => setMinimum(e.target.value)}
        >
          {[0.85, 0.9, 0.95].map((p) => (
            <option key={p} value={p}>
              {percent(p)} predicted
            </option>
          ))}
        </select>
        <select
          aria-label="Research sport filter"
          value={league}
          onChange={(e) => setLeague(e.target.value)}
        >
          {["ALL", "NFL", "NBA"].map((l) => (
            <option key={l}>{l}</option>
          ))}
        </select>
        <select
          aria-label="Research sort"
          value={sort}
          onChange={(e) => setSort(e.target.value)}
        >
          {["probability", "conservative", "roi", "liquidity", "recent"].map(
            (s) => (
              <option key={s}>{s}</option>
            ),
          )}
        </select>
        <input
          aria-label="Research ticker search"
          placeholder="Search ticker"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <select
          aria-label="Research rejection filter"
          value={rejection}
          onChange={(e) => setRejection(e.target.value)}
        >
          {[
            "ALL",
            "probability",
            "model_validation",
            "data_quality",
            "stale_data",
            "net_roi",
            "liquidity",
            "fees",
            "risk_halt",
            "contract",
            "exposure",
            "qualified",
            "other",
          ].map((r) => (
            <option key={r}>{r}</option>
          ))}
        </select>
      </div>
      <p className="text-xs mt-3">
        {total} recorded markets/sides match; showing up to 100 latest
        snapshots.
      </p>
      <div className="overflow-x-auto">
        <table className="w-full">
          <thead>
            <tr>
              {[
                "Sport / event / side",
                "Predicted / conservative",
                "Recorded price / ROI / fee",
                "Depth",
                "Validation / rejection",
              ].map((s) => (
                <th key={s}>{s}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {items.map((r) => (
              <tr key={r.key}>
                <td>
                  {r.league} · {r.market.title} · {r.side.toUpperCase()}
                  <p className="text-xs">{r.ticker}</p>
                  <p className="text-xs">
                    {Math.round(r.snapshot_age_seconds)}s old
                  </p>
                </td>
                <td>
                  {percent(r.model_probability)} /{" "}
                  {percent(r.conservative_probability)}
                </td>
                <td>
                  {dollars(r.price)} / {percent(r.ev?.expected_roi)} /{" "}
                  {dollars(r.ev?.fees)}
                </td>
                <td>{r.liquidity} displayed contracts</td>
                <td>
                  {r.forecast.validated && !r.forecast.provisional
                    ? "Model checks passed"
                    : "Provisional / unavailable"}
                  <p className="text-xs">
                    {r.reasons.join("; ") ||
                      "Qualified at observation; fresh execution checks required"}
                  </p>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!items.length && (
        <p className="mt-3 text-slate-400">
          No recorded observations match these filters.
        </p>
      )}
    </section>
  );
}
