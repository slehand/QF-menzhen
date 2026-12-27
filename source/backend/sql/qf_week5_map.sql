-- Append-only batches. Correct failed rows in a NEW batch; a replay skips completed batches.
START TRANSACTION;
INSERT INTO qf_week5_import(batch_no,line_no,appointment_id,patient_id,campus_code)
 SELECT 'V4-MAIN',id,id,patient_id,'MAIN' FROM qf_appointment
 WHERE NOT EXISTS (SELECT 1 FROM qf_week5_migration WHERE batch_no='V4-MAIN');
CREATE TEMPORARY TABLE w5_check AS
 SELECT i.*,c.id campus_id,
 CASE WHEN a.id IS NULL OR u.user_id IS NULL OR c.id IS NULL THEN 'MISSING_LINK'
      WHEN a.patient_id<>i.patient_id OR c.code<>'MAIN' THEN 'OUT_OF_SCOPE'
      WHEN s.appointment_id IS NOT NULL OR ROW_NUMBER() OVER (
        PARTITION BY i.appointment_id ORDER BY (a.patient_id=i.patient_id AND c.code='MAIN') DESC,
        (i.batch_no='V4-MAIN') DESC,i.batch_no,i.line_no)>1 THEN 'DUPLICATE_SOURCE'
 END error_code
 FROM qf_week5_import i LEFT JOIN qf_appointment a ON a.id=i.appointment_id
 LEFT JOIN sys_user u ON u.user_id=a.patient_id
 LEFT JOIN qf_campus c ON c.code=i.campus_code
 LEFT JOIN qf_week5_source s ON s.appointment_id=i.appointment_id
 WHERE NOT EXISTS (SELECT 1 FROM qf_week5_migration m WHERE m.batch_no=i.batch_no);
INSERT INTO qf_week5_error(batch_no,line_no,appointment_id,error_code,detail)
 SELECT batch_no,line_no,appointment_id,error_code,
 CASE error_code WHEN 'MISSING_LINK' THEN '预约、患者或院区不存在'
 WHEN 'OUT_OF_SCOPE' THEN '患者归属不符或超出原挂号所属本院区'
 ELSE '来源预约已映射或批次内重复' END FROM w5_check WHERE error_code IS NOT NULL;
INSERT INTO qf_week5_source(appointment_id,campus_id,batch_no)
 SELECT appointment_id,campus_id,batch_no FROM w5_check WHERE error_code IS NULL;
INSERT INTO qf_week5_migration(batch_no,source_count,success_count,failed_count)
 SELECT batch_no,COUNT(*),SUM(error_code IS NULL),SUM(error_code IS NOT NULL) FROM w5_check GROUP BY batch_no;
INSERT IGNORE INTO qf_week5_migration(batch_no,source_count,success_count,failed_count)
 VALUES ('V4-MAIN',0,0,0);
DROP TEMPORARY TABLE w5_check;
COMMIT;
SELECT batch_no,source_count,success_count,failed_count FROM qf_week5_migration WHERE failed_count>0;
