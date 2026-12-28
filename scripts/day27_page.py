"""Day 27 optional Edge walkthrough, using the isolated Web server."""
import os
from playwright.sync_api import sync_playwright, expect

URL = 'http://127.0.0.1:35422/clinic/referrals'


def login(browser, user):
    page = browser.new_page(viewport={'width': 1500, 'height': 960})
    page.set_default_timeout(15000)
    page.on('pageerror', lambda e: print('Browser error',str(e)[:200]))
    page.goto(URL)
    page.get_by_placeholder('账号', exact=True).fill(user)
    page.get_by_placeholder('密码', exact=True).fill('admin123')
    page.locator('.login-form button.el-button--primary').click()
    page.wait_for_url(URL)
    page.get_by_role('tab',name='材料与行政交接').click()
    return page


def open_sheet(page, number):
    page.get_by_placeholder('交接号 / 院区 / 经办人').fill(number)
    page.get_by_role('button',name='查看清单',exact=True).click()
    dialog = page.get_by_role('dialog',name='材料清单与行政交接')
    expect(dialog.get_by_text(number,exact=False)).to_be_visible()
    return dialog


def settle(page, number, op):
    dialog = open_sheet(page, number)
    dialog.get_by_role('button',name=op,exact=True).click()
    choices = dialog.locator('.el-checkbox-group .el-checkbox')
    expect(choices).to_have_count(3)
    for choice in choices.all():
        choice.click()
    dialog.get_by_role('button',name='预览交接').click()
    dialog.get_by_role('button',name='确认'+op).click()
    expect(page.get_by_text(op+'成功',exact=False)).to_be_visible()
    expect(dialog).not_to_be_visible()


def finish_in_browser(number):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv('QF_CHROME',
            r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'),headless=True)
        patient = login(browser,'patient')
        settle(patient, number,'补交材料')
        receiver = login(browser,'receiver_east')
        settle(receiver,number,'接收材料')
        settle(receiver,number,'核销交接')
        desk = login(browser,'desk')
        desk.reload()
        desk.get_by_role('tab',name='材料与行政交接').click()
        dialog = open_sheet(desk,number)
        expect(dialog.get_by_text('已核销 6/6',exact=False)).to_be_visible()
        expect(dialog.get_by_text('教学模拟身份',exact=False)).to_have_count(0)
        active = open_sheet(receiver,number)
        expect(active.get_by_text('教学模拟身份',exact=False).first).to_be_visible()
        patient.reload()
        patient.get_by_role('tab',name='材料与行政交接').click()
        consent = open_sheet(patient,number)
        consent.get_by_role('button',name='撤销授权',exact=True).click()
        consent.get_by_role('button',name='预览交接').click()
        consent.get_by_role('button',name='确认撤销授权').click()
        expect(patient.get_by_text('撤销授权成功',exact=False)).to_be_visible()
        expect(active).not_to_be_visible(timeout=10000)
        expect(receiver.get_by_text('教学模拟身份',exact=False)).to_have_count(0)
        print('PASS patient revocation clears open receiver dialog')
        browser.close()
        print('PASS Edge patient supplement, receiver acceptance and confirmation, desk reload 6/6')
