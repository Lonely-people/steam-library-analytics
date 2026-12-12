-- 定义六张核心表、约束和索引；重复执行不删除已有数据。
-- Steam 个人游戏库与游玩成本分析：核心结构（v1.0）
--
-- 目标为 openGauss 7.0.0-RC3（兼容 PostgreSQL 的方言）。
-- 所有对象位于专用 steam schema，应用账户无需共享 public schema 的权限。
--
-- 连接专用数据库后以业务账户执行；执行账户拥有 schema 及其对象。
-- 对干净数据库使用 IF NOT EXISTS 和 DO 块保证幂等。
--
-- 对已有数据的数据库重复执行不会删除或清空数据；结构迁移另行处理。

CREATE SCHEMA IF NOT EXISTS steam;
SET search_path TO steam, public;

-- ---------------------------------------------------------------------------
-- 1. games：每个游戏一行，可由 Steam 同步或手动添加
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS steam.games (
    game_id          BIGSERIAL     PRIMARY KEY,
    steam_appid      BIGINT        UNIQUE,           -- 手动添加的游戏为 NULL
    game_name        VARCHAR(255)  NOT NULL,
    developer        VARCHAR(255),
    image_url        TEXT,
    is_free_to_play  BOOLEAN,                        -- NULL 表示商店分类未知
    source           VARCHAR(16)   NOT NULL DEFAULT 'manual'
                     CHECK (source IN ('steam', 'manual')),
    created_at       TIMESTAMP     NOT NULL DEFAULT now(),
    updated_at       TIMESTAMP     NOT NULL DEFAULT now()
);

COMMENT ON TABLE  steam.games IS 'Game catalogue; steam_appid is the sync dedupe key';
COMMENT ON COLUMN steam.games.is_free_to_play IS 'Store F2P flag, NOT the users acquisition type';
COMMENT ON COLUMN steam.games.source IS 'steam = synced from API, manual = entered by user';

-- ---------------------------------------------------------------------------
-- 2. genres：双语题材字典
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS steam.genres (
    genre_id        BIGSERIAL    PRIMARY KEY,
    steam_genre_id  VARCHAR(32)  UNIQUE,
    name_zh         VARCHAR(64)  NOT NULL,
    name_en         VARCHAR(64)  NOT NULL
);

COMMENT ON TABLE steam.genres IS 'Genre dictionary with both display languages';

-- ---------------------------------------------------------------------------
-- 3. game_genres：游戏与题材的多对多关系
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS steam.game_genres (
    game_id   BIGINT NOT NULL REFERENCES steam.games(game_id)  ON DELETE CASCADE,
    genre_id  BIGINT NOT NULL REFERENCES steam.genres(genre_id) ON DELETE RESTRICT,
    PRIMARY KEY (game_id, genre_id)
);

COMMENT ON TABLE steam.game_genres IS 'A game can carry several genres';

-- 此索引用于从题材查游戏；主键已覆盖从游戏查题材的方向。
CREATE INDEX IF NOT EXISTS idx_game_genres_genre ON steam.game_genres (genre_id);

-- ---------------------------------------------------------------------------
-- 4. library_entries：用户拥有的游戏
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS steam.library_entries (
    library_id               BIGSERIAL    PRIMARY KEY,
    game_id                  BIGINT       NOT NULL UNIQUE
                             REFERENCES steam.games(game_id) ON DELETE CASCADE,
    play_minutes             BIGINT       NOT NULL DEFAULT 0
                             CHECK (play_minutes >= 0),
    acquisition_type         VARCHAR(16)  NOT NULL DEFAULT 'unknown'
                             CHECK (acquisition_type IN
                               ('unknown', 'paid', 'free_to_play', 'free_claimed', 'gift')),
    achievements_unlocked    INTEGER,
    achievements_total       INTEGER,
    achievements_synced_at   TIMESTAMP,
    purchase_records_complete BOOLEAN     NOT NULL DEFAULT FALSE,
    is_hidden                BOOLEAN      NOT NULL DEFAULT FALSE,
    last_synced_at           TIMESTAMP,
    created_at               TIMESTAMP    NOT NULL DEFAULT now(),
    updated_at               TIMESTAMP    NOT NULL DEFAULT now()
);

-- v1.3（S11-2）：确保成就字段存在，并在后端停止使用后删除旧手填进度字段。
ALTER TABLE steam.library_entries ADD COLUMN IF NOT EXISTS achievements_unlocked INTEGER;
ALTER TABLE steam.library_entries ADD COLUMN IF NOT EXISTS achievements_total INTEGER;
ALTER TABLE steam.library_entries ADD COLUMN IF NOT EXISTS achievements_synced_at TIMESTAMP;
ALTER TABLE steam.library_entries DROP COLUMN IF EXISTS completion_status;
ALTER TABLE steam.library_entries DROP COLUMN IF EXISTS progress_percent;

-- 成就计数必须同时未知或同时有效；0 / 0 与尚未同步的 NULL / NULL 不同。
ALTER TABLE steam.library_entries DROP CONSTRAINT IF EXISTS library_entries_achievements_ck;
ALTER TABLE steam.library_entries ADD CONSTRAINT library_entries_achievements_ck
    CHECK (
        (achievements_unlocked IS NULL AND achievements_total IS NULL)
        OR (
            achievements_unlocked IS NOT NULL
            AND achievements_total IS NOT NULL
            AND achievements_unlocked >= 0
            AND achievements_total >= 0
            AND achievements_unlocked <= achievements_total
        )
    );

COMMENT ON TABLE  steam.library_entries IS 'One ownership row per game; unique game_id prevents duplicates';
COMMENT ON COLUMN steam.library_entries.acquisition_type IS 'How THIS user obtained it, distinct from games.is_free_to_play';
COMMENT ON COLUMN steam.library_entries.achievements_unlocked IS 'Unlocked Steam achievements; NULL when unsynced or manual';
COMMENT ON COLUMN steam.library_entries.achievements_total IS 'Total Steam achievements; 0 means the Steam app has no achievements';
COMMENT ON COLUMN steam.library_entries.achievements_synced_at IS 'Timestamp of the latest achievement sync attempt for this entry';
COMMENT ON COLUMN steam.library_entries.purchase_records_complete IS 'FALSE = cost totals must be labelled incomplete';

-- ---------------------------------------------------------------------------
-- 5. purchases：每条游戏库记录可有多条购买记录
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS steam.purchases (
    purchase_id    BIGSERIAL      PRIMARY KEY,
    library_id     BIGINT         NOT NULL
                   REFERENCES steam.library_entries(library_id) ON DELETE CASCADE,
    purchase_date  DATE,
    paid_amount    NUMERIC(10, 2) NOT NULL CHECK (paid_amount >= 0),
    purchase_type  VARCHAR(8)     NOT NULL DEFAULT 'base',
    status         VARCHAR(8)     NOT NULL DEFAULT 'paid'
                   CHECK (status IN ('paid', 'refunded')),
    notes          TEXT,
    created_at     TIMESTAMP      NOT NULL DEFAULT now(),
    updated_at     TIMESTAMP      NOT NULL DEFAULT now()
);

COMMENT ON TABLE  steam.purchases IS 'Recorded purchases only; absence does NOT imply zero cost';
COMMENT ON COLUMN steam.purchases.paid_amount IS 'CNY only in v1.0; refunded rows are excluded from net spend';

-- 年度消费趋势按 purchase_date 筛选并分组。
CREATE INDEX IF NOT EXISTS idx_purchases_date ON steam.purchases (purchase_date);

-- openGauss 的 A 兼容模式将 DATE 映射为带时分秒的 timestamp(0)。
-- 此约束确保购买日期只保留到日，与底层存储类型无关。
ALTER TABLE steam.purchases DROP CONSTRAINT IF EXISTS purchases_purchase_date_day_ck;
ALTER TABLE steam.purchases ADD CONSTRAINT purchases_purchase_date_day_ck
    CHECK (purchase_date = date_trunc('day', purchase_date));

-- 以可重复执行的 ALTER 更新 purchase_type 约束，使旧数据库也支持 bundle。
-- 旧数据已满足扩展后的取值范围。
ALTER TABLE steam.purchases DROP CONSTRAINT IF EXISTS purchases_purchase_type_check;
ALTER TABLE steam.purchases ADD CONSTRAINT purchases_purchase_type_check
    CHECK (purchase_type IN ('base', 'dlc', 'bundle'));

-- ---------------------------------------------------------------------------
-- 6. sync_logs：每次 Steam 同步的独立日志
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS steam.sync_logs (
    sync_id          BIGSERIAL    PRIMARY KEY,
    sync_started_at  TIMESTAMP    NOT NULL DEFAULT now(),
    sync_finished_at TIMESTAMP,
    status           VARCHAR(16)  NOT NULL DEFAULT 'running'
                     CHECK (status IN ('running', 'success', 'failed')),
    fetched_count    INTEGER      NOT NULL DEFAULT 0
                     CHECK (fetched_count >= 0),
    message          TEXT
);

COMMENT ON TABLE steam.sync_logs IS 'Sync history; deliberately has no game FK so partial failures still log';
