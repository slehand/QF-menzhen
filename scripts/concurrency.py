"""Exercise MySQL stock and Java idempotency with 100 synchronized HTTP requests."""
import argparse
import json
import os
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

from regression import JAVA, ROOT, WEEK, cleanup, fixture_users, login, mysql, uuid


def parallel(size, fn, simultaneous=False):
    start = threading.Barrier(size) if simultaneous else None
    def worker(index):
        if start:
            start.wait(timeout=30)
        tick = time.perf_counter()
        result = fn(index)
        return result, 1000*(time.perf_counter()-tick)
    with ThreadPoolExecutor(max_workers=size if simultaneous else min(size,16)) as pool:
        return list(pool.map(worker,range(size)))


def inventory(schedule):
    capacity, left, active, cancelled, duplicates = mysql(f"""
      SELECT s.capacity,s.remaining,
       (SELECT COUNT(*) FROM qf_appointment a WHERE a.schedule_id=s.id AND a.status='BOOKED'),
       (SELECT COUNT(*) FROM qf_appointment a WHERE a.schedule_id=s.id AND a.status='CANCELLED'),
       (SELECT COUNT(*) FROM (SELECT patient_id FROM qf_appointment WHERE schedule_id={schedule}
        AND status='BOOKED' GROUP BY patient_id HAVING COUNT(*)>1) duplicate)
      FROM qf_schedule s WHERE s.id={schedule};
    """).split("\t")
    return dict(zip(("capacity","remaining","booked","cancelled","duplicates"),map(int,(capacity,left,active,cancelled,duplicates))))


def summarize(rows):
    times = sorted(ms for _,ms in rows)
    return {"requests":len(rows),"result_codes":dict(Counter(data["code"] for data,_ in rows)),
            "latency_ms":{"min":round(times[0],1),"p50":round(times[len(times)//2],1),
                          "p95":round(times[int(len(times)*0.95)-1],1),"max":round(times[-1],1)}}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--runs",type=int,default=2)
    parser.add_argument("--output",type=Path,default=ROOT/"deliverables/evidence/concurrency.json")
    args=parser.parse_args()
    supplied=os.getenv("QF_BRIDGE_SECRET")
    if not supplied:
        supplied=dict(line.split("=",1) for line in (ROOT/".runtime/secrets.env").read_text(encoding="ascii").splitlines())["QF_BRIDGE_SECRET"]
    usernames,stem=fixture_users(100,"qfct")
    outputs=[]
    schedule=None
    try:
        limits=httpx.Limits(max_connections=130,max_keepalive_connections=100)
        with httpx.Client(base_url=JAVA,trust_env=False,timeout=38,limits=limits) as client:
            actors=[value|{"X-Clinic-Bridge":supplied} for value,_ in parallel(100,lambda i:login(usernames[i],client))]
            def post(actor,path,body):
                resp=client.post("/clinic/appointments/"+path,headers=actor,json=body)
                data=resp.json()
                return {"code":"OK" if resp.is_success and "code" not in data else data.get("code",resp.status_code),
                        **{k:v for k,v in data.items() if k not in ("code",)}}
            for batch in range(args.runs):
                schedule=int(mysql(f"""
                  INSERT INTO qf_schedule (doctor_id,visit_date,begins,ends,capacity,remaining,fee)
                    VALUES (1,DATE_ADD('{WEEK}',INTERVAL {batch} DAY),'16:00','17:00',8,8,15);
                  SELECT LAST_INSERT_ID();
                """))
                before=inventory(schedule)
                sessions=[uuid() for _ in actors]
                previews=parallel(100,lambda i:post(actors[i],"preview",{"sessionId":sessions[i],"action":"CREATE","target":schedule}))
                if not all(p["code"]=="OK" for p,_ in previews):
                    raise RuntimeError(f"测试预览失败 {summarize(previews)}")
                after_preview=inventory(schedule)
                tokens=[{"sessionId":sid,"confirmation":p["confirmation"]} for sid,(p,_) in zip(sessions,previews)]
                attempts=parallel(100,lambda i:post(actors[i],"confirm",tokens[i]),True)
                after_create=inventory(schedule)
                winners=[i for i,(data,_) in enumerate(attempts) if data["code"]=="OK"]
                if not winners:
                    raise RuntimeError(f"所有确认失败 {summarize(attempts)}")
                chosen=winners[0]
                book=attempts[chosen][0]
                repeats=parallel(100,lambda _:post(actors[chosen],"confirm",tokens[chosen]),True)
                after_replay=inventory(schedule)
                cancel_preview=post(actors[chosen],"preview",{"sessionId":sessions[chosen],"action":"CANCEL","target":book["id"]})
                cancel={"sessionId":sessions[chosen],"confirmation":cancel_preview["confirmation"]}
                cancellations=parallel(100,lambda _:post(actors[chosen],"confirm",cancel),True)
                after_cancel=inventory(schedule)
                ok=(len(winners)==8 and before==after_preview and after_create==after_replay and
                    after_create=={"capacity":8,"remaining":0,"booked":8,"cancelled":0,"duplicates":0} and
                    after_cancel=={"capacity":8,"remaining":1,"booked":7,"cancelled":1,"duplicates":0} and
                    all(d["code"]=="OK" and d["number"]==book["number"] for d,_ in repeats) and
                    all(d["code"]=="OK" and d["status"]=="CANCELLED" and d["number"]==book["number"] for d,_ in cancellations) and
                    sum(d["code"]=="NO_CAPACITY" for d,_ in attempts)==92)
                outputs.append({"round":batch+1,"before":before,"after_preview":after_preview,"after_create":after_create,
                                "after_replay":after_replay,"after_cancel":after_cancel,"contention":summarize(attempts),
                                "replay":summarize(repeats),"cancellation":summarize(cancellations),"passed":ok})
                mysql(f"""
                  DELETE c FROM qf_confirmation c JOIN sys_user u ON u.user_id=c.patient_id WHERE u.user_name LIKE '{stem}%';
                  DELETE FROM qf_appointment WHERE schedule_id={schedule};
                  DELETE FROM qf_schedule WHERE id={schedule};
                """)
                schedule=None
        result={"generated":datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds"),
                "method":"HTTP 线程屏障，真实若依 JWT 与 MySQL，测试专用账户和时段", "rounds":outputs}
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
        print(json.dumps(result,ensure_ascii=False))
        return 0 if all(r["passed"] for r in outputs) else 1
    finally:
        cleanup(stem,schedule)


if __name__=="__main__":
    raise SystemExit(main())
