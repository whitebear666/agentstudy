"""输出只含计数的菜单推荐采纳率统计。"""

from __future__ import annotations

import argparse

import database


def main() -> None:
    parser = argparse.ArgumentParser(description="汇总菜单推荐采纳率，不输出账号或菜名")
    parser.add_argument("--days", type=int, default=30, help="统计窗口，默认30天")
    parser.add_argument("--user-id", type=int, help="可选：仅统计指定账号")
    args = parser.parse_args()
    stats = database.menu_adoption_stats(user_id=args.user_id, days=args.days)
    rate = "暂无数据" if stats["adoption_rate_percent"] is None else f"{stats['adoption_rate_percent']:.1f}%"
    print(f"统计周期：近{stats['window_days']}天")
    print(f"推荐次数：{stats['recommendations']}")
    print(f"采纳次数：{stats['adopted']}")
    print(f"标记未吃：{stats['skipped']}")
    print(f"推荐采纳率：{rate}")


if __name__ == "__main__":
    main()
