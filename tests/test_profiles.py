from unittest.mock import patch
from app.profiles import build_versions


def test_missing_evidence_cannot_pass_strict():
    row = dict(rvol=3, change_pct=5, high_hold_pct=90, intraday_verified=False,
               news=[], low_float=None)
    with patch('app.profiles.assess', side_effect=lambda r: r):
        versions = build_versions(dict(crypto=[row], indian_stocks=[], us_stocks=[]))
    assert versions['custom']['crypto'] == [row]
    assert versions['intraday']['crypto'] == []


def test_strict_requires_all_evidence():
    row = dict(rvol=3, change_pct=5, high_hold_pct=90, intraday_verified=True,
               news=[{'title': 'Recent headline'}], low_float=True)
    with patch('app.profiles.assess', side_effect=lambda r: r):
        versions = build_versions(dict(crypto=[], indian_stocks=[row], us_stocks=[]))
    assert versions['intraday']['indian_stocks'] == [row]


def test_nse_empty_provider_response_is_failure():
    import pandas as pd
    import pytest
    from app.scanner import scan_indian_stocks
    with patch('app.scanner.yf.download', return_value=pd.DataFrame()):
        with pytest.raises(ValueError, match='NSE market data unavailable'):
            scan_indian_stocks()
