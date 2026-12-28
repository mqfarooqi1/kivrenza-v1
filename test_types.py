import unittest
from kivrenza_play import execute, GALLERY


def query(data, body):
    return execute({"source": 'take "data.csv"\n' + body + '\nreveal',
                    "upload": {"name": "data.csv", "content": data}})["pipeline"]


class ValueTests(unittest.TestCase):
    def test_tickets(self):
        table = execute({"source": GALLERY["examples"]["tickets.kvz"]})["pipeline"]
        self.assertEqual(table["stages"]["3"]["source_rows"], "4")
        self.assertEqual(table["rows"]["2"]["values"], {"unit":"NORTH", "average":"3"})
        self.assertEqual(table["rows"]["2"]["source_rows"], "1, 2")

    def test_calendar(self):
        data = "a,b\n2024-02-28,2024-03-01\n2023-03-01,2023-02-28\n2024-02-29,2024-02-29"
        rows = query(data, "derive days = days_between(a, b)")["rows"]
        self.assertEqual([r["values"]["days"] for r in rows.values()], ["2", "-1", "0"])

    def test_bad_dates(self):
        for token in ["2023-02-29", "01/03/2024", "20240101", ""]:
            with self.subTest(token=token), self.assertRaisesRegex(ValueError, "line 2: row 1, column a"):
                query("a,b\n"+token+",2024-01-01", "derive d = days_between(a,b)")

    def test_missing(self):
        data = "id,x\n1,\n2,  \n3,NA\n4,0"
        for status, ids in [("missing",["1","2"]), ("present",["3","4"])]:
            rows = query(data, "keep x is "+status)["rows"]
            self.assertEqual([r["source_rows"] for r in rows.values()], ids)

    def test_fill(self):
        t = query("id,x\n1,\n2,0", "fill x with 0.25\nderive y = x * 4")
        self.assertEqual(t["rows"]["1"]["values"]["y"], "1")
        self.assertEqual(t["rows"]["2"]["values"]["y"], "0")
        self.assertEqual(t["stages"]["2"]["filled"], 1)

    def test_hash_in_text(self):
        t = query("id,x\n1,\n2, OTHER ", 'fill x with "A#1" # note\nderive y = lower(trim(x))\nkeep y == "a#1"')
        self.assertEqual(list(t["rows"]), ["1"])
        self.assertEqual(t["rows"]["1"]["values"]["x"], "A#1")

    def test_typo_even_if_empty(self):
        with self.assertRaisesRegex(ValueError, "Did you mean opened"):
            query("opened,closed\n", "derive d = days_between(opend, closed)")
