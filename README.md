# 青枫门诊智能挂号与就诊服务 Agent 系统

V6.0 · 青枫门诊教学系统。Windows 使用 JDK 21，保留原启动入口。

**交付入口**　[升级、配置和停用](第六周/发布说明.md) · [业务与岗位](第六周/本期业务设计与岗位操作说明.md) · [验收与核对](第六周/增量验收与业务核对记录.md) · [下一阶段](第六周/第7—8周开发衔接清单.md)

从原挂号到行政交接的完整复验见 [Day 30 脚本](scripts/day30_check.py)。第五、六周的操作细节分别见 [OCMS_W5](OCMS_W5.md) 和 [OCMS_W6](OCMS_W6.md)。下文原阶段问答、部署与证据说明继续保留，V6.0 复验以 Windows 发布说明为准。

## Windows 启动

在本机双击 `start_all.bat`，或从 PowerShell 执行 `.\start_all.bat`。就绪后打开 <http://127.0.0.1:35173/>，手动输入账号和密码。登录页提供门诊患者自助注册，其他岗位账号由管理员分配。本机已准备工作区内的 Python 3.13 和 Redis。其他电脑需安装 JDK 21、Python 3.13 与 MySQL 8，并启动 Redis。只从源码构建时还需 Maven、Node.js 与 npm。

- `patient`、`patient2`：患者，查询号源、查看本人预约、确认办理。
- `desk`：前台，查看管理页，维护医生排班与药品批次。
- `doctor`：医生，按登录身份查看本人排班和对应预约。
- `admin`：管理员，审计及管理演示数据。
- 演示初始密码为若依公开默认值 `admin123`。使用隔离演示库。患者登录后可输入「帮我预约明天全科林医生上午」，然后输入「换到下午」。

Windows 启动会为本地 33306 端口准备隔离 MySQL 数据目录，可复用已经启动的指定实例。请勿把脚本指向既有业务库。若 Redis 尚未运行，将 Windows 可执行路径设为 `QF_REDIS_SERVER`，也可将可执行文件放入 `.runtime/redis/`。Windows Redis 兼容版来自 [Redis for Windows 发行页](https://github.com/redis-windows/redis-windows/releases/tag/7.4.11)。`QF_PYTHON`、`QF_MYSQL` 可指向已有解释器及客户端；无预构建前端时脚本用 npm 安装依赖。

## Linux 或 macOS 启动

事先启动 MySQL 8 和 Redis，按 `config.env.example` 设置端口、账号和口令，再运行 `bash start_all.sh`。预构建部署包只需 JDK 21、Python 3.13、MySQL 8 和 Redis。首次安装 Agent 依赖需能访问包源。停止演示可在脚本终端按 Ctrl+C。Windows 若要停止由启动脚本建立的进程，可逐一核对 `.runtime/*.pid` 与对应监听端口后结束。MySQL 与 SQLite 状态保存在私有运行目录。

## 从源码启动

1. 用 MySQL 客户端创建 UTF-8 演示库并依次导入 `source/backend/sql/ry_20261117.sql`、`quartz.sql`、`qf_clinic.sql`、`qf_patient_registration.sql`。只在空库导入上游结构。之后按顺序执行 qf_week3.sql、qf_week4.sql、qf_week5.sql、qf_week5_map.sql、qf_week6.sql。原有库按发布说明增量升级。管理员可在参数设置中通过 `sys.account.registerUser` 管理自助注册开关。
2. 设置 `QF_BRIDGE_SECRET`、`QF_TOKEN_SECRET`（各至少 32 字符）。Java、Python 启动环境中的桥接密钥须一致。
3. Java：`mvn -f source/backend/pom.xml "-Dmaven.repo.local=$PWD/.runtime/maven" -pl ruoyi-admin -am package`，执行 `java -jar source/backend/ruoyi-admin/target/ruoyi-admin.jar --spring.profiles.active=druid,clinic`。
4. Python：`python -m pip install -r source/agent/requirements.txt`，执行 `python -m uvicorn --app-dir source/agent main:app --host 127.0.0.1 --port 38081`。
5. Vue：`npm --prefix source/frontend ci --registry https://registry.npmjs.org`，再执行 `npm --prefix source/frontend run dev`。构建产物可用 `npm --prefix source/frontend run build:prod` 重建。

| 服务 | 默认端口 | 作用 |
| --- | --- | --- |
| Vue | 35173 | 演示入口，代理 Java |
| 若依 Java | 38080 | 登录、业务权限、SSE 网关、MySQL 事务 |
| FastAPI | 38081 | LangGraph、检索、SQLite 对话与审计 |
| MySQL | 33306 | 实训业务与若依系统数据 |
| Redis | 36379 | 若依登录和缓存 |

## 本地复验

Python 3.13 运行 `scripts/regression.py`、`scripts/concurrency.py`、`scripts/retrieval_experiment.py`。脚本从真实 Java / Python / MySQL 链路运行，使用专用模拟账户与时段。回归与并发需要连接启动脚本指定的 MySQL；并发需从启动器生成的 `.runtime/secrets.env` 或当前环境获得桥接密钥。并发独立执行时，默认连续运行两轮。浏览器检查另需安装 Playwright 和 Chrome。

重建索引命令为 `python source/agent/retrieval.py deliverables/evidence/knowledge-index.json`。原文在 `source/agent/knowledge/`，包括八类主题和版本、日期、权限、科室标注。应用启动时从原文建索引，默认在离线模式下用可复验的片段摘录作答。

## 启用 DeepSeek

Windows 双击 `configure_deepseek.bat`，在本机弹出的命令窗口粘贴 DeepSeek API Key 并回车。Key 使用当前 Windows 账户加密，存放在 `.runtime/deepseek.key`。配置脚本只保存密钥，启动仍由 `start_all.bat` 完成。如果系统已经运行，在本目录 PowerShell 执行 `.\start_all.bat -RestartAgent` 让 Agent 加载新配置。Linux 和 macOS 可以通过私有环境注入 `DEEPSEEK_API_KEY` 后再启动。

本地门诊问答使用 `deepseek-flash` 非思考模式辅助安排公开资料句子的顺序，调用只使用固定主题标签和句子编号。检索、引用、临期库存、号源、预约与确认办理使用本地服务。问人流时可以查询指定日期的排班和余号，实际候诊时间及现场客流需以门诊为准。

在输入框下方勾选 **DeepSeek 通用问答** 后，没有本地资料的普通问题和显式写作请求可以由 `deepseek-flash` 生成回答。该模式开启思考，采用低推理强度，每轮最多调用一次且限制输出。请求仅包含本轮经检查的普通提问，已有聊天历史、预约数据和原文资料留在本机。个人资料和临床信息使用本地权限与护栏处理。实际生成的回答带 DeepSeek 来源标记。关闭开关即可恢复本地问答。

报到地点、就诊材料和时间等问题会按科室与话题在本机检索。对已有明确原文的报到地点直接摘录。用 `python -m unittest discover -s scripts -p 'test_*.py' -v` 可离线复验口语、追问、预约预览、客流问法、通用问答和试用开关的数据边界。若需临时禁用 Windows 本机配置，从私有运行目录移走 `deepseek.key` 后重启 Agent。

使用 `python scripts/check_menus.py` 可以复验三个门诊菜单、管理员操作日志与登录日志，以及网络错误后的重试。需要本地预构建前端、Chrome 和 Playwright。脚本新增并移除一条模拟批次以核对操作日志。

## 范围和交接

`deliverables/docs/` 保存立项需求、人工确认、行业护栏、检索、并发、45 段回归与白皮书。接口约定见 `deliverables/接口契约.md`。原始测试证据与真实界面截图位于 `deliverables/evidence/`。部署包包含源码、编译后的后端与前端，运行状态、令牌密钥、会话数据库和依赖缓存仅留在 `.runtime/`。保留上游 MIT 许可。后端上游为 [RuoYi-Vue Spring Boot 3 分支](https://github.com/yangzongzhuan/RuoYi-Vue/tree/springboot3)（`68a8b05`），前端为 [RuoYi-Vue3 v3.9.2](https://github.com/yangzongzhuan/RuoYi-Vue3/tree/v3.9.2)（`9baaff7`）。

部署包内的静态代理为回环演示入口。企业接手需更换演示账号配置、启用验证码并完成真实排班口径、数据保护与权限审计。库内自助预约从取消成功后可再约同日同科。通过浏览器断开后，已明确确认的事务可能已经执行；前端使用原请求编号重试或到本人预约核对。预约流程不涉及支付或真实医疗建议。

### V6.1 修复分支的教学数据

空库初始化会为 105 号排班创建三笔模拟预约，保留满号演示。对应的三个模拟患者账号已停用。已有库启动时不会重放初始化脚本。旧版教学库若仍有三号差额，先备份并在隔离副本上按[可选核查脚本](source/backend/sql/optional/repair_v6_demo_105.sql)核实。只有确认没有实际占用及人工预留，才可手动恢复余量。恢复后该旧排班不再满号。

科室复盘中，“待联系（未结案）”包含待首次联系、待确认和待人工处理。下钻和导出中的 `waiting` 表示该条是否未结案，`first_contact_pending` 标记其中待首次联系的记录。
