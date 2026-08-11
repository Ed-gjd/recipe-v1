# 菜谱 #49

FTS5 全文搜索 + bigram 中文分词 + 图片上传 + 收藏评分。

## 功能

- 菜谱 CRUD（食材/步骤 JSON 数组）
- 全文搜索（中/英）
- 图片上传
- 收藏 + 评分

## 核心设计

- SQLite FTS5 倒排索引（MATCH + BM25 相关度）对比 LIKE 全表扫
- 中文分词用 bigram（2 字符滑动窗口切散索引，查询同切 OR 组合）
- 图片上传 Pillow WebP 缩略图（宽 600，比 JPG 小 30%）
- 收藏/评分：rating_count 记真实评分次数算平均

## 技术栈

- 后端：Python FastAPI + SQLite
- 前端：React 19 + Vite + Tailwind v4
- 部署：Docker Compose（web + nginx 双容器）

## 演示

- 线上（VM）：http://192.168.169.133:8091/

## 本地运行

```bash
.venv/bin/python -m uvicorn main:app --app-dir projects/recipe-v1 --port 8091
cd projects/recipe-v1/frontend && npm install && npm run dev   # http://localhost:5184
```

## 验收

- 本地 17/17 ALL GREEN → 线上 15/15 ALL GREEN
