import React, { useEffect, useMemo, useState } from "react";
import RunDetails from "./RunDetails";
import { ActivityTable } from "./Reports";

const label = (s) =>
  ({ hiit: "HIIT", tennis_v2: "Tennis", strength_training: "Strength" })[s] ||
  s.replaceAll("_", " ").replace(/\b\w/g, (c) => c.toUpperCase());
const number = (v, digits = 1) =>
  v == null
    ? "—"
    : v.toLocaleString(undefined, { maximumFractionDigits: digits });
const time = (v) =>
  v == null ? "—" : `${Math.floor(v / 3600)}h ${Math.floor((v % 3600) / 60)}m`;
const iso = (d) => d.toISOString().slice(0, 10);
const day = (s) => new Date(`${s}T12:00:00Z`);
function presets(kind) {
  const now = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Europe/Sofia",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
  const end = day(now),
    start = day(now);
  if (kind === "month") start.setUTCDate(1);
  else {
    start.setUTCDate(start.getUTCDate() - ((start.getUTCDay() + 6) % 7));
    if (kind === "four") {
      end.setTime(start.getTime() - 86400000);
      start.setUTCDate(start.getUTCDate() - 28);
    }
  }
  return { start: iso(start), end: iso(end), sport: "" };
}
const colors = [
  "#356b55",
  "#b87b48",
  "#7276a5",
  "#589ca3",
  "#b46980",
  "#8f9572",
];
function color(s) {
  const known = {
    running: 0,
    strength_training: 1,
    hiit: 2,
    walking: 3,
    dance: 4,
    tennis_v2: 5,
  };
  if (s in known) return colors[known[s]];
  return colors[
    [...s].reduce((n, c) => n + c.charCodeAt(0), 0) % colors.length
  ];
}
const dateLabel = (s) =>
  day(s).toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
function comparison(value, previous, format, valid = true) {
  if (!valid || value == null || previous == null)
    return "Comparison unavailable";
  const delta = value - previous;
  return delta === 0
    ? "Same as previous period"
    : `${format(Math.abs(delta))} ${delta > 0 ? "more" : "less"} than previous period`;
}

export default function TrainingOverview({ refresh, onImport, demo }) {
  const [selectedRun, setSelectedRun] = useState(null);
  const [filters, setFilters] = useState(() => presets("four"));
  const [preset, setPreset] = useState("four");
  const [data, setData] = useState(null),
    [error, setError] = useState("");
  const [metric, setMetric] = useState("time_s");
  const [search, setSearch] = useState(""),
    [sort, setSort] = useState("newest"),
    [page, setPage] = useState(0);
  const [syncing, setSyncing] = useState(false);
  const [syncMessage, setSyncMessage] = useState("");
  const [reload, setReload] = useState(0);
  async function syncRequest(force, signal) {
    const response = await fetch("/api/reports/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      signal,
      body: JSON.stringify({ start: filters.start, end: filters.end, force }),
    });
    const result = await response.json();
    if (!response.ok) throw Error(result.error || "Garmin sync failed");
    return result;
  }
  const syncDescription = (r) =>
    r.cached
      ? "Garmin data is up to date."
      : `Synced from Garmin: ${r.added} added, ${r.updated} updated, ${r.existing} already saved.${r.overlaps ? ` ${r.overlaps} possible overlaps skipped.` : ""}`;
  async function manualSync() {
    setSyncing(true);
    setError("");
    setSyncMessage("");
    try {
      const result = await syncRequest(true);
      setSyncMessage(syncDescription(result));
      setReload((r) => r + 1);
    } catch (e) {
      setError(e.message);
    } finally {
      setSyncing(false);
    }
  }
  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    setData(null);
    setError("");
    setPage(0);
    setSyncing(false);
    if (!filters.start || !filters.end || filters.start > filters.end) {
      setError("Choose a valid start and end date.");
      return () => {
        active = false;
        controller.abort();
      };
    }
    async function read() {
      const r = await fetch(
        `/api/reports/overview?${new URLSearchParams(filters)}`,
        { signal: controller.signal },
      );
      const result = await r.json();
      if (!r.ok) throw Error(result.error || "Could not load training");
      return result;
    }
    async function load() {
      try {
        const result = await read();
        if (!active) return;
        setData(result);
        if (result.sync?.needs_sync && !demo) {
          setSyncing(true);
          setSyncMessage("");
          const synced = await syncRequest(false, controller.signal);
          const refreshed = await read();
          if (active) {
            setData(refreshed);
            setSyncMessage(syncDescription(synced));
          }
        }
      } catch (e) {
        if (active && e.name !== "AbortError") setError(e.message);
      } finally {
        if (active) setSyncing(false);
      }
    }
    load();
    return () => {
      active = false;
      controller.abort();
    };
  }, [filters, refresh, reload, demo]);
  const rows = useMemo(() => {
    const list = (data?.activities || []).filter((a) =>
      `${a.name} ${label(a.sport)} ${a.activity_date}`
        .toLowerCase()
        .includes(search.toLowerCase()),
    );
    return list.sort((a, b) => {
      if (sort === "newest" || sort === "oldest")
        return (
          (sort === "newest" ? -1 : 1) *
          a.activity_date.localeCompare(b.activity_date)
        );
      if (a[sort] == null) return 1;
      if (b[sort] == null) return -1;
      return b[sort] - a[sort];
    });
  }, [data, search, sort]);
  const summary = data?.summary,
    previous = data?.previous;
  const hasBaseline = previous?.sessions > 0;
  const completeTime =
    summary &&
    summary.time_known === summary.sessions &&
    previous.time_known === previous.sessions;
  const runningView =
    !filters.sport ||
    filters.sport === "running" ||
    filters.sport.includes("running") ||
    ["ultra_run", "virtual_run"].includes(filters.sport);
  const metricValue = (s) => s?.[metric] ?? 0;
  const metricFormat = (v) =>
    metric === "time_s"
      ? time(v)
      : `${number(v)}${metric === "running_km" ? " km" : " sessions"}`;
  const max = Math.max(1, ...(data?.weeks || []).map(metricValue));
  if (selectedRun)
    return (
      <RunDetails activity={selectedRun} onBack={() => setSelectedRun(null)} />
    );
  return (
    <section className="training-overview">
      <div className="overview-heading">
        <div>
          <span className="eyebrow">REPORTS / TRAINING</span>
          <h2>Training overview</h2>
          <p>Your recorded training, week by week.</p>
        </div>
        <div className="actions">
          <button
            className="primary"
            disabled={syncing || !data?.sync?.configured}
            onClick={manualSync}
          >
            {syncing ? "Syncing…" : "Sync from Garmin"}
          </button>
          <button onClick={onImport}>Import files</button>
        </div>
      </div>
      <div className="panel">
        <fieldset
          disabled={syncing}
          className="report-filters overview-controls"
        >
          <label className="field">
            <span>Period</span>
            <select
              aria-label="Period"
              value={preset}
              onChange={(e) => {
                setPreset(e.target.value);
                if (e.target.value !== "custom")
                  setFilters((f) => ({
                    ...presets(e.target.value),
                    sport: f.sport,
                  }));
              }}
            >
              <option value="four">Last 4 complete weeks</option>
              <option value="week">This week</option>
              <option value="month">This month</option>
              <option value="custom">Custom dates</option>
            </select>
          </label>
          {["start", "end"].map((k) => (
            <label className="field" key={k}>
              <span>{k === "start" ? "From" : "To"}</span>
              <input
                type="date"
                value={filters[k]}
                onChange={(e) => {
                  setPreset("custom");
                  setFilters((f) => ({ ...f, [k]: e.target.value }));
                }}
              />
            </label>
          ))}
          <label className="field">
            <span>Sport</span>
            <select
              aria-label="Sport"
              value={filters.sport}
              onChange={(e) =>
                setFilters((f) => ({ ...f, sport: e.target.value }))
              }
            >
              <option value="">All activities</option>
              <option value="running">All running</option>
              {[...new Set([...(data?.sports || []), filters.sport])]
                .filter((s) => s && s !== "running")
                .map((s) => (
                  <option key={s} value={s}>
                    {label(s)}
                  </option>
                ))}
            </select>
          </label>
        </fieldset>
        <p className="hint">
          {demo
            ? "Demo mode · Garmin sync is disabled."
            : data?.sync?.configured
              ? "Activities sync from Garmin automatically for this period and the comparison period. Refreshes within 15 minutes use saved data."
              : "Connect Garmin by setting GARMIN_PERSONAL_API_KEY in your local .env."}
        </p>
        {data?.sync?.last_sync && (
          <p className="hint">
            Last synced:{" "}
            {new Date(data.sync.last_sync.synced_at).toLocaleString()} ·
            Coverage: {data.sync.last_sync.start} – {data.sync.last_sync.end}
          </p>
        )}
        {syncing && (
          <p role="status">
            Fetching activities from Garmin… Your report will update when the
            sync finishes.
          </p>
        )}
        {syncMessage && !syncing && (
          <p role="status" className="notice success">
            {syncMessage}
          </p>
        )}
        {error && (
          <p className="notice error" role="alert">
            {error}
          </p>
        )}
        {!data && !error && <p role="status">Loading training overview…</p>}
        {data && (
          <>
            <p className="overview-period">
              {dateLabel(data.start)} – {dateLabel(data.end)} · {data.days} days{" "}
              <span>
                Compared with {data.previous_start} – {data.previous_end}
              </span>
            </p>
            <div className="overview-cards">
              {[
                [
                  "Sessions",
                  number(summary.sessions, 0),
                  comparison(
                    summary.sessions,
                    previous.sessions,
                    (v) => number(v, 0) + " sessions",
                    hasBaseline,
                  ),
                ],
                [
                  "Training time",
                  time(summary.time_s),
                  comparison(
                    summary.time_s,
                    previous.time_s,
                    time,
                    hasBaseline && completeTime,
                  ),
                ],
                [
                  runningView ? "Running distance" : "Average session time",
                  runningView
                    ? `${number(summary.running_km)} km`
                    : time(
                        summary.time_known
                          ? summary.time_s / summary.time_known
                          : null,
                      ),
                  runningView
                    ? comparison(
                        summary.running_km,
                        previous.running_km,
                        (v) => number(v) + " km",
                        hasBaseline &&
                          summary.distance_known === summary.runs &&
                          previous.distance_known === previous.runs,
                      )
                    : `Based on ${summary.time_known} timed sessions`,
                ],
                [
                  "Active days",
                  `${summary.active_days} / ${data.days}`,
                  comparison(
                    summary.active_days,
                    previous.active_days,
                    (v) => number(v, 0) + " days",
                    hasBaseline,
                  ),
                ],
              ].map(([name, value, change]) => (
                <div className="overview-card" key={name}>
                  <span>{name}</span>
                  <strong>{value}</strong>
                  <small>{change}</small>
                </div>
              ))}
            </div>
            <p className="hint">
              Training time uses timer duration: available for{" "}
              {summary.time_known}/{summary.sessions} sessions. Running
              distance: {summary.distance_known}/{summary.runs} runs. Saved
              history may be incomplete.
            </p>
          </>
        )}
      </div>
      {data &&
        (summary.sessions ? (
          <>
            <div className="overview-grid">
              <section className="panel">
                <div className="section-head">
                  <div>
                    <h3>Training across the weeks</h3>
                    <p>
                      Monday–Sunday ·{" "}
                      {metric === "time_s"
                        ? "Recorded timer duration"
                        : metric === "running_km"
                          ? "Running activities only"
                          : "Recorded activities"}
                    </p>
                  </div>
                </div>
                <div
                  className="overview-switch"
                  role="group"
                  aria-label="Weekly chart metric"
                >
                  {[
                    ["time_s", "Time"],
                    ["sessions", "Sessions"],
                    ["running_km", "Running distance"],
                  ].map(([key, name]) => (
                    <button
                      key={key}
                      aria-pressed={metric === key}
                      onClick={() => setMetric(key)}
                    >
                      {name}
                    </button>
                  ))}
                </div>
                <div className="weekly-bars">
                  {data.weeks.map((w) => (
                    <div className="weekly-row" key={w.start}>
                      <span>
                        {dateLabel(w.start)}
                        {w.partial && <small>Partial week</small>}
                      </span>
                      <div
                        className="weekly-track"
                        role="img"
                        aria-label={`Week of ${w.start}: ${metricFormat(w[metric])}${w.partial ? ", partial week" : ""}`}
                      >
                        {Object.entries(w.sports).map(([s, v]) => (
                          <span
                            key={s}
                            title={`${label(s)}: ${metricFormat(v[metric])}`}
                            style={{
                              width: `${(metricValue(v) / max) * 100}%`,
                              background: color(s),
                            }}
                          />
                        ))}
                      </div>
                      <strong>{metricFormat(w[metric])}</strong>
                    </div>
                  ))}
                </div>
                <div className="overview-legend">
                  {data.mix.map((s) => (
                    <span key={s.sport}>
                      <i style={{ background: color(s.sport) }} />
                      {label(s.sport)}
                    </span>
                  ))}
                </div>
                <details>
                  <summary>Weekly values</summary>
                  <div className="report-table-scroll">
                    <table className="report-table">
                      <thead>
                        <tr>
                          <th>Week starting</th>
                          <th>Sessions</th>
                          <th>Timer time</th>
                          <th>Running km</th>
                        </tr>
                      </thead>
                      <tbody>
                        {data.weeks.map((w) => (
                          <tr key={w.start}>
                            <td>
                              {w.start}
                              {w.partial ? " (partial)" : ""}
                            </td>
                            <td>{w.sessions}</td>
                            <td>{time(w.time_s)}</td>
                            <td>{number(w.running_km)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </details>
              </section>
              <section className="panel">
                <h3>Your training mix</h3>
                <p className="hint">Share of recorded timer duration</p>
                <div className="report-table-scroll">
                  <table className="report-table">
                    <thead>
                      <tr>
                        <th>Sport</th>
                        <th>Sessions</th>
                        <th>Time</th>
                        <th>Share</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.mix.map((s) => (
                        <tr key={s.sport}>
                          <td>{label(s.sport)}</td>
                          <td>{s.sessions}</td>
                          <td>{time(s.time_s)}</td>
                          <td>
                            {summary.time_s > 0 && s.time_s != null
                              ? `${number((100 * s.time_s) / summary.time_s, 0)}%`
                              : "—"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p className="hint">
                  Missing timer durations are excluded from time and share.
                </p>
              </section>
            </div>
            <section className="panel overview-recap">
              <h3>Your period at a glance</h3>
              <ul>
                {data.recap.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            </section>
            <section className="panel">
              <h3>Recorded activities</h3>
              <div className="report-filters">
                <label className="field">
                  <span>Search activities</span>
                  <input
                    type="search"
                    placeholder="Name, sport or date"
                    value={search}
                    onChange={(e) => {
                      setSearch(e.target.value);
                      setPage(0);
                    }}
                  />
                </label>
                <label className="field">
                  <span>Sort by</span>
                  <select
                    aria-label="Sort by"
                    value={sort}
                    onChange={(e) => {
                      setSort(e.target.value);
                      setPage(0);
                    }}
                  >
                    <option value="newest">Newest first</option>
                    <option value="oldest">Oldest first</option>
                    <option value="distance_m">Longest distance</option>
                    <option value="timer_s">Longest training time</option>
                    <option value="avg_hr">Highest average heart rate</option>
                  </select>
                </label>
              </div>
              <p className="hint">
                {rows.length} matching activities. Search filters this list;
                overview totals keep the selected period and sport.
              </p>
              {rows.length ? (
                <ActivityTable
                  rows={rows.slice(page * 20, (page + 1) * 20)}
                  onOpenRun={setSelectedRun}
                  timer
                />
              ) : (
                <p>No matching activities.</p>
              )}
              {rows.length > 20 && (
                <div className="actions">
                  <button
                    disabled={page === 0}
                    onClick={() => setPage((p) => p - 1)}
                  >
                    Previous
                  </button>
                  <span>
                    Page {page + 1} of {Math.ceil(rows.length / 20)}
                  </span>
                  <button
                    disabled={(page + 1) * 20 >= rows.length}
                    onClick={() => setPage((p) => p + 1)}
                  >
                    Next
                  </button>
                </div>
              )}
              <p className="hint">
                Training time uses the recorded timer. Pace uses elapsed time
                including pauses. Missing values show —. Dates follow recorded
                local time when available, otherwise UTC.
              </p>
            </section>
          </>
        ) : (
          <section className="panel report-empty">
            <h3>
              {syncing
                ? "Connecting your training history"
                : "No recorded training in this selection"}
            </h3>
            <p>
              Try another period or sport, or select Sync from Garmin to refresh
              your activities.
            </p>
            <button onClick={onImport}>Import files</button>
          </section>
        ))}
    </section>
  );
}
