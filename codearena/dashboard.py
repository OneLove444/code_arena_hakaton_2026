"""HTML report and a tiny local HTTP viewer."""

from __future__ import annotations

import json
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .ranking import PRESETS
from .registry import RunResult, to_jsonable


def _fmt_num(value: float | None, suffix: str = "") -> str:
    if value is None:
        return "—"
    if value == float("inf"):
        return "∞"
    if value >= 100:
        return f"{value:.0f}{suffix}"
    if value >= 10:
        return f"{value:.1f}{suffix}"
    return f"{value:.2f}{suffix}"


def render_console(result: RunResult) -> str:
    rows = []
    header = f"{'Решение':<22} {'Тесты':>10} {'Время':>12} {'Память':>12} {'Сложность':<12} {'Место':>6}"
    rows.append(header)
    rows.append("-" * len(header))
    for sol in result.solutions:
        place = str(sol.rank) if sol.rank is not None else "—"
        time_s = _fmt_num(sol.median_time_ms, " мс")
        mem_s = _fmt_num(sol.peak_memory_kb, " КБ")
        cx = sol.complexity or "—"
        rows.append(
            f"{sol.name:<22} {sol.tests_label:>10} {time_s:>12} {mem_s:>12} {cx:<12} {place:>6}"
        )
        if sol.counterexample:
            for line in sol.counterexample.format().splitlines():
                rows.append(f"  {line}")
        if sol.timeout:
            rows.append("  ⚠ решение превысило лимит времени (возможен бесконечный цикл)")
    rows.append("")
    rows.append(
        f"Веса: time={result.weights.get('time', 0):.2f}  "
        f"memory={result.weights.get('memory', 0):.2f}  "
        f"seed={result.seed}"
    )
    return "\n".join(rows)


HTML_TEMPLATE = """\
<!DOCTYPE html>
<html lang="ru">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>CodeArena — %%TASK%%</title>
  <script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
  <style>
    :root {{
      --bg: #12110f;
      --panel: #1c1a17;
      --ink: #f3eadc;
      --muted: #b3a894;
      --line: #3a342c;
      --accent: #e4572e;
      --accent-2: #f4c95d;
      --ok: #7dcfb6;
      --bad: #ef6f6c;
      --mono: "IBM Plex Mono", "Cascadia Code", ui-monospace, monospace;
      --sans: "Iowan Old Style", "Palatino Linotype", Palatino, Georgia, serif;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; background: var(--bg); color: var(--ink);
      font-family: var(--sans); line-height: 1.45;
    }}
    header {{
      padding: 28px 36px 12px; border-bottom: 1px solid var(--line);
      background:
        radial-gradient(1200px 240px at 10% -40%, #e4572e33, transparent),
        var(--panel);
    }}
    header h1 {{
      margin: 0; font-size: 28px; letter-spacing: 0.04em;
    }}
    header h1 span {{ color: var(--accent); }}
    .meta {{ color: var(--muted); font-family: var(--mono); font-size: 13px; margin-top: 8px; }}
    main {{ padding: 24px 36px 48px; display: grid; gap: 22px; }}
    .cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; }}
    .card {{
      background: var(--panel); border: 1px solid var(--line); padding: 14px 16px;
    }}
    .card .k {{ color: var(--muted); font-size: 12px; text-transform: uppercase; letter-spacing: 0.08em; }}
    .card .v {{ font-size: 22px; margin-top: 6px; }}
    table {{
      width: 100%; border-collapse: collapse; background: var(--panel);
      font-family: var(--mono); font-size: 14px;
    }}
    th, td {{ padding: 10px 12px; border-bottom: 1px solid var(--line); text-align: left; }}
    th {{ color: var(--muted); font-weight: 500; font-size: 12px; letter-spacing: 0.06em; }}
    tr.bad td {{ color: var(--bad); }}
    tr.ok td.rank {{ color: var(--accent-2); font-weight: 700; }}
    .controls {{ display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }}
    button {{
      background: transparent; color: var(--ink); border: 1px solid var(--line);
      padding: 8px 12px; font-family: var(--mono); cursor: pointer;
    }}
    button.active, button:hover {{ border-color: var(--accent); color: var(--accent-2); }}
    .charts {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }}
    .panel {{ background: var(--panel); border: 1px solid var(--line); padding: 16px; }}
    h2 {{ margin: 0 0 12px; font-size: 18px; }}
    pre {{
      white-space: pre-wrap; background: #141210; border: 1px solid var(--line);
      padding: 12px; font-family: var(--mono); font-size: 13px; color: var(--accent-2);
    }}
    .fail {{ border-color: #ef6f6c55; }}
    input[type=range] {{ width: 160px; }}
    @media (max-width: 900px) {{
      .charts {{ grid-template-columns: 1fr; }}
      main, header {{ padding-left: 16px; padding-right: 16px; }}
    }}
  </style>
</head>
<body>
  <header>
    <h1>Code<span>Arena</span> / %%TASK%%</h1>
    <div class="meta">%%TIMESTAMP%% · sizes=%%SIZES%% · seed=%%SEED%% · timeout=%%TIMEOUT%%s · repeats=%%REPEATS%%</div>
  </header>
  <main>
    <section class="cards" id="cards"></section>
    <section class="panel">
      <h2>Рейтинг</h2>
      <div class="controls">
        <button data-preset="speed">Скорость</button>
        <button data-preset="memory">Память</button>
        <button data-preset="balanced">Баланс</button>
        <button data-preset="default" class="active">По умолчанию</button>
        <label>time <input id="w-time" type="range" min="0" max="100" value="%%W_TIME%%"/></label>
        <label>memory <input id="w-mem" type="range" min="0" max="100" value="%%W_MEM%%"/></label>
      </div>
      <table>
        <thead>
          <tr>
            <th>Место</th><th>Решение</th><th>Тесты</th><th>Время</th>
            <th>Пиковая память</th><th>Сложность</th><th>Счёт</th>
          </tr>
        </thead>
        <tbody id="table"></tbody>
      </table>
    </section>
    <section class="charts">
      <div class="panel"><h2>Время от размера входа</h2><canvas id="chart-time"></canvas></div>
      <div class="panel"><h2>Память от размера входа</h2><canvas id="chart-mem"></canvas></div>
    </section>
    <section id="fails"></section>
  </main>
  <script>
    const DATA = %%PAYLOAD%%;
    const PRESETS = %%PRESETS%%;

    const palette = ["#e4572e","#f4c95d","#7dcfb6","#6b8fce","#c77dff","#f28482","#90be6d"];
    function color(i) {{ return palette[i % palette.length]; }}
    function fmt(v, s) {{
      if (v === null || v === undefined) return "—";
      if (!Number.isFinite(v)) return "∞";
      if (v >= 100) return v.toFixed(0) + s;
      if (v >= 10) return v.toFixed(1) + s;
      return v.toFixed(2) + s;
    }}
    function eligible(sols) {{ return sols.filter(s => s.eligible); }}
    function normalize(vals) {{
      const finite = vals.filter(Number.isFinite);
      if (!finite.length) return vals.map(() => 1);
      const lo = Math.min(...finite), hi = Math.max(...finite);
      if (Math.abs(hi - lo) < 1e-12) return vals.map(v => Number.isFinite(v) ? 0 : 1);
      return vals.map(v => Number.isFinite(v) ? (v - lo) / (hi - lo) : 1);
    }}
    function lastTime(s) {{
      const pts = (s.profile || []).filter(p => Number.isFinite(p.time_ms));
      return pts.length ? pts[pts.length - 1].time_ms : Infinity;
    }}
    function peakMem(s) {{
      const pts = (s.profile || []).filter(p => Number.isFinite(p.memory_kb));
      return pts.length ? Math.max(...pts.map(p => p.memory_kb)) : Infinity;
    }}
    function rerank(weights) {{
      const sols = DATA.solutions.map(s => ({{...s}}));
      const el = eligible(sols);
      const tN = normalize(el.map(lastTime));
      const mN = normalize(el.map(peakMem));
      el.forEach((s, i) => {{
        s.score = (weights.time || 0) * tN[i] + (weights.memory || 0) * mN[i];
      }});
      el.sort((a,b) => a.score - b.score).forEach((s, i) => s.rank = i + 1);
      sols.filter(s => !s.eligible).forEach(s => {{ s.rank = null; s.score = null; }});
      sols.sort((a,b) => {{
        if (a.rank === null && b.rank === null) return a.name.localeCompare(b.name);
        if (a.rank === null) return 1;
        if (b.rank === null) return -1;
        return a.rank - b.rank;
      }});
      return sols;
    }}
    function renderTable(sols) {{
      const body = document.getElementById("table");
      body.innerHTML = sols.map(s => `
        <tr class="${{s.eligible ? "ok" : "bad"}}">
          <td class="rank">${{s.rank ?? "—"}}</td>
          <td>${{s.name}}</td>
          <td>${{s.tests_label}}</td>
          <td>${{fmt(s.median_time_ms, " мс")}}</td>
          <td>${{fmt(s.peak_memory_kb, " КБ")}}</td>
          <td>${{s.complexity || "—"}}</td>
          <td>${{s.score === null || s.score === undefined ? "—" : s.score.toFixed(3)}}</td>
        </tr>`).join("");
      const ok = sols.filter(s => s.eligible).length;
      document.getElementById("cards").innerHTML = `
        <div class="card"><div class="k">Решений</div><div class="v">${{sols.length}}</div></div>
        <div class="card"><div class="k">Прошли все тесты</div><div class="v">${{ok}}</div></div>
        <div class="card"><div class="k">Лидер</div><div class="v">${{sols.find(s=>s.rank===1)?.name || "—"}}</div></div>
        <div class="card"><div class="k">Тестов на решение</div><div class="v">${{sols[0]?.total ?? 0}}</div></div>`;
    }}
    function renderFails(sols) {{
      const root = document.getElementById("fails");
      const failed = sols.filter(s => !s.eligible);
      root.innerHTML = failed.map(s => `
        <div class="panel fail">
          <h2>${{s.name}} — не в рейтинге</h2>
          <div class="meta">${{s.timeout ? "таймаут / возможный бесконечный цикл" : (s.error || "ошибка корректности")}}</div>
          ${{s.counterexample ? `<pre>${{s.counterexample.formatted}}</pre>` : ""}}
        </div>`).join("");
    }}
    let timeChart, memChart;
    function renderCharts() {{
      const labels = DATA.sizes.map(String);
      const mk = (id, key, label) => {{
        const ctx = document.getElementById(id);
        return new Chart(ctx, {{
          type: "line",
          data: {{
            labels,
            datasets: DATA.solutions.filter(s => s.eligible).map((s, i) => ({{
              label: s.name,
              data: DATA.sizes.map(n => {{
                const p = (s.profile || []).find(x => x.size === n);
                const v = p ? p[key] : null;
                return Number.isFinite(v) ? v : null;
              }}),
              borderColor: color(i),
              backgroundColor: color(i) + "33",
              tension: 0.2,
            }})),
          }},
          options: {{
            responsive: true,
            plugins: {{ legend: {{ labels: {{ color: "#f3eadc" }} }} }},
            scales: {{
              x: {{ ticks: {{ color: "#b3a894" }}, title: {{ display: true, text: "n", color: "#b3a894" }} }},
              y: {{ ticks: {{ color: "#b3a894" }}, title: {{ display: true, text: label, color: "#b3a894" }} }},
            }},
          }},
        }});
      }};
      timeChart = mk("chart-time", "time_ms", "мс");
      memChart = mk("chart-mem", "memory_kb", "КБ");
    }}
    function currentWeights() {{
      const t = Number(document.getElementById("w-time").value);
      const m = Number(document.getElementById("w-mem").value);
      const sum = t + m || 1;
      return {{ time: t / sum, memory: m / sum }};
    }}
    function apply(weights) {{
      const sols = rerank(weights);
      renderTable(sols);
      renderFails(sols);
    }}
    document.querySelectorAll("button[data-preset]").forEach(btn => {{
      btn.addEventListener("click", () => {{
        document.querySelectorAll("button[data-preset]").forEach(b => b.classList.remove("active"));
        btn.classList.add("active");
        const w = PRESETS[btn.dataset.preset];
        document.getElementById("w-time").value = Math.round((w.time || 0) * 100);
        document.getElementById("w-mem").value = Math.round((w.memory || 0) * 100);
        apply(w);
      }});
    }});
    document.getElementById("w-time").addEventListener("input", () => apply(currentWeights()));
    document.getElementById("w-mem").addEventListener("input", () => apply(currentWeights()));
    apply({{ time: %%W_TIME_F%%, memory: %%W_MEM_F%% }});
    renderCharts();
  </script>
</body>
</html>
"""


def render_html(result: RunResult) -> str:
    payload = json.dumps(to_jsonable(result), ensure_ascii=False)
    presets = json.dumps(PRESETS)
    w_time = int(round(result.weights.get("time", 0.7) * 100))
    w_mem = int(round(result.weights.get("memory", 0.3) * 100))
    html = HTML_TEMPLATE.replace("{{", "{").replace("}}", "}")
    replacements = {
        "%%TASK%%": result.task,
        "%%TIMESTAMP%%": result.timestamp,
        "%%SIZES%%": str(result.sizes),
        "%%SEED%%": str(result.seed),
        "%%TIMEOUT%%": str(result.timeout),
        "%%REPEATS%%": str(result.repeats),
        "%%PAYLOAD%%": payload,
        "%%PRESETS%%": presets,
        "%%W_TIME%%": str(w_time),
        "%%W_MEM%%": str(w_mem),
        "%%W_TIME_F%%": str(result.weights.get("time", 0.7)),
        "%%W_MEM_F%%": str(result.weights.get("memory", 0.3)),
    }
    for token, value in replacements.items():
        html = html.replace(token, value)
    return html


def save_html(result: RunResult, path: str | Path | None = None) -> Path:
    path = Path(path or f"reports/{result.task}.html")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_html(result), encoding="utf-8")
    return path


class _Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args: Any, html: str, **kwargs: Any) -> None:
        self._html = html
        super().__init__(*args, **kwargs)

    def do_GET(self) -> None:  # noqa: N802
        body = self._html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args: Any) -> None:
        return


def serve(result: RunResult, host: str = "127.0.0.1", port: int = 8000) -> None:
    html = render_html(result)
    handler = partial(_Handler, html=html)
    httpd = ThreadingHTTPServer((host, port), handler)
    print(f"CodeArena dashboard: http://{host}:{port}/  (Ctrl+C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        httpd.server_close()
