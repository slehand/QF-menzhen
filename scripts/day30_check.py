"""Final walkthrough on the disposable Day 24 fixture, including real authenticated offline drafts."""
import json
import os
from pathlib import Path
from day24_check import chat, draft
from day21_check import act, appointment, call, legacy, migrate, opt, sql, submit
from regression import uuid

east = 'receiver_east'
paper = call('desk','referral-drafts/'+draft['draft_no'])
original = legacy()
assert paper['appointment_id']==appointment
plan = call('desk','referrals/preview',{k:paper[k] for k in ('appointment_id','service_id')})
rf = submit('desk','referrals',plan,uuid())
act('patient',rf,'confirm')
accepted = act(east,rf,'accept')
assert accepted['status']=='ACCEPTED'
proof = dict(db=opt.db,draft=draft['draft_no'],referral=accepted,bookings=[],arrivals=[])


def inventory():
    return sql('select sum(held),sum(booked) from qf_resource_slot').split()


def preview(exam, hour):
    slots = call('desk',f'exam-requests/{exam}/slots')
    ids = [s['id'] for s in slots if s['begins'][11:13]==hour]
    assert len(ids)==3
    p = call('desk','exam-bookings/preview',dict(exam_id=exam,slot_ids=ids))
    return dict(preview_id=p['preview_id'],expected_version=p['expected_version'],request_id=uuid()),ids


def confirm(exam, cmd, ids):
    held = call('desk','exam-bookings/hold',cmd)
    bid = held['business_id']
    receipt = call('patient',f'exam-bookings/{bid}/confirm',
                   dict(cmd,expected_version=held['version'],request_id=uuid()))
    assert receipt['status']=='CONFIRMED'
    path = f'exam-requests/{exam}'
    call('patient',path+'/share',dict(shared=True,expected_version=call('patient',path)['version'],request_id=uuid()))
    proof['bookings'].append(dict(exam=exam,slots=ids,receipt=receipt))
    return bid


def transact(actor, base, action=None, **fields):
    if action:
        fields['action']=action
    plan = call(actor,base+'/preview',fields)
    cmd = dict(fields,preview_id=plan['preview_id'],expected_version=plan['expected_version'],request_id=uuid())
    url = base if action in (None,'create') else base+'/'+action
    receipt = call(actor,url,cmd)
    assert call(actor,url,cmd)==receipt
    assert call(actor,base.split('/')[0]+'/results/'+cmd['request_id'])==receipt
    return receipt


a,b = [call('desk','exam-requests',dict(referral_id=rf['business_id'],request_id=uuid(),
        request_no=n,item_name=item))['business_id'] for n,item in
       [(paper['request_no'],paper['item_name']),('EX-030','教学检查 B')]]
first,slots = preview(a,'11')
second,same = preview(b,'11')
assert slots==same and inventory()==['0','0']
one = confirm(a,first,slots)
before = inventory()
failure = call('desk','exam-bookings/hold',second,409)['code']
assert failure=='RESOURCE_INCOMPLETE' and inventory()==before==['0','3']
assert sql(f'select count(*) from qf_resource_bundle where exam_id={b}')=='0'
proof['conflict'] = dict(slots=same,code=failure,before=before,after=inventory(),second_bundles=0)
two = confirm(b,*preview(b,'14'))
assert inventory()==['0','6']
day = sql('select curdate()+interval 1 day')
arrivals = []
for bid,hour in [(one,'11'),(two,'14')]:
    begins = day+'T'+hour+':00:00'
    wid = call(east,'arrival-windows',dict(booking_id=bid,begins=begins,capacity=1,request_id=uuid()))['window_id']
    aid = transact(east,'arrivals',booking_id=bid,window_id=wid)['business_id']
    path = f'arrivals/{aid}'
    row = call(east,path)
    assert row['appointment_no']=='TEST101' and row['referral_no']==rf['referral_no']
    # Only the disposable schedule moves. Use the real check-in endpoint and restore before cross-chain reads.
    sql(f'update qf_arrival_window set begins=now()-interval 2 minute,ends=now()+interval 28 minute where id={wid}')
    receipt = transact(east,path,'check-in')
    assert receipt['status']=='ARRIVED'
    sql(f"""update qf_arrival_window set begins='{row["begins"]}',ends='{row["ends"]}' where id={wid}""")
    arrivals.append(aid)
    proof['arrivals'].append(dict(booking=row['booking_no'],planned=begins,receipt=receipt))

sheet = transact('desk','handovers','create',arrival_ids=arrivals)
path = 'handovers/'+str(sheet['business_id'])
detail = call('patient',path)
items = [r['id'] for r in detail['items']]
assert len(items)==sheet['remaining']==6
transact('patient',path,'authorize',receiver_id=detail['receivers'][0]['id'])
transact(east,path,'notify')
card = chat(east,'草拟补交说明 '+sheet['handover_no'],'SUPPLEMENT_DRAFT')
assert len(card['missing'])==6 and call(east,path)['missing']==6
proof['assistant'] = dict(trace=card['trace_id'],sources=card['sources'],missing=6)
proof['batches'] = []
for selected,status in [(items[:3],'PARTIAL_COMPLETED'),(items[3:],'COMPLETED')]:
    transact('patient',path,'supplement',item_ids=selected)
    transact(east,path,'accept',item_ids=selected)
    receipt = transact(east,path,'confirm',item_ids=selected)
    assert receipt['status']==status
    proof['batches'].append(receipt)
assert receipt['remaining']==0 and receipt['completed']==6
migrate()
assert sql('select count(*),sum(settled) from qf_handover_source where live=1')=='6\t6'
assert legacy()==original and inventory()==['0','6']
assert all(call('patient',f'exam-bookings/{bid}')['status']=='CONFIRMED' for bid in (one,two))
assert call('patient',path)['status']=='COMPLETED'
old = next(r for r in call('patient','appointments/me') if r['id']==appointment)
assert old['number']=='TEST101' and old['status']=='BOOKED'
proof.update(original=old['number'],status=old['status'],original_delta=0,held=0,booked=6,settled=6)
(Path(os.environ['QF_AGENT_DATA'])/'day30.json').write_text(json.dumps(proof,ensure_ascii=False,indent=2),encoding='utf-8')
print('PASS Day30',opt.db,old['number'],failure,sheet['handover_no'],receipt['status'],inventory())
