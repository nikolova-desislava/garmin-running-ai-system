import React, { useEffect, useState } from "react";

const missing = "—";
const amount = (v, digits = 1) =>
  v == null
    ? missing
    : Number(v).toLocaleString(undefined, { maximumFractionDigits: digits });
const title = (s) =>
  s.replaceAll("_", " ").replace(/\b\w/g, (c) => c.toUpperCase());
const duration = (v) =>
  v == null
    ? missing
    : `${Math.floor(v / 3600) ? `${Math.floor(v / 3600)}h ` : ""}${Math.floor((v % 3600) / 60)}m`;
const pace = (a) => {
  if (
    !(a.distance_m > 0) ||
    !(a.elapsed_s > 0) ||
    ![
      "running",
      "treadmill_running",
      "trail_running",
      "track_running",
    ].includes(a.sport)
  )
    return missing;
  const seconds = Math.round(a.elapsed_s / (a.distance_m / 1000));
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
};
async function request(path, body) {
  const r = await fetch(
    `/api${path}`,
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
  );
  const data = await r.json();
  if (!r.ok) throw Error(data.error || "Request failed");
  return data;
}
function upload(file, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open(
      "POST",
      `/api/imports/upload?filename=${encodeURIComponent(file.name)}`,
    );
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    xhr.upload.onprogress = (e) =>
      e.lengthComputable && onProgress(Math.round((e.loaded / e.total) * 100));
    xhr.onerror = () =>
      reject(Error("Upload interrupted. Try choosing the file again."));
    xhr.onload = () => {
      try {
        const data = JSON.parse(xhr.responseText);
        xhr.status === 200
          ? resolve(data)
          : reject(Error(data.error || "Upload failed"));
      } catch {
        reject(
          Error(
            "Unexpected server response. Check that the local API is running.",
          ),
        );
      }
    };
    xhr.send(file);
  });
}
function ActivityTable({ rows, preview = false }) {
  return (
    <div className="report-table-scroll">
      <table className="report-table">
        <thead>
          <tr>
            <th>Date</th>
            <th>Activity</th>
            <th>Distance</th>
            <th>Elapsed time</th>
            <th>Pace / km</th>
            <th>Avg HR</th>
            {preview && <th>Import</th>}
          </tr>
        </thead>
        <tbody>
          {rows.map((a, i) => (
            <tr key={a.id || `${a.identity}-${i}`}>
              <td title={a.date_basis}>{a.activity_date}</td>
              <td>
                <strong>{a.name}</strong>
                <small>
                  {title(a.sport)} · {a.source}
                </small>
              </td>
              <td>
                {a.distance_m == null
                  ? missing
                  : `${amount(a.distance_m / 1000, 2)} km`}
              </td>
              <td>{duration(a.elapsed_s)}</td>
              <td>{pace(a)}</td>
              <td>{amount(a.avg_hr, 0)}</td>
              {preview && (
                <td>
                  {
                    {
                      new: "New",
                      existing: "Already saved",
                      overlaps: "Check overlap",
                    }[a.status]
                  }
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
export default function Reports({ demo }) {
  const [data, setData] = useState(null),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState(""),
    [previews, setPreviews] = useState([]),
    [results, setResults] = useState([]);
  const [keepOverlaps, setKeepOverlaps] = useState(false),
    [drag, setDrag] = useState(false);
  const [filters, setFilters] = useState({ start: "", end: "", sport: "" }),
    [page, setPage] = useState(0),
    [refresh, setRefresh] = useState(0);
  useEffect(() => {
    let active = true;
    const query = new URLSearchParams(
      Object.entries({ ...filters, page }).filter(([, v]) => v !== ""),
    );
    setData(null);
    request(`/reports?${query}`)
      .then((d) => active && setData(d))
      .catch((e) => active && setError(e.message));
    return () => {
      active = false;
    };
  }, [filters, page, refresh]);
  async function choose(files) {
    if (busy) return;
    const selected = Array.from(files);
    if (!selected.length) return;
    if (selected.length + previews.length > 20) {
      setError(
        "Choose up to 20 files at a time. A ZIP can contain many activities.",
      );
      return;
    }
    setBusy(true);
    setError("");
    setResults([]);
    for (const file of selected) {
      try {
        if (!/\.(zip|fit)$/i.test(file.name))
          throw Error("Choose a ZIP or FIT file");
        if (file.size > 2 * 1024 ** 3)
          throw Error("Files must be no larger than 2 GB");
        const preview = await upload(file, (n) =>
          setProgress(
            `${file.name} · ${n < 100 ? `Uploading ${n}%` : "Reading activities…"}`,
          ),
        );
        setPreviews((p) => [...p, preview]);
      } catch (e) {
        setError((p) =>
          [p, `${file.name}: ${e.message}`].filter(Boolean).join("\n"),
        );
      }
    }
    setProgress("");
    setBusy(false);
  }
  async function accept() {
    setBusy(true);
    setError("");
    const completed = [];
    for (const preview of previews) {
      try {
        const result = await request("/imports/accept", {
          preview_id: preview.preview_id,
          keep_overlaps: keepOverlaps,
        });
        completed.push({ filename: preview.filename, ...result });
        setPreviews((p) =>
          p.filter((x) => x.preview_id !== preview.preview_id),
        );
      } catch (e) {
        setError(`${preview.filename}: ${e.message}`);
        break;
      }
    }
    setResults(completed);
    setRefresh((r) => r + 1);
    setBusy(false);
    setKeepOverlaps(false);
  }
  async function cancel() {
    setBusy(true);
    setError("");
    try {
      for (const p of previews)
        await request("/imports/cancel", { preview_id: p.preview_id });
      setPreviews([]);
      setKeepOverlaps(false);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  const filter = (k, v) => {
    setFilters((f) => ({ ...f, [k]: v }));
    setPage(0);
  };
  return (
    <div className="reports-workspace">
      {error && (
        <div role="alert" className="notice error multiline">
          {error}
        </div>
      )}
      {demo && (
        <p className="notice">
          Demo uploads are temporary and disappear when the demo server
          restarts.
        </p>
      )}
      <section className="panel">
        <div className="section-head">
          <div>
            <h2>Your recorded training</h2>
            <p>
              Bring in your Garmin history, then add new activities whenever you
              like.
            </p>
          </div>
        </div>
        <fieldset disabled={busy} className="workspace">
          <label
            className={`report-upload ${drag ? "dragging" : ""}`}
            onDragOver={(e) => {
              e.preventDefault();
              setDrag(true);
            }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDrag(false);
              choose(e.dataTransfer.files);
            }}
          >
            <span className="upload-symbol" aria-hidden="true">
              ↑
            </span>
            <strong>Drop your Garmin export or FIT files here</strong>
            <span>
              A full Garmin ZIP, an activity ZIP, or one or more .fit files · up
              to 2 GB per upload
            </span>
            <input
              type="file"
              accept=".zip,.fit"
              multiple
              aria-label="Choose Garmin ZIP or FIT files"
              onChange={(e) => {
                choose(e.target.files);
                e.target.value = "";
              }}
            />
          </label>
        </fieldset>
        {busy && <p role="status">{progress || "Saving activities…"}</p>}
        <p className="hint">
          Choose files → review activities → import. Repeated activities are
          skipped. Uploads stay in your local app and make no AI calls.
        </p>
        {results.map((r, i) => (
          <p key={i} className="notice success" role="status">
            {r.filename}: {r.added} added · {r.existing} already saved ·{" "}
            {r.overlaps} overlaps skipped · {r.failed} unreadable.
          </p>
        ))}
      </section>
      {previews.length > 0 && (
        <section className="panel">
          <h2>Review your import</h2>
          {previews.map((p) => (
            <div key={p.preview_id} className="import-preview">
              <h3>{p.filename}</h3>
              <p>
                {p.found} activities · {p.start} to {p.end}
              </p>
              <p>
                <strong>{p.new} new</strong> · {p.existing} already saved ·{" "}
                {p.overlaps} possible overlaps · {p.failed} unreadable
              </p>
              <p className="hint">{p.source_note}</p>
              {p.warnings.length > 0 && (
                <details>
                  <summary>Import warnings</summary>
                  <ul>
                    {p.warnings.map((w, i) => (
                      <li key={i}>{w}</li>
                    ))}
                  </ul>
                </details>
              )}
              <details>
                <summary>
                  Preview activities{p.found > 100 ? " (first 100)" : ""}
                </summary>
                <ActivityTable rows={p.activities} preview />
              </details>
            </div>
          ))}
          <p className="hint">
            Overlaps share a recorded start time but have different IDs. By
            default they are skipped. Counts are checked again when saving,
            including overlaps between selected files.
          </p>
          <label className="overlap-choice">
            <input
              type="checkbox"
              checked={keepOverlaps}
              disabled={busy}
              onChange={(e) => setKeepOverlaps(e.target.checked)}
            />{" "}
            I checked the overlaps: keep them as separate activities.
          </label>
          <div className="actions">
            <button className="primary" disabled={busy} onClick={accept}>
              Import activities
            </button>
            <button disabled={busy} onClick={cancel}>
              Cancel
            </button>
          </div>
        </section>
      )}
      <section className="panel">
        <div className="section-head">
          <div>
            <h2>Activity history</h2>
            <p>
              Imported recordings. Planning and completion records stay
              separate.
            </p>
          </div>
        </div>
        <div className="report-filters">
          <label className="field">
            <span>From</span>
            <input
              type="date"
              value={filters.start}
              onChange={(e) => filter("start", e.target.value)}
            />
          </label>
          <label className="field">
            <span>To</span>
            <input
              type="date"
              value={filters.end}
              onChange={(e) => filter("end", e.target.value)}
            />
          </label>
          <label className="field">
            <span>Activity</span>
            <select
              value={filters.sport}
              onChange={(e) => filter("sport", e.target.value)}
            >
              <option value="">All activities</option>
              {(data?.sports || (filters.sport ? [filters.sport] : [])).map(
                (s) => (
                  <option key={s} value={s}>
                    {title(s)}
                  </option>
                ),
              )}
            </select>
          </label>
          <button
            onClick={() => {
              setFilters({ start: "", end: "", sport: "" });
              setPage(0);
              setRefresh((r) => r + 1);
              setError("");
            }}
          >
            Reset filters
          </button>
        </div>
        {!data ? (
          <p role="status">Loading saved activities…</p>
        ) : data.count === 0 ? (
          <div className="report-empty">
            <h3>
              {data.imports.length
                ? "No activities in this range"
                : "Your training story starts with an upload"}
            </h3>
            <p>
              {data.imports.length
                ? "Try another date range or activity type."
                : "Choose your Garmin ZIP above to see which activities are available."}
            </p>
          </div>
        ) : (
          <>
            <div className="stat-row">
              <div className="stat">
                <span>ACTIVITIES</span>
                <strong>{amount(data.count, 0)}</strong>
                <small>
                  {data.start} — {data.end}
                </small>
              </div>
              <div className="stat">
                <span>RUNNING DISTANCE</span>
                <strong>
                  {amount(data.running_km)}
                  <small>km</small>
                </strong>
                <small>Distance available: {data.distance_coverage}</small>
              </div>
              <div className="stat">
                <span>ELAPSED TIME</span>
                <strong>
                  {amount(data.elapsed_hours)}
                  <small>hours</small>
                </strong>
                <small>Duration available: {data.duration_coverage}</small>
              </div>
            </div>
            <ActivityTable rows={data.activities} />
            <div className="actions">
              <button
                disabled={page === 0}
                onClick={() => setPage((p) => p - 1)}
              >
                Previous
              </button>
              <span>
                Page {page + 1} of {Math.ceil(data.count / 100)}
              </span>
              <button
                disabled={(page + 1) * 100 >= data.count}
                onClick={() => setPage((p) => p + 1)}
              >
                Next
              </button>
            </div>
            <p className="hint">
              Pace uses elapsed time, including pauses. Missing measurements
              show —. Dates use recorded local time where available; hover a
              date to check. Imported history may be incomplete.
            </p>
          </>
        )}
        {data?.imports.length > 0 && (
          <details className="import-log">
            <summary>Recent imports</summary>
            {data.imports.map((r, i) => (
              <p key={i}>
                <strong>{r.filename}</strong> · {r.added} added · {r.existing}{" "}
                already saved · {r.overlaps} overlaps skipped · {r.failed}{" "}
                unreadable
              </p>
            ))}
          </details>
        )}
      </section>
    </div>
  );
}
