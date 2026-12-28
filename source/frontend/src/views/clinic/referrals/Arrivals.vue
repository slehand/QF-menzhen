<template>
  <el-alert type="info" :closable="false" show-icon
    title="报到时请出示原挂号和检查预约凭证，由目标院区接收岗核验。涉及临床判断请转有资质人员。"/>
  <div class="toolbar">
    <el-input v-model.trim="query" clearable placeholder="原挂号 / RF / EB / AR / 申请号" style="width:265px"/>
    <el-select v-model="stage" clearable placeholder="到场状态" style="width:140px">
      <el-option v-for="(label,key) in states" :key="key" :value="key" :label="label"/>
    </el-select>
    <el-input v-model.trim="site" clearable placeholder="院区" style="width:140px"/>
    <el-input v-model.trim="owner" clearable placeholder="责任人" style="width:140px"/>
    <el-date-picker v-model="day" type="date" value-format="YYYY-MM-DD" placeholder="检查日期"/>
    <el-button @click="download">导出当前原单范围</el-button>
  </div>
  <el-alert v-if="error" type="error" :title="error" @close="error=''"/>
  <el-alert v-if="receipt" type="success" :title="receipt" @close="receipt=''"/>
  <el-table v-loading="busy" :data="filtered" empty-text="暂无匹配的已确认检查，请核对筛选及患者共享授权">
    <el-table-column label="原挂号 / 申请" min-width="150">
      <template #default="{row}">{{row.appointment_no}}<small>{{row.request_no}} · {{row.campus}}</small></template>
    </el-table-column>
    <el-table-column label="检查开始 / 可见转介进度" min-width="175">
      <template #default="{row}">{{date(row.exam_begins)}}<small>{{progress(row)}}</small></template>
    </el-table-column>
    <el-table-column label="报到窗口 / 出行间隔" min-width="210">
      <template #default="{row}">{{row.begins?period(row):'待分配'}}<small v-if="row.begins">{{row.gap_minutes}} 分钟 · {{row.owner}}</small></template>
    </el-table-column>
    <el-table-column label="状态 / 待办" min-width="145">
      <template #default="{row}">
        <el-tag :type="row.status==='ARRIVED'?'success':row.status==='NO_SHOW'?'danger':'info'">{{states[row.status]}}</el-tag>
        <small>{{next(row)}}</small>
      </template>
    </el-table-column>
    <el-table-column fixed="right" label="操作" min-width="240">
      <template #default="{row}">
        <el-button link type="primary" @click="show(row,'detail')">详情</el-button>
        <el-button v-if="row.status==='ARRIVED'" link type="primary" @click="emit('handover',row.id)">材料交接</el-button>
        <el-button v-for="a in actions(row)" :key="a" link :type="a==='no-show'?'danger':'primary'" @click="show(row,a)">{{labels[a]}}</el-button>
      </template>
    </el-table-column>
  </el-table>

  <el-dialog v-model="open" :title="labels[action]" width="min(660px,96vw)" :close-on-click-modal="false">
    <template v-if="row">
      <el-descriptions :column="1" border>
        <el-descriptions-item label="原挂号">{{row.appointment_no}} · 门诊结束 {{date(row.visit_end)}}</el-descriptions-item>
        <el-descriptions-item label="转介">{{row.referral_no}} · {{row.campus}} v{{row.service_version}}</el-descriptions-item>
        <el-descriptions-item label="组合预约">{{row.booking_no}}<br/>{{row.request_no}} · {{date(row.exam_begins)}}</el-descriptions-item>
        <el-descriptions-item v-if="row.id" label="报到凭证">{{row.arrival_no}} · {{states[row.status]}}<br/>{{period(row)}} · 间隔 {{row.gap_minutes}} 分钟 · 宽限 {{row.grace_minutes}} 分钟</el-descriptions-item>
        <el-descriptions-item v-if="row.change_request" label="患者改期申请">{{row.change_request}}</el-descriptions-item>
        <el-descriptions-item v-if="row.handled_at" label="处理记录">{{date(row.handled_at)}} · 经办人 #{{row.handled_by}} {{row.reason}}</el-descriptions-item>
        <el-descriptions-item label="下一步">{{next(row)}}</el-descriptions-item>
      </el-descriptions>
      <template v-if="action==='detail'">
        <el-button v-if="row.previous_id" link type="primary" @click="show({id:row.previous_id},'detail')">查看改期前凭证</el-button>
        <small v-for="e in row.events" :key="e.event_id">{{date(e.created_at)}} · {{labels[e.action]}} · #{{e.actor_id}} · {{e.event_id}}</small>
      </template>
      <template v-else-if="!plan">
        <template v-if="['assign','reschedule'].includes(action)">
          <div class="toolbar">
            <el-time-select v-model="start" start="00:00" step="00:30" end="23:30" placeholder="检查当日报到时间" style="width:180px"/>
            容量 <el-input-number v-model="capacity" :min="1" :precision="0" style="width:115px"/>
            <el-button :loading="saving" @click="add">新增半小时窗口</el-button>
          </div>
          <el-select v-model="windowId" placeholder="选择已有窗口，或先新增窗口">
            <el-option v-for="w in windows" :key="w.id" :value="w.id" :disabled="w.assigned>=w.capacity || w.id===row.window_id"
              :label="period(w)+' · 已分配 '+w.assigned+'/'+w.capacity"/>
          </el-select>
        </template>
        <el-input v-if="!['assign','check-in'].includes(action)" v-model.trim="reason" type="textarea" maxlength="300" show-word-limit placeholder="请填写办理原因，不记录诊断信息"/>
      </template>
      <template v-else>
        <p v-if="plan.window.id">新窗口 {{period(plan.window)}} · 出行间隔 {{plan.window.gap_minutes}} 分钟（至少 {{plan.travel_minutes}} 分钟）</p>
        <p v-if="reason">办理原因 · {{reason}}</p>
        <p>同一原挂号下可见的已确认检查</p>
        <small v-for="b in plan.related" :key="b.booking_no">{{b.booking_no}} · {{period(b)}}</small>
        <el-alert type="info" :closable="false" :title="plan.effect"/>
      </template>
      <el-alert v-if="message" type="error" :closable="false" :title="message"/>
    </template>
    <template #footer>
      <el-button :disabled="saving" @click="open=false">关闭</el-button>
      <el-button v-if="plan" :disabled="saving" @click="plan=null; message=''">返回修改</el-button>
      <el-button v-if="action!=='detail'" type="primary" :loading="saving" @click="submit">{{plan?'确认'+labels[action]:'预览影响'}}</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
const emit=defineEmits(['handover'])
import { clinicRequest } from '@/api/clinic'
import { request,period } from './request'
const props=defineProps(['patient','receiver','appointment','focus'])
const rows=ref([]), query=ref(props.focus), stage=ref(''), day=ref(''), site=ref(''), owner=ref('')
const error=ref(''), receipt=ref(''), busy=ref(false), saving=ref(false), message=ref('')
const row=ref(), open=ref(false), action=ref('detail'), reason=ref(''), plan=ref(), body=ref()
const windows=ref([]), start=ref(), capacity=ref(1), windowId=ref()
const states={PENDING:'待分配',ASSIGNED:'待报到',ARRIVED:'已到场',NO_SHOW:'未到场',RESCHEDULED:'已改期'}
const labels={detail:'到场详情',assign:'分配窗口',reschedule:'改期','request-change':'申请改期','check-in':'核验到场','no-show':'登记未到场'}
const date=t=>t?.replace('T',' ').slice(0,16)
const filter=computed(()=>props.appointment?'?appointment_id='+props.appointment:'')
const filtered=computed(()=>rows.value.filter(r=>
  (!query.value || [r.arrival_no,r.booking_no,r.appointment_no,r.referral_no,r.request_no].some(n=>n?.includes(query.value))) &&
  (!stage.value || stage.value===r.status) && (!day.value || r.exam_begins.startsWith(day.value)) &&
  (!site.value || r.campus.includes(site.value)) && (!owner.value || r.owner?.includes(owner.value))))
function progress(r) {
  const items=rows.value.filter(x=>x.referral_id===r.referral_id)
  const done=items.filter(x=>x.status==='ARRIVED').length
  return (done && done<items.length?'部分履约':'已到场')+' '+done+'/'+items.length
}
function next(r) {
  if (!r.source_ok) return '来源变化，请联系前台复核'
  if (r.status==='ASSIGNED') return r.change_request?'接收岗处理改期':'患者报到，接收岗核验'
  return {PENDING:'目标院区分配窗口',ARRIVED:'查看材料交接',NO_SHOW:'接收岗人工跟进',RESCHEDULED:'查看新窗口'}[r.status]
}
function actions(r) {
  if (!r.source_ok) return []
  if (props.receiver && !r.id) return ['assign']
  if (r.status!=='ASSIGNED') return []
  if (props.patient && !r.change_request) return ['request-change']
  return props.receiver?['reschedule','check-in','no-show']:[]
}
async function load() {
  busy.value=true
  error.value=''
  rows.value=[]
  try { rows.value=await request('/arrivals'+filter.value) }
  catch(e) { error.value=e.message }
  finally { busy.value=false }
}
async function show(r,a) {
  message.value=error.value=reason.value=''
  plan.value=windowId.value=null
  capacity.value=1
  action.value=a
  try {
    row.value=r.id?await request('/arrivals/'+r.id):r
    if (['assign','reschedule'].includes(a)) {
      start.value=r.exam_begins.slice(11,16)
      windows.value=await request('/arrival-windows?booking_id='+r.booking_id)
    }
    open.value=true
  } catch(e) { open.value=false; error.value=e.message }
}
async function add() {
  saving.value=true
  message.value=''
  try {
    const r=row.value
    const w=await request('/arrival-windows',{booking_id:r.booking_id,begins:r.exam_begins.slice(0,10)+'T'+start.value+':00',capacity:capacity.value,request_id:crypto.randomUUID()})
    windows.value=await request('/arrival-windows?booking_id='+r.booking_id)
    windowId.value=w.window_id
  } catch(e) { message.value=e.message }
  finally { saving.value=false }
}
async function submit() {
  saving.value=true
  message.value=''
  const r=row.value, path='/arrivals'+(r.id?'/'+r.id:'')
  try {
    if (!plan.value) {
      const data={booking_id:r.booking_id,action:action.value,window_id:windowId.value,reason:reason.value}
      const p=await request(path+'/preview',data)
      body.value={...data,preview_id:p.preview_id,expected_version:p.expected_version,request_id:crypto.randomUUID()}
      plan.value=p
      return
    }
    let result
    try { result=await request(path+(r.id?'/'+action.value:''),body.value) }
    catch(e) {
      const saved=await request('/arrivals/results/'+body.value.request_id)
      if (!saved.arrival_no) throw e
      result=saved
    }
    receipt.value=labels[action.value]+'成功 · '+result.arrival_no+' · '+states[result.status]
    open.value=false
    await load()
  } catch(e) { message.value=e.message }
  finally { saving.value=false }
}
async function download() {
  try {
    const response=await clinicRequest('/arrivals/export'+filter.value)
    const a=document.createElement('a')
    a.href=URL.createObjectURL(await response.blob())
    a.download='到场办理.csv'
    a.click()
    URL.revokeObjectURL(a.href)
  } catch(e) { error.value=e.message }
}
onMounted(load)
defineExpose({load})
</script>

<style scoped>
small{display:block;color:var(--el-text-color-secondary);line-height:1.8;overflow-wrap:anywhere}
.toolbar,.el-alert,.el-textarea,.el-descriptions{margin:14px 0}
</style>
