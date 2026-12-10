import unittest
from unittest.mock import patch

import pandas as pd

from app import scanner


class USScannerTests(unittest.TestCase):
    def test_ranks_valid_us_candidate(self):
        rows = [{"Close": 5.0, "High": 5.2, "Low": 4.8, "Volume": 1_000_000} for _ in range(14)]
        rows.append({"Close": 5.5, "High": 5.6, "Low": 5.0, "Volume": 3_000_000})
        data = pd.concat({"TEST": pd.DataFrame(rows)}, axis=1)
        with patch.object(scanner, "US_UNIVERSE", ["TEST"]), patch.object(scanner.yf, "download", return_value=data):
            results = scanner.scan_us_stocks()
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].market, "US")
        self.assertEqual(results[0].rvol, 3.0)
        self.assertEqual(results[0].change_pct, 10.0)
        self.assertEqual(results[0].turnover, 16.5)

    def test_requires_fourteen_baseline_sessions(self):
        rows = [{"Close": 5.0, "High": 5.2, "Low": 4.8, "Volume": 1_000_000} for _ in range(13)]
        rows.append({"Close": 5.5, "High": 5.6, "Low": 5.0, "Volume": 3_000_000})
        data = pd.concat({"TEST": pd.DataFrame(rows)}, axis=1)
        with patch.object(scanner, "US_UNIVERSE", ["TEST"]), patch.object(scanner.yf, "download", return_value=data):
            with self.assertRaises(ValueError):
                scanner.scan_us_stocks()

    def test_us_failure_does_not_hide_other_markets(self):
        with patch.object(scanner, "scan_gainers", return_value={"markets": {}, "errors": {}}), patch.object(scanner, "scan_crypto", return_value=[]), patch.object(scanner, "scan_indian_stocks", return_value=[]), patch.object(scanner, "scan_us_stocks", side_effect=RuntimeError("provider down")):
            result = scanner.run_full_scan()
        self.assertEqual(result["us_stocks"], [])
        self.assertIn("us_stocks", result["errors"])
        self.assertNotIn("crypto", result["errors"])


if __name__ == "__main__":
    unittest.main()
