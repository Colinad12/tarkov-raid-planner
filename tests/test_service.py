import http.client
import json
import os
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server  # noqa: E402
from app import service  # noqa: E402
from test_logparser import chat  # noqa: E402

CUSTOMS = "m-customs"


def objective(kind, **extra):
    return {"id": "o-" + kind, "type": kind, "description": kind + " Text", "maps": [CUSTOMS], **extra}


def make_cache():
    def task(tid, reqs=(), level=1, objectives=None, **extra):
        return {"id": tid, "name": "Quest " + tid, "trader": "tr", "minPlayerLevel": level, "failOn": [],
                "taskRequirements": [{"task": r, "status": ["complete"]} for r in reqs],
                "objectives": objectives or [objective("visit")], **extra}
    tasks = {t["id"]: t for t in (
        task("a"), task("b", ["a"]), task("c", ["b"]), task("high", level=60),
        task("pack", objectives=[objective("plantItem", items=["i1"], count=2)]),
        task("anywhere", objectives=[{"id": "o", "type": "giveItem", "description": "gib", "items": ["i1"], "count": 1}]),
    )}
    return {"meta": {"mode": "pve", "lang": "de", "fetched_at": "2026-12-22T12:00:00"},
            "maps": {CUSTOMS: {"id": CUSTOMS, "normalizedName": "customs", "name": "Customs", "extracts": [], "accessKeys": []}},
            "tasks": tasks, "items": {"i1": {"name": "Marker"}}, "traders": {"tr": {"name": "Prapor"}}}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, "data"))
        with open(os.path.join(self.root, "data", "cache.json"), "w", encoding="utf-8") as handle:
            json.dump(make_cache(), handle)
        self.logs = os.path.join(self.root, "Logs")
        self.push = self.write_session("2025.03.13_16-47-52", chat("2025-03-13 20:00:00.000", 10, "b", "description", 100))
        self.planner = service.Planner(self.root)
        self.planner.setup({"pmc_level": 42, "faction": "BEAR", "mode": "pve", "log_dir": self.logs})

    def write_session(self, name, text):
        folder = os.path.join(self.logs, f"log_{name}_1.3.5.1.49322")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, f"{name} backend_000.log"), "w") as handle:
            handle.write("https://gw-pve.escapefromtarkov.com/x\n")
        path = os.path.join(folder, f"{name} push-notifications_000.log")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def ids(self, rows):
        return [row["id"] for row in rows]


class ServiceTests(Base):
    def test_setup_validation(self):
        planner = service.Planner(self.root)
        for payload in ({"pmc_level": "x", "faction": "USEC"}, {"pmc_level": 99, "faction": "USEC"},
                        {"pmc_level": 30, "faction": "SCAV"}, {"pmc_level": 30, "faction": "BEAR", "log_dir": "/gibt/es/nicht"},
                        {"pmc_level": 30, "faction": "BEAR", "mode": "xyz"}):
            with self.assertRaises(service.SetupError):
                planner.setup(payload)

    def test_state_before_and_after_setup(self):
        fresh = tempfile.TemporaryDirectory()
        self.addCleanup(fresh.cleanup)
        state = service.Planner(fresh.name).state()
        self.assertFalse(state["configured"])
        self.assertFalse(state["has_data"])
        self.assertTrue(self.planner.state()["configured"])
        self.assertTrue(self.planner.state()["has_data"])

    def test_map_view_lists_active_and_available(self):
        view = self.planner.map_view("customs")
        self.assertEqual(self.ids(view["active"]), ["b"])
        self.assertEqual(view["active"][0]["source"], "log")
        self.assertEqual(sorted(self.ids(view["available"])), ["pack"])  # a ist abgeleitet erledigt, c gesperrt, high zu hoch
        self.assertEqual(view["hidden"], {"done": 1, "locked": 1, "level": 1})
        self.assertEqual(self.ids(view["anywhere_available"]), ["anywhere"])
        self.assertTrue(view["log"]["found"])

    def test_every_map_view_syncs_new_log_events(self):
        self.assertEqual(self.ids(self.planner.map_view("customs")["active"]), ["b"])
        with open(self.push, "a", encoding="utf-8") as handle:
            handle.write(chat("2025-03-13 20:05:00.000", 10, "pack", "description", 200))
        self.assertEqual(self.ids(self.planner.map_view("customs")["active"]), ["b", "pack"])

    def test_override_wins_over_log_and_is_never_overwritten_by_sync(self):
        self.planner.set_override("b", "ready")
        with open(self.push, "a", encoding="utf-8") as handle:
            handle.write(chat("2025-03-13 20:05:00.000", 12, "b", "successMessageText", 300))
        row = self.planner.map_view("customs")["active"][0]
        self.assertEqual((row["id"], row["ready"], row["override"]), ("b", True, True))
        self.planner.set_override("b", "clear")
        self.assertEqual(self.ids(self.planner.map_view("customs")["active"]), [])  # jetzt gilt das Log: abgegeben

    def test_newer_log_event_supersedes_override_without_touching_profile(self):
        def profile_text():
            with open(self.planner.profile_path, encoding="utf-8") as handle:
                return handle.read()

        self.planner.set_override("b", "ready")
        before = profile_text()
        future = int(time.time()) + 1000  # Abgabe, nachdem "Ziel erfÃ¼llt" markiert wurde
        with open(self.push, "a", encoding="utf-8") as handle:
            handle.write(chat("2025-03-13 20:05:00.000", 12, "b", "successMessageText", future))
        self.assertEqual(self.ids(self.planner.map_view("customs")["active"]), [])
        self.assertEqual(profile_text(), before)  # Override bleibt gespeichert, der Abgleich Ã¤ndert ihn nie

    def test_predecessors_only_on_request_and_bulk_mark(self):
        view = self.planner.map_view("customs")
        self.assertNotIn("predecessors", view)
        info = self.planner.predecessors("c")
        self.assertEqual(self.ids(info["predecessors"]), ["a", "b"])
        self.planner.set_override("a", "active")  # eigener Override bleibt bei der Sammel-Markierung unberÃ¼hrt
        self.assertEqual(self.planner.mark_predecessors("c"), 1)
        self.assertEqual(self.planner.predecessors("c")["bulk_marked"], 1)
        self.planner.unmark_predecessors("c")
        self.assertEqual(self.planner.predecessors("c")["bulk_marked"], 0)

    def test_unknown_quest_raises(self):
        with self.assertRaises(service.SetupError):
            self.planner.set_override("nope", "done")

    def test_plan_and_packing_list(self):
        plan = self.planner.plan("customs", ["pack", "anywhere", "nope"])
        self.assertEqual([q["id"] for q in plan["quests"]], ["pack", "anywhere"])
        self.assertEqual(plan["quests"][0]["needs"]["bring"][0]["count"], 2)
        self.assertEqual(plan["quests"][1]["needs"]["handin"][0]["label"], "Marker")
        self.assertEqual([(r["section"], r["count"]) for r in plan["packing"]], [("bring", 2)])  # HÃ¤ndler-Abgabe nicht gepackt
        self.assertIsNone(self.planner.plan("gibtsnicht", []))

    def test_missing_log_dir_degrades_gracefully(self):
        self.planner.setup({"pmc_level": 42, "faction": "BEAR", "mode": "pve", "log_dir": ""})
        planner = service.Planner(self.root)
        planner.log_dir = lambda: None
        view = planner.map_view("customs")
        self.assertFalse(view["log"]["found"])
        self.assertEqual(view["active"], [])


class ServerTests(Base):
    def setUp(self):
        super().setUp()
        self.httpd = server.create_server(self.planner, 0)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        merged = {"Content-Type": "application/json", **(headers or {})}
        conn.request(method, path, json.dumps(body) if body is not None else None, merged)
        response = conn.getresponse()
        data = response.read()
        conn.close()
        return response.status, data

    def test_binds_only_to_loopback(self):
        self.assertEqual(self.httpd.server_address[0], "127.0.0.1")

    def test_api_roundtrip_and_static(self):
        status, data = self.request("GET", "/api/map/customs")
        self.assertEqual(status, 200)
        self.assertEqual([q["id"] for q in json.loads(data)["active"]], ["b"])
        status, data = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"Raid-Planer", data)
        status, _ = self.request("POST", "/api/override", {"quest": "a", "state": "done"}, {"X-Planner": "1"})
        self.assertEqual(status, 200)

    def test_static_files_use_fixed_content_types(self):
        # UnabhÃ¤ngig von der Windows-Registry, sonst blockt nosniff das Skript auf manchen PCs.
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        for path, expected in (("/app.js", "text/javascript"), ("/style.css", "text/css"), ("/", "text/html")):
            conn.request("GET", path)
            response = conn.getresponse()
            response.read()
            self.assertTrue(response.getheader("Content-Type").startswith(expected), path)
        conn.close()

    def test_foreign_host_is_rejected(self):
        status, _ = self.request("GET", "/api/state", headers={"Host": "evil.example.com"})
        self.assertEqual(status, 403)

    def test_post_needs_header_and_local_origin(self):
        body = {"quest": "a", "state": "done"}
        self.assertEqual(self.request("POST", "/api/override", body)[0], 403)
        self.assertEqual(self.request("POST", "/api/override", body, {"X-Planner": "1", "Origin": "https://evil.example.com"})[0], 403)
        self.assertEqual(self.request("POST", "/api/override", body, {"X-Planner": "1", "Origin": "http://localhost:1234"})[0], 200)

    def test_path_traversal_is_blocked(self):
        for path in ("/../server.py", "/..%2fserver.py", "/%2e%2e/server.py", "/..\\server.py"):
            self.assertEqual(self.request("GET", path)[0], 404, path)

    def test_bad_input_gives_clean_errors(self):
        status, data = self.request("POST", "/api/setup", {"pmc_level": "abc", "faction": "USEC"}, {"X-Planner": "1"})
        self.assertEqual(status, 400)
        self.assertIn("Level", json.loads(data)["error"])
        self.assertEqual(self.request("POST", "/api/override", {"quest": "nope", "state": "done"}, {"X-Planner": "1"})[0], 400)
        self.assertEqual(self.request("GET", "/api/map/gibtsnicht")[0], 404)

    def test_responses_contain_no_account_data(self):
        with open(self.push, "a", encoding="utf-8") as handle:
            handle.write('2025-03-13 20:06:00.000|1.3.5.1.49322|Info|push-notifications|Got notification | GroupMatchInviteSend\n'
                         '{ "type": "groupMatchInviteSend", "from": 99999999, "aid": 99999999 }\n')
        text = "".join(self.request("GET", p)[1].decode() for p in ("/api/state", "/api/map/customs"))
        self.assertNotIn("99999999", text)


if __name__ == "__main__":
    unittest.main()
