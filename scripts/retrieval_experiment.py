"""Compare TF-IDF, hybrid reranking and hybrid reranking with department filtering."""
import json
import statistics
import sys
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"source/agent"))
from retrieval import INDEX, MODES

QUESTIONS=[
 ("首次就诊流程","全科","QF-K01",False),
 ("首次就诊流程","儿科","QF-K02",False),
 ("首次就诊流程","口腔科","QF-K03",False),
 ("挂号次数","通用","QF-K04",False),
 ("到院带什么","通用","QF-K05",False),
 ("预约提前多久取消","通用","QF-K06",False),
 ("营业时间","通用","QF-K07",False),
 ("发票","通用","QF-K08",False),
 ("药品存放台账","通用","QF-K09",True),
 ("隐私如何保护","通用","QF-K10",False),
 ("需要带哪些材料","儿科","QF-K11",False),
 ("几点开门","口腔科","QF-K12",False),
 ("复诊报到","全科","QF-K13",False),
 ("谁陪同","儿科","QF-K14",False),
 ("临期怎么算","通用","QF-K15",True),
 ("取消后重新预约","通用","QF-K16",False),
 ("旧版取消规则仍沿用吗","通用","QF-K06",False),
 ("挂号费用","全科","QF-K18",False)
]


def main():
    output={}
    k=3
    for mode in MODES:
        results=[]
        wall=[]
        for query,dept,expected,staff in QUESTIONS:
            ranking=[]
            times=[]
            for _ in range(30):
                start=time.perf_counter_ns()
                ranking=[d.metadata["id"] for score,d in INDEX.search(query,dept,staff,mode,k)]
                times.append((time.perf_counter_ns()-start)/1e6)
            position=ranking.index(expected)+1 if expected in ranking else 0
            score={0:0,1:3,2:2,3:1}[position]
            wall.extend(times)
            results.append({"query":query,"dept":dept,"expected":expected,"ranked":ranking,
                            "hit":int(bool(position)),"relevance":score,"median_ms":round(statistics.median(times),5)})
        output[mode]={"hits":sum(x["hit"] for x in results),"total":len(results),
                     "hit_rate":sum(x["hit"] for x in results)/len(results),
                     "average_relevance":round(statistics.mean(x["relevance"] for x in results),3),
                     "median_ms":round(statistics.median(wall),5),
                     "p95_ms":round(sorted(wall)[int(len(wall)*.95)-1],5),"rows":results}
    checks={
        "patient_cannot_retrieve_staff_ids":all(
            d.metadata["access"]=="public" for mode in MODES
            for _,d in INDEX.search("临期规则 库房药品存放",None,False,mode,18)),
        "expired_doc_excluded":all(
            d.metadata["id"]!="QF-K17" for mode in MODES
            for _,d in INDEX.search("旧版取消规则","通用",True,mode,18)),
        "unknown_question_kind":INDEX.answer("停车场能不能给新能源汽车充电")["kind"]
    }
    result={"top_k":k,"questions":len(QUESTIONS),"repeats_per_query":30,
            "relevance_rubric":{"rank_1":3,"rank_2":2,"rank_3":1,"miss":0},
            "source_count":len({d.metadata["id"] for d in INDEX.docs}),"chunks":len(INDEX.docs),
            "min_chars":min(len(d.page_content) for d in INDEX.docs),
            "max_chars":max(len(d.page_content) for d in INDEX.docs),
            "variants":output,"checks":checks}
    target=ROOT/"deliverables/evidence/retrieval.json"
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({k:{x:y for x,y in v.items() if x!="rows"} for k,v in output.items()},ensure_ascii=False))


if __name__=="__main__":
    main()
