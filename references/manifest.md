# 清单、校样和复核协议（v2）

接受 UTF-8 JSON 数组、单对象或 `{"assets":[...]}`，也可用 `-` 从标准输入读清单。不联网、不发布。每条代表一个具体发行语×渠道×版本的文件，ID 不能重复。旧字段 `id/city/spot/source/review/png_sha256` 仍可读，与新字段同时填写但值不一致会失败。旧清单的 `copy_review/raster_review` 不替代新版逐项签核。

| 用途 | 字段 |
| --- | --- |
| 核心 | `asset_id, profile, mode, status, project, city_id, version, channel`。profile = general（默认）、client、yibi-yicheng；mode = review、revise、batch。status = draft、review、release-ready，代表意图而非结果。 |
| 名字与语言 | `city_local, spot_local, locale, direction, copy_mode, headline`。无题眼用 copy_mode=none，普通海报可不填地标；按客户约定增加 `expected_copy` 对象，记录渲染时要核的文字。 |
| 事实与点位 | `name_source, landmark_source, coordinate_source, coordinate_locator, source_crs, lat, lon, coordinates, point_type`。名称、画中地标、点位分别记录；同一网页兼用时具体指出地点/坐标证据。WGS84 整分示例：`36°03′N 120°19′E`；point_type = landmark、viewpoint 或 area，不把机位打印到海报。无坐标需求的通用项目不用强加。 |
| 文件 | `file, file_sha256, svg_file, svg_sha256`。用实际文件的相对路径，默认以清单所在目录为根，拒绝绝对路径、路径越界、重复键。PNG 实际哈希与填值不符为 FAIL。 |
| 裁切 | `target_crop` 为 `[x,y,w,h]` 或 `{"aspect":[1,1],"offset":[0,0]}`，后者基于居中模拟；`protected_regions` 为 `{"city-name":[x,y,w,h]}`。默认保护区保留 100%；只有确认允许时调整 `crop_min_fraction`。未知平台参数不冒充真实裁切。 |
| 改稿 | `before_file, before_sha256, allowed_regions, locked_regions, tolerance`。只改文字也须留基准图；不自动对齐或缩放。矩形均按原图实际像素，允许区用数组，锁定区用名字到矩形的对象。tolerance 默认 0，最多 8，非零须解释渲染原因。 |
| 审批 | `checks`：如 raster、copy、layout、landmark、location、locked_regions、svg。每项填写 result（PASS/FAIL/HOLD/N/A）。PASS 需要 reviewer、reviewed_at（ISO 日期）、evidence、fingerprint，指向报告里的对应作用域。N/A 需要理由，并不能替代必需项。 |

先用已标注真实框和真实文件生成报告，记录其中 `proof.scopes` 内各项摘要。看实际文件后填签核，再以新报告目录复跑。图片重导出后，像素相关签核失效；同文件换渠道只改变相关布局范围。程序输出哪些证据过期，不会替设计师自动补签。

- **FAIL**：结构错误、明确失败、锁区被改、已知保护框被裁或哈希不匹配。
- **HOLD**：资料不可判、文件或依赖缺失、签核不足、或尚未提交交付。草稿只要无结构错误可正常退出，但不会是 PASS。
- **PASS**：交付意图完整，经机器检查和审核记录共同支持。程序不自己确认身份、语言或照片真伪。
- 退出码：0 = 无输入/检查失败且发布意图均通过（普通草稿可 HOLD）；1 = 逐条问题或请求交付但未 PASS；2 = 整批输入/输出错误。完整结果不因一条坏记录丢失。

无复制权限不要分享包含客户素材的校样。将自动生成的报告存用户指定或私有目录，不要将报告与底图自动提交公开 GitHub。
