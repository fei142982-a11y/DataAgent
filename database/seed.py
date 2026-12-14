"""
确定性生成 DataAgent 高拟真电商与会员业务数据（2025-07-01 至 2026-06-30）。
内置真实业务趋势与异常彩蛋，供 Text-to-SQL 查询与异常波动归因 Agent 挖掘：
  1. 2025-11 双十一大促：单量与 GMV 激增约 65%，折扣上升导致毛利率小幅回落。
  2. 2026-03 华东区异常：智能家居爆款 SKU（SMH-001 智能扫拖机器人 X9）出现批次质量/物流破损，
     退款率飙升，导致 2026-03 净营收环比显著回落、华东区退款金额异常冲高。
  3. 2026-06 618 大促：抖音/小红书拉新及黑金会员高客单价带动营收创新高。
"""

from __future__ import annotations

import os
import random
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import psycopg
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[1]
load_dotenv(ROOT_DIR / "backend" / ".env")
SCHEMA_SQL_PATH = Path(__file__).resolve().parent / "01_schema_and_roles.sql"

DEFAULT_ADMIN_DSN = "postgresql://postgres:postgres@127.0.0.1:5432/dataagent"

REGIONS = [
    ("华东", "上海", "上海", "一线"),
    ("华东", "浙江", "杭州", "新一线"),
    ("华东", "江苏", "南京", "新一线"),
    ("华东", "江苏", "苏州", "新一线"),
    ("华北", "北京", "北京", "一线"),
    ("华北", "天津", "天津", "新一线"),
    ("华北", "山东", "青岛", "二线"),
    ("华南", "广东", "深圳", "一线"),
    ("华南", "广东", "广州", "一线"),
    ("华南", "福建", "厦门", "二线"),
    ("西南", "四川", "成都", "新一线"),
    ("西南", "重庆", "重庆", "新一线"),
    ("西南", "云南", "昆明", "二线"),
    ("东北", "黑龙江", "哈尔滨", "二线"),
    ("东北", "辽宁", "沈阳", "二线"),
    ("东北", "辽宁", "大连", "二线"),
]

CATEGORIES = [
    ("智能家居", "科技数码", Decimal("38.00")),
    ("数码配件", "科技数码", Decimal("45.00")),
    ("电脑办公", "科技数码", Decimal("28.00")),
    ("运动户外", "生活方式", Decimal("42.00")),
    ("美妆个护", "消费快消", Decimal("52.00")),
    ("母婴亲子", "家庭消费", Decimal("35.00")),
    ("食品饮料", "消费快消", Decimal("30.00")),
    ("服饰鞋靴", "时尚穿搭", Decimal("48.00")),
]

PRODUCTS_SPEC = [
    # (sku, name, category_name, brand, unit_price, cost_price, launch_date)
    ("SMH-001", "智能扫拖机器人 X9", "智能家居", "云迹智造", 2899, 1780, "2025-05-10"),
    ("SMH-002", "全自动智能门锁 Pro", "智能家居", "云迹智造", 1599, 920, "2025-04-01"),
    ("SMH-003", "空气净化器 Max 静音版", "智能家居", "清风物联", 1299, 760, "2025-06-01"),
    ("SMH-004", "智能恒温台灯 Lite", "智能家居", "清风物联", 299, 155, "2025-03-15"),
    ("SMH-005", "AI 语音控制中控屏", "智能家居", "星河互联", 799, 470, "2025-08-20"),
    ("DIG-001", "氮化镓 140W 多口快充头", "数码配件", "极电科技", 269, 132, "2025-02-10"),
    ("DIG-002", "主动降噪蓝牙耳机 Air3", "数码配件", "声浪音频", 599, 310, "2025-05-20"),
    ("DIG-003", "磁吸无线充电宝 10000mAh", "数码配件", "极电科技", 199, 98, "2025-01-12"),
    ("DIG-004", "雷电 4 扩展坞 11 合 1", "数码配件", "星河互联", 459, 240, "2025-04-18"),
    ("DIG-005", "人体工学静音鼠标 M7", "数码配件", "键语外设", 229, 110, "2025-03-08"),
    ("CMP-001", "27 英寸 4K Type-C 显示器", "电脑办公", "视界光电", 1899, 1320, "2025-05-01"),
    ("CMP-002", "铝坨坨三模机械键盘 75%", "电脑办公", "键语外设", 499, 285, "2025-06-12"),
    ("CMP-003", "轻薄便携固态硬盘 2TB", "电脑办公", "星河互联", 899, 640, "2025-02-22"),
    ("CMP-004", "人体工学办公椅 S5", "电脑办公", "舒坐家居", 1499, 960, "2025-03-30"),
    ("CMP-005", "高清 4K 自动对焦摄像头", "电脑办公", "视界光电", 369, 205, "2025-07-05"),
    ("SPT-001", "碳板马拉松竞速跑鞋", "运动户外", "疾风运动", 799, 430, "2025-04-12"),
    ("SPT-002", "三合一防风防水冲锋衣", "运动户外", "山野行者", 899, 480, "2025-08-01"),
    ("SPT-003", "智能心率 GPS 运动手表", "运动户外", "疾风运动", 1199, 670, "2025-06-08"),
    ("SPT-004", "超轻铝合金露营折叠椅", "运动户外", "山野行者", 249, 128, "2025-03-20"),
    ("SPT-005", "高密度防滑瑜伽垫 8mm", "运动户外", "轻氧生活", 159, 76, "2025-01-18"),
    ("BTY-001", "玻色因紧致修护精华 50ml", "美妆个护", "皙研实验室", 429, 185, "2025-04-05"),
    ("BTY-002", "氨基酸温和洁面慕斯", "美妆个护", "皙研实验室", 119, 48, "2025-02-14"),
    ("BTY-003", "高倍清透水感防晒乳", "美妆个护", "露晨美妆", 169, 72, "2025-03-01"),
    ("BTY-004", "高速负离子吹风机 H3", "美妆个护", "清风物联", 399, 195, "2025-05-25"),
    ("BTY-005", "神经酰胺保湿修护面霜", "美妆个护", "露晨美妆", 259, 112, "2025-06-15"),
    ("MOM-001", "恒温调奶器便携版", "母婴亲子", "暖芽母婴", 299, 175, "2025-03-11"),
    ("MOM-002", "超薄透气纸尿裤 L 码箱装", "母婴亲子", "暖芽母婴", 219, 138, "2025-01-05"),
    ("MOM-003", "儿童护眼防蓝光学习灯", "母婴亲子", "视界光电", 459, 270, "2025-07-15"),
    ("MOM-004", "食品级硅胶辅食餐具套装", "母婴亲子", "乐宝优品", 139, 78, "2025-02-28"),
    ("FOD-001", "冻干精品冷萃咖啡 30 颗装", "食品饮料", "北纬烘焙", 129, 82, "2025-01-20"),
    ("FOD-002", "每日综合坚果礼盒 30 袋", "食品饮料", "森味食光", 149, 98, "2025-03-10"),
    ("FOD-003", "0 糖气泡苏打水 24 瓶整箱", "食品饮料", "轻氧生活", 89, 56, "2025-04-22"),
    ("FOD-004", "高蛋白低脂鸡胸肉丸 12 袋", "食品饮料", "森味食光", 109, 69, "2025-05-12"),
    ("APP-001", "新疆长绒棉重磅纯色 T 恤", "服饰鞋靴", "素简衣橱", 139, 64, "2025-03-18"),
    ("APP-002", "90 白鸭绒轻薄羽绒服", "服饰鞋靴", "北境羽绒", 699, 345, "2025-09-15"),
    ("APP-003", "微弹垂感通勤西装裤", "服饰鞋靴", "素简衣橱", 259, 118, "2025-04-08"),
    ("APP-004", "头层牛皮德训休闲鞋", "服饰鞋靴", "步履工坊", 459, 225, "2025-05-05"),
    ("APP-005", "美利奴羊毛针织开衫", "服饰鞋靴", "北境羽绒", 399, 192, "2025-08-25"),
]

CAMPAIGNS = [
    ("2025暑期焕新季", "抖音", Decimal("0.10"), Decimal("180000"), date(2025, 7, 15), date(2025, 8, 15)),
    ("2025开学数码节", "小红书", Decimal("0.12"), Decimal("150000"), date(2025, 8, 25), date(2025, 9, 15)),
    ("2025国庆出游季", "微信裂变", Decimal("0.10"), Decimal("120000"), date(2025, 9, 28), date(2025, 10, 8)),
    ("2025双十一狂欢大促", "抖音", Decimal("0.22"), Decimal("650000"), date(2025, 10, 28), date(2025, 11, 15)),
    ("2025双十二年终返场", "小红书", Decimal("0.15"), Decimal("240000"), date(2025, 12, 8), date(2025, 12, 16)),
    ("2026年货节礼遇", "微信裂变", Decimal("0.12"), Decimal("280000"), date(2026, 1, 10), date(2026, 1, 28)),
    ("2026春季上新宠粉", "小红书", Decimal("0.10"), Decimal("160000"), date(2026, 3, 5), date(2026, 3, 20)),
    ("2026五一轻户外节", "抖音", Decimal("0.12"), Decimal("210000"), date(2026, 4, 26), date(2026, 5, 6)),
    ("2026年中618超级大促", "抖音", Decimal("0.20"), Decimal("580000"), date(2026, 5, 28), date(2026, 6, 20)),
]

CHANNELS = ["抖音", "小红书", "自然搜索", "微信裂变", "应用商店"]
CHANNEL_WEIGHTS = [0.30, 0.24, 0.20, 0.16, 0.10]
VIP_LEVELS = ["普通", "银卡", "金卡", "黑金"]
VIP_WEIGHTS = [0.54, 0.25, 0.14, 0.07]
AGE_GROUPS = ["18-24", "25-34", "35-44", "45+"]
AGE_WEIGHTS = [0.24, 0.42, 0.23, 0.11]
PAY_METHODS = ["微信支付", "支付宝", "银行卡", "花呗"]
PAY_WEIGHTS = [0.46, 0.36, 0.08, 0.10]


def ensure_database_exists(admin_dsn: str) -> None:
    """若目标数据库不存在，则先连默认 postgres 库自动创建（无需依赖 psql.exe）。"""
    from urllib.parse import urlparse, urlunparse

    parsed = urlparse(admin_dsn)
    target_db = parsed.path.lstrip("/") or "dataagent"
    bootstrap_dsn = urlunparse(parsed._replace(path="/postgres"))
    with psycopg.connect(bootstrap_dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s;", (target_db,))
            if cur.fetchone() is None:
                cur.execute(f'CREATE DATABASE "{target_db}" ENCODING \'UTF8\';')
                print(f"[DB CREATED] {target_db}")


def seed_database(admin_dsn: str) -> None:
    ensure_database_exists(admin_dsn)
    rng = random.Random(20261214)
    schema_sql = SCHEMA_SQL_PATH.read_text(encoding="utf-8")

    with psycopg.connect(admin_dsn, autocommit=False) as conn:
        with conn.cursor() as cur:
            # 1. 初始化 Schema、表与最小权限角色
            cur.execute(schema_sql)

            # 2. 清空业务表重新灌入（保持幂等，不删除已有的审计历史除非显式重置）
            cur.execute(
                """
                TRUNCATE TABLE
                    analytics.refunds,
                    analytics.order_items,
                    analytics.orders,
                    analytics.campaigns,
                    analytics.products,
                    analytics.categories,
                    analytics.users,
                    analytics.regions
                RESTART IDENTITY CASCADE;
                """
            )

            # 3. 写入区域
            region_ids: list[tuple[int, str]] = []
            for r in REGIONS:
                cur.execute(
                    """
                    INSERT INTO analytics.regions (region_name, province, city, city_tier)
                    VALUES (%s, %s, %s, %s)
                    RETURNING region_id, region_name
                    """,
                    r,
                )
                region_ids.append(cur.fetchone())

            # 区域下单权重（华东/华北/华南更高）
            region_weights = [
                1.8 if name == "华东" else 1.3 if name in ("华北", "华南") else 0.9
                for _, name in region_ids
            ]

            # 4. 写入类目
            cat_map: dict[str, int] = {}
            for cname, parent, margin in CATEGORIES:
                cur.execute(
                    """
                    INSERT INTO analytics.categories (category_name, parent_category, margin_target_pct)
                    VALUES (%s, %s, %s)
                    RETURNING category_id
                    """,
                    (cname, parent, margin),
                )
                cat_map[cname] = cur.fetchone()[0]

            # 5. 写入商品
            products: list[dict] = []
            smh001_product: dict | None = None
            for sku, pname, cname, brand, price, cost, launch in PRODUCTS_SPEC:
                cur.execute(
                    """
                    INSERT INTO analytics.products
                        (sku_code, product_name, category_id, brand, unit_price, cost_price, launch_date, is_active)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, TRUE)
                    RETURNING product_id
                    """,
                    (sku, pname, cat_map[cname], brand, Decimal(price), Decimal(cost), launch),
                )
                pid = cur.fetchone()[0]
                p = {
                    "id": pid,
                    "sku": sku,
                    "category": cname,
                    "price": Decimal(price),
                    "cost": Decimal(cost),
                }
                products.append(p)
                if sku == "SMH-001":
                    smh001_product = p

            # 6. 写入营销活动
            campaigns: list[dict] = []
            for cname, ch, disc, budget, sdate, edate in CAMPAIGNS:
                cur.execute(
                    """
                    INSERT INTO analytics.campaigns
                        (campaign_name, channel, discount_rate, budget, start_date, end_date)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING campaign_id
                    """,
                    (cname, ch, disc, budget, sdate, edate),
                )
                cid = cur.fetchone()[0]
                campaigns.append(
                    {
                        "id": cid,
                        "name": cname,
                        "discount_rate": disc,
                        "start": sdate,
                        "end": edate,
                    }
                )

            # 7. 写入 1,400 名注册用户（注册时间覆盖 2025-01 至 2026-06）
            users: list[dict] = []
            reg_start = datetime(2025, 1, 1, 0, 0, 0)
            reg_span_days = 540
            for idx in range(1, 1401):
                rid, rname = rng.choices(region_ids, weights=region_weights, k=1)[0]
                reg_dt = reg_start + timedelta(
                    days=rng.randint(0, reg_span_days),
                    seconds=rng.randint(0, 86399),
                )
                # 2026-05~06 抖音和小红书拉新占比提高
                if reg_dt >= datetime(2026, 5, 1):
                    ch = rng.choices(CHANNELS, weights=[0.38, 0.30, 0.14, 0.12, 0.06], k=1)[0]
                else:
                    ch = rng.choices(CHANNELS, weights=CHANNEL_WEIGHTS, k=1)[0]
                vip = rng.choices(VIP_LEVELS, weights=VIP_WEIGHTS, k=1)[0]
                gender = rng.choices(["F", "M", "U"], weights=[0.52, 0.45, 0.03], k=1)[0]
                age = rng.choices(AGE_GROUPS, weights=AGE_WEIGHTS, k=1)[0]
                username = f"user_{idx:05d}"
                cur.execute(
                    """
                    INSERT INTO analytics.users
                        (username, gender, age_group, region_id, channel, vip_level, registered_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    RETURNING user_id
                    """,
                    (username, gender, age, rid, ch, vip, reg_dt),
                )
                uid = cur.fetchone()[0]
                users.append(
                    {
                        "id": uid,
                        "region_id": rid,
                        "region_name": rname,
                        "vip": vip,
                        "registered_at": reg_dt,
                    }
                )

            # 8. 生成 2025-07-01 至 2026-06-30 共 12 个月订单、明细与退款
            # 每月基础订单量（反映自然增长 + 11 月双十一高峰 + 3 月小幅波动 + 6 月 618 高峰）
            monthly_counts = {
                (2025, 7): 540,
                (2025, 8): 580,
                (2025, 9): 610,
                (2025, 10): 650,
                (2025, 11): 1080,  # 双十一爆发
                (2025, 12): 760,
                (2026, 1): 710,
                (2026, 2): 620,    # 春节淡季小幅回落
                (2026, 3): 640,    # 异常彩蛋月：华东区智能家居高退款
                (2026, 4): 720,
                (2026, 5): 790,
                (2026, 6): 1020,   # 618 爆发
            }

            vip_order_weights = {
                "普通": 1.0,
                "银卡": 1.6,
                "金卡": 2.4,
                "黑金": 3.5,
            }

            order_seq = 1
            total_orders = 0
            total_items = 0
            total_refunds = 0

            for (year, month), count in monthly_counts.items():
                month_start = date(year, month, 1)
                if month == 12:
                    next_month = date(year + 1, 1, 1)
                else:
                    next_month = date(year, month + 1, 1)
                days_in_month = (next_month - month_start).days

                # 只挑选在本月结束前已注册的用户（避免未注册先下单）
                eligible_users = [
                    u for u in users if u["registered_at"].date() < next_month
                ]
                u_weights = [vip_order_weights[u["vip"]] for u in eligible_users]

                for _ in range(count):
                    u = rng.choices(eligible_users, weights=u_weights, k=1)[0]
                    earliest_day = max(month_start, u["registered_at"].date())
                    max_offset = max(0, (next_month - timedelta(days=1) - earliest_day).days)
                    order_day = earliest_day + timedelta(days=rng.randint(0, max_offset))
                    created_at = datetime(
                        order_day.year,
                        order_day.month,
                        order_day.day,
                        rng.randint(8, 23),
                        rng.randint(0, 59),
                        rng.randint(0, 59),
                    )
                    if created_at < u["registered_at"]:
                        created_at = u["registered_at"] + timedelta(minutes=rng.randint(5, 180))

                    # 匹配当天活动
                    matched_camp = None
                    for camp in campaigns:
                        if camp["start"] <= order_day <= camp["end"]:
                            # 活动中约 75% 订单使用活动优惠
                            if rng.random() < 0.75:
                                matched_camp = camp
                            break

                    # 选择 1~3 个商品（2026-03 华东区增加 SMH-001 命中率，构造真实异常集中度）
                    num_items = rng.choices([1, 2, 3], weights=[0.58, 0.30, 0.12], k=1)[0]
                    chosen_products = rng.sample(products, k=num_items)
                    is_march_east_anomaly = (
                        year == 2026
                        and month == 3
                        and u["region_name"] == "华东"
                        and smh001_product is not None
                    )
                    if is_march_east_anomaly and rng.random() < 0.42:
                        if smh001_product not in chosen_products:
                            chosen_products[0] = smh001_product

                    # 计算金额
                    line_records = []
                    subtotal = Decimal("0.00")
                    contains_smh001 = False
                    for prod in chosen_products:
                        qty = rng.choices([1, 2, 3], weights=[0.76, 0.18, 0.06], k=1)[0]
                        if prod["price"] >= Decimal("1000"):
                            qty = 1 if rng.random() < 0.90 else 2
                        if prod["sku"] == "SMH-001":
                            contains_smh001 = True
                        line_amt = prod["price"] * qty
                        subtotal += line_amt
                        line_records.append((prod["id"], qty, prod["price"], prod["cost"], line_amt))

                    disc_rate = matched_camp["discount_rate"] if matched_camp else Decimal("0.00")
                    if u["vip"] == "黑金":
                        disc_rate = min(Decimal("0.30"), disc_rate + Decimal("0.05"))
                    elif u["vip"] == "金卡":
                        disc_rate = min(Decimal("0.28"), disc_rate + Decimal("0.03"))

                    discount = (subtotal * disc_rate).quantize(Decimal("0.01"))
                    total_amt = subtotal - discount

                    # 决定订单状态与退款率
                    r_val = rng.random()
                    if is_march_east_anomaly and contains_smh001:
                        # 异常彩蛋：华东区 2026-03 的 SMH-001 订单高达 58% 发生退款
                        if r_val < 0.58:
                            status = "refunded"
                        elif r_val < 0.63:
                            status = "cancelled"
                        else:
                            status = "completed"
                    else:
                        if r_val < 0.065:
                            status = "refunded"
                        elif r_val < 0.12:
                            status = "cancelled"
                        elif year == 2026 and month == 6 and order_day.day >= 25 and r_val < 0.30:
                            status = "paid"
                        else:
                            status = "completed"

                    paid_at = None if status == "cancelled" else created_at + timedelta(minutes=rng.randint(1, 25))
                    pay_method = rng.choices(PAY_METHODS, weights=PAY_WEIGHTS, k=1)[0]
                    order_no = f"ORD{order_day.strftime('%Y%m%d')}{order_seq:06d}"
                    order_seq += 1

                    cur.execute(
                        """
                        INSERT INTO analytics.orders (
                            order_no, user_id, region_id, campaign_id, order_status,
                            payment_method, subtotal_amount, discount_amount, total_amount,
                            created_at, paid_at
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        RETURNING order_id
                        """,
                        (
                            order_no,
                            u["id"],
                            u["region_id"],
                            matched_camp["id"] if matched_camp else None,
                            status,
                            pay_method,
                            subtotal,
                            discount,
                            total_amt,
                            created_at,
                            paid_at,
                        ),
                    )
                    oid = cur.fetchone()[0]
                    total_orders += 1

                    for pid, qty, up, cp, lamt in line_records:
                        cur.execute(
                            """
                            INSERT INTO analytics.order_items
                                (order_id, product_id, quantity, unit_price, cost_price, line_amount)
                            VALUES (%s, %s, %s, %s, %s, %s)
                            """,
                            (oid, pid, qty, up, cp, lamt),
                        )
                        total_items += 1

                    if status == "refunded":
                        if is_march_east_anomaly and contains_smh001:
                            reason = rng.choices(
                                ["物流破损", "质量问题", "尺码不符"],
                                weights=[0.55, 0.40, 0.05],
                                k=1,
                            )[0]
                        else:
                            reason = rng.choices(
                                ["尺码不符", "拍错取消", "物流破损", "质量问题", "价格波动"],
                                weights=[0.28, 0.26, 0.18, 0.16, 0.12],
                                k=1,
                            )[0]
                        ref_created = created_at + timedelta(days=rng.randint(1, 5), hours=rng.randint(1, 12))
                        ref_resolved = ref_created + timedelta(hours=rng.randint(4, 48))
                        cur.execute(
                            """
                            INSERT INTO analytics.refunds
                                (order_id, user_id, refund_reason, refund_amount, created_at, resolved_at)
                            VALUES (%s, %s, %s, %s, %s, %s)
                            """,
                            (oid, u["id"], reason, total_amt, ref_created, ref_resolved),
                        )
                        total_refunds += 1

            # 9. 再次确认权限授予（防止新表/序列缺权限）
            cur.execute("GRANT USAGE ON SCHEMA analytics TO dataagent_ro;")
            cur.execute("GRANT SELECT ON ALL TABLES IN SCHEMA analytics TO dataagent_ro;")
            cur.execute("GRANT USAGE ON SCHEMA audit TO dataagent_audit;")
            cur.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA audit TO dataagent_audit;")

        conn.commit()
    print(
        f"[SEED OK] regions={len(REGIONS)}, categories={len(CATEGORIES)}, "
        f"products={len(PRODUCTS_SPEC)}, campaigns={len(CAMPAIGNS)}, "
        f"users=1400, orders={total_orders}, order_items={total_items}, refunds={total_refunds}"
    )


if __name__ == "__main__":
    dsn = os.getenv("PG_ADMIN_DSN", DEFAULT_ADMIN_DSN)
    seed_database(dsn)
