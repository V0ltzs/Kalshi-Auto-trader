import { useEffect, useRef, useState } from "react";
import {
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

type Bot = {
  enabled: boolean;
  authorized: boolean;
  account_halted: boolean;
  worker_alive: boolean;
  heartbeat: string | null;
  reason: string;
  pending_orders: number;
  scan_interval_seconds: number;
  jobs: {
    workers: {
      name: string;
      phase: string;
      error: string | null;
      heartbeat: string;
    }[];
  };
};
type Performance = {
  starting_balance: string;
  current_balance: string;
  virtual_cash: string;
  allocation: string;
  protected_reserve: string;
  available_capital: string;
  total_profit: string;
  realized_profit: string;
  unrealized_profit: string;
  total_losses: string;
  total_fees: string;
  maximum_drawdown: string;
  win_rate: number | null;
  average_expected_roi: string | null;
  realized_roi: string | null;
  trades: number;
  open_positions: number;
  settled_positions: number;
  automatic_trades: number;
  periods: Record<
    "daily" | "weekly" | "monthly",
    { profit: string | null; coverage: string }
  >;
  chart: { timestamp: string; equity: string; marks_complete: boolean }[];
  history_gap: string;
  model_evaluation: {
    unique_game_predictions: number;
    settlements_waiting_for_verified_scores: number;
    models: {
      model_version: string;
      games: number;
      brier: number;
      high_probability_errors: number;
    }[];
  };
};
type Candidate = {
  market: {
    ticker: string;
    league: string;
    title: string;
    yes_ask: string | null;
    no_ask: string | null;
    yes_asks: { quantity: number }[];
    no_asks: { quantity: number }[];
  };
  side: "yes" | "no";
  conservative_probability: string;
  forecast: {
    calibrated_probability: string | null;
    no_calibrated_probability: string | null;
    provisional: boolean;
    data_quality: number;
    factors: string[];
  };
  ev: {
    expected_roi: string;
    maximum_gain: string;
    maximum_loss: string;
  } | null;
  recommended_quantity: number;
  reasons: string[];
  eligible: boolean;
  sportsbook_consensus: {
    available: boolean;
    groups: {
      bookmaker_count: number;
      home_probability: number;
      away_probability: number;
    }[];
  } | null;
};
type Group = "high" | "positive" | "NFL" | "NBA" | "eligible" | "rejected";
type Opportunities = {
  counts: Record<Group, number>;
  items: Candidate[];
  total: number;
  coverage: {
    observed_this_cycle?: number;
    winner_candidates?: number;
    note?: string;
  };
};
type Attempt = {
  request_id: string;
  status: string;
  reason: string | null;
  created_at: string;
};
type Props = {
  token: string;
  setToken: (v: string) => void;
  request: (path: string, body?: unknown) => Promise<unknown>;
  changed: () => Promise<void>;
};
const money = (v: string | number | null | undefined) =>
  v == null
    ? "Unavailable"
    : new Intl.NumberFormat("en-US", {
        style: "currency",
        currency: "USD",
      }).format(Number(v));
const percent = (v: string | number | null | undefined) =>
  v == null ? "Unavailable" : `${(100 * Number(v)).toFixed(2)}%`;
const groups: [Group, string][] = [
  ["eligible", "Eligible"],
  ["high", "95% conservative"],
  ["positive", "Positive expected value"],
  ["NFL", "NFL"],
  ["NBA", "NBA"],
  ["rejected", "Rejected"],
];

export default function AutonomousPanel({
  token,
  setToken,
  request,
  changed,
}: Props) {
  const [bot, setBot] = useState<Bot | null>(null);
  const [report, setReport] = useState<Performance | null>(null);
  const [opportunities, setOpportunities] = useState<Opportunities | null>(
    null,
  );
  const [attempts, setAttempts] = useState<Attempt[]>([]);
  const [window, setWindow] = useState("24h");
  const [category, setCategory] = useState<Group>("eligible");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [loadError, setLoadError] = useState("");
  const [loadedAt, setLoadedAt] = useState<string | null>(null);
  const epoch = useRef(0);
  async function refresh() {
    const generation = epoch.current;
    try {
      const [b, p, o, a] = await Promise.all([
        request("/bot"),
        request("/performance?window=" + window),
        request("/opportunities?category=" + category),
        request("/paper/attempts"),
      ]);
      if (generation !== epoch.current) return;
      setBot(b as Bot);
      setReport(p as Performance);
      setOpportunities(o as Opportunities);
      setAttempts(a as Attempt[]);
      setLoadedAt(new Date().toLocaleTimeString());
      setLoadError("");
    } catch (e) {
      if (generation === epoch.current) setLoadError(String(e));
    }
  }
  useEffect(() => {
    epoch.current += 1;
    void refresh();
    const timer = setInterval(() => void refresh(), 5000);
    return () => {
      clearInterval(timer);
      epoch.current += 1;
    };
  }, [window, category]);
  async function control(path: string, body: unknown = {}) {
    epoch.current += 1;
    setBusy(true);
    setError("");
    try {
      await request(path, body);
      epoch.current += 1;
      await refresh();
      await changed();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  const disabled = busy || !token || !bot;
  return (
    <>
      <section
        aria-label="Autonomous paper controls"
        className="card mb-6 border-emerald-900"
      >
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-xl">Autonomous paper trader</h2>
            <p className="mt-1 text-sm text-slate-400">
              Backend workers operate while this browser is closed. Startup
              defaults OFF.
            </p>
          </div>
          <div className="flex flex-wrap gap-3">
            <button
              role="switch"
              aria-label="Automatic paper trading"
              aria-checked={bot?.enabled ?? false}
              disabled={
                disabled ||
                (!bot?.enabled && (bot?.account_halted || !bot?.worker_alive))
              }
              className={bot?.enabled ? "bg-emerald-800" : "bg-slate-700"}
              onClick={() => void control("/bot", { enabled: !bot?.enabled })}
            >
              {bot?.enabled ? "ON · STOP paper bot" : "OFF · START paper bot"}
            </button>
            <button
              className="bg-red-900"
              disabled={busy || !token}
              onClick={() => void control("/emergency-stop")}
            >
              Emergency STOP
            </button>
          </div>
        </div>
        <label className="mt-4 block text-sm text-slate-400">
          Control token (kept in memory)
          <input
            aria-label="Control token"
            type="password"
            className="ml-3 mt-2 w-full max-w-md"
            autoComplete="off"
            value={token}
            onChange={(e) => setToken(e.target.value)}
          />
        </label>
        <div className="mt-4 flex flex-wrap items-center gap-3 text-sm">
          <label>
            Scan frequency{" "}
            <select
              aria-label="Automatic scan frequency"
              value={bot?.scan_interval_seconds ?? 60}
              disabled={disabled}
              onChange={(e) =>
                void control("/bot", {
                  enabled: bot?.enabled,
                  scan_interval_seconds: Number(e.target.value),
                })
              }
            >
              {[30, 60, 120, 300, 600].map((n) => (
                <option value={n} key={n}>
                  {n} seconds
                </option>
              ))}
            </select>
          </label>
          <span>
            Worker {bot?.worker_alive ? "connected" : "unavailable"} · Pending{" "}
            {bot?.pending_orders ?? "—"}
          </span>
          <span>
            Heartbeat{" "}
            {bot?.heartbeat
              ? new Date(bot.heartbeat).toLocaleTimeString()
              : "unavailable"}
          </span>
          <button
            disabled={disabled || !bot?.account_halted}
            onClick={() => void control("/paper/resume")}
          >
            Reset paper halt
          </button>
        </div>
        <p className="mt-3 text-sm text-amber-200" data-testid="bot-reason">
          {bot?.account_halted
            ? "Emergency/risk halt active. A fresh scan, complete marks, and explicit reset are required. "
            : ""}
          {bot?.reason}
        </p>
        <p className="mt-2 text-xs text-slate-400">
          STOP cancels pending bot requests and preserves holdings. Emergency
          STOP also blocks manual paper experiments. Resetting a halt does not
          START the bot.
        </p>
        <ul className="mt-3 flex flex-wrap gap-4 text-xs text-slate-400">
          {bot?.jobs.workers.map((w) => (
            <li key={w.name}>
              {w.name}: {w.phase}
              {w.error ? " · " + w.error : ""}
            </li>
          ))}
        </ul>
        {error && (
          <p role="alert" className="mt-3 text-red-300">
            {error}
          </p>
        )}
        {loadError && (
          <p role="alert" className="mt-3 text-red-300">
            Dashboard data unavailable: {loadError}
          </p>
        )}
        <p className="mt-2 text-xs text-slate-500">
          Last dashboard update {loadedAt || "pending"}; an old display is not
          an authorization to trade.
        </p>
      </section>
      <section className="card mb-6" aria-label="Paper performance">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-xl">Simulated performance</h2>
          <label>
            Chart period{" "}
            <select
              aria-label="Performance chart period"
              value={window}
              onChange={(e) => setWindow(e.target.value)}
            >
              {[
                ["24h", "24 hours"],
                ["7d", "7 days"],
                ["30d", "30 days"],
                ["all", "All observations"],
              ].map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </select>
          </label>
        </div>
        <p className="my-3 text-sm text-amber-200">
          Virtual balances and modeled fees. Paper results do not establish
          profitability or real exchange fills.
        </p>
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          {report &&
            (
              [
                ["Starting virtual balance", money(report.starting_balance)],
                ["Current virtual equity", money(report.current_balance)],
                ["Virtual cash", money(report.virtual_cash)],
                ["Authorized allocation", money(report.allocation)],
                ["Protected cash reserve", money(report.protected_reserve)],
                [
                  "Remaining authorized capital",
                  money(report.available_capital),
                ],
                ["Total simulated profit", money(report.total_profit)],
                ["Realized profit", money(report.realized_profit)],
                ["Unrealized profit", money(report.unrealized_profit)],
                ["Settled losses", money(report.total_losses)],
                ["Fees", money(report.total_fees)],
                ["Maximum observed drawdown", percent(report.maximum_drawdown)],
                ["Settled win rate", percent(report.win_rate)],
                [
                  "Automatic expected ROI",
                  percent(report.average_expected_roi),
                ],
                ["Realized ROI after fees", percent(report.realized_roi)],
                [
                  "Trades / automatic / open / settled",
                  `${report.trades} / ${report.automatic_trades} / ${report.open_positions} / ${report.settled_positions}`,
                ],
              ] as [string, string][]
            ).map(([label, value]) => (
              <div className="rounded border border-slate-800 p-3" key={label}>
                <p className="text-xs text-slate-400">{label}</p>
                <p className="mt-2 text-lg">{value}</p>
              </div>
            ))}
          {(["daily", "weekly", "monthly"] as const).map((period) => (
            <div key={period} className="rounded border border-slate-800 p-3">
              <p className="text-xs capitalize text-slate-400">
                {period} simulated profit (UTC)
              </p>
              <p className="mt-2 text-lg" data-testid={period + "-profit"}>
                {money(report?.periods[period].profit)}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                {report?.periods[period].coverage}
              </p>
            </div>
          ))}
        </div>
        {report?.chart.length ? (
          <div className="mt-6" aria-label="Observed paper equity chart">
            <ResponsiveContainer width="100%" height={250}>
              <LineChart
                data={report.chart.map((p) => ({
                  ...p,
                  equity: Number(p.equity),
                }))}
              >
                <XAxis
                  dataKey="timestamp"
                  tickFormatter={(v) =>
                    new Date(String(v)).toLocaleTimeString()
                  }
                  minTickGap={60}
                />
                <YAxis domain={["auto", "auto"]} />
                <Tooltip
                  labelFormatter={(v) => new Date(String(v)).toLocaleString()}
                  formatter={(v) => money(Number(v))}
                />
                <Line
                  dataKey="equity"
                  stroke="#34d399"
                  dot={{ r: 2 }}
                  isAnimationActive={false}
                  connectNulls={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <p className="my-5 text-slate-400">
            No recorded equity observations yet.
          </p>
        )}
        <p className="mt-3 text-xs text-slate-400">
          {report?.history_gap}. Connecting lines are visual guides. Win rate
          counts profitable settled trades; realized ROI uses settled cost
          including fees. No settled sample means Unavailable.
        </p>
        <p className="mt-3 text-sm">
          Verified independent game predictions:{" "}
          {report?.model_evaluation.unique_game_predictions ?? 0} · Awaiting
          verified scores:{" "}
          {report?.model_evaluation.settlements_waiting_for_verified_scores ??
            0}
        </p>
        {report?.model_evaluation.models.map((m) => (
          <p className="mt-1 text-xs text-slate-400" key={m.model_version}>
            {m.model_version}: {m.games} games · Brier {m.brier.toFixed(4)} ·
            90%+ prediction errors {m.high_probability_errors}
          </p>
        ))}
      </section>
      <section
        className="card mb-6"
        aria-label="Automatic opportunity watchlists"
      >
        <h2 className="text-xl">Automatic opportunity watchlists</h2>
        <div className="my-4 flex flex-wrap gap-2">
          {groups.map(([g, label]) => (
            <button
              key={g}
              aria-pressed={category === g}
              onClick={() => setCategory(g)}
            >
              {label} ({opportunities?.counts[g] ?? 0})
            </button>
          ))}
        </div>
        <p className="mb-3 text-xs text-slate-400">
          Both YES and NO are assessed independently. Real winner books this
          cycle: {opportunities?.coverage.observed_this_cycle ?? 0} /{" "}
          {opportunities?.coverage.winner_candidates ?? 0}.{" "}
          {opportunities?.coverage.note}
        </p>
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr>
                {[
                  "Market / side",
                  "YES / NO ask",
                  "AI / conservative",
                  "Net ROI / gain / loss",
                  "Depth / size",
                  "Licensed consensus",
                  "Decision",
                ].map((h) => (
                  <th key={h}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {opportunities?.items.map((o) => (
                <tr key={o.market.ticker + o.side}>
                  <td>
                    {o.market.league} · {o.market.title}
                    <p className="text-xs text-slate-400">
                      {o.side.toUpperCase()} · {o.market.ticker}
                    </p>
                  </td>
                  <td>
                    {o.market.yes_ask || "—"} / {o.market.no_ask || "—"}
                  </td>
                  <td>
                    {percent(
                      o.side === "yes"
                        ? o.forecast.calibrated_probability
                        : o.forecast.no_calibrated_probability,
                    )}{" "}
                    / {percent(o.conservative_probability)}
                    <p className="text-xs text-slate-400">
                      {o.forecast.provisional ? "Provisional" : "Validated"} ·
                      quality {o.forecast.data_quality}
                    </p>
                  </td>
                  <td>
                    {percent(o.ev?.expected_roi)}
                    <p className="text-xs">
                      {money(o.ev?.maximum_gain)} / {money(o.ev?.maximum_loss)}{" "}
                      (one contract)
                    </p>
                  </td>
                  <td>
                    {(o.side === "yes"
                      ? o.market.yes_asks
                      : o.market.no_asks
                    ).reduce((n, l) => n + l.quantity, 0)}{" "}
                    / {o.recommended_quantity}
                  </td>
                  <td>
                    {o.sportsbook_consensus?.available
                      ? o.sportsbook_consensus.groups.map((g, i) => (
                          <p key={i}>
                            {g.bookmaker_count} books · home{" "}
                            {percent(g.home_probability)} / away{" "}
                            {percent(g.away_probability)}
                          </p>
                        ))
                      : "Unavailable"}
                    <p className="text-xs text-slate-500">
                      Comparison only; settlement equivalence unverified
                    </p>
                  </td>
                  <td>
                    <details>
                      <summary>{o.eligible ? "Eligible" : "Rejected"}</summary>
                      <p className="max-w-sm text-xs">
                        {o.reasons.join("; ") || "All automatic gates passed"}
                      </p>
                      <p className="max-w-sm text-xs text-slate-400">
                        {o.forecast.factors.join("; ")}
                      </p>
                    </details>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!opportunities?.items.length && (
          <p className="my-5 text-slate-400">
            No matching opportunities. Zero qualifying paper trades is a valid
            result.
          </p>
        )}
        <p className="mt-3 text-xs text-slate-500">
          Showing up to 100 of {opportunities?.total ?? 0} side-specific
          candidates.
        </p>
      </section>
      <section className="card mb-6">
        <h2 className="text-lg">Paper execution attempts</h2>
        {attempts.length ? (
          <ul className="mt-3 text-sm">
            {attempts.slice(0, 20).map((a) => (
              <li key={a.request_id} className="my-2">
                {a.status} · {a.request_id} ·{" "}
                {a.reason || "Awaiting second executable book"}
              </li>
            ))}
          </ul>
        ) : (
          <p className="mt-3 text-slate-400">No paper execution attempts.</p>
        )}
      </section>
    </>
  );
}
