# City Poster Preflight · 城市海报创意与防返工

先帮你选方向，再帮你找出哪张还不能交。适用于城市文旅海报、系列图、客户项目及社媒首图。不是生图器或发布器。

- **选方向**：「保留同一座桥，不出图。给我三种不同的读法，指出各自最容易输在哪。」看 [12 种构图 × 8 种媒介](references/art-direction.md)。
- **只审稿**：「审五张原图和一张总览，只列三个最影响交付的问题。锁 Logo，模拟方形首图。」不重写文案。
- **授权改稿与复验**：「仅改题眼，比较两份同尺寸 PNG，并查签注与署名有没有被动。」按区域作差异，保持原件。
- **跨语言版本**：「为新文旅项目比较东京 ja-JP 与中文社媒各自的写法。」看 [当地语言、方向和地域证据](references/international-copy.md)。普通项目不自动套用 [一笔一城](references/yibi-yicheng.md)。

## 跑一个从失败到修正的例子

```sh
python scripts/check_locale.py --self-test
python scripts/check_locale.py examples/locale-smoke-tests.json
python scripts/make_demo.py ./demo-city
```

第三条生成本地合成图、数据、两轮报告和校样。第一轮：标题裁切 40% FAIL、署名误改 FAIL、坐标缺证 HOLD、阿语排印缺证 HOLD，以及一份**模拟证据** PASS。第二轮只解决前两个已演示的问题，仍不给没有证据的真实作品发通行证。对照 `summary.md`、`proofs.html`、`issues.csv`、`recheck.json`。本包不含私有 PDF、作品、字体或 Logo。完整样例建议安装 Pillow，离线可运行。

## 自己的材料

```sh
python scripts/check_locale.py path/to/manifest.json --report-dir ./review-01
python scripts/check_locale.py path/to/revised.json --previous-report ./review-01/recheck.json --report-dir ./review-02
python scripts/check_locale.py --require-release --json path/to/final.json
```

- **Python 3.9+ 标准库**：字段、地理格式、重复记录、PNG 头与重新计算的 SHA-256、SVG 结构、裁切几何、证据状态汇总和报告。
- **装 Pillow 后**：解码原图、标注、实际裁窗导出、像素差异；没有 Pillow 时锁区验收标 HOLD，不报通过。
- **没有图像工具**：仍能整理授权、创意方向与资料缺口，不能说看过原像素。没有联网不能独立核地名。没有合格语言审校者不能把正则通过当作当地人审过。SVG 元素检查不保证 Photoshop、PhotoCraft 或浏览器中的文字呈现。
- **发布门槛**：PASS 是符合已声明规格和已记录检查，不验证审核人身份、外部来源真伪或传播效果。没有实际作品或审核证据就用 HOLD。

[数据协议与状态](references/manifest.md) · [行为回归与验收](references/preflight-cards.md) · [Skill 入口](SKILL.md)
