"""Independent fixture check. The test is the sole writer, paused between freeze and source reads."""
import csv
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP


def reconcile(sql, snapshot, out):
    cut = datetime.fromisoformat(snapshot['as_of'])
    # Read primary facts instead of the report's inclusion and success flags.
    queries = {
        'referral': """select referral_no,status,coalesce(confirmed_at,created_at),
              if(confirmed_at is null,'UNSUBMITTED','SUBMITTED'),
              coalesce((select decision from qf_referral_acceptance where referral_id=r.id),'-')
              from qf_referral_request r""",
        'exam': """select x.request_no,coalesce(b.status,'REQUESTED'),x.created_at,
              if(b.confirmed_at is null,'-',b.booking_no),
              coalesce((select group_concat(distinct e.kind order by e.kind)
                from qf_resource_bundle_item bi join qf_resource_slot s on bi.slot_id=s.id
                join qf_exam_resource e on e.id=s.resource_id where bi.bundle_id=b.id and s.booked>0),'-')
              from qf_exam_request x left join qf_resource_bundle b on x.id=b.exam_id
              and not exists(select 1 from qf_resource_bundle newer where newer.exam_id=x.id and newer.id>b.id)""",
        'arrival': """select a.arrival_no,a.status,w.begins,date_add(w.ends,interval a.grace_minutes minute),
              i.fulfilled from qf_arrival_record a join qf_arrival_window w on w.id=a.window_id
              join qf_arrival_item i on i.arrival_id=a.id""",
        'handover': """select h.handover_no,h.status,h.created_at,count(*),count(m.confirmed_at)
              from qf_service_handover h join qf_material_item m on m.handover_id=h.id group by h.id"""
    }
    rows=[]
    for kind,query in queries.items():
        for line in sql(query).splitlines():
            no,status,t,a,b=line.split('\t')
            if not snapshot['from']<=t[:10]<=snapshot['to'] or datetime.fromisoformat(t)>cut:
                continue
            include=True
            if kind=='referral':
                include=a=='SUBMITTED' and status!='WITHDRAWN'
                success=b=='ACCEPTED'
            elif kind=='exam':
                success=a!='-' and b=='EQUIPMENT,ROOM,STAFF'
            elif kind=='arrival':
                include=status!='RESCHEDULED' and datetime.fromisoformat(a)<=cut
                success=b=='1'
            else:
                success=a==b and int(a)>0
            rows.append((kind,no,status,t,a,b,int(include),int(include and success)))
    with (out/'source-check.csv').open('w',encoding='utf-8-sig',newline='') as f:
        csv.writer(f).writerows([('类别','编号','状态','归属时间','依据一','依据二','分母','分子'),*rows])
    expected={(k,n):(s,t,i,y) for k,n,s,t,_,_,i,y in rows}
    actual={(r['metric'],r['no']):(r['status'],r['occurred'][:19].replace('T',' '),r['included'],r['success'])
            for r in snapshot['details']}
    assert len(rows)==len(expected)==len(snapshot['details']) and expected==actual, (expected.items() ^ actual.items())
    for metric in snapshot['metrics']:
        subset=[r for r in rows if r[0]==metric['key']]
        den=sum(r[-2] for r in subset)
        num=sum(r[-1] for r in subset)
        rejected=sum(r[2]=='REJECTED' and r[-2] for r in subset)
        pct=float((Decimal(100*num)/den).quantize(Decimal('.01'),ROUND_HALF_UP)) if den else None
        assert [num,den,len(subset)-den,rejected,pct]==[metric[k] for k in
                ['numerator','denominator','excluded','rejected','percent']],metric
    print('PASS independent SQL facts and all four metrics',len(rows))
