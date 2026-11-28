"""Single-file health dashboard for operators. Reads /v1/ops/health every 10 seconds. No external assets."""

OPS_PAGE = """<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>POPO 상태</title>
<style>
:root { --bg:#f6f7f9; --fg:#1d232b; --muted:#5b6573; --card:#ffffff; --line:#dfe3e8;
  --ok:#1f8a4c; --degraded:#b7791f; --unavailable:#c53030; }
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) { --bg:#12161c; --fg:#e6eaf0; --muted:#9aa5b1; --card:#1b212a; --line:#2d3642; } }
:root[data-theme="dark"] { --bg:#12161c; --fg:#e6eaf0; --muted:#9aa5b1; --card:#1b212a; --line:#2d3642; }
body { margin:0; background:var(--bg); color:var(--fg); font:15px/1.5 system-ui, sans-serif; }
main { max-width: 900px; margin: 0 auto; padding: 16px; }
h1 { font-size: 20px; margin: 8px 0 4px; }
.meta { color: var(--muted); font-size: 13px; margin-bottom: 16px; }
.overall { display:inline-block; padding: 4px 12px; border-radius: 999px; color:#fff; font-weight:600; }
.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 12px; margin-top: 12px; }
.card { background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 12px 14px; }
.card h2 { font-size: 15px; margin: 0 0 6px; display:flex; justify-content:space-between; align-items:center; }
.badge { font-size: 12px; padding: 2px 8px; border-radius: 999px; color:#fff; }
.reason { color: var(--muted); font-size: 13px; }
dl { display: grid; grid-template-columns: auto 1fr; gap: 2px 10px; margin: 8px 0 0; font-size: 13px; }
dt { color: var(--muted); } dd { margin: 0; word-break: break-all; }
.ok { background: var(--ok); } .degraded { background: var(--degraded); } .unavailable { background: var(--unavailable); }
.error { color: var(--unavailable); margin-top: 12px; }
</style>
</head>
<body>
<main>
  <h1>POPO 상태</h1>
  <div class="meta" id="meta">불러오는 중…</div>
  <span class="overall" id="overall">-</span>
  <div class="error" id="error"></div>
  <div class="grid" id="grid"></div>
</main>
<script>
(function () {
  var LABELS = {
    backend: "백엔드 (popo)", redis: "Redis", workers: "Redis 워커 (state / analytics)",
    popo_ai: "popo-ai 추론 서버", ai_link: "백엔드 ↔ popo-ai 연결",
    ais_subscription: "AISStream 구독", last_event: "최근 수신 이벤트",
    judgment_pipeline: "판정 파이프라인 (15분)"
  };
  var DETAIL_KEYS = {
    ais_subscription: ["status", "publish_errors"],
    last_event: ["age_seconds"],
    popo_ai: ["model", "warning_threshold_nll", "round_trip_ms", "tracked_vessels", "accepted_total", "rejected_total"],
    ai_link: ["counts", "ok_latency_ms_p95", "last_judgment_age_seconds"],
    workers: ["workers"],
    judgment_pipeline: ["counts", "ok_latency_ms_p50", "ok_latency_ms_p95", "last_computed_at_utc"]
  };
  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function fmt(v) {
    if (v === null || v === undefined) return "-";
    if (typeof v === "object") return esc(JSON.stringify(v));
    return esc(v);
  }
  function render(data) {
    var overall = document.getElementById("overall");
    overall.textContent = { ok: "정상", degraded: "주의", unavailable: "장애" }[data.overall] || data.overall;
    overall.className = "overall " + data.overall;
    document.getElementById("meta").textContent =
      "갱신 " + data.generated_at_utc + " · 백엔드 시작 " + data.backend_started_utc + " (UTC)";
    var html = "";
    Object.keys(data.components).forEach(function (key) {
      var c = data.components[key];
      var details = (DETAIL_KEYS[key] || []).map(function (k) {
        return "<dt>" + esc(k) + "</dt><dd>" + fmt(c[k]) + "</dd>";
      }).join("");
      html += '<section class="card"><h2>' + esc(LABELS[key] || key) +
        '<span class="badge ' + esc(c.state) + '">' + esc(c.state) + "</span></h2>" +
        '<div class="reason">' + esc(c.reason) + "</div>" +
        (details ? "<dl>" + details + "</dl>" : "") + "</section>";
    });
    document.getElementById("grid").innerHTML = html;
    document.getElementById("error").textContent = "";
  }
  function refresh() {
    fetch("/v1/ops/health", { cache: "no-store" })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
      .then(render)
      .catch(function (e) {
        document.getElementById("error").textContent = "상태를 가져오지 못했습니다: " + e.message;
        document.getElementById("overall").textContent = "확인 불가";
        document.getElementById("overall").className = "overall unavailable";
      });
  }
  refresh();
  setInterval(refresh, 10000);
})();
</script>
</body>
</html>
"""
