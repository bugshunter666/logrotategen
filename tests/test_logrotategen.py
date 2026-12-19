import io
import json
import os
import stat
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

from logrotategen.cli import find_logrotate, main, validate_config
from logrotategen.config import ConfigError, LogSpec, default_name


def make_fake_logrotate(directory, exit_code, message=""):
    path = os.path.join(directory, "logrotate")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("#!/bin/sh\n")
        if message:
            fh.write(f"echo '{message}' >&2\n")
        fh.write(f"exit {exit_code}\n")
    os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)
    return path


class RenderTests(unittest.TestCase):
    def spec(self, **kwargs):
        base = dict(name="app", paths=["/var/log/app/*.log"], frequency="daily")
        base.update(kwargs)
        return LogSpec(**base)

    def test_basic_directives(self):
        text = self.spec(rotate=14, compress=True).render()
        for expected in ("/var/log/app/*.log {", "    daily", "    rotate 14",
                         "    compress", "    notifempty", "}"):
            self.assertIn(expected, text)

    def test_size_trigger(self):
        text = self.spec(frequency=None, size="100M").render()
        self.assertIn("    size 100M", text)
        self.assertNotIn("daily", text)

    def test_postrotate_uses_sharedscripts(self):
        text = self.spec(postrotate="systemctl reload app").render()
        self.assertIn("    sharedscripts", text)
        self.assertIn("    postrotate", text)
        self.assertIn("        systemctl reload app", text)
        self.assertIn("    endscript", text)

    def test_create_and_copytruncate(self):
        text = self.spec(create="0640 www-data adm", copytruncate=True).render()
        self.assertIn("    create 0640 www-data adm", text)
        self.assertIn("    copytruncate", text)

    def test_no_trigger_is_refused(self):
        with self.assertRaises(ConfigError):
            self.spec(frequency=None).render()

    def test_relative_path_is_refused(self):
        with self.assertRaises(ConfigError):
            self.spec(paths=["var/log/app.log"]).render()

    def test_bad_size_is_refused(self):
        with self.assertRaises(ConfigError):
            self.spec(size="big").render()

    def test_zero_rotate_is_refused(self):
        with self.assertRaises(ConfigError):
            self.spec(rotate=0).render()

    def test_delaycompress_without_compress_is_refused(self):
        with self.assertRaises(ConfigError):
            self.spec(delaycompress=True).render()

    def test_bad_create_is_refused(self):
        with self.assertRaises(ConfigError):
            self.spec(create="0640 onlyuser").render()

    def test_default_name(self):
        self.assertEqual(default_name(["/var/log/app/*.log"]), "app")
        self.assertEqual(default_name(["/var/log/nginx/error.log"]), "error")
        self.assertEqual(default_name([]), "")


class ValidationTests(unittest.TestCase):
    def test_unavailable_when_no_binary(self):
        with mock.patch("logrotategen.cli.find_logrotate", return_value=None):
            state, detail = validate_config("x {\n}\n", "x")
        self.assertEqual(state, "unavailable")
        self.assertIn("not installed", detail)

    def test_failed_when_binary_rejects(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_fake_logrotate(tmp, 1, "error: bad config")
            with mock.patch.dict(os.environ, {"PATH": tmp}):
                state, detail = validate_config("x {\n}\n", "x")
        self.assertEqual(state, "failed")
        self.assertIn("bad config", detail)

    def test_passed_when_binary_accepts(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_fake_logrotate(tmp, 0)
            with mock.patch.dict(os.environ, {"PATH": tmp}):
                state, _ = validate_config("x {\n}\n", "x")
        self.assertEqual(state, "passed")

    def test_real_binary_accepts_a_generated_config(self):
        binary = find_logrotate()
        if not binary:
            self.skipTest("logrotate is not installed here")
        with tempfile.TemporaryDirectory() as tmp:
            log = os.path.join(tmp, "app.log")
            with open(log, "w", encoding="utf-8") as fh:
                fh.write("line\n")
            text = LogSpec(name="app", paths=[log], frequency="daily", rotate=3).render()
            state, detail = validate_config(text, "app")
        self.assertEqual(state, "passed", detail)


class CliTests(unittest.TestCase):
    def run_cli(self, argv):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(argv)
        return code, buf.getvalue()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = os.path.join(self.tmp.name, "app.log")
        with open(self.log, "w", encoding="utf-8") as fh:
            fh.write("line\n")

    def tearDown(self):
        self.tmp.cleanup()

    def test_no_path_is_usage_error(self):
        code, _ = self.run_cli(["--daily"])
        self.assertEqual(code, 3)

    def test_two_frequencies_refused(self):
        code, _ = self.run_cli(["--path", self.log, "--daily", "--weekly"])
        self.assertEqual(code, 3)

    def test_missing_log_without_missingok_refused(self):
        code, _ = self.run_cli(["--path", os.path.join(self.tmp.name, "nope.log"), "--daily"])
        self.assertEqual(code, 3)

    def test_missing_log_with_missingok_is_allowed(self):
        code, out = self.run_cli(["--path", os.path.join(self.tmp.name, "later.log"),
                                  "--daily", "--missingok", "--json"])
        self.assertIn(code, (0, 1))
        payload = json.loads(out)
        self.assertIn("missingok", payload["config"])

    def test_json_shape(self):
        code, out = self.run_cli(["--path", self.log, "--daily", "--rotate", "5", "--json"])
        payload = json.loads(out)
        self.assertEqual(payload["tool"], "logrotategen")
        self.assertIn(payload["validation"], ("passed", "unavailable", "failed"))
        self.assertIn("rotate 5", payload["config"])
        self.assertIn(code, (0, 1))

    def test_failed_validation_prints_no_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_fake_logrotate(tmp, 1, "error: nope")
            with mock.patch.dict(os.environ, {"PATH": tmp}):
                code, out = self.run_cli(["--path", self.log, "--daily"])
        self.assertEqual(code, 1)
        self.assertIn("VALIDATION FAILED", out)
        self.assertNotIn("rotate 7", out)

    def test_out_directory_only_written_when_valid(self):
        with tempfile.TemporaryDirectory() as outdir:
            code, _ = self.run_cli(["--path", self.log, "--daily", "--out", outdir])
            written = os.listdir(outdir)
            if code == 0:
                self.assertEqual(written, ["app"])
            else:
                self.assertEqual(written, [])


class ExitCodeTests(unittest.TestCase):
    def test_bad_flag_exits_three(self):
        import contextlib
        import io
        with self.assertRaises(SystemExit) as caught:
            with contextlib.redirect_stderr(io.StringIO()):
                main(["--nonsense-flag"])
        self.assertEqual(caught.exception.code, 3)


if __name__ == "__main__":
    unittest.main()
