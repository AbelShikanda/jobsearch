/* Lightweight SVG charts. All values are real data supplied by API views. */
import { esc } from "./dom.js";

function safeValues(values) {
  return (Array.isArray(values) ? values : []).map((value) => {
    const number = Number(value);
    return Number.isFinite(number) ? number : 0;
  });
}

export function sparkline(values, { width = 150, height = 38, tone = "accent" } = {}) {
  const data = safeValues(values);
  if (!data.length) return "";
  const max = Math.max(...data, 1);
  const min = Math.min(...data, 0);
  const span = Math.max(max - min, 1);
  const step = data.length > 1 ? width / (data.length - 1) : width;
  const points = data.map((value, index) => {
    const x = index * step;
    const y = height - 3 - ((value - min) / span) * (height - 8);
    return [x, y];
  });
  const line = points.map(([x, y], index) =>
    `${index === 0 ? "M" : "L"}${x.toFixed(1)} ${y.toFixed(1)}`).join(" ");
  const area = `${line} L${width} ${height} L0 ${height} Z`;
  return `<svg class="lf-spark lf-spark--${esc(tone)}" viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" preserveAspectRatio="none" aria-hidden="true">
    <path class="lf-spark-area" d="${area}"></path>
    <path class="lf-spark-line" d="${line}" fill="none"></path>
    <circle class="lf-spark-dot" cx="${points[points.length - 1][0].toFixed(1)}" cy="${points[points.length - 1][1].toFixed(1)}" r="2.4"></circle>
  </svg>`;
}

export function lineChart({ labels = [], series = [], height = 280, className = "" } = {}) {
  const data = series.map((item) => ({ ...item, values: safeValues(item.values) }));
  const max = Math.max(1, ...data.flatMap((item) => item.values));
  const width = 760;
  const pad = { top: 18, right: 18, bottom: 30, left: 38 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;
  const count = Math.max(...data.map((item) => item.values.length), labels.length, 2);
  const xAt = (index) => pad.left + (count <= 1 ? 0 : (plotW * index) / (count - 1));
  const yAt = (value) => pad.top + plotH - (Number(value) / max) * plotH;
  const grid = [0, 0.25, 0.5, 0.75, 1].map((ratio) => {
    const y = pad.top + plotH * ratio;
    const label = Math.round(max * (1 - ratio));
    return `<line class="lf-chart-gridline" x1="${pad.left}" y1="${y}" x2="${width - pad.right}" y2="${y}"></line>
      <text class="lf-chart-axis" x="${pad.left - 8}" y="${y + 3.5}" text-anchor="end">${label}</text>`;
  }).join("");

  const paths = data.map((item) => {
    const path = item.values.map((value, index) =>
      `${index === 0 ? "M" : "L"}${xAt(index).toFixed(1)} ${yAt(value).toFixed(1)}`).join(" ");
    const dots = item.values.map((value, index) =>
      `<circle class="lf-chart-dot" cx="${xAt(index).toFixed(1)}" cy="${yAt(value).toFixed(1)}" r="2.6" fill="${esc(item.color || "var(--accent)")}">
        <title>${esc(item.label || item.key)}: ${esc(value)} (${esc(labels[index] || "")})</title>
      </circle>`).join("");
    return `<path class="lf-chart-line" d="${path}" fill="none" stroke="${esc(item.color || "var(--accent)")}"></path>${dots}`;
  }).join("");

  const labelStep = Math.max(1, Math.ceil(labels.length / 7));
  const xLabels = labels.map((label, index) => (
    index % labelStep === 0 || index === labels.length - 1
      ? `<text class="lf-chart-axis" x="${xAt(index).toFixed(1)}" y="${height - 9}" text-anchor="middle">${esc(label)}</text>`
      : ""
  )).join("");

  const legend = data.map((item) => (
    `<span class="lf-legend-item"><span class="lf-legend-dot" style="background:${esc(item.color || "var(--accent)")}"></span>${esc(item.label || item.key)}</span>`
  )).join("");

  return `
    <div class="lf-chart">
      <div class="lf-chart-legend">${legend}</div>
      <svg class="lf-line-chart ${esc(className)}" viewBox="0 0 ${width} ${height}" role="img" aria-label="Performance over time" preserveAspectRatio="xMidYMid meet">
        ${grid}${paths}${xLabels}
      </svg>
    </div>`;
}

export function donutChart(segments, { size = 190, thickness = 20, centerLabel = "leads" } = {}) {
  const data = (segments || []).map((segment) => ({
    ...segment,
    value: Math.max(0, Number(segment.value || segment.count || 0)),
  }));
  const total = data.reduce((sum, item) => sum + item.value, 0);
  const radius = (size - thickness) / 2;
  const circumference = 2 * Math.PI * radius;
  let offset = 0;
  const rings = data.map((item) => {
    const length = total ? (item.value / total) * circumference : 0;
    const dash = `${length} ${Math.max(0, circumference - length)}`;
    const ring = `<circle class="lf-donut-segment" data-segment="${esc(item.key || item.label)}"
      cx="${size / 2}" cy="${size / 2}" r="${radius}"
      fill="none" stroke="${esc(item.color || "var(--accent)")}" stroke-width="${thickness}"
      stroke-dasharray="${dash}" stroke-dashoffset="${-offset}"
      transform="rotate(-90 ${size / 2} ${size / 2})" tabindex="0" role="button">
      <title>${esc(item.label)}: ${esc(item.value)} (${esc(item.percent ?? 0)}%)</title>
    </circle>`;
    offset += length;
    return ring;
  }).join("");
  const legend = data.map((item) => (
    `<button type="button" class="lf-donut-legend" data-segment="${esc(item.key || item.label)}">
      <span class="lf-legend-dot" style="background:${esc(item.color || "var(--accent)")}"></span>
      <span class="lf-donut-legend-label">${esc(item.label)}</span>
      <strong>${esc(item.value)}</strong>
      <span class="lf-muted">${esc(item.percent ?? 0)}%</span>
    </button>`
  )).join("");
  return `
    <div class="lf-donut-wrap">
      <div class="lf-donut">
        <svg viewBox="0 0 ${size} ${size}" width="${size}" height="${size}" role="img" aria-label="Lead score distribution">
          <circle cx="${size / 2}" cy="${size / 2}" r="${radius}" fill="none" stroke="var(--surface-2)" stroke-width="${thickness}"></circle>
          ${rings}
        </svg>
        <div class="lf-donut-center"><strong>${esc(total)}</strong><span>${esc(centerLabel)}</span></div>
      </div>
      <div class="lf-donut-legend-list">${legend}</div>
    </div>`;
}

export function barRows(items, { max = null, clickable = false } = {}) {
  const rows = Array.isArray(items) ? items : [];
  const top = max || Math.max(1, ...rows.map((item) => Number(item.count || item.value || 0)));
  return rows.map((item) => {
    const value = Number(item.count || item.value || 0);
    const width = Math.max(2, Math.round((value / top) * 100));
    return `
      <${clickable ? "button type=\"button\"" : "div"} class="lf-bar-row${clickable ? " is-clickable" : ""}"
        ${clickable ? `data-value="${esc(item.value ?? item.stage ?? item.category ?? "")}"` : ""}>
        <span class="lf-bar-label">${esc(item.label || item.category || item.stage || "")}</span>
        <span class="lf-bar-track"><span class="lf-bar-fill" style="width:${width}%"></span></span>
        <span class="lf-bar-value">${esc(value)}${item.percent == null ? "" : ` <span class="lf-muted">${esc(item.percent)}%</span>`}</span>
      </${clickable ? "button" : "div"}>`;
  }).join("");
}
