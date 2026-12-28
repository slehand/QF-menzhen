# 青枫门诊第六周 · 到场、行政交接与履约核对

从 baseline-v5 的 c19d217 增量开发。Day 26 实现到场办理（OCMS-R09），Day 27 接入 [材料与行政交接](#day-27-材料与行政交接ocms-r10)。

## 操作与凭证

1. 从原预约详情进入「跨院区服务协同」。按 [第五周操作](OCMS_W5.md) 登记并接收转介、登记人工检查、整组保留、患者确认。患者在检查申请中单独开启「授权接收岗」。仅转介授权不足以查看检查及报到记录。
2. 东院接收员 receiver_east 从已接收转介详情、已确认检查详情或「到场办理」标签进入。按原挂号、RF、EB、申请号或 AR 查找。可按检查日期、院区、责任人和状态筛选。CSV 仅受原预约范围和当前权限限制，不包含原因及姓名。
3. 以 TEST101 次日 09:00–10:30、14:00 检查为例。点「分配窗口」，选择 13:00，容量 1，新增半小时窗口，或选已有空位。先预览再确认，生成 AR 号。新增窗口只维护容量，分配时才占用。请携带原挂号及检查凭证到目标院区报到。
4. 患者可申请改期，理由交接收岗处理，原窗口仍有效。接收岗改选 13:30，预览同一原单下获授权的已确认检查。确认后旧 AR 保留为 RESCHEDULED，新 AR 可追溯前单。若需改变检查本身，请转人工核对。系统不会移动检查资源或取消挂号。
5. 接收岗在报到窗口开始至结束后宽限期届满前核验到场。届满后可填写原因登记未到场，由接收岗跟进。两种结果互斥。原转介拒收仍在转介队列独立记录。涉及临床判断转有资质人员。

每张已确认 EB 分别核验，分配量 1，核销量 0 或 1。同一 RF 有多项检查时按当前可见的有效明细显示部分履约进度，未完成项保留各自责任。已到场仅代表报到事实。原预约变化后停止推进，交前台核对，保留历史。

## 接口与参数

路径均以 /clinic 为前缀。GET /arrivals、/arrivals/{id}、/arrivals/export、/arrival-context/{appointmentId} 复用检查授权范围。列表含尚待分配的已确认检查。按原预约过滤用 appointment_id。接收岗 GET /arrival-windows?booking_id=...，POST /arrival-windows 提交 booking_id、begins（本地日期时间）、capacity、request_id。日期取检查当日，整点或半点开始，时长 30 分钟，容量默认 1。

POST /arrivals/preview 传 booking_id 和 window_id，提交到 POST /arrivals。已有单据 POST /arrivals/{id}/preview 传 action，提交到 POST /arrivals/{id}/{action}。request-change、reschedule、no-show 须含 reason，reschedule 还需新 window_id，check-in 由接收岗核验。沿用预览原参数，加 preview_id、expected_version、request_id。预览 180 秒有效。重试保持原键和内容，改参 REQUEST_CONFLICT，旧版本 VERSION_CONFLICT，来源变化 SOURCE_CHANGED。中断后 GET /arrivals/results/{requestId} 查询本人报到回执。

Java 环境变量 QF_ARRIVAL_TRAVEL_MINUTES 默认 30，QF_ARRIVAL_GRACE_MINUTES 默认 15，单位分钟，范围 0–1440。以原门诊结束至报到开始计算间隔，报到开始不能晚于检查开始。规则随分配保存，历史宽限期不随重启变化。数据库时间决定核验边界。

## 升级与隔离复测

保留英文目录联接和原启动方式。在旧库副本按 V5 迁移后执行 source/backend/sql/qf_week6.sql，Day 26 新建三张表，Day 27 再增四张表。已有库禁止重放初始化。停用时关闭新增入口并保留表和在途凭证，先核对已分配窗口。不要回灌旧库覆盖新单。

在仓库根目录使用 JDK 21、MySQL 8 和已有本地运行环境。第二种测试模式包含第一种，另需本机 Edge 或通过 QF_CHROME 指向 Chromium 浏览器。

~~~powershell
mvn.cmd -f source/backend/pom.xml "-Dmaven.repo.local=$PWD\.runtime\maven" -pl ruoyi-admin -am package
npm.cmd --prefix source/frontend run build:prod
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check_day21.ps1 -ArrivalTest
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check_day21.ps1 -ArrivalPageTest
~~~

沿用隔离端口 33421、36421、38421、35422，每次创建 qf_day21_ 前缀的独立库。验收脚本在隔离库内移动两条已分配窗口的起止时间以覆盖正在报到和宽限期已过，不修改系统时钟。测试结束停止隔离进程。

## Day 26 实测记录

2026-12-28，隔离库 qf_day21_508ffcbe10，运行 -ArrivalPageTest。Maven 全模块打包通过，原有 JUnit 5 项全部通过，Vue 生产构建通过。脚本先执行第五周转介、权限、迁移和目录回归，再执行以下 R09 检查。原日常库未升级。

| 操作 | 实际结果 |
|---|---|
| 共享检查后分别尝试办理 HELD、RELEASED、EXPIRED | 均拒绝。过期样本只在隔离库提前截止保留期，由原定时任务释放 |
| TEST101 下两项确认检查，预览 10:30 和 13:00 | 前者 TIME_CONFLICT，后者间隔 150 分钟，显示两项关联预约。模拟原单取消后提交返回 SOURCE_CHANGED，分配量仍为 0 |
| 恢复隔离样本，分配 13:00，第二项再选择同一窗口 | 首单 AR3a3fcb187df34374bf6cbc94d23855f9，第二项 WINDOW_FULL |
| 患者申请改期，接收岗改到 13:30 | 原单 RESCHEDULED，新单 AR8268a205dd3b4690a432d751370a9d5a。四窗口按创建顺序分配量为 0、0、1、0 |
| 撤销检查共享 | 接收岗重放改期请求、查询结果和详情均返回 403，列表、导出及上下文不再包含该单。另一患者和本院接收岗也不能读取 |
| 提前核验、提前判未到场及未填原因 | 均被拒绝。调整隔离时间样本后，第一项 ARRIVED，追踪号 227a705199d54f5cb62d47d16257a650，第二项 ARa4ab937dea41418e8f35509fa5979b05 为 NO_SHOW |
| 重放与重复迁移 | 同请求返回相同凭证，同键改参及错误版本被拒。到场事件 1 条，有效分配 2、核销 1，原挂号、余号总量、各资源数量与组合主单均与操作前一致 |
| Edge 双账号页面 | 另建 AR-03，东院接收岗新增 11:00 窗口并分配，患者提交改期申请。刷新后接收岗可见改期待办，凭证 ARc456d976be714de6bec1dd68a378fa88 |

上述为单日验证。窗口 100 并发及累计验收由 Day 29 单独执行。

## Day 27 材料与行政交接（OCMS-R10）

沿用原启动脚本。在 Day 26 库副本上再次执行 qf_week6.sql 即可创建 qf_service_handover、qf_material_item、qf_handover_source 和 qf_material_authorization。原报到记录仅用作候选，不自动建立承诺。停用时保留主单、明细、授权和事件，先由经办岗复核未结项。

### 岗位走查

1. desk 在「跨院区服务协同 → 到场办理」选择已到场记录，点「材料交接」。也可在「材料与行政交接」选择同一患者、同一目标院区的多条已到场记录。预览并建立 HO 单。每项检查分别生成身份核验、人工检查申请、转介受理凭证三份必交材料，每份数量为 1。未到场、已改期的旧单及仍在其他有效交接中的来源不可用。
2. patient 打开清单，指定目标院区接收人，核对授权对象、行政用途及有效期。患者还须保持每个来源的转介和检查共享有效。接收岗按院区、账号、单据和有效期共同校验。前台只见清单与行政进度，不返回材料摘要。授权过期或撤销后禁止接收岗继续读取，包括重复写请求返回的历史凭证。已核销事实保留。
3. receiver_east 点「通知补交」。这是一条站内待办，患者打开清单可见通知、缺项及截止时间。通知时间和操作事件在同一事务写入，不发送短信或邮件。到期后停止补交，接收岗人工复核后可重新通知。期限按通知时起算，默认 48 小时。授权默认 72 小时。Java 环境变量 QF_MATERIAL_DUE_HOURS 和 QF_MATERIAL_AUTH_HOURS 可分别设置 1–8760 小时。
4. patient 勾选部分材料，预览后补交固定模拟摘要。系统不接收身份号码、影像或报告文件。接收岗只勾选已补交项接收，再从已接收项中选择核销。缺项仍由患者补交，已补交和已接收项由指定接收人处理。可按交接号、院区、经办人、日期、状态及本人待办查询。
5. 核销数按来源明细 settled 求和。剩余量等于必交份数减去核销数。单项只允许 MISSING → SUPPLIED → ACCEPTED → COMPLETED。部分接收、部分结案分别保留 PARTIAL_ACCEPTED、PARTIAL_COMPLETED，所有必交明细核销后才生成 COMPLETED 行政完成凭证。详情可查原挂号、RF、EB、AR、经办人员和事件追踪号。交接完成不表示诊疗完成。
6. 未接收任何材料前，接收岗可填写行政原因拒绝。保留拒绝凭证及历史映射，原来源可重新建单，新单须重新授权。已有接收或核销记录后禁止整单拒绝。撤权不删除记录，也不重置期限。接收岗打开详情时每 3 秒复核可见范围，服务端在每次请求时校验。

### 接口与复测

以下省略 /clinic。GET /handovers/candidates 为前台候选。GET /handovers、/handovers/{id}、/handovers/export、/handover-context/{appointmentId} 共用整单授权检查。导出仅含 HO 号、院区编号、状态、总量、已核销量和剩余量。上下文不返回材料正文。Day 27 仅提供受限的 Java 查询入口。

POST /handovers/preview 传 arrival_ids，确认时 POST /handovers。已有单据先 POST /handovers/{id}/preview，再 POST /handovers/{id}/{action}。authorize 传 receiver_id，revoke 撤权，notify 生成待办，supplement、accept、confirm 传 item_ids，reject 传 reason。预览带规则版本 W6.1 和来源。提交保留原参数和 action，增加 preview_id、expected_version、request_id。登录人决定实际操作身份。一次选择的明细在同一事务执行，混入非法项整次拒绝，修正后重新预览。中断后 GET /handovers/results/{requestId} 查询本人结果。

完成上文 Maven 和 Vue 构建后选用以下任一命令。第二条包含三岗位 Edge 页面走查。测试复用 Day 26 隔离库流程，时间边界通过隔离库内调整时限验证。

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check_day21.ps1 -HandoverTest
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check_day21.ps1 -HandoverPageTest
~~~

### Day 27 实测记录

2026-12-28，最终隔离库 qf_day21_e3cf2449b9，运行 -HandoverPageTest。Maven 打包及已有 5 项 JUnit、Vue 生产构建、Day 21 和 Day 26 的脚本回归通过。未升级日常库。

| 场景 | 结果与凭证 |
|---|---|
| 入口及拒绝 | 未到场、重复选择、患者代建单均被拒绝。首单未接收前填写行政原因后拒绝，追踪号 0053bc875a8e44e8bbf328c94260fc6b，来源重新可选 |
| 汇总建单 | AR73c9193b4f69475fa233a9ab04b6f22b 与 ARcab2f50619cb4083ae3959914c08c897 形成 HO5dae7c6740cf46b9adf445875ec32bd0，6 份均待补交 |
| 指定授权 | 同院区另一名接收人员能查看到场，不能查看该交接或发通知。其他患者、错误院区、撤销任一来源检查共享、材料授权撤销及到期均限制读取。撤权后旧接收请求及结果查询返回 403 |
| 超期 | 核对授权 72 小时、补交 48 小时。模拟超期后补交被拒，接收岗复核再通知，追踪号 149f668e779c4634a999170690edeac2 |
| 部分履约 | 首批接收 3 份后为 PARTIAL_ACCEPTED，核销后 PARTIAL_COMPLETED，剩余 3 份，追踪号 a359286cefc147dbba2d5d1536ba5e5c。重复核销、整单拒绝、混入不合格项均被拒绝 |
| Edge 三岗位 | 患者补交余下 3 份，接收岗接收并核销，前台刷新后可见 6/6 且无摘要。患者在完成后撤权，接收岗已打开的详情自动关闭，摘要清除 |
| 复查 | 共 2 张主单（拒绝、完成各 1），有效映射 6 行，核销总量 6，确认事件 2 条。重跑迁移后完成事实、原挂号、号源、组合主单和时段库存保持一致 |

## Day 28 跨链智能协作与数据核对（OCMS-R08、R11）

### 复现与范围

在 Day 27 库副本上重跑 qf_week6.sql，增量创建 qf_fulfillment_snapshot，不回放旧业务。按 Day 26 的命令构建 Java 与 Vue。原 Windows 启动入口、端口、英文目录联接不变。停用新增入口时保留已有快照和业务凭证。以下两项在仓库根目录逐条运行，均新建隔离库，第一项需要本机 Edge 或 QF_CHROME。

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check_day21.ps1 -Day28Test
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check_day21.ps1 -AgentTest
~~~

第一项串联前台、患者和接收岗真实接口，运行离线 SSE、逐单对账和 Edge 页面检查。第二项复测第五周转介草稿。每次生成新编号，样本、来源 CSV 和快照 JSON 在 .runtime/d21/本次库名 下，禁止提交该运行目录。日常演示可用 -PageDemo，按前两日步骤生成自己的业务号。

### 离线助手

在门诊智能助手输入“报到窗口如何改期”，或输入“核对到场 ”加当前 AR 号、“草拟补交说明 ”加未完成的 HO 号。每次给出一张凭证。可从已确认组合预约关联的原挂号、RF、EB、有效 AR 或可见 HO 进入。一次只用 GET /clinic/fulfillment/context?no=...，复用到场及整单交接授权。卡片展示凭证关系、出行间隔、缺项、处理岗位及适用条款。材料正文、拒绝原因和人员备注不交给助手。只生成本轮可见的说明，不发送、不审批、不执行正式业务。

QF-P17 说明窗口与出行要求，QF-P18 说明独立授权及核销，QF-P19 限接收岗。使用 W6.1 教学规则和已有有效期、审核状态、岗位筛选。撤权后再次查询被拒绝。涉及实时数据的卡片在会话恢复、同请求重放时提示重新核对，不恢复旧草稿。接收岗打开的卡片定时复查范围。

### 履约核对页面与接口

前台或接收岗进入「跨院区服务协同 → 履约核对」。选择日期并实时核对，点击指标查看各凭证的时间、版本、状态和计入方式。接收岗只查当前授权范围。前台可保存、重读自己的快照，原院区岗位范围变化后拒绝读取。快照和统计明细均无材料正文。患者没有统计入口。

以下路径省略 /clinic/fulfillment。GET /summary?from=2026-12-26&to=2026-12-29 返回实时指标和明细。POST /snapshots 用同名日期字段保存快照。GET /snapshots 返回本人最近 30 个可读快照，GET /snapshots/{id} 返回固定结果。GET /details?snapshot_id=...&metric=handover 读取同一快照的分类明细。metric 可取 referral、exam、arrival、handover。MySQL 可重复读事务内固定统计时点。日期按教学库本地时间，起止日均包含，晚于快照时刻的业务不纳入。百分比保留两位，分母为 0 返回 null，页面显示 —。

### 同一快照复核

2026-12-28 10:14:37，隔离库 qf_day21_4049fb61d6，前台快照 3ce472a47e4c409a8875b257b77331f5。以下为教学数据。统计期间 12 月 26–29 日。先冻结接口结果，暂停测试写入，再用独立 SQL 查询原始字段逐单比对。复核人可按下表对照[来源复核 CSV](第六周/验收证据/Day28-来源复核.csv)和[接口快照](第六周/验收证据/Day28-核对快照.json)，分别按类别加总最后两列。小组人工复核签字留待评审。

|统计对象与日期|原始证据与复算|接口结果|
|---|---|---|
|转介 16 条，按提交日，未提交仅按创建日列入排除项|接收决定 9 条、拒收 5 条、待接收 1 条。另有撤回 1 条，排除。9 ÷ 15|60%|
|正式检查申请 12 条，按创建日|6 条有确认凭证及设备、场地、人员三类占用，另 6 条待约。排除草稿，重复保留按申请去重。6 ÷ 12|50%|
|到场 3 条，按窗口开始日|已过宽限期的有效明细中到场 1、未到场 1。另 1 条尚未到期，排除。改期旧单不计。1 ÷ 2|50%|
|行政交接 5 条，按建单日|6/6、3/3 两张完成，1/3 一张部分完成，另两张拒绝。2 ÷ 5。仅反映行政进度|40%|

CSV 依据一、二依次是提交标志与决定、确认凭证与资源种类、宽限截止时间与履约量、应交数与确认时间非空的明细数。共 36 条，编号、状态、时间、分子分母标志均一致。核对后患者撤销部分完成单授权，实时状态变化，重读旧快照保持一致。空日期区间返回四个空比率。

### 模拟事件及后续输入

[模拟配置](scripts/day28_events.json)的 hour 指次日窗口小时，outcome 为 SUCCESS、PARTIAL 或 REJECT，reason 记录教学选择原因。隔离脚本按该配置建立三条独立业务链，按实际 HO 号找到交接单，用相应岗位预览、提交、按相同请求号回放并核对凭证。通过原有事件和请求表留痕，不提供可越过授权的写入入口。测试临时调整隔离窗口以覆盖到场时间边界，三个比较样本在出行核对前已恢复原始计划窗口。未来窗口不提前计入本轮到场率。

[三组后续样本](第六周/验收证据/Day28-后续样本.json)保存原挂号、RF、EB、AR、HO、服务版本、规则、资源编号、时段、选择理由和执行凭证。正常样本 12:00，出行间隔 90 分钟，核销 3/3。受约束样本 13:00，间隔 150 分钟，核销 1/3，余 2 份。拒绝样本 16:00，间隔 330 分钟，核销 0/3。样本用于后续组合安排比较，不推断实际运营效果。

### 单日验证记录

Maven 打包和已有 5 项 JUnit、Vue 生产构建通过。Day28Test 复测转介、到场和交接，独立 SQL 核对 36 条通过。Edge 验证前台保存快照、点击交接指标查看明细、患者无统计入口、助手草拟和刷新后安全恢复。[助手审计摘录](第六周/验收证据/Day28-助手审计.json)中接收岗草拟追踪号 9c6b058294ab35210d20，撤权后拒绝追踪号 368ca0634541bc03919c。其他患者、错误院区、代执行及诱导均未获得正式办理结果。助手调用前后业务状态、事件数和库存相同。另在 qf_day21_d5ced29c7e 执行 AgentTest，通过原 16 次 SSE 请求回归，仅保存两张草稿。以上均为单日测试，不计作 Day 29 的新增验收全集。
