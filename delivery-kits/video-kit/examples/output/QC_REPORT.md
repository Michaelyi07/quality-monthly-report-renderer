# clawhunt1388-demo 交付自检报告

- 生成时间：2026-09-19 09:33:55
- 生成工具：`qc/qc.py`（ffmpeg 实测，非人工目检）
- ffmpeg：ffmpeg version 7.1-essentials_build-www.gyan.dev Copyright (c) 2000-2024 the FFmpeg developers
- 结论：**PASS**（PASS 88 / WARN 0 / FAIL 0 / SKIP 0）

## 检查项明细

| 分组 | 检查项 | 结果 | 期望 | 实测 | 说明 |
| --- | --- | --- | --- | --- | --- |
| 时长 | 16:9 时长 | PASS | 24.000s ±0.5s | 24.000s | 偏差 +0.000s，在容差内 |
| 时长 | 9:16 时长 | PASS | 24.000s ±0.5s | 24.000s | 偏差 +0.000s，在容差内 |
| 时长 | 1:1 时长 | PASS | 24.000s ±0.5s | 24.000s | 偏差 +0.000s，在容差内 |
| 交付格式 | 16:9 分辨率 | PASS | 1920x1080 | 1920x1080 | 与约定比例一致 |
| 交付格式 | 16:9 像素宽高比 | PASS | 1:1 | 1:1 | 无变形 |
| 交付格式 | 16:9 编码 | PASS | H.264 + AAC | h264 + aac | MP4 标准交付编码 |
| 交付格式 | 16:9 帧率 | PASS | - | 30.00 fps | 从母版继承 |
| 交付格式 | 9:16 分辨率 | PASS | 1080x1920 | 1080x1920 | 与约定比例一致 |
| 交付格式 | 9:16 像素宽高比 | PASS | 1:1 | 1:1 | 无变形 |
| 交付格式 | 9:16 编码 | PASS | H.264 + AAC | h264 + aac | MP4 标准交付编码 |
| 交付格式 | 9:16 帧率 | PASS | - | 30.00 fps | 从母版继承 |
| 交付格式 | 1:1 分辨率 | PASS | 1080x1080 | 1080x1080 | 与约定比例一致 |
| 交付格式 | 1:1 像素宽高比 | PASS | 1:1 | 1:1 | 无变形 |
| 交付格式 | 1:1 编码 | PASS | H.264 + AAC | h264 + aac | MP4 标准交付编码 |
| 交付格式 | 1:1 帧率 | PASS | - | 30.00 fps | 从母版继承 |
| 字幕 | 中文乱码字符 | PASS | 0 | 0 | 无 U+FFFD 替换字符 |
| 字幕 | 英文重复词 | PASS | 0 | 0 | 无连续重复单词 |
| 字幕 | 标点与空格规范 | PASS | 0 | 0 | 符合规范 |
| 字幕 | 英文词表匹配 | PASS | 全部命中词表 | 0 个未命中 | 无生词 |
| 字幕 | 单行长度 | PASS | 中<=18字 / 英<=44字符 | 超长 0 条 | 全部在可读范围内 |
| 字幕 | 中英配对完整性 | PASS | 每条都有中文 | 0 条缺中文 | 双语齐备 |
| 授权范围 | M1 · license_name | PASS | 自制素材，权利归本方 | - | 凭证：examples/make_assets.py 生成记录 |
| 授权范围 | M1 · purpose | PASS | organic,paid_ads,internal | organic | 计划用法全部在授权范围内 |
| 授权范围 | M1 · platforms | PASS | douyin,youtube,wechat,bilibili | douyin,youtube | 计划用法全部在授权范围内 |
| 授权范围 | M1 · territories | PASS | CN,WW | CN | 计划用法全部在授权范围内 |
| 授权范围 | M1 · ratios | PASS | 16:9,9:16,1:1 | 16:9,9:16,1:1 | 计划用法全部在授权范围内 |
| 授权范围 | M1 · expiry | PASS | 2030-12-31 | 2026-09-30 | 发布日在授权有效期内 |
| 授权范围 | M1 · derivative | PASS | 允许 | 需要二次加工 |  |
| 授权范围 | M1 · file | PASS | - | D:\WorkBuddyProjects\clawhunt\delivery-kits\video-kit\examples\assets\clip_gradient_blue.mp4 | sha256=bc5be20aa77eec58… |
| 授权范围 | M2 · license_name | PASS | 自制素材，权利归本方 | - | 凭证：examples/make_assets.py 生成记录 |
| 授权范围 | M2 · purpose | PASS | organic,paid_ads,internal | organic | 计划用法全部在授权范围内 |
| 授权范围 | M2 · platforms | PASS | douyin,youtube,wechat,bilibili | douyin,youtube | 计划用法全部在授权范围内 |
| 授权范围 | M2 · territories | PASS | CN,WW | CN | 计划用法全部在授权范围内 |
| 授权范围 | M2 · ratios | PASS | 16:9,9:16,1:1 | 16:9,9:16,1:1 | 计划用法全部在授权范围内 |
| 授权范围 | M2 · expiry | PASS | 2030-12-31 | 2026-09-30 | 发布日在授权有效期内 |
| 授权范围 | M2 · derivative | PASS | 允许 | 需要二次加工 |  |
| 授权范围 | M2 · file | PASS | - | D:\WorkBuddyProjects\clawhunt\delivery-kits\video-kit\examples\assets\clip_testsrc.mp4 | sha256=123847274a6f7b4e… |
| 授权范围 | M3 · license_name | PASS | 自制素材，权利归本方 | - | 凭证：examples/make_assets.py 生成记录 |
| 授权范围 | M3 · purpose | PASS | organic,paid_ads,internal | organic | 计划用法全部在授权范围内 |
| 授权范围 | M3 · platforms | PASS | douyin,youtube,wechat,bilibili | douyin,youtube | 计划用法全部在授权范围内 |
| 授权范围 | M3 · territories | PASS | CN,WW | CN | 计划用法全部在授权范围内 |
| 授权范围 | M3 · ratios | PASS | 16:9,9:16,1:1 | 16:9,9:16,1:1 | 计划用法全部在授权范围内 |
| 授权范围 | M3 · expiry | PASS | 2030-12-31 | 2026-09-30 | 发布日在授权有效期内 |
| 授权范围 | M3 · derivative | PASS | 允许 | 需要二次加工 |  |
| 授权范围 | M3 · file | PASS | - | D:\WorkBuddyProjects\clawhunt\delivery-kits\video-kit\examples\assets\clip_gradient_warm.mp4 | sha256=6ccac7ba21887c17… |
| 授权范围 | M4 · license_name | PASS | 自制素材，权利归本方 | - | 凭证：examples/make_assets.py 生成记录 |
| 授权范围 | M4 · purpose | PASS | organic,paid_ads,internal | organic | 计划用法全部在授权范围内 |
| 授权范围 | M4 · platforms | PASS | douyin,youtube,wechat,bilibili | douyin,youtube | 计划用法全部在授权范围内 |
| 授权范围 | M4 · territories | PASS | CN,WW | CN | 计划用法全部在授权范围内 |
| 授权范围 | M4 · ratios | PASS | 16:9,9:16,1:1 | 16:9,9:16,1:1 | 计划用法全部在授权范围内 |
| 授权范围 | M4 · expiry | PASS | 2030-12-31 | 2026-09-30 | 发布日在授权有效期内 |
| 授权范围 | M4 · derivative | PASS | 允许 | 需要二次加工 |  |
| 授权范围 | M4 · file | PASS | - | D:\WorkBuddyProjects\clawhunt\delivery-kits\video-kit\examples\assets\clip_gradient_green.mp4 | sha256=cd814c8fc193b8aa… |
| 授权范围 | M5 · license_name | PASS | 自制素材，权利归本方 | - | 凭证：examples/make_assets.py 生成记录 |
| 授权范围 | M5 · purpose | PASS | organic,paid_ads,internal | organic | 计划用法全部在授权范围内 |
| 授权范围 | M5 · platforms | PASS | douyin,youtube,wechat,bilibili | douyin,youtube | 计划用法全部在授权范围内 |
| 授权范围 | M5 · territories | PASS | CN,WW | CN | 计划用法全部在授权范围内 |
| 授权范围 | M5 · ratios | PASS | 16:9,9:16,1:1 | 16:9,9:16,1:1 | 计划用法全部在授权范围内 |
| 授权范围 | M5 · expiry | PASS | 2030-12-31 | 2026-09-30 | 发布日在授权有效期内 |
| 授权范围 | M5 · derivative | PASS | 允许 | 需要二次加工 |  |
| 授权范围 | M5 · file | PASS | - | D:\WorkBuddyProjects\clawhunt\delivery-kits\video-kit\examples\assets\music_bed.wav | sha256=070595598ae33a23… |
| 画面 | 16:9 黑帧检测 | PASS | 0 段（阈值 0.30s） | 0 段 | 未检出黑场 |
| 画面 | 16:9 花屏检测 | PASS | 0 处 | 0 处 | 无孤立异常亮度帧 |
| 画面 | 16:9 卡帧检测 | PASS | 0 段 | 0 段 | freezedetect 未检出冻结画面 |
| 声音 | 16:9 响度 EBU R128 | PASS | I=-16.0 LUFS / TP<=-1.5 dBFS / LRA<=11.0 LU | I=-15.9 LUFS / TP=-4.1 dBFS / LRA=1.3 LU | 达标 |
| 声音 | 16:9 音画同步 | PASS | |偏差| <= 60ms | 起始 +0.0ms / 结尾 -12.0ms | 视音轨对齐 |
| 画面 | 9:16 黑帧检测 | PASS | 0 段（阈值 0.30s） | 0 段 | 未检出黑场 |
| 画面 | 9:16 花屏检测 | PASS | 0 处 | 0 处 | 无孤立异常亮度帧 |
| 画面 | 9:16 卡帧检测 | PASS | 0 段 | 0 段 | freezedetect 未检出冻结画面 |
| 声音 | 9:16 响度 EBU R128 | PASS | I=-16.0 LUFS / TP<=-1.5 dBFS / LRA<=11.0 LU | I=-15.9 LUFS / TP=-4.1 dBFS / LRA=1.3 LU | 达标 |
| 声音 | 9:16 音画同步 | PASS | |偏差| <= 60ms | 起始 +0.0ms / 结尾 -12.0ms | 视音轨对齐 |
| 画面 | 1:1 黑帧检测 | PASS | 0 段（阈值 0.30s） | 0 段 | 未检出黑场 |
| 画面 | 1:1 花屏检测 | PASS | 0 处 | 0 处 | 无孤立异常亮度帧 |
| 画面 | 1:1 卡帧检测 | PASS | 0 段 | 0 段 | freezedetect 未检出冻结画面 |
| 声音 | 1:1 响度 EBU R128 | PASS | I=-16.0 LUFS / TP<=-1.5 dBFS / LRA<=11.0 LU | I=-15.9 LUFS / TP=-4.1 dBFS / LRA=1.3 LU | 达标 |
| 声音 | 1:1 音画同步 | PASS | |偏差| <= 60ms | 起始 +0.0ms / 结尾 -12.0ms | 视音轨对齐 |
| 完整性 | 16:9 MD5 | PASS | - | 5a47cb1b259ad29e5063525f6d3fb0b7 | 3.85 MB |
| 完整性 | 9:16 MD5 | PASS | - | 89d1a62e041a5958b524c28f1be11833 | 3.71 MB |
| 完整性 | 1:1 MD5 | PASS | - | f8bff44b76e6d4184b890bcf4cc0cbc7 | 2.53 MB |
| 完整性 | 工程文件 clawhunt1388-demo_captions_zh.srt | PASS | - | f94b52ad7d1875f12b6e1e967f26538f | 随片交付 |
| 完整性 | 工程文件 clawhunt1388-demo_captions_en.srt | PASS | - | 081defc6a50f47f28f13b478fed248d6 | 随片交付 |
| 完整性 | 工程文件 clawhunt1388-demo_timeline.edl | PASS | - | 6e38b02f65a046f0f925e3444b9e3c29 | 随片交付 |
| 完整性 | 工程文件 clawhunt1388-demo_storyboard.used.json | PASS | - | 42cdea3c452f64717d95fba6692c3461 | 随片交付 |
| 完整性 | 工程文件 build_commands.txt | PASS | - | 0ab560f985a8688a67d26c3908e90306 | 随片交付 |
| 完整性 | 工程文件 concat_list.txt | PASS | - | 288ac4d928e9c4c5270fd331148dc307 | 随片交付 |
| 完整性 | 工程文件 subs_16x9.ass | PASS | - | ea51e7e23043cc309fa1919cbb2617f9 | 随片交付 |
| 完整性 | 工程文件 subs_1x1.ass | PASS | - | e7b25453dd6cc5a5dc4f54296473a92a | 随片交付 |
| 完整性 | 工程文件 subs_9x16.ass | PASS | - | 125273caacf54d46d410ab5145e3e348 | 随片交付 |

## 与甲方验收标准的对应

| 验收标准 | 覆盖的检查项 | 结果 |
| --- | --- | --- |
| Follow the agreed script, duration and aspect ratio. | 时长, 交付格式 | PASS |
| Use supplied materials only within their authorized scope. | 授权范围 | PASS |
| Check captions, spelling, picture and sound. | 字幕, 画面, 声音 | PASS |
| Deliver the agreed video format and any agreed editable files. | 交付格式, 完整性 | PASS |

---

PASS = 机器实测通过；WARN = 需人工复核；FAIL = 不满足交付标准；SKIP = 本机缺依赖未执行。
