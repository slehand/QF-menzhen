<template>
  <div class="toolbar">
    <el-button v-if="desk" type="primary" icon="Plus" @click="register">登记检查申请</el-button>
    <el-radio-group v-model="history" @change="load">
      <el-radio-button :value="false">人工申请</el-radio-button>
      <el-radio-button :value="true">预约记录</el-radio-button>
    </el-radio-group>
    <el-button type="warning" plain icon="Download" @click="download">导出</el-button>
    <span v-if="receiver">仅显示患者已单独授权的检查摘要</span>
  </div>
  <el-alert v-if="error" type="error" :title="error" @close="error=''"/>
  <el-alert v-if="receipt" type="success" :title="receipt" @close="receipt=''"/>
  <el-table v-loading="loading" :data="rows" stripe :empty-text="history?'暂无组合预约记录':'暂无可见检查申请'">
    <el-table-column label="申请号 / 项目" min-width="155">
      <template #default="{row}">{{row.request_no}}<small>{{row.item_name}}</small></template>
    </el-table-column>
    <el-table-column label="院区 / 原预约" min-width="135">
      <template #default="{row}">{{row.campus}}<small>{{row.appointment_no}}</small></template>
    </el-table-column>
    <el-table-column label="组合时段" min-width="190">
      <template #default="{row}">{{row.begins?period(row):'尚未选择'}}
        <small v-if="row.status==='HELD'">剩余 {{countdown(row)}} · 到期整组释放</small>
      </template>
    </el-table-column>
    <el-table-column label="状态" width="100">
      <template #default="{row}"><el-tag :type="row.status==='HELD'?'warning':row.status==='CONFIRMED'?'success':'info'">{{states[row.status]}}</el-tag></template>
    </el-table-column>
    <el-table-column label="操作" :width="receiver?90:270" fixed="right">
      <template #default="{row}">
        <el-button link type="primary" @click="inspect(row)">详情</el-button>
        <template v-if="!receiver">
          <el-button v-if="!history && ['REQUESTED','EXPIRED','RELEASED'].includes(row.status)" link type="primary" @click="choose(row)">选择时段</el-button>
          <template v-if="row.status==='HELD'">
            <el-button v-if="patient" link type="primary" @click="inspect(row,'confirm')">确认预约</el-button>
            <el-button link type="danger" @click="inspect(row,'release')">释放</el-button>
          </template>
          <el-button v-if="patient && !history" link type="primary" @click="share(row)">{{row.shared?'撤销授权':'授权接收岗'}}</el-button>
        </template>
      </template>
    </el-table-column>
  </el-table>

  <el-dialog v-model="open" :title="titles[action]" width="min(610px,96vw)" destroy-on-close :close-on-click-modal="false">
    <el-alert v-if="message" type="error" :title="message" @close="message=''"/>
    <template v-if="action==='register'">
      <el-alert title="仅登记已有的教学检查申请，不开具医嘱。请按人工申请填写。" type="info" :closable="false"/>
      <el-form label-width="96px">
        <el-form-item label="已接收转介" required>
          <el-select v-model="form.referral_id" filterable no-data-text="请先完成转介接收">
            <el-option v-for="r in accepted" :key="r.id" :value="r.id"
              :label="r.appointment_no+' · '+r.department+' · '+r.service+' · RF…'+r.referral_no.slice(-8)"/>
          </el-select>
        </el-form-item>
        <el-form-item label="人工申请号" required><el-input v-model.trim="form.request_no" placeholder="例如 EX-001" maxlength="40"/></el-form-item>
        <el-form-item label="申请项目" required><el-input v-model.trim="form.item_name" placeholder="按人工申请原文登记" maxlength="80"/></el-form-item>
      </el-form>
    </template>
    <template v-else>
      <el-descriptions :column="1" border>
        <el-descriptions-item label="申请">{{detail.request_no}} · {{detail.item_name}}</el-descriptions-item>
        <el-descriptions-item label="原挂号">{{detail.appointment_no}} · {{detail.campus}}</el-descriptions-item>
        <el-descriptions-item label="转介">{{detail.referral_no}} · v{{detail.service_version}}</el-descriptions-item>
        <template v-if="!['choose','hold'].includes(action)">
          <el-descriptions-item label="状态">{{states[detail.status]}}</el-descriptions-item>
          <el-descriptions-item v-if="detail.booking_no" label="预约凭证">{{detail.booking_no}}</el-descriptions-item>
          <el-descriptions-item v-if="detail.begins" label="时段">{{period(detail)}}</el-descriptions-item>
          <el-descriptions-item v-if="detail.status==='HELD'" label="保留至">{{dateText(detail.expires_at)}}</el-descriptions-item>
          <el-descriptions-item v-if="detail.confirmed_at" label="确认时间">{{dateText(detail.confirmed_at)}}</el-descriptions-item>
        </template>
        <el-descriptions-item v-if="action==='hold'" label="时段">{{period(plan.items[0])}}</el-descriptions-item>
        <el-descriptions-item v-for="r in (action==='hold'?plan.items:detail.items)" :key="r.kind" :label="kinds[r.kind]">{{r.name}} × 1</el-descriptions-item>
      </el-descriptions>
      <el-form v-if="action==='choose'" label-width="80px" class="choose">
        <el-form-item label="检查时段">
          <el-select v-model="selected" placeholder="选择时段" @change="pick">
            <el-option v-for="g in groups" :key="g.label" :value="g.label" :label="g.label+(g.missing?' · 缺'+g.missing:'')" :disabled="!!g.missing"/>
          </el-select>
        </el-form-item>
        <el-form-item v-for="(label,k) in kinds" :key="k" :label="label">
          <el-select v-model="picked[k]" :placeholder="'选择'+label">
            <el-option v-for="r in choices.filter(s=>s.kind===k)" :key="r.id" :label="r.name+' · 余 '+r.remaining" :value="r.id"/>
          </el-select>
        </el-form-item>
        <el-alert type="info" :closable="false" title="预览不占用资源，三个必需资源齐全后才可整组保留。"/>
      </el-form>
      <el-alert v-if="action==='hold'" type="info" :closable="false"
        :title="'预览通过，尚未占用。整组保留最多 '+duration(plan.hold_seconds)+'，请患者在到期前确认。'"/>
      <el-alert v-if="action==='confirm'" type="warning" :closable="false" title="确认后同时占用设备、场地和人员，各一份。"/>
      <el-alert v-if="action==='release'" type="warning" :closable="false" title="释放后这三个资源可供其他患者预约，原挂号保持不变。"/>
    </template>
    <template #footer>
      <el-button v-if="action==='detail' && detail?.status==='CONFIRMED'" type="primary" @click="emit('arrival',detail.booking_no)">到场办理</el-button>
      <el-button :disabled="saving" @click="open=false">关闭</el-button>
      <el-button v-if="action==='hold'" :disabled="saving" @click="action='choose'; message=''">重新选择</el-button>
      <el-button v-if="action!=='detail'" :loading="saving" :type="action==='release'?'danger':'primary'" @click="submit">{{buttons[action]}}</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
const emit=defineEmits(['arrival'])
import { ElMessageBox } from 'element-plus'
import { clinicRequest } from '@/api/clinic'
import { request,kinds,period } from './request'
const props=defineProps(['desk','patient','receiver','appointment'])
const states={REQUESTED:'待预约',HELD:'已保留',CONFIRMED:'已确认',RELEASED:'已释放',EXPIRED:'已过期'}
const titles={register:'登记检查申请',choose:'组合预约 · 选择资源',hold:'组合预约 · 核对预览',confirm:'患者确认预约',release:'释放组合时段',detail:'检查申请与预约详情'}
const buttons={register:'登记申请',choose:'预览组合',hold:'整组保留',confirm:'确定预约',release:'确定释放'}
const rows=ref([]), accepted=ref([]), history=ref(false), loading=ref(false), error=ref(''), receipt=ref('')
const form=ref({}), detail=ref({}), plan=ref({}), action=ref(''), open=ref(false), saving=ref(false), message=ref('')
const groups=ref([]), selected=ref(''), picked=ref({}), requestId=ref('')
const choices=computed(()=>groups.value.find(g=>g.label===selected.value)?.slots || [])
const now=ref(Date.now()), loaded=ref(Date.now())
const path=computed(()=>history.value?'/exam-bookings':'/exam-requests')
const filter=computed(()=>props.appointment?'?appointment_id='+props.appointment:'')
const dateText=value=>value?.replace('T',' ').slice(0,19)
const duration=seconds=>seconds%60===0?seconds/60+' 分钟':seconds+' 秒'
function seconds(row) { return Math.max(0,row.remaining_seconds-Math.floor((now.value-loaded.value)/1000)) }
function countdown(row) {
  const left=seconds(row)
  return Math.floor(left/60)+':'+String(left%60).padStart(2,'0')
}
async function load() {
  loading.value=true
  error.value=''
  try {
    rows.value=await request(path.value+filter.value)
    now.value=loaded.value=Date.now()
  } catch(e) { rows.value=[]; error.value=e.message }
  finally { loading.value=false }
}
function start(mode) {
  action.value=mode
  open.value=true
  message.value=''
  requestId.value=crypto.randomUUID()
}
async function register() {
  try {
    accepted.value=await request('/referrals?status=ACCEPTED'+(props.appointment?'&appointment_id='+props.appointment:''))
    if (!accepted.value.length) throw new Error('请先为原挂号办理转介并由目标院区接收。')
    form.value={referral_id:accepted.value.length===1?accepted.value[0].id:undefined}
    start('register')
  } catch(e) { error.value=e.message }
}
function pick() {
  picked.value=Object.fromEntries(Object.keys(kinds).map(k=>[k,choices.value.find(r=>r.kind===k)?.id]))
}
async function choose(row) {
  try {
    const slots=await request('/exam-requests/'+row.id+'/slots')
    const byTime=new Map()
    for (const s of slots) {
      const label=period(s)
      if (!byTime.has(label)) byTime.set(label,[])
      if (s.remaining>0) byTime.get(label).push(s)
    }
    groups.value=Array.from(byTime,([label,slots])=>({label,slots,
      missing:Object.keys(kinds).filter(k=>!slots.some(r=>r.kind===k)).map(k=>kinds[k]).join('、')}))
    selected.value=groups.value.find(g=>!g.missing)?.label
    pick()
    detail.value={...row,items:[]}
    start('choose')
    if (!selected.value) message.value='没有三个资源都可用的时段，请联系前台。'
  } catch(e) { error.value=e.message }
}
async function inspect(row,mode='detail') {
  try {
    detail.value=await request(row.booking_id?'/exam-bookings/'+row.booking_id:'/exam-requests/'+row.id)
    start(mode!=='detail' && detail.value.status!=='HELD'?'detail':mode)
  } catch(e) { error.value=e.message }
}
async function share(row) {
  try {
    await ElMessageBox.confirm(row.shared?'撤销后接收岗将无法查看这张申请和预约记录。':
      '允许目标院区接收岗查看本申请及预约行政摘要，不含检查报告。','检查信息授权')
  } catch { return }
  try {
    await request('/exam-requests/'+row.id+'/share',{request_id:crypto.randomUUID(),expected_version:row.version,shared:!row.shared})
    await load()
  } catch(e) { error.value=e.message }
}
async function submit() {
  saving.value=true
  message.value=''
  try {
    const r=detail.value, request_id=requestId.value
    let result
    if (action.value==='register') {
      if (!form.value.referral_id) throw new Error('请选择已接收转介。')
      result=await request('/exam-requests',{...form.value,request_id})
      history.value=false
    } else if (action.value==='choose') {
      plan.value=await request('/exam-bookings/preview',{exam_id:r.id,slot_ids:Object.values(picked.value)})
      action.value='hold'
      return
    } else if (action.value==='hold') {
      result=await request('/exam-bookings/hold',{request_id,preview_id:plan.value.preview_id,expected_version:plan.value.expected_version})
    } else {
      result=await request('/exam-bookings/'+r.booking_id+'/'+action.value,{request_id,preview_id:r.preview_id,expected_version:r.booking_version})
    }
    receipt.value=(result.booking_no || result.note)+' · '+states[result.status]
    open.value=false
    await load()
  } catch(e) { message.value=e.message }
  finally { saving.value=false }
}
async function download() {
  try {
    const response=await clinicRequest(path.value+'/export'+filter.value)
    const link=document.createElement('a')
    link.href=URL.createObjectURL(await response.blob())
    link.download=history.value?'检查预约.csv':'检查申请.csv'
    link.click()
    URL.revokeObjectURL(link.href)
  } catch(e) { error.value=e.message }
}
let timer
onMounted(()=>{
  load()
  timer=setInterval(()=>{
    now.value=Date.now()
    if (!loading.value && rows.value.some(r=>r.status==='HELD' && !seconds(r))) {
      receipt.value=''
      load()
    }
  },1000)
})
onUnmounted(()=>clearInterval(timer))
watch(filter,load)
defineExpose({load})
</script>
<style scoped>
small{display:block;color:var(--el-text-color-secondary);font-size:12px}
.el-alert,.choose{margin:14px 0}
</style>
