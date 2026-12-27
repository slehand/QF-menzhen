"""Isolated Week 5 walkthrough. Day 24 supplies the real SSE draft and logged-in roles."""
import json
import os
import requests
from day24_check import draft, chat
from day21_check import act, call, create, legacy, migrate, opt, service, sql, submit, tokens
from regression import uuid


def accept(source):
    preview = call('desk', 'referrals/preview', source)
    row = submit('desk', 'referrals', preview, uuid())
    act('patient', row, 'confirm')
    return act('receiver_east', row, 'accept')


def prepare(referral, number, item):
    body = dict(referral_id=referral['business_id'], request_no=number, item_name=item, request_id=uuid())
    exam = call('desk', 'exam-requests', body)['business_id']
    slots = call('desk', f'exam-requests/{exam}/slots')
    ids = [s['id'] for s in slots if s['remaining'] > 0][:3]
    preview = call('desk', 'exam-bookings/preview', dict(exam_id=exam, slot_ids=ids))
    return exam, ids, dict(preview_id=preview['preview_id'], expected_version=preview['expected_version'],
                           request_id=uuid())


def stock():
    return sql('select id,held,booked from qf_resource_slot order by id')


paper = call('desk', 'referral-drafts/'+draft['draft_no'])
ref = accept({key: paper[key] for key in ('appointment_id', 'service_id')})
exam, slots, command = prepare(ref, paper['request_no'], paper['item_name'])
proof = dict(db=opt.db, draft=draft['draft_no'], referral=ref, exam=exam, slots=slots, preview=stock())
hold = call('desk', 'exam-bookings/hold', command)
proof.update(hold=hold, held=stock())
assert sql('select sum(held),sum(booked) from qf_resource_slot') == '3\t0'
path = 'exam-bookings/'+str(hold['business_id'])
command.update(expected_version=hold['version'], request_id=uuid())
receipt = call('patient', path+'/confirm', command)
assert receipt['status'] == 'CONFIRMED' and receipt == call('patient', path+'/confirm', command)
assert sql('select sum(held),sum(booked) from qf_resource_slot') == '0\t3'
proof.update(confirmation=receipt, confirmed=stock())
login = requests.post(opt.url+'/login', json=dict(username='patient', password='admin123'), timeout=15)
tokens['patient'] = {'Authorization': 'Bearer '+login.json()['token']}
restored = next(r for r in call('patient', 'exam-bookings') if r['booking_no'] == receipt['booking_no'])
assert restored['status'] == 'CONFIRMED' and call('patient', path)['booking_no'] == receipt['booking_no']
print('PASS patient re-login and lookup by booking number', receipt['booking_no'])
for allowed in (True, False):
    url = f'exam-requests/{exam}'
    version = call('patient', url)['version']
    call('patient', url+'/share', dict(shared=allowed, expected_version=version, request_id=uuid()))
    user = 'receiver_east'
    call(user, path, expected=200 if allowed else 403)
    assert any(r['request_no']=='EX-001' for r in call(user, 'exam-bookings')) == allowed
    assert ('EX-001' in call(user, 'exam-bookings/export')) == allowed
    chat(user, '核对检查申请 EX-001', 'SCOPED_READ' if allowed else 'PERMISSION_DENIED')


def snapshot():
    return dict(original=legacy(), stock=stock(), booking=sql('select id,status,version from qf_resource_bundle'),
                items=sql('select bundle_id,slot_id from qf_resource_bundle_item order by slot_id'))


proof['before'] = snapshot()
other = create(25)
act('patient', other, 'confirm')
proof['rejection'] = act('receiver_east', other, 'reject', '教学窗口暂停')
assert proof['rejection']['status'] == 'REJECTED' and snapshot() == proof['before']
migrate()
proof['after_replay'] = snapshot()
assert proof['before'] == proof['after_replay']
print('PASS SSE draft to human referral, confirmed bundle, scoped Agent, rejection and replay')


def old_entry(action, target):
    session = uuid()
    tokens['patient']['X-Clinic-Bridge'] = os.environ['QF_BRIDGE_SECRET']
    try:
        preview = call('patient', 'appointments/preview', dict(sessionId=session, action=action, target=target))
        return call('patient', 'appointments/confirm', dict(sessionId=session, confirmation=preview['confirmation']))
    finally:
        del tokens['patient']['X-Clinic-Bridge']


def toggle(slot, active):
    version = int(sql(f'select version from qf_resource_slot where id={slot}'))
    result = requests.put(opt.url+f'/clinic/resource-slots/{slot}', headers=tokens['desk'],
                          json=dict(active=active, expected_version=version), timeout=10)
    assert result.json()['saved']


for order in ('cancel_first', 'hold_first'):
    capacity = sql('select remaining from qf_schedule where id=106')
    number = old_entry('CREATE', 106)['number']
    key = int(sql(f"select id from qf_appointment where number='{number}'"))
    if order == 'cancel_first':
        for batch, campus in [('fail', 'EAST'), ('retry', 'MAIN')]:
            sql(f"insert into qf_week5_import values ('{batch}',1,{key},201,'{campus}')")
            migrate()
        migrate()
        assert sql(f'select batch_no from qf_week5_source where appointment_id={key}') == 'retry'
        assert sql("select error_code from qf_week5_error where batch_no='fail'") == 'OUT_OF_SCOPE'
    accepted = accept(dict(appointment_id=key, service_id=service))
    _, ids, command = prepare(accepted, order, '教学检查 B')
    toggle(ids[0], False)
    before = stock()
    if order == 'cancel_first':
        old_entry('CANCEL', key)
    error = call('desk', 'exam-bookings/hold', command, 409)['code']
    assert error == ('SOURCE_CHANGED' if order == 'cancel_first' else 'RESOURCE_INCOMPLETE'), error
    if order == 'hold_first':
        old_entry('CANCEL', key)
    assert sql(f'select status from qf_appointment where id={key}') == 'CANCELLED'
    assert sql('select remaining from qf_schedule where id=106') == capacity
    assert before == stock() and sql('select count(*) from qf_resource_bundle') == '1'
    proof[order] = dict(number=number, disabled=ids[0], error=error, before=before, after=stock(),
                        remaining=capacity, status='CANCELLED')
    toggle(ids[0], True)
    print('PASS', order, number, error)
proof['batches'] = sql('select batch_no,source_count,success_count,failed_count from qf_week5_migration order by batch_no')
proof['errors'] = sql('select batch_no,line_no,appointment_id,error_code from qf_week5_error order by batch_no,line_no')
print('EVIDENCE', json.dumps(proof))
