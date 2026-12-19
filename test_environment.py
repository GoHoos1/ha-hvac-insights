import sys,unittest
sys.path.insert(0,"custom_components/hvac_insights")
from environment import observe,context,model,summarize,LABELS

class Weather(unittest.TestCase):
    def test_windows(self):
        a={}
        for i in range(1440):
            x=dict(t=i*60,solar=300,rain=.1)
            observe(a,x)
        self.assertEqual(context(a,x)[:8],[300]*4+[.1,.3,.6,2.4])
        observe(a,dict(t=999999))
        self.assertIsNone(context(a,dict(t=999999))[0])

    def test_validation(self):
        rows=[([30,i%5]+[None]*(len(LABELS)-2),i%5,i//10) for i in range(100)]
        r=model(rows)
        self.assertEqual(r["held"],20)
        self.assertLess(r["weather"],r["base"])
        self.assertNotIn("weather",model(rows[:10]))
        self.assertEqual(r["weights"],model(rows[:80]+[(x,1000,d) for x,y,d in rows[80:]])["weights"])

    def test_grid(self):
        a={"records":[[10,"heating","35",10,2,20,9,85,1,410,.1,60]]}
        v=summarize(a)
        self.assertEqual(v["grid"]["35"],[0,0,0,1,0])
        self.assertEqual(v["bins"]["Wet 35"],[1,0,0])
        self.assertNotIn("Dry 35",v["bins"])

if __name__=="__main__":
    unittest.main()
