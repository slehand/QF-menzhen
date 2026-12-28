"""Isolated fixtures for Day 23 and Day 29."""


def competitors(sql, east):
    sql(f"""
start transaction;
create temporary table competitors as
with recursive seq(n) as (select 10001 union all select n+1 from seq where n<10100) select n from seq;
insert into sys_user(user_id,user_name,nick_name,status) select n,concat('exam',n),'教学患者','0' from competitors;
insert into sys_user_role select n,201 from competitors;
insert into qf_doctor(id,dept_id,name) select n,1,concat('教学医生',n) from competitors;
insert into qf_schedule(id,doctor_id,visit_date,begins,ends,capacity,remaining,fee)
 select n,n,curdate()+interval 1 day,'09:00','10:00',1,0,15 from competitors;
insert into qf_appointment(id,number,patient_id,schedule_id,dept_id,visit_date,fee,status)
 select n,concat('TEST-',n),n,n,1,curdate()+interval 1 day,15,'BOOKED' from competitors;
insert into qf_referral_request(id,referral_no,appointment_id,patient_id,source_campus_id,target_campus_id,
 service_id,service_version,source_snapshot,owner_id,status,confirmed_at)
 select n,concat('RF-',n),n,n,c.id,s.campus_id,s.id,s.version,
 sha2(concat_ws('|',a.id,a.patient_id,a.status,a.schedule_id,a.dept_id,a.visit_date,b.doctor_id,
 b.visit_date,b.begins,b.ends,b.active,c.id,s.id,s.campus_id,s.version,s.conditions),256),203,'ACCEPTED',now()
 from competitors join qf_appointment a on a.id=n join qf_schedule b on b.id=n
 join qf_campus c on c.code='MAIN' join qf_campus_service s on s.campus_id={east} and s.service_code='ADMIN-1' and s.active;
insert into qf_exam_request(id,request_no,referral_id,item_name,created_by)
 select n,concat('RACE-',n),n,'教学争用',203 from competitors;
commit;
""")
