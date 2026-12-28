from fractions import Fraction
from hashlib import sha256
from itertools import combinations, product
import json
from pathlib import Path
import unittest

import kivrenza
from kivrenza_verify import verify, canonical, recompute, FORMAT
from kvz_challenge import reversal
from kvz_frontend import expand_challenge
from test_threshold import alternatives

SOURCE = Path("retain.kvz").read_text()


class RetentionTests(unittest.TestCase):
    def test_threshold_sql(self):
        for floor in (1, 2, 3):
            result = kivrenza.run_text(SOURCE.replace("least 2", f"least {floor}"))
            allowed = [r for r in alternatives() if r[4] >= floor]
            for key, status in [("minimum","reversal"), ("first_tie","tie")]:
                self.assertEqual(result[key], min((r[0] for r in allowed if r[-1]==status), default=None))
            self.assertEqual(result["effective_limit"], 3-floor)
            self.assertGreaterEqual(result["remaining_target"], floor)

    def test_explicit_and_short(self):
        a = kivrenza.run_text(SOURCE)
        b = kivrenza.run_text(expand_challenge(SOURCE))
        for r in (a,b):
            r.pop("program_sha256")
        self.assertEqual(a,b)
        self.assertNotEqual(a["contract_sha256"], kivrenza.run("threshold.kvz")["contract_sha256"])
        with self.assertRaisesRegex(ValueError,"between 1 and 3"):
            kivrenza.run_text(SOURCE.replace("least 2","least 4"))

    def test_package(self):
        blob = kivrenza.export_evidence("retain.kvz", True)
        self.assertEqual(verify(blob)["remaining_target"], 2)
        for key, value in [("minimum_retained",1), ("minimum_retained",True), ("format",FORMAT)]:
            p = json.loads(blob)
            payload = p["payload"]
            if key == "format":
                payload[key] = value
            else:
                payload["comparison"][key] = value
            p["sha256"] = sha256(canonical(payload)).hexdigest()
            with self.assertRaises(ValueError):
                verify(canonical(p))
        self.assertEqual(kivrenza.export_evidence("reversal.kvz"), Path("reversal.evidence.json").read_bytes())

    def test_grid(self):
        for values in product((-2,-1,0,1,2),repeat=4):
            if not sum(values):
                continue
            op = "<" if sum(values)<0 else ">"
            raw = ("g,x\nB,0\n"+"".join(f"A,{v}\n" for v in values)).encode()
            for floor in range(1,5):
                for budget in (0,1,4):
                    expected = next((k for k in range(1,min(budget,4-floor)+1)
                                     if any(sum(kept)*sum(values)<0
                                            for kept in combinations(values,4-k))), None)
                    result = reversal(list(enumerate(map(Fraction,values),2)),Fraction(),op,budget,floor)
                    checked = recompute(dict(group="g",field="x",target="A",reference="B",
                                             operator=op,limit=budget,minimum_retained=floor),raw)
                    self.assertEqual(result["minimum"],expected)
                    self.assertEqual(checked["minimum"],expected)
                    self.assertEqual(checked["after"],result["current"])
                    self.assertEqual(checked["remaining_target"],result["remaining_target"])
