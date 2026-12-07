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
servers = {}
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
.small{color:#888}
</style>
</head>
<body>
<h2>live stats :3</h2>
<div id="info" class="small">loading...</div>
<table>
<thead><tr><th>player</th><th>server</th><th>money</th><th>gems</th><th>k wins</th><th>s wins</th><th>killer</th><th>survivor</th><th>skins</th></tr></thead>
<tbody id="rows"></tbody>
</table>
<script>
const key = new URLSearchParams(location.search).get("key") || "";
function dig(o, path, d) {
  for (const p of path) { if (o && typeof o === "object" && p in o) o = o[p]; else return d; }
  return o;
}
function esc(s) {
  return String(s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}
async function tick() {
  try {
    const res = await fetch("/players?key=" + encodeURIComponent(key));
    if (!res.ok) { document.getElementById("info").textContent = "bad key :("; return; }
    const players = await res.json();
    players.sort((a, b) => a.name.toLowerCase().localeCompare(b.name.toLowerCase()));
    document.getElementById("info").textContent = players.length + " players online, updated " + new Date().toLocaleTimeString() + " :)";
    document.getElementById("rows").innerHTML = players.map(p => {
      const s = p.stats || {}, e = p.equipped || {};
      const skins = Object.entries(dig(e, ["Skins"], {})).filter(x => x[1]).map(x => x[0] + ":" + x[1]).join(", ") || "-";
      return "<tr><td>" + esc(p.name) + "</td><td>" + esc(p.jobId.slice(0, 8)) + "</td><td>" +
        esc(dig(s, ["Currency", "Money"], 0)) + "</td><td>" + esc(dig(s, ["Currency", "Gems"], 0)) + "</td><td>" +
        esc(dig(s, ["KillerStats", "KillerWins"], 0)) + "</td><td>" + esc(dig(s, ["SurvivorStats", "SurvivorWins"], 0)) + "</td><td>" +
        esc(e.Killer || "-") + "</td><td>" + esc(e.Survivor || "-") + "</td><td>" + esc(skins) + "</td></tr>";
    }).join("");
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


def all_players():
    with lock:
        prune()
        out = []
        for job_id, server in servers.items():
            for player in server["players"]:
                out.append({**player, "jobId": job_id, "placeId": server["placeId"]})
        return out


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

    def do_POST(self):
        if self.headers.get("X-Key") != key:
            self.send_json(403, {"error": "bad key"})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            data = json.loads(self.rfile.read(size))
            job_id = str(data["jobId"])
        except Exception:
            self.send_json(400, {"error": "bad body"})
            return
        with lock:
            if data.get("closing"):
                servers.pop(job_id, None)
            else:
                servers[job_id] = {
                    "placeId": data.get("placeId"),
                    "players": data.get("players", []),
                    "seen": time.time(),
                }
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
