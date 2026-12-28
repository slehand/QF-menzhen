<template>
  <main class="workspace">
    <header>
      <div><h1>跨院区服务协同</h1><span>{{ desk ? '前台登记与转介跟进' : patient ? '我的转介与授权确认' : '院区接收与处理' }}</span></div>
      <el-button icon="Refresh" :loading="busy" @click="load">刷新</el-button>
    </header>
    <el-alert v-if="error" type="error" show-icon :title="error" @close="error=''" />
    <el-alert v-if="receipt && tab==='list'" type="success" show-icon :title="receipt" @close="receipt=''" />
    <el-tabs v-model="tab">
      <el-tab-pane :label="receiver?'接收队列':patient?'我的转介':'转介登记'" name="list">
        <div v-if="desk" class="create">
          <el-select v-model="appointment" :disabled="!!linked" filterable clearable placeholder="选择原预约凭证" @change="service=null">
            <el-option v-for="a in appointments" :key="a.id" :value="a.id" :label="a.number+' · '+a.department+' · '+a.date+' '+a.start+(a.status==='CANCELLED'?'（已取消）':'')" />
          </el-select>
          <el-select v-model="service" :disabled="!original" placeholder="选择跨院区服务" no-data-text="无同科跨院区服务">
            <el-option v-for="s in available" :key="s.id" :value="s.id" :label="s.campus+' · '+s.name+' · '+s.doctor" />
          </el-select>
          <el-button type="primary" icon="Plus" :disabled="!service || original?.status!=='BOOKED'" @click="preview('create')">登记转介</el-button>
          <el-button :disabled="!service || original?.status!=='BOOKED'" @click="paperOpen=true">登记纸质申请</el-button>
          <el-button @click="readDraft()">查草稿</el-button>
        </div>
        <el-dialog v-model="paperOpen" title="转介前登记纸质检查申请" width="min(480px,95vw)">
          <p>仅按现有纸质申请录入，供助手核对，不创建预约。</p>
          <el-input v-model.trim="paperNo" placeholder="申请号，例如 EX-001" maxlength="40"/>
          <el-input v-model.trim="paperItem" placeholder="纸质申请上的检查项目" maxlength="80"/>
          <template #footer><el-button type="primary" @click="savePaper">保存申请依据</el-button></template>
        </el-dialog>
        <div class="toolbar">
          <el-select v-model="filters.campus_id" clearable placeholder="目标院区" style="width:155px">
            <el-option v-for="c in campuses" :key="c.id" :value="c.id" :label="c.name" />
          </el-select>
          <el-select v-model="filters.status" clearable placeholder="全部状态" style="width:150px">
            <el-option v-for="(label,key) in states" :key="key" :label="label" :value="key" />
          </el-select>
          <el-date-picker v-model="filters.date" type="date" value-format="YYYY-MM-DD" placeholder="登记日期" style="width:155px" />
          <el-input v-model.trim="filters.owner" clearable placeholder="登记人" style="width:120px" @keyup.enter="search" />
          <el-button type="primary" icon="Search" @click="search">查询</el-button>
          <el-button @click="reset">重置</el-button>
          <el-button icon="Download" type="warning" plain @click="download">导出</el-button>
        </div>
        <el-tag v-if="linked" closable @close="reset">原预约 {{ original?.number || linked }} 的关联转介</el-tag>
        <el-table v-loading="busy" :data="rows" stripe row-key="id" empty-text="暂无符合条件的转介">
          <el-table-column label="转介单号 / 原预约" min-width="190">
            <template #default="{row}">
              <el-tooltip :content="row.referral_no"><el-button link type="primary" @click="show(row.id)">RF…{{row.referral_no.slice(-12)}}</el-button></el-tooltip>
              <small>{{row.appointment_no}}</small>
            </template>
          </el-table-column>
          <el-table-column label="目标院区 / 服务" min-width="170">
            <template #default="{row}">{{campusName(row.target_campus_id)}}<small>{{row.department}} · {{row.service}}</small></template>
          </el-table-column>
          <el-table-column label="登记时间" min-width="150">
            <template #default="{row}">{{dateText(row.created_at)}}</template>
          </el-table-column>
          <el-table-column label="登记人" prop="owner" min-width="100"/>
          <el-table-column label="状态" width="125">
            <template #default="{row}"><el-tag :type="colors[row.status]">{{ states[row.status] }}</el-tag></template>
          </el-table-column>
          <el-table-column label="操作" fixed="right" width="195">
            <template #default="{row}">
              <el-button link type="primary" @click="show(row.id)">详情</el-button>
              <el-button v-for="a in actions(row)" :key="a" link :type="danger(a)?'danger':'primary'" @click="preview(a,row)">{{labels[a]}}</el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>
      <el-tab-pane label="到场办理" name="arrivals">
        <Arrivals @handover="openHandover" v-if="tab==='arrivals'" ref="arrivals" :patient="patient" :receiver="receiver" :appointment="linked" :focus="arrivalFocus" />
      </el-tab-pane>
      <el-tab-pane label="材料与行政交接" name="handovers">
        <Handovers v-if="tab==='handovers'" ref="handovers" :desk="desk" :patient="patient" :receiver="receiver"
          :appointment="linked" :arrival="handoverArrival"/>
      </el-tab-pane>
      <el-tab-pane v-if="desk || receiver" label="履约核对" name="fulfillment">
        <Fulfillment v-if="tab==='fulfillment'" ref="fulfillment" :desk="desk"/>
      </el-tab-pane>
      <el-tab-pane label="检查申请与组合预约" name="exams">
        <el-tag v-if="linked" closable @close="reset">原预约 {{original?.number || linked}}</el-tag>
        <Exams @arrival="openArrival" v-if="tab==='exams'" ref="exams" :desk="desk" :patient="patient" :receiver="receiver" :appointment="linked" />
      </el-tab-pane>
      <el-tab-pane v-if="editable" label="检查资源管理" name="resources">
        <Resources v-if="tab==='resources'" ref="resources" :campuses="campuses"/>
      </el-tab-pane>
      <el-tab-pane label="院区服务目录" name="catalog">
        <Catalog :campuses="campuses" :rows="catalog" :editable="editable" @refresh="load" />
      </el-tab-pane>
    </el-tabs>

    <el-dialog v-model="detailOpen" title="转介详情" width="min(620px,96vw)">
      <el-descriptions v-if="detail" :column="1" border>
        <el-descriptions-item label="转介单号">{{detail.referral_no}}</el-descriptions-item>
        <el-descriptions-item label="原预约">{{detail.appointment_no}} · {{detail.department}}</el-descriptions-item>
        <el-descriptions-item label="院区">{{campusName(detail.source_campus_id)}} → {{campusName(detail.target_campus_id)}}</el-descriptions-item>
        <el-descriptions-item label="服务">{{detail.service}} · v{{detail.service_version}}</el-descriptions-item>
        <el-descriptions-item label="受理条件">{{detail.conditions}}</el-descriptions-item>
        <el-descriptions-item label="登记">{{detail.owner}} · {{dateText(detail.created_at)}}</el-descriptions-item>
        <el-descriptions-item label="当前状态">{{states[detail.status]}} · {{next[detail.status]}}</el-descriptions-item>
        <el-descriptions-item v-if="detail.confirmed_at" label="患者确认">{{dateText(detail.confirmed_at)}}</el-descriptions-item>
        <el-descriptions-item v-if="detail.receiver" label="接收岗">{{detail.receiver}} · {{dateText(detail.decided_at)}}</el-descriptions-item>
        <el-descriptions-item v-if="detail.reason" label="拒收原因">{{detail.reason}}</el-descriptions-item>
      </el-descriptions>
      <template #footer><el-button v-if="detail?.status==='ACCEPTED'" type="primary" @click="openArrival(detail.referral_no)">到场办理</el-button><el-button @click="detailOpen=false">关闭</el-button></template>
    </el-dialog>

    <el-dialog v-model="confirmOpen" :title="labels[plan.action]+' · 操作预览'" width="min(540px,96vw)" :close-on-click-modal="false">
      <el-alert v-if="formError" type="error" :title="formError" @close="formError=''" />
      <el-descriptions :column="1" border>
        <el-descriptions-item label="原预约">{{plan.number}}</el-descriptions-item>
        <el-descriptions-item label="目标院区">{{campusName(plan.target_campus_id)}}</el-descriptions-item>
        <el-descriptions-item label="服务">{{plan.service}} · v{{plan.service_version}}</el-descriptions-item>
        <el-descriptions-item label="受理条件">{{plan.conditions}}</el-descriptions-item>
        <el-descriptions-item label="操作后">{{states[outcome[plan.action]]}}</el-descriptions-item>
      </el-descriptions>
      <el-alert type="info" show-icon :closable="false" :title="plan.effect"/>
      <el-input v-if="plan.action==='reject'" v-model.trim="reason" placeholder="请填写拒收原因" type="textarea" maxlength="300" show-word-limit/>
      <template #footer>
        <el-button :disabled="saving" @click="confirmOpen=false">取消</el-button>
        <el-button :type="danger(plan.action)?'danger':'primary'" :loading="saving" @click="submit">{{plan.action==='confirm'?'授权并提交':'确定'+labels[plan.action]}}</el-button>
      </template>
    </el-dialog>
  </main>
</template>

<script setup>
import useUserStore from '@/store/modules/user'
import { ElMessage, ElMessageBox } from 'element-plus'
import { clinicRequest } from '@/api/clinic'
import Catalog from './Catalog.vue'
import Fulfillment from './Fulfillment.vue'
import Handovers from './Handovers.vue'
import Arrivals from './Arrivals.vue'
import Exams from './Exams.vue'
import Resources from './Resources.vue'
import { request } from './request'

const user=useUserStore(), route=useRoute(), router=useRouter()
const paperOpen=ref(false),paperNo=ref(''),paperItem=ref('')
async function savePaper() {
  try {
    await request('/exam-intakes',{appointment_id:appointment.value,service_id:service.value,request_no:paperNo.value,item_name:paperItem.value})
    receipt.value='已登记 '+paperNo.value+'，可在门诊智能助手中核对或草拟转介。'
    paperOpen.value=false
    paperNo.value=paperItem.value=''
  } catch(e) { ElMessage.error(e.message) }
}
async function readDraft(no) {
  try {
    if (!no) no=(await ElMessageBox.prompt('请输入草稿号','核对草稿')).value?.trim()
    if (!/^DF[a-f0-9]{32}$/.test(no)) throw new Error('请核对草稿号')
    const d=await request('/referral-drafts/'+no)
    if (!appointments.value.some(a=>a.id===d.appointment_id) || !catalog.value.some(s=>s.id===d.service_id && s.active))
      throw new Error('原预约或服务版本已变化，请重新核对。')
    linked.value=appointment.value=d.appointment_id
    service.value=d.service_id
    receipt.value='草稿 '+no+' · '+d.request_no+' · '+d.item_name+' · '+d.desired+'，请前台核对后另行登记。'
    await search()
  } catch(e) { if(e.message) ElMessage.error(e.message) }
}
const desk=user.roles.includes('qf_desk'), patient=user.roles.includes('qf_patient'), receiver=user.roles.includes('qf_receiver')
const editable=desk && user.permissions.includes('clinic:catalog')
const states={WAIT_PATIENT:'待患者确认',SUBMITTED:'待院区接收',ACCEPTED:'已接收',REJECTED:'已拒收',WITHDRAWN:'已撤回'}
const colors={WAIT_PATIENT:'warning',SUBMITTED:'primary',ACCEPTED:'success',REJECTED:'danger',WITHDRAWN:'info'}
const next={WAIT_PATIENT:'患者核对并确认',SUBMITTED:'目标院区处理',ACCEPTED:'可凭人工申请办理检查预约',REJECTED:'请联系登记前台',WITHDRAWN:'已结束'}
const labels={create:'登记转介',confirm:'确认转介',withdraw:'撤回',accept:'接收',reject:'拒收'}
const outcome={create:'WAIT_PATIENT',confirm:'SUBMITTED',accept:'ACCEPTED',reject:'REJECTED',withdraw:'WITHDRAWN'}
const tab=ref('list'), busy=ref(false), saving=ref(false), error=ref(''), receipt=ref('')
const fulfillment=ref()
const handovers=ref(), handoverArrival=ref()
function openHandover(id) {
  handoverArrival.value=id
  tab.value='handovers'
}
const arrivals=ref(), arrivalFocus=ref('')
function openArrival(no) {
  detailOpen.value=false
  arrivalFocus.value=no
  tab.value='arrivals'
}
const exams=ref(), resources=ref()
const rows=ref([]), catalog=ref([]), campuses=ref([]), appointments=ref([])
const appointment=ref(), service=ref(), linked=ref(), filters=ref({}), applied=ref('')
const detail=ref(), detailOpen=ref(false), confirmOpen=ref(false), plan=ref({}), formError=ref(''), reason=ref('')
const original=computed(()=>appointments.value.find(a=>a.id===appointment.value))
const available=computed(()=>catalog.value.filter(s=>s.active!==false && s.active!==0 && s.department===original.value?.department &&
  campuses.value.find(c=>c.id===s.campus_id)?.code!=='MAIN'))
const campusName=id=>campuses.value.find(c=>c.id===id)?.name
const dateText=value=>value?.replace('T',' ').slice(0,16)
const danger=a=>['withdraw','reject'].includes(a)
function actions(row) {
  const options=[]
  if (patient && row.status==='WAIT_PATIENT') options.push('confirm')
  if (receiver && row.status==='SUBMITTED') options.push('accept','reject')
  if (row.can_withdraw && ['WAIT_PATIENT','SUBMITTED'].includes(row.status)) options.push('withdraw')
  return options
}
async function load() {
  if (tab.value==='fulfillment' && fulfillment.value) return fulfillment.value.load()
  if (tab.value==='handovers' && handovers.value) return handovers.value.load()
  if (tab.value==='arrivals' && arrivals.value) return arrivals.value.load()
  if (tab.value==='exams' && exams.value) return exams.value.load()
  if (tab.value==='resources' && resources.value) return resources.value.load()
  busy.value=true
  error.value=''
  try {
    const [sites,services,bookings]=await Promise.all([request('/campuses'),request(editable?'/management/campus-services':'/campus-services'),
      desk ? request('/management/appointments') : []])
    campuses.value=sites
    catalog.value=services
    appointments.value=bookings
    if (!available.value.some(s=>s.id===service.value)) service.value=null
    await search()
    if (route.query.referral) await show(Number(route.query.referral))
    if (desk && route.query.draft) await readDraft(route.query.draft)
  } catch(e) { error.value=e.message }
  finally { busy.value=false }
}
async function search() {
  const params=new URLSearchParams()
  for (const [key,value] of Object.entries({...filters.value,appointment_id:linked.value})) if(value) params.set(key,value)
  busy.value=true
  error.value=''
  try {
    rows.value=await request('/referrals?'+params)
    applied.value=params.toString()
  } catch(e) { rows.value=[]; error.value=e.message }
  finally { busy.value=false }
}
function reset() {
  filters.value={}
  if (route.query.appointment || route.query.draft || route.query.referral) router.replace({path:route.path})
  else if (linked.value) { linked.value=appointment.value=service.value=null; search() }
  else search()
}
async function show(id) {
  detail.value=null
  try {
    detail.value=await request('/referrals/'+id)
    detailOpen.value=true
  } catch(e) { error.value=e.message }
}
async function preview(action,row) {
  const path=row?'/referrals/'+row.id:'/referrals'
  try {
    const p=await request(path+'/preview',row?{action}:{appointment_id:appointment.value,service_id:service.value})
    plan.value={...p,path:row?path+'/'+action:path,number:row?.appointment_no || original.value.number,
      service:row?.service || catalog.value.find(s=>s.id===p.service_id).name,
      conditions:p.conditions || row?.conditions,request_id:crypto.randomUUID()}
    reason.value=formError.value=''
    confirmOpen.value=true
  } catch(e) { error.value=e.message }
}
async function submit() {
  const {path,action,preview_id,expected_version,request_id}=plan.value
  if (action==='reject' && !reason.value) { formError.value='请填写拒收原因'; return }
  saving.value=true
  try {
    const result=await request(path,{preview_id,expected_version,request_id,reason:reason.value})
    receipt.value=result.referral_no+' · '+states[result.status]+' · '+next[result.status]
    confirmOpen.value=false
    await search()
  } catch(e) { formError.value=e.message }
  finally { saving.value=false }
}
async function download() {
  try {
    const response=await clinicRequest('/referrals/export?'+applied.value)
    const link=document.createElement('a')
    link.href=URL.createObjectURL(await response.blob())
    link.download='转介记录.csv'
    link.click()
    URL.revokeObjectURL(link.href)
  } catch(e) { error.value=e.message }
}
watch(()=>route.fullPath,()=>{
  if (route.path!=='/clinic/referrals') return
  linked.value=appointment.value=desk && Number(route.query.appointment) || undefined
  service.value=null
  tab.value='list'
  load()
},{immediate:true})
</script>

<style scoped>
.workspace{padding:24px clamp(16px,3vw,48px);background:#f5f8f6;min-height:calc(100vh - 84px)}
header,.toolbar,.create,.workspace :deep(.toolbar){display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:16px}
header{justify-content:space-between;color:var(--el-text-color-secondary);font-size:14px}
h1{font-size:25px;color:#193d35;margin:0 0 8px}
.create{background:var(--el-bg-color);padding:16px;border-radius:6px;border:1px solid var(--el-border-color-lighter)}
.create .el-select{flex:1;min-width:220px}
.toolbar .el-button+.el-button{margin-left:0}
small{display:block;color:var(--el-text-color-secondary);font-size:12px}
.el-alert{margin:12px 0}
.el-table{margin-top:12px}
</style>
