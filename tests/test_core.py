# -*- coding: utf-8 -*-
import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon" / "globalPlugins" / "giftDraw"))
import core  # noqa: E402


def mk(names=("ก", "ข", "ค"), path=None):
    d = core.Draw(path, rng=random.Random(1))
    for n in names:
        d.add_name(n)
    return d


class T(unittest.TestCase):
    def test_add_and_clean(self):
        d = core.Draw()
        self.assertEqual(d.add_name("  สมชาย   ใจดี "), ("ok", "สมชาย ใจดี"))
        self.assertEqual(d.add_name("   ")[0], "empty")
        self.assertEqual(d.add_name("สมชาย ใจดี")[0], "duplicate")
        self.assertEqual(d.names, ["สมชาย ใจดี"])

    def test_remove(self):
        d = mk()
        self.assertEqual(d.remove_name(1), "ข")
        self.assertEqual(d.names, ["ก", "ค"])
        self.assertIsNone(d.remove_name(9))

    def test_split_name(self):
        self.assertEqual(core.split_name("น้ำ|นาม"), ("น้ำ", "นาม"))
        self.assertEqual(core.split_name("ก"), ("ก", "ก"))
        self.assertEqual(core.split_name("ก|"), ("ก", "ก"))

    def test_draw_no_repeat_until_empty(self):
        d = mk()
        got = [d.draw()["entry"] for _ in range(3)]
        self.assertEqual(sorted(got), ["ก", "ข", "ค"])
        self.assertIsNone(d.draw())
        self.assertEqual([w["number"] for w in d.winners], [1, 2, 3])

    def test_pick_does_not_change_state(self):
        d = mk()
        e = d.pick()
        self.assertIn(e, d.names)
        self.assertEqual(len(d.names), 3)
        w = d.confirm(e)
        self.assertEqual(len(d.names), 2)
        self.assertEqual(w["number"], 1)

    def test_return_winner(self):
        d = mk()
        d.draw(); d.draw()
        w = d.return_winner(0)
        self.assertIsNotNone(w)
        self.assertEqual(len(d.winners), 1)
        self.assertEqual(d.winners[0]["number"], 1)
        self.assertEqual(len(d.names), 2)

    def test_winner_cannot_be_added_again(self):
        d = mk(("ก",))
        d.draw()
        self.assertEqual(d.add_name("ก")[0], "duplicate")

    def test_reset(self):
        d = mk()
        d.draw(); d.draw(); d.reset_winners()
        self.assertEqual(sorted(d.names), ["ก", "ข", "ค"])
        self.assertEqual(d.winners, [])

    def test_persist(self):
        p = Path(tempfile.mkdtemp()) / "s.json"
        d = mk(path=p)
        d.draw()
        d2 = core.Draw(p)
        self.assertEqual(d2.names, d.names)
        self.assertEqual(len(d2.winners), 1)

    def test_text(self):
        d = mk(("น้ำ|นาม",))
        w = d.draw()
        self.assertEqual(d.announce_text(w), "ผู้โชคดีคนที่ 1 คือ นาม")
        self.assertEqual(w["name"], "น้ำ")

    def test_fairness_roughly_uniform(self):
        counts = {"ก": 0, "ข": 0, "ค": 0}
        d = core.Draw()
        for _ in range(3000):
            d.names = ["ก", "ข", "ค"]
            counts[d.pick()] += 1
        for v in counts.values():
            self.assertGreater(v, 800)


if __name__ == "__main__":
    unittest.main()


class Sched(unittest.TestCase):
    def test_sum_and_growth(self):
        for total in (3.0, 8.0, 19.0, 30.0):
            g = core.slow_schedule(total)
            self.assertAlmostEqual(sum(g), total, places=6)
            self.assertTrue(all(g[i] <= g[i + 1] + 1e-9 for i in range(len(g) - 1)))
            self.assertGreaterEqual(g[0], 0.2)
            self.assertLessEqual(g[-1], max(3.2, total))

    def test_very_short(self):
        self.assertEqual(core.slow_schedule(0.5), [0.5])


if __name__ == "__main__":
    unittest.main()


class Wheel(unittest.TestCase):
    def test_sector_index(self):
        self.assertEqual(core.sector_index(0, 4), 0)
        self.assertEqual(core.sector_index(-10, 4), 0)     # moved counterclockwise 10 deg: still sector 0
        self.assertEqual(core.sector_index(90, 4), 3)      # wheel turned 90 cw: sector 3 reaches the top
        self.assertEqual(core.sector_index(360 * 5 + 1, 4), 3)

    def test_landing_exact(self):
        rng = random.Random(3)
        for n in (1, 2, 3, 7, 20, 60):
            for total in (3.0, 8.0, 19.0):
                for idx in range(n):
                    th0 = rng.uniform(0, 3600)
                    j = rng.uniform(-0.35, 0.35)
                    D, k = core.landing_plan(th0, idx, n, 300.0, total, j)
                    self.assertGreater(D, 0)
                    fin = core.wheel_angle(th0, D, k, 1.0)
                    self.assertEqual(core.sector_index(fin, n), idx)

    def test_speed_matches_and_monotonic(self):
        th0 = 123.0
        D, k = core.landing_plan(th0, 5, 12, 300.0, 19.0, 0.1)
        self.assertAlmostEqual(D * k / 19.0, 300.0, places=6)
        self.assertGreater(k, 1.5)
        self.assertLess(k, 6.0)
        prev = th0
        for i in range(1, 101):
            a = core.wheel_angle(th0, D, k, i / 100.0)
            self.assertGreaterEqual(a, prev)
            prev = a


if __name__ == "__main__":
    unittest.main()


class BookT(unittest.TestCase):
    def test_default_and_add(self):
        b = core.Book()
        self.assertEqual(b.titles(), ["ชุดที่ 1"])
        self.assertEqual(b.add_set("จับรางวัล"), "ok")
        self.assertEqual(b.cur, 1)
        self.assertEqual(b.add_set(" จับรางวัล "), "duplicate")
        self.assertEqual(b.add_set("  "), "empty")

    def test_sets_are_independent_and_persist(self):
        p = Path(tempfile.mkdtemp()) / "b.json"
        b = core.Book(p, rng=random.Random(1))
        b.current.add_name("ก"); b.current.add_name("ข")
        b.add_set("ของขวัญ")
        b.current.add_name("ค")
        b.current.draw()
        b.select(0)
        b.current.draw()
        b2 = core.Book(p)
        self.assertEqual(b2.titles(), ["ชุดที่ 1", "ของขวัญ"])
        self.assertEqual(b2.cur, 0)
        self.assertEqual(len(b2.sets[0].winners), 1)
        self.assertEqual(len(b2.sets[0].names), 1)
        self.assertEqual(len(b2.sets[1].winners), 1)
        self.assertEqual(b2.sets[1].names, [])

    def test_switch_back_keeps_everything(self):
        b = core.Book(rng=random.Random(2))
        for n in ("ก", "ข", "ค"):
            b.current.add_name(n)
        b.add_set("ของขวัญ")
        b.current.add_name("ง")
        b.select(0)
        self.assertEqual(b.current.names, ["ก", "ข", "ค"])
        b.select(1)
        self.assertEqual(b.current.names, ["ง"])

    def test_rename_delete(self):
        b = core.Book()
        b.add_set("ข"); b.add_set("ค")
        self.assertEqual(b.rename_set(1, "ข2"), "ok")
        self.assertEqual(b.rename_set(2, "ข2"), "duplicate")
        b.select(2)
        self.assertEqual(b.delete_set(1), "ok")
        self.assertEqual(b.current.name, "ค")
        self.assertEqual(b.delete_set(1), "ok")
        self.assertEqual(b.delete_set(0), "last")

    def test_migrates_old_file(self):
        p = Path(tempfile.mkdtemp()) / "old.json"
        p.write_text('{"names": ["ก","ข"], "winners": []}', encoding="utf-8")
        b = core.Book(p)
        self.assertEqual(b.titles(), ["ชุดที่ 1"])
        self.assertEqual(b.current.names, ["ก", "ข"])


if __name__ == "__main__":
    unittest.main()
