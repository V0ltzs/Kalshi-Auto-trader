# Authorized provider readiness

Use secure existing bindings/private environment files. Never paste keys into Git,
browser code, logs, commands, PRs or evidence. An observed binding is not proof of
league, endpoint, historical or commercial entitlement.

| Source | Capability | Current limitation |
| --- | --- | --- |
| Kalshi public REST | Read-only NFL/NBA contract metadata, books and finalized payouts | Match canonical teams/date/contract rules, actual depth, fee proof and timestamps; no account credentials or order submission |
| Published public NFL/NBA data | Available schedules/results/team summaries | Historical release times remain imputed; current seasons/individual statistics may be incomplete |
| The Odds API | Authorized `h2h`, US-region NFL/NBA comparison | Configured key; actual league calls report exhausted quota. Historical access/plan capacity not established |
| SportsDataIO | Authorized production schedules/stats/injury coverage | Configured key; production entitlement flag false/unconfirmed. Trial/diagnostic rows are not injury observations |

The actual provider checks are in [validation](VALIDATION.md). The dashboard
separates observed response status, last check, quota numbers and application retry
deadline. Missing quota is Unavailable, not zero. Exhausted quota zero is a real
reported value. Response bodies, headers and credential-bearing request URLs never
appear in error messages. Failures preserve last-known-good rows but stale data
cannot qualify trades. HTTP-date/numeric Retry-After and persisted backoff survive
process restarts; these deadlines are not a claim about subscription reset times.

With the current five-minute licensed refresh ceiling, two league queries for
one odds market/region could request up to 576 league snapshots/day before backoff.
That is a polling-count estimate, not a guaranteed billable-credit rate or subscription
allowance. Confirm provider pricing, markets/regions, returned credit headers,
monthly usage, reset policy and historical costs before enabling sustained access.
Current exhaustion prevents a usable licensed consensus. Do not buy access,
alter authentication or bypass limits automatically.

Restore legitimate Odds API credits/league access through the provider and verify
a successful nonsynthetic response plus quota headers. Separately confirm historical
odds entitlement and comparable settlement conventions; binary moneylines and
three-way/draw markets must not be mixed. Sportsbook consensus remains a comparison,
not a win-model input or an execution authority.

For SportsDataIO, obtain confirmation of paid nonscrambled NFL/NBA injury endpoints
and historical point-in-time availability. Only then set the private production
access flag and test authorized endpoints. Generic Teams/Players HTTP 200 responses
do not establish injury coverage, starting-lineup/QB coverage or historical receipt.
Do not infer healthy status from an absent player or empty roster. No historical
injury, weather, lineup or advanced-stat effect is trained without proper coverage.

All supported functions continue with explicit missing-data flags. Independent
probabilities can be recorded provisionally, but execution still needs all existing
data/calibration/fee/liquidity/risk gates. Unsupported events, ambiguous mappings,
stale books, changed fee documents and conflicting settlement rules fail closed.
Missing execution inputs and costs prevent a historical executable-profit claim.
