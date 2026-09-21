# 环境搭建

从一台空机器到跑起来，按顺序复制下面的命令即可。全部命令在 Windows PowerShell
和 Linux / macOS 的 bash 下都验证过，只有创建虚拟环境那一步不一样，两个版本都给了。

预计耗时 10 到 15 分钟，其中装依赖占大头。

---

## 1. 前置条件

| 依赖 | 版本要求 | 检查命令 |
| --- | --- | --- |
| Python | 3.11 或更高 | `python --version` |
| Git | 任意近期版本 | `git --version` |
| pip | 跟随 Python 自带 | `pip --version` |

不需要数据库客户端，也不需要 Docker。SQLite 是 Python 标准库自带的。

可选依赖：

- Redis：只在把相似度矩阵挪出去时才需要，默认不用。
- Docker：只在第 7 节的可选容器化路径里用到。

---

## 2. 取代码

第一步，克隆仓库并进入目录。

```bash
git clone https://example.com/movie-lovers.git
cd movie-lovers
```

如果你拿到的只有压缩包，解压后进入顶层目录即可，后续命令完全一样。

---

## 3. 创建虚拟环境

Linux / macOS：

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
```

Windows PowerShell：

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

如果 PowerShell 报"禁止运行脚本"，先执行一次
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`，然后重新激活。

激活成功后命令行前面会出现 `(.venv)` 前缀。后面所有命令都要在这个状态下执行。

---

## 4. 安装依赖

```bash
pip install -r requirements.txt
```

开发模式额外装测试与检查工具：

```bash
pip install -r requirements-dev.txt
```

装完验证一下关键包：

```bash
python -c "import fastapi, numpy, sqlalchemy; print('deps ok')"
```

这条命令会打印 `deps ok`。打印别的说明依赖没装全。

---

## 5. 配置环境变量

第一步，复制示例配置。

```bash
cp .env.example .env
```

Windows 没有 `cp` 就用：

```powershell
Copy-Item .env.example .env
```

第二步，编辑 `.env`，至少改这两个值。

| 变量 | 说明 | 默认值 | 是否必填 |
| --- | --- | --- | --- |
| `SECRET_KEY` | JWT 签名密钥 | `change-me` | 必填，生产环境必须换 |
| `DATABASE_URL` | 数据库连接串 | `sqlite:///./data/app.db` | 可选 |
| `RECSYS_ARTIFACT_PATH` | 相似度矩阵路径 | `./artifacts/similarity.npz` | 可选 |
| `RECSYS_MAX_AGE_HOURS` | 相似度文件过期小时数 | `48` | 可选 |
| `LOG_LEVEL` | 日志级别 | `INFO` | 可选 |

生成密钥：

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

把输出填到 `SECRET_KEY` 后面。不要把这个文件提交到仓库，`.gitignore` 里已经排除了。

---

## 6. 初始化数据库

第一步，建目录。SQLite 不会自动创建父目录，缺了会报错。

```bash
mkdir -p data artifacts
```

第二步，执行迁移。

```bash
alembic upgrade head
```

看到 `Running upgrade -> 0001_initial` 之类的输出就是成功了。

第三步，导入示例数据。这一步是可选的，但第一次跑建议做，否则首页是空的。

```bash
python scripts/seed.py --movies 200 --users 20 --records 500
```

参数含义：`--movies` 导入电影数，`--users` 生成用户数，`--records` 生成观影记录数。
不传参数时默认 200 / 20 / 500。

第四步，重建一次相似度矩阵，否则推荐接口会走降级策略。

```bash
python -m recsys.build_similarity --output artifacts/similarity.npz
```

200 部电影的规模下这条命令几秒就跑完。输出末尾会有一行
`wrote artifacts/similarity.npz (nnz=xxxx)`。

---

## 7. 启动服务

开发模式，带热重载：

```bash
uvicorn api.main:app --reload --port 8000
```

看到 `Application startup complete` 就是起来了。

验证接口：

```bash
curl http://127.0.0.1:8000/health
```

返回 `{"status":"ok"}` 说明服务正常。

交互式接口文档在 http://127.0.0.1:8000/docs ，可以直接在浏览器里调接口。

可选，用容器跑：

```bash
docker compose up --build
```

容器路径下第 3 到第 6 步全部不需要手动执行，镜像里已经做完了。
但 `.env` 仍然要在宿主机上准备好，容器会挂载它。

---

## 8. 跑测试

```bash
pytest -q
```

只看核心领域逻辑：

```bash
pytest -q tests/domain tests/recsys
```

生成覆盖率报告：

```bash
pytest --cov=domain --cov=recsys --cov-report=term-missing
```

推荐模块的测试用的是固定随机种子的合成数据，所以在任何机器上结果都一致。
如果这条命令在不同机器上结果不一样，说明种子没生效，是个 bug。

---

## 9. 常见安装问题

**`pip install` 卡住或超时**
换国内源再试：`pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple`

**`alembic upgrade head` 报 `no such table`**
说明你之前跑过旧版本。删掉 `data/app.db` 重新执行第 6 步的第二步。

**`uvicorn` 命令找不到**
虚拟环境没激活。回到第 3 步重新激活，或者直接
`python -m uvicorn api.main:app --reload --port 8000`。

**端口 8000 被占用**
换端口：`uvicorn api.main:app --reload --port 8010`。

**推荐接口返回空数组**
相似度文件不存在或过期。执行第 6 步的第四步，然后重启服务。
接口返回里 `degraded` 字段为 `true` 就是这种情况。

**Windows 上 `mkdir -p` 报错**
Git Bash 和 PowerShell 都能用 `mkdir -p`。Windows 自带的旧命令行不支持，请换成 PowerShell。
