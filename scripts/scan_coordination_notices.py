"""Scan due local notice tasks and read the audited outcomes with an operator login."""
import argparse
import getpass
import json
import os
import httpx

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--java-url",default=os.getenv("QF_JAVA_URL","http://127.0.0.1:38080"))
    parser.add_argument("--user",default="desk")
    parser.add_argument("--date",help="Business date in YYYY-MM-DD")
    args=parser.parse_args()
    password=os.getenv("QF_DEMO_PASSWORD") or getpass.getpass("Operator password: ")
    with httpx.Client(base_url=args.java_url,timeout=30,trust_env=False) as client:
        login=client.post("/login",json={"username":args.user,"password":password}).json()
        if not login.get("token"):
            raise SystemExit(login.get("msg","Login failed"))
        headers={"Authorization":"Bearer "+login["token"]}
        response=client.post("/clinic/operations-v4/scan-notices",headers=headers)
        result=response.json()
        if response.is_error or result.get("code") not in (None,200):
            raise SystemExit(result.get("message",result.get("msg","Scan failed")))
        report=client.get("/clinic/operations-v4",params={"date":args.date} if args.date else None,headers=headers)
        report.raise_for_status()
        print(json.dumps(report.json().get("notices",[]),ensure_ascii=False,indent=2))

if __name__=="__main__":
    main()
