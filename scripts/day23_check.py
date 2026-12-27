"""R07 isolated integration suite. Import the previous walkthrough once to prepare the test data."""
import time
import uuid
import requests
from concurrency import parallel, summarize
from day21_check import act, appointment, call, create, east, legacy, migrate, opt, sql, tokens


def rid():
    return uuid.uuid4().hex


def register(no):
    body = dict(referral_id=ref['business_id'], request_no=no, item_name='教学检查 A', request_id=rid())
    row = call('desk','exam-requests',body)
    assert call('desk','exam-requests',body) == row
    return row['business_id']


def stock():
    return sql('select id,held,booked from qf_resource_slot order by id')


def preview(exam, slots, status=200):
    return call('desk','exam-bookings/preview',dict(exam_id=exam, slot_ids=slots),status)


def command(p):
    return dict(preview_id=p['preview_id'], expected_version=p['expected_version'], request_id=rid())


def hold(p):
    data = command(p)
    result = call('desk','exam-bookings/hold',data)
    assert call('desk','exam-bookings/hold',data) == result
    data['expected_version'] = result['version']
    data['request_id'] = rid()
    return 'exam-bookings/'+str(result['business_id']),data


def toggle(slot, active):
    version = int(sql(f'select version from qf_resource_slot where id={slot}'))
    res = requests.put(opt.url+'/clinic/resource-slots/'+str(slot),headers=tokens['desk'],
                       json=dict(active=active,expected_version=version), timeout=10)
    assert res.json().get('saved'), res.text


def scope(user, allowed):
    for path in ('exam-requests','exam-bookings'):
        assert any(x['request_no']=='MANUAL-1' for x in call(user,path)) == allowed
        assert ('MANUAL-1' in call(user,path+'/export')) == allowed
    for path in (f'exam-requests/{exam}',booking):
        call(user,path,expected=200 if allowed else 403)
    assert any(x['request_no']=='MANUAL-1' for x in call(user,f'exam-context/{appointment}')) == allowed


ref = create(4)
act('patient',ref,'confirm')
act('receiver_east',ref,'accept')
exam = register('MANUAL-1')
options = call('desk',f'exam-requests/{exam}/slots')
slots = [s['id'] for s in options[:3]]
assert len(slots)==3
initial = stock()
for s in options[:3]:
    p = preview(exam,slots)
    assert stock()==initial
    toggle(s['id'],False)
    assert preview(exam,slots,409)['code']=='RESOURCE_INCOMPLETE'
    assert call('desk','exam-bookings/hold',command(p),409)['code']=='RESOURCE_INCOMPLETE'
    assert stock()==initial and sql('select count(*) from qf_resource_bundle')=='0'
    toggle(s['id'],True)
    print('PASS missing',s['kind'],'preview and hold rejected, no inventory changes')
assert preview(exam,slots[:2],409)['code']=='RESOURCE_INCOMPLETE'
assert preview(exam,[slots[0],slots[0],slots[2]],409)['code']=='RESOURCE_INCOMPLETE'
p = preview(exam,slots)
booking,body = hold(p)
assert sql('select sum(held),sum(booked) from qf_resource_slot')=='3\t0'
call('patient2',booking+'/confirm',body,403)
call('desk',booking+'/confirm',body,403)
assert call('patient',booking+'/release',body)['status']=='RELEASED'
assert stock()==initial
p = preview(exam,slots)
booking,body = hold(p)
row = call('patient',booking)
assert len(row['items'])==3 and row['status']=='HELD'
assert int(sql(f"select timestampdiff(second,created_at,expires_at) from qf_resource_bundle where id={row['booking_id']}"))==p['hold_seconds']
deadline = time.monotonic()+p['hold_seconds']+8
while time.monotonic()<deadline:
    if call('patient',booking)['status']=='EXPIRED':
        break
    time.sleep(0.4)
assert call('patient',booking)['status']=='EXPIRED' and stock()==initial
call('patient',booking+'/confirm',body,409)
print('PASS manual release and timed expiry, hold seconds',p['hold_seconds'])
booking,body = hold(preview(exam,slots))
confirmed = call('patient',booking+'/confirm',body)
assert confirmed['status']=='CONFIRMED' and call('patient',booking+'/confirm',body)==confirmed
assert sql('select sum(held),sum(booked) from qf_resource_slot')=='0\t3'
scope('receiver_east',False)
for shared in (True,False):
    row = call('patient',f'exam-requests/{exam}')
    call('patient',f'exam-requests/{exam}/share',dict(shared=shared,request_id=rid(),expected_version=row['version']))
    scope('receiver_east',shared)
    scope('receiver_main',False)
    scope('patient2',False)
    scope('patient',True)
print('PASS four read surfaces, explicit authorization and revocation')


def snapshot():
    return (legacy(),stock(),sql('select * from qf_resource_bundle order by id'),
            sql('select * from qf_resource_bundle_item order by bundle_id,slot_id'))


before = snapshot()
other = create(5)
act('patient',other,'confirm')
assert act('receiver_east',other,'reject','教学窗口暂停')['status']=='REJECTED'
migrate()
assert snapshot()==before
assert call('patient',booking)['status']=='CONFIRMED'
print('PASS refusal and migration preserve original appointment, confirmed booking, items and all stock',confirmed['booking_no'])

# Distinct patients, source schedules and accepted referrals: only the target slots are shared.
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
race_slots = [s['id'] for s in options[3:6]]
race_query = 'select id,held,booked from qf_resource_slot where id in ('+','.join(map(str,race_slots))+') order by id'
race_before = sql(race_query)
commands = [command(preview(10001+i,race_slots)) for i in range(100)]


def compete(i):
    response = requests.post(opt.url+'/clinic/exam-bookings/hold',headers=tokens['desk'],json=commands[i],timeout=25)
    data = response.json()
    return dict(code=data.get('code',data.get('status')),result=data)


results = parallel(100,compete,simultaneous=True)
stats = summarize(results)
print('R07 race',stats)
assert stats['result_codes']=={'HELD':1,'RESOURCE_INCOMPLETE':99}
assert sql('select count(*) from qf_resource_bundle where exam_id>=10001')=='1'
assert sql('select count(*),sum(held),sum(booked) from qf_resource_slot where id in ('+
           ','.join(map(str,race_slots))+')')=='3\t3\t0'
winner = next(row['result'] for row,ms in results if row['code']=='HELD')
detail = call('desk','exam-bookings/'+str(winner['business_id']))
assert len(detail['items'])==3
race_held = sql(race_query)
call('desk','exam-bookings/'+str(winner['business_id'])+'/release',
     dict(preview_id=detail['preview_id'],expected_version=1,request_id=rid()))
assert stock()==before[1]
print('Race receipt', winner['booking_no'], winner['trace_id'], 'before / held / released',
      repr(race_before), repr(race_held), repr(sql(race_query)))
print('PASS one bundle, three holds, no oversell, released after race')

# Management validates overlapping intervals and changes after a preview invalidate it.
from datetime import date, timedelta
tomorrow = str(date.today()+timedelta(days=1))
call('desk','exam-resources',dict(campus_id=east,kind='ROOM',name='教学补充场地'))
room = next(r for r in call('desk','exam-resources') if r['name']=='教学补充场地')
slot_body = dict(resource_id=room['id'],begins=tomorrow+'T15:00:00',ends=tomorrow+'T15:30:00',capacity=2)
call('desk','resource-slots',slot_body)
assert call('desk','resource-slots',dict(slot_body,begins=tomorrow+'T15:10:00'),409)['code']=='STATE_CONFLICT'
pending = register('MANUAL-2')
future = [s['id'] for s in options[6:9]]
stale = preview(pending,future)
toggle(future[1],False)
toggle(future[1],True)
assert call('desk','exam-bookings/hold',command(stale),409)['code']=='PREVIEW_CHANGED'
held,confirmation = hold(preview(pending,future))
sql(f"""start transaction; update qf_appointment set status='CANCELLED',cancelled_at=now() where id={appointment};
        update qf_schedule set remaining=remaining+1 where id=101; commit;""")
assert call('patient',held+'/confirm',confirmation,409)['code']=='SOURCE_CHANGED'
assert call('patient',held+'/release',dict(confirmation, request_id=rid()))['status']=='RELEASED'
assert call('patient',booking)['status']=='CONFIRMED'
assert sql('select sum(held),sum(booked) from qf_resource_slot')=='0\t3'
print('PASS resource creation, overlapping slot, stale preview, legacy cancellation and release')
