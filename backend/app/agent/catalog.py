"""
业务语义目录（Schema Metadata + Foreign-Key Graph + Business Metric Glossary + Few-Shot SQL Bank）。
动态 Schema 剪枝器与 Prompt 构建器均以此为单一事实源。
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ColumnMeta:
    name: str
    col_type: str
    comment: str


@dataclass(frozen=True)
class TableMeta:
    name: str
    zh_name: str
    description: str
    columns: list[ColumnMeta]
    keywords: tuple[str, ...]
    foreign_keys: tuple[tuple[str, str, str], ...] = field(default_factory=tuple)
    # foreign_keys 元素格式: (本表列, 目标表, 目标列)


@dataclass(frozen=True)
class FewShotExample:
    id: str
    question: str
    tables: tuple[str, ...]
    tags: tuple[str, ...]
    sql: str
    chart_hint: str


TABLES: dict[str, TableMeta] = {
    "regions": TableMeta(
        name="regions",
        zh_name="区域城市表",
        description="大区、省份、城市及城市线级维度表",
        columns=[
            ColumnMeta("region_id", "INT PK", "区域ID"),
            ColumnMeta("region_name", "VARCHAR", "大区名称：华东、华北、华南、西南、东北"),
            ColumnMeta("province", "VARCHAR", "省份"),
            ColumnMeta("city", "VARCHAR", "城市名称"),
            ColumnMeta("city_tier", "VARCHAR", "城市线级：一线、新一线、二线、三线"),
        ],
        keywords=(
            "区域", "大区", "地区", "省份", "城市", "线级", "一线", "新一线", "二线",
            "华东", "华北", "华南", "西南", "东北", "上海", "北京", "杭州", "深圳", "广州", "成都", "哈尔滨",
        ),
    ),
    "users": TableMeta(
        name="users",
        zh_name="注册用户表",
        description="用户画像、获客渠道、会员等级与注册时间",
        columns=[
            ColumnMeta("user_id", "INT PK", "用户ID"),
            ColumnMeta("username", "VARCHAR", "用户名"),
            ColumnMeta("gender", "VARCHAR", "性别：M/F/U"),
            ColumnMeta("age_group", "VARCHAR", "年龄段：18-24、25-34、35-44、45+"),
            ColumnMeta("region_id", "INT FK->regions.region_id", "所属区域ID"),
            ColumnMeta("channel", "VARCHAR", "获客渠道：抖音、小红书、自然搜索、微信裂变、应用商店"),
            ColumnMeta("vip_level", "VARCHAR", "会员等级：普通、银卡、金卡、黑金"),
            ColumnMeta("registered_at", "TIMESTAMP", "注册时间"),
        ],
        keywords=(
            "用户", "客户", "会员", "等级", "黑金", "金卡", "银卡", "普通",
            "渠道", "获客", "拉新", "新客", "抖音", "小红书", "自然搜索", "微信裂变", "应用商店",
            "性别", "年龄", "年龄段", "注册", "复购", "留存", "活跃", "消费最高", "高价值",
        ),
        foreign_keys=(("region_id", "regions", "region_id"),),
    ),
    "categories": TableMeta(
        name="categories",
        zh_name="商品类目表",
        description="商品一级/二级类目及目标毛利率",
        columns=[
            ColumnMeta("category_id", "INT PK", "类目ID"),
            ColumnMeta("category_name", "VARCHAR", "类目名称：智能家居、数码配件、电脑办公、运动户外、美妆个护、母婴亲子、食品饮料、服饰鞋靴"),
            ColumnMeta("parent_category", "VARCHAR", "父级大类：科技数码、生活方式、消费快消、家庭消费、时尚穿搭"),
            ColumnMeta("margin_target_pct", "NUMERIC", "目标毛利率(%)"),
        ],
        keywords=(
            "类目", "品类", "分类", "大类", "目标毛利", "毛利率",
            "智能家居", "数码配件", "电脑办公", "运动户外", "美妆个护", "母婴亲子", "食品饮料", "服饰鞋靴",
        ),
    ),
    "products": TableMeta(
        name="products",
        zh_name="商品主数据表",
        description="商品 SKU、名称、品牌、售价、采购成本与上架日期",
        columns=[
            ColumnMeta("product_id", "INT PK", "商品ID"),
            ColumnMeta("sku_code", "VARCHAR", "SKU编码（如 SMH-001）"),
            ColumnMeta("product_name", "VARCHAR", "商品名称"),
            ColumnMeta("category_id", "INT FK->categories.category_id", "所属类目ID"),
            ColumnMeta("brand", "VARCHAR", "品牌名称"),
            ColumnMeta("unit_price", "NUMERIC", "标准单价（元）"),
            ColumnMeta("cost_price", "NUMERIC", "采购成本（元）"),
            ColumnMeta("launch_date", "DATE", "上架日期"),
            ColumnMeta("is_active", "BOOLEAN", "是否在售"),
        ],
        keywords=(
            "商品", "产品", "sku", "爆款", "热销", "品牌", "单价", "售价", "成本", "上架",
            "机器人", "扫拖", "门锁", "显示器", "键盘", "跑鞋", "耳机",
        ),
        foreign_keys=(("category_id", "categories", "category_id"),),
    ),
    "campaigns": TableMeta(
        name="campaigns",
        zh_name="营销活动表",
        description="大促营销活动名称、投放渠道、折扣力度、预算与起止时间",
        columns=[
            ColumnMeta("campaign_id", "INT PK", "活动ID"),
            ColumnMeta("campaign_name", "VARCHAR", "活动名称（如 2025双十一狂欢大促、2026年中618超级大促）"),
            ColumnMeta("channel", "VARCHAR", "主投渠道"),
            ColumnMeta("discount_rate", "NUMERIC", "活动折扣率（如 0.22 表示 22% 折扣）"),
            ColumnMeta("budget", "NUMERIC", "投放预算（元）"),
            ColumnMeta("start_date", "DATE", "开始日期"),
            ColumnMeta("end_date", "DATE", "结束日期"),
        ],
        keywords=(
            "活动", "大促", "促销", "营销", "双十一", "双十二", "618", "年货节",
            "预算", "roi", "投入产出", "折扣", "补贴", "优惠",
        ),
    ),
    "orders": TableMeta(
        name="orders",
        zh_name="交易订单主表",
        description="订单交易核心事实表（包含金额、状态、支付方式、下单与支付时间）",
        columns=[
            ColumnMeta("order_id", "INT PK", "订单ID"),
            ColumnMeta("order_no", "VARCHAR", "订单编号"),
            ColumnMeta("user_id", "INT FK->users.user_id", "下单用户ID"),
            ColumnMeta("region_id", "INT FK->regions.region_id", "收货区域ID"),
            ColumnMeta("campaign_id", "INT FK->campaigns.campaign_id", "关联活动ID（可空）"),
            ColumnMeta("order_status", "VARCHAR", "订单状态：completed(已完成)、paid(已支付)、cancelled(已取消)、refunded(已退款)"),
            ColumnMeta("payment_method", "VARCHAR", "支付方式：微信支付、支付宝、银行卡、花呗"),
            ColumnMeta("subtotal_amount", "NUMERIC", "折前商品总额"),
            ColumnMeta("discount_amount", "NUMERIC", "优惠折扣金额"),
            ColumnMeta("total_amount", "NUMERIC", "用户实付金额（元）"),
            ColumnMeta("created_at", "TIMESTAMP", "下单时间（2025-07-01 至 2026-06-30）"),
            ColumnMeta("paid_at", "TIMESTAMP", "支付时间"),
        ],
        keywords=(
            "订单", "交易", "gmv", "营收", "净营收", "销售额", "成交额", "成交", "收入",
            "客单价", "下单", "单量", "支付", "微信支付", "支付宝", "花呗", "银行卡",
            "取消", "趋势", "按月", "每月", "月度", "环比", "同比", "增长", "折扣", "复购",
        ),
        foreign_keys=(
            ("user_id", "users", "user_id"),
            ("region_id", "regions", "region_id"),
            ("campaign_id", "campaigns", "campaign_id"),
        ),
    ),
    "order_items": TableMeta(
        name="order_items",
        zh_name="订单商品明细表",
        description="订单包含的商品明细行，用于商品销量、类目营收与毛利分析",
        columns=[
            ColumnMeta("item_id", "INT PK", "明细ID"),
            ColumnMeta("order_id", "INT FK->orders.order_id", "订单ID"),
            ColumnMeta("product_id", "INT FK->products.product_id", "商品ID"),
            ColumnMeta("quantity", "INT", "购买件数"),
            ColumnMeta("unit_price", "NUMERIC", "成交单价"),
            ColumnMeta("cost_price", "NUMERIC", "成交成本单价"),
            ColumnMeta("line_amount", "NUMERIC", "行金额 = quantity * unit_price"),
        ],
        keywords=(
            "明细", "销量", "件数", "售出", "毛利", "毛利率", "利润", "成本",
            "商品", "类目", "品类", "品牌", "sku", "畅销", "top", "排行", "热卖", "连带率",
        ),
        foreign_keys=(
            ("order_id", "orders", "order_id"),
            ("product_id", "products", "product_id"),
        ),
    ),
    "refunds": TableMeta(
        name="refunds",
        zh_name="售后退款表",
        description="订单退款原因、退款金额与处理时效",
        columns=[
            ColumnMeta("refund_id", "INT PK", "退款ID"),
            ColumnMeta("order_id", "INT FK->orders.order_id", "原订单ID"),
            ColumnMeta("user_id", "INT FK->users.user_id", "申请退款用户ID"),
            ColumnMeta("refund_reason", "VARCHAR", "退款原因：物流破损、质量问题、尺码不符、拍错取消、价格波动"),
            ColumnMeta("refund_amount", "NUMERIC", "退款金额（元）"),
            ColumnMeta("created_at", "TIMESTAMP", "退款申请时间"),
            ColumnMeta("resolved_at", "TIMESTAMP", "退款完成时间"),
        ],
        keywords=(
            "退款", "退货", "售后", "退款率", "退款额", "原因",
            "物流破损", "质量问题", "尺码不符", "拍错取消", "价格波动",
            "异常", "飙升", "暴增", "处理时长", "时效",
        ),
        foreign_keys=(
            ("order_id", "orders", "order_id"),
            ("user_id", "users", "user_id"),
        ),
    ),
}

BUSINESS_RULES_PROMPT = """业务口径与 PostgreSQL 规范（务必严格遵守）：
1. 数据库为 PostgreSQL，所有业务表位于 analytics Schema（默认 search_path=analytics，可直接写表名如 orders，或写 analytics.orders）。
2. 数据时间范围为 2025-07-01 至 2026-06-30（共 12 个月）。
3. 有效成交/净营收（GMV）标准口径：order_status IN ('completed', 'paid')，汇总 total_amount。
4. 退款率标准口径：退款订单数 / 有效支付总订单数（即 order_status IN ('completed', 'paid', 'refunded') 的订单数），乘以 100 保留 2 位小数。注意分母防除零用 NULLIF(..., 0)。
5. 商品毛利与明细销售额标准口径：涉及 order_items（商品/SKU/品牌/类目维度销售额、消费金额、毛利）时，严禁直接 SUM(orders.total_amount)（一对多 JOIN 会导致整单金额重复放大），必须汇总明细行 SUM(order_items.line_amount)；毛利计算 SUM(line_amount - quantity * cost_price)，均需关联 orders 过滤 order_status IN ('completed', 'paid')。
6. 按月聚合请用 TO_CHAR(DATE_TRUNC('month', created_at), 'YYYY-MM') AS month，并按 month 升序排列，便于绘制折线图。
7. 所有浮点/百分比聚合请用 ROUND(CAST(... AS NUMERIC), 2) 保持干净可读。
8. 仅生成单条只读 SELECT / WITH 查询，严禁写操作或访问系统表。"""

FEW_SHOT_EXAMPLES: list[FewShotExample] = [
    FewShotExample(
        id="fs_monthly_gmv_mom",
        question="统计近一年每月的净营收（GMV）、有效订单数以及净营收环比增长率",
        tables=("orders",),
        tags=("每月", "月度", "趋势", "净营收", "gmv", "环比", "增长率", "订单"),
        sql="""WITH monthly AS (
    SELECT
        TO_CHAR(DATE_TRUNC('month', created_at), 'YYYY-MM') AS month,
        COUNT(*) AS valid_orders,
        ROUND(SUM(total_amount), 2) AS net_gmv
    FROM orders
    WHERE order_status IN ('completed', 'paid')
    GROUP BY 1
)
SELECT
    month,
    valid_orders,
    net_gmv,
    ROUND(
        (net_gmv - LAG(net_gmv) OVER (ORDER BY month))
        / NULLIF(LAG(net_gmv) OVER (ORDER BY month), 0) * 100,
        2
    ) AS mom_growth_pct
FROM monthly
ORDER BY month;""",
        chart_hint="line",
    ),
    FewShotExample(
        id="fs_category_margin",
        question="统计各商品类目的销售额、毛利额、实际毛利率及与目标毛利率的差值",
        tables=("categories", "products", "order_items", "orders"),
        tags=("类目", "品类", "毛利", "毛利率", "目标毛利", "销售额"),
        sql="""SELECT
    c.category_name,
    ROUND(SUM(oi.line_amount), 2) AS gross_sales,
    ROUND(SUM(oi.line_amount - oi.quantity * oi.cost_price), 2) AS gross_profit,
    ROUND(
        SUM(oi.line_amount - oi.quantity * oi.cost_price) / NULLIF(SUM(oi.line_amount), 0) * 100,
        2
    ) AS actual_margin_pct,
    c.margin_target_pct,
    ROUND(
        SUM(oi.line_amount - oi.quantity * oi.cost_price) / NULLIF(SUM(oi.line_amount), 0) * 100
        - c.margin_target_pct,
        2
    ) AS margin_gap_pct
FROM categories c
JOIN products p ON p.category_id = c.category_id
JOIN order_items oi ON oi.product_id = p.product_id
JOIN orders o ON o.order_id = oi.order_id
WHERE o.order_status IN ('completed', 'paid')
GROUP BY c.category_id, c.category_name, c.margin_target_pct
ORDER BY gross_sales DESC;""",
        chart_hint="bar",
    ),
    FewShotExample(
        id="fs_region_refund_rate",
        question="按大区和月份统计 2026 年第一季度的退款单数、退款金额和退款率",
        tables=("regions", "orders", "refunds"),
        tags=("大区", "华东", "退款", "退款率", "异常", "月度"),
        sql="""SELECT
    TO_CHAR(DATE_TRUNC('month', o.created_at), 'YYYY-MM') AS month,
    r.region_name,
    COUNT(*) FILTER (WHERE o.order_status = 'refunded') AS refund_orders,
    COUNT(*) FILTER (WHERE o.order_status IN ('completed', 'paid', 'refunded')) AS paid_orders,
    ROUND(
        COUNT(*) FILTER (WHERE o.order_status = 'refunded')::NUMERIC
        / NULLIF(COUNT(*) FILTER (WHERE o.order_status IN ('completed', 'paid', 'refunded')), 0) * 100,
        2
    ) AS refund_rate_pct,
    ROUND(COALESCE(SUM(rf.refund_amount), 0), 2) AS refund_amount
FROM orders o
JOIN regions r ON r.region_id = o.region_id
LEFT JOIN refunds rf ON rf.order_id = o.order_id
WHERE o.created_at >= '2026-01-01' AND o.created_at < '2026-04-01'
GROUP BY 1, r.region_name
ORDER BY 1, refund_rate_pct DESC;""",
        chart_hint="bar",
    ),
    FewShotExample(
        id="fs_campaign_roi",
        question="分析各营销活动的成交订单数、净营收、活动预算及 ROI（净营收/预算）",
        tables=("campaigns", "orders"),
        tags=("活动", "营销", "大促", "双十一", "618", "预算", "roi"),
        sql="""SELECT
    c.campaign_name,
    c.channel,
    c.budget,
    COUNT(o.order_id) AS valid_orders,
    ROUND(COALESCE(SUM(o.total_amount), 0), 2) AS campaign_gmv,
    ROUND(COALESCE(SUM(o.total_amount), 0) / NULLIF(c.budget, 0), 2) AS roi
FROM campaigns c
LEFT JOIN orders o
    ON o.campaign_id = c.campaign_id
    AND o.order_status IN ('completed', 'paid')
GROUP BY c.campaign_id, c.campaign_name, c.channel, c.budget
ORDER BY campaign_gmv DESC;""",
        chart_hint="bar",
    ),
    FewShotExample(
        id="fs_vip_repurchase",
        question="统计不同会员等级的活跃下单人数、人均订单数、客单价和复购率（下单>=2次用户占比）",
        tables=("users", "orders"),
        tags=("会员", "等级", "黑金", "复购", "复购率", "客单价", "用户"),
        sql="""WITH user_stats AS (
    SELECT
        u.vip_level,
        u.user_id,
        COUNT(o.order_id) AS order_cnt,
        SUM(o.total_amount) AS user_spend
    FROM users u
    JOIN orders o ON o.user_id = u.user_id
    WHERE o.order_status IN ('completed', 'paid')
    GROUP BY u.vip_level, u.user_id
)
SELECT
    vip_level,
    COUNT(*) AS active_users,
    ROUND(AVG(order_cnt), 2) AS avg_orders_per_user,
    ROUND(SUM(user_spend) / NULLIF(SUM(order_cnt), 0), 2) AS avg_order_value,
    ROUND(
        COUNT(*) FILTER (WHERE order_cnt >= 2)::NUMERIC / NULLIF(COUNT(*), 0) * 100,
        2
    ) AS repurchase_rate_pct
FROM user_stats
GROUP BY vip_level
ORDER BY avg_order_value DESC;""",
        chart_hint="bar",
    ),
    FewShotExample(
        id="fs_top_sku_per_category",
        question="查询每个商品类目中净销售额排名前 2 的商品 SKU",
        tables=("categories", "products", "order_items", "orders"),
        tags=("每个", "前", "top", "排名", "窗口", "商品", "sku", "类目"),
        sql="""WITH sku_sales AS (
    SELECT
        c.category_name,
        p.sku_code,
        p.product_name,
        SUM(oi.quantity) AS total_qty,
        ROUND(SUM(oi.line_amount), 2) AS sales_amount,
        ROW_NUMBER() OVER (PARTITION BY c.category_name ORDER BY SUM(oi.line_amount) DESC) AS rn
    FROM categories c
    JOIN products p ON p.category_id = c.category_id
    JOIN order_items oi ON oi.product_id = p.product_id
    JOIN orders o ON o.order_id = oi.order_id
    WHERE o.order_status IN ('completed', 'paid')
    GROUP BY c.category_name, p.sku_code, p.product_name
)
SELECT category_name, sku_code, product_name, total_qty, sales_amount, rn
FROM sku_sales
WHERE rn <= 2
ORDER BY category_name, rn;""",
        chart_hint="table",
    ),
    FewShotExample(
        id="fs_refund_reason_sku",
        question="排查 2026 年 3 月华东区退款金额最高的 Top 5 商品及主要退款原因",
        tables=("refunds", "orders", "regions", "order_items", "products"),
        tags=("2026", "3月", "华东", "退款", "原因", "商品", "排查", "异常"),
        sql="""SELECT
    p.sku_code,
    p.product_name,
    rf.refund_reason,
    COUNT(DISTINCT rf.refund_id) AS refund_cnt,
    ROUND(SUM(oi.line_amount), 2) AS impacted_item_amount
FROM refunds rf
JOIN orders o ON o.order_id = rf.order_id
JOIN regions r ON r.region_id = o.region_id
JOIN order_items oi ON oi.order_id = o.order_id
JOIN products p ON p.product_id = oi.product_id
WHERE r.region_name = '华东'
  AND o.created_at >= '2026-03-01'
  AND o.created_at < '2026-04-01'
GROUP BY p.sku_code, p.product_name, rf.refund_reason
ORDER BY refund_cnt DESC, impacted_item_amount DESC
LIMIT 5;""",
        chart_hint="bar",
    ),
    FewShotExample(
        id="fs_payment_share",
        question="统计不同支付方式的订单量及成交金额占比",
        tables=("orders",),
        tags=("支付方式", "占比", "微信支付", "支付宝", "花呗", "饼图"),
        sql="""SELECT
    payment_method,
    COUNT(*) AS order_cnt,
    ROUND(SUM(total_amount), 2) AS gmv,
    ROUND(SUM(total_amount) / NULLIF(SUM(SUM(total_amount)) OVER (), 0) * 100, 2) AS gmv_share_pct
FROM orders
WHERE order_status IN ('completed', 'paid')
GROUP BY payment_method
ORDER BY gmv DESC;""",
        chart_hint="pie",
    ),
]


def format_table_ddl(table: TableMeta) -> str:
    cols = ",\n".join(
        f"  {c.name} {c.col_type} -- {c.comment}" for c in table.columns
    )
    fks = ""
    if table.foreign_keys:
        fk_lines = [f"  -- FK: {table.name}.{src} -> {dst_tbl}.{dst_col}" for src, dst_tbl, dst_col in table.foreign_keys]
        fks = "\n" + "\n".join(fk_lines)
    return f"-- 表 {table.name}（{table.zh_name}）：{table.description}\nCREATE TABLE analytics.{table.name} (\n{cols}\n);{fks}"
