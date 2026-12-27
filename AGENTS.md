# 青枫门诊课设开发约定

- 仓库根目录为 E:\课设\QF_agent。按大学课设规模增量开发，沿用若依、Vue 和离线 Agent。
- 开始前检查 git status -sb 和 git branch。第六周只在从 baseline-v5 创建的 week6 开发，保留 main、baseline-v4、baseline-v5、v4.0、v5.0，不改写历史。按 Day 26–30 顺序实施，每天验证通过后单独提交并汇报。每天汇报后等确认再进入下一天。未经要求不推送。
- Windows 入口为 start_all.bat / scripts\start_windows.ps1。保留 %LOCALAPPDATA%\qf_clinic_run 指向 .runtime 的英文目录联接和 MySQL、Redis 的路径处理。不要直接用中文数据路径替代。
- MySQL 8.0.33 端口 33306，库 qf_clinic。Redis 7.4.11 端口 36379。FastAPI 38081 使用 .runtime\python\python.exe（3.13）。若依 Spring Boot 3 使用 JDK 21，端口 38080。Vue 端口 35173。
- 在仓库根目录用 PowerShell 构建，使用绝对路径指向 .runtime/maven，避免 -f 改变缓存位置。

    mvn -f source/backend/pom.xml "-Dmaven.repo.local=$PWD\.runtime\maven" -pl ruoyi-admin -am package -DskipTests

- 保留 V4 表、主键、交易与待办。已有库禁止重放初始化数据。增量脚本须可重复执行，迁移及并发验证使用隔离库。不得提交 .runtime、密钥、日志或构建产物。
- 业务授权和写事务由 Java 负责。列表、详情、导出、Agent 工具共用院区及患者授权检查。Agent 仅草拟。转介拒收保留原挂号和已确认检查。组合预约按预览、整组保留（默认 5 分钟，可配置）、患者确认办理。
