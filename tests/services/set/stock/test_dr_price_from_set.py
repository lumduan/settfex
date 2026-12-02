"""2.0.0: a DR's price comes from SET alone, and settfex names no third-party price source.

Until 2.0.0, ``Stock.get_latest_price()`` silently priced a DR from a third-party chart scanner
(an "indicative" fair value). That service was removed at the data owner's request, and
the operator committed to publishing no software that accesses it. These tests pin both
halves: what a DR price is now, and that the package holds no reference to the old source.
"""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

import settfex
from settfex.services.set.stock import Stock
from settfex.services.set.stock.chart_quotation import ChartQuotation, Quotation
from settfex.services.set.stock.profile_dr import DrProfile

PACKAGE_ROOT = Path(settfex.__file__).resolve().parent

#: Spelled in pieces so this file never carries the name it forbids in the package.
_FORBIDDEN = "trading" + "view"

_CHART: dict[str, Any] = {
    "prior": 4.94,
    "intermissions": [],
    "quotations": [
        {
            "datetime": "2026-12-02T10:30:00+07:00",
            "localDatetime": "2026-12-02T10:30:00",
            "price": 4.92,
            "volume": 1200,
            "value": 5904.0,
            "change": -0.02,
            "percentChange": -0.4,
        },
    ],
}


def _patched_chart() -> Any:
    return patch(
        "settfex.services.set.stock.chart_quotation.ChartQuotationService.fetch_chart_quotation",
        AsyncMock(return_value=ChartQuotation.model_validate(_CHART)),
    )


def _forbid_dr_profile() -> Any:
    return patch(
        "settfex.services.set.stock.profile_dr.DrProfileService.fetch_dr_profile",
        AsyncMock(side_effect=AssertionError("get_latest_price must not consult the DR profile")),
    )


def _mentions(root: Path) -> list[str]:
    """Every ``file:line`` under ``root`` whose source names the removed source (any case)."""
    return [
        f"{path.relative_to(root)}:{n}"
        for path in sorted(root.rglob("*.py"))
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if _FORBIDDEN in line.lower()
    ]


class TestThePackageNamesNoThirdPartyPriceSource:
    def test_no_file_in_the_package_mentions_it(self) -> None:
        hits = _mentions(PACKAGE_ROOT)
        assert hits == [], f"settfex must not reference {_FORBIDDEN!r} (2.0.0): {hits}"

    def test_the_scan_finds_a_planted_mention(self, tmp_path: Path) -> None:
        """The guard above is only a guard if the SAME scan can fail: run it on a planted file."""
        (tmp_path / "pkg").mkdir()
        (tmp_path / "pkg" / "ok.py").write_text("X = 1\n", encoding="utf-8")
        (tmp_path / "pkg" / "bad.py").write_text(
            f"# docstring only\nURL = 'https://scanner.{_FORBIDDEN.title()}.com'\n",
            encoding="utf-8",
        )
        assert _mentions(tmp_path / "pkg") == ["bad.py:2"]

    def test_the_removed_api_is_gone(self) -> None:
        with pytest.raises(ModuleNotFoundError):
            importlib.import_module("settfex.services.set.stock.dr_indicative_price")
        assert not hasattr(settfex, "get_dr_indicative_price")
        for name in ("get_indicative_price", "dr_indicative_price_service"):
            assert not hasattr(Stock, name), name
        assert not hasattr(Stock, "get_" + _FORBIDDEN + "_url")
        assert not hasattr(DrProfile, _FORBIDDEN + "_url")


@pytest.mark.asyncio
class TestADrIsPricedFromSet:
    async def test_the_latest_price_is_sets_traded_price(self) -> None:
        with _patched_chart() as chart, _forbid_dr_profile():
            quote = await Stock("GOOG80").get_latest_price()
        assert type(quote) is Quotation, "a plain SET quotation, not a third-party fair value"
        assert quote is not None and (quote.price, quote.volume) == (4.92, 1200)
        chart.assert_awaited_once()

    @pytest.mark.parametrize("value", [True, False])
    async def test_prefer_dr_indicative_warns_and_changes_nothing(self, value: bool) -> None:
        with _patched_chart(), _forbid_dr_profile():
            baseline = await Stock("GOOG80").get_latest_price()
            with pytest.warns(DeprecationWarning, match="stock-latest-price-prefer-dr-indicative"):
                quote = await Stock("GOOG80").get_latest_price(prefer_dr_indicative=value)
        assert quote == baseline
