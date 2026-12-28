from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from kivrenza import run, run_text
from kivrenza_play import execute, GALLERY


class Modules(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(dir=".")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def test_gallery(self):
        r = run("coverage.kvz")
        self.assertEqual(r["results"]["coverage"]["mean"], "75")
        self.assertEqual(set(r["module_sha256"]), {"rates.kvz", "ratios.kvz"})
        self.assertEqual(r, execute({"source": GALLERY["examples"]["coverage.kvz"]}))

    def test_trace(self):
        with self.assertRaisesRegex(ValueError, r"line 5: rates.kvz, line 5 in percent_of: ratios.kvz, line 2 in ratio: require whole > 0 failed"):
            run_text(GALLERY["examples"]["coverage.kvz"].replace("24", "0"))

    def test_diamond(self):
        for name in ("left", "right"):
            (self.base/f"{name}.kvz").write_text('import "base.kvz"\ndefine '+name+'(x) {\nreturn twice(x)\n}')
        common = self.base/"base.kvz"
        common.write_text("define twice(x) {\nreturn 2*x\n}")
        code = 'import "left.kvz"\nimport "right.kvz"\nreveal left(1)+right(2)'
        r = run_text(code,base_dir=self.base)
        self.assertEqual(r["outputs"]["0"]["mean"],"6")
        self.assertEqual(len(r["module_sha256"]),3)
        common.write_text(common.read_text()+"\n# change")
        self.assertNotEqual(r["module_sha256"],run_text(code,base_dir=self.base)["module_sha256"])

    def test_cycle(self):
        for name, other in [("a","b"),("b","a")]:
            (self.base/f"{name}.kvz").write_text(f'import "{other}.kvz"')
        with self.assertRaisesRegex(ValueError,"a.kvz -> b.kvz -> a.kvz"):
            run_text('import "a.kvz"',base_dir=self.base)

    def test_bounds(self):
        code = "define rate(x) {\nrequire x >= 0.1\nrequire x < 1\nreturn x*10\n}\n"
        self.assertEqual(run_text(code+"reveal rate(0.1)")["outputs"]["0"]["mean"],"1")
        for value in ["1","-1","0.09999999999999999999"]:
            with self.assertRaisesRegex(ValueError,"failed"):
                run_text(code+"reveal rate("+value+")")
        with self.assertRaisesRegex(ValueError,"certain"):
            run_text(code+"a : uncertain = 0.5 +/- 0.1\nreveal rate(a)")

    def test_module_boundary(self):
        for bad in ['reveal 3', 'let y = 4', 'import "../secret.kvz"',
                    'define f(a) {\nrequire typo > 0\nreturn a\n}',
                    'define f(a) {\nreturn a\nrequire a > 0\n}']:
            (self.base/"bad.kvz").write_text(bad)
            with self.assertRaisesRegex(ValueError, "bad.kvz"):
                run_text('import "bad.kvz"', base_dir=self.base)
