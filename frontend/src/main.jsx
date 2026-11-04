import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";
import Reports from "./Reports";
const label = (s) =>
  String(s ?? "")
    .replaceAll("_", " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
const iso = (d) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const day = (s) => new Date(s + "T12:00:00");
const add = (s, n) => {
  let d = day(s);
  d.setDate(d.getDate() + n);
  return iso(d);
};
const today = iso(new Date());
const monday = (s) => add(s, -((day(s).getDay() + 6) % 7));
const fmt = (s, options = { month: "short", day: "numeric" }) =>
  day(s).toLocaleDateString(undefined, options);
const number = (v) => (v === "" ? null : Number(v));
const DAYS = [
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
  "Sunday",
];
async function api(path, body, method = "POST") {
  const r = await fetch("/api" + path, {
    method: body === undefined ? "GET" : method,
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const d = await r.json();
  if (!r.ok)
    throw Error(
      typeof d.error === "string"
        ? d.error
        : typeof d.detail === "string"
          ? d.detail
          : JSON.stringify(d.detail || d),
    );
  return d;
}
function Field({ title, children, ...props }) {
  return (
    <label className="field">
      <span>{title}</span>
      {children || <input {...props} />}
    </label>
  );
}
function Select({ title, value, onChange, options, empty = true }) {
  return (
    <Field title={title}>
      <select
        value={value ?? ""}
        onChange={(e) => onChange(e.target.value || null)}
      >
        {empty && <option value="">Unspecified</option>}
        {options.map((o) => {
          const [v, t] = Array.isArray(o) ? o : [o, label(o)];
          return (
            <option key={v} value={v}>
              {t}
            </option>
          );
        })}
      </select>
    </Field>
  );
}
function Section({ title, subtitle, children, action }) {
  return (
    <section className="panel">
      <div className="section-head">
        <div>
          <h2>{title}</h2>
          {subtitle && <p>{subtitle}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}
function ExerciseList({ exercises }) {
  return (
    <ol className="exercise-list">
      {exercises.map((exercise, index) => {
        const { name, sets, reps, rest, notes, ...extra } = exercise;
        const detail = { ...extra };
        if (notes && !/^RIR\s*\d+$/i.test(notes)) detail.notes = notes;
        const hasDetail = Object.values(detail).some(
          (v) => v != null && v !== "",
        );
        return (
          <li key={index}>
            <strong>{name || `Exercise ${index + 1}`}</strong>
            <div className="exercise-dose">
              {sets != null && <b>{sets} sets</b>}
              {reps != null && <b> × {reps} reps</b>}
              {rest && <span>Rest: {rest}</span>}
              {notes && /^RIR\s*\d+$/i.test(notes) && <span>{notes}</span>}
            </div>
            {hasDetail && (
              <details>
                <summary>Technique &amp; notes</summary>
                <Details value={detail} />
              </details>
            )}
          </li>
        );
      })}
    </ol>
  );
}
function Details({ value }) {
  if (value == null) return null;
  if (typeof value === "string" && /^https?:\/\//.test(value))
    return (
      <a href={value} target="_blank" rel="noreferrer">
        Read source ↗
      </a>
    );
  if (typeof value !== "object")
    return <span className="multiline">{String(value)}</span>;
  if (Array.isArray(value))
    return (
      <div className="detail-list">
        {value.map((v, i) => (
          <div key={i}>
            <Details value={v} />
          </div>
        ))}
      </div>
    );
  return (
    <dl className="detail-object">
      {Object.entries(value)
        .filter(
          ([k, v]) =>
            v != null &&
            v !== "" &&
            ![
              "id",
              "source_fingerprint",
              "content_hash",
              "passage_id",
            ].includes(k),
        )
        .map(([k, v]) => (
          <div key={k}>
            <dt>{label(k)}</dt>
            <dd>
              <Details value={v} />
            </dd>
          </div>
        ))}
    </dl>
  );
}
function WorkoutFields({ value, onChange }) {
  const set = (k, v) => onChange({ ...value, [k]: v });
  const kind = value.activity_type || "run";
  return (
    <>
      <Select
        title="Activity"
        empty={false}
        value={kind}
        options={["run", "strength", "other", "recovery", "dance"]}
        onChange={(v) =>
          onChange({
            activity_type: v,
            ...(v === "other" ? { description: "" } : {}),
          })
        }
      />
      {["run", "strength"].includes(kind) && (
        <Select
          title="Workout style"
          value={value.subtype}
          options={
            kind === "run"
              ? ["easy", "long", "intervals", "tempo"]
              : ["upper_body", "lower_body", "full_body", "hyrox"]
          }
          onChange={(v) => set("subtype", v)}
        />
      )}{" "}
      {kind === "other" && (
        <Field
          title="Activity name"
          required
          maxLength={200}
          value={value.description || ""}
          onChange={(e) => set("description", e.target.value)}
        />
      )}{" "}
      {kind !== "recovery" && (
        <>
          <Field
            title={
              kind === "run"
                ? "Distance · km (optional)"
                : "Duration · minutes (optional)"
            }
            type="number"
            min="0.01"
            step="any"
            value={value[kind === "run" ? "distance_km" : "duration_min"] ?? ""}
            onChange={(e) =>
              set(
                kind === "run" ? "distance_km" : "duration_min",
                number(e.target.value),
              )
            }
          />
          <Select
            title="Intensity"
            value={value.intensity}
            options={
              kind === "other"
                ? ["easy", "moderate", "hard"]
                : ["very_easy", "easy", "moderate", "hard", "variable"]
            }
            onChange={(v) => set("intensity", v)}
          />
        </>
      )}
    </>
  );
}
function Rhythm({ value, onChange }) {
  return (
    <div className="form-grid">
      {["run_days", "strength_days"].map((k) => (
        <Select
          key={k}
          title={k === "run_days" ? "Running days" : "Strength / HYROX days"}
          value={value[k] ?? ""}
          options={[
            [0, "0 · None"],
            ...Array.from({ length: 7 }, (_, i) => [i + 1, String(i + 1)]),
          ]}
          onChange={(v) =>
            onChange({ ...value, [k]: v === null ? null : Number(v) })
          }
        />
      ))}
    </div>
  );
}
function App() {
  const [page, setPage] = useState(
      ["training", "plan", "reports", "profile"].includes(location.hash.slice(1))
        ? location.hash.slice(1)
        : "training",
    ),
    [week, setWeek] = useState(monday(today)),
    [data, setData] = useState(null),
    [error, setError] = useState(""),
    [notice, setNotice] = useState(""),
    [busy, setBusy] = useState(false),
    [selection, setSelection] = useState(null);
  useEffect(() => {
    const changed = () =>
      setPage(
        ["training", "plan", "reports", "profile"].includes(location.hash.slice(1))
          ? location.hash.slice(1)
          : "training",
      );
    window.addEventListener("hashchange", changed);
    return () => window.removeEventListener("hashchange", changed);
  }, []);
  const reload = async () => {
    const d = await api("/bootstrap?week=" + week);
    setData(d);
    return d;
  };
  useEffect(() => {
    let active = true;
    setData(null);
    setSelection(null);
    api("/week/sync", { week })
      .then(() => api("/bootstrap?week=" + week))
      .then((d) => active && setData(d))
      .catch((e) => active && setError(e.message));
    return () => {
      active = false;
    };
  }, [week]);
  const act = async (fn, msg) => {
    setError("");
    setNotice("");
    setBusy(true);
    try {
      const r = await fn();
      await reload();
      if (msg) setNotice(msg);
      return r;
    } catch (e) {
      setError(e.message);
      return null;
    } finally {
      setBusy(false);
    }
  };
  function go(p) {
    setPage(p);
    location.hash = p;
    window.scrollTo({ top: 0 });
    setSelection(null);
  }
  return (
    <div className="app">
      <aside className="sidebar">
        <a href="#training" className="brand" onClick={() => go("training")}>
          <span className="brand-mark">↗</span>RunSage
          <span className="brand-dot">.</span>
        </a>
        <p className="sidebar-caption">MAKE ROOM FOR PROGRESS</p>
        <nav aria-label="Main navigation">
          {[
            ["training", "◫", "Training"],
            ["plan", "⌁", "Plan"],
            ["reports", "▥", "Reports"],
            ["profile", "◉", "Profile"],
          ].map(([p, icon, name]) => (
            <button
              key={p}
              className={page === p ? "active" : ""}
              onClick={() => go(p)}
            >
              <span aria-hidden="true">{icon}</span>
              {name}
              <span className="nav-arrow">↗</span>
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="small-mark">R</div>
          <div>
            Your training space<small>One week at a time.</small>
          </div>
        </div>
      </aside>
      <main>
        <header>
          <div>
            <span className="eyebrow">YOUR PERSONAL TRAINING SPACE</span>
            <h1>
              {page === "training"
                ? "A good week starts here."
                : page === "plan"
                  ? "A little structure. Real progress."
                  : page === "reports" ? "Every activity adds to the story." : "Built around you."}
            </h1>
            <p>
              {page === "training"
                ? "Your workouts, commitments, and recovery in one place."
                : page === "plan"
                  ? "Four thoughtful weeks, shaped around your life."
                  : page === "reports" ? "Upload your Garmin history and explore your recorded training." : "Give your plan a clear starting point."}
            </p>
          </div>
          <span className="date-pill">
            {fmt(today, { weekday: "short", month: "short", day: "numeric" })}
          </span>
        </header>
        {data?.demo && (
          <div className="notice">
            Demo workspace · synthetic data · offline assistant
          </div>
        )}
        {error && (
          <div role="alert" className="notice error">
            {error}
            <button onClick={() => setError("")} aria-label="Dismiss error">
              ×
            </button>
          </div>
        )}
        {notice && (
          <div role="status" className="notice success">
            {notice}
          </div>
        )}
        {busy && (
          <div className="working" role="status">
            Saving your changes…
          </div>
        )}
        {!data ? (
          <Section
            title="Loading your training…"
            subtitle="Connecting to your saved profile and calendar."
          >
            <button onClick={() => act(reload)}>Retry connection</button>
          </Section>
        ) : (
          <fieldset disabled={busy} className="workspace">
            {page === "training" ? (
              <Training
                {...{ data, week, setWeek, selection, setSelection, act, go }}
              />
            ) : page === "plan" ? (
              <Plan key={week} {...{ data, week, setWeek, act, go }} />
            ) : page === "reports" ? (
              <Reports demo={data.demo} />
            ) : (
              <Profile key={data.profile?.revision} {...{ data, week, act }} />
            )}
          </fieldset>
        )}
        <footer>
          RunSage <span>Consistency over perfection.</span>
        </footer>
      </main>
    </div>
  );
}
const sessions = (d) => d?.accepted?.sessions || [];
const sessionName = (s) =>
  s.session ||
  s.name ||
  s.workout?.description ||
  label(s.workout?.subtype || s.workout?.activity_type || s.type);
const sessionDate = (s) => s.date || s.scheduled_date;
function Training({ data, week, setWeek, selection, setSelection, act, go }) {
  const [targets, setTargets] = useState(false);
  const linked = new Set(sessions(data).map((s) => s.calendar_request_id));
  const cards = [
    ...data.requests
      .filter((r) => !linked.has(r.id))
      .map((r) => ({
        ...r,
        kind: "request",
        date: r.request_date,
        name: sessionName(r),
        completed: !!data.completions[r.id],
      })),
    ...sessions(data).map((s) => ({
      ...s,
      kind: "accepted",
      date: sessionDate(s),
      name: sessionName(s),
      completed: ["completed", "modified"].includes(s.outcome?.status),
    })),
  ].filter((card) => card.date >= week && card.date <= add(week, 6));
  const done = cards.filter((c) => c.completed).length;
  async function moveCard(e, date) {
    e.preventDefault();
    const id = e.dataTransfer.getData("text/plain");
    const item = cards.find((c) => c.id === id);
    if (!item || item.completed || date === item.date) return;
    if (date < today) return;
    await act(
      () =>
        api(
          (item.kind === "accepted" ? "/workouts/" : "/requests/") +
            item.id +
            (item.kind === "accepted" ? "/update" : "/move"),
          item.kind === "accepted"
            ? { changes: { date } }
            : { date, expected: data.requests.find((r) => r.id === id) },
        ),
      "Workout moved.",
    );
    setSelection(null);
  }
  return (
    <>
      <div className="stat-row">
        <div className="stat">
          <span>THIS WEEK</span>
          <strong>
            {cards.length}
            <small>workouts & commitments</small>
          </strong>
        </div>
        <div className="stat">
          <span>SHOWING UP</span>
          <strong>
            {done}
            <small>completed</small>
          </strong>
        </div>
        <div className="stat">
          <span>YOUR DIRECTION</span>
          <strong className="stat-text">
            {data.configuration
              ? data.goals[data.configuration.primary_goal]
              : "Make your next move"}
            <button className="text-button" onClick={() => go("plan")}>
              {data.configuration ? "View your plan" : "Create a plan"} ↗
            </button>
          </strong>
        </div>
      </div>
      <div className="calendar-toolbar">
        <div>
          <span className="eyebrow">YOUR WEEK</span>
          <h2>
            {fmt(week)} —{" "}
            {fmt(add(week, 6), {
              month: "short",
              day: "numeric",
              year: "numeric",
            })}
          </h2>
        </div>
        <div className="actions">
          <button
            aria-label="Previous week"
            onClick={() => setWeek(add(week, -7))}
          >
            ←
          </button>
          <button onClick={() => setWeek(monday(today))}>Today</button>
          <button aria-label="Next week" onClick={() => setWeek(add(week, 7))}>
            →
          </button>
          <input
            aria-label="Choose week"
            type="date"
            value={week}
            onChange={(e) => e.target.value && setWeek(monday(e.target.value))}
          />
          <button
            className="primary"
            onClick={() =>
              setSelection({ kind: "new", date: week > today ? week : today })
            }
          >
            ＋ Add workout
          </button>
        </div>
      </div>
      <div className="legend">
        {["run", "strength", "other", "recovery"].map((k) => (
          <span key={k}>
            <i className={k} />
            {label(k)}
          </span>
        ))}
      </div>
      <div
        className="calendar"
        role="region"
        aria-label="Weekly training calendar"
      >
        {DAYS.map((name, i) => {
          const d = add(week, i);
          return (
            <section
              key={d}
              onDragOver={(e) => {
                if (d >= today) e.preventDefault();
              }}
              onDrop={(e) => moveCard(e, d)}
              className={"day " + (d === today ? "today" : "")}
            >
              <div className="day-heading">
                <span>{name.slice(0, 3)}</span>
                <strong>{day(d).getDate()}</strong>
                {d === today && <small>Today</small>}
              </div>
              <div className="day-workouts">
                {cards
                  .filter((c) => c.date === d)
                  .map((c) => (
                    <button
                      key={c.id}
                      draggable={!c.completed}
                      onDragStart={(e) =>
                        e.dataTransfer.setData("text/plain", c.id)
                      }
                      className={
                        "workout " +
                        (c.workout?.activity_type || c.type || "other") +
                        (selection?.id === c.id ? " selected" : "")
                      }
                      onClick={() => setSelection(c)}
                    >
                      <span className="workout-type">
                        {c.completed
                          ? "✓ Completed"
                          : label(
                              c.workout?.subtype ||
                                c.type ||
                                c.workout?.activity_type,
                            )}
                      </span>
                      <strong>{c.name}</strong>
                      <span>
                        {c.workout?.distance_km != null
                          ? c.workout.distance_km + " km"
                          : c.duration_min != null
                            ? c.duration_min + " min"
                            : c.workout?.duration_min != null
                              ? c.workout.duration_min + " min"
                              : "View details"}
                      </span>
                    </button>
                  ))}
                <button
                  className="add-day"
                  aria-label={"Add workout on " + name}
                  onClick={() => setSelection({ kind: "new", date: d })}
                >
                  ＋
                </button>
              </div>
            </section>
          );
        })}
      </div>
      {selection && (
        <Section
          title={selection.kind === "new" ? "Add to your week" : selection.name}
          subtitle={fmt(selection.date, {
            weekday: "long",
            month: "long",
            day: "numeric",
          })}
          action={
            <button
              onClick={() => setSelection(null)}
              aria-label="Close workout details"
            >
              ×
            </button>
          }
        >
          <WorkoutEditor
            key={
              (selection.id || selection.date) +
              JSON.stringify(data.completions) +
              JSON.stringify(sessions(data).map((s) => s.outcome))
            }
            item={cards.find((c) => c.id === selection.id) || selection}
            data={data}
            week={week}
            act={act}
            close={() => setSelection(null)}
          />
        </Section>
      )}
      <div className="below-grid">
        <Section
          title="Weekly rhythm"
          subtitle="A little intention goes a long way."
          action={
            <button onClick={() => setTargets(!targets)}>
              {targets ? "Close" : "Edit targets"}
            </button>
          }
        >
          <div className="target-summary">
            {Object.entries(data.targets || {})
              .filter(([k]) => k.endsWith("_days"))
              .map(([k, v]) => (
                <div key={k}>
                  <strong>{v ?? "Auto"}</strong>
                  <span>{label(k)}</span>
                </div>
              ))}
          </div>
          {targets && <Targets data={data} week={week} act={act} />}
          <details>
            <summary>Week diagnostics</summary>
            <Details value={data.validation} />
          </details>
        </Section>
        <Recovery act={act} />
      </div>
      <Assistant
        key={week + (selection?.id || "week")}
        week={week}
        selectedSession={
          cards.find((c) => c.id === selection?.id && c.kind === "accepted")?.id
        }
        workoutName={
          cards.find((c) => c.id === selection?.id && c.kind === "accepted")
            ?.name
        }
        workoutDate={
          cards.find((c) => c.id === selection?.id && c.kind === "accepted")
            ?.date
        }
      />
    </>
  );
}
function Targets({ data, week, act }) {
  const [value, setValue] = useState(data.targets);
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        act(
          () => api("/targets", { ...value, week_start: week }),
          "Weekly targets saved.",
        );
      }}
    >
      <div className="form-grid">
        {Object.keys(value)
          .filter((k) => k.endsWith("_days"))
          .map((k) => (
            <Select
              key={k}
              title={label(k)}
              value={value[k]}
              options={Array.from({ length: 8 }, (_, i) => [i, String(i)])}
              onChange={(v) =>
                setValue({ ...value, [k]: v === null ? null : Number(v) })
              }
            />
          ))}
      </div>
      <p className="hint">Unspecified means Auto. Zero means none.</p>
      <button className="primary">Save targets</button>
    </form>
  );
}
function WorkoutEditor({ item, data, week, act, close }) {
  const existing = item.kind === "request",
    accepted = item.kind === "accepted";
  const [workout, setWorkout] = useState(
      item.workout || { activity_type: "run" },
    ),
    [date, setDate] = useState(item.date),
    [name, setName] = useState(item.name || ""),
    [duration, setDuration] = useState(item.duration_min ?? ""),
    [run, setRun] = useState(item.run_format || ""),
    [exercises, setExercises] = useState(item.exercises || []);
  const original = data.requests.find((r) => r.id === item.id);
  const [revision, setRevision] = useState("");
  async function save(e) {
    e.preventDefault();
    const r = await act(async () => {
      if (accepted)
        return api("/workouts/" + item.id + "/update", {
          changes: {
            date,
            session: name,
            duration_min: number(duration),
            intensity: workout.intensity || item.intensity,
            workout,
            run_format: run || null,
            exercises,
          },
        });
      if (existing) {
        return api("/requests/" + item.id + "/update", {
          workout,
          date,
          expected: original,
        });
      }
      const created = await api("/requests", { request_date: date, workout });
      if (date < today)
        await api("/requests/" + created.id + "/complete", {
          expected: created,
        });
      return created;
    }, "Workout saved.");
    if (r) close();
  }
  return (
    <div className="editor-grid">
      <div>
        {accepted && (
          <>
            <div className="prescription">
              <p className="eyebrow">THE PURPOSE</p>
              <p>{item.purpose}</p>
              <p className="multiline">{item.run_format}</p>
              {item.exercises?.length > 0 && (
                <ExerciseList exercises={item.exercises} />
              )}{" "}
              {item.fallback && (
                <details>
                  <summary>Fallback option</summary>
                  <p>{item.fallback}</p>
                </details>
              )}
            </div>
            <a
              className="ask-workout"
              href="#training-assistant"
              onClick={(e) => {
                e.preventDefault();
                document
                  .getElementById("training-assistant")
                  ?.scrollIntoView({ behavior: "smooth" });
              }}
            >
              Ask about this workout ↓
            </a>
            {!item.completed && !item.is_fixed && (
              <details>
                <summary>Request a custom workout revision</summary>
                <Field title="What would you like to change?">
                  <textarea
                    value={revision}
                    onChange={(e) => setRevision(e.target.value)}
                  />
                </Field>
                <button
                  type="button"
                  disabled={!revision.trim()}
                  onClick={() =>
                    act(
                      () =>
                        api("/legacy/revise-workout", {
                          id: item.id,
                          feedback: revision,
                        }),
                      "Workout revision proposed. Review it in Plan.",
                    )
                  }
                >
                  Propose revision
                </button>
              </details>
            )}
          </>
        )}
        {!item.completed && (
          <details open={!accepted}>
            <summary>Edit workout</summary>
            <form onSubmit={save}>
              <div className="form-grid">
                <Field
                  title="Scheduled date"
                  type="date"
                  required
                  value={date}
                  onChange={(e) => setDate(e.target.value)}
                />
                {accepted && (
                  <Field
                    title="Workout name"
                    required
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                  />
                )}
                <WorkoutFields value={workout} onChange={setWorkout} />
                {accepted && (
                  <Field
                    title="Planned duration · minutes"
                    type="number"
                    min="0"
                    value={duration}
                    onChange={(e) => setDuration(e.target.value)}
                  />
                )}
              </div>
              {accepted &&
                (item.type === "run" ||
                  item.workout?.activity_type === "run") && (
                  <Field title="Run details">
                    <textarea
                      value={run}
                      onChange={(e) => setRun(e.target.value)}
                    />
                  </Field>
                )}
              {accepted &&
                ["strength", "hyrox", "mixed", "prehab"].includes(
                  item.type,
                ) && (
                  <ExerciseEditor value={exercises} onChange={setExercises} />
                )}
              <div className="actions">
                <button className="primary">Save workout</button>
                {(existing || accepted) && (
                  <button
                    type="button"
                    className="danger"
                    onClick={async () => {
                      if (!confirm("Delete this workout?")) return;
                      const r = await act(
                        () =>
                          api(
                            (accepted ? "/workouts/" : "/requests/") +
                              item.id +
                              "/delete",
                            accepted ? {} : { expected: original },
                          ),
                        "Workout deleted.",
                      );
                      if (r) close();
                    }}
                  >
                    Delete workout
                  </button>
                )}
              </div>
            </form>
          </details>
        )}
        {item.completed && existing && (
          <button
            onClick={() =>
              act(
                () => api("/requests/" + item.id + "/undo", {}),
                "Completion undone.",
              )
            }
          >
            Undo completion
          </button>
        )}
      </div>
      {(existing || accepted) && (
        <Feedback item={item} original={original} act={act} />
      )}
    </div>
  );
}
function ExerciseEditor({ value, onChange }) {
  return (
    <div>
      <h3>Exercises</h3>
      {value.map((x, i) => (
        <div className="exercise-row" key={i}>
          {["name", "sets", "reps"].map((k) => (
            <Field
              key={k}
              title={label(k)}
              value={x[k] ?? ""}
              onChange={(e) =>
                onChange(
                  value.map((v, j) =>
                    j === i
                      ? {
                          ...v,
                          [k]:
                            k === "sets"
                              ? number(e.target.value)
                              : e.target.value,
                        }
                      : v,
                  ),
                )
              }
            />
          ))}
          <button
            type="button"
            aria-label="Remove exercise"
            onClick={() => onChange(value.filter((_, j) => j !== i))}
          >
            ×
          </button>
        </div>
      ))}
      <button
        type="button"
        onClick={() => onChange([...value, { name: "", sets: null, reps: "" }])}
      >
        ＋ Add exercise
      </button>
    </div>
  );
}
function Feedback({ item, original, act }) {
  const accepted = item.kind === "accepted";
  const [v, setV] = useState({
    ...item.outcome,
    status: item.outcome?.status || "completed",
    actual_date: item.outcome?.actual_date || item.date,
  });
  const set = (k, x) => setV({ ...v, [k]: x });
  const performed = v.status !== "skipped";
  return (
    <form
      className="feedback"
      onSubmit={(e) => {
        e.preventDefault();
        act(
          () =>
            api(
              (accepted ? "/workouts/" : "/requests/") +
                item.id +
                (accepted ? "/outcome" : "/complete"),
              accepted
                ? {
                    status: v.status,
                    actual_date: performed ? v.actual_date : null,
                    actual_duration_min: performed
                      ? (v.actual_duration_min ?? null)
                      : null,
                    actual_distance_km: performed
                      ? (v.actual_distance_km ?? null)
                      : null,
                    actual_interval_details: performed
                      ? v.actual_interval_details || null
                      : null,
                    difficulty: performed ? v.difficulty || null : null,
                    feeling: performed ? v.feeling || null : null,
                    weak_reasons: performed ? v.weak_reasons || [] : [],
                    notes: v.notes || null,
                    change_reason: v.change_reason || null,
                    replacement_description: v.replacement_description || null,
                  }
                : {
                    expected: original,
                    actual_duration_min: v.actual_duration_min ?? null,
                    actual_distance_km: v.actual_distance_km ?? null,
                    actual_difficulty: v.difficulty || null,
                    actual_interval_details: v.actual_interval_details || null,
                  },
            ),
          "Workout feedback saved.",
        );
      }}
    >
      <span className="eyebrow">CHECK IN WITH YOURSELF</span>
      <h3>How did it go?</h3>
      {accepted && (
        <Select
          title="Outcome"
          empty={false}
          value={v.status}
          options={["completed", "modified", "skipped"]}
          onChange={(x) => set("status", x)}
        />
      )}{" "}
      {performed && (
        <>
          {accepted && (
            <Select
              title="How did it feel?"
              value={v.feeling}
              options={["strong", "neutral", "weak"]}
              onChange={(x) => set("feeling", x)}
            />
          )}{" "}
          {v.feeling === "weak" && (
            <Checks
              title="Why did it feel weak?"
              value={v.weak_reasons || []}
              options={["sore_muscles", "pace_too_hard", "low_energy", "other"]}
              onChange={(x) => set("weak_reasons", x)}
            />
          )}
          <Select
            title="Compared with the plan"
            value={v.difficulty}
            options={["easier", "as_expected", "harder"]}
            onChange={(x) => set("difficulty", x)}
          />
          <details>
            <summary>Actual details (optional)</summary>
            {accepted && (
              <Field
                title="Actual date"
                type="date"
                max={today}
                value={v.actual_date}
                onChange={(e) => set("actual_date", e.target.value)}
              />
            )}
            <Field
              title="Elapsed minutes"
              type="number"
              min="0"
              step="1"
              value={v.actual_duration_min ?? ""}
              onChange={(e) =>
                set("actual_duration_min", number(e.target.value))
              }
            />
            <Field
              title="Actual distance · km"
              type="number"
              min="0.01"
              step="any"
              value={v.actual_distance_km ?? ""}
              onChange={(e) =>
                set("actual_distance_km", number(e.target.value))
              }
            />
            <Field title="Intervals or pace details">
              <textarea
                value={v.actual_interval_details || ""}
                onChange={(e) => set("actual_interval_details", e.target.value)}
              />
            </Field>
          </details>
        </>
      )}
      {v.status === "modified" && (
        <Field
          title="What changed?"
          value={v.replacement_description || ""}
          onChange={(e) => set("replacement_description", e.target.value)}
        />
      )}{" "}
      {v.status === "skipped" && (
        <Field
          title="Reason (optional)"
          value={v.change_reason || ""}
          onChange={(e) => set("change_reason", e.target.value)}
        />
      )}{" "}
      {accepted && (
        <Field title="Workout note">
          <textarea
            value={v.notes || ""}
            onChange={(e) => set("notes", e.target.value)}
          />
        </Field>
      )}
      <button className="primary" disabled={item.date > today}>
        Save {accepted ? "feedback" : "completion"}
      </button>
      {item.date > today && (
        <p className="hint">
          Record your result on or after the scheduled date.
        </p>
      )}
    </form>
  );
}
function Checks({ title, options, value, onChange }) {
  return (
    <fieldset className="checks">
      <legend>{title}</legend>
      {options.map((o) => (
        <label key={o}>
          <input
            type="checkbox"
            checked={value.includes(o)}
            onChange={(e) =>
              onChange(
                e.target.checked ? [...value, o] : value.filter((v) => v !== o),
              )
            }
          />
          {label(o)}
        </label>
      ))}
    </fieldset>
  );
}
function Recovery({ act }) {
  const [feeling, setFeeling] = useState(""),
    [reasons, setReasons] = useState([]),
    [notes, setNotes] = useState("");
  return (
    <Section title="A moment to check in" subtitle="How are you feeling today?">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          act(
            () => api("/recovery", { feeling, reasons, notes }),
            "Recovery check-in saved.",
          );
        }}
      >
        <div className="choice-row">
          {["great", "neutral", "low"].map((f, i) => (
            <button
              type="button"
              key={f}
              aria-pressed={feeling === f}
              className={feeling === f ? "chosen" : ""}
              onClick={() => setFeeling(f)}
            >
              <span>{["☀", "◐", "☁"][i]}</span>
              {label(f)}
            </button>
          ))}
        </div>
        {feeling === "low" && (
          <Checks
            title="What is affecting you?"
            value={reasons}
            onChange={setReasons}
            options={[
              "poor_sleep",
              "low_energy",
              "soreness",
              "injury",
              "other",
            ]}
          />
        )}
        <Field title="A note for yourself (optional)">
          <textarea
            rows="2"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
          />
        </Field>
        <button disabled={!feeling}>Save check-in</button>
        <p className="hint">Self-reported context for your next plan.</p>
      </form>
    </Section>
  );
}
function Profile({ data, week, act }) {
  const [p, setP] = useState(data.profile.profile);
  const set = (k, v) => setP({ ...p, [k]: v });
  const [finish, setFinish] = useState(
    p.running_benchmark
      ? `${Math.floor(p.running_benchmark.elapsed_seconds / 60)}:${String(p.running_benchmark.elapsed_seconds % 60).padStart(2, "0")}`
      : "",
  );
  const nested = (k, field, value) =>
    set(k, { ...(p[k] || {}), [field]: value });
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        act(() => {
          let profile = { ...p };
          if (profile.running_benchmark) {
            const parts = finish.split(":");
            if (
              parts.length < 2 ||
              parts.length > 3 ||
              parts.some((v) => !/^\d+$/.test(v)) ||
              parts.slice(1).some((v) => Number(v) >= 60)
            )
              throw Error("Use MM:SS or HH:MM:SS for your finish time.");
            profile.running_benchmark = {
              ...profile.running_benchmark,
              elapsed_seconds: parts.reduce((a, b) => a * 60 + Number(b), 0),
            };
          }
          return api("/profile", {
            profile,
            revision: data.profile.revision,
            week,
          });
        }, "Profile and recurring commitments saved.");
      }}
    >
      <Section
        title="Your running baseline"
        subtitle="Recent experience gives your plan a useful starting point. Leave unknown values empty."
      >
        <div className="form-grid">
          <Field
            title="Average weekly mileage · last 3 weeks"
            type="number"
            min="0"
            step="any"
            value={p.mileage?.average_km_per_week ?? ""}
            onChange={(e) =>
              set(
                "mileage",
                e.target.value === ""
                  ? null
                  : {
                      ...p.mileage,
                      average_km_per_week: Number(e.target.value),
                      period_end: p.mileage?.period_end || today,
                    },
              )
            }
          />
          <Field
            title="Mileage period ending"
            disabled={!p.mileage}
            type="date"
            max={today}
            value={p.mileage?.period_end || today}
            onChange={(e) => nested("mileage", "period_end", e.target.value)}
          />
          <Field
            title="Longest recent run · km"
            type="number"
            min="0.1"
            step="any"
            value={p.longest_run?.distance_km ?? ""}
            onChange={(e) =>
              set(
                "longest_run",
                e.target.value === ""
                  ? null
                  : {
                      ...p.longest_run,
                      distance_km: Number(e.target.value),
                      performed_on: p.longest_run?.performed_on || today,
                    },
              )
            }
          />
          <Field
            title="Longest run date"
            disabled={!p.longest_run}
            type="date"
            max={today}
            value={p.longest_run?.performed_on || today}
            onChange={(e) =>
              nested("longest_run", "performed_on", e.target.value)
            }
          />
        </div>
      </Section>
      <Section
        title="Your running best"
        subtitle="A saved result helps put pace into context."
      >
        <div className="form-grid three">
          <Select
            title="Distance"
            value={p.running_benchmark?.distance}
            options={["5k", "10k", "half_marathon", "marathon"]}
            onChange={(v) =>
              set(
                "running_benchmark",
                v
                  ? {
                      ...p.running_benchmark,
                      distance: v,
                      kind: "actual",
                      as_of: p.running_benchmark?.as_of || today,
                    }
                  : null,
              )
            }
          />
          <Field
            title="Finish time · MM:SS or HH:MM:SS"
            placeholder="25:30"
            value={finish}
            onChange={(e) => setFinish(e.target.value)}
          />
          <Field
            title="Result date"
            disabled={!p.running_benchmark}
            type="date"
            max={today}
            value={p.running_benchmark?.as_of || today}
            onChange={(e) =>
              nested("running_benchmark", "as_of", e.target.value)
            }
          />
        </div>
      </Section>
      <Section
        title="Life belongs in your plan"
        subtitle="Save recurring classes and commitments so training can fit around them."
        action={
          <button
            type="button"
            onClick={() =>
              set("commitments", [
                ...p.commitments,
                {
                  id: crypto.randomUUID(),
                  name: "",
                  weekday: 0,
                  workout: {
                    activity_type: "other",
                    description: "",
                    intensity: "moderate",
                  },
                  starts_on: today,
                  ends_on: null,
                },
              ])
            }
          >
            ＋ Add commitment
          </button>
        }
      >
        {p.commitments.length === 0 && (
          <p className="empty">
            No recurring commitments yet. Keep your schedule open, or add
            something you do each week.
          </p>
        )}
        {p.commitments.map((c, i) => (
          <div className="commitment" key={c.id}>
            <div className="section-head">
              <h3>{c.name || "New commitment"}</h3>
              <button
                type="button"
                className="danger"
                onClick={() =>
                  set(
                    "commitments",
                    p.commitments.filter((_, j) => i !== j),
                  )
                }
              >
                Remove
              </button>
            </div>
            <Commitment
              value={c}
              onChange={(v) =>
                set(
                  "commitments",
                  p.commitments.map((x, j) => (i === j ? v : x)),
                )
              }
            />
          </div>
        ))}
      </Section>
      <button className="primary large">Save profile</button>
    </form>
  );
}
function Commitment({ value, onChange }) {
  const set = (k, v) => onChange({ ...value, [k]: v });
  return (
    <div className="form-grid">
      <Field
        title="Commitment name"
        required
        value={value.name}
        onChange={(e) =>
          onChange({
            ...value,
            name: e.target.value,
            workout:
              value.workout.activity_type === "other"
                ? { ...value.workout, description: e.target.value }
                : value.workout,
          })
        }
      />
      <Select
        title="Every"
        empty={false}
        value={value.weekday}
        options={DAYS.map((d, i) => [i, d])}
        onChange={(v) => set("weekday", Number(v))}
      />
      <WorkoutFields
        value={value.workout}
        onChange={(v) => set("workout", v)}
      />
      <Field
        title="Starts on"
        required
        type="date"
        value={value.starts_on}
        onChange={(e) => set("starts_on", e.target.value)}
      />
      <Field
        title="Ends on (optional)"
        type="date"
        value={value.ends_on || ""}
        onChange={(e) => set("ends_on", e.target.value || null)}
      />
    </div>
  );
}
function Plan({ data, week, act, go }) {
  const [step, setStep] = useState(data.configuration ? -1 : 0),
    [config, setConfig] = useState(
      data.configuration || {
        start_date: add(monday(today), day(today).getDay() === 1 ? 0 : 7),
        primary_goal: "running.performance",
        secondary_goal: null,
        rhythm: { run_days: null, strength_days: null },
        overrides: [],
      },
    ),
    [preview, setPreview] = useState(null),
    [plans, setPlans] = useState([]),
    [planError, setPlanError] = useState(""),
    [adjust, setAdjust] = useState(null),
    [rhythm, setRhythm] = useState({ run_days: null, strength_days: null }),
    [commitment, setCommitment] = useState(null),
    [dated, setDated] = useState([]);
  useEffect(() => {
    if (step === 2)
      Promise.all(
        Array.from({ length: 4 }, (_, i) =>
          api("/bootstrap?week=" + add(config.start_date, i * 7)),
        ),
      )
        .then((rows) => setDated(rows.flatMap((r) => r.requests)))
        .catch((e) => setPlanError(e.message));
  }, [step, config.start_date, data]);
  useEffect(() => {
    api("/plan/weeks?week=" + week)
      .then((r) => setPlans(r.plans || []))
      .catch((e) => setPlanError(e.message));
  }, [data.accepted?.id, week]);
  const previewPlan = async (changed) => {
    const configuration = changed
      ? {
          ...config,
          overrides: [
            ...(config.overrides || []).filter((v) => v.week_start !== changed),
            { week_start: changed, ...rhythm },
          ],
        }
      : config;
    const r = await act(() =>
      api("/plan/preview", { configuration, changed_week: changed || null }),
    );
    if (r) {
      setConfig(configuration);
      setPreview(r);
      setStep(3);
    }
  };
  return (
    <>
      <p className="plan-import-link">Have new Garmin activities? <button onClick={() => go("reports")}>Upload in Reports ↗</button></p>
      {planError && <p role="alert">{planError}</p>}
      {step === -1 ? (
        <>
          <Section
            title={data.goals[config.primary_goal]}
            subtitle="Your accepted four-week plan"
            action={
              <button
                className="primary"
                onClick={() => {
                  setPreview(null);
                  setStep(0);
                }}
              >
                Create a new plan
              </button>
            }
          >
            <PlanWeeks
              plans={plans}
              onAdjust={(d) => {
                setAdjust(d);
                setRhythm(
                  config.overrides?.find((v) => v.week_start === d) ||
                    config.rhythm,
                );
              }}
            />
            {adjust && (
              <div className="commitment">
                <h3>Adjust week of {fmt(adjust)}</h3>
                <Rhythm value={rhythm} onChange={setRhythm} />
                <div className="actions">
                  <button
                    className="primary"
                    onClick={() => previewPlan(adjust)}
                  >
                    Preview week changes
                  </button>
                  <button onClick={() => setAdjust(null)}>Cancel</button>
                </div>
              </div>
            )}
          </Section>
          <Assistant week={week} />
        </>
      ) : (
        <>
          <div className="stepper">
            {["Starting point", "Weekly rhythm", "Commitments", "Review"].map(
              (s, i) => (
                <button
                  key={s}
                  disabled={i > step}
                  className={step === i ? "current" : i < step ? "done" : ""}
                  onClick={() => setStep(i)}
                >
                  <span>{i < step ? "✓" : i + 1}</span>
                  {s}
                </button>
              ),
            )}
          </div>
          {step === 0 && (
            <Section
              title="Start with what you know"
              subtitle="Your profile provides the baseline. Choose when the next four weeks begin."
            >
              <div className="baseline-strip">
                <div>
                  <small>Weekly mileage</small>
                  <strong>
                    {data.profile.profile.mileage?.average_km_per_week ??
                      "Unknown"}{" "}
                    {data.profile.profile.mileage ? "km" : ""}
                  </strong>
                </div>
                <div>
                  <small>Longest recent run</small>
                  <strong>
                    {data.profile.profile.longest_run?.distance_km ?? "Unknown"}{" "}
                    {data.profile.profile.longest_run ? "km" : ""}
                  </strong>
                </div>
                <button onClick={() => go("profile")}>Edit profile ↗</button>
              </div>
              <Field
                title="Plan starts on · choose a Monday"
                required
                type="date"
                min={today}
                value={config.start_date}
                onChange={(e) =>
                  setConfig({
                    ...config,
                    start_date: e.target.value,
                    start_on: e.target.value,
                  })
                }
              />
              <button
                className="primary"
                disabled={
                  !config.start_date ||
                  day(config.start_date).getDay() !== 1 ||
                  config.start_date < today
                }
                onClick={() => setStep(1)}
              >
                Continue to weekly rhythm →
              </button>
            </Section>
          )}
          {step === 1 && (
            <Section
              title="Give your week a rhythm"
              subtitle="Choose your direction and the number of days you want to train."
            >
              <div className="form-grid">
                <Select
                  title="Primary goal"
                  empty={false}
                  value={config.primary_goal}
                  options={Object.entries(data.goals)}
                  onChange={(v) => setConfig({ ...config, primary_goal: v })}
                />
                <Select
                  title="Secondary goal (optional)"
                  value={config.secondary_goal}
                  options={Object.entries(data.goals).filter(
                    ([k]) => k !== config.primary_goal,
                  )}
                  onChange={(v) => setConfig({ ...config, secondary_goal: v })}
                />
              </div>
              <Rhythm
                value={config.rhythm}
                onChange={(v) => setConfig({ ...config, rhythm: v })}
              />
              <p className="hint">
                Unspecified uses Auto: your goal, saved commitments, and
                available days guide the schedule. Zero means none.
              </p>
              <button className="primary" onClick={() => setStep(2)}>
                Continue to commitments →
              </button>
            </Section>
          )}
          {step === 2 && (
            <Section
              title="Make space for real life"
              subtitle="Recurring commitments are already included. Add dated activities in Training or below."
            >
              <div className="commitment-list">
                {data.profile.profile.commitments.map((c) => (
                  <div key={c.id}>
                    <strong>{c.name}</strong>
                    <span>Every {DAYS[c.weekday]}</span>
                  </div>
                ))}
                {dated.map((r) => (
                  <div key={r.id}>
                    <strong>{sessionName(r)}</strong>
                    <span>{fmt(r.request_date)}</span>
                    <button
                      onClick={() =>
                        setCommitment({
                          ...r,
                          kind: "request",
                          date: r.request_date,
                          name: sessionName(r),
                        })
                      }
                    >
                      Edit
                    </button>
                  </div>
                ))}
              </div>
              <div className="actions">
                <button
                  onClick={() =>
                    setCommitment({ kind: "new", date: config.start_date })
                  }
                >
                  ＋ Add dated commitment
                </button>
                <button onClick={() => go("profile")}>
                  Manage recurring commitments
                </button>
              </div>
              {commitment && (
                <WorkoutEditor
                  key={commitment.id || commitment.date}
                  item={commitment}
                  data={{ ...data, requests: dated }}
                  week={monday(commitment.date)}
                  act={act}
                  close={() => setCommitment(null)}
                />
              )}
              <button className="primary large" onClick={() => previewPlan()}>
                Build my four-week preview →
              </button>
            </Section>
          )}
          {step === 3 && preview && (
            <Section
              title="Meet your next four weeks"
              subtitle="Review the proposed workouts. Your calendar changes only when you accept."
            >
              <PlanWeeks plans={preview.plans} />
              {preview.notes?.map((n, i) => (
                <p className="notice" key={i}>
                  {n}
                </p>
              ))}
              <details>
                <summary>Planning decisions</summary>
                <Details value={preview.schedule_selection_rationales} />
              </details>
              <div className="actions">
                <button
                  className="primary large"
                  onClick={async () => {
                    const r = await act(
                      () => api("/plan/accept", { preview_id: preview.id }),
                      "Your four-week plan is now accepted.",
                    );
                    if (r) {
                      setStep(-1);
                      setPreview(null);
                      api("/plan/weeks?week=" + config.start_date).then((x) =>
                        setPlans(x.plans),
                      );
                    }
                  }}
                >
                  Accept this plan
                </button>
                <button onClick={() => setStep(1)}>Change weekly rhythm</button>
              </div>
              <Assistant week={config.start_date} previewId={preview.id} />
            </Section>
          )}
          {step > 0 && (
            <button onClick={() => setStep(step - 1)}>← Back</button>
          )}
        </>
      )}
      <LegacyPlan data={data} week={week} act={act} />
      <HistoryOutlook week={week} act={act} />
    </>
  );
}
function PlanWeeks({ plans, onAdjust }) {
  return (
    <div className="plan-weeks">
      {plans.map((p, i) => (
        <article key={i} className="plan-week">
          <div className="section-head">
            <div>
              <span className="eyebrow">WEEK {i + 1}</span>
              <h3>{p?.week_start ? fmt(p.week_start) : "No saved week"}</h3>
            </div>
            {onAdjust && p && (
              <button onClick={() => onAdjust(p.week_start)}>Adjust</button>
            )}
          </div>
          {p?.sessions?.map((s, j) => (
            <details
              key={s.id || j}
              className={
                "plan-session " +
                (s.workout?.activity_type || s.type || "other")
              }
            >
              <summary>
                <small>
                  {s.date ? fmt(s.date, { weekday: "short" }) : s.day}
                </small>
                <strong>{sessionName(s)}</strong>
                <span>
                  {s.workout?.distance_km != null
                    ? s.workout.distance_km + " km"
                    : s.duration_min != null
                      ? s.duration_min + " min"
                      : ""}
                </span>
              </summary>
              <div className="plan-session-details">
                <p>{s.purpose}</p>
                <p className="multiline">{s.run_format}</p>
                {s.exercises?.length > 0 && (
                  <ExerciseList exercises={s.exercises} />
                )}
                <p>{s.fallback}</p>
                {s.outcome && <Details value={s.outcome} />}
              </div>
            </details>
          ))}
          {p?.rendered_markdown && (
            <button
              className="text-button"
              onClick={() => {
                const url = URL.createObjectURL(
                  new Blob([p.rendered_markdown], { type: "text/markdown" }),
                );
                const a = document.createElement("a");
                a.href = url;
                a.download = "runsage-" + p.week_start + ".md";
                a.click();
                URL.revokeObjectURL(url);
              }}
            >
              Download week ↓
            </button>
          )}
        </article>
      ))}
    </div>
  );
}
function LegacyPlan({ data, week, act }) {
  const [feedback, setFeedback] = useState("");
  return (
    <details className="panel">
      <summary>Additional planning controls</summary>
      <p className="hint">
        Review individual-week proposals and revisions separately from the
        four-week setup.
      </p>
      {data.draft && (
        <>
          <h3>Pending proposal</h3>
          <PlanWeeks plans={[data.draft]} />
          <div className="actions">
            <button
              className="primary"
              onClick={() =>
                act(
                  () => api("/plan/accept-draft", { id: data.draft.id }),
                  "Proposal accepted.",
                )
              }
            >
              Accept proposal
            </button>
            <button
              onClick={() =>
                act(
                  () => api("/plan/discard", { id: data.draft.id }),
                  "Proposal discarded.",
                )
              }
            >
              Discard proposal
            </button>
          </div>
        </>
      )}
      <Field title="Requested changes">
        <textarea
          value={feedback}
          onChange={(e) => setFeedback(e.target.value)}
        />
      </Field>
      <div className="actions">
        <button
          onClick={() =>
            act(
              () => api("/legacy/generate", { week }),
              "Weekly proposal created.",
            )
          }
        >
          Generate weekly proposal
        </button>
        {data.accepted && (
          <>
            <button
              disabled={!feedback.trim()}
              onClick={() =>
                act(
                  () =>
                    api("/legacy/revise", { id: data.accepted.id, feedback }),
                  "Revision proposed.",
                )
              }
            >
              Propose revision
            </button>
            <button
              className="danger"
              onClick={() =>
                confirm(
                  "Reset generated workouts for this week? Fixed workouts and completed history are preserved.",
                ) &&
                act(
                  () => api("/plan/clear", { id: data.accepted.id, week }),
                  "Week cleared.",
                )
              }
            >
              Reset generated week
            </button>
          </>
        )}
      </div>
    </details>
  );
}
function Assistant({
  week,
  selectedSession: workoutSession,
  workoutName,
  workoutDate,
  previewId,
}) {
  const [wholeWeek, setWholeWeek] = useState(false);
  const selectedSession = wholeWeek ? null : workoutSession;
  const [weekIndex, setWeekIndex] = useState(0);
  const [question, setQuestion] = useState(""),
    [messages, setMessages] = useState([]),
    [thread, setThread] = useState(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  useEffect(() => {
    setMessages([]);
    setThread(null);
    setError("");
  }, [week, selectedSession, previewId, weekIndex]);
  async function ask(q) {
    setBusy(true);
    setError("");
    try {
      const r = await api("/assistant", {
        week,
        question: q,
        thread_id: thread,
        selected_session_id: selectedSession || null,
        preview_id: previewId || null,
        week_index: weekIndex,
      });
      setMessages(r.messages);
      setThread(r.thread_id);
      setQuestion("");
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="assistant" id="training-assistant">
      <div className="section-head">
        <div>
          <span className="eyebrow">A LITTLE MORE UNDERSTANDING</span>
          <h3>
            Training assistant <span>✧</span>
          </h3>
          <p>Explore the purpose behind your workouts.</p>
        </div>
        {messages.length > 0 && (
          <button
            onClick={() => {
              setThread(null);
              setMessages([]);
            }}
          >
            New conversation
          </button>
        )}
      </div>
      <div className="assistant-context">
        <span>
          Asking about:{" "}
          <strong>
            {selectedSession
              ? `${workoutName || "Selected workout"}${workoutDate ? " · " + fmt(workoutDate, { weekday: "long" }) : ""}`
              : "This week"}
          </strong>
        </span>
        {workoutSession && (
          <button
            type="button"
            disabled={busy}
            onClick={() => setWholeWeek(!wholeWeek)}
          >
            {wholeWeek ? "Selected workout" : "This week"}
          </button>
        )}
      </div>
      {previewId && (
        <Select
          title="Ask about preview week"
          empty={false}
          value={weekIndex}
          options={[0, 1, 2, 3].map((i) => [i, "Week " + (i + 1)])}
          onChange={(v) => setWeekIndex(Number(v))}
        />
      )}
      <div className="messages" aria-live="polite">
        {messages.map((m, i) => (
          <article key={i} className={"message " + m.role}>
            {m.headline && <h4>{m.headline}</h4>}
            {m.content && <p className="multiline">{m.content}</p>}
            {m.sections?.map((s, j) => (
              <div key={j}>
                <h4>{s.heading}</h4>
                <p className="multiline">{s.content}</p>
              </div>
            ))}
            {m.limitations?.map((l, j) => (
              <p className="hint" key={j}>
                {l}
              </p>
            ))}
            {m.follow_up && <p>{m.follow_up}</p>}
            {m.evidence_trail && (
              <details>
                <summary>Why this plan? · Evidence and uncertainty</summary>
                <Details value={m.evidence_trail} />
              </details>
            )}
          </article>
        ))}
      </div>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      <button
        disabled={busy}
        className="question-chip"
        onClick={() =>
          ask(
            selectedSession
              ? "Explain this workout and its recorded purpose."
              : "Explain this week and how its workouts support my goals.",
          )
        }
      >
        {selectedSession ? "Explain this workout" : "Explain this week"} ↗
      </button>
      <form
        className="chat-input"
        onSubmit={(e) => {
          e.preventDefault();
          if (question.trim()) ask(question);
        }}
      >
        <input
          aria-label="Ask the training assistant"
          placeholder="Ask about your training…"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          disabled={busy}
        />
        <button className="primary" disabled={busy || !question.trim()}>
          {busy ? "Thinking…" : "Send ↗"}
        </button>
      </form>
    </section>
  );
}
function HistoryOutlook({ week, act }) {
  const [history, setHistory] = useState(null),
    [outlook, setOutlook] = useState(null),
    [error, setError] = useState("");
  async function load() {
    try {
      const [h, o] = await Promise.all([
        api("/plan/history?week=" + week),
        api("/outlook"),
      ]);
      setHistory(h);
      setOutlook(o);
    } catch (e) {
      setError(e.message);
    }
  }
  return (
    <details
      className="panel"
      onToggle={(e) => {
        if (e.currentTarget.open && history === null) load();
      }}
    >
      <summary>Plan history and running outlook</summary>
      {error && <p role="alert">{error}</p>}
      <h3>Saved versions</h3>
      {history?.map((p) => (
        <details key={p.id}>
          <summary>
            Version {p.version_number} · {label(p.status)}
          </summary>
          <PlanWeeks plans={[p]} />
        </details>
      ))}
      {history?.length === 0 && <p>No saved versions for this week.</p>}
      <h3>Running outlook</h3>
      {outlook ? <Details value={outlook} /> : <p>No saved running outlook.</p>}
      <button
        onClick={async () => {
          const r = await act(
            () => api("/outlook", { week }),
            "Running outlook created.",
          );
          if (r) setOutlook(r);
        }}
      >
        Create running outlook
      </button>
    </details>
  );
}
createRoot(document.getElementById("root")).render(<App />);
