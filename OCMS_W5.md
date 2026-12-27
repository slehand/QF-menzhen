# 第五周 · Day 21 院区目录与转介

## 课设演示

原挂号统一属于青枫本院区（MAIN）。默认前台 desk 为本院区前台。演示使用另一院区 EAST 的同科行政服务，开放窗口每天 08:00–17:00，窗口是目录信息，暂不占用任何检查资源。

| 测试账号 | 初始密码 | 用途 |
| --- | --- | --- |
| receiver_main | admin123 | 本院区接收岗，不能看东院区转介 |
| receiver_east | admin123 | 东院区接收岗，仅可看患者已授权的东院区转介 |

仅限本地教学。已有同名账号不会自动获权或被重置。旧库若有重名，请核对实际用户角色和 qf_campus_staff。患者确认只授予单张转介行政摘要的 REFERRAL 权限，不授权材料。两名接收员使用 qf_receiver 岗位，Day 21 从后端接口操作，页面在 Day 22 接入。

## 复测

仓库根目录 PowerShell，JDK 21、MySQL 8 的客户端及服务端在 PATH，使用已有 .runtime 和英文目录联接。

~~~powershell
mvn -f source/backend/pom.xml "-Dmaven.repo.local=$PWD\.runtime\maven" -pl ruoyi-admin -am package
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check_day21.ps1
~~~

第一条命令运行 JUnit 并打包。第二条使用 .runtime/d21 下独立数据目录，在 33421、36421 和 38421 启动 MySQL、Redis、后端，端口占用时退出。每次新建 qf_day21_ 前缀的测试库，结束时停止测试进程，保留库和日志供复查。无需启动 Vue 或 Agent。正常演示通过 start_all.bat 启动，构建后已运行的 Java 服务需重启才会加载新包。

## 接口走查

登录 POST /login，后续请求携带若依 Bearer 令牌。下列路径省略 /clinic。

1. 前台 GET /campuses、/campus-services?campus_id=2 和 /campus-services/{id}/windows。院区 ID 以接口为准。
2. POST /referrals/preview 传 appointment_id、service_id，选择有效、未开诊的同科跨院区服务。POST /referrals 登记 WAIT_PATIENT。
3. 患者 POST /referrals/{id}/preview，传 {"action":"confirm"} 查看授权影响，再 POST /referrals/{id}/confirm 进入 SUBMITTED。
4. 目标接收员同样预览 accept 或 reject，再 POST /referrals/{id}/accept 或 /reject，拒收须附 reason。患者或原登记前台可在接收前预览 withdraw 并 POST /referrals/{id}/withdraw。
5. 所有正式写入携带 preview_id、expected_version、request_id（8–64 位字母数字下划线或短横线）。预览有效 180 秒，独立于 Day 23 的资源保留期。原请求重试返回原凭证，改参数返回 REQUEST_CONFLICT。原预约状态或排班变化后重新预览。
6. GET /referrals、/referrals/{id}、/referrals/export 和 /referral-context/{appointmentId} 共用 ReferralAccess。列表和 CSV 支持 appointment_id、campus_id、status 筛选。越权详情返回 403，其余入口过滤不可见记录。上下文接口供 Day 24 的 Agent 调用。

## 迁移与实测

正常启动在 V4 后依次执行 qf_week5.sql 和 qf_week5_map.sql。首次 V4-MAIN 批次只建立来源映射，不重放挂号、审批或扣号。后续由旧入口创建的挂号按本院区处理。按 qf_week5_migration 查批次统计，按 qf_week5_error 联查 qf_week5_import 的 batch_no、line_no 定位原输入。补正时使用新批次号插入原预约 ID、患者 ID、院区编码，再执行映射脚本。已完成批次不会重复处理。停用时保留新增表及凭证。

- 隔离样本含两张有效预约、一张取消预约。连续三轮迁移后映射 3 行，业务承诺 0 条，原预约和余号一致。重复来源 DUPLICATE_SOURCE、缺少关联 MISSING_LINK、权限越界 OUT_OF_SCOPE 各 1 条。
- 五账号验证通过。患者确认前接收岗不可见，确认后仅目标院区可见。撤销单张授权后四处读取均不可见，另一张授权不受影响。
- 接收、拒收、撤回各一单，再跑迁移仍为 3 单、8 条转介事件。重复请求、同键不同参数、错误版本和旧入口取消后的失效预览均按预期处理。取消通过隔离库模拟旧入口结果。
- 拒收后原预约和之前已接收的转介保持不变。Day 23 需在第一条路径先确认组合检查，再拒收同一挂号的第二条转介，核对原挂号、检查主单、资源明细和占用数量。同步补齐 R07 导出和四处授权测试。Day 24 再测离线 Agent 实际调用。
