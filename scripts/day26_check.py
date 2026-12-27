"""R09 API and SQL assertions. Only use the fresh isolated Day 21 fixture."""
import os
import time
from uuid import uuid4
from day21_check import act, appointment, call, create, legacy, migrate, sql

east = 'receiver_east'
ref = create(26)
act('patient', ref, 'confirm')
act(east, ref, 'accept')


def key():
    return uuid4().hex


def share(exam, flag):
    path = f'exam-requests/{exam}'
    call('patient', path+'/share', dict(shared=flag, expected_version=call('patient', path)['version'], request_id=key()))


def book(no, hour):
    exam = call('desk', 'exam-requests', dict(referral_id=ref['business_id'], request_no=no,
                item_name='教学检查', request_id=key()))['business_id']
    slots = call('desk', f'exam-requests/{exam}/slots')
    ids = [s['id'] for s in slots if s['begins'][11:13] == hour]
    assert len(ids) == 3, slots
    if no == 'AR-01':
        share(exam, True)
        for state in ('RELEASED','EXPIRED'):
            p = call('desk','exam-bookings/preview',dict(exam_id=exam,slot_ids=ids))
            held = call('desk','exam-bookings/hold',dict(preview_id=p['preview_id'],
                        expected_version=p['expected_version'],request_id=key()))
            bid = held['business_id']
            call(east,'arrivals/preview',dict(booking_id=bid),403)
            if state == 'RELEASED':
                call('patient',f'exam-bookings/{bid}/release',dict(preview_id=p['preview_id'],
                     expected_version=held['version'],request_id=key()))
            else:
                sql(f"update qf_resource_bundle set expires_at=now()-interval 1 second where id={bid}")
                for _ in range(40):
                    if call('patient',f'exam-bookings/{bid}')['status']==state:
                        break
                    time.sleep(.2)
            assert call('patient',f'exam-bookings/{bid}')['status']==state
            call(east,'arrivals/preview',dict(booking_id=bid),403)
        share(exam, False)
        print('PASS shared HELD, RELEASED and EXPIRED excluded from arrivals')
    p = call('desk', 'exam-bookings/preview', dict(exam_id=exam, slot_ids=ids))
    h = call('desk', 'exam-bookings/hold', dict(preview_id=p['preview_id'],
             expected_version=p['expected_version'], request_id=key()))
    b = h['business_id']
    call('patient','arrivals/preview',dict(booking_id=b),403)
    call(east,'arrivals/preview',dict(booking_id=b),403)
    call('patient', f'exam-bookings/{b}/confirm', dict(preview_id=p['preview_id'],
         expected_version=h['version'], request_id=key()))
    assert not any(row['booking_id']==b for row in call(east,'arrivals'))
    share(exam, True)
    return exam, b


def window(t):
    w = dict(booking_id=b1, begins=day+'T'+t+':00', capacity=1, request_id=key())
    result = call(east,'arrival-windows',w)
    assert call(east,'arrival-windows',w) == result
    return result['window_id']


def run(user, path, data):
    p = call(user,path+'/preview',data)
    body = dict(data,preview_id=p['preview_id'], expected_version=p['expected_version'],request_id=key())
    url = path if path=='arrivals' else path+'/'+data['action']
    assert call(user,url,dict(body,expected_version=99,request_id=key()),409)['code']=='VERSION_CONFLICT'
    receipt = call(user,url,body)
    assert call(user,url,body)==receipt
    assert call(user,'arrivals/results/'+body['request_id'])==receipt
    assert call(user,url,dict(body,reason='changed'),409)['code']=='REQUEST_CONFLICT'
    if data.get('action')=='reschedule':
        share(e1,False)
        call(user,url,body,403)
        call(user,'arrivals/results/'+body['request_id'],expected=403)
        share(e1,True)
    print('PASS',url,receipt)
    return receipt['business_id']


def stock():
    return legacy(),sql('select id,held,booked from qf_resource_slot order by id; select * from qf_resource_bundle order by id')


e1,b1 = book('AR-01','14')
e2,b2 = book('AR-02','15')
before = stock()
day = sql('select curdate()+interval 1 day')
early,first,second,last = [window(t) for t in ('10:30','13:00','13:30','15:00')]
assert call(east,'arrivals/preview',dict(booking_id=b1,window_id=early),409)['code']=='TIME_CONFLICT'
data = dict(booking_id=b1,window_id=first)
for name in ['desk','receiver_main','patient','patient2']:
    call(name,'arrivals/preview',data,403)
p = call(east,'arrivals/preview',data)
assert len(p['related'])==2 and p['window']['gap_minutes']==150
sql("update qf_appointment set status='CANCELLED' where schedule_id=101")
assert call(east,'arrivals',dict(data,preview_id=p['preview_id'],expected_version=p['expected_version'],
                                request_id=key()),409)['code']=='SOURCE_CHANGED'
sql("update qf_appointment set status='BOOKED' where schedule_id=101")
assert sql('select sum(assigned) from qf_arrival_window')=='0'
a = run(east,'arrivals',data)
assert call(east,'arrivals/preview',dict(booking_id=b2,window_id=first),409)['code']=='WINDOW_FULL'
path = f'arrivals/{a}'
run('patient',path,dict(action='request-change',reason='调整出行'))
a2 = run(east,path,dict(action='reschedule',reason='核对后改期',window_id=second))
assert call('patient',path)['status']=='RESCHEDULED'
path = f'arrivals/{a2}'
assert call('patient',path)['previous_id']==a
assert sql('select assigned from qf_arrival_window order by id').split()==['0','0','1','0']
assert call(east,path+'/preview',dict(action='check-in'),409)['code']=='STATE_CONFLICT'
assert call(east,path+'/preview',dict(action='no-show',reason='未报到'),409)['code']=='STATE_CONFLICT'
share(e1,False)
for name in [east,'receiver_main','patient2']:
    call(name,path,expected=403)
    assert 'AR-01' not in str(call(name,'arrivals'))
    assert 'AR-01' not in str(call(name,f'arrival-context/{appointment}'))
    assert call('patient',path)['arrival_no'] not in call(name,'arrivals/export')
share(e1,True)
print('PASS source invalidation, capacity, travel, early actions, change history, four scoped reads')
a3 = run(east,'arrivals',dict(booking_id=b2,window_id=last))
# Use isolated window clock fixtures only. No production time override or client clock.
sql(f"""update qf_arrival_window set begins=now()-interval 1 minute,ends=now()+interval 29 minute where id={second};
        update qf_arrival_window set begins=now()-interval 46 minute,ends=now()-interval 16 minute where id={last}""")
run(east,path,dict(action='check-in'))
assert call(east,path)['fulfilled']==1
assert call(east,path+'/preview',dict(action='check-in'),409)['code']=='STATE_CONFLICT'
assert call(east,f'arrivals/{a3}/preview',dict(action='no-show'),400)['code']=='INVALID_INPUT'
run(east,f'arrivals/{a3}',dict(action='no-show',reason='未在宽限期内报到'))
migrate()
assert stock()==before
assert sql("select count(*) from qf_coord_event where kind='ARRIVAL' and action='check-in'")=='1'
assert sql('select sum(allocated),sum(fulfilled) from qf_arrival_item where live=1')=='2\t1'
assert {x['status'] for x in call('patient','arrivals')}=={'ARRIVED','NO_SHOW'}
print('PASS partial fulfillment 1/2, replay and migration preserve appointment and confirmed inventory')

# Optional real Vue walk-through. Keep the browser and all HTTP requests on the isolated ports.
if os.getenv('QF_TEST_ARRIVAL_PAGE') == 'True':
    from playwright.sync_api import sync_playwright, expect

    _, b3 = book('AR-03', '11')
    url = 'http://127.0.0.1:35422/clinic/referrals'

    def login(browser, user):
        page = browser.new_page(viewport={'width': 1440, 'height': 920})
        page.set_default_timeout(15000)
        page.on('pageerror', lambda err: print(str(err)[:180]))
        page.goto(url)
        page.get_by_placeholder('账号', exact=True).fill(user)
        page.get_by_placeholder('密码', exact=True).fill('admin123')
        page.locator('.login-form button.el-button--primary').click()
        page.wait_for_url(url)
        expect(page.get_by_role('heading',name='跨院区服务协同')).to_be_visible()
        page.get_by_role('tab',name='到场办理').click()
        return page

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv('QF_CHROME',
            r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'),headless=True)
        page = login(browser,east)
        page.get_by_role('button', name='分配窗口',exact=True).click()
        page.get_by_role('button', name='新增半小时窗口').click()
        expect(page.locator('.el-dialog:visible .el-select__selected-item').filter(has_text='已分配 0/1')).to_be_visible()
        page.get_by_role('button',name='预览影响').click()
        page.get_by_role('button',name='确认分配窗口').click()
        expect(page.get_by_text('分配窗口成功',exact=False)).to_be_visible()
        ar = next(x for x in call('patient','arrivals') if x['booking_id']==b3)
        patient = login(browser,'patient')
        patient.get_by_role('button',name='申请改期').click()
        patient.get_by_placeholder('请填写办理原因，不记录诊断信息').fill('需调整报到窗口')
        patient.get_by_role('button',name='预览影响').click()
        patient.get_by_role('button',name='确认申请改期').click()
        expect(patient.get_by_text('申请改期成功',exact=False)).to_be_visible()
        page.reload()
        page.get_by_role('tab',name='到场办理').click()
        expect(page.get_by_text('接收岗处理改期',exact=True)).to_be_visible()
        print('PASS Edge receiver assignment, patient change request, reload',ar['arrival_no'])
        browser.close()
