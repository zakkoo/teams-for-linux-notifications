"""teams-config.py: wiring Teams for Linux to the bridge and undoing it, without touching anything else."""
import json, os, subprocess, sys, tempfile, time, unittest

from _bridge_helpers import ROOT

HELPER = os.path.join(ROOT, "scripts", "teams-config.py")


class TeamsConfig(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cfg = os.path.join(self.dir, "config.json")

    def cli(self, *args, env=None, check=True):
        return subprocess.run([sys.executable, HELPER, *args], capture_output=True, text=True, check=check, env=env).stdout.strip()

    def read(self):
        return json.load(open(self.cfg))

    def test_fresh_file_connect_creates_only_managed_keys(self):
        self.assertEqual(self.cli("status", "--config", self.cfg), "disconnected")
        self.assertEqual(self.cli("connect", "--config", self.cfg), "", "no backup when there was nothing to back up")
        cfg = self.read()
        self.assertEqual(set(cfg), {"mqtt", "graphApi"}, "meetingStartDetection lives under mqtt, where Teams for Linux reads it")
        self.assertEqual({k: v for k, v in cfg["mqtt"].items() if k != "meetingStartDetection"},
                         {"enabled": True, "brokerUrl": "mqtt://127.0.0.1:1883", "topicPrefix": "teams", "commandTopic": "command"})
        self.assertTrue(cfg["mqtt"]["meetingStartDetection"]["enabled"])
        self.assertIn("meeting started", cfg["mqtt"]["meetingStartDetection"]["patterns"])
        self.assertEqual(cfg["graphApi"], {"enabled": True})
        self.assertEqual(self.cli("status", "--config", self.cfg), "connected")

    def test_rewrite_preserves_file_mode_and_new_files_are_private(self):
        mode = lambda: os.stat(self.cfg).st_mode & 0o777
        self.cli("connect", "--config", self.cfg)
        self.assertEqual(mode(), 0o600, "fresh config is private: it may hold inline credentials")
        for want in (0o644, 0o600):
            os.chmod(self.cfg, want)
            self.cli("disconnect", "--config", self.cfg)
            self.assertEqual(mode(), want)
            self.cli("connect", "--config", self.cfg)
            self.assertEqual(mode(), want)

    def test_connect_keeps_unrelated_keys_and_backs_up(self):
        json.dump({"mqtt": {"username": "u", "enabled": False, "meetingStartDetection": {"patterns": ["mine"], "resetSeconds": 20}}, "closeAppOnCross": True}, open(self.cfg, "w"))
        backup = self.cli("connect", "--config", self.cfg, "--port", "1999", "--prefix", "tfl")
        self.assertTrue(os.path.exists(backup) and backup.startswith(self.cfg + ".bak-"))
        cfg = self.read()
        msd = cfg["mqtt"].pop("meetingStartDetection")
        self.assertEqual(cfg["mqtt"], {"username": "u", "enabled": True, "brokerUrl": "mqtt://127.0.0.1:1999", "topicPrefix": "tfl", "commandTopic": "command"})
        self.assertEqual((msd["enabled"], msd["resetSeconds"], msd["patterns"][0]), (True, 20, "mine"), "user's own pattern and resetSeconds survive")
        self.assertTrue(cfg["closeAppOnCross"])

    def test_status_checks_port_and_prefix(self):
        self.cli("connect", "--config", self.cfg, "--port", "1999")
        self.assertEqual(self.cli("status", "--config", self.cfg, "--port", "1999"), "connected")
        self.assertEqual(self.cli("status", "--config", self.cfg), "disconnected", "different port means not wired to this bridge")
        self.assertEqual(self.cli("status", "--config", self.cfg, "--port", "1999", "--prefix", "x"), "disconnected")

    def test_connect_is_idempotent(self):
        self.cli("connect", "--config", self.cfg)
        first = self.read()
        self.cli("connect", "--config", self.cfg)
        self.assertEqual(self.read(), first, "no duplicated patterns on a second Connect")

    def test_legacy_top_level_detection_block_is_moved(self):
        json.dump({"meetingStartDetection": {"enabled": True}}, open(self.cfg, "w"))
        self.cli("connect", "--config", self.cfg)
        self.assertNotIn("meetingStartDetection", self.read())
        self.cli("disconnect", "--config", self.cfg)
        self.assertEqual(self.read(), {})

    def test_disconnect_keeps_users_own_patterns(self):
        json.dump({"mqtt": {"meetingStartDetection": {"patterns": ["mine"]}}}, open(self.cfg, "w"))
        self.cli("connect", "--config", self.cfg)
        self.cli("disconnect", "--config", self.cfg)
        self.assertEqual(self.read(), {"mqtt": {"meetingStartDetection": {"patterns": ["mine"]}}})

    def test_disconnect_round_trips(self):
        original = {"mqtt": {"username": "u"}, "closeAppOnCross": True}
        json.dump(original, open(self.cfg, "w"))
        self.cli("connect", "--config", self.cfg)
        self.cli("disconnect", "--config", self.cfg)
        self.assertEqual(self.read(), original)
        self.assertEqual(self.cli("status", "--config", self.cfg), "disconnected")

    def test_disconnect_removes_empty_sections_and_tolerates_missing(self):
        self.cli("connect", "--config", self.cfg)
        self.cli("disconnect", "--config", self.cfg)
        self.assertEqual(self.read(), {})
        self.cli("disconnect", "--config", self.cfg)  # idempotent
        self.assertEqual(self.read(), {})

    def test_non_object_sections_are_replaced_not_crashed(self):
        json.dump({"mqtt": "broken"}, open(self.cfg, "w"))
        self.cli("connect", "--config", self.cfg)
        self.assertTrue(self.read()["mqtt"]["enabled"])

    def test_default_path_detects_flatpak_and_snap(self):
        home = tempfile.mkdtemp()
        env = {**os.environ, "HOME": home}
        flat = os.path.join(home, ".var/app/com.github.IsmaelMartinez.teams_for_linux/config/teams-for-linux/config.json")
        os.makedirs(os.path.dirname(flat)); json.dump({}, open(flat, "w"))
        self.cli("connect", env=env)
        self.assertTrue(json.load(open(flat))["mqtt"]["enabled"], "existing Flatpak config is used")
        self.assertFalse(os.path.exists(os.path.join(home, ".config/teams-for-linux/config.json")))

    def test_default_path_falls_back_to_vanilla(self):
        home = tempfile.mkdtemp()
        self.cli("connect", env={**os.environ, "HOME": home})
        self.assertTrue(os.path.exists(os.path.join(home, ".config/teams-for-linux/config.json")))

    def test_non_object_root_is_replaced_with_backup(self):
        open(self.cfg, "w").write("[]")
        self.assertEqual(self.cli("status", "--config", self.cfg), "disconnected")
        backup = self.cli("connect", "--config", self.cfg)
        self.assertTrue(os.path.exists(backup), "the odd original is kept")
        self.assertTrue(self.read()["mqtt"]["enabled"])

    def test_invalid_json_fails_loudly(self):
        open(self.cfg, "w").write("{oops")
        r = subprocess.run([sys.executable, HELPER, "connect", "--config", self.cfg], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(open(self.cfg).read(), "{oops", "a broken config is never overwritten")


class Presence(unittest.TestCase):
    """presence-on/-off/-hold: the idle state keys and the file Teams reads, and nothing else."""

    def setUp(self):
        self.dir, self.run_dir = tempfile.mkdtemp(), tempfile.mkdtemp()
        self.cfg = os.path.join(self.dir, "config.json")
        self.state = os.path.join(self.run_dir, "teams-for-linux-idle-state")
        self.env = {**os.environ, "XDG_RUNTIME_DIR": self.run_dir, "USER": "me"}

    def cli(self, *args):
        return subprocess.run([sys.executable, HELPER, *args, "--config", self.cfg], capture_output=True, text=True, check=True, env=self.env).stdout.strip()

    def read(self):
        return json.load(open(self.cfg))

    def write(self, cfg):
        json.dump(cfg, open(self.cfg, "w"))

    def backups(self):
        return [n for n in os.listdir(self.dir) if ".bak-" in n]

    def hold(self):
        p = subprocess.Popen([sys.executable, HELPER, "presence-hold", "--interval", "0.1", "--config", self.cfg], env=self.env, stderr=subprocess.DEVNULL)
        self.addCleanup(p.wait)
        self.addCleanup(p.terminate)
        return p

    def eventually(self, path, want="active"):
        for _ in range(40):
            try:
                if open(path).read() == want:
                    return
            except OSError:
                pass
            time.sleep(0.05)
        self.fail(f"{path} never held {want!r}")

    def test_on_off_round_trips_only_the_idle_keys(self):
        self.cli("connect")
        cfg = self.read()
        cfg.update(closeAppOnCross=True, idleDetection={"timeout": 120})
        self.write(cfg)
        original = self.read()
        self.assertEqual(self.cli("presence-on"), "changed")
        self.assertEqual(len(self.backups()), 1, "the previous file is kept")
        self.assertEqual(self.read(), {**original, "idleDetection": {"timeout": 120, "forceState": True, "stateFile": self.state}})
        self.assertEqual(self.cli("presence-on"), "unchanged")
        self.assertEqual(len(self.backups()), 1, "nothing to write, nothing to back up")
        self.assertEqual(self.cli("status"), "connected")
        self.assertEqual(self.cli("presence-off"), "changed")
        self.assertEqual(self.read(), original)
        self.assertEqual(self.cli("presence-off"), "unchanged")

    def test_fresh_config_gets_only_the_two_keys(self):
        self.cli("presence-on")
        self.assertEqual(self.read(), {"idleDetection": {"forceState": True, "stateFile": self.state}}, "setAwayOnIdle stays unset")
        self.assertNotIn("/tmp/teams-for-linux-idle-state", open(self.cfg).read())
        self.cli("presence-off")
        self.assertEqual(self.read(), {})

    def test_users_own_state_file_is_kept_and_used(self):
        own = os.path.join(self.dir, "idle-$USER")
        self.write({"idleDetection": {"stateFile": own}})
        self.cli("presence-on")
        self.assertEqual(self.read(), {"idleDetection": {"stateFile": own, "forceState": True}})
        self.hold()
        self.eventually(os.path.join(self.dir, "idle-me"))
        self.assertFalse(os.path.exists(self.state), "the runtime directory is not used when the user chose a file")
        self.cli("presence-off")
        self.assertEqual(self.read(), {"idleDetection": {"stateFile": own}})

    def test_off_deletes_the_state_file_only_while_it_says_active(self):
        for content, stays in (("active", False), ("active\n", False), ("inactive", True)):
            self.cli("presence-on")
            open(self.state, "w").write(content)
            self.cli("presence-off")
            self.assertEqual(os.path.exists(self.state), stays, repr(content))

    def test_disconnect_leaves_the_idle_keys(self):
        self.cli("connect")
        self.cli("presence-on")
        self.cli("disconnect")
        self.assertEqual(self.read(), {"idleDetection": {"forceState": True, "stateFile": self.state}})

    def test_hold_restores_the_file_and_never_writes_through_a_link(self):
        p = self.hold()
        self.eventually(self.state)
        self.assertEqual(os.stat(self.state).st_mode & 0o777, 0o600)
        os.remove(self.state)  # what Teams does when it quits
        self.eventually(self.state)
        open(self.state, "w").write("inactive")
        self.eventually(self.state)
        victim = os.path.join(self.dir, "victim")
        open(victim, "w").write("mine")
        os.remove(self.state)
        os.symlink(victim, self.state)
        time.sleep(0.4)
        self.assertEqual(open(victim).read(), "mine")
        self.assertIsNone(p.poll(), "a path it cannot write does not end the loop")

    def test_failures_write_nothing(self):
        run = lambda env: subprocess.run([sys.executable, HELPER, "presence-on", "--config", self.cfg], capture_output=True, text=True, env=env)
        no_runtime_dir = {k: v for k, v in self.env.items() if k != "XDG_RUNTIME_DIR"}
        self.assertNotEqual(run(no_runtime_dir).returncode, 0)
        self.assertFalse(os.path.exists(self.cfg), "no private directory, no config edit")
        open(self.cfg, "w").write("{oops")
        self.assertNotEqual(run(self.env).returncode, 0)
        self.assertEqual(open(self.cfg).read(), "{oops", "a broken config is never overwritten")


if __name__ == "__main__":
    unittest.main()
