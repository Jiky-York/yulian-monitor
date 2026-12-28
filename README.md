# 宇澜智联

宇澜智联是一套面向灾害事件的网络舆情监测、时空核验与分级响应系统。系统围绕公开网络内容采集、AI 过滤、事件归并、可信度评分、风险研判、预警处置和报告生成构建完整业务链路，为灾害信息核验和应急响应提供数据支撑。

## 系统组成

- 前端应用：基于 React、TypeScript、Vite 构建，提供仪表盘、事件中心、可信度分析、预警管理、报告管理和系统管理界面。
- 后端服务：基于 FastAPI、SQLAlchemy Async 构建，负责接口服务、认证授权、业务调度、数据库读写和分析结果管理。
- 数据采集：基于 DrissionPage 实现微博、抖音、小红书等平台的公开内容采集，核心代码位于 `backend/crawler/`。
- AI 分析：通过 OpenAI 兼容接口完成内容过滤、摘要生成、风险研判、可信度辅助分析和报告生成。
- 数据存储：业务数据统一写入 PostgreSQL，包含文章、事件、预警、报告、用户和系统配置等数据表。

## 核心能力

- 多平台灾害相关内容采集
- 公开文本内容清洗、过滤和结构化入库
- 文章到事件的自动归并与指标更新
- 事件可信度评分、风险等级评估和响应建议生成
- 预警规则、预警记录和处置状态管理
- 日报、周报、月报、事件报告和专题报告生成
- 面向管理端的用户、权限和系统配置维护

## 技术栈

| 层级 | 技术 |
| --- | --- |
| 前端 | React 18、TypeScript、Vite、Zustand、Recharts、Lucide React |
| 后端 | FastAPI、Pydantic、SQLAlchemy Async、Uvicorn |
| 数据库 | PostgreSQL、asyncpg、Alembic |
| 爬虫 | DrissionPage、pandas、openpyxl |
| AI 接入 | OpenAI 兼容 HTTP 接口 |
| 时间口径 | 北京时间 UTC+8 / Asia/Shanghai |

## 数据流程

```text
平台公开页面
  -> backend/crawler/                 多平台采集与解析
  -> backend/services/ai_filter_service.py
  -> backend/services/crawler_service.py
  -> articles                         文章入库
  -> backend/services/auto_event_service.py
  -> events / warnings / reports      事件、预警和报告数据
  -> frontend                         可视化展示和业务操作
```

Web 后端模式下，爬虫采集结果由服务层统一写入 PostgreSQL，系统以 PostgreSQL 作为业务数据源。

## 目录结构

```text
挑战杯/
├─ backend/
│  ├─ auth/                 认证授权与权限依赖
│  ├─ crawler/              多平台爬虫核心逻辑
│  ├─ models/               数据模型
│  ├─ routers/              API 路由
│  ├─ services/             业务服务
│  ├─ utils/                公共工具与 AI 客户端
│  ├─ .env.example          后端环境变量模板
│  ├─ config.py             配置读取
│  ├─ database.py           数据库连接与初始化
│  ├─ main.py               FastAPI 入口
│  └─ requirements.txt      后端依赖
├─ frontend/
│  ├─ src/api/              API 客户端
│  ├─ src/components/       通用组件
│  ├─ src/pages/            页面模块
│  ├─ src/store/            状态管理
│  └─ src/utils/            前端工具
├─ .gitignore
└─ README.md
```

## 环境变量

后端配置模板为 `backend/.env.example`，运行配置文件为 `backend/.env`。

初始化配置：

```powershell
cd backend
Copy-Item .env.example .env
```

随后根据实际环境修改 `backend/.env`：

| 变量 | 说明 |
| --- | --- |
| `DATABASE_URL` | PostgreSQL 异步连接地址 |
| `JWT_SECRET` | JWT 签名密钥 |
| `JWT_ALGORITHM` | JWT 签名算法，默认 `HS256` |
| `JWT_EXPIRE_MINUTES` | 登录令牌有效时间 |
| `AI_BASE_URL` | OpenAI 兼容接口地址 |
| `AI_API_KEY` | AI 接口密钥 |
| `AI_MODEL` | 主分析模型 |
| `AI_BACKUP_MODELS` | 备用模型 JSON 数组 |
| `LOG_LEVEL` | 后端日志级别 |
| `CORS_ORIGINS` | 前端允许访问的地址，多个地址用英文逗号分隔；默认含 `localhost` 与 `127.0.0.1` 的 5173/5174 端口，用 IP 访问前端时无需另改配置 |
| `ADMIN_USERNAME` | 初始管理员用户名 |
| `ADMIN_EMAIL` | 初始管理员邮箱 |
| `ADMIN_PASSWORD` | 初始管理员密码 |
| `CRAWLER_FAST_MODE` | 爬虫快速模式开关 |
| `CRAWLER_SLEEP_SCALE` | 爬虫等待时间缩放系数 |

### 采集与监控相关配置（本轮新增）

| 变量 | 说明 |
| --- | --- |
| `CRAWLER_ENGINE` | 采集引擎，`http` 为默认的纯网页请求采集（不需要浏览器），`browser` 为浏览器采集 |
| `CRAWLER_BROWSER_FALLBACK` | 网页请求取不到数据时是否回退到浏览器采集，默认关闭；开启需本机装有 Chrome/Chromium |
| `CRAWLER_HTTP_TIMEOUT` | 单次公开接口请求的超时秒数，默认 `12` |
| `CRAWLER_HTTP_SOURCES` | 自定义各平台公开接口地址的 JSON 对象；`hot`/`search` 可填单个地址或候选地址数组，另可填 `rss` 订阅地址，默认 `{}` |
| `CRAWLER_FIXTURE_PATH` | 本地离线演示样本文件路径；留空表示请求真实公开接口 |
| `OFFICIAL_SOURCES` | 气象、地震、公众号等补充数据源的 JSON 数组；默认配置三个 enabled+bulk 的真实官方源（中央气象台气象预警、USGS 近 30 天地震速报、NASA EONET 开放灾害事件） |
| `PUBLIC_OPINION_SOURCES` | 公开舆情/新闻数据源的 JSON 数组，默认 `[]`（使用内置默认三源：HN Algolia、GDELT、新浪新闻要闻 RSS；显式配置为全部 `enabled=false` 即关闭） |
| `OFFICIAL_SYNC_LIMIT` | 每轮官方源批量同步的条数上限（1..5000），默认 `2600` |
| `OPINION_SYNC_LIMIT` | 每轮舆情源批量同步的条数上限（1..5000），默认 `1300` |
| `AUTO_EVENT_LIMIT` | 自动事件归并参考的文章量级上限，默认 `1500` |
| `STREAM_POLL_INTERVAL` | 数据流常规定时更新间隔（秒），默认 `30` |
| `STREAM_REALTIME_INTERVAL` | 出现超阈值高热事件后的实时推送间隔（秒），默认 `3` |
| `STREAM_HOT_THRESHOLD` | 触发实时模式的事件热度阈值，默认 `3500` |
| `STREAM_HOT_WINDOW_MINUTES` | 高热事件的活跃窗口（分钟），窗口过后回到定时更新，默认 `15` |
| `MONITOR_ENABLED` | 是否开启热点流量监控，默认开启 |
| `MONITOR_INTERVAL_MINUTES` | 每隔多少分钟查看一次热榜，默认 `5` |
| `MONITOR_HOT_THRESHOLD` | 热榜流量指数的触发门槛，默认 `4500`（按真实热榜流量指数量级设定） |
| `MONITOR_MAX_TRIGGERS` | 一轮巡检最多自动发起几次定向采集，默认 `3` |
| `MONITOR_COOLDOWN_MINUTES` | 同一话题触发后的冷却分钟数，默认 `30`，避免短时间内反复采集 |
| `MONITOR_KEYWORDS` | 灾害关键词列表，用英文逗号分隔，例如「地震,暴雨,洪水」 |
| `MONITOR_TOPIC_SCOPE` | `all`＝所有话题热搜均可按阈值触发采集；`disaster`＝仅灾害词命中（旧行为），默认 `all` |
| `CRAWLER_MAX_WORKERS` | 同时运行的采集任务数，默认 `4`；并发任务池取代了原来的单任务互斥 |
| `CRAWLER_PAGES` | 每个平台搜索时最多翻几页，默认 `3` |
| `CRAWLER_HOT_LIMIT` | 单轮热榜最多解析多少条话题，默认 `200` |
| `CRAWLER_BATCH_KEYWORDS` | 常规巡检关键词，用英文逗号分隔（最多取前 8 个）；服务启动时按此列表发起一轮并发批量采集，留空表示只按热榜阈值触发。也可随时用 `POST /api/crawler/batch` 手动投递任意关键词 |

工作方式：系统按设定间隔读取各平台公开热榜，把点赞、转发等公开互动数据折算成一个流量指数，并用 `services/topic_service.py` 的确定性规则把每条热搜分成「灾害应急 / 科技数码 / 财经商业 / 社会民生 / 文娱体育 / 国际时事 / 综合话题」七类；当某个话题的流量指数超过设定门槛，系统就以这个话题为关键词自动发起一次定向采集，把相关内容带回入库并参与事件归并。`MONITOR_TOPIC_SCOPE=all` 时不局限于灾害词，`disaster` 则退回旧的「命中灾害词才触发」。单轮触发次数和同一话题的冷却时间都有上限，避免重复采集。整个过程默认只发网页请求、不打开浏览器，只有显式开启浏览器回退时才会启用浏览器。

### 境内权威预警与话题扩散推演

**中央气象台气象预警源**：`crawler/official_sources.py` 新增 `nmc_alarm` 类型，读取 `https://www.nmc.cn/rest/findAlarm?pageNo=1&pageSize=100` 的真实预警信号列表（一次最多 100 条、接口总条数由 `count` 给出），把真实 `alertid / issuetime / title / url` 转成中文通报正文与真实来源链接；正文自带省县地名与「预警」，发布时间由北京时间统一折算成 UTC 字符串入库，与 USGS/EONET 口径一致。它排在 `OFFICIAL_SOURCES` 首位，避免被官方源的整批条数上限截掉。不推测任何坐标，地名由 `GeoUtils` 字典解析。

**话题看板与扩散推演**：`GET /api/analysis/topic-board` 按上述分类规则汇总真实入库文章，给出每类的文章数、平台、公开互动量、首末时间与代表话题，并附带 `GET /api/monitor/topics` 的当轮热搜榜快照（真实平台、流量指数、巡检时间，与入库文章分开计口径）；`GET /api/analysis/topic-diffusion` 取选定分类的真实文章，按真实首末发布时间等分成最多 48 个时间切片，返回每步的文章数、互动量、累计平台与新增平台、真实关键词。前端 `/analysis` 页新增「话题扩散推演」卡片：话题分类切换、播放/暂停、时间轴与倍速、累计平台与本步新增平台、真实话题词，全部标注口径，不推测扩散路径或坐标。

## 启动方式

安装后端依赖：

```powershell
cd backend
python -m pip install -r requirements.txt
```

启动后端服务：

```powershell
cd backend
python -m uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

安装并启动前端：

```powershell
cd frontend
pnpm install
pnpm dev
```

前端默认地址为 `http://localhost:5173`，后端默认地址为 `http://localhost:8000`。

## 爬虫运行说明

爬虫模块访问真实平台公开页面。涉及登录或验证码时，需要在本地浏览器窗口中完成人机验证。

相关代码模块：

- `backend/crawler/`：平台访问、页面解析、内容抽取和采集控制逻辑
- `backend/services/crawler_service.py`：采集结果入库、任务状态和事件生成衔接
- `backend/services/ai_filter_service.py`：灾害相关性过滤
- `backend/models/`、`backend/database.py`：业务数据结构和数据库连接逻辑

## 主要接口

| 模块 | 接口 |
| --- | --- |
| 认证 | `POST /api/auth/login`、`POST /api/auth/register`、`POST /api/auth/refresh` |
| 管理 | `GET /api/admin/users`、`PATCH /api/admin/users/{id}`、`DELETE /api/admin/users/{id}`、`GET /api/admin/stats` |
| 文章 | `GET /api/articles/`、`GET /api/articles/{id}` |
| 分析 | `GET /api/analysis/sentiment`、`GET /api/analysis/trend`、`GET /api/analysis/hotspots`、`GET /api/analysis/platform-comparison`、`GET /api/analysis/geo`（`scope=global\|china`；`limit` 为最多返回落点数，默认 1000、上限 5000；全库扫描）、`GET /api/analysis/timeline`、`GET /api/analysis/diffusion`、`GET /api/analysis/topic-board`、`GET /api/analysis/topic-diffusion` |
| 爬虫 | `POST /api/crawler/trigger`、`POST /api/crawler/batch`、`POST /api/crawler/public-sync`、`GET /api/crawler/pool`、`GET /api/crawler/metrics`、`GET /api/crawler/status`、`GET /api/crawler/jobs`、`GET /api/crawler/jobs/statistics` |
| 监控 | `GET /api/monitor/status`、`GET /api/monitor/topics`、`POST /api/monitor/check`、`POST /api/monitor/start`、`POST /api/monitor/stop`、`PATCH /api/monitor/config`、`GET /api/monitor/stream`（SSE）、`GET /api/monitor/stream-status` |
| 事件 | `GET /api/events`、`GET /api/events/statistics`、`GET /api/events/{id}`、`GET /api/events/{id}/articles`、`GET /api/events/{id}/timeline`、`POST /api/events/recategorize` |
| 研判 | `POST /api/events/{id}/assess`、`POST /api/events/{id}/response-plan` |
| 预警 | `GET /api/warnings/statistics`、`GET /api/warnings/records`、`GET /api/warnings/rules` |
| 报告 | `POST /api/reports/generate`、`GET /api/reports/{id}/export` |

## 验证命令

后端语法检查：

```powershell
cd backend
python -m py_compile main.py
```

前端类型检查与构建：

```powershell
cd frontend
pnpm exec tsc -b
pnpm build
```

## 本轮新增功能

- **全局态势地图页**：侧边栏「系统首页」之后的「全局态势」入口对应 `/map` 页面，用简化的中国行政区划边界数据在浏览器里直接绘制矢量地图，不依赖地图服务。页面提供「中国 / 全球」单一视图口径切换（标题栏一组控件，地图内部不再重复），给出地理标注事件数、中国境内落点、境外落点、高风险落点数四项指标（最后一项只统计当前视图有坐标的落点，与首页全库「高风险事件」口径不同）和按热度排序的事件清单（最多显示 60 条）；点击清单条目一步直达事件详情，行内「在地图中定位」用于回到地图高亮；点击地图圆点则选中并在下方详情条给出跳转入口。数据来自 `GET /api/analysis/geo?scope=global|china&limit=1000`，全库扫描事件（不再只取最新 1000 个），坐标线索取关联文章正文的真实「经纬度 lon,lat」以及事件标题/摘要和关联文章正文里的真实中文地名；境内/境外用 `frontend/src/assets/china.geo.json` 的真实省级边界做点面判定，不再用宽松外接矩形把日本、印度等邻国误标成境内。`limit` 是最多返回落点数（默认 1000、上限 5000），境内落点优先入图；汇总另给 `points_available`（全库真实落点数）与 `events_scanned/events_total`，页面明示「全库扫描 / 有真实落点」以及按热度展示前 N 个的口径，每 30 秒自动刷新，无落点时给出可操作空态，请求失败时降级为空态并给出提示，不会白屏。
- **系统首页地图卡片**：首页新增「全局态势地图」卡片，与地图页复用同一套绘制逻辑和数据接口，点击圆点跳转事件详情，点击「查看大图 →」进入 `/map`。
- **系统首页热点监控卡片**：新增「热点监控」状态卡片，读取 `GET /api/monitor/status` 展示启用状态、巡检间隔、触发阈值、最近巡检时间以及命中与触发次数。接口不可用时只显示「监控状态暂不可用」，不影响首页其他内容。

地图绘制方式：内置的 `frontend/src/assets/china.geo.json` 保存了坐标精度精简到四位小数的省级边界，组件把经纬度用简易墨卡托投影换算为 SVG 坐标后绘制省份轮廓；事件散点按风险等级着色、按热度调整半径，并配有省份命中高亮、经纬网、南海诸岛缩略图和图例。中国视图与全球视图各有一套投影边界：全球视图覆盖经度 −180°~180°、纬度 −60°~80°，画 30° 间隔的淡经纬网与刻度，省界按同一投影缩小；越界或缺失坐标的落点直接跳过，不猜测位置。全球视图还会绘制 `frontend/src/assets/world.geo.json`（Natural Earth 1:110m 陆地轮廓经两位小数精简，真实公开数据，约 76 KB）作为洲际参照，中国省界在其上以略深颜色突出，避免境外落点漂在空白画布上。Esri 卫星/地形瓦片只在中国视图启用，全球视图强制轮廓底图并禁用图层按钮；图例固定在左上角，与右上角控件分列，避免遮挡底部的经度刻度。

## 采集量级与吞吐优化

**为什么数据量会小**：采集链条上有五道「阀门」，任何一道收窄都会让最终入库条数变小。

1. 数据源可用性：平台热榜/搜索接口可能因反爬返回 403、空内容或网页 HTML，此时拿不到话题，阈值监控就不会触发。
2. 触发侧：巡检间隔、单轮触发上限、同一话题冷却时间，以及任务池是否已满，都会限制发起采集的次数。
3. 请求侧：每个平台过去只请求一次，没有翻页，也没有第二个候选地址；解析时还有嵌套层数与条数截断。
4. 入库侧：同一平台、正文、关键词、发布时间都相同的文章会去重，重复采集不会增加数据量；过滤规则还会把噪声标记出来。
5. 平台侧：部分搜索接口要求登录态或请求签名，纯 HTTP 匿名访问天然拿不到完整结果。

**本轮补齐的能力**：并发任务池（`CRAWLER_MAX_WORKERS`，多个关键词同时采集、各自记录任务历史）、批量关键词接口 `POST /api/crawler/batch`、搜索翻页与游标、HTML 页面内嵌 JSON/卡片文本兜底解析、公开 RSS/Atom 源、每平台多候选端点自动切换、榜单与搜索截断上限可配；阈值巡检可一次投递多个命中话题，不再因为「已有一个任务在跑」而中止。

**可观测，不造假**：`GET /api/crawler/metrics` 返回近 60 分钟的真实指标——请求数、成功率、平均耗时、解析条数、入库条数、去重丢弃数、各数据源最近错误、近期任务与任务池状态，以及近 10 分钟按分钟聚合的吞吐。首页「数据源健康度」只展示这些真实数字；没有采集到数据时显示「暂无采集指标」，不注入演示数据充量级。若平台接口恢复可用，或在 `CRAWLER_HTTP_SOURCES` 中配置了候选端点与 `rss` 订阅地址，量级会随之上升，可从该指标页直接看出瓶颈在哪一道阀门。

### 真实公开数据源批量同步

**境内权威源补充**：除下列全球/舆情源外，新增中央气象台气象预警（真实中文地名与发布时间），使每轮同步可入库约 100 条境内预警并自动生成「气象灾害」事件，补齐境内落点与省级区域覆盖。全部是接口真实响应，不注入演示数据。

**新增的真实公开数据源**：USGS 近 30 天全球地震速报（`all_month.geojson`，万级真实速报）、NASA EONET 开放自然灾害事件（`limit=1000`）、Hacker News Algolia 讨论（`hitsPerPage=1000`）、GDELT DOC 2.0 全球新闻 ArtList、新浪新闻要闻 RSS。前两个是 `enabled`+`bulk` 的官方结构化源，由 `OFFICIAL_SOURCES` 配置，只有在显式 `bulk=True` 的批量同步中才请求，不会被 5 分钟一次的热榜探测或关键词搜索反复下载；后三源由 `PUBLIC_OPINION_SOURCES` 配置，留 `[]` 即使用内置默认配置。官方数据以中文包裹真实速报/灾情正文，舆情数据以「舆情热点」包裹真实标题，都带真实 `publish_time`、`source_url` 与来源名称，统一为文章结构后走同一套相关性标注、去重入库与指标埋点。

**手动同步**：管理员可调用 `POST /api/crawler/public-sync`，请求体 `{"official_limit": 2600, "opinion_limit": 1300}`，两个字段均可省略（省略时用配置默认值），取值 1..5000。该操作是阻塞耗时任务，服务端放在线程池执行，返回 `{"success": true, "data": {...}}`；重复同步会立即返回 `{"skipped": true, "reason": "同步进行中"}`，单源限流/失败只记入 `errors`，不会让接口 500。`data` 给出 `collected`、`saved`、`duplicates`、`passed`、`filtered`、`topics`、`errors` 与 `duration_seconds`。

**启动自动同步**：服务 lifespan 启动时投递一次 daemon 后台线程执行同一同步流程，仅当 `OFFICIAL_SOURCES` 含 enabled bulk 源或 `PUBLIC_OPINION_SOURCES` 未显式关闭时才跑；失败只记 warning，不阻断 API，也不会在每次 `import main` 时触发。同步完成后自动触发后台事件生成与预警求值，形成「采集 → 事件 → 预警」闭环。

**新增配置项**：`PUBLIC_OPINION_SOURCES`、`OFFICIAL_SYNC_LIMIT`（默认 2600）、`OPINION_SYNC_LIMIT`（默认 1300）、`AUTO_EVENT_LIMIT`（默认 1500），以及 `OFFICIAL_SOURCES` 中两个真实 bulk 源的默认启用配置。

**事件范围与数据真实性**：事件不再局限于灾害类，也覆盖舆情类事件（HN 讨论、GDELT 新闻、新浪要闻等真实公开内容），用本地相关性规则标注后入库并参与事件归并，从而把文章数与事件数提升到千级量级。全部条数都来自真实公开接口的真实响应，系统不注入任何演示/合成数据充量级；接口限流、空响应或解析失败都如实记入 `errors`，可在 `GET /api/crawler/metrics` 中查看真实产出与瓶颈。

**规则概括、重分类与配图**：多语言长标题由 `services/event_summary_service.py` 的确定性规则概括成 ≤30 字中文短标题、≤60 字中文摘要；标题不用省略号截断，同类同名的事件补真实时间后缀（`MM-DD HH时`）区分，避免清单里出现大量不可辨识的重复项；并重分类到「地震灾害 / 气象灾害 / 山火 / 火山 / 地质灾害 / 舆情热点 / 其他」7 类；事件带 `image_url`，映射到 Wikimedia Commons 上实测可访问的真实类别示意图（地震、山火、火山、洪水、报刊），便于快速判断事件类型，示意图不等于现场照片。新建事件在生成时即套用该规则，存量事件可用 `POST /api/events/recategorize` 幂等重跑。

**自适应数据流监控**：`GET /api/monitor/stream` 为 SSE 实时通道（需 Bearer 鉴权），默认每 30 秒推送一次真实快照（文章/事件总数、新增量、类别分布、高热事件、真实采集指标）；当最近 15 分钟内出现热度 ≥ `STREAM_HOT_THRESHOLD` 的事件时，推送间隔自动切到 3 秒的实时模式，活跃窗口过后回到定时更新；前端流式不可用时降级到 `GET /api/monitor/stream-status` 轮询，并在实时模式下同步提高页面刷新频率。

## 界面布局

采用「左侧主导航 + 精简顶部栏」的全局框架：顶部只放品牌、运行状态与用户信息，全部 12 个页面入口集中在左侧栏——上方 5 个一级入口（首页/态势/事件/报告/分析），下方按「研判工具 / 数据与处置 / 系统管理」三组折叠合并，默认只展开当前页面所属分组，避免平铺十几个链接；侧栏可一键收起为 64px 图标轨，窄屏强制图标轨、点击展开为覆盖式侧栏，保证任何宽度下都能到达所有页面。迭代后的排版：首页为「KPI 条 → 数据流实时监控条 → 主驾驶舱（左侧大幅态势地图 / 右侧带真实类别示意图的实时事件流与监控状态）→ 概览与 2×2 图表栅格 → 底部真实采集指标表」；态势页为「KPI 条 → 数据流实时监控条 → 地图 + 事件清单栅格 → 态势动态推演」。数据流条用 SSE 展示定时/实时模式、推送间隔、阈值、新增文章/事件、可点击的高热事件与类别分布，流式不可用自动降级轮询；实时模式下页面刷新间隔同步提速。地图内置「行政轮廓 / 卫星影像 / 地形晕渲」切换（Esri 公开瓦片，按现有墨卡托投影对齐，瓦片失败自动回退轮廓）。事件标题经规则概括成 ≤30 字中文（不使用省略号，重名时补真实时间后缀）并归入 7 类，配 Wikimedia Commons 的真实类别示意图。「态势动态推演」推演的是**某个事件的扩散过程**，而非降雨：用 `GET /api/analysis/diffusion` 取该事件同类真实信号的时间切片、真实经纬度落点与球面距离，从起点逐步向外画出扩散轨迹与扩散环，支持事件选择、播放/暂停、时间轴与倍速；只绘制接口返回的真实坐标，无落点时显示「暂无扩散数据」空态。分析页新增「话题扩散推演」卡片，把各平台热搜按话题分类后按真实时间切片回放跨平台扩散。操作链路也做了精简：首页标题区提供「一键更新数据」，一次点击依次完成热榜巡检与公开源同步并回填真实入库条数，不再需要手工调用两个接口；态势页事件清单改为单击直达事件详情，把原来的「选中 → 再点详情」两步合成一步。全部使用 CSS Grid/Flex 与现有黑白灰加蓝色强调的视觉体系，在 1200/900/640px 断点下自适应，不新增页面与依赖。

## 术语小词典

- **多源异构数据**：从微博、抖音、小红书等不同平台采来的内容，格式和字段各不相同。系统先把它们清洗成统一结构，才能放在一起统计和比较。
- **跨模态**：同时理解文字、图片、视频等不同形式的信息。本项目目前主要以公开文本内容为分析对象，为后续接入图片等形态预留了扩展思路。
- **四维 / 六维可信度**：给一条信息的可信程度打分时，从若干角度分别评估再汇总，例如来源可靠性、内容一致性、传播情况和时间合理性等。维度越多，评分越不容易被单一因素带偏。
- **时空核验**：对照事件发生的地点和时间，检查多篇报道说的是不是同一件事、位置与时间是否对得上。它是判断信息真伪、避免重复计数的关键步骤。
- **地理叙事**：把零散的报道按地点串成一条有上下文的事件线，说明「哪里发生了什么、后来扩散到哪」。地图页就是把这种叙事落到具体的空间分布上。
- **L1-L3 分级响应**：系统内部按事件紧急程度划分的三档处置力度，从常规关注到重点跟进逐级加强。分级的作用是让处置资源优先投向更紧急的事件。
- **I-IV 级应急响应**：通行的突发事件应急响应级别，用罗马数字表示，一级最高、四级最低。系统给出响应建议时会参考这套级别，便于与实际应急流程对接。
- **指挥沙盘**：把事件、风险、趋势和地理分布集中呈现在一张可交互的界面上，供决策者快速掌握全局。本项目以二维地图加指标、清单的方式呈现，也可理解为「二维指挥沙盘」。
- **阈值触发**：事先设定一个数值门槛，指标超过门槛就自动执行预定动作。例如热度或风险分达到阈值时自动生成预警、启动巡检，避免全靠人工盯屏。
- **AI 幻觉 / 降级**：模型有时会生成看似合理却与事实不符的内容，这被称为「幻觉」；当模型接口不可用或结果不可靠时，系统退回到规则计算或缓存结果，就叫做「降级」。降级保证主要功能在外部服务异常时仍能运行。
- **CORS（跨域资源共享）**：浏览器的一种安全规则，默认不允许网页随意读取另一个域名的接口数据。后端通过配置允许的前端地址来放行正常访问，配置变量为 `CORS_ORIGINS`。
- **JWT（登录令牌）**：登录后由服务端签发的一串带签名的字符串，前端之后每次请求都带上它来表明身份。它有有效期，过期后需要重新登录或刷新。
- **geo / 经纬度投影**：`geo` 这里指带地理坐标的数据接口，返回事件所在的经度和纬度；由于地球表面是球面，需要按一定规则把经纬度换算成平面上的横纵坐标，这个换算就是投影。地图组件用简易墨卡托投影把坐标画到 SVG 画布上。
- **热榜流量指数**：把点赞、评论、转发、上榜位置等公开互动数据折算成一个综合数值，用来衡量话题的受关注程度。数值越高，说明传播热度越大，地图上对应的圆点也越大。
- **并发任务池**：同时开几条「采集流水线」干活，并限制最多几条，避免一个慢任务堵住后面所有任务。池满时新任务会等待或被拒绝，而不是无限堆积。
- **游标 / 翻页**：平台一次只返回一页数据，翻页就是按页码或「下一页标记（游标）」继续请求后续页面，直到拿够条数或没有新内容。
- **去重丢弃**：同一条内容被多次采到时只保留一份，其余记入「去重丢弃数」。它解释了为什么「采了很多次」不等于「入库多了很多条」。
- **数据源健康度**：按数据源统计请求次数、成功率、平均耗时和最近一次失败原因，用来快速判断量级小是「没触发」「被拦截」还是「解析失败」。
- **响应式断点**：页面宽度缩到某个值（如 900px）时自动切换布局规则，让导航和内容在窄屏上仍然可读可用。
