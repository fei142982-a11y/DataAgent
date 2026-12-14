-- ============================================================================
-- DataAgent PostgreSQL Schema, Business Comments & Least-Privilege Roles
-- 架构设计：
--   1. analytics Schema：8 张真实电商/会员业务分析表，供 Text-to-SQL 只读查询
--   2. audit Schema：独立查询审计与历史复用表，与业务库物理/权限双隔离
--   3. dataagent_ro 账号：仅允许访问 analytics 的只读 SELECT 权限，禁止任何写入及审计表访问
--   4. dataagent_audit 账号：仅允许读写 audit.query_history 表
-- ============================================================================

-- 创建专用业务与审计 Schema
CREATE SCHEMA IF NOT EXISTS analytics;
CREATE SCHEMA IF NOT EXISTS audit;

-- 撤销 public schema 默认写权限，防止低权限角色误建对象
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

-- ============================================================================
-- 1. 区域维度表
-- ============================================================================
CREATE TABLE IF NOT EXISTS analytics.regions (
    region_id     SERIAL PRIMARY KEY,
    region_name   VARCHAR(32) NOT NULL,  -- 大区：华东/华北/华南/西南/东北
    province      VARCHAR(32) NOT NULL,  -- 省份
    city          VARCHAR(32) NOT NULL,  -- 城市
    city_tier     VARCHAR(16) NOT NULL,  -- 城市线级：一线/新一线/二线/三线
    UNIQUE (province, city)
);
COMMENT ON TABLE analytics.regions IS '大区与城市地理维度表';
COMMENT ON COLUMN analytics.regions.region_name IS '大区名称（华东、华北、华南、西南、东北）';
COMMENT ON COLUMN analytics.regions.city_tier IS '城市线级（一线、新一线、二线、三线）';

-- ============================================================================
-- 2. 用户维度表
-- ============================================================================
CREATE TABLE IF NOT EXISTS analytics.users (
    user_id        SERIAL PRIMARY KEY,
    username       VARCHAR(64) NOT NULL UNIQUE,
    gender         VARCHAR(8)  NOT NULL CHECK (gender IN ('M', 'F', 'U')),
    age_group      VARCHAR(16) NOT NULL, -- 18-24 / 25-34 / 35-44 / 45+
    region_id      INT NOT NULL REFERENCES analytics.regions(region_id),
    channel        VARCHAR(32) NOT NULL, -- 获客渠道：抖音/小红书/自然搜索/微信裂变/应用商店
    vip_level      VARCHAR(16) NOT NULL, -- 会员等级：普通/银卡/金卡/黑金
    registered_at  TIMESTAMP NOT NULL
);
COMMENT ON TABLE analytics.users IS '注册用户与会员信息表';
COMMENT ON COLUMN analytics.users.channel IS '用户获客来源渠道（抖音、小红书、自然搜索、微信裂变、应用商店）';
COMMENT ON COLUMN analytics.users.vip_level IS '会员等级（普通、银卡、金卡、黑金）';
CREATE INDEX IF NOT EXISTS idx_users_region ON analytics.users(region_id);
CREATE INDEX IF NOT EXISTS idx_users_channel ON analytics.users(channel);
CREATE INDEX IF NOT EXISTS idx_users_reg_at ON analytics.users(registered_at);

-- ============================================================================
-- 3. 商品类目表
-- ============================================================================
CREATE TABLE IF NOT EXISTS analytics.categories (
    category_id        SERIAL PRIMARY KEY,
    category_name      VARCHAR(64) NOT NULL UNIQUE,
    parent_category    VARCHAR(64) NOT NULL,
    margin_target_pct  NUMERIC(5,2) NOT NULL -- 目标毛利率(%)
);
COMMENT ON TABLE analytics.categories IS '商品类目维度表';
COMMENT ON COLUMN analytics.categories.margin_target_pct IS '该类目目标毛利率百分比';

-- ============================================================================
-- 4. 商品 SKU 表
-- ============================================================================
CREATE TABLE IF NOT EXISTS analytics.products (
    product_id    SERIAL PRIMARY KEY,
    sku_code      VARCHAR(32) NOT NULL UNIQUE,
    product_name  VARCHAR(128) NOT NULL,
    category_id   INT NOT NULL REFERENCES analytics.categories(category_id),
    brand         VARCHAR(64) NOT NULL,
    unit_price    NUMERIC(10,2) NOT NULL CHECK (unit_price > 0),
    cost_price    NUMERIC(10,2) NOT NULL CHECK (cost_price >= 0),
    launch_date   DATE NOT NULL,
    is_active     BOOLEAN NOT NULL DEFAULT TRUE
);
COMMENT ON TABLE analytics.products IS '商品主数据表（含售价与采购成本）';
CREATE INDEX IF NOT EXISTS idx_products_category ON analytics.products(category_id);

-- ============================================================================
-- 5. 营销活动表
-- ============================================================================
CREATE TABLE IF NOT EXISTS analytics.campaigns (
    campaign_id    SERIAL PRIMARY KEY,
    campaign_name  VARCHAR(128) NOT NULL UNIQUE,
    channel        VARCHAR(32) NOT NULL,
    discount_rate  NUMERIC(4,2) NOT NULL CHECK (discount_rate >= 0 AND discount_rate <= 0.60),
    budget         NUMERIC(12,2) NOT NULL,
    start_date     DATE NOT NULL,
    end_date       DATE NOT NULL
);
COMMENT ON TABLE analytics.campaigns IS '营销促销活动与投放预算表';

-- ============================================================================
-- 6. 订单主表
-- ============================================================================
CREATE TABLE IF NOT EXISTS analytics.orders (
    order_id         SERIAL PRIMARY KEY,
    order_no         VARCHAR(40) NOT NULL UNIQUE,
    user_id          INT NOT NULL REFERENCES analytics.users(user_id),
    region_id        INT NOT NULL REFERENCES analytics.regions(region_id),
    campaign_id      INT REFERENCES analytics.campaigns(campaign_id), -- 可空，非活动订单为 NULL
    order_status     VARCHAR(16) NOT NULL CHECK (order_status IN ('completed', 'paid', 'cancelled', 'refunded')),
    payment_method   VARCHAR(24) NOT NULL, -- 微信支付/支付宝/银行卡/花呗
    subtotal_amount  NUMERIC(12,2) NOT NULL, -- 折前商品总额
    discount_amount  NUMERIC(12,2) NOT NULL DEFAULT 0, -- 优惠金额
    total_amount     NUMERIC(12,2) NOT NULL, -- 实付金额 = subtotal - discount
    created_at       TIMESTAMP NOT NULL,
    paid_at          TIMESTAMP
);
COMMENT ON TABLE analytics.orders IS '交易订单主表（GMV一般统计order_status IN (completed, paid)的total_amount）';
COMMENT ON COLUMN analytics.orders.order_status IS '订单状态：completed已完成、paid已支付、cancelled已取消、refunded已退款';
COMMENT ON COLUMN analytics.orders.total_amount IS '用户实付订单金额（元）';
CREATE INDEX IF NOT EXISTS idx_orders_user ON analytics.orders(user_id);
CREATE INDEX IF NOT EXISTS idx_orders_region ON analytics.orders(region_id);
CREATE INDEX IF NOT EXISTS idx_orders_campaign ON analytics.orders(campaign_id);
CREATE INDEX IF NOT EXISTS idx_orders_created_at ON analytics.orders(created_at);
CREATE INDEX IF NOT EXISTS idx_orders_status ON analytics.orders(order_status);

-- ============================================================================
-- 7. 订单明细表
-- ============================================================================
CREATE TABLE IF NOT EXISTS analytics.order_items (
    item_id      SERIAL PRIMARY KEY,
    order_id     INT NOT NULL REFERENCES analytics.orders(order_id) ON DELETE CASCADE,
    product_id   INT NOT NULL REFERENCES analytics.products(product_id),
    quantity     INT NOT NULL CHECK (quantity > 0),
    unit_price   NUMERIC(10,2) NOT NULL,
    cost_price   NUMERIC(10,2) NOT NULL,
    line_amount  NUMERIC(12,2) NOT NULL -- quantity * unit_price
);
COMMENT ON TABLE analytics.order_items IS '订单商品明细行表（毛利 = line_amount - quantity * cost_price）';
CREATE INDEX IF NOT EXISTS idx_order_items_order ON analytics.order_items(order_id);
CREATE INDEX IF NOT EXISTS idx_order_items_product ON analytics.order_items(product_id);

-- ============================================================================
-- 8. 售后退款表
-- ============================================================================
CREATE TABLE IF NOT EXISTS analytics.refunds (
    refund_id      SERIAL PRIMARY KEY,
    order_id       INT NOT NULL UNIQUE REFERENCES analytics.orders(order_id),
    user_id        INT NOT NULL REFERENCES analytics.users(user_id),
    refund_reason  VARCHAR(64) NOT NULL, -- 物流破损/质量问题/尺码不符/拍错取消/价格波动
    refund_amount  NUMERIC(12,2) NOT NULL,
    created_at     TIMESTAMP NOT NULL,
    resolved_at    TIMESTAMP
);
COMMENT ON TABLE analytics.refunds IS '订单售后退款明细与原因表';
CREATE INDEX IF NOT EXISTS idx_refunds_order ON analytics.refunds(order_id);
CREATE INDEX IF NOT EXISTS idx_refunds_reason ON analytics.refunds(refund_reason);
CREATE INDEX IF NOT EXISTS idx_refunds_created_at ON analytics.refunds(created_at);

-- ============================================================================
-- 9. 独立审计与查询历史表（与业务表隔离在 audit schema）
-- ============================================================================
CREATE TABLE IF NOT EXISTS audit.query_history (
    id                 VARCHAR(36) PRIMARY KEY,
    question           TEXT NOT NULL,
    pruned_tables      JSONB NOT NULL DEFAULT '[]'::jsonb,
    generated_sql      TEXT NOT NULL DEFAULT '',
    safe_sql           TEXT NOT NULL DEFAULT '',
    status             VARCHAR(24) NOT NULL, -- success / blocked / error
    error_message      TEXT,
    reflexion_rounds   INT NOT NULL DEFAULT 0,
    row_count          INT NOT NULL DEFAULT 0,
    execution_ms       DOUBLE PRECISION NOT NULL DEFAULT 0,
    total_ms           DOUBLE PRECISION NOT NULL DEFAULT 0,
    prompt_tokens      INT NOT NULL DEFAULT 0,
    completion_tokens  INT NOT NULL DEFAULT 0,
    chart_config       JSONB,
    attribution        JSONB,
    trace_steps        JSONB NOT NULL DEFAULT '[]'::jsonb,
    is_manual_sql      BOOLEAN NOT NULL DEFAULT FALSE,
    is_pinned          BOOLEAN NOT NULL DEFAULT FALSE,
    created_at         TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_query_history_created ON audit.query_history(created_at DESC);

-- ============================================================================
-- 10. 最小权限数据库账号配置
-- ============================================================================
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dataagent_ro') THEN
        CREATE ROLE dataagent_ro LOGIN PASSWORD 'dataagent_ro_pass';
    ELSE
        ALTER ROLE dataagent_ro WITH LOGIN PASSWORD 'dataagent_ro_pass';
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dataagent_audit') THEN
        CREATE ROLE dataagent_audit LOGIN PASSWORD 'dataagent_audit_pass';
    ELSE
        ALTER ROLE dataagent_audit WITH LOGIN PASSWORD 'dataagent_audit_pass';
    END IF;
END $$;

-- dataagent_ro: 仅允许对 analytics schema 进行只读查询，默认 search_path 为 analytics
ALTER ROLE dataagent_ro SET search_path TO analytics;
ALTER ROLE dataagent_ro SET default_transaction_read_only TO on;
ALTER ROLE dataagent_ro SET statement_timeout TO '5000ms';

REVOKE ALL ON SCHEMA audit FROM dataagent_ro;
REVOKE ALL ON ALL TABLES IN SCHEMA audit FROM dataagent_ro;
REVOKE ALL ON SCHEMA public FROM dataagent_ro;
GRANT USAGE ON SCHEMA analytics TO dataagent_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA analytics TO dataagent_ro;
ALTER DEFAULT PRIVILEGES IN SCHEMA analytics GRANT SELECT ON TABLES TO dataagent_ro;

-- dataagent_audit: 仅允许读写 audit.query_history，且可只读 analytics 元数据用于健康检查
ALTER ROLE dataagent_audit SET search_path TO audit, analytics;
GRANT USAGE ON SCHEMA audit TO dataagent_audit;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA audit TO dataagent_audit;
ALTER DEFAULT PRIVILEGES IN SCHEMA audit GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO dataagent_audit;
GRANT USAGE ON SCHEMA analytics TO dataagent_audit;
GRANT SELECT ON ALL TABLES IN SCHEMA analytics TO dataagent_audit;
