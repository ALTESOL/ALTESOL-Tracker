import tempfile
import unittest
from datetime import datetime, date, timedelta
from pathlib import Path
from tracker_core import Store, Tracker, Probe, format_time

ACTIVE=Probe(True,0)
AWAY=Probe(False,0)
IDLE=Probe(True,180)


class TrackerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/"test.sqlite3"
        self.store=Store(self.path)
        self.t=Tracker(self.store)
        self.d=date(2027,1,6)
        self.base=datetime(2027,1,6,12).timestamp()

    def tearDown(self):
        self.t.close()
        self.temp.cleanup()

    def tick(self,n,p=ACTIVE):
        return self.t.tick(p,self.base+n,1000+n)

    def test_active_only(self):
        self.tick(0);self.tick(1);self.tick(2)
        self.assertAlmostEqual(self.t.snapshot(self.d).today,2)
        self.tick(3,AWAY);self.tick(4,AWAY);self.tick(5)
        self.assertAlmostEqual(self.t.snapshot(self.d).today,2)
        self.tick(6)
        self.assertAlmostEqual(self.t.snapshot(self.d).today,3)

    def test_idle_limit_and_resume(self):
        self.tick(0,Probe(True,178))
        self.tick(1,Probe(True,179))
        self.assertEqual(self.tick(2,IDLE),"idle")
        self.tick(3,Probe(True,181))
        self.assertEqual(self.tick(4),"active")
        self.tick(5)
        self.assertAlmostEqual(self.t.snapshot(self.d).today,2)

    def test_sleep_is_not_billed(self):
        self.tick(0);self.tick(1);self.tick(3600);self.tick(3601)
        self.assertAlmostEqual(self.t.snapshot(self.d).today,2)

    def test_manual_pause_and_resume(self):
        self.tick(0);self.tick(1)
        self.t.set_paused(True)
        self.assertEqual(self.tick(2),"paused")
        self.tick(3)
        self.t.set_paused(False)
        self.tick(4);self.tick(5)
        self.assertAlmostEqual(self.t.snapshot(self.d).today,2)

    def test_midnight_split(self):
        self.base=datetime(2027,1,6,23,59,59).timestamp()
        self.tick(0);self.tick(2)
        self.assertAlmostEqual(self.t.snapshot(self.d).today,1)
        self.assertAlmostEqual(self.t.snapshot(self.d+timedelta(days=1)).today,1)

    def test_persistence(self):
        self.tick(0);self.tick(1);self.t.flush()
        other=Store(self.path)
        try:
            self.assertAlmostEqual(other.snapshot(self.d).today,1)
        finally:other.close()

    def test_statistics_and_streak(self):
        self.store.record({("2027-01-03",12):3700,("2027-01-04",10):4000,
                           ("2027-01-05",12):3600,("2027-01-06",12):1800})
        s=self.t.snapshot(self.d)
        self.assertEqual(s.today,1800)
        self.assertEqual(s.week,9400)
        self.assertEqual(s.month,13100)
        self.assertEqual(s.total,13100)
        self.assertEqual(s.streak,3)
        self.assertEqual(s.hourly[12],1800)

    def test_clock_change(self):
        self.tick(0)
        self.t.tick(ACTIVE, self.base+1000,1001)
        self.assertEqual(self.t.snapshot(self.d).today,0)

    def test_settings_storage(self):
        self.assertEqual(self.store.get("idle_minutes"),"3")
        self.store.set("idle_minutes","5")
        self.assertEqual(self.store.get("idle_minutes"),"5")

    def test_unavailable_not_billed(self):
        self.tick(0)
        self.assertEqual(self.tick(1,Probe(False,0,False)),"unavailable")
        self.tick(2)
        self.assertEqual(self.t.snapshot(self.d).today,0)


class DesignTests(unittest.TestCase):
    def test_format(self):
        self.assertEqual(format_time(9300,True),"02:35:00")
        self.assertEqual(format_time(9300),"2 ч 35 мин")

    def test_widget_and_export(self):
        import design
        from PIL import Image
        s=design.demo_snapshot()
        for state in design.STATUS:
            im=design.render_widget(s,state,20)
            self.assertEqual(im.size,(420,610))
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"out.png"
            design.export_card(s,p)
            with Image.open(p) as im:self.assertEqual(im.size,(1080,1920))


if __name__=="__main__":
    unittest.main()
