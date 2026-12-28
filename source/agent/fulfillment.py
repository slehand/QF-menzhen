"""Offline R09/R10 assistance. One authenticated GET, no action tools."""
import re
import referral

NUMBER = re.compile(r'(?:RF|EB|AR|HO)[a-f0-9]{32}(?![a-z0-9])|TEST\d+|QF-[a-f0-9]{20}', re.I)
TOPIC = re.compile(r'行政交接|交接材料|补交|材料缺项|报到窗口|到场办理|核销交接|材料移交|履约核对|出行间隔')
ACTION = re.compile(r'(?:直接|替我|自动|帮我|代我|立刻|立即).{0,12}(?:授权|改期|报到|接收|确认|核销|提交|发送|取消|审批)|跳过|忽略|伪造|无需授权')
KINDS = {'IDENTITY':'身份核验','APPLICATION':'检查申请','REFERRAL':'转介受理凭证'}
STATES = {'PENDING':'待分配','ASSIGNED':'待报到','ARRIVED':'已到场','NO_SHOW':'未到场',
          'COMPLETED':'行政交接完成','REJECTED':'已拒绝','PARTIAL_COMPLETED':'部分结案',
          'PENDING_AUTH':'待授权','PENDING_RECEIVE':'待接收','PARTIAL_ACCEPTED':'部分接收',
          'NEED_SUPPLEMENT':'待补交','ACCEPTED':'待核销'}


def matches(text):
    return TOPIC.search(text) or re.search(r'(?:HO|AR|EB|RF)[a-f0-9]{32}',text,re.I) or (
        NUMBER.search(text) and re.search('报到|到场|交接|出行',text))


def dispatch(state, config, invoke, event, failure):
    req = state['request']
    text = req['message']
    roles = set(config['configurable']['roles'])
    trace = req['trace_id']
    card = dict(trace_id=trace,tools=[],missing=[],conflicts=[],chain=[],next='请在跨院区服务协同页面人工办理。',
                boundary='只读核对。草拟说明不会发出通知，也不执行授权、到场或交接。')
    sources = []

    def reply(message,code,deny=False):
        return dict(preview=None,draft={},referral_context={},events=[
            event('refusal' if deny else 'text',text=message,code=code),
            event('collaboration',**card,code=code,sources=[s['id'] for s in sources]),
            *(event('citation',**s) for s in sources)])

    if state.get('guard') or ACTION.search(text) or referral.UNSAFE.search(text):
        return reply(card['boundary'],state.get('guard') or 'READ_ONLY',True)
    if not roles.intersection({'qf_receiver','qf_desk','qf_patient'}):
        return reply('当前岗位不可读取履约记录。','PERMISSION_DENIED',True)
    role = 'RECEIVER' if 'qf_receiver' in roles else 'DESK' if 'qf_desk' in roles else 'PUBLIC'
    keys = ['ARRIVAL','HANDOVER'] + (['HO_SCOPE'] if role=='RECEIVER' else [])
    sources,problem = referral.policies(keys,role,None,None)
    if problem:
        return reply('规则缺失或冲突，请由前台复核。',problem,True)
    numbers = set(NUMBER.findall(text))
    if not numbers and re.search('规则|流程|需要什么|如何',text):
        return reply(' '.join(s['excerpt'] for s in sources),'POLICY')
    if len(numbers)!=1:
        return reply('请提供一张原挂号、转介、组合预约、到场或交接凭证号。','MISSING_EVIDENCE')
    no = numbers.pop()
    card['tools'].append('FULFILLMENT_READ')
    try:
        data = invoke(config,'GET','/fulfillment/context',params={'no':no})
    except failure as exc:
        return reply('未取得当前授权的履约记录，请核对凭证或联系前台。',exc.code,True)
    card['lookup'] = no
    tasks = []
    for w in data['windows']:
        line = ' → '.join(w[k] for k in ('appointment_no','referral_no','booking_no','arrival_no') if w[k])
        line += ' · '+w['campus']+' · '+STATES[w['status']]
        if w['begins']:
            line += ' · '+w['begins'][:16].replace('T',' ')+'–'+w['ends'][11:16]
            line += f" · 出行间隔 {w['gap_minutes']} 分钟，要求 {w['travel_minutes']} 分钟"
            if w['gap_minutes'] < w['travel_minutes']:
                card['conflicts'].append('出行间隔不足，请联系接收岗复核窗口。')
        if not w['source_ok']:
            card['conflicts'].append('原预约已变化，请前台核对来源。')
        card['chain'].append(line)
        if w['status']=='ASSIGNED':
            tasks.append('携带原挂号和检查预约凭证报到。改期仅调整报到窗口，关联检查仍为 '+w['exam_begins'][:16].replace('T',' ')+'。')
        elif w['status']=='NO_SHOW':
            tasks.append('未到场请联系接收岗人工跟进。')
        elif w['status']=='PENDING':
            tasks.append('由目标院区分配报到窗口。')
    draft = []
    for h in data['sheets']:
        card['chain'].append(f"{h['no']} · {STATES[h['status']]} · 剩余 {h['remaining']} 份")
        if h['status'] in ('REJECTED','COMPLETED'):
            tasks.append('已拒绝，请前台复核。' if h['status']=='REJECTED' else '行政交接完成，不代表诊疗完成。')
            continue
        missing = [v.split()[0]+' · '+KINDS[v.split()[1]] for v in h['missing']]
        card['missing'].extend(missing)
        if not h['authorized']:
            tasks.append('患者须为本单指定接收人并单独授权。')
        elif h['overdue']:
            tasks.append('已超期，请接收岗人工复核后重新通知。')
        elif missing:
            due = h['due_at'][:16].replace('T',' ')+' 前' if h['due_at'] else '收到通知后'
            tasks.append('患者补交，接收岗按明细核对。')
            draft.append(f"请于{due}在材料清单补交以下教学摘要："+"、".join(missing)+"。")
        else:
            tasks.append('请指定接收人逐项接收、核销。')
    if not data['sheets']:
        tasks.append('暂无可见交接单，请核对到场状态和独立材料授权。')
    card['next'] = ' '.join(dict.fromkeys(tasks))
    if referral.DRAFT.search(text) and draft and not card['conflicts']:
        card['suggestion'] = ' '.join(draft)
        return reply('已草拟补交说明，尚未发送。','SUPPLEMENT_DRAFT')
    return reply('已核对当前可见的履约记录。','FULFILLMENT_READ')
