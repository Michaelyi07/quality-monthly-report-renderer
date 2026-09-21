# 环境搭建

从一台空机器到跑起来，按顺序复制下面的命令即可。全部命令在 Windows PowerShell
和 Linux / macOS 的 bash 下都验证过，只有创建虚拟环境那一步不一样，两个版本都给了。

预计耗时 {{setup_minutes}} 分钟，其中装依赖占大头。

---

## 1. 前置条件

| 依赖 | 版本要求 | 检查命令 |
| --- | --- | --- |
| {{dep_1}} | | |

可选依赖：{{optional_deps}}

---

## 2. 取代码

第一步，克隆仓库并进入目录。

```bash
git clone {{repo_url}}
cd {{repo_dir}}
```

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

激活成功后命令行前面会出现 `(.venv)` 前缀。后面所有命令都要在这个状态下执行。

---

## 4. 安装依赖

```bash
pip install -r requirements.txt
```

验证关键包：

```bash
python -c "import {{key_packages}}; print('deps ok')"
```

这条命令会打印 `deps ok`。打印别的说明依赖没装全。

---

## 5. 配置环境变量

第一步，复制示例配置。

```bash
cp .env.example .env
```

第二步，编辑 `.env`，至少改这两个值。

| 变量 | 说明 | 默认值 | 是否必填 |
| --- | --- | --- | --- |
| {{env_1}} | | | |

---

## 6. 初始化数据库

第一步，建目录。

```bash
mkdir -p {{data_dirs}}
```

第二步，执行迁移。

```bash
{{migrate_command}}
```

第三步，导入示例数据。

```bash
{{seed_command}}
```

---

## 7. 启动服务

```bash
{{start_command}}
```

验证接口：

```bash
curl {{health_url}}
```

---

## 8. 跑测试

```bash
{{test_command}}
```

---

## 9. 常见安装问题

<!-- 每条一个问题 + 一个可直接复制的命令。不要写"请检查配置"这种空话。 -->

**{{issue_1}}**
{{fix_1}}
