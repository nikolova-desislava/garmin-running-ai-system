import React, { useEffect, useMemo, useRef, useState } from "react";
import { focusedRange, rangeExcursions } from "./chartRanges";
const amount = (v, digits = 1) =>
  v == null
    ? "—"
    : Number(v).toLocaleString(undefined, { maximumFractionDigits: digits });
const clock = (v) => {
  if (v == null) return "—";
  const s = Math.round(v);
  return `${Math.floor(s / 3600) ? Math.floor(s / 3600) + ":" : ""}${Math.floor(
    (s % 3600) / 60,
  )
    .toString()
    .padStart(s >= 3600 ? 2 : 1, "0")}:${String(s % 60).padStart(2, "0")}`;
};
const pace = (seconds, metres = 1000) =>
  seconds == null || !(metres > 0) ? "—" : clock((seconds / metres) * 1000);
const metrics = [
  ["pace_s_km", "Pace", "min/km", "#356b55"],
  ["hr", "Heart rate", "bpm", "#b46980"],
  ["elevation_m", "Elevation", "m", "#b87b48"],
  ["cadence_spm", "Cadence", "steps/min", "#7276a5"],
];
const metricFormat = (key, v) =>
  key === "pace_s_km" ? pace(v) : amount(v, key === "elevation_m" ? 1 : 0);

function Chart({ points, axis, metric, cursor, onCursor, average }) {
  const [key, name, unit, color] = metric;
  const adaptive = key === "pace_s_km" || key === "hr";
  const [rangeMode, setRangeMode] = useState("focused");
  const focus = useMemo(
    () => (adaptive ? focusedRange(points, key) : null),
    [points, key, adaptive],
  );
  const container = useRef(null);
  const [width, setWidth] = useState(720);
  useEffect(() => {
    const observer = new ResizeObserver((entries) => {
      const measured = entries[0].contentRect.width;
      if (measured > 0) setWidth(Math.max(260, measured));
    });
    if (container.current) observer.observe(container.current);
    return () => observer.disconnect();
  }, []);
  const height = 180,
    left = 58,
    right = 18,
    top = 18,
    bottom = 28;
  const innerW = width - left - right,
    innerH = height - top - bottom;
  const extent = points.reduce(
    (e, p) => {
      const v = p[key];
      if (v != null && p[axis] != null) {
        e.min = Math.min(e.min, v);
        e.max = Math.max(e.max, v);
        e.count++;
      }
      return e;
    },
    { min: Infinity, max: -Infinity, count: 0 },
  );
  const maximum = points.reduce((m, p) => Math.max(m, p[axis] ?? 0), 1);
  const padding =
    extent.max === extent.min ? (key === "pace_s_km" ? 10 : 2) : 0;
  const low =
      adaptive && rangeMode === "focused" && focus
        ? focus.low
        : extent.min - padding,
    high =
      adaptive && rangeMode === "focused" && focus
        ? focus.high
        : extent.max + padding;
  const excursions =
    adaptive && rangeMode === "focused"
      ? rangeExcursions(points, key, axis, low, high)
      : [];
  const outside = (selectedValue) =>
    selectedValue != null && (selectedValue < low || selectedValue > high);
  const bounded = (v) => Math.min(high, Math.max(low, v));
  const x = (v) => left + (v / maximum) * innerW;
  const y = (raw) => {
    const v = bounded(raw);
    return (
      top +
      (key === "pace_s_km"
        ? (v - low) / (high - low)
        : 1 - (v - low) / (high - low)) *
        innerH
    );
  };
  const segments = [];
  let segment = [],
    previous = null;
  for (const p of points) {
    if (
      p[key] == null ||
      p[axis] == null ||
      (previous && p.elapsed_s - previous.elapsed_s > 60)
    ) {
      if (segment.length) segments.push(segment);
      segment = [];
    }
    if (p[key] != null && p[axis] != null) segment.push(p);
    previous = p;
  }
  if (segment.length) segments.push(segment);
  const stride = Math.max(1, Math.ceil(points.length / 700));
  const paths = segments.map((seg) => {
    const sampled = [];
    for (let i = 0; i < seg.length; i += stride) {
      const block = seg.slice(i, i + stride);
      let min = 0,
        max = 0;
      block.forEach((p, j) => {
        if (p[key] < block[min][key]) min = j;
        if (p[key] > block[max][key]) max = j;
      });
      [...new Set([0, min, max, block.length - 1])]
        .sort((a, b) => a - b)
        .forEach((j) => sampled.push(block[j]));
    }
    return sampled
      .map(
        (p, i) =>
          `${i ? "L" : "M"}${x(p[axis]).toFixed(2)},${y(p[key]).toFixed(2)}`,
      )
      .join(" ");
  });
  const selected = points[cursor];
  function hover(event) {
    const bounds = event.currentTarget.getBoundingClientRect();
    const position =
      ((((event.clientX - bounds.left) / bounds.width) * width - left) /
        innerW) *
      maximum;
    let best = 0,
      delta = Infinity;
    points.forEach((p, i) => {
      if (p[axis] != null && Math.abs(p[axis] - position) < delta) {
        best = i;
        delta = Math.abs(p[axis] - position);
      }
    });
    onCursor(best);
  }
  return (
    <section className="run-chart" ref={container}>
      <div className="run-chart-head">
        <h3>
          {name} <small>{unit}</small>
        </h3>
        <span>
          {metricFormat(key, selected?.[key])} {unit}
          {adaptive && outside(selected?.[key]) && " · outside focused range"}
        </span>
      </div>
      {adaptive && extent.count > 0 && (
        <>
          <div
            className="chart-range-controls"
            role="group"
            aria-label={`${name} display range`}
          >
            <button
              aria-pressed={rangeMode === "focused"}
              onClick={() => setRangeMode("focused")}
            >
              Focused range
            </button>
            <button
              aria-pressed={rangeMode === "full"}
              onClick={() => setRangeMode("full")}
            >
              Full range
            </button>
            {average != null && (
              <span>
                {key === "pace_s_km"
                  ? "Average timer pace"
                  : "Average heart rate"}
                : {metricFormat(key, average)} {unit}
                {outside(average) ? " (outside view)" : ""}
              </span>
            )}
          </div>
          <p className="hint chart-range-note">
            {rangeMode === "focused"
              ? `Focused on your typical ${name.toLowerCase()}. ${excursions.length ? `${excursions.length} out-of-range stretch${excursions.length === 1 ? "" : "es"} marked in amber at the edges. Select a marker or use the slider for the actual value.` : "All recorded values fit within this range."}`
              : "Full recorded range. Brief extremes can compress the main part of the run."}
          </p>
        </>
      )}
      {extent.count ? (
        <svg
          viewBox={`0 0 ${width} ${height}`}
          role={adaptive ? "group" : "img"}
          aria-label={`${name} over ${axis === "distance_m" ? "distance" : "elapsed time"}`}
          onPointerMove={hover}
        >
          <title>
            {name}; {extent.count} available measurements. Use the position
            slider to explore exact sampled values.
          </title>
          {(adaptive ? [0, 0.25, 0.5, 0.75, 1] : [0, 0.5, 1]).map((t) => {
            const v = low + (high - low) * t;
            return (
              <g key={t}>
                <line
                  x1={left}
                  x2={width - right}
                  y1={y(v)}
                  y2={y(v)}
                  stroke="#e8eae5"
                />
                <text x={left - 8} y={y(v) + 4} textAnchor="end">
                  {metricFormat(key, v)}
                </text>
              </g>
            );
          })}
          {adaptive && average != null && !outside(average) && (
            <line
              x1={left}
              x2={width - right}
              y1={y(average)}
              y2={y(average)}
              stroke="#738078"
              strokeDasharray="5 4"
            >
              <title>
                Run average: {metricFormat(key, average)} {unit}
              </title>
            </line>
          )}
          {paths.map((d, i) => (
            <path key={i} d={d} fill="none" stroke={color} strokeWidth="1.8" />
          ))}
          {excursions.map(({ index, side, count }) => {
            const p = points[index],
              px = x(p[axis]);
            const atTop =
              key === "pace_s_km" ? side === "low" : side === "high";
            const py = atTop ? top : height - bottom;
            const direction = atTop ? 1 : -1;
            const description = `${name}: ${metricFormat(key, p[key])} ${unit}, outside focused range; ${count} samples in this stretch`;
            return (
              <g
                key={`${index}-${side}`}
                role="button"
                tabIndex={0}
                aria-label={description}
                className="chart-excursion"
                onClick={() => onCursor(index)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    onCursor(index);
                  }
                }}
              >
                <title>{description}</title>
                <rect
                  x={px - 10}
                  y={py - 10}
                  width="20"
                  height="20"
                  fill="transparent"
                />
                <path
                  d={`M${px},${py} L${px - 5},${py + direction * 8} L${px + 5},${py + direction * 8} Z`}
                  fill="#a15b16"
                  stroke="white"
                  strokeWidth="1"
                />
              </g>
            );
          })}
          {[0, 0.25, 0.5, 0.75, 1].map((t) => (
            <text key={t} x={x(t * maximum)} y={height - 7} textAnchor="middle">
              {axis === "distance_m"
                ? `${amount((t * maximum) / 1000)} km`
                : clock(t * maximum)}
            </text>
          ))}
          {selected?.[axis] != null && (
            <line
              x1={x(selected[axis])}
              x2={x(selected[axis])}
              y1={top}
              y2={height - bottom}
              stroke="#667369"
              strokeDasharray="3 3"
            />
          )}
        </svg>
      ) : (
        <p className="hint">
          No {name.toLowerCase()} measurements in this recording.
        </p>
      )}
    </section>
  );
}

export default function RunDetails({ activity, onBack }) {
  const [data, setData] = useState(null),
    [error, setError] = useState(""),
    [loading, setLoading] = useState(true);
  const [reload, setReload] = useState(0),
    [basis, setBasis] = useState("timer_s"),
    [splitMode, setSplitMode] = useState("laps");
  const [axis, setAxis] = useState("distance_m"),
    [cursor, setCursor] = useState(0);
  const heading = useRef(null);
  useEffect(() => {
    heading.current?.focus();
    heading.current?.scrollIntoView({ block: "start" });
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    setLoading(true);
    setError("");
    fetch("/api/reports/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ activity_id: activity.id, force: reload > 0 }),
      signal: controller.signal,
    })
      .then(async (r) => {
        const d = await r.json();
        if (!r.ok) throw Error(d.error || "Could not open the run");
        return d;
      })
      .then((d) => {
        if (active) {
          setData(d);
          setCursor(0);
          if (
            !d.points.every(
              (p, i) =>
                p.distance_m != null &&
                (!i || p.distance_m >= d.points[i - 1].distance_m),
            )
          )
            setAxis("elapsed_s");
        }
      })
      .catch((e) => {
        if (active && e.name !== "AbortError") setError(e.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [activity.id, reload]);
  const distanceAvailable = useMemo(
    () =>
      !!data?.points.length &&
      data.points.every(
        (p, i) =>
          p.distance_m != null &&
          (!i || p.distance_m >= data.points[i - 1].distance_m),
      ),
    [data],
  );
  const summary = data?.summary;
  const splits = data?.[splitMode] || [];
  const splitBasis = splitMode === "kilometres" ? "elapsed_s" : basis;
  const p = data?.points[cursor];
  return (
    <section className="run-detail">
      <div className="actions">
        <button onClick={onBack}>← Training overview</button>
        <button disabled={loading} onClick={() => setReload((r) => r + 1)}>
          Refresh run from Garmin
        </button>
      </div>
      <div className="overview-heading">
        <div>
          <span className="eyebrow">REPORTS / RUN DETAILS</span>
          <h2 ref={heading} tabIndex={-1}>
            {activity.name}
          </h2>
          <p>
            {activity.activity_date} · {activity.sport.replaceAll("_", " ")}
          </p>
        </div>
      </div>
      {loading && (
        <p role="status">Loading the original run recording from Garmin…</p>
      )}
      {error && (
        <div role="alert" className="notice error">
          {error}
          <button onClick={() => setReload((r) => r + 1)} disabled={loading}>
            Retry
          </button>
        </div>
      )}
      {data && (
        <>
          <section className="panel">
            <div className="section-head">
              <h3>Run summary</h3>
              <label className="field">
                <span>Summary and lap pace</span>
                <select
                  aria-label="Timing basis"
                  value={basis}
                  onChange={(e) => setBasis(e.target.value)}
                >
                  <option value="timer_s">
                    Timer time (excludes stopped timer)
                  </option>
                  <option value="elapsed_s">
                    Elapsed time (includes pauses)
                  </option>
                </select>
              </label>
            </div>
            <div className="overview-cards">
              {[
                [
                  "Distance",
                  `${amount(summary.distance_m == null ? null : summary.distance_m / 1000, 2)} km`,
                ],
                ["Timer duration", clock(summary.timer_s)],
                ["Elapsed duration", clock(summary.elapsed_s)],
                [
                  basis === "timer_s"
                    ? "Average timer pace"
                    : "Average elapsed pace",
                  `${pace(summary[basis], summary.distance_m)} /km`,
                ],
                ["Average heart rate", `${amount(summary.avg_hr, 0)} bpm`],
                ["Maximum heart rate", `${amount(summary.max_hr, 0)} bpm`],
                ["Elevation gain", `${amount(summary.ascent_m, 0)} m`],
                ["Elevation loss", `${amount(summary.descent_m, 0)} m`],
              ].map(([name, v]) => (
                <div className="overview-card" key={name}>
                  <span>{name}</span>
                  <strong>{v}</strong>
                </div>
              ))}
            </div>
            <p className="hint">
              Summary values come from the original FIT recording. Missing
              measurements show —.
            </p>
          </section>
          <section className="panel">
            <div className="section-head">
              <div>
                <h3>Inside the run</h3>
                <p className="hint">
                  Aligned charts · move over a chart or use the slider to
                  explore.
                </p>
              </div>
              <label className="field">
                <span>Horizontal axis</span>
                <select
                  aria-label="Chart horizontal axis"
                  value={axis}
                  onChange={(e) => setAxis(e.target.value)}
                >
                  <option value="distance_m" disabled={!distanceAvailable}>
                    Distance
                  </option>
                  <option value="elapsed_s">Elapsed time</option>
                </select>
              </label>
            </div>
            {data.points.length > 0 ? (
              <>
                <label className="run-scrubber">
                  <span>
                    Explore recording ·{" "}
                    {p?.distance_m != null
                      ? `${amount(p.distance_m / 1000, 2)} km · `
                      : ""}
                    {clock(p?.elapsed_s)}
                  </span>
                  <input
                    aria-label="Explore recording position"
                    type="range"
                    min="0"
                    max={data.points.length - 1}
                    value={cursor}
                    onChange={(e) => setCursor(Number(e.target.value))}
                  />
                </label>
                {metrics.slice(0, 3).map((m) => (
                  <Chart
                    key={m[0]}
                    points={data.points}
                    axis={axis}
                    metric={m}
                    average={
                      m[0] === "hr"
                        ? summary.avg_hr
                        : m[0] === "pace_s_km" &&
                            summary.distance_m > 0 &&
                            summary.timer_s > 0
                          ? (summary.timer_s / summary.distance_m) * 1000
                          : null
                    }
                    cursor={cursor}
                    onCursor={setCursor}
                  />
                ))}
                <details>
                  <summary>Cadence chart</summary>
                  <Chart
                    points={data.points}
                    axis={axis}
                    metric={metrics[3]}
                    cursor={cursor}
                    onCursor={setCursor}
                  />
                </details>
                <p className="hint">
                  Pace is derived from recorded speed. Gaps and stopped-speed
                  samples are not joined. Cadence shows both feet in steps/min.
                  Dense charts retain sampled peaks; the slider explores all{" "}
                  {data.point_count.toLocaleString()} recording points.
                </p>
              </>
            ) : (
              <p>No timestamped measurements are available for this run.</p>
            )}
          </section>
          <section className="panel">
            <div className="section-head">
              <h3>Splits</h3>
              <div
                className="overview-switch"
                role="group"
                aria-label="Split type"
              >
                <button
                  aria-pressed={splitMode === "laps"}
                  onClick={() => setSplitMode("laps")}
                >
                  Recorded laps
                </button>
                <button
                  aria-pressed={splitMode === "kilometres"}
                  onClick={() => setSplitMode("kilometres")}
                >
                  Kilometre splits
                </button>
              </div>
            </div>
            <p className="hint">
              {splitMode === "laps"
                ? "Garmin’s recorded laps. Lap pace uses your selected timing basis. Laps may include warm-up, work, recovery or cooldown."
                : data.split_note}
            </p>
            {splits.length ? (
              <div className="report-table-scroll">
                <table className="report-table">
                  <thead>
                    <tr>
                      <th>{splitMode === "laps" ? "Lap" : "Kilometre"}</th>
                      <th>Distance</th>
                      <th>
                        {splitBasis === "timer_s"
                          ? "Timer time"
                          : "Elapsed time"}
                      </th>
                      <th>Pace / km</th>
                      <th>Avg HR</th>
                      <th>Max HR</th>
                      <th>Ascent</th>
                    </tr>
                  </thead>
                  <tbody>
                    {splits.map((s) => (
                      <tr key={s.index}>
                        <td>
                          {s.index}
                          {s.partial ? " (partial)" : ""}
                        </td>
                        <td>
                          {amount(
                            s.distance_m == null ? null : s.distance_m / 1000,
                            2,
                          )}{" "}
                          km
                        </td>
                        <td>{clock(s[splitBasis])}</td>
                        <td>{pace(s[splitBasis], s.distance_m)}</td>
                        <td>{amount(s.avg_hr, 0)}</td>
                        <td>{amount(s.max_hr, 0)}</td>
                        <td>{amount(s.ascent_m, 0)} m</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p>
                No{" "}
                {splitMode === "laps"
                  ? "recorded laps"
                  : "reliable calculated kilometre splits"}{" "}
                are available.
              </p>
            )}
            {splitMode === "kilometres" && (
              <p className="hint">
                Average heart rate is time-weighted and shown only with at least
                90% coverage. Maximum HR and ascent are available in recorded
                laps; they are not estimated for kilometre splits.
              </p>
            )}
          </section>
          <p className="hint">
            Detailed recording saved locally · fetched{" "}
            {new Date(data.fetched_at).toLocaleString()}. Use Refresh run from
            Garmin after editing the original recording.
          </p>
        </>
      )}
    </section>
  );
}
