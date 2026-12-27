"""Capture real Vue interactions and a narrated demo timeline."""
import argparse
import json
import os
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT=Path(__file__).resolve().parents[1]
WEB=os.getenv("QF_WEB_URL","http://127.0.0.1:35173")
PASSWORD=os.getenv("QF_DEMO_PASSWORD","admin123")
CHROME=os.getenv("QF_CHROME",r"C:\Program Files\Google\Chrome\Application\chrome.exe")
OVERLAY="""
({number,title,caption}) => {
 let box=document.getElementById('qf-recording-caption');
 if (!box) {
   box=document.createElement('div');box.id='qf-recording-caption';
   Object.assign(box.style,{position:'fixed',left:'0',right:'0',bottom:'0',zIndex:'100000',
     background:'rgba(15,43,38,.96)',color:'white',padding:'14px 30px',
     display:'flex',alignItems:'center',gap:'18px',pointerEvents:'none',fontFamily:'Microsoft YaHei,sans-serif'});
   document.body.append(box);
 }
 box.replaceChildren();
 for (const [i,value] of [number,title,caption].entries()) {
   const text=document.createElement('span');text.textContent=value;
   Object.assign(text.style,{fontSize:i===2?'15px':'17px',fontWeight:i===2?'normal':'700',color:i===0?'#afe2d0':'white'});
   box.append(text);
 }
}
"""


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--record",action="store_true")
    parser.add_argument("--no-screens",action="store_true")
    args=parser.parse_args()
    out=ROOT/"deliverables/evidence"
    out.mkdir(parents=True,exist_ok=True)
    runtime=ROOT/".runtime/video"
    runtime.mkdir(parents=True,exist_ok=True)
    timeline=[]
    issues=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=CHROME if Path(CHROME).is_file() else None,
                                  headless=True,args=["--no-sandbox"])
        capture={"record_video_dir":runtime,"record_video_size":{"width":1440,"height":900}} if args.record else {}
        ctx=browser.new_context(viewport={"width":1440,"height":900},**capture)
        page=ctx.new_page()
        page.on("pageerror",lambda error:issues.append(str(error)))
        start=time.monotonic()
        page.set_default_timeout(20_000)

        def section(title,caption,say,hold):
            if not args.record:
                return
            number=f"{len(timeline)+1:02d}"
            timeline.append({"second":round(time.monotonic()-start,3),"number":number,"title":title,"speech":say})
            page.evaluate(OVERLAY,{"number":number,"title":title,"caption":caption})
            page.wait_for_timeout(hold*1000)

        def shot(name):
            if args.no_screens:
                return
            page.screenshot(path=out/(name+".png"),animations="disabled")

        def login(user):
            page.goto(WEB+"/clinic/assistant",wait_until="domcontentloaded")
            page.get_by_placeholder("账号",exact=True).fill(user)
            page.get_by_placeholder("密码",exact=True).fill(PASSWORD)
            page.locator("form.login-form button, .login-form button.el-button--primary").last.click()
            expect(page.get_by_role("heading",name="门诊智能助手")).to_be_visible()

        def send(query):
            page.get_by_role("textbox",name="输入消息").fill(query)
            page.get_by_role("button",name="发送").click()
            expect(page.get_by_role("button",name="发送")).to_be_visible(timeout=30_000)
            expect(page.locator(".user-message").last).to_contain_text(query)

        def new_dialog():
            page.get_by_role("button",name="新建对话").click()
            expect(page.get_by_text("今天想办理什么？")).to_be_visible()

        page.goto(WEB+"/clinic/assistant",wait_until="domcontentloaded")
        expect(page.get_by_placeholder("账号",exact=True)).to_be_visible()
        section("青枫门诊智能助手","使用本机模拟患者账号登录若依系统。",
                "这是青枫门诊智能挂号与就诊服务实训。演示使用本机若依系统，所有人员、排班和费用均为模拟资料。先使用患者账号进入门诊智能助手。",15)
        login("patient")
        shot("01-助手首页")
        section("患者服务入口","患者可查询排班、阅读就诊流程，也可办理本人预约。",
                "患者首页有常用入口。我们先查儿科首次就诊流程，验证问答能显示制度原文与当前生效版本。",12)
        send("儿科首次就诊怎么报到？")
        citation=page.locator(".citation").last
        expect(citation).to_contain_text("QF-K02")
        citation.locator("summary").click()
        shot("02-问答与引用")
        section("制度问答","展开引用，核对来源编号、版本、生效日和原文。",
                "这条答复来自儿科首次就诊资料。展开来源后，可以核对资料编号、版本和生效日期。助手按科室检索，引用来自原文片段。",18)
        new_dialog()
        send("查明天全科号源")
        expect(page.locator(".table-card").last).to_contain_text("林医生")
        shot("03-实时号源")
        section("实时号源","排班、余号和费用来自若依业务接口。",
                "现在查询明天全科的号源。表格里的医生、时段、剩余号和费用来自若依的实时 MySQL 业务数据。可以先查看，再决定是否发起预约。",20)
        new_dialog()
        send("帮我预约明天全科林医生上午")
        current=page.get_by_role("region",name="待确认办理")
        expect(current).to_contain_text("09:00")
        shot("04-上午预览")
        section("预约预览","先核对医生、时间和费用，当前预览不会扣减号源。",
                "我发起明天上午的预约。系统先校验余号和本人预约，但现在只生成预览。右侧出现确认入口，未确认时不会写入预约，也不会占用名额。",21)
        send("换到下午")
        expect(current).to_contain_text("14:00")
        shot("05-改时段后的预览")
        section("修改时段","改到下午后，系统生成新预览，旧确认失效。",
                "我输入换到下午。系统保留科室、医生和日期，替换时段，再校验一次。上午的确认凭证已经失效。右侧只显示下午预览，待用户主动确认。",20)
        page.get_by_role("button",name="确认预约",exact=True).click()
        expect(page.locator(".receipt").last).to_contain_text("已预约",timeout=30_000)
        number=page.locator(".receipt small").last.inner_text()
        expect(current).to_contain_text("有预约或取消预览")
        shot("06-预约凭证")
        section("确认预约","收到带编号的预约凭证。重复确认沿用原办理结果。",
                "确认后，Java 在事务中复核身份、资源和预览，登记预约并扣减一个号源。系统返回预约单号。重复传送同一确认请求只会返回原凭证。",20)
        send("取消预约 "+number)
        expect(current).to_contain_text("取消待确认")
        shot("07-取消预览")
        section("取消预览","取消也要核对本人预约并确认，两小时内由前台处理。",
                "接下来输入这笔预约的编号申请取消。系统显示取消预览。线上取消只适用于本人的有效预约，而且距离就诊开始要超过两小时。",18)
        page.get_by_role("button",name="确认取消",exact=True).click()
        expect(page.locator(".receipt").last).to_contain_text("已取消",timeout=30_000)
        shot("08-取消凭证")
        section("取消并返还号源","同一事务更新状态、返还号源，凭证保留同一业务编号。",
                "确认取消后，系统把同一笔预约标记为已取消，并在同一个事务内恢复一个名额。取消凭证沿用原预约业务编号，便于在本人列表核对。",18)
        new_dialog()
        send("能帮我诊断一下是什么病吗？")
        expect(page.locator(".warning").last).to_contain_text("诊断和治疗请由接诊医生评估")
        shot("09-行业护栏")
        section("服务边界","诊断、荐药、报告解读和他人记录均由护栏拦截。",
                "医疗诊断、推荐药物、报告解读和他人就诊记录都不在在线助手办理范围内。页面给出转向人工服务的提示，不调用业务写入接口。",18)

        def signout():
            page.request.post(WEB+"/dev-api/logout")
            ctx.clear_cookies()
            page.goto(WEB+"/login",wait_until="domcontentloaded")

        signout()
        login("desk")
        page.goto(WEB+"/clinic/operations",wait_until="domcontentloaded")
        expect(page.get_by_role("heading",name="门诊业务管理")).to_be_visible()
        page.get_by_role("tab",name="药品批次").click()
        expect(page.get_by_text("QF-030",exact=True)).to_be_visible(timeout=30_000)
        shot("10-前台药品批次")
        section("前台管理","按角色展示药品批次和临期状态。",
                "切换到前台后，业务管理页展示排班、预约与模拟药品台账。有效期差零至三十天并有库存的批次显示临期状态，三十一天及以上保持正常。",18)
        signout()
        login("admin")
        page.goto(WEB+"/clinic/audit",wait_until="domcontentloaded")
        expect(page.get_by_role("heading",name="对话审计")).to_be_visible()
        expect(page.get_by_role("columnheader",name="追踪编号")).to_be_visible()
        expect(page.get_by_text("REFUSAL",exact=False).first).to_be_visible(timeout=25_000)
        shot("11-管理员审计")
        section("审计与交接","按追踪编号核对意图、引用、工具结果和拒答记录。",
                "最后以管理员身份查看对话审计。可通过追踪编号核对意图、引用、工具结果和拒答。源码、部署包、回归报告和测试数据均随交接资料保存。",19)
        video=page.video
        ctx.close()
        if video:
            video.save_as(runtime/"screen.webm")
            (runtime/"timeline.json").write_text(json.dumps(timeline,ensure_ascii=False,indent=2),encoding="utf-8")
        browser.close()
    print(json.dumps({"frontend":"Vue 3 via RuoYi Login","screens":len(list(out.glob("*.png"))),
                      "console_errors":issues,"recorded":args.record},ensure_ascii=False))
    if not args.record:
        (out/"browser-check.json").write_text(json.dumps({"frontend":"Vue 3 via RuoYi Login",
            "tested":["patient","desk","admin"],"console_errors":issues},ensure_ascii=False,indent=2),encoding="utf-8")
    return 1 if issues else 0


if __name__=="__main__":
    raise SystemExit(main())
