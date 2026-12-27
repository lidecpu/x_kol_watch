# X KOL Watch

每天按 `kols.txt` 扫描最近 24 小时的公开 KOL 推文，过滤和翻译后采集市场全景，统一编号、首页在前，连续发送到 Telegram。

这个仓库通过 Cloudflare Worker 定时触发 GitHub Actions，不需要在本地长期挂脚本。

## 功能

- 每天北京时间 `23:30` 自动触发市场首页和中文 KOL 报告
- 支持在 GitHub Actions 页面手动运行
- 只翻译英文推文。去掉推广尾注后，正文只要含中文（包括中英混排）就保留原文，不调用在线或离线翻译，也不展示旧译文。
- Telegram 按 KOL 分组发送，长内容自动拆分
- Telegram 首页显示 BTC/ETH 现价和 24H 涨跌、市场现货和合约、清算价、质押、稳定币、ETF、机构持仓、宏观日程、美国国债总额及各期限收益率
- 定时任务同一天同模式只发送一次，避免重复发 Telegram
- 过滤广告、抽奖、短回复、URL 残片、长钱包地址和单独币种词。含降息、加息、利率不变或成交量等市场信号的快讯不会仅因篇幅短而被过滤。

市场现货总量优先使用 CoinGecko；其接口超时、限流、返回错误或成交量异常时改用 CoinPaprika 的全网美元 24H 成交量，报告标注备用来源。涨跌额和涨跌幅均取自同一来源，不与其他来源或历史缓存拼接。DEX 使用 DefiLlama，CEX 仍为全网减 DEX 的估算，两家数据源的覆盖范围可能不同。备用数据超过一小时、成交量异常或两源均失败时显示“暂不可用”，不填充虚假数值。

合约成交额、持仓和 24H 爆仓优先读取 CoinGlass 页眉。成交或持仓缺项时，用 CoinGecko 有数据的交易所汇总并按 BTC 现价换算，标注交易所家数。只与同一来源、相同样本、距 24 小时目标不超过 30 分钟的记录比较。币安费率仅指 BTCUSDT、ETHUSDT 永续。Hyperliquid 清算价每侧最多显示三根强度不低于最高柱 40% 的大柱。

ETH 质押使用 Validator Queue 页面约数和页面更新时间，超过 24 小时不采用。USDT、USDC 成交分别校验；缺少对照点时只显示成交额。BTC、ETH 现货 ETF 资金流分别刷新 Farside Investors，缺项不填零、不用旧值补齐。

## 配置 Secrets

在 GitHub 仓库页面打开：

```text
Settings -> Secrets and variables -> Actions -> Repository secrets
```

添加以下 4 个 Secret：

```text
X_AUTH
X_CT0
TELEGRAM_BOT_TOKEN
TELEGRAM_CHAT_ID
```

Secret 只填值本身，不要填 `KEY=value` 整行，也不要把 bot 名称填进 `TELEGRAM_BOT_TOKEN`。

## 手动运行

### 市场首页和中文 KOL

每日定时由 Worker 启用 `public_kol_delivery`，市场首页和 KOL 正文作为独立 Telegram 消息发送。首页先发，所以后续 KOL 扫描或翻译失败不影响首页。KOL 正文从第 1 页独立编号。

手动重跑整套流程时只勾选 `public_kol_delivery`，保留 `max_kols=0` 并填写唯一的 `send_once_key`；如果首页已经发送，只勾选 `public_kol_only` 并沿用原标识。首页保留 Worker 的日期标识；KOL 使用 `public-kol:` 前缀防重复。全部账号均已尝试且仅有不超过 10% 的可补查缺项时，发送已核验内容并注明缺项。遇到访问限制、连续服务故障未恢复、未检查账号、翻译未完成或无正文时不发送 KOL 正文，不回滚首页。进度不完整时先核对记录，不换新标识重发。

### 补发与回执

`public_kol_only` 优先续发原分页快照。没有开始发送时，复用同批次 6 小时内的采集或翻译断点；没有断点时，只有原批次在 6 小时内成功发送过市场首页，才允许首次扫描。断点损坏、过期或与名单、批次不符时停止，避免误发新内容。翻译结果没有中文，或仍是未经翻译的英文原文时，不算翻译成功。

Telegram 直连在写入请求前发生临时建连故障时最多重连两次。HTTP 429 按响应头和响应正文要求的较长时间等待，超过 120 秒则停止，不提前重试。发送后断线或无法核实回执时，查看 Telegram 实际收到的最后一页，在 `confirmed_kol_page` 填写该页码（未收到填 0），沿用原 `send_once_key`。普通补扫或续翻不要填页码。续发完成只清理对应批次快照及断点，不清除发送记录。

### 公开时间线检查

分组标题按实际展示顺序编号，例如 `① 零下二度 @jackli727`、`② OpenAI @OpenAI`。同一作者跨页沿用原号并标“续”，第 51 位起逐位加圈（如 `⑤①`）。首页区分已查人数和实际展示人数。

在 `X KOL Daily` 中只勾选 `public_kol_preview`，`max_kols=0` 表示检查 `kols.txt` 全部账号。该任务独立运行，不使用 X 登录凭据、浏览器或正式缓存，不翻译、不发 Telegram、不上传正文和断点文件。日志包含每个账号的状态和最终统计。原 `scan_kol` 仍为浏览器模式。

本地运行 `python -B x_kol_daily.py --public-kol --no-send --translate-limit 0` 可生成预览。`--no-translate` 禁用翻译。默认查询开始前 24 小时，每人首轮最多 5 页，启用补扫时各轮合计最多 12 个有效页面。本人回复的时间仅用于判断是否翻过查询窗口，回复不进入报告。核对作者与发帖时间，排除回复、转推；未看到近期原创不代表账号未发帖。部分失败或未完成时退出码为 2，遇到 401、403、429 立即停止。

公开预览默认用完整版，按账号分组，每人从新到旧最多展示 8 条。显示北京时间月日和时分，长文分段，跨页重复作者名并标记续页，不附加原帖或引用网址。按原文去重，只合并去掉网址、推广尾句和空白后相同的长正文，保留其他来源。翻译保护币种数量、美元金额、百分比等字段，缺失或重复时标记失败。均价等短语在中文里可以调整语序，只有两次翻译中相关字段的顺序一致，且最终译文保留全部字段时才接受。`--telegram-per-kol 0` 仅预览时可取消展示限制。可选 `--telegram-mode focus` 精华版默认每人 1 条、正文约 120 字。`--translate-limit 0` 尝试翻译全部入选推文（受翻译时间预算限制）；`--no-translate` 不向翻译服务提交内容。

本地报告位于 `reports/public-kol-*.md`。进度保存在 `state/<run_id>.json`，不应上传。使用相同名单与参数，加 `--resume-public <run_id>` 可手动补查未完成账号，仍以原开始时间为准。

`public_kol_ids.json` 只记录公开账号名和核验过的数字 ID，不保存推文。名单决定扫描对象，映射表不会启用已暂停的账号。已核验账号的首轮、翻页和补扫直接按 ID 读取，复核返回的账号名和作者 ID；身份不符或受保护时停止采集该账号并报告缺项。新增账号没有 ID 时先按名称查询。`--public-kol --dry-run` 的 `pinned` 表示匹配了 ID 的账号数。更换 ID 后需重新开始扫描，不续用之前的断点。

启用 `--public-retry` 后，连续三次临时服务故障（500、502、503、504 或网络超时等）触发退避。首轮和常规补扫共享 90 秒、180 秒、360 秒三次长等待。用过前两次长等待后，若当前轮次自上次暂停以来有账号成功完成，先短等 20 秒再继续，首轮和补扫合计最多四次短等待。持续故障仍按长等待和原停止条件处理。最后一个目标完成后不再等待。遇到 401、403、429 立即停止，不进入自动续扫。

定时日报和 `public_kol_only` 因临时故障无法发送时，先等待 3 分钟、7 分钟各续扫一轮。若上一轮有账号恢复且仍未达到发送条件，最多再等 2 分钟、3 分钟各补查一轮。每轮连续三次服务故障就停下，达到发送条件即结束恢复。自本次扫描开始满 30 分钟后不再发起额外续扫请求。日志标记为 `[public-recovery]`，记录每轮恢复数。自动续扫及同批次重跑优先处理上次临时故障中断位置之后的未完成账号，保留原时间窗口、分页位置和名单顺序。不会重发首页或启动新工作流。

独立发送 KOL 日报时，`cache/kol-scan.json` 随 Actions 缓存保存本期扫描和翻译进度。6 小时内重跑同一发送标识时，名单、账号 ID、查询时长和条数限制都匹配才从原时间窗口恢复。翻译阶段直接使用本期已采集的内容，不重新采集。发送成功、批次不匹配或断点过期时清理该文件。已开始发送的电报仍优先按原有分页记录处理。

### 离线备用翻译

Google 返回无效中文或金融字段校验失败时，先完成其余条目，再用离线模型只补译被拒的原文一次。同一原文只处理一次。补译最多使用总翻译预算中剩余的 90 秒，不额外延长 15 分钟期限。仅通过校验的补译才记为恢复；仍不合格的计入原有缺项上限。日志中的 `[translation-error]` 是单次失败，最终以 `[translation-repair]` 和日报统计为准。

定时日报和 `public_kol_only` 默认先使用 Google。首次 HTTP 429 时保存断点；若离线引擎就绪，当前条目从原文开始重译，其余待译内容也只在 Actions 运行器本机处理。重跑命中冷却期时可直接离线续翻。手动确认页码续发时不准备模型，不重新翻译。采集遇到 401、403、429 仍立即停止。

模型和运行程序单独缓存于 `state/offline-en-zh/`，约 1.3 GB。使用 [Qwen3.5-2B 的 Q4_K_M 量化版](https://huggingface.co/unsloth/Qwen3.5-2B-GGUF) 与 [llama.cpp b13733](https://github.com/ggml-org/llama.cpp/releases/tag/b13733)。版本、文件大小和 SHA-256 固定在 `offline_translation.py`。启动前核验文件，只在回环地址提供推理，结束关闭。无需新增翻译密钥，备用路径不把推文提交给其他网站。模型输出仍可能出现语义错误，自动校验不能代替人工核对。

模型加载和推理共用原有 15 分钟翻译预算。每处理 10 项或遇到限流、时间耗尽、推理中断时保存进度。已知翻译错误不超过入选总条数的 10% 且无待处理项时，跳过错误条目并在日报中注明；超过上限或仍有待处理项时不发送。GitHub 仓库变量 `KOL_OFFLINE_FALLBACK=0` 可关闭备用。关闭或准备失败时沿用 Google 退避：至少等 2 分钟、5 分钟，第三次 429 后至少冷却 10 分钟，尊重更长的 `Retry-After`。

只读验收：在 Actions 运行 `Offline translation check`，`batch` 填 6 小时内处于翻译阶段的原始 `send_once_key`（不含 `public-kol:` 前缀）。只使用原断点，不扫描、调用 Google、发送或写回日报缓存。输出条数与耗时，不输出正文。该任务不代替正式补发。

首轮后等 30 秒，按原时间窗口定向补查失败账号和未完成分页。已配置 ID 的时间线补查仍遇临时故障时，等 60 秒，从断点再查一次。未配置 ID 的账号在时间线 404/500 后核对公开资料，资料页 404 时等 30 秒复核一次，有时间线需要复核时一起等 60 秒。若时间线 404 恢复后只见旧原创，在原页数预算内复核窗口。

以页尾连续三条本轮新见、时间已核验且早于窗口的本人记录判断边界，允许回复时间乱序。重复分页标记或连续两页只返回重复记录时，保留已取得的帖子，丢弃失效分页位置；开启补扫后最多从首页复查一次。仍有缺项时返回 2，报告区分资料查询和时间线错误。公开时间线抽样不保证穷尽所有推文。

### 常规任务

进入 GitHub Actions 页面，选择 `X KOL Daily`，点击 `Run workflow` 即可手动触发。默认只发送市场全景。`scan_kol` 和 `send_kol` 仅用于旧浏览器流程，与公开时间线选项分开使用。

本地只生成市场首页、不扫描 KOL：

```text
python x_kol_daily.py --market-only --telegram-preview
```

发送单条市场首页时显式使用 `--send`。需要防止同一次操作重复发送时，提供唯一的 `--send-once-key`：

```text
python x_kol_daily.py --market-only --send --send-once-key "market-YYYYMMDD-purpose"
```

本机扫描使用桌面 `Google szwechat8` 的 X 登录态。先打开这个快捷方式，确认 CDP 地址实际对应 `szwechat8`，再把下方占位符替换为核验后的本机地址：

```text
python x_kol_daily.py --cdp-url "<VERIFIED_LOCAL_CDP_URL>" --max-kols 2 --no-search-fallback --no-translate --no-send
```

`--cdp-url` 必须显式提供本机地址。程序访问 X 前会核验 Chrome 数据目录，不是 `szwechat8` 就停止。多个 Chrome 可能分别监听 IPv4、IPv6 的同一端口，不能只凭 `9222` 判断账号。程序不替换 Cookie，不关闭用户浏览器；扫描结束只关闭自己的标签页。这个模式默认不发送 Telegram，发送需要显式添加 `--send`，且不要同时使用 `--no-send`。它不改变 Cloudflare Worker 或 GitHub Actions 的定时流程，本机 Chrome 必须保持运行。

### 扫描中断

本机和云端 KOL 扫描遇到验证页、登录失效或限流时立即停止；连续两个账号页面未正常渲染时也停止，不自动重启浏览器继续尝试。单个页面渲染失败且后续页面正常时仍将整次扫描标记为未完成，不当作空结果成功。

中断以非零退出码结束，已完成账号的推文和脱敏诊断单独保存为 `state/x-scan-incomplete-*.json`，标记 `complete=false`，列出中断阶段、账号、可观测的 HTTP 状态和未处理账号。文件不保存 Cookie、页面正文样本或已配置的凭据。中断结果不写入正式推文缓存、账号状态或报告，也不发送 Telegram；GitHub Actions 会通过现有诊断工件上传规则收集该文件。若磁盘写入失败，只记录脱敏错误类型，仍保持原始中断失败状态。

这些处理用于保留证据和避免把失败当成功，不绕过 Cloudflare 验证。定时任务使用公开时间线，不使用浏览器登录扫描。

### Cloudflare 浏览器只读探针

使用前需授权将项目的 `X_AUTH`、`X_CT0` 登录凭据发送给 Cloudflare 官方 Browser Rendering 服务。在本地 `.env` 配置 `CLOUDFLARE_BROWSER_API_TOKEN`；账号从已有 Wrangler 账号缓存读取，也可显式配置 `CLOUDFLARE_ACCOUNT_ID`。凭据不要提交到 Git。

```text
python x_kol_daily.py --cloudflare-probe --max-kols 1
```

探针最多检查两个明确选择的 KOL，只输出脱敏摘要，不写缓存或报告、不翻译、不发送 Telegram，也不改变定时流程。两次请求间等待 12 秒；验证码、登录跳转、限流、缺少准确时间或近时间窗内的正文截断时立即停止，退出码为 `2`，不自动重试。HTTP 200 不等于扫描成功。`coverage=snapshot_no_recent_visible` 只表示首屏推文按时间倒序且最新一条已早于截止时间；`snapshot_recent_visible` 表示首屏存在近期推文但仍不是完整分页扫描；其他覆盖状态不作“无近期推文”结论。

时间优先读取带时区的 `datetime`。已识别的新页面缺少该字段时，按 [X 官方 Snowflake 格式](https://docs.x.com/fundamentals/x-ids) 和 [官方算法](https://github.com/twitter-archive/snowflake/blob/snowflake-2010/src/main/scala/com/twitter/service/snowflake/IdWorker.scala) 解码推文 ID 内的毫秒创建时间，摘要标明 `x_snowflake` 来源及 UTC 时间。非法或未来时间不采用，不按相对日期或采集时刻估算；本机和现有定时扫描的时间口径不变。

跳转到 X 登录页时报告 `authentication_required`；跳转到账号注册或引导页时报告 `account_setup_required`。能读取公开主页不能证明登录态可用于搜索，账号引导页也不能当作空结果。

持续会话探针复用现有推文扫描器，支持滚动和搜索兜底；同样不保存或发送报告，限两位 KOL、扫描预算 90 秒。默认使用项目 Cookie。经明确授权后，可仅在内存中读取核验过的 `szwechat8` 当前登录态并发送给 Cloudflare：

```text
python x_kol_daily.py --cloudflare-cdp-probe --cookie-cdp-url "<VERIFIED_LOCAL_CDP_URL>" --max-kols 2 --scrolls 3
```

`--cookie-cdp-url` 表示明确同意将两个 X 登录 Cookie 发给 Cloudflare 官方服务。程序先核验 `szwechat8` 数据目录，其他配置直接停止；不替换 `.env` 或浏览器 Cookie，不关闭用户 Chrome，只关闭核验标签页和本次云端会话。KOL 页面访问、滚动和搜索在 Cloudflare 执行，本机 Chrome 只提供临时登录态。结果中的 `bounded_scan` 表示受条数、滚动次数和时间预算限制，不承诺全量覆盖；失败不重试，不影响定时任务。

## Cloudflare 定时触发

`cloudflare-worker/` 是触发 GitHub Actions 的 Worker：

- `wrangler.toml` 配置 Worker 名称和北京时间 `23:30` 对应的 UTC cron：`30 15 * * *`
- `src/index.js` 定时触发时传入 `public_kol_delivery=true`，手动 `POST` 仍只发送市场全景。
- Worker 会忽略超过 24 小时且没有 job 的孤立排队运行，并传入按北京时间日期生成的稳定 `send_once_key`，避免旧运行恢复后重复发送 Telegram
- Worker Secret 需要配置 `GITHUB_TOKEN` 和 `RUN_KEY`
- `GET` 仅用于健康检查；手动触发必须使用 `POST` 并通过 `X-Run-Key` 请求头传递 `RUN_KEY`
- 不要把 `RUN_KEY` 放入 URL 查询参数、日志或文档

部署：

```text
cd cloudflare-worker
npx -y wrangler@latest deploy
```

更新 Secret：

```text
npx -y wrangler@latest secret put GITHUB_TOKEN
npx -y wrangler@latest secret put RUN_KEY
```

`GITHUB_TOKEN` 使用 fine-grained token，只授权 `lidecpu/x_kol_watch`，权限选择 `Actions: Read and write`。

## KOL 列表

编辑 `kols.txt`，一行一个账号：

```text
名称 | @handle | 备注
```

示例：

```text
Watcher.Guru | @WatcherGuru | 加密新闻
Lookonchain | @lookonchain | 链上监测
```

## 注意

- X Cookie 可能过期，抓不到推文时更新 `X_AUTH` 和 `X_CT0`
- GitHub Actions 运行在 GitHub 服务器，X 可能限制机房 IP
- Telegram Bot Token 和 X Cookie 都是敏感信息，只放 GitHub Secrets
