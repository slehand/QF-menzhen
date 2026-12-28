"""Isolated Edge checks for the R11 screen and the offline SSE card."""
from day27_page import login, expect, sync_playwright, os


def walkthrough(number):
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv('QF_CHROME',
            r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'),headless=True)
        desk=login(browser,'desk')
        desk.get_by_role('tab',name='履约核对').click()
        expect(desk.get_by_role('button',name='跨院区接收率')).to_be_visible(timeout=10000)
        desk.get_by_role('button',name='保存核对快照').click()
        expect(desk.get_by_text('固定快照',exact=False)).to_be_visible(timeout=10000)
        desk.get_by_role('button',name='行政交接完成率').click()
        expect(desk.get_by_text(number,exact=True)).to_be_visible()
        patient=login(browser,'patient')
        expect(patient.get_by_role('tab',name='履约核对')).to_have_count(0)
        patient.goto('http://127.0.0.1:35422/clinic/assistant')
        field=patient.get_by_role('textbox',name='输入消息')
        field.fill('草拟补交说明 '+number)
        field.press('Enter')
        expect(patient.get_by_text('补交说明草稿 · 未发送',exact=True)).to_be_visible(timeout=15000)
        patient.reload()
        expect(patient.get_by_text('履约权限和进度可能变化',exact=False)).to_be_visible()
        expect(patient.get_by_text('补交说明草稿 · 未发送',exact=True)).to_have_count(0)
        browser.close()
        print('PASS Edge snapshot and drill, patient permissions, draft and safe history')
