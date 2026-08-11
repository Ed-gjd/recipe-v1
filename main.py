# main.py —— 菜谱 API
# 核心：FTS5 全文搜索（MATCH + BM25 相关度排序）vs LIKE 全表扫
# 图片：上传 → Pillow 缩略图转 WebP
import json
import os
import re
import io
import time
import uuid

from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
from PIL import Image

from db import get_conn, init_db, sync_fts, bigram

app = FastAPI(title="菜谱")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
)
init_db()

UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)


# ---------- 数据模型 ----------
class Ingredient(BaseModel):
    name: str
    qty: str = ""


class RecipeIn(BaseModel):
    title: str
    desc_text: str = ""
    category: str = ""
    ingredients: list[Ingredient] = []
    steps: list[str] = []
    prep_min: int = 0
    cook_min: int = 0


# ---------- 健康检查 ----------
@app.get("/healthz")
def healthz():
    return {"status": "ok"}


def row_to_recipe(row):
    r = dict(row)
    r["ingredients"] = json.loads(r["ingredients"])
    r["steps"] = json.loads(r["steps"])
    return r


# ---------- CRUD ----------
@app.get("/api/recipes")
def list_recipes(category: str = "", sort: str = "new"):
    """列表：可选分类筛选 + 排序（new 最新 / fav 最热 / rating 高分）"""
    conn = get_conn()
    order = {"new": "id DESC", "fav": "favs DESC", "rating": "rating DESC"}.get(sort, "id DESC")
    sql = "SELECT * FROM recipes"
    params = []
    if category:
        sql += " WHERE category=?"
        params.append(category)
    sql += f" ORDER BY {order}"
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return {"recipes": [row_to_recipe(r) for r in rows], "categories": get_categories()}


def get_categories():
    conn = get_conn()
    cats = [r[0] for r in conn.execute(
        "SELECT DISTINCT category FROM recipes WHERE category!='' ORDER BY category").fetchall()]
    conn.close()
    return cats


@app.get("/api/recipes/{rid}")
def get_recipe(rid: int):
    conn = get_conn()
    row = conn.execute("SELECT * FROM recipes WHERE id=?", (rid,)).fetchone()
    conn.close()
    if not row:
        raise HTTPException(404, "菜谱不存在")
    return row_to_recipe(row)


@app.post("/api/recipes")
def create_recipe(body: RecipeIn):
    if not body.title.strip():
        raise HTTPException(400, "标题不能为空")
    conn = get_conn()
    cur = conn.execute(
        "INSERT INTO recipes (title, desc_text, category, ingredients, steps, prep_min, cook_min) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (body.title, body.desc_text, body.category,
         json.dumps([i.model_dump() for i in body.ingredients], ensure_ascii=False),
         json.dumps(body.steps, ensure_ascii=False), body.prep_min, body.cook_min))
    sync_fts(conn, cur.lastrowid)
    conn.commit()
    conn.close()
    return {"ok": True, "id": cur.lastrowid}


@app.put("/api/recipes/{rid}")
def update_recipe(rid: int, body: RecipeIn):
    conn = get_conn()
    cur = conn.execute(
        "UPDATE recipes SET title=?, desc_text=?, category=?, ingredients=?, steps=?, prep_min=?, cook_min=? "
        "WHERE id=?",
        (body.title, body.desc_text, body.category,
         json.dumps([i.model_dump() for i in body.ingredients], ensure_ascii=False),
         json.dumps(body.steps, ensure_ascii=False), body.prep_min, body.cook_min, rid))
    if cur.rowcount:
        sync_fts(conn, rid)
    conn.commit()
    conn.close()
    if cur.rowcount == 0:
        raise HTTPException(404, "菜谱不存在")
    return {"ok": True}


@app.delete("/api/recipes/{rid}")
def delete_recipe(rid: int):
    conn = get_conn()
    row = conn.execute("SELECT cover FROM recipes WHERE id=?", (rid,)).fetchone()
    cur = conn.execute("DELETE FROM recipes WHERE id=?", (rid,))
    if cur.rowcount:
        sync_fts(conn, rid)   # sync_fts 对不存在的行执行 DELETE，清掉 FTS 条目
    conn.commit()
    conn.close()
    if cur.rowcount == 0:
        raise HTTPException(404, "菜谱不存在")
    # 删封面文件（触发器已同步 FTS 删除）
    if row and row["cover"]:
        try:
            os.remove(os.path.join(UPLOAD_DIR, os.path.basename(row["cover"])))
        except OSError:
            pass
    return {"ok": True}


# ---------- 核心：FTS5 全文搜索 ----------
@app.get("/api/search")
def search(q: str = "", category: str = ""):
    """FTS5 搜索：MATCH + BM25 相关度排序。
    对比 LIKE：LIKE '%词%' 要全表扫 + 无法排序相关度；FTS5 用倒排索引命中后 BM25 打分。"""
    q = q.strip()
    conn = get_conn()
    if not q:
        # 空查询退化为分类列表
        rows = conn.execute(
            "SELECT * FROM recipes WHERE (?='' OR category=?) ORDER BY id DESC",
            (category, category)).fetchall()
        conn.close()
        return {"recipes": [row_to_recipe(r) for r in rows], "engine": "list"}

    # FTS5 MATCH：查询词也做 bigram（与索引侧一致），再 OR 组合。
    # 为什么：索引存的是 bigram token（"西兰 兰花"），查询"西兰花"直接 MATCH
    # 匹配不到（3字短语 vs 2字token）；bigram 后变"西兰 OR 兰花"就能命中。
    tokens = [t for t in re.split(r"[\s,，。、]", q) if t]
    if not tokens:
        conn.close()
        return {"recipes": [], "engine": "fts5"}
    grams = []
    for t in tokens:
        for g in bigram(t).split():
            if g:
                grams.append(g)
    if not grams:
        conn.close()
        return {"recipes": [], "engine": "fts5"}
    match = " OR ".join(f'"{g}"' for g in grams)
    sql = """SELECT r.* FROM recipe_fts f
             JOIN recipes r ON r.id = f.id
             WHERE recipe_fts MATCH ? AND (?='' OR r.category=?)
             ORDER BY bm25(recipe_fts)"""
    rows = conn.execute(sql, (match, category, category)).fetchall()
    conn.close()
    return {"recipes": [row_to_recipe(r) for r in rows], "engine": "fts5", "query": q}


# ---------- 图片上传：Pillow 缩略图 WebP ----------
@app.post("/api/upload")
async def upload(file: UploadFile = File(...)):
    """上传封面图：校验类型 → 存原图 → 生成 WebP 缩略图（宽 600）"""
    if file.content_type not in ("image/jpeg", "image/png", "image/webp"):
        raise HTTPException(415, "仅支持 JPG/PNG/WebP")
    raw = await file.read()
    if len(raw) > 5 * 1024 * 1024:
        raise HTTPException(413, "图片超过 5MB")
    try:
        img = Image.open(io.BytesIO(raw))
    except Exception:
        raise HTTPException(400, "无法解析图片")

    name = f"{uuid.uuid4().hex}"
    # 原图
    orig_path = os.path.join(UPLOAD_DIR, f"{name}.jpg")
    img.convert("RGB").save(orig_path, "JPEG", quality=85)
    # WebP 缩略图（宽 600，网页加载快）
    thumb = img.convert("RGB")
    thumb.thumbnail((600, 600))
    thumb_path = os.path.join(UPLOAD_DIR, f"{name}.webp")
    thumb.save(thumb_path, "WEBP", quality=80)
    return {"url": f"/uploads/{name}.webp", "orig": f"/uploads/{name}.jpg", "name": name}


# ---------- 静态图片 ----------
@app.get("/uploads/{fname}")
def serve_upload(fname: str):
    # 防路径穿越：只允许字母数字点横线
    if not re.match(r"^[A-Za-z0-9_.-]+$", fname):
        raise HTTPException(400, "非法文件名")
    path = os.path.join(UPLOAD_DIR, fname)
    if not os.path.exists(path):
        raise HTTPException(404, "文件不存在")
    return FileResponse(path)


# ---------- 收藏 / 评分 ----------
@app.post("/api/recipes/{rid}/fav")
def toggle_fav(rid: int):
    conn = get_conn()
    cur = conn.execute("UPDATE recipes SET favs=favs+1 WHERE id=?", (rid,))
    conn.commit()
    conn.close()
    if cur.rowcount == 0:
        raise HTTPException(404, "菜谱不存在")
    return {"ok": True}


@app.post("/api/recipes/{rid}/rate")
def rate(rid: int, score: float = 5.0):
    if not 1 <= score <= 5:
        raise HTTPException(400, "评分需 1-5")
    conn = get_conn()
    row = conn.execute("SELECT rating, rating_count FROM recipes WHERE id=?", (rid,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(404, "菜谱不存在")
    # 平均分：new = (old * n + score) / (n+1)，rating_count 记录真实评分次数
    n = row["rating_count"]
    new_rating = (row["rating"] * n + score) / (n + 1)
    conn.execute(
        "UPDATE recipes SET rating=?, rating_count=rating_count+1 WHERE id=?",
        (round(new_rating, 1), rid))
    conn.commit()
    conn.close()
    return {"ok": True, "rating": round(new_rating, 1)}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8091)
