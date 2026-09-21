# 电影爱好者功能 — 功能与技术说明

面向电影爱好者的三件套能力：**个性化推荐**、**片单**、**观影记录**。
本文档说明它解决什么问题、怎么落地的、接口长什么样，以及现在的边界在哪。

版本 v0.1.0 ｜ 状态 可演示 ｜ 最后更新 2026-09-19

---

## 1. 功能是什么

### 1.1 个性化推荐

根据用户的观影记录与评分，给出"下一部看什么"的候选列表。

- 冷启动阶段（记录少于 5 条）：按题材标签 + 高分的流行度排序，保证新用户第一屏有东西看。
- 有数据之后：走物品协同过滤（Item-CF），用"看过这部片子的人还看了什么"计算相似度。
- 每次推荐都带一句可读的理由，例如"因为你给《花样年华》打了 5 星"。理由是推荐结果的一部分，没有理由的推荐不下发。

### 1.2 片单

用户把电影组织成自己的列表，例如"周末补片""王家卫全集"。

- 每个片单有标题、简介、可见性（私密 / 链接可见 / 公开）。
- 片单里的条目可排序、可加备注，备注会一起展示给看到这个片单的人。
- 片单可以被其他人收藏，收藏数进入公开片单的排序权重。

### 1.3 观影记录

- 标记状态：想看 / 看过 / 弃坑。
- 看过之后可评分（1 到 5 星，允许半星）与写短评（上限 500 字）。
- 记录带时间戳，形成个人观影时间线，可导出 CSV。

---

## 2. 技术架构

```
┌──────────────┐        ┌────────────────────┐        ┌──────────────┐
│   前端 Web    │  HTTP  │   后端 API (FastAPI) │  SQL   │   SQLite     │
│  React + TS   │ ──────>│  REST + JWT 鉴权     │ ──────>│  (可换 PG)    │
└──────────────┘        └─────────┬──────────┘        └──────────────┘
                                  │
                                  │ 读取相似度矩阵
                                  v
                        ┌────────────────────┐
                        │  推荐服务 (离线任务)   │
                        │  每日重建 Item-CF     │
                        └────────────────────┘
```

三个模块边界清楚：

- `api/`  只处理请求、鉴权、参数校验，不写业务逻辑。
- `domain/` 片单与观影记录的领域规则，纯 Python，不依赖 Web 框架，可单测。
- `recsys/` 推荐计算，离线跑，产出 `artifacts/similarity.npz`，API 只读结果。

这样拆的直接好处是：推荐算法换掉不用动接口，接口换框架不用动算法。

---

## 3. 数据模型

| 表 | 关键字段 | 说明 |
| --- | --- | --- |
| `users` | id, nickname, created_at | 用户主表 |
| `movies` | id, title, year, genres, popularity | 电影主表，genres 为 JSON 数组 |
| `watch_records` | user_id, movie_id, status, rating, review, watched_at | 观影记录，(user_id, movie_id) 唯一 |
| `collections` | id, owner_id, title, intro, visibility | 片单主表 |
| `collection_items` | collection_id, movie_id, position, note | 片单条目，position 决定顺序 |
| `collection_follows` | user_id, collection_id | 片单收藏 |

约束说明：

- `watch_records.rating` 只在 `status = 'watched'` 时允许非空，由领域层校验。
- `collection_items.position` 用整数排序，插入时用 (prev+next)/2 避免整表重排。
- `visibility` 取值 `private / unlisted / public`，公开片单才进入广场排序。

---

## 4. 接口

基础路径 `/api/v1`，除标注外均需 `Authorization: Bearer <token>`。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/recommendations?limit=20` | 个性化推荐，返回 movie + score + reason |
| GET | `/movies/{id}` | 电影详情 |
| GET | `/movies?genre=&year=&q=` | 电影检索 |
| POST | `/watch-records` | 新建或更新观影记录（幂等，按 user+movie） |
| GET | `/watch-records?status=&page=` | 我的观影时间线 |
| GET | `/watch-records/export.csv` | 导出 CSV |
| POST | `/collections` | 新建片单 |
| GET | `/collections/{id}` | 片单详情（私密片单仅本人可见） |
| PATCH | `/collections/{id}` | 改标题、简介、可见性 |
| POST | `/collections/{id}/items` | 往片单加电影 |
| DELETE | `/collections/{id}/items/{movie_id}` | 从片单移除 |
| POST | `/collections/{id}/follow` | 收藏片单 |

推荐接口返回示例：

```json
{
  "items": [
    {
      "movie_id": 1293,
      "title": "花样年华",
      "score": 0.87,
      "reason": "因为你给《重庆森林》打了 5 星"
    }
  ],
  "strategy": "item_cf",
  "generated_at": "2026-09-19T10:00:00Z"
}
```

---

## 5. 推荐算法

物品协同过滤，余弦相似度。

1. 构造用户-物品隐式反馈矩阵：看过=1，评分按 (rating-3)/2 加权到 [0,1]。
2. 对物品向量做 L2 归一化，相似度矩阵 `S = X^T X`。
3. 只保留每个物品 Top-50 近邻，稀疏化存储，避免 O(n^2) 展开。
4. 预测分数：`score = sum(sim(i,j) * feedback(u,j)) / sum(|sim(i,j)|)`。
5. 过滤掉用户已经标记过的电影，按分数降序取前 N。

冷启动与降级：

- 用户反馈少于 5 条：走 `popularity * genre_affinity` 兜底，`strategy` 返回 `cold_start`。
- 相似度文件缺失或过期超过 48 小时：返回 `strategy = fallback`，业务不受影响，只是不准。
- 整个推荐服务不可用：接口返回空数组加 `degraded: true`，前端展示编辑精选，不报错页。

---

## 6. 性能与容量

| 指标 | 当前值 | 测量条件 |
| --- | --- | --- |
| 推荐接口 P95 | 38 ms | 1 万电影 / 5 万条记录 / 单机 SQLite |
| 相似度重建耗时 | 2 分 40 秒 | 同上，单进程 numpy |
| 片单详情 P95 | 21 ms | 片单 50 条以内 |
| CSV 导出 | 1 万条约 0.6 秒 | 流式写出，不驻留内存 |

数据量到百万级记录时，SQLite 需要换成 PostgreSQL，并把相似度矩阵挪到 Redis。这两处都已经在配置里留了开关，不需要改业务代码。

---

## 7. 已知限制

- 推荐只用了站内行为，没有接入外部评分数据源，新电影入库后需要积累行为才有推荐位。
- 半星评分在 CSV 导出里会保留小数，但第三方播放器导入时可能被截断成整数。
- 公开片单目前没有审核流程，违规内容只能事后下架。
- 相似度重建是全量重算，不是增量，数据量再大一档需要换成增量更新。

---

## 8. 这套骨架怎么给任意 feature 复用

`README.md / USER_GUIDE.md / SETUP.md` 的章节骨架是通用的，换一个 feature 只需要替换内容，不用重排结构。完整说明见 `skeleton/README.md`，模板文件在 `skeleton/`。

最短复用路径：

1. 复制 `skeleton/` 下的三个模板到新目录。
2. 填 `skeleton/feature.yaml` 里的功能名、模块清单、术语表路径。
3. 写完后跑 `python doc-qc.py --docs . --terms TERMS.md`，把 `DOC_QC_REPORT.md` 一起交付。

README 的八章对应关系固定不变：功能是什么、技术架构、数据模型、接口、核心算法、性能、已知限制、复用说明。固定章节的好处是可以机器校验，改一次模板就能批量更新所有 feature 的文档。
