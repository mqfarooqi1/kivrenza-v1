from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from kvz_pipeline import analyse
from kvz_stream import Stream
from benchmark_validation import SOURCE, generate


class ValidationStream(TestCase):
    def setUp(self):
        folder = TemporaryDirectory(dir=".")
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)

    def test_parity(self):
        source = Path("typed.kvz").read_text()
        for rule in ("order_id is unique", "order_id present"):
            program = source.replace("order_id is unique", rule).replace(
                "summarise by", "keep units > 1\nsummarise by")
            self.assertEqual(analyse(program, Path(".")), analyse(program, Path("."), stream=False))

    def test_distant_duplicate(self):
        generate(self.base, 10001)
        result = analyse(SOURCE+" totals", self.base)["pipeline"]
        self.assertEqual(list(result["contract"]["rejected"]), ["1", "10001"])
        counts = {item["values"]["team"]: int(item["source_count"])
                  for item in result["rows"].values()}
        self.assertEqual(counts["T0"], 999)
        self.assertEqual(sum(counts.values()), 9999)
        self.assertEqual(result["rows"]["1"]["values"]["team"], "T1")

    def test_changed_input(self):
        generate(self.base, 5)
        original = Stream.index_keys

        def change(engine, indexes):
            digest = original(engine, indexes)
            generate(self.base, 6)
            return digest

        with mock.patch.object(Stream, "index_keys", change):
            with self.assertRaisesRegex(ValueError, "changed between"):
                analyse(SOURCE, self.base)

    def test_lost_groups(self):
        result = analyse(Path("impact.kvz").read_text(), Path("."))["pipeline"]
        self.assertEqual([(x["group"], x["accepted"], x["rejected"])
                          for x in result["contract"]["impact"].values()],
                         [("North", 2, 1), ("West", 0, 2), ("South", 0, 1)])
        self.assertEqual(len(result["rows"]), 1)
