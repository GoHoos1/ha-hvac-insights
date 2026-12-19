import sys,unittest
sys.path.insert(0,"custom_components/hvac_insights")
from analytics import collect, report, replay, DAY


class Evidence(unittest.TestCase):
    def test_gap_and_unknown(self):
        a={}
        for t in (0,60,120,3600,3660):
            collect(a,dict(t=t,hour=1,inside=71,outside=None,mode="idle"))
        self.assertEqual(report(a,3660)["coverage"]["any"],[0,0,3,0,0,0])

    def test_replay(self):
        events=[(0,i,v) for i,v in enumerate(["idle",70,70,85,30])]+[(60,0,"heating"),(1260,0,"idle")]
        a=replay({},events,0,1320)
        replay(a,events,0,1320)
        self.assertEqual(report(a,1320)["coverage"]["30"],[20,0,1,1,0,0])

    def test_drift(self):
        a={"records":[[i*DAY,"heating","35",20-min(i//6,5),1,45,10,65,2,0,0,58] for i in range(36)]}
        r=report(a,36*DAY)
        self.assertTrue(r["flags"])
        self.assertEqual(r["curves"]["heating 35"]["reference"],20)
        self.assertFalse(report(a,36*DAY,30*DAY)["flags"])
        self.assertFalse(report(a,55*DAY)["flags"])

    def test_service(self):
        a={"records":[[i*DAY,"heating","35",10 if i<8 else 12,1,45,10] for i in range(16)],
           "events":[["service","filter"]],"event_times":{"service":8*DAY}}
        self.assertEqual(report(a,16*DAY)["comparisons"],[["service",7,20.0]])

    def test_weather(self):
        a={"records":[[i*DAY,"heating","35",20 if i<6 else 12,1,45,10,65,2,0 if i<6 else 700,0,58] for i in range(15)]}
        self.assertFalse(report(a,15*DAY)["flags"])

if __name__=="__main__":
    unittest.main()
