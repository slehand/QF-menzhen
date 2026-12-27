"""Exercise RuoYi sidebar navigation, role visibility, and log recovery in Chrome."""
import json
import os
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
WEB = os.getenv("QF_WEB_URL", "http://127.0.0.1:35173")
CHROME = Path(os.getenv("QF_CHROME", r"C:\Program Files\Google\Chrome\Application\chrome.exe"))
PASSWORD = os.getenv("QF_DEMO_PASSWORD", "admin123")


def use_login(page, user):
    page.goto(WEB + "/clinic/assistant")
    page.get_by_placeholder("账号", exact=True).fill(user)
    page.get_by_placeholder("密码", exact=True).fill(PASSWORD)
    page.locator(".login-form button.el-button--primary").click()
    expect(page.get_by_role("heading", name="门诊智能助手")).to_be_visible()
    return page.locator(".sidebar-container")


def click_route(page, side, label, path, get=None):
    if get:
        with page.expect_response(lambda response: urlsplit(response.url).path.endswith(get) and response.ok) as reply:
            side.get_by_text(label, exact=True).click()
        data = reply.value.json()
    else:
        side.get_by_text(label, exact=True).click()
        data = None
    expect(page).to_have_url(re.compile(re.escape(path) + r"$"))
    if get:
        assert not isinstance(data, dict) or data.get("code") == 200, get
    return data


def check_log_retry(page, api):
    pattern = re.compile(re.escape(api) + r"(?:\?.*)?$")
    with page.expect_event("requestfailed", lambda request: urlsplit(request.url).path.endswith(api)):
        page.route(pattern, lambda route: route.abort("failed"))
        page.get_by_role("button", name="搜索").click()
    expect(page.get_by_text("后端接口连接异常", exact=True).last).to_be_visible()
    expect(page.locator(".el-loading-mask")).to_have_count(0)
    page.unroute(pattern)
    with page.expect_response(lambda response: urlsplit(response.url).path.endswith(api) and response.ok) as reply:
        page.get_by_role("button", name="搜索").click()
    assert reply.value.json()["code"] == 200
    expect(page.locator(".el-loading-mask")).to_have_count(0)


def main():
    result = {"verified_at": datetime.now().astimezone().isoformat(timespec="seconds"), "site": WEB}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=str(CHROME) if CHROME.is_file() else None,
                                             args=["--no-sandbox"], headless=True)
        with browser.new_context(viewport={"width":1440,"height":900}) as context:
            page = context.new_page()
            page_errors = []
            page.on("pageerror", lambda error: page_errors.append(str(error)))
            side = use_login(page, "admin")
            schedules = click_route(page, side, "门诊业务管理", "/clinic/operations", "/clinic/management/schedules")
            expect(page.get_by_role("heading", name="门诊业务管理")).to_be_visible()
            expect(page.get_by_text("林医生", exact=True).first).to_be_visible()
            counts = {"医生排班": len(schedules)}
            for label, path in (("预约挂号","appointments"), ("药品批次","batches")):
                with page.expect_response(lambda reply: urlsplit(reply.url).path.endswith("/management/" + path)
                                          and reply.ok) as response:
                    page.get_by_role("tab", name=label).click()
                counts[label] = len(response.value.json())
                expect(page.locator(".el-loading-mask")).to_have_count(0)
            expect(page.get_by_text("QF-030", exact=True)).to_be_visible()
            result["业务管理"] = counts

            rows = click_route(page, side, "对话审计", "/clinic/audit", "/clinic/audit")
            assert isinstance(rows, list) and any(row["trace"] for row in rows)
            expect(page.get_by_role("columnheader", name="追踪编号")).to_be_visible()
            result["对话审计"] = len(rows)
            click_route(page, side, "门诊智能助手", "/clinic/assistant")
            expect(page.get_by_role("heading", name="门诊智能助手")).to_be_visible()
            result["门诊智能助手"] = True

            token = next(cookie["value"] for cookie in context.cookies() if cookie["name"] == "Admin-Token")
            headers = {"Authorization":"Bearer " + token}
            batches = WEB + "/prod-api/clinic/management/batches"
            lot = "QA-MENU-" + uuid4().hex[:10]
            create = context.request.post(batches, headers=headers, data={
                "lot":lot, "medicineId":1, "expires":(date.today()+timedelta(days=8)).isoformat(), "quantity":1})
            assert create.ok, create.status
            fixture = next(row for row in context.request.get(batches, headers=headers).json() if row["lot"] == lot)
            try:
                if not side.get_by_text("日志管理", exact=True).is_visible():
                    side.get_by_text("系统管理", exact=True).click()
                if not side.get_by_text("操作日志", exact=True).is_visible():
                    side.get_by_text("日志管理", exact=True).click()
                data = click_route(page, side, "操作日志", "/system/log/operlog", "/monitor/operlog/list")
                expect(page.get_by_text("药品批次", exact=True).first).to_be_visible()
                logged = next(row for row in data["rows"] if row["title"]=="药品批次" and row["requestMethod"]=="POST")
                assert not logged.get("operParam") and not logged.get("jsonResult")
                check_log_retry(page, "/monitor/operlog/list")
                result["操作日志"] = {"list":True, "clinic_write_logged":True, "failure_recovery":True}

                data = click_route(page, side, "登录日志", "/system/log/logininfor", "/monitor/logininfor/list")
                assert data["total"] > 0 and data["rows"]
                expect(page.get_by_text("admin", exact=True).first).to_be_visible()
                check_log_retry(page, "/monitor/logininfor/list")
                result["登录日志"] = {"list":True, "failure_recovery":True}

                old = context.request.get(WEB+"/dev-api/monitor/operlog/list", headers=headers)
                assert old.ok and old.json()["code"] == 200
                result["兼容旧开发接口"] = True
            finally:
                assert context.request.delete(f'{batches}/{fixture["id"]}', headers=headers).ok
            assert not page_errors, page_errors

        for user, allowed_ops in (("patient",False),("desk",True)):
            with browser.new_context() as context:
                page = context.new_page()
                side = use_login(page, user)
                expect(side.get_by_text("对话审计", exact=True)).to_have_count(0)
                if allowed_ops:
                    click_route(page, side, "门诊业务管理", "/clinic/operations", "/clinic/management/schedules")
                    expect(page.get_by_role("heading", name="门诊业务管理")).to_be_visible()
                else:
                    expect(side.get_by_text("门诊业务管理", exact=True)).to_have_count(0)
                result[user] = {"assistant":True,"operations":allowed_ops,"audit":False}
        browser.close()
    output = Path(os.getenv("QF_MENU_REPORT", ROOT/"deliverables/evidence/menu-log-check.json"))
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
