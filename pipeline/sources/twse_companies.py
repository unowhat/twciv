"""Listed companies of the Taiwan Stock Exchange: head-office address, shares issued and the latest closing price.

Market value = shares issued × closing price on the day of the download. The address is the registered head
office, which is where a company is counted, not where its plants are.
"""

from __future__ import annotations

import json

from ..core.source import Source, SourceInfo
from ._tw_towns import TownIndex

API = "https://openapi.twse.com.tw/v1"
PROFILES, PRICES = "company_profiles.json", "stock_day_all.json"


def _num(text) -> float | None:
    try:
        return float(str(text).replace(",", ""))
    except (TypeError, ValueError):
        return None


class TwseCompanies(Source):
    info = SourceInfo(
        id="twse_companies",
        title="Listed companies: profiles and daily closing prices (上市公司基本資料、每日收盤行情)",
        publisher="Taiwan Stock Exchange (臺灣證券交易所)",
        homepage="https://openapi.twse.com.tw/",
        license="Government Open Data License v1.0",
        description="Every company listed on the Taiwan Stock Exchange with its head-office address and shares "
        "issued, and the closing price of every stock on the latest trading day. Market value is shares issued "
        "times the closing price.",
        used_for=["The 20 largest listed companies by market value, at their head offices"],
    )

    def fetch(self, force=False):
        self.download(f"{API}/opendata/t187ap03_L", PROFILES, force=force)
        self.download(f"{API}/exchangeReport/STOCK_DAY_ALL", PRICES, force=force)

    def process(self):
        towns = TownIndex()
        profiles = json.loads((self.raw_dir / PROFILES).read_text(encoding="utf-8"))
        prices = json.loads((self.raw_dir / PRICES).read_text(encoding="utf-8"))
        close = {p["Code"]: _num(p["ClosingPrice"]) for p in prices}
        day = max(p["Date"] for p in prices)  # ROC date, e.g. 1151127
        date = f"{int(day[:-4]) + 1911}-{day[-4:-2]}-{day[-2:]}"
        out, unplaced = [], []
        for c in profiles:
            code, shares = c["公司代號"].strip(), _num(c["已發行普通股數或TDR原股發行股數"])
            price = close.get(code)
            if not shares or not price:
                continue
            town = towns.in_address(c["住址"])
            if town is None:
                unplaced.append(c["公司簡稱"])
            out.append({"code": code, "name": c["公司簡稱"].strip(), "full": c["公司名稱"].strip(), "industry": c["產業別"].strip(),
                        "address": c["住址"].strip(), "town": town, "shares": shares, "close": price, "cap": shares * price})
        out.sort(key=lambda c: -c["cap"])
        print(f"    {len(out)} companies priced on {date}; total market value NT${sum(c['cap'] for c in out) / 1e12:,.1f} trillion; "
              f"{len(unplaced)} without a township (foreign or unmatched address)")
        return {"vintage": f"{date} 收盤價 × 已發行股數", "_files": [PROFILES, PRICES], "date": date, "companies": out}
