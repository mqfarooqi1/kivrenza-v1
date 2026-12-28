import unittest
from kivrenza_play import execute, GALLERY


def chart(data, tail="visualise score by team", op="sum"):
    program = f'''take "demo.csv"
summarise by team {{
    score = {op}(value)
}}
{tail}'''
    return execute(dict(source=program, upload=dict(name="demo.csv", content="team,value\n"+data)))["pipeline"]


class ChartTests(unittest.TestCase):
    def test_gallery(self):
        t = execute({"source": GALLERY["examples"]["chart.kvz"]})["pipeline"]
        self.assertEqual(t["chart"]["maximum"], "1250")
        self.assertEqual(t["ranking"]["stability"]["status"], "sensitive")
        self.assertTrue(t["chart"]["evidence"])
        self.assertEqual(t["rows"]["2"]["source_rows"], "2, 5")

    def test_scale(self):
        for data, zero, bars in [("A,-3\nB,1", .75, [-.75,.25]),
                                 ("A,0\nB,0", 0, [0,0]),
                                 ("A,-3\nB,-6", 1, [-.5,-1]),
                                 ("A,2\nB,4", 0, [.5,1]), ("",0,[])]:
            with self.subTest(data=data):
                t = chart(data)
                self.assertEqual(t["chart"]["zero"],zero)
                self.assertEqual([r["bar"] for r in t["rows"].values()],bars)

    def test_fraction(self):
        t = chart("A,0\nA,1\nB,2", op="mean")
        self.assertEqual(t["rows"]["1"]["values"]["score"],"1/2")
        self.assertEqual(t["rows"]["1"]["bar"],.25)

    def test_connected(self):
        program = GALLERY["examples"]["orders.kvz"].replace("reveal","visualise total by country\nshow evidence\nreveal")
        t = execute({"source":program})["pipeline"]
        self.assertEqual(t["rows"]["1"]["lookup_rows"],"2, 2, 3")
        self.assertNotIn("ranking",t)

    def test_status(self):
        for data, expected in [("A,5\nA,6\nB,1\nB,2","stable"),("A,1\nB,1","tied")]:
            t = chart(data, "rank score descending\nvisualise score by team\nhighlight unstable")
            self.assertEqual(t["ranking"]["stability"]["status"],expected)

    def test_invalid(self):
        for tail in ["visualise score by team\nhighlight unstable",
                     "visualise score by missing","visualise nope by team",
                     "visualise score by team\nshow evidence\nshow evidence",
                     "visualise score by team\nrank score ascending",
                     "show evidence"]:
            with self.subTest(tail=tail), self.assertRaises(ValueError):
                chart("A,1\nB,2",tail)
