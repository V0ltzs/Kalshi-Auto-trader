import { useEffect, useState } from "react";
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
} from "recharts";

type Control = {
  enabled: boolean;
  worker_healthy: boolean;
  heartbeat: string;
  events: { timestamp: string; action: string; detail: string }[];
};
type Performance = {
  history_since: string | null;
  drawdown_basis: string;
  chart: { timestamp: string; equity: string | null }[];
} & Record<string, unknown>;
const money = (v: unknown) =>
  v == null
    ? "Unavailable"
    : new Intl.NumberFormat("en-US", {
        style: "currency",
        currency: "USD",
      }).format(Number(v));
const percent = (v: unknown) =>
  v == null ? "Unavailable" : `${(Number(v) * 100).toFixed(2)}%`;

export function TradingPanel({
  token,
  refresh,
}: {
  token: string;
  refresh: () => Promise<void>;
}) {
  const [state, setState] = useState<Control | null>(null);
  const [error, setError] = useState("");
  const [starting, setStarting] = useState(false);
  async function read() {
    try {
      const r = await fetch("/api/trading");
      if (!r.ok) throw new Error("Worker status unavailable");
      setState(await r.json());
    } catch (e) {
      setError(String(e));
    }
  }
  useEffect(() => {
    void read();
    const id = setInterval(() => void read(), 5000);
    return () => clearInterval(id);
  }, []);
  async function command(name: string) {
    if (name === "start") setStarting(true);
    setError("");
    try {
      const r = await fetch(`/api/trading/${name}`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      });
      const body = await r.json();
      if (!r.ok) throw new Error(body.detail || "Control failed");
      await read();
      await refresh();
    } catch (e) {
      setError(String(e));
    } finally {
      setStarting(false);
    }
  }
  return (
    <div className="my-4 rounded-lg border border-emerald-900 bg-slate-950 p-4">
      <h3 className="text-lg">Autonomous paper trader</h3>
      <p role="status" className="my-2 font-semibold">
        Auto-trading: {state ? (state.enabled ? "ON" : "OFF") : "Unavailable"}
      </p>
      <div className="flex flex-wrap gap-2">
        <button
          disabled={
            !token || starting || state?.enabled || !state?.worker_healthy
          }
          onClick={() => void command("start")}
        >
          START AUTO-TRADING
        </button>
        <button
          className="bg-amber-900"
          disabled={!token}
          onClick={() => void command("stop")}
        >
          STOP AUTO-TRADING
        </button>
      </div>
      <p className="mt-3 text-sm text-slate-400">
        Worker heartbeat:{" "}
        {state?.worker_healthy ? "Healthy" : "Unavailable / stale"} ·{" "}
        {state?.heartbeat || "never"}
      </p>
      <p className="mt-2 text-xs text-slate-400">
        Runs on the backend while the browser is closed. Every restart requires
        START again. STOP blocks prepared automatic orders and retains
        positions. Emergency recovery requires a separate explicit action.
      </p>
      {error && (
        <p role="alert" className="mt-2 text-red-300">
          {error}
        </p>
      )}
      <details className="mt-3">
        <summary>Recent worker activity and errors</summary>
        <ul className="mt-2 max-h-48 overflow-y-auto text-xs">
          {state?.events.map((e, i) => (
            <li className="mb-2" key={i}>
              {e.timestamp} · {e.action} · {e.detail}
            </li>
          ))}
        </ul>
      </details>
    </div>
  );
}

export function PerformancePanel() {
  const [period, setPeriod] = useState("24h");
  const [data, setData] = useState<Performance | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    async function read() {
      try {
        const r = await fetch(`/api/performance?period=${period}`);
        if (!r.ok) throw new Error("Performance unavailable");
        const body = await r.json();
        if (active) {
          setData(body);
          setError("");
        }
      } catch (e) {
        if (active) setError(String(e));
      }
    }
    void read();
    const id = setInterval(() => void read(), 5000);
    return () => {
      active = false;
      clearInterval(id);
    };
  }, [period]);
  const metrics = [
    ["Starting portfolio", "starting_portfolio", "money"],
    ["Current virtual balance", "virtual_balance", "money"],
    ["Available trading capital", "available_capital", "money"],
    ["Daily profit/loss", "daily_pnl", "money"],
    ["Weekly profit/loss", "weekly_pnl", "money"],
    ["Monthly profit/loss", "monthly_pnl", "money"],
    ["All-time profit/loss", "all_time_pnl", "money"],
    ["Win rate", "win_rate", "percent"],
    ["Number of trades", "number_of_trades", "count"],
    ["Total fees", "total_fees", "money"],
    ["Average expected ROI", "average_expected_roi", "percent"],
    ["Realized ROI", "realized_roi", "percent"],
    ["Maximum observed drawdown", "maximum_drawdown", "percent"],
    ["Open positions", "open_positions", "count"],
    ["Settled positions", "settled_positions", "count"],
  ];
  return (
    <section className="card my-6" aria-label="Paper performance">
      <h2 className="text-xl">Paper performance</h2>
      <p className="my-2 text-sm text-slate-400">
        Simulated paper results · Live results unavailable · Backtests are
        reported separately. Returns use liquidation equity and include fees.
        Missing period history is Unavailable.
      </p>
      {error && <p role="alert">{error}</p>}
      <div className="my-4 grid grid-cols-2 gap-3 md:grid-cols-5">
        {metrics.map(([label, key, format]) => (
          <div key={key} className="rounded border border-slate-800 p-3">
            <p className="text-xs text-slate-400">{label}</p>
            <p className="mt-2 text-lg">
              {format === "money"
                ? money(data?.[key])
                : format === "percent"
                  ? percent(data?.[key])
                  : String(data?.[key] ?? "Unavailable")}
            </p>
          </div>
        ))}
      </div>
      <div
        className="my-3 flex gap-2"
        role="group"
        aria-label="Equity chart period"
      >
        {[
          ["24h", "24 hours"],
          ["7d", "7 days"],
          ["30d", "30 days"],
          ["all", "All time"],
        ].map(([value, label]) => (
          <button
            key={value}
            aria-pressed={period === value}
            onClick={() => setPeriod(value)}
          >
            {label}
          </button>
        ))}
      </div>
      {data && data.chart.length > 1 ? (
        <div className="h-64">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart
              data={data.chart.map((p) => ({
                ...p,
                equity: p.equity === null ? null : Number(p.equity),
              }))}
            >
              <XAxis
                dataKey="timestamp"
                tickFormatter={(v) => new Date(v).toLocaleDateString()}
              />
              <YAxis domain={["auto", "auto"]} />
              <Tooltip formatter={(v) => money(v)} />
              <Line
                type="linear"
                dataKey="equity"
                stroke="#34d399"
                dot={false}
                connectNulls={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      ) : (
        <p className="py-8 text-center text-slate-400">
          Equity chart unavailable until multiple observations exist.
        </p>
      )}
      <p className="text-xs text-slate-500">
        History since {data?.history_since || "Unavailable"}.{" "}
        {data?.drawdown_basis}
      </p>
    </section>
  );
}
