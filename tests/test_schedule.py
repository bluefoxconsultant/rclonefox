# SPDX-License-Identifier: GPL-3.0-or-later
import datetime
import unittest

from rclonefox import config, schedule


def at(day, hour, minute=0):
    """A time in the week of Monday 2026-12-21: day 0 is Monday."""
    return datetime.datetime(2026, 12, 21 + day, hour, minute)


class Rates(unittest.TestCase):
    def test_rates_read_the_way_rclone_reads_them(self):
        r = schedule.rate_bytes
        self.assertEqual(r("512k"), 512 * 1024)
        self.assertEqual(r("2.5M"), int(2.5 * 1024 ** 2))
        self.assertEqual(r("100"), 100 * 1024)          # a bare number is KiB
        self.assertEqual(r("1B"), 1)
        self.assertEqual(r(" off "), -1)
        for bad in ("", "fast", "1 MB/s", "-5M", "1M:off", "1 M", None):     # "1 M": a timetable to rclone
            self.assertIsNone(r(bad), bad)

    def test_a_schedule_limit_is_never_a_pause(self):
        self.assertTrue(schedule.valid_rate("1k"))
        self.assertFalse(schedule.valid_rate("1B"))
        self.assertFalse(schedule.valid_rate("0"))
        self.assertFalse(schedule.valid_rate("off"))


class Periods(unittest.TestCase):
    def sched(self, start, end, weekdays=False, on=True):
        return {"on": on, "from": start, "to": end, "rate": "1M", "weekdays": weekdays}

    def test_a_daytime_period(self):
        s = self.sched("08:00", "18:00")
        self.assertEqual(schedule.window_end(s, at(2, 8, 0)), at(2, 18))
        self.assertEqual(schedule.window_end(s, at(2, 17, 59)), at(2, 18))
        self.assertIsNone(schedule.window_end(s, at(2, 18, 0)))
        self.assertIsNone(schedule.window_end(s, at(2, 7, 59)))

    def test_a_period_past_midnight(self):
        s = self.sched("22:00", "06:30")
        self.assertEqual(schedule.window_end(s, at(2, 23)), at(3, 6, 30))
        self.assertEqual(schedule.window_end(s, at(3, 2)), at(3, 6, 30))
        self.assertIsNone(schedule.window_end(s, at(3, 12)))
        self.assertIsNone(schedule.window_end(s, at(3, 6, 30)))     # the end itself is outside

    def test_weekdays_only_counts_the_day_the_period_starts(self):
        night = self.sched("22:00", "06:00", weekdays=True)
        self.assertEqual(schedule.window_end(night, at(5, 2)), at(5, 6))     # Saturday 2:00, from Friday night
        self.assertIsNone(schedule.window_end(night, at(5, 23)))            # Saturday night
        self.assertIsNone(schedule.window_end(night, at(0, 2)))             # Monday 2:00, from Sunday night
        day = self.sched("08:00", "18:00", weekdays=True)
        self.assertIsNone(schedule.window_end(day, at(6, 10)))
        self.assertIsNotNone(schedule.window_end(day, at(4, 10)))

    def test_off_or_empty_periods_never_apply(self):
        self.assertIsNone(schedule.window_end(self.sched("08:00", "18:00", on=False), at(1, 10)))
        self.assertIsNone(schedule.window_end(self.sched("08:00", "08:00"), at(1, 8)))

    def test_hand_edits_are_repaired(self):
        cfg = config._repaired(dict(config.DEFAULTS, upload_schedule={"on": "yes", "from": "25:00", "to": "7:05",
                                                                       "rate": "fast", "weekdays": True},
                                    pause_until={"until": "soon", "mounts": ["A"]}))
        self.assertEqual(cfg["upload_schedule"], {"on": False, "from": "08:00", "to": "07:05", "rate": "1M",
                                                  "weekdays": True})
        self.assertEqual(cfg["pause_until"], {})
        self.assertEqual(config._repaired(dict(config.DEFAULTS, upload_schedule=[1]))["upload_schedule"],
                         schedule.DEFAULT_SCHEDULE)

    def test_a_pause_for_a_while(self):
        self.assertEqual(schedule.timed_pause({"until": 5.0, "mounts": ["A", 3]}), (5.0, ["A"]))
        for bad in ({}, None, {"until": True, "mounts": []}, {"until": 5, "mounts": "A"}):
            self.assertIsNone(schedule.timed_pause(bad))


if __name__ == "__main__":
    unittest.main()
