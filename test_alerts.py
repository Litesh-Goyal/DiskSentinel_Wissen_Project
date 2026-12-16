import unittest
from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory
from alerts import evaluate, run, load_data


def records(values, inodes=None, days=None):
    return [(date(2026, 9, 1) + timedelta(days=i), D(v), D(100), D(n))
            for i, v, n in zip(days if days is not None else range(len(values)), values, inodes or [0]*len(values))]


def fired(values, rule, **kwargs):
    return [day.day for day, _ in evaluate(records(values, **kwargs), rule)]


class MonitorTests(unittest.TestCase):
    def test_hysteresis_boundary(self):
        self.assertEqual(fired([85, 90, 82, 85, 81, 85], dict(type='utilization_pct', threshold_pct=85, hysteresis_pct=3)), [1, 6])

    def test_growth_streak_and_rearm(self):
        self.assertEqual(fired([0, 10, 20, 30, 30, 40, 50], dict(type='daily_growth_gb', min_delta_gb=10, streak_days=2)), [3, 7])

    def test_missing_day_breaks_streak(self):
        self.assertEqual(fired([0, 10, 20, 30], dict(type='daily_growth_gb', min_delta_gb=10, streak_days=2), days=[0, 1, 3, 4]), [])

    def test_forecast_full_window_and_rearm(self):
        self.assertEqual(fired([40, 60, 80, 90, 50, 70, 90], dict(type='days_to_full', lookback_days=2, max_days_left=1)), [3, 7])

    def test_forecast_nonpositive_growth(self):
        self.assertEqual(fired([100, 100, 99], dict(type='days_to_full', lookback_days=1, max_days_left=5)), [])

    def test_inode_crossing_not_initial_high(self):
        self.assertEqual(fired([40]*6, dict(type='inode_divergence', min_gap_pct=25), inodes=[70, 64, 65, 80, 64, 65]), [3, 6])

    def test_inode_missing_previous_day(self):
        self.assertEqual(fired([40,40], dict(type='inode_divergence', min_gap_pct=25), inodes=[60,70], days=[0,2]), [])

    def test_sample(self):
        root = Path(__file__).parent
        self.assertEqual([(str(d), i) for d,i,_,_ in run(root/'disk_usage.csv',root/'rules.json')], [('2026-09-03','1'),('2026-09-05','2'),('2026-09-06','3'),('2026-09-08','4')])

    def test_invalid_capacity_and_duplicate(self):
        with TemporaryDirectory() as folder:
            p = Path(folder)/'data.csv'
            header = 'date,host,used_gb,total_gb,inode_pct\n'
            for body in ['2026-09-01,a,0,0,0\n', '2026-09-01,a,1,2,0\n'*2]:
                p.write_text(header+body)
                with self.assertRaises(ValueError):
                    load_data(p)


if __name__ == '__main__':
    unittest.main()
