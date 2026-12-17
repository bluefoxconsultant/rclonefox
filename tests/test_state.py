# SPDX-License-Identifier: GPL-3.0-or-later
import time
import types
import unittest

from . import ROOT  # noqa: F401  (sets up the throwaway folders)
from rclonefox import state as S
from rclonefox.poller import Snapshot

T0 = time.monotonic()


def snap(t, ok=True, errors=0, last="", elapsed=None):
    s = Snapshot()
    s.t, s.ok = T0 + t, ok
    s.stats = {"elapsedTime": t if elapsed is None else elapsed, "errors": errors, "lastError": last}
    return s


def new_state():
    return S.MountState(types.SimpleNamespace(name="Work"), 600)


class Errors(unittest.TestCase):
    def test_upload_started_again_is_not_an_error(self):
        st = new_state()
        events = st.update(snap(100)) + st.update(snap(102, errors=1, last="report.odt: context canceled"))
        self.assertIn("superseded", events)
        self.assertNotIn("error", events)
        self.assertEqual(st.state, "idle")

    def test_real_error_is_told_and_shown(self):
        st = new_state()
        st.update(snap(100))
        self.assertEqual(st.update(snap(102, errors=1, last="507 Insufficient Storage")), ["error"])
        self.assertEqual(st.state, "errors")
        st.clear_errors()
        self.assertEqual(st.state, "idle")


class Answering(unittest.TestCase):
    def test_one_missed_poll_is_not_down(self):
        st = new_state()
        st.update(snap(100))
        st.update(snap(102, ok=False))
        self.assertNotEqual(st.state, "down")

    def test_down_after_the_grace_period(self):
        st = new_state()
        st.update(snap(100))
        st.update(snap(102, ok=False))
        events = st.update(snap(102 + S.DOWN_GRACE + 5, ok=False))
        self.assertIn("down", events)
        self.assertEqual(st.state, "down")

    def test_never_answered_is_down_at_once(self):
        st = new_state()
        st.update(snap(1, ok=False))
        self.assertEqual(st.state, "down")

    def test_new_process_is_a_restart(self):
        st = new_state()
        st.update(snap(100, elapsed=500))
        st.update(snap(102, ok=False))
        self.assertIn("restarted", st.update(snap(104, elapsed=3)))

    def test_restart_keeps_errors_the_new_process_reports(self):
        st = new_state()
        st.update(snap(100, elapsed=500))
        events = st.update(snap(110, errors=2, last="507 full", elapsed=3))
        self.assertIn("restarted", events)
        self.assertIn("error", events)

    def test_jitter_is_not_a_restart(self):
        st = new_state()
        st.update(snap(100, elapsed=500))
        events = st.update(snap(102, elapsed=498)) + st.update(snap(104, elapsed=504.5))
        self.assertNotIn("restarted", events)


if __name__ == "__main__":
    unittest.main()
