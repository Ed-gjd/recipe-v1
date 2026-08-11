# db.py —— 菜谱数据层
# 核心：FTS5 全文搜索（倒排索引，BM25 相关度）对比 LIKE 全表扫
# 中文分词：用 bigram（每 2 字符滑动窗口切散）——与 ES 的 ngram analyzer 同源，
#   让任意 2 字查询（番茄/鸡蛋/豆腐…）都能命中；诚实说明生产用 jieba/ES 标准分词
import os
import re
import sqlite3

DB = os.path.join(os.path.dirname(__file__), "data", "recipe.db")

# 中文 bigram 分词：把"番茄炒蛋"切成"番茄 茄炒 炒蛋"（滑动窗口，空格分隔）
# 这样 FTS 索引每个 2 字片段，查询"番茄"或"炒蛋"都能 MATCH 命中
def bigram(text: str) -> str:
    # 去掉标点空白，保留中文/英文/数字
    clean = re.sub(r"[^一-鿿A-Za-z0-9]", "", text or "")
    if len(clean) <= 2:
        return clean
    return " ".join(clean[i:i+2] for i in range(len(clean) - 1))


def get_conn():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db():
    conn = get_conn()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS recipes (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        title       TEXT NOT NULL,
        desc_text   TEXT DEFAULT '',
        category    TEXT DEFAULT '',
        ingredients TEXT NOT NULL,            -- JSON 数组
        steps       TEXT NOT NULL,            -- JSON 数组
        prep_min    INTEGER DEFAULT 0,
        cook_min    INTEGER DEFAULT 0,
        cover       TEXT DEFAULT '',
        favs        INTEGER NOT NULL DEFAULT 0,
        rating      REAL NOT NULL DEFAULT 0,
        rating_count INTEGER NOT NULL DEFAULT 0,  -- 评分次数（算平均分用）
        created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
    );

    -- FTS5 全文搜索表：独立表，存 bigram 分词后的纯文本（标题+描述+食材名）
    CREATE VIRTUAL TABLE IF NOT EXISTS recipe_fts USING fts5(
        title,
        desc_text,
        ingredients_text,
        id UNINDEXED
    );
    """)
    conn.commit()
    seed(conn)
    conn.close()


def sync_fts(conn, rid: int):
    """Python 层显式同步一条菜谱到 FTS 索引（bigram 分词）。
    不用 SQL 触发器：分词逻辑（bigram/json_each）在 Python 里写更清晰可控。"""
    import json
    row = conn.execute("SELECT * FROM recipes WHERE id=?", (rid,)).fetchone()
    if not row:
        conn.execute("DELETE FROM recipe_fts WHERE id=?", (rid,))
        return
    # 食材名拼成"番茄 鸡蛋 葱花"再 bigram
    ing_names = " ".join(i.get("name", "") for i in json.loads(row["ingredients"]))
    conn.execute("DELETE FROM recipe_fts WHERE id=?", (rid,))
    conn.execute(
        "INSERT INTO recipe_fts (id, title, desc_text, ingredients_text) VALUES (?, ?, ?, ?)",
        (rid, bigram(row["title"]), bigram(row["desc_text"]), bigram(ing_names)))


def seed(conn):
    if conn.execute("SELECT COUNT(*) FROM recipes").fetchone()[0] > 0:
        return
    import json
    seeds = [
        ("番茄炒蛋", "国民家常菜", "热菜",
         [{"name": "番茄", "qty": "2个"}, {"name": "鸡蛋", "qty": "3个"}, {"name": "葱花", "qty": "少许"}],
         ["番茄切块，鸡蛋打散加盐", "热锅凉油炒蛋至凝固盛出", "爆香葱花下番茄炒出汁", "倒回鸡蛋翻炒调味"], 5, 10),
        ("红烧肉", "肥而不腻的经典", "热菜",
         [{"name": "五花肉", "qty": "500g"}, {"name": "冰糖", "qty": "20g"}, {"name": "生抽老抽", "qty": "适量"}],
         ["五花肉切块焯水", "冰糖炒出糖色", "下肉块上色加调料", "小火焖 40 分钟收汁"], 15, 50),
        ("皮蛋瘦肉粥", "早餐暖胃首选", "粥",
         [{"name": "大米", "qty": "100g"}, {"name": "皮蛋", "qty": "1个"}, {"name": "瘦肉", "qty": "80g"}],
         ["大米泡 30 分钟", "瘦肉切丝腌制备用", "水开下米熬至开花", "下皮蛋瘦肉煮 10 分钟调味"], 10, 40),
        ("酸奶蛋糕", "免烤箱甜点", "甜点",
         [{"name": "酸奶", "qty": "200g"}, {"name": "鸡蛋", "qty": "4个"}, {"name": "玉米淀粉", "qty": "30g"}],
         ["蛋黄蛋白分离", "蛋黄加酸奶淀粉拌匀", "蛋白打发至湿性", "混合倒入模具蒸 40 分钟"], 15, 45),
        ("麻婆豆腐", "下饭神器", "热菜",
         [{"name": "嫩豆腐", "qty": "1块"}, {"name": "肉末", "qty": "100g"}, {"name": "豆瓣酱", "qty": "1勺"}],
         ["豆腐切块焯盐水", "炒肉末下豆瓣酱出红油", "加豆腐炖入味", "水淀粉勾芡撒花椒面"], 10, 15),
    ]
    for title, desc, cat, ings, steps, prep, cook in seeds:
        cur = conn.execute(
            "INSERT INTO recipes (title, desc_text, category, ingredients, steps, prep_min, cook_min) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (title, desc, cat, json.dumps(ings, ensure_ascii=False),
             json.dumps(steps, ensure_ascii=False), prep, cook))
        sync_fts(conn, cur.lastrowid)
    conn.commit()
