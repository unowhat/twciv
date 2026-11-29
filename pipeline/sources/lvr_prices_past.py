"""Home sale prices five years before the current ones: the same registry and the same rule as `lvr_prices`,
over the four seasons five years earlier. Used only for the change in price."""

from __future__ import annotations

from ..core.source import SourceInfo
from .lvr_prices import RULE, LvrPrices

PAST = ["109S4", "110S1", "110S2", "110S3"]  # 2020 Q4 - 2021 Q3, five years before lvr_prices' seasons


class LvrPricesPast(LvrPrices):
    SEASONS = PAST
    PERIOD = "2020 Q4 - 2021 Q3"
    info = SourceInfo(
        id="lvr_prices_past",
        title="Actual-price registration of real-estate sales, five years earlier (不動產買賣實價登錄批次資料)",
        publisher="Ministry of the Interior, Department of Land Administration (內政部地政司)",
        homepage="https://plvr.land.moi.gov.tw/DownloadOpenData",
        license="Government Open Data License v1.0",
        description="The median price per square metre of home sales in each township over the four seasons "
        f"{PAST[0]} - {PAST[-1]} (ROC year and quarter), five years before the current prices. " + RULE,
        used_for=["Change in home prices over five years"],
    )
