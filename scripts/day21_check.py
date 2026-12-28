"""Day 21 integration checks. Use a fresh isolated database and the matching Java process."""
import argparse
from pathlib import Path
import subprocess
import re
import requests

args = argparse.ArgumentParser()
args.add_argument('mode', choices=['setup', 'api'])
args.add_argument('--db', default='qf_day21_test')
args.add_argument('--port', type=int, default=33421)
args.add_argument('--url', default='http://127.0.0.1:38421')
opt = args.parse_args()
assert re.fullmatch('qf_day21_[a-z0-9_]+', opt.db) or (
    opt.mode=='setup' and opt.port==33421 and re.fullmatch('qf_w34_day29_[a-f0-9]{10}',opt.db))
assert re.fullmatch('http://127[.]0[.]0[.]1:[0-9]+', opt.url) and not opt.url.endswith(':38080')
sql_dir = Path(__file__).resolve().parents[1] / 'source/backend/sql'


def sql(statement, create=False):
    cmd = ['mysql', '--host=127.0.0.1', f'--port={opt.port}', '-uroot', '-BN', '--default-character-set=utf8mb4']
    if not create:
        cmd.append(opt.db)
    return subprocess.check_output(cmd, input=statement.encode()).decode().strip()


def migrate():
    for name in ['qf_week5.sql', 'qf_week5_map.sql', 'qf_week6.sql']:
        sql((sql_dir / name).read_text('utf-8-sig'))


def legacy():
    return sql("select id,status,patient_id,schedule_id from qf_appointment order by id; select sum(remaining) from qf_schedule")


if opt.mode == 'setup':
    sql(f'create database {opt.db} character set utf8mb4', True)
    for name in ['ry_20261117.sql', 'quartz.sql', 'qf_clinic.sql', 'qf_patient_registration.sql',
                 'qf_week3.sql', 'qf_week4.sql']:
        sql((sql_dir / name).read_text('utf-8-sig'))
    sql("""insert into qf_appointment(number,patient_id,schedule_id,dept_id,visit_date,fee,status)
        select concat('TEST',id),201,id,1,visit_date,fee,if(id=102,'CANCELLED','BOOKED')
        from qf_schedule where id in (101,102,106);
        update qf_schedule set remaining=remaining-1 where id in (101,106)""")
    before = legacy()
    # 旧库样例和满号样例共享自增主键，按业务凭证选择异常导入的目标。
    test_id = int(sql("select id from qf_appointment where number='TEST101' and patient_id=201 and schedule_id=101"))
    missing_id = int(sql("select max(id)+1 from qf_appointment"))
    expected = sql("select id from qf_appointment order by id")
    assert sql("select count(*) from qf_appointment where number in ('TEST101','TEST102','TEST106') and patient_id=201") == '3'
    assert sql("select count(distinct patient_id) from qf_appointment where schedule_id=105 and status='BOOKED'") == '3'
    migrate()
    sql(f"""insert into qf_week5_import values ('bad',1,{test_id},201,'MAIN'),('bad',2,{missing_id},201,'MAIN'),
        ('bad',3,{test_id},201,'EAST')""")
    migrate()
    migrate()
    assert legacy() == before
    print('V4 before / after (id status patient schedule, remaining total)', repr(before), repr(legacy()))
    assert sql("""select m.appointment_id from qf_week5_source m
        join qf_campus c on c.id=m.campus_id
        where c.code='MAIN' and m.batch_no='V4-MAIN' order by m.appointment_id""") == expected
    assert sql("select count(*) from qf_week5_source") == str(len(expected.splitlines()))
    assert sql("select error_code from qf_week5_error order by line_no").split() == [
        'DUPLICATE_SOURCE', 'MISSING_LINK', 'OUT_OF_SCOPE']
    assert sql("select count(*) from qf_referral_request") == '0'
    assert sql("select count(*) from qf_campus_staff where duty='RECEIVE'") == '2'
    print('PASS V4 mapping, 3 migration runs, 3 error categories, unchanged original records and capacity')
    raise SystemExit

# Only run on the freshly initialized fixture.
assert sql('select count(*) from qf_referral_request') == '0'
tokens = {}
for user in ['patient', 'patient2', 'desk', 'receiver_main', 'receiver_east']:
    reply = requests.post(opt.url+'/login', json={'username': user, 'password': 'admin123'}, timeout=15).json()
    assert 'token' in reply, (user, reply.get('msg'))
    tokens[user] = {'Authorization': 'Bearer ' + reply['token']}


def call(user, path, body=None, expected=200):
    res = requests.request('GET' if body is None else 'POST', opt.url+'/clinic/'+path,
                           headers=tokens[user], json=body, timeout=15)
    assert res.status_code == expected, (path, user, res.status_code, res.text[:400])
    if 'export' in path:
        return res.text
    result = res.json()
    assert not isinstance(result, dict) or result.get('code') not in [500, 403, 401], result
    return result


east = next(c['id'] for c in call('desk', 'campuses') if c['code'] == 'EAST')
service = next(s['id'] for s in call('desk', f'campus-services?campus_id={east}') if s['dept_id'] == 1)
assert call('patient', f'campus-services/{service}/windows')
appointment = int(sql("select id from qf_appointment where schedule_id=101"))
source = {'appointment_id': appointment, 'service_id': service}
assert call('patient','referrals/preview',source,403)['code'] == 'NO_PERMISSION'
before = legacy()


def submit(user, path, preview, rid, reason=None):
    body = dict(preview_id=preview['preview_id'], expected_version=preview['expected_version'], request_id=rid)
    if reason:
        body['reason'] = reason
    receipt = call(user, path, body)
    assert receipt == call(user, path, body)
    assert call(user, path, dict(body, reason='修改参数'), 409)['code'] == 'REQUEST_CONFLICT'
    return receipt


def create(num):
    p = call('desk', 'referrals/preview', source)
    return submit('desk', 'referrals', p, f'day21_create_{num}')


def act(user, row, action, reason=None):
    path = 'referrals/'+str(row['business_id'])
    p = call(user, path+'/preview', {'action': action})
    return submit(user, path+'/'+action, p, 'day21_'+action+str(row['business_id']), reason)


def visible(user, row, allowed):
    no = row['referral_no']
    assert any(r['referral_no'] == no for r in call(user, 'referrals')) == allowed
    detail = call(user, 'referrals/'+str(row['business_id']), expected=200 if allowed else 403)
    assert (detail.get('referral_no') == no) == allowed
    assert (no in call(user, 'referrals/export')) == allowed
    assert any(r['referral_no'] == no for r in call(user, f'referral-context/{appointment}')) == allowed


first = create(1)
assert first['status'] == 'WAIT_PATIENT'
visible('receiver_east', first, False)
visible('patient2', first, False)
assert act('patient',first,'confirm')['status'] == 'SUBMITTED'
visible('receiver_main', first, False)
visible('receiver_east', first, True)
path = 'referrals/'+str(first['business_id'])
call('receiver_main', path+'/preview', {'action':'accept'}, 403)
assert act('receiver_east',first,'accept')['status'] == 'ACCEPTED'
print('PASS catalog, create, confirm, accept, role isolation, idempotency, request conflict')

second = create(2)
act('patient',second,'confirm')
assert act('receiver_east',second,'reject','教学窗口暂停受理')['status'] == 'REJECTED'
assert call('patient',path)['status'] == 'ACCEPTED' and legacy() == before
assert sql('select count(*) from qf_referral_acceptance') == '2'
sql(f"update qf_service_authorization set active=0 where referral_id={first['business_id']}")
visible('receiver_east', first, False)
visible('receiver_east', second, True)
print('PASS rejection preserves original appointment and previously accepted referral, four scoped reads')

third = create(3)
assert act('patient',third,'withdraw')['status']=='WITHDRAWN'
p = call('desk','referrals/preview',dict(source,appointment_id=int(sql("select id from qf_appointment where schedule_id=106"))))
body = dict(preview_id=p['preview_id'],expected_version=p['expected_version'],request_id='day21_old')
assert call('desk','referrals',dict(body,expected_version=99),409)['code']=='VERSION_CONFLICT'
sql("""start transaction; update qf_appointment set status='CANCELLED',cancelled_at=now() where schedule_id=106;
       update qf_schedule set remaining=remaining+1 where id=106; commit;""")
assert call('desk','referrals',body,409)['code']=='SOURCE_CHANGED'
migrate()
assert sql("select count(*) from qf_referral_request") == '3'
assert sql("select count(*) from qf_coord_event where kind='REFERRAL'") == '8'
print('PASS withdrawal, stale version, source cancellation, migration replay with existing referrals')

# Day 22: directory permissions, immutable versions and the status/owner filters.
catalog_path = 'management/campus-services'
for user in ('patient', 'receiver_east', 'receiver_main'):
    res = requests.get(opt.url+'/clinic/'+catalog_path, headers=tokens[user], timeout=10)
    assert res.status_code == 403 or res.json().get('code') == 403, res.text[:100]
entry = dict(campus_id=east, doctor_id=1, name='教学登记', conditions='出示挂号凭证',
             begins='09:00:00', ends='15:00:00', active=True)
new = call('desk', catalog_path, entry)
assert new['version'] == 1
url = opt.url+'/clinic/'+catalog_path+'/'+str(new['id'])
def update_catalog():
    return requests.put(url, headers=tokens['desk'], json=dict(entry, expected_version=1, active=False), timeout=10)
assert update_catalog().json()['version'] == 2
assert update_catalog().json()['code'] == 'VERSION_CONFLICT'
assert not any(s['name']==entry['name'] for s in call('patient','campus-services'))
assert len(call('desk','referrals?status=REJECTED&owner=前台')) == 1
assert len(call('desk','referrals/export?status=REJECTED&owner=前台').splitlines()) == 2
print('PASS directory role checks, revisions, disabled services and filtered CSV')
