"""Day 27. Run only through check_day21.ps1 against its fresh isolated MySQL fixture."""
import os
from day26_check import a2, a3, appointment, book, call, e1, east, key, migrate, run, share, sql, stock, window


def action(user, op, **fields):
    base = 'handovers' if op == 'create' else path
    payload = dict(action=op, **fields)
    plan = call(user,base+'/preview',payload)
    body = dict(payload,preview_id=plan['preview_id'],expected_version=plan['expected_version'],request_id=key())
    url = base if op == 'create' else base+'/'+op
    assert call(user,url,dict(body,expected_version=99,request_id=key()),409)['code']=='VERSION_CONFLICT'
    result = call(user,url,body)
    assert call(user,url,body)==result
    assert call(user,'handovers/results/'+body['request_id'])==result
    assert call(user,url,dict(body,reason='changed'),409)['code']=='REQUEST_CONFLICT'
    print('R10',op,result['status'],result['completed'],result['remaining'],result['trace_id'])
    return result,body


def scope(user, allowed):
    for url in ('handovers','handovers/export',f'handover-context/{appointment}'):
        assert (number in str(call(user,url))) == allowed, (user,url)
    call(user,path,expected=200 if allowed else 403)


def grant():
    action('patient','authorize',receiver_id=receiver)
    assert sql(f"select timestampdiff(hour,granted_at,valid_to) from qf_material_authorization where handover_id={hid} and active=1")=='72'


# Add another actual check-in for the same patient. Move only this isolated window into the current interval.
_, booking = book('HO-03','11')
w = window('11:00')
other = run(east,'arrivals',dict(booking_id=booking,window_id=w))
sql(f"update qf_arrival_window set begins=now()-interval 3 minute,ends=now()+interval 27 minute where id={w}")
run(east,f'arrivals/{other}',dict(action='check-in'))
before = stock()
assert len(call('desk','handovers/candidates'))==2
call('patient','handovers/preview',dict(arrival_ids=[a2]),403)
call('desk','handovers/preview',dict(arrival_ids=[a3]),403)
call('desk','handovers/preview',dict(arrival_ids=[a2,a2]),400)
first,_ = action('desk','create',arrival_ids=[a2])
hid = first['business_id']
path = f'handovers/{hid}'
receiver = call('patient',path)['receivers'][0]['id']
grant()
call(east,path+'/preview',dict(action='reject'),400)
action(east,'reject',reason='教学凭证需重新登记')
assert len(call('desk','handovers/candidates'))==2
assert call('patient',path)['status']=='REJECTED'

main,_ = action('desk','create',arrival_ids=[a2,other])
hid,number = main['business_id'],main['handover_no']
path = f'handovers/{hid}'
print('R10 merged',number)
assert not call('desk','handovers/candidates')
assert main['total']==main['missing']==6
assert call('patient',path)['arrival_ids']==f'{a2},{other}'
scope(east,False)
scope('patient2',False)
call('desk',path+'/preview',dict(action='authorize',receiver_id=receiver),403)
wrong = int(sql("select user_id from sys_user where user_name='receiver_main'"))
call('patient',path+'/preview',dict(action='authorize',receiver_id=wrong),403)
grant()
scope(east,True)
scope('receiver_main',False)
# Same role, same campus and same RF/EB access, but not the designated material receiver.
campus = call('patient',path)['campus_id']
sql(f"insert into qf_campus_staff(user_id,campus_id,duty) values({wrong},{campus},'RECEIVE')")
assert any(r['id']==a2 for r in call('receiver_main','arrivals'))
scope('receiver_main',False)
call('receiver_main',path+'/preview',dict(action='notify'),403)
sql(f"update qf_campus_staff set active=0 where user_id={wrong} and campus_id={campus}")
print('PASS additional same-campus receiver sees arrival but cannot read or act on materials')
share(e1,False)
scope(east,False)
share(e1,True)
action(east,'notify')
assert sql(f"select timestampdiff(hour,notified_at,due_at) from qf_service_handover where id={hid}")=='48'
items = [r['id'] for r in call('patient',path)['items']]
sql(f"update qf_service_handover set due_at=now()-interval 1 minute where id={hid}")
call('patient',path+'/preview',dict(action='supplement',item_ids=items),409)
assert call(east,path)['overdue']==1
action(east,'notify')
action('patient','supplement',item_ids=items[:3])
assert not any(r['summary'] for r in call('desk',path)['items'])
assert '教学模拟身份' in str(call(east,path))
assert '教学模拟身份' not in call(east,'handovers/export')
call(east,path+'/preview',dict(action='confirm',item_ids=items[:1]),409)
call(east,path+'/preview',dict(action='accept',item_ids=[items[0],items[-1]]),409)
part,replay = action(east,'accept',item_ids=items[:3])
assert part['status']=='PARTIAL_ACCEPTED'
action('patient','revoke')
scope(east,False)
call(east,path+'/accept',replay,403)
call(east,'handovers/results/'+replay['request_id'],expected=403)
grant()
sql(f"update qf_material_authorization set valid_to=now()-interval 1 minute where handover_id={hid} and active=1")
scope(east,False)
grant()
part,_ = action(east,'confirm',item_ids=items[:3])
assert part['status']=='PARTIAL_COMPLETED' and part['remaining']==3
call(east,path+'/preview',dict(action='reject',reason='禁止覆盖'),409)
call(east,path+'/preview',dict(action='confirm',item_ids=items[:3]),409)
print('PASS patient, receiver, expiry, revocation, deadline, replay, partial completion')

if os.getenv('QF_TEST_HANDOVER_PAGE') == 'True':
    from day27_page import finish_in_browser
    finish_in_browser(number)
else:
    action('patient','supplement',item_ids=items[3:])
    action(east,'accept',item_ids=items[3:])
    action(east,'confirm',item_ids=items[3:])
final = call('patient',path)
assert final['status']=='COMPLETED' and final['remaining']==0 and final['completed']==6
assert len([e for e in final['events'] if e['action']=='confirm'])==2
if os.getenv('QF_TEST_HANDOVER_PAGE') != 'True':
    action('patient','revoke')
scope(east,False)
migrate()
assert sql("select count(*),sum(settled) from qf_handover_source where live=1")=='6\t6'
assert sql("select count(*) from qf_service_handover")=='2'
assert call('patient',path)['status']=='COMPLETED'
assert stock()==before
print('PASS complete, 2 sources, 6 settled, 2 confirm events, migration and stock',number)
