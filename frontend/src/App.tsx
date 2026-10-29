import { useEffect, useState } from "react";
import AutonomousPanel from "./AutonomousPanel";
import ResearchPanel from "./ResearchPanel";
import LearningPanel from "./LearningPanel";
import OperationsPanel from "./OperationsPanel";
import {
  PieChart,
  Pie,
  Cell,
  ResponsiveContainer,
  Tooltip,
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
} from "recharts";

type Portfolio = {
  cash: string;
  equity: string;
  allocation: string;
  reserve: string;
  exposure: string;
  remaining: string;
  realized_pnl: string;
  daily_pnl: string;
  unrealized_pnl: string;
  daily_drawdown: string;
  daily_drawdown_fraction: string;
  marks_complete: boolean;
  correlation_complete: boolean;
  halted: boolean;
  allocation_fraction: string;
  risk_policy: Record<string, string>;
};
type Market = {
  ticker: string;
  event_ticker: string;
  league: string;
  title: string;
  rules: string;
  yes_bid: string | null;
  yes_ask: string | null;
  no_ask: string | null;
  volume: string;
  yes_asks: { price: string; quantity: number }[];
  close_time: string;
};
type Opportunity = {
  market: Market;
  forecast: {
    raw_probability: string;
    calibrated_probability: string | null;
    basis: string;
    data_quality: number;
    provisional: boolean;
    uncertainty: string;
    model_version: string;
    factors: string[];
  };
  conservative_probability: string;
  ev: { expected_roi: string; fees: string; maximum_loss: string } | null;
  reasons: string[];
  recommended_quantity: number;
  eligible: boolean;
  sports: {
    game: { home_team: string; away_team: string; starts_at: string };
    team_statistics: ({
      team: string;
      season: number;
      metrics: Record<string, number>;
      observed_at: string;
    } | null)[];
    injuries: { player_name: string; team: string; status: string }[];
    sportsbook_comparisons: {
      quote: { bookmaker: string };
      no_vig_probabilities: number[];
      settlement_equivalence_verified: boolean;
    }[];
    sportsbook_consensus?: {
      available: boolean;
      reason: string | null;
      groups: {
        outcome_set: string;
        bookmaker_count: number;
        home_probability: number;
        away_probability: number;
        draw_probability: number | null;
        sufficient_books: boolean;
      }[];
    };
  } | null;
};
type Trade = {
  request_id: string;
  ticker: string;
  side: string;
  quantity: number;
  cost: string;
  fees: string;
  status: string;
  payout: string;
  realized_pnl?: string | null;
  realized_roi?: string | null;
  selection?: {
    kind: string;
    rationale: string[];
    slippage: string;
    expected_roi: string;
  } | null;
};
type Scanner = {
  running: boolean;
  count: number;
  error: string | null;
  last_success: string | null;
  auto_trading_reason: string;
};
type Evaluation = {
  games: number;
  brier: number;
  log_loss: number;
  expected_calibration_error: number;
  test_seasons: number[];
  reliability: {
    mean_probability: number;
    observed_win_rate: number;
    rows: number;
  }[];
  high_confidence: { qualified_predictions: number };
  high_probability?: {
    calibrated: {
      maximum_probability: number | null;
      bins: {
        low: number;
        high: number;
        games: number;
        observed_win_rate: number | null;
        exact_binomial_95: { lower: number; upper: number };
        sparse: boolean;
      }[];
    };
  };
};
type ModelReport = {
  model_version: string;
  validated: boolean;
  walk_forward: Evaluation[];
  features: string[];
};
type Research = {
  data: {
    counts: { league: string; kind: string; rows: number }[];
    feeds: { source: string; status: string; error?: string }[];
  };
  forecasting: {
    models: Record<string, ModelReport>;
    price_inputs_used: boolean;
  };
  credentials: {
    sportsdataio: boolean;
    odds_api: boolean;
    production_access: boolean;
  };
};
const money = (v: string | number) =>
  new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(
    Number(v),
  );
const pct = (v: string) => `${(Number(v) * 100).toFixed(2)}%`;

export default function App() {
  const [token, setToken] = useState("");
  const [risk, setRisk] = useState<Record<string, string> | null>(null);
  const [authorizeIncrease, setAuthorizeIncrease] = useState(false);
  const [research, setResearch] = useState<Research | null>(null);
  const [portfolio, setPortfolio] = useState<Portfolio | null>(null);
  const [markets, setMarkets] = useState<Opportunity[]>([]);
  const [page, setPage] = useState(0);
  const [total, setTotal] = useState(0);
  const [trades, setTrades] = useState<Trade[]>([]);
  const [scanner, setScanner] = useState<Scanner | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [search, setSearch] = useState("");
  const [group, setGroup] = useState("ALL");
  const [sort, setSort] = useState("roi");
  const [detail, setDetail] = useState<Opportunity | null>(null);
  const [side, setSide] = useState("yes");
  const [quantity, setQuantity] = useState(1);
  const [limit, setLimit] = useState("0.50");
  const [ack, setAck] = useState(false);
  const [busy, setBusy] = useState(false);
  async function request(path: string, body?: unknown) {
    const r = await fetch("/api" + path, {
      method: body === undefined ? "GET" : "POST",
      headers: {
        "Content-Type": "application/json",
        ...(token ? { Authorization: "Bearer " + token } : {}),
      },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    });
    const json = await r.json();
    if (!r.ok) throw new Error(json.detail || `HTTP ${r.status}`);
    return json;
  }
  async function refresh() {
    try {
      const [p, m, t, s, r] = await Promise.all([
        request("/portfolio"),
        request(
          "/markets?" +
            new URLSearchParams({
              search,
              category: group,
              sort,
              offset: String(page * 100),
              limit: "100",
            }),
        ),
        request("/trades"),
        request("/scanner"),
        request("/research"),
      ]);
      setPortfolio(p);
      setMarkets(m.items);
      setTotal(m.total);
      setTrades(t);
      setScanner(s);
      setResearch(r);
    } catch (e) {
      setError(String(e));
    }
  }
  useEffect(() => {
    if (portfolio && !risk)
      setRisk(
        Object.fromEntries(
          Object.entries({
            ...portfolio.risk_policy,
            allocation_fraction: portfolio.allocation_fraction,
          }).map(([k, v]) => [k, String(Number(v) * 100)]),
        ),
      );
  }, [portfolio, risk]);
  useEffect(() => {
    void refresh();
    const id = setInterval(() => void refresh(), 5000);
    return () => clearInterval(id);
  }, [search, group, sort, page]);
  async function action(path: string, body: unknown = {}) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await request(path, body);
      setNotice(
        result.quantity
          ? `Paper fill: ${result.quantity} contracts, cost ${money(result.cost)}`
          : "Control completed",
      );
      await refresh();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  async function inspect(ticker: string) {
    setBusy(true);
    setError("");
    try {
      const d = await request("/markets/" + encodeURIComponent(ticker));
      setDetail(d);
      setLimit(d.market.yes_ask || "0.50");
      setAck(false);
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  const visible = markets
    .filter((o) =>
      `${o.market.title} ${o.market.league} ${o.market.ticker}`
        .toLowerCase()
        .includes(search.toLowerCase()),
    )
    .filter(
      (o) =>
        group === "ALL" ||
        (group === "HIGH CONFIDENCE" &&
          Number(o.conservative_probability) >= 0.95) ||
        (group === "BEST VALUE" && Number(o.ev?.expected_roi || 0) > 0) ||
        (group === "AUTO-TRADE ELIGIBLE" && o.eligible) ||
        (group === "NEARLY QUALIFIED" && o.reasons.length <= 2) ||
        (group === "REJECTED" && !o.eligible),
    )
    .sort((a, b) =>
      sort === "probability"
        ? Number(b.conservative_probability) -
          Number(a.conservative_probability)
        : sort === "liquidity"
          ? Number(b.market.volume) - Number(a.market.volume)
          : Number(b.ev?.expected_roi || -999) -
            Number(a.ev?.expected_roi || -999),
    );
  return (
    <main className="mx-auto max-w-screen-2xl p-4 md:p-8">
      <header className="mb-6 flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="text-xs tracking-widest text-emerald-400">
            SPORTS MARKET RESEARCH
          </p>
          <h1 className="text-3xl font-semibold">Kalshi Quant AI</h1>
        </div>
        <span className="rounded-full bg-amber-950 px-4 py-2 text-amber-300">
          PAPER ONLY · Live disabled
        </span>
      </header>
      <div className="card mb-6 border-amber-900 text-amber-200">
        Independent sports forecasts · Models learn from historical game
        results, not Kalshi prices. Missing data or calibration evidence blocks
        automatic paper orders. The 95% probability and 2% net ROI requirements
        remain mandatory. Paper balances are virtual.
      </div>
      {error && (
        <p role="alert" className="mb-4 rounded bg-red-950 p-4 text-red-200">
          {error}
        </p>
      )}
      {notice && (
        <p role="status" className="mb-4 rounded bg-emerald-950 p-4">
          {notice}
        </p>
      )}
      <AutonomousPanel
        token={token}
        setToken={setToken}
        request={request}
        changed={refresh}
      />
      <ResearchPanel />
      <LearningPanel token={token} request={request} />
      <OperationsPanel token={token} request={request} />
      {portfolio && (
        <section
          aria-label="Portfolio"
          className="grid grid-cols-2 gap-3 md:grid-cols-4"
        >
          {[
            ["Executable liquidation equity", portfolio.equity],
            ["Available virtual cash", portfolio.cash],
            ["Fixed bot allocation", portfolio.allocation],
            ["Protected reserve", portfolio.reserve],
            ["Open exposure", portfolio.exposure],
            ["Remaining permitted capital", portfolio.remaining],
            ["Daily total P/L", portfolio.daily_pnl],
            ["Total realized P/L", portfolio.realized_pnl],
            ["Unrealized P/L", portfolio.unrealized_pnl],
            ["Daily drawdown", portfolio.daily_drawdown],
          ].map(([label, value]) => (
            <div className="card" key={label}>
              <p className="text-sm text-slate-400">{label}</p>
              <p className="mt-2 text-2xl font-semibold">{money(value)}</p>
            </div>
          ))}
        </section>
      )}
      <section className="my-6 grid gap-4 md:grid-cols-[1fr_260px]">
        <div className="card">
          <h2 className="mb-3 text-lg">Trading controls</h2>
          <div className="mt-4 flex flex-wrap gap-2">
            <button
              disabled={busy || !token}
              onClick={() => action("/scanner/start")}
            >
              Start scanner
            </button>
            <button
              disabled={busy || !token}
              onClick={() => action("/scanner/stop")}
            >
              Stop scanner
            </button>
            <button
              disabled={busy || !token}
              onClick={() => action("/scanner/refresh")}
            >
              Scan now
            </button>
            <button
              disabled={busy || !token}
              onClick={() => action("/paper/resume")}
            >
              Resume paper trading
            </button>
            <button
              disabled={busy || !token}
              onClick={() => action("/paper/reconcile")}
            >
              Reconcile settlements
            </button>
          </div>
          <p className="mt-3 text-sm text-slate-400">
            Scanner {scanner?.running ? "running" : "stopped"} ·{" "}
            {scanner?.count || 0} markets · Paper trading{" "}
            {portfolio?.halted ? "halted" : "enabled"} · Last scan{" "}
            {scanner?.last_success || "never"}
          </p>
          {scanner?.error && (
            <p role="alert" className="mt-2 text-red-300">
              {scanner.error}
            </p>
          )}
          <p className="mt-2 text-xs text-slate-400">
            Limits: 1% per trade · 3% per event · 5% daily loss · 70% allocation
            ceiling. Drawdown includes unrealized losses. Cross-event contracts
            sharing a game or team/week also share the exposure limit. Live
            trading remains unavailable.
          </p>
        </div>
        <div className="card">
          <h2>Capital protection</h2>
          {portfolio && (
            <ResponsiveContainer width="100%" height={180}>
              <PieChart>
                <Pie
                  data={[
                    {
                      name: "Protected reserve",
                      value: Number(portfolio.reserve),
                    },
                    {
                      name: "Open exposure",
                      value: Number(portfolio.exposure),
                    },
                    {
                      name: "Remaining allocation",
                      value: Number(portfolio.remaining),
                    },
                  ]}
                  dataKey="value"
                  innerRadius={45}
                  outerRadius={70}
                >
                  {["#10b981", "#f59e0b", "#6366f1"].map((c) => (
                    <Cell fill={c} key={c} />
                  ))}
                </Pie>
                <Tooltip formatter={(v) => money(Number(v))} />
              </PieChart>
            </ResponsiveContainer>
          )}
        </div>
      </section>
      <section className="card mb-6">
        <h2 className="mb-3 text-xl">Sports data & model validation</h2>
        <p className="mb-3 text-sm text-slate-400">
          Published NFL/NBA results and team statistics are available without
          account keys. Licensed injury and sportsbook feeds require your
          provider credentials; trial/scrambled data is rejected.
        </p>
        <div className="mb-4 flex flex-wrap gap-2">
          <button
            disabled={!token || busy}
            onClick={() => action("/research/refresh")}
          >
            Refresh sports data
          </button>
          {["NFL", "NBA"].map((league) => (
            <button
              key={league}
              disabled={!token || busy}
              onClick={() => action("/research/train/" + league)}
            >
              Train {league} model
            </button>
          ))}
          <button
            disabled={!token || busy}
            onClick={() => action("/paper/mark")}
          >
            Mark positions
          </button>
        </div>
        <p className="mb-3 text-sm">
          SportsDataIO:{" "}
          {research?.credentials.sportsdataio
            ? research.credentials.production_access
              ? "production access configured"
              : "production entitlement unconfirmed"
            : "key missing"}{" "}
          · The Odds API:{" "}
          {research?.credentials.odds_api ? "key configured" : "key missing"}
        </p>
        <div className="mb-3 flex flex-wrap gap-3 text-sm text-slate-400">
          {research?.data.counts.map((c) => (
            <span key={c.league + c.kind}>
              {c.league} {c.kind}: {c.rows.toLocaleString()}
            </span>
          ))}
        </div>
        <div className="grid gap-4 md:grid-cols-2">
          {Object.entries(research?.forecasting.models || {}).map(
            ([league, model]) => {
              const report = model.walk_forward[model.walk_forward.length - 1];
              return (
                <div
                  key={league}
                  className="rounded-lg border border-slate-700 p-4"
                >
                  <h3 className="text-lg">{league} independent model</h3>
                  <p className="text-xs text-slate-400">
                    {model.model_version} · Holdout skill/calibration{" "}
                    {model.validated ? "passed" : "failed"}
                  </p>
                  <p className="my-2 text-sm">
                    {report.games} test games · Brier {report.brier.toFixed(4)}{" "}
                    · Log loss {report.log_loss.toFixed(4)} · Calibration error{" "}
                    {(100 * report.expected_calibration_error).toFixed(2)}%
                  </p>
                  <p className="mb-2 text-xs text-amber-200">
                    {report.high_confidence.qualified_predictions} retrospective
                    predictions cleared the conservative 95% probability gate.
                    Historical scores do not establish current data completeness
                    or profit.
                  </p>
                  <ResponsiveContainer width="100%" height={170}>
                    <LineChart data={report.reliability}>
                      <CartesianGrid stroke="#334155" />
                      <XAxis
                        dataKey="mean_probability"
                        type="number"
                        domain={[0, 1]}
                      />
                      <YAxis domain={[0, 1]} />
                      <Tooltip />
                      <Line
                        dataKey="observed_win_rate"
                        name="Observed win rate"
                        stroke="#10b981"
                      />
                      <Line
                        dataKey="mean_probability"
                        name="Ideal calibration"
                        stroke="#64748b"
                        dot={false}
                      />
                    </LineChart>
                  </ResponsiveContainer>
                  {report.high_probability && (
                    <div className="mt-3 text-xs">
                      <p className="font-semibold">
                        90–100% held-out predictions
                      </p>
                      <p className="my-1 text-slate-400">
                        One team per game. Exact 95% intervals assume
                        independent games; repeated teams and sparse samples
                        limit confidence.
                      </p>
                      <table className="w-full text-left">
                        <thead>
                          <tr>
                            <th>Predicted</th>
                            <th>Games</th>
                            <th>Win rate</th>
                            <th>95% interval</th>
                          </tr>
                        </thead>
                        <tbody>
                          {report.high_probability.calibrated.bins.map(
                            (bin) => (
                              <tr key={bin.low}>
                                <td>
                                  {Math.round(bin.low * 100)}–
                                  {Math.round(bin.high * 100)}%
                                </td>
                                <td>{bin.games}</td>
                                <td>
                                  {bin.observed_win_rate === null
                                    ? "Unavailable"
                                    : (100 * bin.observed_win_rate).toFixed(1) +
                                      "%"}
                                </td>
                                <td>
                                  {(100 * bin.exact_binomial_95.lower).toFixed(
                                    1,
                                  )}
                                  –
                                  {(100 * bin.exact_binomial_95.upper).toFixed(
                                    1,
                                  )}
                                  %{bin.sparse ? " · sparse" : ""}
                                </td>
                              </tr>
                            ),
                          )}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              );
            },
          )}
        </div>
        {!Object.keys(research?.forecasting.models || {}).length && (
          <p className="text-amber-200">
            No trained league models available. Refresh actual data, then train;
            unsupported markets remain unmodeled.
          </p>
        )}
      </section>
      <section className="card mb-6">
        <h2 className="mb-3 text-lg">Conservative risk configuration</h2>
        <p className="mb-3 text-sm text-slate-400">
          Limits can be tightened below the specification ceilings. Increasing
          allocation requires explicit authorization and never changes the
          original cash baseline.
        </p>
        {risk && (
          <div className="grid gap-3 md:grid-cols-3">
            {Object.entries({
              trade_fraction: "Per-trade risk % (max 1)",
              event_fraction: "Per-event exposure % (max 3)",
              drawdown_fraction: "Daily drawdown % (max 5)",
              probability_threshold: "Conservative probability % (min 95)",
              minimum_roi: "Minimum net ROI % (min 2)",
              allocation_fraction: "Capital allocation % (max 70)",
            }).map(([key, label]) => (
              <label key={key} className="text-sm">
                {label}
                <input
                  className="mt-1 block w-full"
                  aria-label={label}
                  type="number"
                  step="0.1"
                  value={risk[key]}
                  onChange={(e) => setRisk({ ...risk, [key]: e.target.value })}
                />
              </label>
            ))}
          </div>
        )}
        <label className="my-3 block text-sm">
          <input
            type="checkbox"
            checked={authorizeIncrease}
            onChange={(e) => setAuthorizeIncrease(e.target.checked)}
          />{" "}
          I explicitly authorize an increase within the original 70% ceiling.
        </label>
        <button
          disabled={!token || !risk || busy}
          onClick={() =>
            risk &&
            action("/risk", {
              ...Object.fromEntries(
                Object.entries(risk).map(([k, v]) => [
                  k,
                  (Number(v) / 100).toFixed(6),
                ]),
              ),
              authorize_allocation_increase: authorizeIncrease,
            })
          }
        >
          Save risk limits
        </button>
      </section>
      <section className="card">
        <h2 className="mb-4 text-xl">Market scanner</h2>
        <div className="mb-4 flex flex-wrap gap-3">
          <input
            aria-label="Search markets"
            placeholder="Search league, market, ticker"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(0);
            }}
          />
          <select
            aria-label="Opportunity category"
            value={group}
            onChange={(e) => {
              setGroup(e.target.value);
              setPage(0);
            }}
          >
            {[
              "ALL",
              "HIGH CONFIDENCE",
              "BEST VALUE",
              "AUTO-TRADE ELIGIBLE",
              "NEARLY QUALIFIED",
              "REJECTED",
            ].map((g) => (
              <option key={g}>{g}</option>
            ))}
          </select>
          <select
            aria-label="Sort markets"
            value={sort}
            onChange={(e) => {
              setSort(e.target.value);
              setPage(0);
            }}
          >
            <option value="roi">Net ROI</option>
            <option value="probability">Conservative probability</option>
            <option value="liquidity">Volume</option>
          </select>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr>
                {[
                  "League / Event",
                  "Market",
                  "YES / NO ask",
                  "Calibrated / Conservative",
                  "Net ROI*",
                  "Volume",
                  "Suggested",
                  "Decision",
                ].map((h) => (
                  <th key={h}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {visible.map((o) => (
                <tr key={o.market.ticker}>
                  <td>
                    {o.market.league}
                    <br />
                    <span className="text-xs text-slate-500">
                      {o.market.event_ticker}
                    </span>
                  </td>
                  <td>
                    <button
                      className="bg-transparent p-0 text-left text-emerald-400"
                      disabled={busy}
                      onClick={() => inspect(o.market.ticker)}
                    >
                      {o.market.title}
                    </button>
                  </td>
                  <td>
                    {o.market.yes_ask || "—"} / {o.market.no_ask || "—"}
                  </td>
                  <td>
                    {o.forecast.basis === "unavailable"
                      ? "Unavailable"
                      : `${pct(o.forecast.calibrated_probability || o.forecast.raw_probability)} / ${pct(o.conservative_probability)}`}
                    <span className="block text-xs text-slate-500">
                      {o.forecast.provisional ? "Provisional" : "Validated"} ·
                      quality {o.forecast.data_quality}/100
                    </span>
                  </td>
                  <td>{o.ev ? pct(o.ev.expected_roi) : "—"}</td>
                  <td>{o.market.volume}</td>
                  <td>{o.recommended_quantity}</td>
                  <td title={o.reasons.join("; ")}>
                    {o.eligible ? "Eligible" : "Rejected"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="mt-4 flex items-center gap-3">
          <button disabled={page === 0} onClick={() => setPage(page - 1)}>
            Previous page
          </button>
          <span>
            {total} matching markets · Page {page + 1}
          </span>
          <button
            disabled={(page + 1) * 100 >= total}
            onClick={() => setPage(page + 1)}
          >
            Next page
          </button>
        </div>
        {!visible.length && (
          <p className="py-8 text-center text-slate-400">
            No market data to display. Start a scan; API errors appear above. No
            sample markets are generated.
          </p>
        )}
        <p className="mt-3 text-xs text-slate-500">
          *ROI uses independent probabilities when available; unavailable
          forecasts have no actionable edge. Displayed fees are estimates until
          a current market inspection verifies the schedule. Volume is
          historical volume, not executable liquidity.
        </p>
      </section>
      {detail && (
        <section className="card mt-6">
          <div className="flex justify-between">
            <h2 className="text-xl">{detail.market.title}</h2>
            <button onClick={() => setDetail(null)}>Close details</button>
          </div>
          <p className="mt-3 whitespace-pre-wrap text-sm">
            {detail.market.rules}
          </p>
          <p className="mt-3 text-sm">
            Close: {detail.market.close_time} · Model:{" "}
            {detail.forecast.model_version} · Uncertainty haircut:{" "}
            {pct(detail.forecast.uncertainty)}
          </p>
          <ul className="my-3 list-inside list-disc text-sm text-amber-200">
            {[...detail.forecast.factors, ...detail.reasons].map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
          <p>
            YES ask depth:{" "}
            {detail.market.yes_asks
              .map((l) => `${l.quantity} @ ${l.price}`)
              .join(", ") || "none"}
          </p>
          {detail.sports && (
            <div className="my-4 grid gap-3 md:grid-cols-2">
              <div className="rounded border border-slate-700 p-3">
                <h3>Team statistics (source dates shown)</h3>
                {detail.sports.team_statistics.map((stat, i) =>
                  stat ? (
                    <div key={stat.team} className="mt-2 text-xs">
                      <strong>
                        {stat.team} · season {stat.season}
                      </strong>
                      <p>{stat.observed_at}</p>
                      {Object.entries(stat.metrics)
                        .slice(-8)
                        .map(([key, value]) => (
                          <p key={key}>
                            {key}: {value.toFixed(2)}
                          </p>
                        ))}
                    </div>
                  ) : (
                    <p key={i}>Team statistics unavailable</p>
                  ),
                )}
              </div>
              <div className="rounded border border-slate-700 p-3">
                <h3>Injuries & sportsbook comparisons</h3>
                {detail.sports.injuries.length ? (
                  detail.sports.injuries.map((injury, i) => (
                    <p className="text-xs" key={i}>
                      {injury.team} · {injury.player_name} · {injury.status}
                    </p>
                  ))
                ) : (
                  <p className="text-xs">
                    No injury records to display; coverage warnings appear
                    above.
                  </p>
                )}
                {detail.sports.sportsbook_comparisons.map((comparison, i) => (
                  <p className="mt-2 text-xs" key={i}>
                    {comparison.quote.bookmaker}:{" "}
                    {comparison.no_vig_probabilities
                      .map((p) => (100 * p).toFixed(1) + "%")
                      .join(" / ")}{" "}
                    · settlement equivalence unverified
                  </p>
                ))}
                <p className="mt-2 text-xs">
                  Licensed sportsbook consensus:{" "}
                  {detail.sports.sportsbook_consensus?.available
                    ? "available for comparison"
                    : detail.sports.sportsbook_consensus?.reason ||
                      "unavailable"}
                </p>
                {detail.sports.sportsbook_consensus?.groups.map((group) => (
                  <p className="mt-1 text-xs" key={group.outcome_set}>
                    {group.bookmaker_count} books · {group.outcome_set} ·{" "}
                    {(100 * group.home_probability).toFixed(1)}% /{" "}
                    {(100 * group.away_probability).toFixed(1)}%
                    {group.draw_probability === null
                      ? ""
                      : " / " +
                        (100 * group.draw_probability).toFixed(1) +
                        "%"}{" "}
                    · settlement equivalence unverified
                  </p>
                ))}
              </div>
            </div>
          )}
          <h3 className="mt-5">Manual paper experiment</h3>
          <div className="mt-3 flex flex-wrap gap-3">
            <select
              aria-label="Contract side"
              value={side}
              onChange={(e) => {
                setSide(e.target.value);
                setLimit(
                  (e.target.value === "yes"
                    ? detail.market.yes_ask
                    : detail.market.no_ask) || "0.50",
                );
              }}
            >
              <option value="yes">YES</option>
              <option value="no">NO</option>
            </select>
            <input
              aria-label="Quantity"
              type="number"
              min="1"
              value={quantity}
              onChange={(e) => setQuantity(Number(e.target.value))}
            />
            <input
              aria-label="Limit price"
              type="number"
              step="0.01"
              min="0.01"
              max="0.99"
              value={limit}
              onChange={(e) => setLimit(e.target.value)}
            />
          </div>
          <label className="my-3 block text-sm">
            <input
              type="checkbox"
              checked={ack}
              onChange={(e) => setAck(e.target.checked)}
            />{" "}
            I acknowledge this is a provisional paper experiment, not a
            qualified AI trade.
          </label>
          <button
            disabled={!token || !ack || busy || portfolio?.halted}
            onClick={() =>
              action("/paper/orders", {
                request_id: crypto.randomUUID(),
                ticker: detail.market.ticker,
                side,
                quantity,
                limit_price: limit,
                acknowledge_provisional: ack,
              })
            }
          >
            Submit paper order
          </button>
          <p className="mt-2 text-xs text-slate-400">
            Uses freshly fetched executable depth. Fees, slippage, and all
            capital limits apply; partial fills are possible.
          </p>
        </section>
      )}
      <section className="card mt-6">
        <h2 className="mb-3 text-xl">Open positions & trade history</h2>
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr>
                {[
                  "Market",
                  "Side",
                  "Quantity",
                  "Cost incl. fees",
                  "Fees",
                  "Status",
                  "Payout",
                  "Realized P/L / ROI",
                  "Selection / slippage",
                ].map((h) => (
                  <th key={h}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {trades.map((t) => (
                <tr key={t.request_id}>
                  <td>{t.ticker}</td>
                  <td>{t.side.toUpperCase()}</td>
                  <td>{t.quantity}</td>
                  <td>{money(t.cost)}</td>
                  <td>{money(t.fees)}</td>
                  <td>{t.status}</td>
                  <td>{money(t.payout)}</td>
                  <td>
                    {t.realized_pnl == null
                      ? "Unavailable"
                      : money(t.realized_pnl)}{" "}
                    /{" "}
                    {t.realized_roi == null
                      ? "Unavailable"
                      : pct(t.realized_roi)}
                  </td>
                  <td>
                    {t.selection ? (
                      <details>
                        <summary>
                          {t.selection.kind === "automatic"
                            ? "Qualified paper bot"
                            : "Manual paper experiment"}{" "}
                          · slippage {t.selection.slippage}
                        </summary>
                        <p className="max-w-sm text-xs">
                          {t.selection.rationale.join("; ")}
                        </p>
                        <p className="text-xs">
                          Recorded conservative expected ROI{" "}
                          {pct(t.selection.expected_roi)}
                        </p>
                      </details>
                    ) : (
                      "Legacy paper experiment; selection context unavailable"
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!trades.length && (
          <p className="py-5 text-slate-400">No paper trades yet.</p>
        )}
      </section>
    </main>
  );
}
