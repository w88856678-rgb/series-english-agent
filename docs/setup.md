# 安装、运行与开发指南

日常怎么学，请先看 [产品首页](../README.md)。这份文档供首次安装、手动制作课程和开发时查阅。

运行环境：Python 3.9+，不需要安装第三方 Python 包或构建网页。学习 Agent 使用 Codex 等宿主的模型与工具；没有联网搜索能力时，可导入自己的字幕。

## 先体验网页（无需模型）

```sh
git clone https://github.com/w88856678-rgb/series-english-agent.git
cd series-english-agent
python3 skills/series-english/scripts/course.py init --library library --demo
python3 skills/series-english/scripts/course.py serve --library library --port 8765
```

打开 **http://127.0.0.1:8765/**。Windows 可把 `python3` 换成 `python`。示例是原创短剧 Coffee & Plans 的两节课程，共 15 条记录、12 个不同表达，第二节含 3 个复习词。**这不是《老友记》台词或原声。**

`init` 拒绝非空目录。已有课程库直接 `serve`，不要重新初始化。端口被占用时换一个端口，不要停止其他应用。

## 安装 Skill，开始和 Agent 学习

```sh
python3 scripts/install_skill.py
```

默认安装到 `$CODEX_HOME/skills/series-english`，未设置时为 `~/.codex/skills/series-english`。重新加载宿主的技能列表。其他支持相同 Skill 格式的宿主，可用 `--dest <技能父目录>` 指定位置；兼容性需按宿主能力确认。安装器不会覆盖已有 Skill。

示例请求：

> 用 $series-english 帮我学《海绵宝宝》第一季第一集。中文释义，B1 水平，课程保存在我的新课程库里。

> 用 $series-english 把这个 SRT 做成英语课程，每集最多 50 个实用表达，重复的保留为复习词。

> 用 $series-english 根据我导出的学习进度复习，先练 5 个词，一次问我一题。

如果未安装 Skill，也可在仓库中让 Agent 阅读 `skills/series-english/SKILL.md` 并遵循它。详细工作流程见 [学习 Agent](agent.md)。

## 手动制作或检查课程

先让 Agent 按 [课程格式](../skills/series-english/references/course-format.md) 编写课程 JSON；CLI 负责解析、验证和写入，不会自动理解词义。

```sh
python3 skills/series-english/scripts/course.py prepare subtitles.srt --source "用户提供的字幕" --output private/evidence.json
python3 skills/series-english/scripts/course.py validate private/lesson.json --evidence private/evidence.json
python3 skills/series-english/scripts/course.py add private/lesson.json --evidence private/evidence.json --library library
python3 skills/series-english/scripts/course.py export my-series-s01e01 --library library --output exports
```

`prepare` 的输入和证据输出应使用不同的文件。若两者实际指向同一文件，或输出位置是符号链接，命令会停止。单独指定的普通证据文件仍可重新生成，保留旧版时请另选文件名。

`prepare` 和 `review --output` 会检查输出文件的实际父目录。工具识别到由 `init` 建立的课程网站时，会在创建文件前停止，避免把原文或复习记录放进网站，或改写课程目录。识别依据是同一目录中的 `catalog.json`、`index.html`、`app.js` 和 `progress.js`。自定义或不完整的网站可能无法识别，请始终把证据和复习包放在独立的本地目录。

`add` 默认拒绝覆盖同集，明确更新时加 `--replace`。证据文件放在 `private/`，不放网站目录。`sourceLine` 和 `sourceForm` 会从网页数据中移除。跨集复习按同剧季、集排序重算，与导入顺序无关。

Anki：导入生成的 CSV，指令头已设置 Basic 卡片与字段。正面是原创英文例句，背面是译文、表达释义与音标。导入时保留文件顶部的四行指令，检查预览中是否只有两列。英文逗号、制表符、引号、换行和句首的井号会作为字段内容保留。导出前会先核对所有词条，缺少字段时提示词条序号。

### 更新前先查看影响

```sh
python3 skills/series-english/scripts/course.py add private/lesson.json --evidence private/evidence.json --library library --dry-run
```

预览与实际写入使用相同的证据检查和复习规则。即使同时传入 `--replace`，带有 `--dry-run` 的命令也不会写入。成功时只返回课程编号、操作类型、数量及变化标记。

- `added`、`removed`、`updated`、`unchanged` 按表达的进度编号统计。改变编号会算作删除旧表达并新增一条，旧学习记录不会自动迁移。
- `reordered` 表示保留的表达是否调换顺序，`metadataChanged` 表示原课程的标题等信息是否变化。替换时课程在列表中的位置保留。
- `otherReviewChanges` 是其他集里复习标记或首次出现集数发生变化的词条数。

确认要更新原课程后，去掉 `--dry-run` 并加上 `--replace`。若同一集存在多份课程或旧编号含多余空格，工具会停止写入。请先备份课程库和学习进度，再核对编号。

### 导出遇到文件占用时

卡片和笔记都写完临时文件后，导出器才会替换同名文件。如果替换笔记失败，程序会尝试恢复旧卡片，首次导出则撤回新增的卡片。关闭占用文件的应用后可重试。若提示未能回滚，请先检查提示的 `.export-` 子目录。有旧卡片时可从 `previous.csv` 找回。两次替换无法同时完成，断电或强制结束程序前请保留独立备份。

### 同一句话在两集出现时

[Anki 默认用首字段判断重复](https://docs.ankiweb.net/manual/importing/text-files#duplicates-and-updating)。默认导出保留原来的例句正面，适合将相同例句合在一起复习。需要按集单独记忆时，两集都用以下方式导出。

```sh
python3 skills/series-english/scripts/course.py export coffee-and-plans-s01e01 --anki-by-episode --library library --output exports-by-episode
python3 skills/series-english/scripts/course.py export coffee-and-plans-s01e02 --anki-by-episode --library library --output exports-by-episode
```

此选项在例句下一行加上课程编号与词条，Markdown 笔记不变。示例两集共 15 条记录，默认模式有 12 个不同正面，按集模式有 15 个。两种模式的正面不同，切换时请先做备份，避免在同一个集合重复导入两种版本。

## 发音、进度与边界

- 发音由浏览器和操作系统的英语语音提供，优先选择美式声音；可选声音与品质因设备而异。有些声音可能需要网络，取决于设备提供商。缺少声音时页面给出提示，不声称已播放。
- 没有录音、发音评分或剧集原声。连续跟读会播放词组和例句，再留出跟读时间。
- 进度存储在当前浏览器、当前网址下。更换端口、设备或清理浏览器数据前，请先导出备份。
- Agent 通过用户主动导出的文件读取进度，不会实时读取浏览器状态；不会自动发通知。
- 词形存在不等于词义正确。验证器检查结构和出现位置，语境、IPA、例句仍需 Agent 审校。每集最多 50 个是默认目标，不为凑数虚构表达。

语音服务被禁用、读取音色失败或设备中断播放时，仍可切换课程、显示中文和标记进度。若设备拒绝停止朗读，请使用系统控制暂停声音。安装了 Playwright 和 Chromium 的开发环境可用 `node tests/voice-browser.mjs` 运行模拟故障测试，测试只使用虚构文本和模拟语音。

### 命令行读取 JSON

课程、证据和进度文件可以使用带或不带 BOM 的 UTF-8。命令行遇到同一对象中重复的字段或进度编号就会停止，即使两个字段名只在转义写法上有区别。请在本地保留原文件，核对冲突内容后再重试。不同集中的同一表达各有自己的进度编号。

### 预览和恢复学习进度

网页也会检查同一对象内的重复字段。若备份里同一条进度出现两次，整份文件会在预览前被拒绝，即使只想恢复当前集。若浏览器已有的记录存在冲突，网页会暂停覆盖，仍可导出本次练习。请保留原文件，核实两份记录的时间和状态后再恢复。

1. 在原浏览器点「导出学习进度」，保管好 JSON 文件。文件包含课程和词条标识，勿上传到公开仓库。
2. 在目标浏览器点「恢复学习进度」并选择文件。核对新增、更新、保留本机和相同记录的数量。不同集的同一表达分别保存。预览期间不会写入。
3. 默认采用更新时间较新的记录。同一时刻的冲突保留本机版本。若只想补回缺失的词条，勾选「只补缺失记录」。原有的其他课程进度不会被删除。
4. 点「确认合并」后才会保存。取消或按 Esc 即放弃本次预览。若文件损坏、写入失败或另一页面已更新进度，本次恢复不会替换原记录。先导出本页进度，检查存储空间和其他标签页，再重试。

每份进度最多 50,000 条，备份上限为 10 MB。达到条数上限后仍可更新已有记录。新增或合并会超出限制时，本机保留原记录。若备份本身有效，但与本机合并后超限，可在预览中勾选「仅合并当前这一集的词条」。只有重新计算后不超限才能确认。备份本身超过限制或含有无效记录时，仍会在预览前停止。若只是浏览器空间不足，本页有效的练习标记仍可导出，关闭页面前请检查保存提示。

已有静态课程库的用户可以先备份进度和目录，在测试副本中将 `skills/series-english/assets/web/` 的网页文件一起更新，保留 `catalog.json`。请勿用新的示例课程库覆盖已有数据。

## 部署与隐私

生成的 `library/` 是独立静态网站，可部署到静态托管服务，包括 GitHub Pages。这是可选操作，推送代码不会自动公开你的课程。发布前仅选择有权分享的课程库。此仓库不包含个人《老友记》课程、数据库、绝对私人路径、字幕缓存或预生成第三方音频。

本地服务器只监听 `127.0.0.1`，只用于个人学习。没有多用户账号、云端进度同步或服务器模型 API。如果要做在线聊天产品，需要另外设计身份验证、密钥存储、模型后端与用量限制。

## 开发与贡献

```sh
python3 -m unittest discover -s tests -v
node --check skills/series-english/assets/web/app.js
node --test tests/progress.test.cjs
```

Python 工具测试覆盖字幕解析、无依据表达拒绝、重复与路径校验、反序导入、拒绝覆盖、导出和安装后的独立运行。GitHub Actions 在 Linux、macOS、Windows 上执行检查；网页语音仍须按设备实际测试。

欢迎通过 Issue 报告复现步骤，通过 PR 提交修改。请使用原创或获授权的小型样例，不上传完整商业剧集字幕、个人学习记录或 API 密钥。安全报告方式见 [SECURITY.md](../SECURITY.md)。


### 字幕分段检查

支持 UTF-8（含 BOM）、Windows 换行、逗号或点号表示的毫秒，以及带定位参数的 WebVTT。相邻的时间码即使缺少空行也会分别处理。遇到空字幕、时间倒序或无效时间码，按提示回到原文件对应行修正，再重试。解析失败时会保留原来的证据文件。TXT 每行一条，单独成行的数字也会保留。

### 只复习一集或少量表达

命令行和练习网页都按剧集首次出现的顺序分组。同一部剧按季号、集号排列，即使先导入了第二集也一样。限制复习数量时，优先级与到期时间相同的词条沿用这个顺序。网页加载、命令行复习和统计都会先核对课程编号及集内词条编号。遇到重复项时先停止，不改写课程库或进度。请先保留原文件，再按提示核对出错的位置。

`review` 可加 `--course coffee-and-plans-s01e02` 只查看指定课程，或加 `--limit 5` 先练五项。指定数量时先选手动标记的待复习词，再按到期时间从早到晚排列。同一表达在不同集里的状态分别计算。

将复习包交给本地口语练习页时，建议直接用命令写出 UTF-8 文件，避免终端重定向改变编码。输出位置必须在网站目录外，已有文件不会被覆盖。请勿提交复习包。

```sh
python3 skills/series-english/scripts/course.py review private/progress.json --library library --limit 5 --output private/review.json
```

恢复窗口会显示当前剧名、季集和标题，库内词条也按这些信息标注来源。读取文件期间切换到另一集或修改学习进度，会取消尚未打开的预览，请重新选择备份。可运行 `node tests/restore-browser.mjs` 用 Playwright 和 Chromium 在本地验证同名剧集的恢复流程。

恢复时可勾选「仅合并当前这一集的词条」。界面将显示范围外跳过的条数。它可以和「只补缺失记录」一起使用，不会删除或修改其他课的已有记录。

### 只看数量的进度摘要

`python3 skills/series-english/scripts/course.py summary private/progress.json --library library` 仅在本地统计课程总数、词条数、已掌握、待复习、未标记及库外记录数。同一个表达在不同集分开统计，已掌握但到期的词仍需要复习，因此两类数字会重叠。摘要不输出词条内容。
