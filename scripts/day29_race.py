"""One authorized receiver assigns 100 different confirmed bookings to the same last place."""
import requests
from concurrency import parallel, summarize
from exam_competitors import competitors
from day21_check import opt, tokens
from day26_check import call, east, key, sql, stock, window
from day27_check import campus, receiver


def race():
    wid = window('16:00')
    competitors(sql,campus)
    sql(f"""
    start transaction;
    insert into qf_referral_acceptance(referral_id,receiver_id,decision)
        select id,{receiver},'ACCEPTED' from qf_referral_request where id between 10001 and 10100;
    insert into qf_service_authorization(referral_id,patient_id,campus_id,scope)
        select id,patient_id,{campus},'REFERRAL' from qf_referral_request where id between 10001 and 10100;
    update qf_exam_request set shared=1 where id between 10001 and 10100;
    set @start=timestamp(curdate()+interval 1 day,'16:00:00');
    set @endtime=timestamp(curdate()+interval 1 day,'16:30:00');
    insert into qf_resource_slot(resource_id,begins,ends,capacity,booked)
        select id,@start,@endtime,100,100 from qf_exam_resource where campus_id={campus};
    insert into qf_exam_preview(id,exam_id,actor_id,exam_version,slot_snapshot,expires_at)
        select md5(id),id,203,1,json_array(),@start from qf_exam_request where id between 10001 and 10100;
    insert into qf_resource_bundle(id,booking_no,exam_id,preview_id,holder_id,begins,ends,expires_at,status,version,confirmed_at)
        select exam_id,concat('EB',id),exam_id,id,203,@start,@endtime,@start,'CONFIRMED',2,now()
        from qf_exam_preview where exam_id between 10001 and 10100;
    insert into qf_resource_bundle_item(bundle_id,slot_id,kind)
        select b.id,s.id,e.kind from qf_resource_bundle b join qf_resource_slot s on s.begins=b.begins
        join qf_exam_resource e on e.id=s.resource_id and e.campus_id={campus} where b.id between 10001 and 10100;
    commit;
    """)

    def inventory():
        return list(map(int,sql(f"""select capacity,assigned,
            (select count(*) from qf_arrival_record where window_id={wid}),
            (select count(*) from qf_arrival_item where bundle_id between 10001 and 10100),
            (select count(*) from qf_coord_event where kind='ARRIVAL')
            from qf_arrival_window where id={wid}""").split()))

    def plan(i):
        data = dict(booking_id=10001+i,window_id=wid)
        p = call(east,'arrivals/preview',data)
        return dict(data,request_id=key(),preview_id=p['preview_id'],expected_version=p['expected_version'])

    baseline = stock()
    before = inventory()
    assert before[:4]==[1,0,0,0]
    bodies = [p for p,_ in parallel(100,plan)]
    assert len({p['request_id'] for p in bodies})==len({p['preview_id'] for p in bodies})==100
    assert before==inventory()

    def assign(i):
        body = bodies[i]
        r = requests.post(opt.url+'/clinic/arrivals',json=body,headers=tokens[east],timeout=45)
        data = r.json()
        code = data.get('status') if r.status_code==200 else data.get('code')
        assert (r.status_code,code) in [(200,'ASSIGNED'),(409,'WINDOW_FULL')], (r.status_code,data)
        return dict(booking=body['booking_id'],request=body['request_id'],code=code,http=r.status_code)

    rows = parallel(100,assign,simultaneous=True)
    stats = summarize(rows)
    print('100 concurrent arrivals',stats)
    assert stats['result_codes']=={'ASSIGNED':1,'WINDOW_FULL':99}
    winner = next(i for i,(r,_) in enumerate(rows) if r['code']=='ASSIGNED')
    receipt = call(east,'arrivals/results/'+bodies[winner]['request_id'])
    assert call(east,'arrivals',bodies[winner])==receipt
    after = inventory()
    assert after==[1,1,1,1,before[-1]+1] and baseline==stock()
    assert call(east,'arrivals/'+str(receipt['business_id']))['booking_id']==10001+winner
    return dict(stats,window=wid,actor=east,columns=['capacity','assigned','records','items','events'],
                before=before,after=after,stock_delta=0,replay=receipt,
                samples=[dict(r,ms=round(t,2)) for r,t in rows])
