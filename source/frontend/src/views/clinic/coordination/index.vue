<template>
  <main class="qf-coordination">
    <header class="heading">
      <div><h1>门诊协同工作台</h1><p>停诊影响、预约处置、就诊履约与临期复核</p></div>
      <el-button :loading="busy" @click="load">刷新结果</el-button>
    </header>

    <el-alert v-if="error" :title="error" type="error" show-icon @close="error = ''" />
    <el-alert v-if="result?.trace_id" :title="resultSummary" type="success" show-icon />

    <el-tabs v-model="tab">
      <el-tab-pane v-if="staff" label="停诊变更单" name="changes">
        <div v-if="desk" class="toolbar">
          <el-select v-model="schedule" filterable placeholder="选择停诊排班" style="width: 310px">
            <el-option v-for="s in data.schedules || []" :key="s.id" :value="s.id"
              :label="[s.id, s.doctor, s.date, s.start].join(' · ')" />
          </el-select>
          <el-input v-model="reason" placeholder="停诊原因" maxlength="300" style="width: 280px" />
          <el-button type="primary" :disabled="!schedule || !reason.trim()" @click="act('draft', { id: schedule, version: 0 }, { note: reason })">提交停诊申请</el-button>
        </div>
        <el-table :data="data.changes || []" row-key="id">
          <el-table-column prop="id" label="变更单" width="90" />
          <el-table-column prop="doctor" label="医生" width="100" />
          <el-table-column prop="visit_date" label="日期" width="118" />
          <el-table-column prop="reason" label="停诊原因" min-width="160" />
          <el-table-column prop="affected" label="受影响" width="85" />
          <el-table-column label="阶段" width="110"><template #default="{ row }">{{ label(row.status) }}</template></el-table-column>
          <el-table-column label="动作" width="265">
            <template #default="{ row }">
              <el-button link @click="show('/schedule-changes/' + row.id + '/impact','停诊影响和事件')">查看影响</el-button>
              <el-button v-if="reviewer && row.status === 'DRAFT' && !row.approved_by" link @click="promptAction('approve',row,'审核依据')">授权复核</el-button>
              <el-button v-if="desk && row.status === 'DRAFT' && row.approved_by" link @click="act('freeze',row)">冻结</el-button>
              <el-button v-if="desk && row.status === 'FROZEN'" link @click="act('start',row)">开始处置</el-button>
              <el-button v-if="desk && row.status === 'IN_PROGRESS'" link @click="act('finish',row)">结束变更</el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>

      <el-tab-pane v-if="patient || staff" :label="patient ? '我的改约' : '预约处置'" name="cases">
        <div class="toolbar">
          <el-select v-model="stage" clearable placeholder="处理阶段" style="width: 170px">
            <el-option v-for="key in ['WAIT_CONTACT','WAIT_CONFIRM','MANUAL_PENDING','REBOOKED','MANUAL_CLOSED']"
              :key="key" :label="label(key)" :value="key"/>
          </el-select>
          <el-input v-model="owner" clearable placeholder="负责人账号编号" style="width: 165px" />
          <el-checkbox v-if="staff" v-model="alertsOnly">仅看超时或异常</el-checkbox>
        </div>
        <el-table :data="filteredCases" row-key="id">
          <el-table-column prop="id" label="处置单" width="85" />
          <el-table-column prop="old_number" label="原预约凭证" min-width="150" show-overflow-tooltip />
          <el-table-column prop="department" label="科室" width="95" />
          <el-table-column label="阶段" width="125"><template #default="{ row }">{{ label(row.status) }}</template></el-table-column>
          <el-table-column v-if="staff" prop="owner_id" label="待办人" width="85" />
          <el-table-column v-if="staff" label="自助改约截止时间" width="170">
            <template #default="{ row }">{{ row.rebook_deadline || '已结案' }}</template>
          </el-table-column>
          <el-table-column v-if="staff" label="异常提示" min-width="150">
            <template #default="{ row }">
              <el-tag v-if="row.overdue" type="danger">自助改约已超时</el-tag>
              <el-tag v-if="row.status === 'MANUAL_PENDING'" type="warning">待人工复核</el-tag>
              <el-tag v-if="row.notice_alert" type="warning">{{ noticeAlerts[row.notice_alert] }}</el-tag>
              <span v-if="!hasAlert(row)">—</span>
            </template>
          </el-table-column>
          <el-table-column prop="new_number" label="新凭证" min-width="130" show-overflow-tooltip />
          <el-table-column label="动作" fixed="right" width="210">
            <template #default="{ row }">
              <el-button link @click="openCase(row)">详情</el-button>
              <el-button v-if="desk && row.change_status === 'IN_PROGRESS' && row.status === 'WAIT_CONTACT'" link @click="promptAction('contact',row,'联系结果')">登记联系</el-button>
              <el-button v-if="(desk || patient) && row.change_status === 'IN_PROGRESS' && ['WAIT_CONTACT','WAIT_CONFIRM'].includes(row.status)"
                link @click="promptAction('handoff',row,'需人工核对的信息')">转人工</el-button>
              <el-button v-if="reviewer && row.status === 'MANUAL_PENDING'" link @click="promptAction('manual-close',row,'结案依据和原业务凭证')">复核结案</el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>

      <el-tab-pane v-if="!patient" label="就诊履约" name="visits">
        <p>签到与未到诊分别统计。签到表示完成行政报到。</p>
        <el-table :data="data.visits || []" row-key="id">
          <el-table-column prop="number" label="预约凭证" min-width="180" />
          <el-table-column prop="doctor" label="医生" width="100" />
          <el-table-column prop="visit_date" label="日期" width="120" />
          <el-table-column prop="begins" label="开始时间" width="115" />
          <el-table-column label="履约状态" width="120"><template #default="{ row }">{{ label(row.visit_state) }}</template></el-table-column>
          <el-table-column v-if="desk" label="登记" width="170"><template #default="{ row }">
            <el-button v-if="row.visit_state === 'UNRECORDED' && row.status === 'BOOKED'" link @click="act('visit',row,{note:'CHECKED_IN'})">签到</el-button>
            <el-button v-if="row.visit_state === 'UNRECORDED' && row.status === 'BOOKED'" link @click="act('visit',row,{note:'NO_SHOW'})">未到诊</el-button>
          </template></el-table-column>
        </el-table>
      </el-tab-pane>

      <el-tab-pane v-if="staff" label="临期处置" name="batches">
        <div v-if="desk" class="toolbar">
          <el-select v-model="batch" placeholder="选择临期批次" style="width: 300px">
            <el-option v-for="b in data.batches || []" :key="b.id" :value="b.id" :label="[b.medicine, b.lot, b.expires].join(' · ')" />
          </el-select>
          <el-button :disabled="!batch" @click="promptAction('batch-open',{id:batch,version:0},'临期处置说明')">建立复核待办</el-button>
        </div>
        <el-table :data="data.batch_actions || []" row-key="id">
          <el-table-column prop="id" label="待办号" width="90" />
          <el-table-column prop="lot" label="批次" width="105" />
          <el-table-column prop="cycle" label="预警周期" width="130" />
          <el-table-column prop="review_date" label="复核日期" width="125" />
          <el-table-column prop="owner_id" label="责任人" width="85" />
          <el-table-column prop="note" label="处理备注" min-width="125" />
          <el-table-column label="阶段" width="105"><template #default="{ row }">{{ label(row.status) }}</template></el-table-column>
          <el-table-column label="动作" width="220">
            <template #default="{ row }">
              <el-button link @click="show('/batch-actions/' + row.id,'批次复核时间线')">明细</el-button>
              <el-button v-if="desk && row.status === 'OPEN'" link @click="promptAction('batch-submit',row,'处置建议')">提交复核</el-button>
              <el-button v-if="reviewer && row.status === 'SUBMITTED'" link @click="promptAction('batch-review',row,'复核结果和凭据')">复核关闭</el-button>
              <el-button v-if="reviewer && row.status === 'SUBMITTED'" link @click="promptAction('batch-stop',row,'停用依据')">停用</el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>
      <el-tab-pane v-if="staff" lazy label="异常核对与复盘" name="ops">
        <OperationsPanel />
      </el-tab-pane>
    </el-tabs>

    <el-dialog v-model="visible" :title="detailTitle" width="min(970px, 95vw)">
      <template v-if="detail?.case">
        <p>处置单 {{ detail.case.id }} · {{ label(detail.case.status) }} · 版本 {{ detail.case.version }}</p>
        <p>原预约 {{ detail.case.old_number }} · {{ detail.case.department }} · {{ detail.case.reason }}</p>
        <p v-if="detail.case.note">处置备注 {{ detail.case.note }}</p>
        <p v-if="detail.case.new_number">新预约凭证 {{ detail.case.new_number }}</p>
        <div v-if="patient && detail.case.status === 'WAIT_CONFIRM'" class="toolbar">
          <el-select v-model="selectedSlot" placeholder="选择同科替代场次" style="width: 330px">
            <el-option v-for="s in detail.alternatives" :key="s.id" :value="s.id"
              :label="[s.doctor, s.date, s.start, '余号 ' + s.remaining, '¥' + s.fee].join(' · ')" />
          </el-select>
          <el-button :disabled="!selectedSlot" @click="makePreview">预览改约</el-button>
        </div>
      </template>
      <template v-if="detail?.change">
        <p>变更单 {{ detail.change.id }} · {{ label(detail.change.status) }} · {{ detail.change.reason }}</p>
        <el-table :data="detail.cases.length ? detail.cases : detail.affected_before_freeze">
          <el-table-column prop="id" label="记录号" width="100"/>
          <el-table-column label="预约凭证" min-width="195"><template #default="{row}">{{ row.old_number || row.number }}</template></el-table-column>
          <el-table-column label="状态"><template #default="{row}">{{ label(row.status) }}</template></el-table-column>
        </el-table>
        <el-table :data="detail.alternatives">
          <el-table-column prop="doctor" label="替代医生"/>
          <el-table-column prop="date" label="日期"/>
          <el-table-column prop="start" label="时段"/>
          <el-table-column prop="remaining" label="余号"/>
        </el-table>
      </template>
      <div v-if="preview" class="diff">
        <h3>改约差异</h3>
        <p>原 {{ slot(preview.before) }}</p><p>新 {{ slot(preview.after) }}</p>
        <p>规则 {{ preview.rule_version }} · 有效至 {{ preview.expires_at }}</p>
        <el-button type="primary" :disabled="busy" @click="confirm">确认改约</el-button>
        <el-button :disabled="busy" @click="dismiss">放弃预览</el-button>
      </div>
      <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
      <h3 v-if="events.length">业务时间线</h3>
      <el-timeline>
        <el-timeline-item v-for="e in events" :key="e.event_id" :timestamp="String(e.created_at)">
          {{ e.action }} · 版本 {{ e.event_version }} · {{ eventNote(e) }}<br>
          追踪编号 {{ e.event_id }}
        </el-timeline-item>
      </el-timeline>
    </el-dialog>
  </main>
</template>

<script setup>
import OperationsPanel from './OperationsPanel.vue'
import { ElMessageBox } from 'element-plus'
import { clinicRequest } from '@/api/clinic'
import useUserStore from '@/store/modules/user'

const user = useUserStore()
const desk = user.roles.some(r => ['qf_desk','admin'].includes(r))
const reviewer = user.roles.some(r => ['qf_reviewer','admin'].includes(r))
const staff = desk || reviewer
const patient = !staff && user.roles.includes('qf_patient')
const tab = ref(desk || reviewer ? 'changes' : patient ? 'cases' : 'visits')
const data = ref({})
const detail = ref(null)
const detailTitle = ref('')
const activeId = ref(null)
const visible = ref(false)
const preview = ref(null)
const selectedSlot = ref(null)
const error = ref('')
const busy = ref(false)
const result = ref(null)
const schedule = ref(null)
const reason = ref('')
const batch = ref(null)
const stage = ref('')
const owner = ref('')
const session = crypto.randomUUID().replaceAll('-','')
const requests = new Map()
const labels = {
  DRAFT:'草稿', FROZEN:'已冻结', IN_PROGRESS:'处理中', COMPLETED:'已完成', BOOKED:'已预约',
  WAIT_CONTACT:'待联系', WAIT_CONFIRM:'待患者确认', REBOOKED:'改约成功', MANUAL_PENDING:'待人工复核',
  MANUAL_CLOSED:'人工结案', CHECKED_IN:'已签到', NO_SHOW:'未到诊', UNRECORDED:'待登记',
  LEGACY_CANCELLED:'历史已取消', HISTORICAL:'历史记录', OPEN:'待处理', SUBMITTED:'待复核', CLOSED:'已关闭', DISABLED:'已停用'
}
const label = key => labels[key] || key
const alertsOnly = ref(false)
const noticeAlerts = { RETRY:'通知待重试', UNKNOWN:'回执待核实', ESCALATED:'通知失败已升级' }
const hasAlert = row => row.overdue || row.notice_alert || row.status === 'MANUAL_PENDING'
const filteredCases = computed(() => (data.value.cases || []).filter(r =>
  (!alertsOnly.value || hasAlert(r)) &&
  (!stage.value || r.status === stage.value) && (!owner.value || String(r.owner_id) === owner.value.trim())))
const events = computed(() => Array.isArray(detail.value) ? detail.value : (detail.value?.events || []))
const resultSummary = computed(() => label(result.value?.status) + ' · 编号 ' + result.value?.business_id + ' · 追踪编号 ' + result.value?.trace_id)
const slot = value => [value.doctor,value.date,value.start,'¥' + value.fee].join(' · ')
const eventNote = e => { try { return JSON.parse(e.result).note } catch { return '' } }

async function get(path) {
  const response = await clinicRequest(path)
  const body = await response.json()
  if (body?.code && body.code !== 200) throw new Error(body.msg || body.message)
  return body
}
async function load() {
  busy.value = true
  try { data.value = await get('/coordination') }
  catch (e) { error.value = e.message }
  finally { busy.value = false }
}
async function show(path, title) {
  try {
    error.value = ''
    detail.value = await get(path)
    detailTitle.value = title
    preview.value = null
    selectedSlot.value = null
    visible.value = true
  } catch (e) { error.value = e.message }
}
function openCase(row) {
  activeId.value = row.id
  return show('/rebook-cases/' + row.id,'预约处置单')
}
async function act(action, row, fields = {}, path = '/coordination/actions') {
  if (busy.value) return
  error.value = ''
  busy.value = true
  const input = {action,business_id:row.id,expected_version:row.version,...fields}
  const signature = JSON.stringify(input)
  if (!requests.has(signature)) requests.set(signature, crypto.randomUUID().replaceAll('-',''))
  try {
    const response = await clinicRequest(path, {method:'POST',body:JSON.stringify({...input, request_id:requests.get(signature)})})
    const body = await response.json()
    if (body?.code && body.code !== 200) throw new Error(body.msg || body.message)
    requests.delete(signature)
    result.value = body
    data.value = await get('/coordination')
    return body
  } catch (e) { error.value = e.message }
  finally { busy.value = false }
}
async function promptAction(action,row,title) {
  try {
    const {value} = await ElMessageBox.prompt('请填写处理依据或说明',title,{
      inputValidator: text => typeof text === 'string' && text.trim().length > 0 && text.length <= 350 || '请输入 1 至 350 个字符'
    })
    return act(action,row,{note:value.trim()})
  } catch { /* cancelled */ }
}
async function makePreview() {
  preview.value = await act('preview',detail.value.case,{target_id:selectedSlot.value,session_id:session},'/rebook-previews') || null
}
async function confirm() {
  const current = preview.value
  if (!current) return
  const outcome = await act('confirm',detail.value.case,{session_id:session,preview_id:current.preview_id},
    '/rebook-previews/' + current.preview_id + '/confirm')
  if (outcome) await openCase({id:activeId.value})
}
async function dismiss() {
  if (await act('void',detail.value.case,{session_id:session})) preview.value = null
}
load()
</script>

<style scoped>
.qf-coordination { padding:24px; max-width:1500px; margin:auto }
.heading,.toolbar { display:flex; align-items:center; gap:14px; flex-wrap:wrap }
.heading { justify-content:space-between; margin-bottom:20px }
.heading h1 { margin:0; color:#14705e; font-size:26px }
.heading p { margin:7px 0 0; color:#596c67 }
.toolbar { margin:12px 0 16px }
.el-alert { margin:8px 0 }
.diff { background:var(--el-fill-color-light); border-radius:8px; padding:14px; margin:15px 0 }
@media (max-width:700px) { .qf-coordination { padding:12px } }
</style>
