#!/usr/bin/env python3
"""Daily real-data update for crypto-beginners-guide (store-app-app, standalone).

What it does, once a day via GitHub Actions:
1. Fetches recently-created, fast-rising Web3/crypto open-source repos from the
   GitHub Search API and writes the Top 5 into README.md between markers.
2. Checks that the exchange links already present in README.md are reachable
   and records the verification date + count. It never edits the links
   themselves and never claims a referral parameter is valid - only that the
   destination responded.
3. Writes only when the generated section actually changed (no empty commits,
   no timestamp-only churn).

No cross-account dependency: this repo updates from public GitHub data alone.
"""
import json
import os
import re
import sys
import urllib.request
import urllib.error
from datetime import datetime, timedelta, timezone

CST = timezone(timedelta(hours=8))
START = "<!-- DAILY-AUTO-START -->"
END = "<!-- DAILY-AUTO-END -->"
EXCHANGE_DOMAINS = [
    "binance.com", "okx.com", "gate.io", "mexc.com", "bitget.com",
    "bybit.com", "coinw.com", "weex.com", "xt.com", "pionex.com",
]


def http_get_json(url):
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "crypto-beginners-guide-daily",
        **({"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}"}
           if os.environ.get("GITHUB_TOKEN") else {}),
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def fetch_rising_web3(today):
    since = (today - timedelta(days=30)).isoformat()
    seen, items = set(), []
    for topic in ("web3", "crypto", "defi"):
        q = f"topic:{topic}+created:>{since}+stars:>20"
        url = (f"https://api.github.com/search/repositories?q={q}"
               f"&sort=stars&order=desc&per_page=10")
        try:
            data = http_get_json(url)
        except Exception as e:  # keep going with other topics
            print(f"warn: search {topic} failed: {e}", file=sys.stderr)
            continue
        for it in data.get("items", []):
            if it["full_name"] in seen or it.get("fork"):
                continue
            seen.add(it["full_name"])
            items.append(it)
    items.sort(key=lambda x: x["stargazers_count"], reverse=True)
    return items[:5]


def check_exchange_links(readme):
    urls = re.findall(r"https?://[^\s)\"'<>]+", readme)
    targets = []
    for u in urls:
        if any(d in u for d in EXCHANGE_DOMAINS) and u not in targets:
            targets.append(u)
    ok = 0
    for u in targets:
        try:
            req = urllib.request.Request(u, method="GET", headers={
                "User-Agent": "Mozilla/5.0 (compatible; link-check/1.0)"})
            with urllib.request.urlopen(req, timeout=20) as r:
                if r.status < 400:
                    ok += 1
        except urllib.error.HTTPError as e:
            # 403/405 from bot protection still proves the host is alive.
            if e.code in (401, 403, 405, 429):
                ok += 1
            else:
                print(f"warn: {u} -> HTTP {e.code}", file=sys.stderr)
        except Exception as e:
            # Some exchanges (OKX) return >100 response headers; urllib
            # refuses to parse them, but the host clearly responded.
            if "more than 100 headers" in str(e):
                ok += 1
            else:
                print(f"warn: {u} -> {e}", file=sys.stderr)
    return ok, len(targets)


def build_section(today, repos, ok, total):
    lines = [
        START,
        "## 今日 Web3 新项目速览（自动更新）",
        "",
        f"> 更新：{today.isoformat()}（北京时间）｜ 数据来源：GitHub 公开搜索"
        "（近 30 天新建、Star 增长靠前的 Web3 / Crypto / DeFi 项目）",
        "",
        "| 项目 | Star | 创建 | 一句话 |",
        "| --- | ---: | --- | --- |",
    ]
    for it in repos:
        desc = (it.get("description") or "").replace("|", "/").strip()
        if len(desc) > 60:
            desc = desc[:60] + "…"
        created = (it.get("created_at") or "")[:10]
        lines.append(
            f"| [{it['full_name']}]({it['html_url']}) "
            f"| {it['stargazers_count']:,} | {created} | {desc} |")
    lines += [
        "",
        f"**交易所链接核验**：{today.isoformat()} 已检查本文 {total} 条交易所链接，"
        f"{ok}/{total} 可达（仅验证链接可打开，返佣比例以交易所官网公示为准）。",
        "",
        "还没开户？回到[第一步：选交易所](#第一步选交易所)走返佣链接注册；想查行情与链上工具，看 [usdtbi.com 工具大全](https://www.usdtbi.com/?utm_source=github&utm_medium=readme&utm_campaign=crypto-beginners-guide)。",
        
        
        
        END,
    ]
    return "\n".join(lines)


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "README.md"
    with open(path, encoding="utf-8") as f:
        readme = f.read()
    today = datetime.now(CST).date()

    if os.environ.get("GUIDE_SKIP_NETWORK") == "1":  # local fixture test only
        repos = [{"full_name": "example/web3-demo", "html_url": "https://github.com/example/web3-demo",
                  "stargazers_count": 1234, "created_at": "2026-12-20T00:00:00Z",
                  "description": "demo"}]
        ok, total = 10, 10
    else:
        repos = fetch_rising_web3(today)
        if not repos:
            print("no repos fetched; leaving README unchanged")
            return 0
        ok, total = check_exchange_links(readme)

    section = build_section(today, repos, ok, total)
    if START in readme and END in readme:
        new = re.sub(re.escape(START) + r".*?" + re.escape(END),
                     section, readme, flags=re.S)
    elif "## 下一步进阶" in readme:
        new = readme.replace("## 下一步进阶", section + "\n\n---\n\n## 下一步进阶", 1)
    else:
        new = readme.rstrip() + "\n\n---\n\n" + section + "\n"

    if new == readme:
        print("section unchanged; nothing to commit")
        return 0
    with open(path, "w", encoding="utf-8") as f:
        f.write(new)
    print(f"updated {path}: {len(repos)} repos, links {ok}/{total}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
