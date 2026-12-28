-- 仅供已核实的旧版 V6 教学库手动执行，不加入启动流程。
-- 在隔离副本检查下方查询。确认三个号没有实际占用或预留后，
-- 同一会话 SET @release_demo_105 = 1; 再执行本文件。默认只核查。
-- 旧库不补造交易，恢复可约数。新版空库有三笔满号样例，会跳过。
SELECT s.id,s.visit_date,s.capacity,s.remaining,
       (SELECT COUNT(*) FROM qf_appointment a WHERE a.schedule_id=s.id) AS history_count
FROM qf_schedule s WHERE s.id=105;

UPDATE qf_schedule s
JOIN qf_schedule ref ON ref.id=101 AND ref.visit_date=s.visit_date
JOIN qf_doctor d ON d.id=s.doctor_id AND d.dept_id=1 AND d.name='方医生'
SET s.remaining=s.capacity
WHERE @release_demo_105=1 AND s.id=105 AND s.doctor_id=4 AND s.active=1
  AND s.begins='09:00' AND s.ends='10:00' AND s.fee=15
  AND s.capacity=3 AND s.remaining=0
  AND NOT EXISTS (SELECT 1 FROM qf_appointment a WHERE a.schedule_id=s.id)
  AND NOT EXISTS (SELECT 1 FROM qf_schedule_change c WHERE c.schedule_id=s.id)
  AND NOT EXISTS (SELECT 1 FROM qf_confirmation f WHERE f.action='CREATE' AND f.target=s.id)
  AND NOT EXISTS (SELECT 1 FROM qf_rebook_preview p WHERE p.target_id=s.id);
SELECT ROW_COUNT() AS repaired_rows;
SET @release_demo_105=NULL;
