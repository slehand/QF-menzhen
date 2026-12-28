<template>
  <el-alert type="info" :closable="false" show-icon title="仅办理教学行政交接。每项检查需身份核验、检查申请、转介受理三份模拟摘要。行政交接完成不代表诊疗完成。"/>
  <el-tag v-if="linked" closable @close="linked=null; chosen=[]">当前到场单 #{{linked}}</el-tag>
  <div v-if="desk" class="toolbar">
    <el-select v-model="chosen" multiple filterable placeholder="选择同一患者、同一目标院区的已到场检查" style="width:min(580px,100%)" no-data-text="暂无待建单的到场记录">
      <el-option v-for="s in sources" :key="s.id" :value="s.id" :label="s.appointment_no+' · '+s.campus+' · '+s.request_no+' · '+s.arrival_no"/>
    </el-select>
    <el-button type="primary" :disabled="!chosen.length" @click="create">建立交接清单</el-button>
  </div>
  <div class="toolbar">
    <el-input v-model.trim="query" clearable placeholder="交接号 / 院区 / 经办人" style="width:215px"/>
    <el-select v-model="stage" clearable placeholder="交接状态" style="width:155px">
      <el-option v-for="(label,key) in states" :key="key" :value="key" :label="label"/>
    </el-select>
    <el-date-picker v-model="day" type="date" value-format="YYYY-MM-DD" placeholder="建单日期"/>
    <el-checkbox v-model="mine">只看我的待办</el-checkbox>
    <el-button @click="download">导出原单范围内的行政进度</el-button>
  </div>
  <el-alert v-if="error" type="error" :title="error" @close="error=''"/>
  <el-alert v-if="receipt" type="success" :title="receipt" @close="receipt=''"/>
  <el-table v-loading="busy" :data="filtered" empty-text="暂无可见交接单，请核对筛选、患者授权和指定接收人">
    <el-table-column label="交接凭证 / 建单时间" min-width="195">
      <template #default="{row:r}">
        <el-tooltip :content="r.handover_no"><el-button link type="primary" @click="show(r)">HO…{{r.handover_no.slice(-12)}}</el-button></el-tooltip>
        <small>{{date(r.created_at)}}</small>
      </template>
    </el-table-column>
    <el-table-column label="院区 / 经办" min-width="170">
      <template #default="{row:r}">{{r.campus}}<small>{{r.applicant}} → {{r.receiver || '待指定'}}</small></template>
    </el-table-column>
    <el-table-column label="交接进度" min-width="165">
      <template #default="{row:r}">{{states[r.status]}} · {{r.completed}}/{{r.total}}<small>缺 {{r.missing}} 份 · 未结 {{r.remaining}} 份</small></template>
    </el-table-column>
    <el-table-column label="责任与待办" min-width="220">
      <template #default="{row:r}">{{todo(r)}}<small v-if="r.missing && r.due_at && !closed(r)">补交截止 {{date(r.due_at)}}</small></template>
    </el-table-column>
    <el-table-column label="操作" width="120" fixed="right">
      <template #default="{row:r}"><el-button link type="primary" @click="show(r)">查看清单</el-button></template>
    </el-table-column>
  </el-table>

  <el-dialog v-model="open" title="材料清单与行政交接" width="min(830px,96vw)" :close-on-click-modal="false" @closed="clear">
    <template v-if="detail">
      <strong>{{detail.handover_no}} · {{states[detail.status]}}</strong>
      <p>{{detail.campus}} · {{todo(detail)}} · 已核销 {{detail.completed}}/{{detail.total}}，剩余 {{detail.remaining}} 份</p>
      <p v-if="detail.reason">拒绝原因 · {{detail.reason}}</p>
      <p v-if="detail.receiver">指定接收人 {{detail.receiver}} · {{detail.authorized?'有效至 '+date(detail.valid_to):'授权已失效'}}</p>
      <el-alert v-if="detail.notified_at && detail.missing && !closed(detail)" :closable="false" :type="detail.overdue?'error':'warning'"
        :title="'补交通知 · 缺 '+detail.missing+' 份，截止 '+date(detail.due_at)+(detail.overdue?'，已超期，请接收岗人工复核':'')"/>
      <el-collapse>
        <el-collapse-item title="来源凭证与操作记录">
          <small v-for="s in origins" :key="s.arrival_no">{{s.appointment_no}} · {{s.referral_no}} v{{s.service_version}} · {{s.booking_no}} · {{s.arrival_no}}</small>
          <small v-for="e in detail.events" :key="e.event_id">{{date(e.created_at)}} · {{labels[e.action]}} · 经办 #{{e.actor_id}} · {{e.event_id}}</small>
        </el-collapse-item>
      </el-collapse>
      <el-table :data="detail.items" size="small">
        <el-table-column prop="request_no" label="检查申请" min-width="95"/>
        <el-table-column label="必交材料" min-width="115"><template #default="{row:r}">{{kinds[r.kind]}}</template></el-table-column>
        <el-table-column v-if="!desk" label="教学摘要" min-width="180"><template #default="{row:r}">{{r.summary || '待补交'}}</template></el-table-column>
        <el-table-column label="明细去向" min-width="125"><template #default="{row:r}">{{lineStates[r.status]}} · {{r.settled}}/{{r.allocated}}<small>{{responsible(r)}}</small></template></el-table-column>
      </el-table>
      <div v-if="!action" class="toolbar">
        <el-button v-for="op in actions(detail)" :key="op" :type="['reject','revoke'].includes(op)?'danger':'primary'" plain @click="choose(op)">{{labels[op]}}</el-button>
      </div>
    </template>
    <template v-if="action">
      <h3>{{labels[action]}}</h3>
      <template v-if="!plan">
        <el-select v-if="action==='authorize'" v-model="receiverId" placeholder="指定本单行政摘要接收人">
          <el-option v-for="r in detail.receivers" :key="r.id" :label="r.name+' #'+r.id" :value="r.id"/>
        </el-select>
        <el-input v-if="action==='reject'" v-model.trim="reason" maxlength="300" placeholder="仅填写行政原因，勿填写病情或身份信息"/>
        <el-checkbox-group v-if="eligible.length" v-model="selected">
          <el-checkbox v-for="r in eligible" :key="r.id" :value="r.id">{{r.request_no}} · {{kinds[r.kind]}}</el-checkbox>
        </el-checkbox-group>
        <p v-if="action==='supplement'">勾选后将提交对应的固定模拟摘要，无需上传文件或输入个人资料。</p>
      </template>
      <template v-else>
        <el-alert :title="plan.effect" type="info" :closable="false"/>
        <p v-if="action==='create'">共 {{plan.sources.length}} 项检查，生成 {{plan.sources.length*3}} 份必交明细。</p>
        <p v-if="action==='authorize'">仅授权 {{detail.receivers.find(x=>x.id===receiverId)?.name}}（#{{receiverId}}）读取本单全部教学摘要并办理交接，有效 {{plan.auth_hours}} 小时，可随时撤销。</p>
        <p v-if="action==='notify'">发送站内补交通知，患者需在 {{plan.due_hours}} 小时内补齐以下缺项。</p>
        <p v-if="action==='revoke'">接收人将失去本单材料访问权，已核销记录保留。</p>
        <p v-if="action==='reject'">{{reason}} · 原挂号、到场和检查记录保留。</p>
        <small v-for="s in previewRows" :key="s.id">{{s.request_no}} · {{s.arrival_no}} · {{kinds[s.kind] || '三份必交材料'}}</small>
        <p v-if="action==='confirm'">本次核销 {{selected.length}} 份，核销后剩余 {{detail.remaining-selected.length}} 份。</p>
      </template>
    </template>
    <el-alert v-if="message" :title="message" type="error" :closable="false"/>
    <template #footer>
      <el-button :disabled="saving" @click="open=false">关闭</el-button>
      <el-button v-if="action && (plan || detail)" :disabled="saving" @click="back">返回</el-button>
      <el-button v-if="action" type="primary" :loading="saving" @click="submit">{{plan?'确认'+labels[action]:'预览交接'}}</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { clinicRequest } from '@/api/clinic'
import { request } from './request'
const props=defineProps(['desk','receiver','patient','appointment','arrival'])
const states={PENDING_AUTH:'待授权',PENDING_RECEIVE:'待接收',NEED_SUPPLEMENT:'待补交',PARTIAL_ACCEPTED:'部分接收',
  ACCEPTED:'已接收',PARTIAL_COMPLETED:'部分结案',COMPLETED:'交接完成',REJECTED:'已拒绝'}
const labels={create:'建立清单',authorize:'指定接收人',revoke:'撤销授权',notify:'通知补交',supplement:'补交材料',accept:'接收材料',confirm:'核销交接',reject:'拒绝交接'}
const kinds={IDENTITY:'身份核验',APPLICATION:'检查申请',REFERRAL:'转介受理凭证'}
const lineStates={MISSING:'缺项',SUPPLIED:'已补交',ACCEPTED:'已接收',COMPLETED:'已核销'}
const required={supplement:'MISSING',accept:'SUPPLIED',confirm:'ACCEPTED'}
const linked=ref(props.arrival)
const rows=ref([]), sources=ref([]), chosen=ref([]), busy=ref(false), error=ref(''), receipt=ref('')
const query=ref(''), stage=ref(''), day=ref(''), mine=ref(false)
const detail=ref(), plan=ref(), open=ref(false), action=ref(''), receiverId=ref(), selected=ref([])
const reason=ref(''), saving=ref(false), message=ref(''), body=ref()
const date=t=>t?.replace('T',' ').slice(0,16)
const filter=computed(()=>props.appointment?'?appointment_id='+props.appointment:'')
const closed=r=>['COMPLETED','REJECTED'].includes(r.status)
const origins=computed(()=>[...new Map(detail.value.items.map(s=>[s.arrival_no,s])).values()])
const eligible=computed(()=>detail.value?.items.filter(s=>s.status===required[action.value]) || [])
const previewRows=computed(()=>plan.value.sources.filter(s=>action.value==='notify'?s.status==='MISSING':!required[action.value] || selected.value.includes(s.id)))
const filtered=computed(()=>rows.value.filter(r=>
  (!linked.value || String(r.arrival_ids).split(',').includes(String(linked.value))) &&
  (!query.value || [r.handover_no,r.campus,r.applicant,r.receiver].some(x=>x?.includes(query.value))) &&
  (!stage.value || stage.value===r.status) && (!day.value || r.created_at.startsWith(day.value)) &&
  (!mine.value || (props.desk?r.status==='REJECTED':actions(r).some(a=>!['revoke','reject'].includes(a))))))
function responsible(r) {
  if (r.settled) return '经办 #'+r.confirmed_by
  if (detail.value.status==='REJECTED') return '前台复核'
  if (!detail.value.authorized) return '患者授权'
  if (r.status==='MISSING') return detail.value.overdue?'接收岗复核':'患者补交'
  return detail.value.receiver
}
function todo(r) {
  if (r.status==='COMPLETED') return '行政交接已完成'
  if (r.status==='REJECTED') return '前台复核，可重新建单'
  if (!r.authorized) return '患者指定接收人'
  const tasks=[]
  if (r.missing) tasks.push(r.overdue?'接收岗复核超期':r.due_at?'患者补交':'接收岗通知补交')
  if (r.remaining>r.missing+r.accepted) tasks.push('接收岗核对')
  if (r.accepted) tasks.push('接收岗核销')
  return tasks.join('、')
}
function actions(r) {
  const a=[]
  if (props.patient) {
    if (r.receiver_id) a.push('revoke')
    if (!closed(r) && !r.authorized) a.push('authorize')
    if (!closed(r) && r.authorized && r.missing && !r.overdue) a.push('supplement')
  }
  if (props.receiver && !closed(r) && r.authorized) {
    if (r.missing && (!r.due_at || r.overdue)) a.push('notify')
    if (r.remaining>r.missing+r.accepted) a.push('accept')
    if (r.accepted) a.push('confirm')
    if (!r.accepted && !r.completed) a.push('reject')
  }
  return a
}
function clear() {
  detail.value=plan.value=body.value=null
  message.value=action.value=''
}
async function load() {
  busy.value=true
  error.value=''
  rows.value=sources.value=[]
  try {
    rows.value=await request('/handovers'+filter.value)
    if (props.desk) sources.value=await request('/handovers/candidates'+filter.value)
    chosen.value=sources.value.filter(s=>s.id===linked.value).map(s=>s.id)
  } catch(e) { error.value=e.message }
  finally { busy.value=false }
}
function create() {
  clear()
  choose('create')
  open.value=true
  submit()
}
async function show(r) {
  clear()
  try { detail.value=await request('/handovers/'+r.id); open.value=true }
  catch(e) { error.value=e.message }
}
function choose(op) {
  action.value=op
  message.value=reason.value=''
  receiverId.value=null
  selected.value=[]
}
function back() {
  message.value=''
  if (plan.value && detail.value) plan.value=null
  else if (!detail.value) open.value=false
  else action.value=''
}
async function submit() {
  saving.value=true
  message.value=''
  const d=detail.value, path=d?'/handovers/'+d.id:'/handovers'
  try {
    if (!plan.value) {
      const data={action:action.value,arrival_ids:d?null:chosen.value,item_ids:selected.value,receiver_id:receiverId.value,reason:reason.value}
      const p=await request(path+'/preview',data)
      if (d && d.version!==p.expected_version) throw new Error('记录已变化，请关闭后重新查看清单。')
      body.value={...data,preview_id:p.preview_id,expected_version:p.expected_version,request_id:crypto.randomUUID()}
      plan.value=p
      return
    }
    let result
    try { result=await request(path+(d?'/'+action.value:''),body.value) }
    catch(e) {
      const saved=await request('/handovers/results/'+body.value.request_id)
      if (!saved.handover_no) throw e
      result=saved
    }
    receipt.value=result.handover_no+' · '+labels[action.value]+'成功 · 已核销 '+result.completed+'/'+result.total
    open.value=false
    await load()
  } catch(e) { message.value=e.message }
  finally { saving.value=false }
}
async function download() {
  try {
    const response=await clinicRequest('/handovers/export'+filter.value)
    const a=document.createElement('a')
    a.href=URL.createObjectURL(await response.blob())
    a.download='行政交接进度.csv'
    a.click()
    URL.revokeObjectURL(a.href)
  } catch(e) { error.value=e.message }
}

let reading=false
async function verifyAccess() {
  if (!props.receiver || !open.value || !detail.value || saving.value || reading) return
  const current=detail.value
  reading=true
  try {
    const latest=await request('/handovers'+filter.value)
    if (current!==detail.value || saving.value || !open.value) return
    rows.value=latest
    if (!latest.some(r=>r.id===current.id && r.version===current.version))
      throw new Error('授权或交接进度已变化，请重新核对可见清单。')
  } catch(e) {
    if (current!==detail.value || saving.value || !open.value) return
    open.value=false
    clear()
    error.value=e.message
  } finally { reading=false }
}
let timer
onMounted(()=>{
  load()
  if (props.receiver) timer=setInterval(verifyAccess,3000)
})
onUnmounted(()=>clearInterval(timer))
defineExpose({load})
</script>

<style scoped>
small{display:block;line-height:1.8;color:var(--el-text-color-secondary);overflow-wrap:anywhere}
.toolbar,.el-alert,.el-table,.el-collapse{margin:14px 0}
.el-button+.el-button{margin-left:0}
</style>
