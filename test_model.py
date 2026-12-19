import sys, unittest
sys.path.insert(0,"custom_components/hvac_insights")
from model import learn


class Tests(unittest.TestCase):
    def setUp(self):
        self.d={}
        self.t=0
        self.cfg={"equipment":"Heat pump"}

    def run_mode(self,mode,n,delta=18,**opts):
        for i in range(n):
            self.t+=60
            x=dict(t=self.t,day="2026-01-01",mode=mode,inside=70+i/30,outside=35,supply=70+delta,target=72)
            x["return"]=70
            x.update(opts)
            v=learn(self.d,x,self.cfg)
        return v

    def train(self):
        for i in range(8):
            self.run_mode("idle",15)
            self.run_mode("heating",15)
        self.run_mode("idle",15)

    def test_learning(self):
        self.train()
        v=self.run_mode("heating",10)
        self.assertEqual(v["index"],100)
        self.assertEqual(v["samples"],8)
        self.assertAlmostEqual(v["table"]["heating 35"]["rate"],2,places=2)

    def test_aux(self):
        self.train()
        self.assertEqual(self.run_mode("heating",12,36)["detail"],"possible auxiliary")
        self.assertEqual(self.run_mode("heating",1,36,aux=True)["detail"],"confirmed auxiliary")

    def test_weather(self):
        self.train()
        self.assertIsNone(self.run_mode("heating",12,36,outside=12)["index"])

    def test_gap(self):
        self.run_mode("cooling",4,-15)
        self.t+=3600
        self.run_mode("idle",1)
        self.assertEqual(self.d["days"]["2026-01-01"]["cooling"],3)

    def test_missing(self):
        self.assertTrue(self.run_mode("unknown",6)["issues"])

    def test_alert(self):
        self.train()
        self.assertTrue(self.run_mode("heating",15,5)["issues"])

    def test_cooling(self):
        self.run_mode("idle",2)
        self.run_mode("cooling",20,-15)
        self.run_mode("idle",1)
        self.assertEqual(self.d["cycles"][-1]["split"],15)

    def test_short(self):
        for i in range(3):
            self.run_mode("idle",2)
            self.run_mode("heating",3)
        self.assertTrue(self.run_mode("idle",1)["issues"])


if __name__=="__main__":
    unittest.main()
