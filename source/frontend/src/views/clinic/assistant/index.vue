<template>
  <div class="clinic-shell">
    <header class="hero">
      <div class="hero-copy">
        <div class="hero-mark" aria-hidden="true"><span>✚</span></div>
        <div><p class="clinic-name">青枫门诊</p><h1>门诊智能助手</h1></div>
      </div>
      <button type="button" class="quiet" :disabled="busy" @click="reset">＋ 新建对话</button>
    </header>
    <div class="grid">
      <section class="conversation" aria-label="门诊对话">
        <div class="conversation-head"><strong>服务对话</strong><span><i></i> 在线</span></div>
        <div ref="scroller" class="messages" aria-live="polite" :aria-busy="busy">
          <div v-if="!turns.length" class="welcome">
            <div class="welcome-icon" aria-hidden="true">✚</div>
            <h2>今天想办理什么？</h2>
            <p>查询排班、查看就诊流程，或办理你的预约。</p>
            <div class="suggestions">
              <button v-for="item in suggestions" :key="item.label" type="button" @click="send(item.text)">
                <span aria-hidden="true">{{ item.icon }}</span><span>{{ item.label }}</span><span aria-hidden="true">↗</span>
              </button>
            </div>
          </div>
          <article v-for="turn in turns" :key="turn.id" class="turn">
            <p class="user-message">{{ turn.message }}</p>
            <div class="assistant-message">
              <div class="assistant-badge" aria-hidden="true">✚</div>
              <div class="answer">
                <p v-if="turn.partial && !turn.events.some(item => item.type === 'text')" class="response">{{ turn.partial }}</p>
                <p v-if="busy && !turn.events.length && !turn.partial && turn.id === turns.at(-1)?.id" class="wait">正在查询…</p>
                <template v-for="(item, n) in turn.events" :key="n">
                  <div v-if="item.type === 'text'">
                    <small v-if="item.data.provider === 'deepseek'" class="answer-provider">DeepSeek 生成的回答</small>
                    <p class="response">{{ item.data.text }}</p>
                  </div>
                  <p v-else-if="['error','refusal'].includes(item.type)" class="warning">{{ item.data.text }}</p>
                  <details v-else-if="item.type === 'citation'" class="citation">
                    <summary>{{ item.data.title }} <span>{{ item.data.id }}</span></summary>
                    <p>{{ item.data.excerpt }}</p>
                    <small>{{ item.data.source }} · 版本 {{ item.data.version }} · 生效 {{ item.data.effective_date }}</small>
                  </details>
                  <div v-else-if="item.type === 'query'" class="table-card">
                    <strong>{{ item.data.label }}</strong>
                    <div v-if="item.data.rows.length" class="table-scroll">
                      <table><thead><tr><th v-for="col in columns[item.data.table]" :key="col[0]">{{ col[1] }}</th></tr></thead>
                        <tbody><tr v-for="row in item.data.rows" :key="row.id">
                          <td v-for="col in columns[item.data.table]" :key="col[0]">{{ display(row, col[0]) }}</td>
                        </tr></tbody>
                      </table>
                    </div>
                    <p v-else>当前没有记录。</p>
                  </div>
                  <div v-else-if="item.type === 'preview'" class="action-card">
                    <div class="card-heading"><strong>{{ item.data.action === 'REBOOK' ? '改约预览' : item.data.action === 'CREATE' ? '预约预览' : '取消预览' }}</strong>
                      <span>{{ pending?.expiresAt === item.data.expiresAt && pending?.start === item.data.start ? '待确认' : '已生成' }}</span></div>
                    <p>{{ item.data.department }} · {{ item.data.doctor }}</p>
                    <p>{{ slot(item.data) }} · {{ item.data.quantity }} 人 · ￥{{ Number(item.data.fee).toFixed(2) }}</p>
                    <small v-if="item.data.number">{{ item.data.number }}</small>
                  </div>
                  <div v-else-if="item.type === 'collaboration'" class="action-card">
                    <strong>{{ item.data.draft_no ? '转介草稿 · 未提交' : '跨院区协作核对' }}</strong>
                    <p v-for="line in item.data.chain" :key="line">{{line}}</p>
                    <p v-if="item.data.suggestion"><strong>补交说明草稿 · 未发送</strong><br>{{item.data.suggestion}}</p>
                    <p v-if="item.data.draft_no">{{ item.data.draft_no }}<br>{{item.data.reason}}</p>
                    <template v-if="item.data.source">
                      <p>原挂号 {{item.data.source.appointment_no}} · {{item.data.source.visit}}</p>
                      <p>申请 {{item.data.source.request_no}} · {{item.data.source.item_name}}</p>
                      <p>{{item.data.source.campus}} · {{item.data.source.service}} v{{item.data.source.service_version}}</p>
                      <p>{{item.data.source.conditions}}</p>
                      <p v-if="item.data.source.desired">意向 {{item.data.source.desired.replace('T',' ')}} · 完整组合时段 {{item.data.source.complete_windows}} 个</p>
                    </template>
                    <p v-for="issue in item.data.missing" :key="issue" class="warning">待补充 · {{issue}}</p>
                    <p v-for="issue in item.data.conflicts" :key="issue" class="warning">待复核 · {{issue}}</p>
                    <p>{{item.data.next}}</p>
                    <small>{{item.data.boundary}}<br>追踪号 {{item.data.trace_id}}</small>
                    <router-link v-if="item.data.draft_no && user.roles.includes('qf_desk')" class="link"
                      :to="{path:'/clinic/referrals',query:{draft:item.data.draft_no}}">前往前台核对草稿</router-link>
                  </div>
                  <div v-else-if="item.type === 'coord_status'" class="action-card">
                    <strong>处置单 {{ item.data.business_id }} · {{ coordinationLabel(item.data.status) }}</strong>
                    <p v-if="item.data.task_id">人工待办号 {{ item.data.task_id }}</p>
                    <p v-if="item.data.new_number">新凭证 {{ item.data.new_number }}</p>
                    <p v-if="item.data.trace_id">追踪编号 {{ item.data.trace_id }}</p>
                    <small v-for="entry in item.data.timeline || []" :key="entry.event_id">{{ entry.action }} · {{ entry.created_at }} · {{ entry.event_id }}</small>
                  </div>
                  <div v-else-if="item.type === 'receipt'" class="action-card receipt">
                    <div class="card-heading"><strong>办理凭证</strong><span>{{ display(item.data,'status') }}</span></div>
                    <p>{{ item.data.department }} · {{ item.data.doctor }}</p>
                    <p>{{ slot(item.data) }}</p><small>{{ item.data.number }}</small>
                  </div>
                </template>
              </div>
            </div>
          </article>
        </div>
        <div class="composer">
          <p v-if="notice" class="warning" role="alert">{{ notice }}
            <button v-if="retryBody" type="button" class="link" :disabled="busy" @click="retry">重试本轮</button>
          </p>
          <form @submit.prevent="send(input)">
            <input v-model="input" aria-label="输入消息" maxlength="400" placeholder="例如：查明天全科的排班" />
            <button v-if="busy" type="button" class="submit stop" @click="controller?.abort()">停止接收</button>
            <button v-else type="submit" class="submit" :disabled="!input.trim()">发送 <span aria-hidden="true">↗</span></button>
          </form>
          <label class="online-choice">
            <input v-model="shareWithDeepSeek" type="checkbox" :disabled="busy" />
            <span><strong>DeepSeek 通用问答</strong> · 开启后，通用问题会发给 DeepSeek。请勿输入个人资料。</span>
          </label>
        </div>
      </section>
      <aside class="sidebar">
        <section class="side-card" aria-label="待确认办理">
          <h2>当前办理</h2>
          <template v-if="pending">
            <div class="pending-label">{{ pending.action === 'REBOOK' ? '改约待确认' : pending.action === 'CREATE' ? '预约待确认' : '取消待确认' }}</div>
            <strong>{{ pending.department }} · {{ pending.doctor }}</strong>
            <p>{{ slot(pending) }}</p>
            <p v-if="pending.action === 'REBOOK'">原 {{ slot(pending.before) }} · ¥{{ pending.before.fee }} → 新 ¥{{ pending.after.fee }}</p>
            <p v-if="pending.rule_version">规则 {{ pending.rule_version }}</p>
            <p class="deadline">有效至 {{ new Date(pending.expiresAt).toLocaleTimeString('zh-CN', { hour12: false, timeZone: 'Asia/Shanghai' }) }}</p>
            <div class="side-buttons">
              <button type="button" class="submit" :disabled="busy" @click="act('confirm')">{{ pending.action === 'REBOOK' ? '确认改约' : pending.action === 'CREATE' ? '确认预约' : '确认取消' }}</button>
              <button type="button" class="quiet" :disabled="busy" @click="act('dismiss')">放弃</button>
            </div>
          </template>
          <p v-else>有预约或取消预览时，可在这里核对并确认。</p>
        </section>
        <section class="side-card reference"><h2>办理须知</h2>
          <p>本人预约需登录并确认。就诊开始前两小时内，请联系前台办理取消。</p>
          <p>诊断、用药与检查报告请咨询接诊医生。</p>
        </section>
      </aside>
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { clinicRequest, streamTurn } from '@/api/clinic'
import useUserStore from '@/store/modules/user'

const user = useUserStore()
const storageKey = computed(() => 'qf-clinic-session:' + user.id)
const newId = () => crypto.randomUUID()
const sid = ref(sessionStorage.getItem(storageKey.value) || newId())
const scroller = ref(null)
const turns = ref([])
const pending = ref(null)
const coordinationLabel = value => ({WAIT_CONTACT:'待联系', WAIT_CONFIRM:'待确认', MANUAL_PENDING:'待人工复核',
  REBOOKED:'改约成功', MANUAL_CLOSED:'人工结案'})[value] || value
const input = ref('')
const shareWithDeepSeek = ref(false)
const notice = ref('')
const retryBody = ref(null)
const busy = ref(false)
let controller

const options = [
  { label: '跨院区转介', text: '跨院区转介需要什么材料？', icon: '↗' },
  { label: '查全科号源', text: '查明天全科号源', icon: '▦' },
  { label: '儿科就诊流程', text: '儿科首次就诊怎么报到？', icon: '◎' },
  { label: '查看本人预约', text: '查看我的预约', icon: '▤', role: 'qf_patient' },
  { label: '发起预约', text: '帮我预约明天全科林医生上午', icon: '⊕', role: 'qf_patient' },
  { label: '查询药品临期', text: '查药品临期清单', icon: '▤', role: 'qf_desk' }
]
const suggestions = computed(() => options.filter(x => !x.role || user.roles.includes(x.role) ||
  (x.role === 'qf_desk' && user.roles.includes('admin'))))

const columns = {
  coord_cases: [['id','处置单'],['old_number','原预约'],['department','科室'],['status','阶段']],
  coord_slots: [['id','场次编号'],['doctor','医生'],['date','日期'],['start','开始'],['remaining','余号'],['fee','挂号费']],
  schedules: [['department','科室'],['doctor','医生'],['slot','时段'],['remaining','余号'],['fee','挂号费']],
  appointments: [['number','凭证号'],['department','科室'],['doctor','医生'],['slot','时段'],['status','状态']],
  batches: [['medicine','模拟物资'],['lot','批次'],['expires','有效期'],['days','剩余天数'],['quantity','库存']]
}
const statuses = { BOOKED:'已预约', CANCELLED:'已取消' }
function slot(row) { return [row.date, row.start && (row.start + '–' + row.end)].filter(Boolean).join(' ') }
function display(row, key) {
  if (key === 'slot') return slot(row)
  if (key === 'status') return statuses[row[key]] || row[key]
  if (key === 'fee') return '￥' + Number(row[key]).toFixed(2)
  return row[key]
}
async function scrollEnd() {
  await nextTick()
  if (scroller.value) scroller.value.scrollTop = scroller.value.scrollHeight
}
async function loadHistory() {
  const selected = sid.value
  try {
    const data = await (await clinicRequest('/sessions/' + selected)).json()
    if (sid.value !== selected) return
    turns.value = (data.turns || []).map(t => ({ id: t.requestId, message: t.message, events: t.events, partial: '' }))
    pending.value = data.pending
    scrollEnd()
  } catch (error) { if (sid.value === selected) notice.value = error.message }
}
function send(message) {
  const text = message.trim()
  if (!text || busy.value) return
  input.value = ''
  return submit({ sessionId: sid.value, requestId: newId(), action: 'message', message: text,
    ...(shareWithDeepSeek.value ? { shareWithDeepSeek: true } : {}) })
}
function retry() {
  if (!retryBody.value) return
  const body = { ...retryBody.value }
  if (!shareWithDeepSeek.value) delete body.shareWithDeepSeek
  return submit(body)
}
function act(action) {
  if (!pending.value || busy.value) return
  return submit({ sessionId: sid.value, requestId: newId(), action, confirmation: pending.value.confirmation })
}
async function submit(body) {
  if (busy.value) return
  notice.value = ''
  retryBody.value = null
  sessionStorage.setItem(storageKey.value, sid.value)
  busy.value = true
  const value = { id: body.requestId, message: body.message || (body.action === 'confirm' ? '确认办理' : '放弃办理'),
    events: [], partial: '' }
  turns.value = turns.value.filter(t => t.id !== value.id).concat(value)
  const turn = turns.value.at(-1)
  controller = new AbortController()
  try {
    await streamTurn(body, item => {
      if (item.type === 'delta') turn.partial += item.data.text
      else if (item.type !== 'done' && item.type !== 'meta') turn.events.push(item)
      if (item.type === 'preview') pending.value = item.data
      if (item.type === 'receipt') pending.value = null
      scrollEnd()
    }, controller.signal)
    if (turn.events.some(e=>e.data.lookup)) {
      pending.value=null
      turn.partial=''
    } else await loadHistory()
  } catch (error) {
    retryBody.value = body
    notice.value = error.name === 'AbortError' ? '已停止接收。可重试本轮以查看原请求结果。' : error.message
  } finally {
    busy.value = false
    controller = null
  }
}
function reset() {
  sid.value = newId()
  shareWithDeepSeek.value = false
  turns.value = []
  pending.value = null
  retryBody.value = null
  notice.value = ''
  sessionStorage.setItem(storageKey.value, sid.value)
}
onMounted(loadHistory)
let checking=false
const recheck=setInterval(async()=>{
  if (busy.value || checking || !user.roles.includes('qf_receiver')) return
  checking=true
  try {
    for (const turn of turns.value) {
      const card=turn.events.find(e=>e.data.lookup)?.data
      if (!card) continue
      try {
        const reply=await clinicRequest('/fulfillment/context?no='+encodeURIComponent(card.lookup))
        const current=await reply.json()
        const numbers=current.sheets.map(h=>h.no)
        if (card.chain.some(line=>line.startsWith('HO') && !numbers.includes(line.split(' ')[0]))) throw new Error()
      } catch {
        turn.events=[{type:'text',data:{text:'当前授权或可见范围变化，请重新核对。'}}]
      }
    }
  } finally { checking=false }
},3000)
onBeforeUnmount(() => { clearInterval(recheck); controller?.abort() })
</script>

<style scoped>
.clinic-shell{--ink:#172d2a;--text:#46605b;--muted:#55716a;--line:#e0eae6;--teal:#176354;background:#f3f7f5;color:var(--ink);min-height:calc(100vh - 84px);padding:30px clamp(18px,4vw,64px) 38px;font-family:"Microsoft YaHei","PingFang SC",sans-serif}
.hero,.grid{max-width:1330px;margin:auto}.hero{display:flex;justify-content:space-between;align-items:center;gap:15px;margin-bottom:26px}.hero-copy{display:flex;align-items:center;gap:16px}.hero-mark,.welcome-icon,.assistant-badge{display:grid;place-items:center;background:#dfede7;color:var(--teal);font-weight:700;border-radius:13px}.hero-mark{width:52px;height:52px;font-size:22px}.clinic-name{margin:0 0 5px;color:var(--teal);font-size:13px;font-weight:700;letter-spacing:2px}.hero h1{font-size:27px;letter-spacing:.3px;margin:0}.grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(220px,270px);gap:20px}.conversation,.side-card{border:1px solid var(--line);border-radius:16px;background:#fff}.conversation{display:flex;min-height:610px;height:calc(100vh - 220px);max-height:900px;flex-direction:column;overflow:hidden}.conversation-head{display:flex;justify-content:space-between;align-items:center;padding:20px 24px;border-bottom:1px solid var(--line);font-size:14px}.conversation-head span{display:flex;align-items:center;gap:7px;color:var(--teal);font-size:12px}.conversation-head i{width:7px;height:7px;border-radius:50%;background:#3b957c}.messages{flex:1;overflow:auto;padding:24px;scrollbar-width:thin}.welcome{max-width:520px;margin:34px auto 0;text-align:center}.welcome-icon{width:56px;height:56px;margin:0 auto 15px;font-size:22px}.welcome h2{margin:0 0 10px;font-size:25px}.welcome p,.side-card p{line-height:1.75;color:var(--text);margin:0 0 14px;font-size:13px}.suggestions{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:25px auto;max-width:440px}.suggestions button,.quiet{border:1px solid var(--line);background:#fff;border-radius:9px;color:var(--ink);padding:10px 12px;cursor:pointer}.suggestions button{display:flex;gap:10px;align-items:center;text-align:left}.suggestions button span:first-child{color:var(--teal);font-size:16px}.suggestions button span:last-child{margin-left:auto;color:var(--muted)}.quiet:hover,.suggestions button:hover{background:#edf6f2;border-color:#8db8ab}.turn{margin-bottom:22px}.user-message{max-width:87%;width:fit-content;margin:0 0 15px auto;background:#e7f3ed;border-radius:14px 14px 4px 14px;padding:10px 13px;line-height:1.6;overflow-wrap:anywhere}.assistant-message{display:flex;align-items:flex-start;gap:10px}.assistant-badge{width:28px;height:28px;border-radius:8px;flex:none;font-size:12px}.answer{min-width:0;flex:1}.response,.wait{margin:2px 0 9px;line-height:1.75;font-size:14px}.wait{color:var(--muted)}.warning{border:1px solid #f0daca;background:#fff8ee;color:#774e26;padding:8px 11px;border-radius:8px;font-size:13px;line-height:1.65;margin:3px 0 9px}.citation,.table-card,.action-card{border:1px solid var(--line);border-radius:10px;padding:11px 13px;margin:7px 0;font-size:13px;max-width:780px}.citation summary{color:var(--teal);cursor:pointer}.citation summary span{margin-left:8px;color:var(--muted);font-size:11px}.citation p,.action-card p{margin:7px 0;line-height:1.55}.citation small,.action-card small,.deadline{display:block;color:var(--muted);overflow-wrap:anywhere}.table-scroll{overflow:auto;margin-top:8px}.table-scroll table{width:100%;border-collapse:collapse;text-align:left;white-space:nowrap;font-size:12px}.table-scroll th,.table-scroll td{padding:8px;border-bottom:1px solid var(--line)}.table-scroll th{background:#f2f7f4;color:var(--text)}.action-card{background:#f7fbf9;border-color:#c8ded5}.receipt{background:#eff8f3}.card-heading{display:flex;justify-content:space-between;gap:8px;color:var(--teal)}.card-heading span{font-size:11px}.composer{border-top:1px solid var(--line);padding:15px 20px}.composer form{display:flex;gap:10px}.composer input{flex:1;min-width:0;border:1px solid var(--line);border-radius:9px;padding:11px 12px;font-size:14px;color:var(--ink)}.submit{padding:9px 14px;background:var(--teal);color:white;border:1px solid var(--teal);border-radius:9px;white-space:nowrap;cursor:pointer}.submit:hover{background:#0c4f42}.submit:disabled,.quiet:disabled{opacity:.55;cursor:default}.link{border:0;background:transparent;color:var(--teal);text-decoration:underline;cursor:pointer}.sidebar{display:grid;gap:12px;align-content:start}.side-card{padding:18px}.side-card h2{margin:0 0 12px;font-size:16px}.side-card p:last-child{margin-bottom:0}.pending-label{color:var(--teal);font-size:12px;margin:0 0 7px;font-weight:700}.side-buttons{display:flex;gap:8px}.reference{background:#edf5f1;border-color:#dce9e2}
@media(max-width:1050px){.grid{grid-template-columns:minmax(0,1fr) 210px}.messages{padding:16px}.clinic-shell{padding-inline:18px}}@media(max-width:760px){.grid{grid-template-columns:1fr}.conversation{min-height:495px;height:calc(100dvh - 170px)}.sidebar{grid-row:1;grid-template-columns:1fr}.reference{display:none}.side-card{padding:12px}.side-card h2{margin-bottom:5px}.hero{margin-bottom:13px}.hero h1{font-size:20px}.hero-mark{width:40px;height:40px}.clinic-shell{padding-top:16px}.welcome{margin-top:12px}}@media(max-width:400px){.suggestions{grid-template-columns:1fr}.composer{padding-inline:10px}}
.response{white-space:pre-wrap;overflow-wrap:anywhere}
.answer-provider{display:block;margin-top:2px;color:var(--teal);font-size:12px}
.online-choice{display:flex;align-items:flex-start;gap:7px;margin:10px 0 0;color:var(--text);font-size:12px;line-height:1.5}
.composer .online-choice input{flex:none;margin:3px 0 0;accent-color:var(--teal)}
</style>
