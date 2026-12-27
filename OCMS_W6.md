# 青枫门诊第六周 · Day 26 到场办理（OCMS-R09）

从 baseline-v5 的 c19d217 增量开发。Day 26 截止到行政报到，尚未开放材料办理。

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

保留英文目录联接和原启动方式。在旧库副本按 V5 迁移后执行 source/backend/sql/qf_week6.sql，仅建三张表。已有库禁止重放初始化。停用时关闭新增入口并保留表和在途凭证，先核对已分配窗口。不要回灌旧库覆盖新单。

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
