import os
import sqlite3
import time
from datetime import datetime
from flask import Flask, request, jsonify, render_template_string
import requests

app = Flask(__name__)
DB_PATH = os.environ.get("DB_PATH", "monitors.db")


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS monitors (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                url TEXT NOT NULL,
                method TEXT NOT NULL DEFAULT 'GET',
                interval_minutes INTEGER NOT NULL DEFAULT 5,
                last_checked_at INTEGER DEFAULT 0,
                last_checked_label TEXT DEFAULT 'لم يُفحص بعد',
                last_status TEXT DEFAULT 'PENDING',
                last_code INTEGER DEFAULT 0,
                latency_ms INTEGER DEFAULT 0,
                is_active INTEGER NOT NULL DEFAULT 1
            )
        """)
        conn.commit()


def normalize_url(raw_url: str) -> str:
    url = raw_url.strip()
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    return url


def ping_monitor(row):
    now_ts = int(time.time())
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    method = (row["method"] or "GET").upper()
    start = time.perf_counter()

    try:
        resp = requests.request(method, row["url"], timeout=12)
        elapsed_ms = int((time.perf_counter() - start) * 1000)
        is_up = 200 <= resp.status_code < 400
        status = "UP" if is_up else "DOWN"
        code = resp.status_code
    except requests.RequestException:
        elapsed_ms = int((time.perf_counter() - start) * 1000)
        status = "DOWN"
        code = 0

    with get_db() as conn:
        conn.execute("""
            UPDATE monitors
            SET last_checked_at = ?,
                last_checked_label = ?,
                last_status = ?,
                last_code = ?,
                latency_ms = ?
            WHERE id = ?
        """, (now_ts, now_str, status, code, elapsed_ms, row["id"]))
        conn.commit()


def run_due_checks(force_all: bool = False):
    now_ts = int(time.time())
    checked_count = 0
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM monitors WHERE is_active = 1").fetchall()

    for row in rows:
        interval_sec = max(1, int(row["interval_minutes"])) * 60
        if force_all or (now_ts - int(row["last_checked_at"] or 0)) >= interval_sec:
            ping_monitor(row)
            checked_count += 1
    return checked_count


HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>مراقب الروابط | Uptime Pulse</title>
  <style>
    :root {
      --bg: #070b14;
      --panel: #0e1526;
      --panel-2: #131c31;
      --border: #1e2b47;
      --text: #e6edf7;
      --muted: #8fa1c2;
      --accent: #00e5a8;
      --accent-2: #00b8ff;
      --danger: #ff4d6d;
      --warn: #ffb703;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: system-ui, -apple-system, "Segoe UI", Tahoma, sans-serif;
      background: radial-gradient(circle at top right, #10203d 0%, var(--bg) 55%);
      color: var(--text);
      min-height: 100vh;
      padding: 20px;
    }
    .container {
      max-width: 980px;
      margin: 0 auto;
    }
    header {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      margin-bottom: 20px;
      padding: 16px 20px;
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 14px;
    }
    .brand {
      display: flex;
      align-items: center;
      gap: 10px;
      font-size: 1.2rem;
      font-weight: 700;
    }
    .dot {
      width: 11px;
      height: 11px;
      border-radius: 50%;
      background: var(--accent);
      box-shadow: 0 0 12px var(--accent);
    }
    .actions {
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
    }
    button, input, select {
      font-family: inherit;
      border-radius: 10px;
      border: 1px solid var(--border);
      background: var(--panel-2);
      color: var(--text);
      padding: 10px 14px;
      font-size: 0.92rem;
    }
    button {
      cursor: pointer;
      font-weight: 600;
      transition: 0.15s ease;
    }
    button:hover { border-color: var(--accent-2); }
    .btn-primary {
      background: linear-gradient(135deg, var(--accent), var(--accent-2));
      color: #041018;
      border: none;
    }
    .btn-danger {
      background: rgba(255, 77, 109, 0.14);
      border-color: rgba(255, 77, 109, 0.45);
      color: #ff859b;
      padding: 7px 11px;
      font-size: 0.82rem;
    }
    .btn-ghost {
      background: var(--panel-2);
      padding: 7px 11px;
      font-size: 0.82rem;
    }
    .card {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 18px;
      margin-bottom: 18px;
    }
    .form-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
      gap: 10px;
      align-items: end;
    }
    label {
      display: block;
      font-size: 0.8rem;
      color: var(--muted);
      margin-bottom: 6px;
    }
    .list {
      display: grid;
      gap: 12px;
    }
    .monitor-item {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 14px;
      padding: 15px 16px;
      background: var(--panel-2);
      border: 1px solid var(--border);
      border-radius: 12px;
    }
    .monitor-main { min-width: 240px; flex: 1; }
    .monitor-title {
      display: flex;
      align-items: center;
      gap: 8px;
      font-weight: 700;
      font-size: 1rem;
    }
    .badge {
      padding: 3px 9px;
      border-radius: 999px;
      font-size: 0.75rem;
      font-weight: 700;
    }
    .UP { background: rgba(0, 229, 168, 0.16); color: var(--accent); }
    .DOWN { background: rgba(255, 77, 109, 0.18); color: #ff7b93; }
    .PENDING { background: rgba(255, 183, 3, 0.16); color: var(--warn); }
    .url-text {
      color: var(--accent-2);
      font-size: 0.85rem;
      word-break: break-all;
      margin-top: 4px;
    }
    .meta {
      display: flex;
      flex-wrap: wrap;
      gap: 12px;
      font-size: 0.8rem;
      color: var(--muted);
      margin-top: 8px;
    }
    .item-actions {
      display: flex;
      gap: 8px;
      align-items: center;
    }
    .hint {
      font-size: 0.82rem;
      color: var(--muted);
      margin-top: 10px;
      line-height: 1.6;
    }
    code {
      background: #070b14;
      padding: 2px 6px;
      border-radius: 6px;
      color: var(--accent);
    }
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div class="brand">
        <span class="dot"></span>
        <span>مراقب الروابط الدوري</span>
      </div>
      <div class="actions">
        <button class="btn-ghost" onclick="runTick(true)">فحص الكل الآن</button>
        <button class="btn-ghost" onclick="loadMonitors()">تحديث القائمة</button>
      </div>
    </header>

    <div class="card">
      <form id="addForm" class="form-grid">
        <div>
          <label for="name">اسم الرابط</label>
          <input id="name" name="name" type="text" placeholder="مثال: البوت الرئيسي" required />
        </div>
        <div>
          <label for="url">الرابط المستهدف</label>
          <input id="url" name="url" type="text" placeholder="https://example.com" required />
        </div>
        <div>
          <label for="interval_minutes">المدة (بالدقائق)</label>
          <input id="interval_minutes" name="interval_minutes" type="number" min="1" max="1440" value="5" required />
        </div>
        <div>
          <label for="method">نوع الطلب</label>
          <select id="method" name="method">
            <option value="GET">GET</option>
            <option value="HEAD">HEAD</option>
            <option value="POST">POST</option>
          </select>
        </div>
        <div>
          <button type="submit" class="btn-primary" style="width: 100%;">إضافة رابط</button>
        </div>
      </form>
      <div class="hint">
        تلميح لـ Render: اربط مجدولاً خارجياً يطلب <code>/tick</code> كل دقيقة لضمان تشغيل الفحوصات المستحقة حتى مع خمول السيرفر المجاني.
      </div>
    </div>

    <div class="card">
      <div id="monitorsList" class="list">جاري التحميل...</div>
    </div>
  </div>

  <script>
    async function loadMonitors() {
      const res = await fetch('/api/monitors');
      const data = await res.json();
      const box = document.getElementById('monitorsList');

      if (!data.length) {
        box.innerHTML = '<div style="color: var(--muted); text-align: center; padding: 18px;">لا توجد روابط مضافة بعد. أضف رابطاً من الأعلى للبدء.</div>';
        return;
      }

      box.innerHTML = data.map(m => `
        <div class="monitor-item">
          <div class="monitor-main">
            <div class="monitor-title">
              <span>${escapeHtml(m.name)}</span>
              <span class="badge ${m.last_status}">${m.last_status}</span>
              ${m.is_active ? '' : '<span class="badge PENDING">متوقف</span>'}
            </div>
            <div class="url-text">${escapeHtml(m.url)}</div>
            <div class="meta">
              <span>النوع: <strong>${m.method}</strong></span>
              <span>كل: <strong>${m.interval_minutes} د</strong></span>
              <span>الكود: <strong>${m.last_code || '-'}</strong></span>
              <span>الاستجابة: <strong>${m.latency_ms} ms</strong></span>
              <span>آخر فحص: <strong>${escapeHtml(m.last_checked_label)}</strong></span>
            </div>
          </div>
          <div class="item-actions">
            <button class="btn-ghost" onclick="pingOne(${m.id})">اختبار</button>
            <button class="btn-ghost" onclick="toggleMonitor(${m.id})">${m.is_active ? 'إيقاف' : 'تشغيل'}</button>
            <button class="btn-danger" onclick="deleteMonitor(${m.id})">حذف</button>
          </div>
        </div>
      `).join('');
    }

    function escapeHtml(str) {
      return String(str).replace(/[&<>"']/g, s => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
      }[s]));
    }

    document.getElementById('addForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      const payload = {
        name: document.getElementById('name').value,
        url: document.getElementById('url').value,
        interval_minutes: Number(document.getElementById('interval_minutes').value || 5),
        method: document.getElementById('method').value
      };
      const res = await fetch('/api/monitors', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      if (res.ok) {
        e.target.reset();
        document.getElementById('interval_minutes').value = 5;
        await loadMonitors();
      }
    });

    async function pingOne(id) {
      await fetch(`/api/monitors/${id}/ping`, { method: 'POST' });
      await loadMonitors();
    }

    async function toggleMonitor(id) {
      await fetch(`/api/monitors/${id}/toggle`, { method: 'POST' });
      await loadMonitors();
    }

    async function deleteMonitor(id) {
      await fetch(`/api/monitors/${id}`, { method: 'DELETE' });
      await loadMonitors();
    }

    async function runTick(force = false) {
      await fetch(`/tick?force=${force ? '1' : '0'}`);
      await loadMonitors();
    }

    init_auto();
    function init_auto() {
      loadMonitors();
      setInterval(() => runTick(false), 30000);
    }
  </script>
</body>
</html>
"""


@app.route("/")
def index():
    run_due_checks(force_all=False)
    return render_template_string(HTML_TEMPLATE)


@app.route("/tick")
def tick():
    force = request.args.get("force") == "1"
    checked = run_due_checks(force_all=force)
    return jsonify({"ok": True, "checked_monitors": checked})


@app.route("/api/monitors", methods=["GET"])
def list_monitors():
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM monitors ORDER BY id DESC").fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/monitors", methods=["POST"])
def create_monitor():
    data = request.get_json(force=True) or {}
    name = (data.get("name") or "").strip()
    url = normalize_url(data.get("url") or "")
    method = (data.get("method") or "GET").upper()
    if method not in {"GET", "HEAD", "POST"}:
        method = "GET"
    try:
        interval_minutes = max(1, min(1440, int(data.get("interval_minutes", 5))))
    except (TypeError, ValueError):
        interval_minutes = 5

    if not name or not url or url == "https://":
        return jsonify({"error": "الاسم والرابط مطلوبان"}), 400

    with get_db() as conn:
        cur = conn.execute("""
            INSERT INTO monitors (name, url, method, interval_minutes)
            VALUES (?, ?, ?, ?)
        """, (name, url, method, interval_minutes))
        conn.commit()
        row = conn.execute("SELECT * FROM monitors WHERE id = ?", (cur.lastrowid,)).fetchone()

    ping_monitor(row)
    with get_db() as conn:
        updated = conn.execute("SELECT * FROM monitors WHERE id = ?", (cur.lastrowid,)).fetchone()
    return jsonify(dict(updated)), 201


@app.route("/api/monitors/<int:monitor_id>/ping", methods=["POST"])
def ping_single(monitor_id: int):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM monitors WHERE id = ?", (monitor_id,)).fetchone()
    if not row:
        return jsonify({"error": "غير موجود"}), 404
    ping_monitor(row)
    with get_db() as conn:
        updated = conn.execute("SELECT * FROM monitors WHERE id = ?", (monitor_id,)).fetchone()
    return jsonify(dict(updated))


@app.route("/api/monitors/<int:monitor_id>/toggle", methods=["POST"])
def toggle_single(monitor_id: int):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM monitors WHERE id = ?", (monitor_id,)).fetchone()
        if not row:
            return jsonify({"error": "غير موجود"}), 404
        new_state = 0 if row["is_active"] else 1
        conn.execute("UPDATE monitors SET is_active = ? WHERE id = ?", (new_state, monitor_id))
        conn.commit()
        updated = conn.execute("SELECT * FROM monitors WHERE id = ?", (monitor_id,)).fetchone()
    return jsonify(dict(updated))


@app.route("/api/monitors/<int:monitor_id>", methods=["DELETE"])
def delete_single(monitor_id: int):
    with get_db() as conn:
        conn.execute("DELETE FROM monitors WHERE id = ?", (monitor_id,))
        conn.commit()
    return jsonify({"ok": True})


init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
