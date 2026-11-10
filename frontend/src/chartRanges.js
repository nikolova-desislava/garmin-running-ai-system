// Display ranges only: never alter the recorded measurements or summary statistics.
const valid = (v) => typeof v === "number" && Number.isFinite(v) && v > 0;
function quantile(sorted, fraction, total) {
  let cumulative = 0;
  for (const entry of sorted) {
    cumulative += entry.weight;
    if (cumulative >= total * fraction) return entry.value;
  }
  return sorted.at(-1).value;
}

export function focusedRange(points, key) {
  const entries = points
    .flatMap((p, i) => {
      if (!valid(p[key])) return [];
      // Smart recording is irregular. Weight nearby time, never long recording gaps.
      const before = p.elapsed_s - points[i - 1]?.elapsed_s;
      const after = points[i + 1]?.elapsed_s - p.elapsed_s;
      const weight =
        ((before > 0 && before <= 60 ? before : 0) +
          (after > 0 && after <= 60 ? after : 0)) /
          2 || 1;
      return [{ value: p[key], weight }];
    })
    .sort((a, b) => a.value - b.value);
  if (!entries.length) return null;
  const total = entries.reduce((s, e) => s + e.weight, 0);
  const center = quantile(entries, 0.5, total);
  const deviations = entries
    .map((e) => ({ ...e, value: Math.abs(e.value - center) }))
    .sort((a, b) => a.value - b.value);
  const radius = Math.max(
    key === "pace_s_km" ? 30 : 10,
    3 * quantile(deviations, 0.5, total),
  );
  let low = Math.max(entries[0].value, center - radius);
  let high = Math.min(entries.at(-1).value, center + radius);
  const mass =
    entries.reduce(
      (s, e) => s + (e.value >= low && e.value <= high ? e.weight : 0),
      0,
    ) / total;
  // Keep genuinely varied/interval runs broad enough to include their main ranges.
  if (mass < 0.8) {
    low = quantile(entries, 0.05, total);
    high = quantile(entries, 0.95, total);
  }
  const minimumSpan = key === "pace_s_km" ? 60 : 20;
  const middle = (low + high) / 2;
  const half = Math.max(minimumSpan / 2, (high - low) / 2);
  const padding = key === "pace_s_km" ? 5 : 2;
  const step = key === "pace_s_km" ? 15 : 5;
  low = Math.max(step, Math.floor((middle - half - padding) / step) * step);
  high = Math.ceil((middle + half + padding) / step) * step;
  return { low, high };
}

export function rangeExcursions(points, key, axis, low, high) {
  const excursions = [];
  let current = null;
  points.forEach((p, index) => {
    const side =
      valid(p[key]) && p[axis] != null
        ? p[key] < low
          ? "low"
          : p[key] > high
            ? "high"
            : null
        : null;
    const gap = index && p.elapsed_s - points[index - 1].elapsed_s > 60;
    if (!side) {
      current = null;
      return;
    }
    if (!current || current.side !== side || gap) {
      current = { side, index, count: 1 };
      excursions.push(current);
    } else {
      current.count++;
      if (
        side === "low"
          ? p[key] < points[current.index][key]
          : p[key] > points[current.index][key]
      )
        current.index = index;
    }
  });
  return excursions;
}
