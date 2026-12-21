import csv
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import compare


class ComparisonTests(unittest.TestCase):
    @patch("builtins.print")
    def test_published(self, log):
        compare.historical(Path(__file__).with_name("raw.csv"))
        for call, expected in zip(log.call_args_list[1:], ("28.10x", "-15.5%", "-14.9%"), strict=True):
            self.assertIn(expected, call.args[0])

    def test_missing_pair(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.csv"
            path.write_text("test,variant,round,objects,ms,bytes\ngeometry,forma,1,1,2,0\n")
            with self.assertRaisesRegex(ValueError, "paired"):
                compare.historical(path)

    @patch("subprocess.check_output", return_value=b"v 0 0 0\nf 1 2 3\n")
    def test_order_and_warmup(self, run):
        output = io.StringIO()
        compare.measure(["a", "b"], 2, output)
        self.assertEqual([c.args[0][0] for c in run.call_args_list], list("baabba") * 2)
        rows = list(csv.DictReader(io.StringIO(output.getvalue())))
        self.assertEqual(len(rows), 8)
        self.assertEqual({row["round"] for row in rows}, {"1", "2"})

    @patch("subprocess.check_output", side_effect=[b"v 0 0 0\nf 1 2 3", b"v 0 0 1\nf 1 2 3"])
    def test_equal_size_mismatch(self, run):
        with self.assertRaisesRegex(ValueError, "OBJ mismatch"):
            compare.measure(["a", "b"], 2, io.StringIO())


if __name__ == "__main__":
    unittest.main()
