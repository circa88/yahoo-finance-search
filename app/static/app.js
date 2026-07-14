// Front-end logic for Yahoo Finance Search UI.

const $ = (sel) => document.querySelector(sel);

const statusEl = $("#status");
const compareStatusEl = $("#compare-status");
const quoteCard = $("#quote-card");
const chartPanel = $("#chart-panel");
const dashboardStatusEl = $("#dashboard-status");
const dashboardUpdatedEl = $("#dashboard-updated");
const dashboardRefreshBtn = $("#dashboard-refresh");
const marketGrid = $("#market-grid");

let chart = null;
let dashboardTimer = null;

function setStatus(msg, isError = false) {
  statusEl.textContent = msg;
  statusEl.classList.toggle("error", isError);
}
function setCompareStatus(msg, isError = false) {
  compareStatusEl.textContent = msg;
  compareStatusEl.classList.toggle("error", isError);
}
function setDashboardStatus(msg, isError = false) {
  dashboardStatusEl.textContent = msg;
  dashboardStatusEl.classList.toggle("error", isError);
}

function fmtNumber(value, opts = {}) {
  if (value == null || Number.isNaN(value)) return "—";
  return new Intl.NumberFormat("en-US", opts).format(value);
}
function fmtMoney(value, currency = "USD") {
  if (value == null || Number.isNaN(value)) return "—";
  try {
    return new Intl.NumberFormat("en-US", {
      style: "currency",
      currency,
      maximumFractionDigits: 2,
    }).format(value);
  } catch {
    return value.toFixed(2);
  }
}

/* ========== Dashboard ========== */

const FRIENDLY_NAMES = {
  "^GSPC": "S&P 500",
  "^DJI": "Dow Jones",
  "^IXIC": "Nasdaq Composite",
  "^RUT": "Russell 2000",
  "^VIX": "CBOE Volatility",
  "AAPL": "Apple Inc.",
  "NVDA": "NVIDIA Corp.",
  "BTC-USD": "Bitcoin / USD",
};

// Sort & filter the index tiles: move ^VIX to the end (it's not directional),
// then sort the rest by absolute % change (biggest movers first).
function orderIndexTiles(entries) {
  const isVol = (e) => e.symbol === "^VIX";
  const rest = entries.filter((e) => !isVol(e));
  const vol = entries.filter((e) => isVol(e));
  rest.sort((a, b) => Math.abs(b.change_pct ?? 0) - Math.abs(a.change_pct ?? 0));
  return [...rest, ...vol];
}

const REGIME_HINTS = {
  "Risk-on": "Low volatility · broad strength",
  Cautious:  "Mixed signals · reduced conviction",
  "Risk-off": "Elevated volatility · defensives favored",
  Stressed:  "High volatility · flight to safety",
};

const VR_FRIENDLY = {
  "^VIX": "VIX",
  "^VXN": "VXN",
  "^TNX": "10Y",
  "^TYX": "30Y",
  "DX-Y.NYB": "DXY",
  "GC=F": "Gold",
  "CL=F": "WTI Crude",
};

function fmtYield(value) {
  if (value == null || Number.isNaN(value)) return "—";
  return `${value.toFixed(2)}%`;
}

function renderBreadth(breadth) {
  const panel = document.getElementById("breadth-panel");
  if (!panel) return;
  const stats = panel.querySelectorAll(".breadth-stat");

  const apply = (key, val) => {
    const stat = panel.querySelector(`.breadth-stat[data-key="${key}"]`);
    if (!stat) return;
    const pctEl = stat.querySelector(".breadth-pct");
    const tagEl = stat.querySelector(".breadth-tag");
    stat.classList.remove("up", "down", "flat");
    if (key === "ad_line_proxy") {
      const v = val;
      pctEl.textContent = v > 0 ? `+${v}` : `${v}`;
      if (v > 5) stat.classList.add("up");
      else if (v < -5) stat.classList.add("down");
      else stat.classList.add("flat");
      const adSign = v > 0 ? "advancers" : v < 0 ? "decliners" : "balanced";
      tagEl.textContent = `${Math.abs(v)} ${adSign}`;
    } else {
      const pct = val?.pct_above;
      const tone = val?.tone ?? "flat";
      const sampled = val?.sampled ?? 0;
      pctEl.textContent = pct != null ? `${pct.toFixed(0)}%` : "—";
      stat.classList.add(tone);
      tagEl.textContent = val?.label ?? (pct != null ? "—" : "no data");
      if (pct != null) {
        tagEl.textContent += ` · ${sampled}`;
      }
    }
  };

  apply("breadth_50dma", breadth?.breadth_50dma);
  apply("breadth_200dma", breadth?.breadth_200dma);
  apply("ad_line_proxy", breadth?.ad_line_proxy);
}

function renderVolRates(volRates) {
  const grid = document.getElementById("vol-rates-grid");
  if (!grid) return;
  if (!volRates || volRates.length === 0) {
    grid.innerHTML = "";
    return;
  }
  grid.innerHTML = "";
  for (const v of volRates) {
    const dir = v.change_pct > 0 ? "up" : v.change_pct < 0 ? "down" : "flat";
    const sign = v.change_pct > 0 ? "+" : "";
    const pct = v.change_pct != null ? `${sign}${v.change_pct.toFixed(2)}%` : "—";
    const px =
      v.fmt === "yield"
        ? fmtYield(v.last_price)
        : fmtMoney(v.last_price, "USD");

    const tile = document.createElement("div");
    tile.className = "vr-tile";
    tile.innerHTML = `
      <span class="vr-name">${v.name}</span>
      <span class="vr-px">${px}</span>
      <span class="vr-pct ${dir}">${pct}</span>
      <canvas class="vr-spark"></canvas>
    `;
    grid.appendChild(tile);
    drawSparkline(tile.querySelector("canvas.vr-spark"), v.sparkline, { thin: true });
  }
}

function renderRegime(regime) {
  const badge = document.getElementById("regime-badge");
  if (!badge || !regime) return;
  const tone = regime.tone || "flat";
  badge.hidden = false;
  badge.classList.remove("up", "down", "flat");
  badge.classList.add(tone);
  badge.querySelector(".regime-label").textContent = regime.label;
  badge.querySelector(".regime-hint").textContent = REGIME_HINTS[regime.label] ?? "";
}

function renderSectors(sectors) {
  const grid = document.getElementById("sectors-grid");
  if (!grid) return;
  if (!sectors || sectors.length === 0) {
    grid.innerHTML = "";
    return;
  }
  grid.innerHTML = "";

  // Sort biggest movers first so the heat-map pops visually.
  const sorted = [...sectors].sort(
    (a, b) => Math.abs(b.change_pct ?? 0) - Math.abs(a.change_pct ?? 0)
  );

  for (const s of sorted) {
    const pct = s.change_pct;
    const dir = pct > 0 ? "up" : pct < 0 ? "down" : "flat";
    const abs = Math.abs(pct ?? 0);
    const strength =
      dir === "flat"
        ? "flat"
        : abs >= 1.5
          ? `${dir}-strong`
          : abs >= 0.5
            ? `${dir}-mid`
            : `${dir}-weak`;

    const sign = pct > 0 ? "+" : "";
    const pctText =
      pct == null || Number.isNaN(pct) ? "—" : `${sign}${pct.toFixed(2)}%`;

    const tile = document.createElement("div");
    tile.className = `sector-tile ${strength}`;
    tile.innerHTML = `
      <span class="sname">${s.name}</span>
      <span class="ssym">${s.symbol}</span>
      <span class="spct ${dir}">${pctText}</span>
    `;
    grid.appendChild(tile);
  }
}

function drawSparkline(canvas, points, opts = {}) {
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  // Match CSS width via parent so it stays sharp on hi-DPI
  const dpr = window.devicePixelRatio || 1;
  const cssW = canvas.clientWidth || canvas.parentElement.clientWidth || 240;
  const cssH = opts.thin ? 24 : 36;
  canvas.width = Math.round(cssW * dpr);
  canvas.height = Math.round(cssH * dpr);
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, cssW, cssH);

  if (!Array.isArray(points) || points.length < 2) return;

  const vals = points.filter((v) => v != null && !Number.isNaN(v));
  if (vals.length < 2) return;
  const min = Math.min(...vals);
  const max = Math.max(...vals);
  const span = max - min || 1;

  // Use original index for spacing so gaps from nulls are preserved.
  const stepX = cssW / (points.length - 1);
  const padY = 3;
  const usableH = cssH - padY * 2;

  const first = vals[0];
  const last = vals[vals.length - 1];
  const dirUp = last >= first;

  ctx.strokeStyle = dirUp ? "#22c55e" : "#ef4444";
  ctx.fillStyle = dirUp ? "rgba(34,197,94,0.15)" : "rgba(239,68,68,0.15)";
  ctx.lineWidth = opts.thin ? 1.25 : 1.5;
  ctx.lineJoin = "round";
  ctx.lineCap = "round";

  // Path
  ctx.beginPath();
  let started = false;
  for (let i = 0; i < points.length; i++) {
    const v = points[i];
    if (v == null) continue;
    const x = i * stepX;
    const y = padY + (1 - (v - min) / span) * usableH;
    if (!started) {
      ctx.moveTo(x, y);
      started = true;
    } else {
      ctx.lineTo(x, y);
    }
  }
  // Filled area under the line
  if (started) {
    const lastPathPtX = (() => {
      for (let i = points.length - 1; i >= 0; i--) {
        if (points[i] != null) return i * stepX;
      }
      return 0;
    })();
    const firstPathPtX = (() => {
      for (let i = 0; i < points.length; i++) {
        if (points[i] != null) return i * stepX;
      }
      return 0;
    })();
    ctx.lineTo(lastPathPtX, cssH);
    ctx.lineTo(firstPathPtX, cssH);
    ctx.closePath();
    ctx.fill();

    // Stroke just the visible polyline
    ctx.beginPath();
    let s = false;
    for (let i = 0; i < points.length; i++) {
      const v = points[i];
      if (v == null) continue;
      const x = i * stepX;
      const y = padY + (1 - (v - min) / span) * usableH;
      if (!s) { ctx.moveTo(x, y); s = true; }
      else ctx.lineTo(x, y);
    }
    ctx.stroke();
  }
}

function renderMarket(summary) {
  const entries = summary.entries || [];
  if (!entries.length) {
    setDashboardStatus("No market data available.", true);
    marketGrid.innerHTML = "";
    renderRegime(null);
    renderSectors([]);
    renderBreadth(null);
    renderVolRates([]);
    return;
  }
  setDashboardStatus("");
  marketGrid.innerHTML = "";

  // Breadth + vol/rates + regime + sectors all decorate the same panel.
  renderBreadth(summary.breadth);
  renderVolRates(summary.vol_rates || []);
  renderRegime(summary.regime);
  renderSectors(summary.sectors);

  // Sort index tiles: biggest movers on top, VIX stays at the end.
  const ordered = orderIndexTiles(entries);

  for (const e of ordered) {
    const dir = e.change_pct > 0 ? "up" : e.change_pct < 0 ? "down" : "flat";
    const sign = e.change_pct > 0 ? "+" : "";
    const pct = `${sign}${(e.change_pct ?? 0).toFixed(2)}%`;
    const tile = document.createElement("div");
    tile.className = `market-tile ${dir}`;
    tile.innerHTML = `
      <div class="sym">${e.symbol}</div>
      <div class="pct ${dir}">${pct}</div>
      <div class="name">${FRIENDLY_NAMES[e.symbol] ?? e.short_name ?? ""}</div>
      <div class="price">${fmtMoney(e.last_price, e.currency)}</div>
      <canvas class="spark"></canvas>
    `;
    marketGrid.appendChild(tile);
    const canvas = tile.querySelector("canvas.spark");
    drawSparkline(canvas, e.sparkline);
  }
}

async function refreshDashboard() {
  dashboardRefreshBtn.disabled = true;
  setDashboardStatus("Loading market status…");
  try {
    const res = await fetch("/api/market/summary");
    if (!res.ok) throw new Error((await res.json()).detail || "Market summary failed");
    const data = await res.json();
    renderMarket(data);
    dashboardUpdatedEl.textContent = `Updated ${new Date().toLocaleTimeString()}`;
  } catch (err) {
    setDashboardStatus(err.message || String(err), true);
  } finally {
    dashboardRefreshBtn.disabled = false;
  }
}

function startDashboardAutoRefresh() {
  if (dashboardTimer) clearInterval(dashboardTimer);
  dashboardTimer = setInterval(() => {
    if (!document.hidden) refreshDashboard();
  }, 60_000);
}

dashboardRefreshBtn?.addEventListener("click", refreshDashboard);
window.addEventListener("DOMContentLoaded", () => {
  refreshDashboard();
  startDashboardAutoRefresh();
});

function renderQuote(q) {
  $("#quote-name").textContent = `${q.symbol} — ${q.short_name ?? ""}`;
  $("#quote-price").textContent = fmtMoney(q.last_price, q.currency);

  const changeEl = $("#quote-change");
  const cls = q.change > 0 ? "up" : q.change < 0 ? "down" : "flat";
  changeEl.className = `change ${cls}`;
  const sign = q.change > 0 ? "+" : "";
  changeEl.textContent =
    `${sign}${fmtMoney(q.change, q.currency)} (${sign}${(q.change_pct ?? 0).toFixed(2)}%)`;

  const dl = $("#quote-details");
  dl.innerHTML = "";
  const rows = [
    ["Previous close", fmtMoney(q.previous_close, q.currency)],
    ["Day range", `${fmtMoney(q.day_low, q.currency)} – ${fmtMoney(q.day_high, q.currency)}`],
    ["52-week range", `${fmtMoney(q.year_low, q.currency)} – ${fmtMoney(q.year_high, q.currency)}`],
    ["Volume", fmtNumber(q.volume)],
    ["Market cap", q.market_cap ? fmtNumber(q.market_cap) : "—"],
    ["Exchange", q.exchange ?? "—"],
    ["Currency", q.currency],
  ];
  for (const [k, v] of rows) {
    dl.insertAdjacentHTML("beforeend", `<dt>${k}</dt><dd>${v}</dd>`);
  }
  quoteCard.classList.remove("hidden");
}

function renderChart(history) {
  const labels = history.points.map((p) => {
    const d = new Date(p.t);
    return history.interval.includes("d") || history.interval === "1wk" || history.interval === "1mo"
      ? d.toLocaleDateString()
      : d.toLocaleString();
  });
  const closes = history.points.map((p) => p.close);

  const ctx = document.getElementById("price-chart").getContext("2d");
  if (chart) chart.destroy();

  // Subtle purple gradient under the line
  const grad = ctx.createLinearGradient(0, 0, 0, 320);
  grad.addColorStop(0, "rgba(167, 139, 250, 0.18)");
  grad.addColorStop(1, "rgba(167, 139, 250, 0.00)");

  chart = new Chart(ctx, {
    type: "line",
    data: {
      labels,
      datasets: [
        {
          label: `${history.symbol} close`,
          data: closes,
          borderColor: "#a78bfa",
          backgroundColor: grad,
          borderWidth: 2,
          fill: true,
          tension: 0.25,
          pointRadius: 0,
          pointHoverRadius: 4,
          pointHoverBackgroundColor: "#a78bfa",
          pointHoverBorderColor: "#fff",
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { labels: { color: "#e8eaf0" } },
        tooltip: {
          mode: "index",
          intersect: false,
          backgroundColor: "#1b1e28",
          titleColor: "#e8eaf0",
          bodyColor: "#e8eaf0",
          borderColor: "#353a48",
          borderWidth: 1,
          padding: 10,
          displayColors: false,
        },
      },
      scales: {
        x: {
          ticks: { color: "#8b91a3", maxTicksLimit: 8 },
          grid: { color: "rgba(255, 255, 255, 0.04)" },
        },
        y: {
          ticks: { color: "#8b91a3" },
          grid: { color: "rgba(255, 255, 255, 0.04)" },
        },
      },
    },
  });
  chartPanel.classList.remove("hidden");
}

async function handleQuote(event) {
  event.preventDefault();
  const ticker = $("#ticker").value.trim();
  const period = $("#period").value;
  if (!ticker) return;
  setStatus(`Looking up ${ticker.toUpperCase()}…`);
  quoteCard.classList.add("hidden");
  chartPanel.classList.add("hidden");

  try {
    const [quoteRes, historyRes] = await Promise.all([
      fetch(`/api/quote/${encodeURIComponent(ticker)}`),
      fetch(`/api/history/${encodeURIComponent(ticker)}?period=${period}&interval=1d`),
    ]);
    if (!quoteRes.ok) throw new Error((await quoteRes.json()).detail || "Quote failed");
    if (!historyRes.ok) throw new Error((await historyRes.json()).detail || "History failed");

    const quote = await quoteRes.json();
    const history = await historyRes.json();
    renderQuote(quote);
    renderChart(history);
    setStatus(`Loaded ${quote.symbol}.`);
  } catch (err) {
    setStatus(err.message || String(err), true);
  }
}

async function handleCompare(event) {
  event.preventDefault();
  const raw = $("#compare-input").value.trim();
  if (!raw) return;
  const symbols = raw
    .split(/[\s,]+/)
    .map((s) => s.trim())
    .filter(Boolean);
  if (symbols.length === 0) return;
  if (symbols.length > 10) {
    setCompareStatus("Limit is 10 symbols per comparison.", true);
    return;
  }
  setCompareStatus(`Comparing ${symbols.length} symbols…`);
  $("#compare-results").innerHTML = "";

  try {
    const res = await fetch(`/api/compare?symbols=${encodeURIComponent(symbols.join(","))}`);
    if (!res.ok) throw new Error((await res.json()).detail || "Compare failed");
    const data = await res.json();
    if (!data.quotes || data.quotes.length === 0) {
      setCompareStatus("No valid tickers in that list.", true);
      return;
    }
    setCompareStatus(`Showing ${data.quotes.length} ticker${data.quotes.length === 1 ? "" : "s"}.`);
    const grid = $("#compare-results");
    for (const q of data.quotes) {
      const cls = q.change > 0 ? "up" : q.change < 0 ? "down" : "flat";
      const sign = q.change > 0 ? "+" : "";
      const card = document.createElement("div");
      card.className = "compare-card";
      card.innerHTML = `
        <h3>${q.symbol}</h3>
        <div class="small">${q.short_name ?? ""}</div>
        <div class="quote-row" style="margin-top:0.4rem">
          <span class="price" style="font-size:1.25rem">${fmtMoney(q.last_price, q.currency)}</span>
          <span class="change ${cls}">${sign}${(q.change_pct ?? 0).toFixed(2)}%</span>
        </div>
        <div class="small">Vol: ${fmtNumber(q.volume)} · MCap: ${q.market_cap ? fmtNumber(q.market_cap) : "—"}</div>
      `;
      grid.appendChild(card);
    }
  } catch (err) {
    setCompareStatus(err.message || String(err), true);
  }
}

document.getElementById("quote-form").addEventListener("submit", handleQuote);
document.getElementById("compare-form").addEventListener("submit", handleCompare);
