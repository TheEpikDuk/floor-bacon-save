import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

key = os.environ.get("LIVE_KEY", "change-me")
port = int(os.environ.get("PORT", "8080"))
stale_after = 45
command_ttl = 60
servers = {}
commands = {}
lock = threading.Lock()

page = """<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>live stats :3</title>
<style>
body{background:#111;color:#eee;font-family:monospace;padding:16px}
table{border-collapse:collapse;width:100%}
th,td{border-bottom:1px solid #333;padding:6px 10px;text-align:left}
th{color:#9cf}
tbody tr{cursor:pointer}
tbody tr:hover{background:#1c1c1c}
tbody tr.sel{background:#223}
.small{color:#888}
#panel{margin-top:20px;padding:12px;border:1px solid #333;border-radius:6px}
#panel.empty{display:none}
.row{display:flex;gap:8px;align-items:center;margin:4px 0}
.row label{width:320px;color:#9cf;overflow:hidden;text-overflow:ellipsis}
.row input{background:#000;color:#eee;border:1px solid #444;padding:4px 6px;width:220px;font-family:monospace}
.row input.dirty{border-color:#fc6}
.row button{background:#2a4;color:#fff;border:0;padding:5px 12px;cursor:pointer;font-family:monospace}
#status{margin-left:8px;color:#8f8}
</style>
</head>
<body>
<h2>live stats :3</h2>
<div id="info" class="small">loading...</div>
<table>
<thead><tr><th>player</th><th>server</th><th>money</th><th>gems</th><th>k wins</th><th>s wins</th><th>killer</th><th>survivor</th><th>skins</th></tr></thead>
<tbody id="rows"></tbody>
</table>
<div id="panel" class="empty"></div>
<script>
const key = new URLSearchParams(location.search).get("key") || "";
let players = [];
let selected = null;
let panelSig = "";

function dig(o, path, d) {
  for (const p of path) { if (o && typeof o === "object" && p in o) o = o[p]; else return d; }
  return o;
}
function esc(s) {
  return String(s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}
function flat(obj, path, out) {
  for (const k of Object.keys(obj).sort()) {
    const v = obj[k];
    if (v && typeof v === "object") flat(v, path.concat(k), out);
    else out.push([path.concat(k), v]);
  }
  return out;
}
function rowsFor(p) {
  return flat({Stats: p.stats || {}, Equipped: p.equipped || {}}, [], []);
}
function buildPanel() {
  const box = document.getElementById("panel");
  const p = players.find(x => x.userId === selected);
  if (!p) { box.className = "empty"; box.innerHTML = ""; panelSig = ""; return; }
  const rows = rowsFor(p);
  panelSig = selected + "|" + rows.map(r => r[0].join(".")).join(",");
  box.className = "";
  box.innerHTML = "<h3>editing " + esc(p.name) + " <span id='status'></span></h3>" + rows.map(r => {
    const kind = typeof r[1];
    return "<div class='row'><label>" + esc(r[0].join(".")) + "</label><input data-path=\"" + esc(JSON.stringify(r[0])) +
      "\" data-kind=\"" + kind + "\" value=\"" + esc(r[1]) + "\"><button>set</button></div>";
  }).join("");
}
function syncPanel() {
  const p = players.find(x => x.userId === selected);
  if (!p) { buildPanel(); return; }
  const rows = rowsFor(p);
  const sig = selected + "|" + rows.map(r => r[0].join(".")).join(",");
  if (sig !== panelSig) { buildPanel(); return; }
  const inputs = document.querySelectorAll("#panel input");
  inputs.forEach((input, i) => {
    if (input === document.activeElement || input.classList.contains("dirty")) return;
    input.value = rows[i][1];
  });
}
async function sendEdit(input) {
  const path = JSON.parse(input.dataset.path);
  const kind = input.dataset.kind;
  let value = input.value;
  if (kind === "number") {
    value = Number(value);
    if (!Number.isFinite(value)) { setStatus("not a number :(", true); return; }
  } else if (kind === "boolean") {
    value = value === "true";
  }
  const res = await fetch("/edit", {
    method: "POST",
    headers: {"Content-Type": "application/json", "X-Key": key},
    body: JSON.stringify({userId: selected, path: path, value: value})
  });
  if (res.ok) {
    input.classList.remove("dirty");
    setStatus("sent " + path.join(".") + " :3", false);
  } else {
    setStatus("failed (" + res.status + ") :(", true);
  }
}
function setStatus(text, bad) {
  const s = document.getElementById("status");
  if (!s) return;
  s.textContent = text;
  s.style.color = bad ? "#f88" : "#8f8";
}
document.getElementById("panel").addEventListener("input", e => {
  if (e.target.tagName === "INPUT") e.target.classList.add("dirty");
});
document.getElementById("panel").addEventListener("click", e => {
  if (e.target.tagName === "BUTTON") sendEdit(e.target.parentElement.querySelector("input"));
});
document.getElementById("panel").addEventListener("keydown", e => {
  if (e.key === "Enter" && e.target.tagName === "INPUT") sendEdit(e.target);
});
document.getElementById("rows").addEventListener("click", e => {
  const tr = e.target.closest("tr");
  if (!tr) return;
  selected = Number(tr.dataset.uid);
  buildPanel();
  render();
});
function render() {
  document.getElementById("rows").innerHTML = players.map(p => {
    const s = p.stats || {}, e = p.equipped || {};
    const skins = Object.entries(dig(e, ["Skins"], {})).filter(x => x[1]).map(x => x[0] + ":" + x[1]).join(", ") || "-";
    return "<tr data-uid='" + p.userId + "'" + (p.userId === selected ? " class='sel'" : "") + "><td>" + esc(p.name) + "</td><td>" + esc(p.jobId.slice(0, 8)) + "</td><td>" +
      esc(dig(s, ["Currency", "Money"], 0)) + "</td><td>" + esc(dig(s, ["Currency", "Gems"], 0)) + "</td><td>" +
      esc(dig(s, ["KillerStats", "KillerWins"], 0)) + "</td><td>" + esc(dig(s, ["SurvivorStats", "SurvivorWins"], 0)) + "</td><td>" +
      esc(e.Killer || "-") + "</td><td>" + esc(e.Survivor || "-") + "</td><td>" + esc(skins) + "</td></tr>";
  }).join("");
}
async function tick() {
  try {
    const res = await fetch("/players?key=" + encodeURIComponent(key));
    if (!res.ok) { document.getElementById("info").textContent = "bad key :("; return; }
    players = await res.json();
    players.sort((a, b) => a.name.toLowerCase().localeCompare(b.name.toLowerCase()));
    document.getElementById("info").textContent = players.length + " players online, click a player to edit, updated " + new Date().toLocaleTimeString() + " :)";
    render();
    if (selected !== null) syncPanel();
  } catch (err) {
    document.getElementById("info").textContent = "could not reach the server :(";
  }
}
tick();
setInterval(tick, 2000);
</script>
</body>
</html>
"""


def prune():
    now = time.time()
    for job_id in [j for j, s in servers.items() if now - s["seen"] > stale_after]:
        del servers[job_id]
        commands.pop(job_id, None)


def all_players():
    with lock:
        prune()
        out = []
        for job_id, server in servers.items():
            for player in server["players"]:
                out.append({**player, "jobId": job_id, "placeId": server["placeId"]})
        return out


def valid_edit(data):
    path = data.get("path")
    if not isinstance(path, list) or not 2 <= len(path) <= 6:
        return False
    if not all(isinstance(step, str) and 0 < len(step) <= 64 for step in path):
        return False
    if path[0] not in ("Stats", "Equipped"):
        return False
    if not isinstance(data.get("value"), (int, float, str, bool)):
        return False
    return isinstance(data.get("userId"), int)


class handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_body(self, code, body, content_type):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, code, data):
        self.send_body(code, json.dumps(data).encode(), "application/json")

    def read_json(self):
        size = int(self.headers.get("Content-Length", "0"))
        return json.loads(self.rfile.read(size))

    def do_POST(self):
        if self.headers.get("X-Key") != key:
            self.send_json(403, {"error": "bad key"})
            return
        route = urlparse(self.path).path
        try:
            data = self.read_json()
        except Exception:
            self.send_json(400, {"error": "bad body"})
            return
        if route == "/edit":
            self.handle_edit(data)
            return
        try:
            job_id = str(data["jobId"])
        except Exception:
            self.send_json(400, {"error": "bad body"})
            return
        pending = []
        with lock:
            if data.get("closing"):
                servers.pop(job_id, None)
                commands.pop(job_id, None)
            else:
                servers[job_id] = {
                    "placeId": data.get("placeId"),
                    "players": data.get("players", []),
                    "seen": time.time(),
                }
                now = time.time()
                pending = [c["cmd"] for c in commands.pop(job_id, []) if now - c["at"] < command_ttl]
        self.send_json(200, {"ok": True, "commands": pending})

    def handle_edit(self, data):
        if not valid_edit(data):
            self.send_json(400, {"error": "bad edit"})
            return
        with lock:
            prune()
            target = None
            for job_id, server in servers.items():
                if any(p.get("userId") == data["userId"] for p in server["players"]):
                    target = job_id
                    break
            if target is None:
                self.send_json(404, {"error": "player not online"})
                return
            cmd = {"userId": data["userId"], "path": data["path"], "value": data["value"]}
            commands.setdefault(target, []).append({"cmd": cmd, "at": time.time()})
        self.send_json(200, {"ok": True})

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/health":
            self.send_json(200, {"ok": True})
            return
        given = parse_qs(url.query).get("key", [""])[0] or self.headers.get("X-Key", "")
        if url.path == "/":
            self.send_body(200, page.encode(), "text/html; charset=utf-8")
            return
        if given != key:
            self.send_json(403, {"error": "bad key"})
            return
        if url.path == "/players":
            self.send_json(200, all_players())
            return
        if url.path == "/servers":
            with lock:
                prune()
                snapshot = {
                    job_id: {"placeId": s["placeId"], "players": s["players"], "age": round(time.time() - s["seen"], 1)}
                    for job_id, s in servers.items()
                }
            self.send_json(200, snapshot)
            return
        self.send_json(404, {"error": "not found"})


def dig(data, *path, default=0):
    for step in path:
        if not isinstance(data, dict) or step not in data:
            return default
        data = data[step]
    return data


def skins_text(equipped):
    skins = dig(equipped, "Skins", default={})
    if not isinstance(skins, dict):
        return "-"
    worn = [f"{actor}:{skin}" for actor, skin in skins.items() if skin]
    return ", ".join(worn) if worn else "-"


def draw():
    while True:
        with lock:
            prune()
            lines = [f"live stats :3  port {port}  servers {len(servers)}", ""]
            total = 0
            for job_id, server in servers.items():
                players = server["players"]
                total += len(players)
                lines.append(f"server {job_id[:8]}  place {server['placeId']}  players {len(players)}")
                for p in sorted(players, key=lambda x: x["name"].lower()):
                    stats = p.get("stats", {})
                    equipped = p.get("equipped", {})
                    money = dig(stats, "Currency", "Money")
                    gems = dig(stats, "Currency", "Gems")
                    kw = dig(stats, "KillerStats", "KillerWins")
                    sw = dig(stats, "SurvivorStats", "SurvivorWins")
                    lines.append(
                        f"  {p['name']:<20} money {money:<8} gems {gems:<6} kwins {kw:<5} swins {sw:<5} "
                        f"killer {dig(equipped, 'Killer', default='-') or '-'}  "
                        f"survivor {dig(equipped, 'Survivor', default='-') or '-'}  "
                        f"skins {skins_text(equipped)}"
                    )
                lines.append("")
            lines.append(f"total players {total} :)")
        sys.stdout.write("\033[2J\033[H" + "\n".join(lines) + "\n")
        sys.stdout.flush()
        time.sleep(2)


if __name__ == "__main__":
    if key == "change-me":
        print("warning: LIVE_KEY is not set, using the default key. set it before going public :(", flush=True)
    if sys.stdout.isatty():
        threading.Thread(target=draw, daemon=True).start()
    else:
        print(f"live stats listening on port {port} :3", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), handler).serve_forever()
