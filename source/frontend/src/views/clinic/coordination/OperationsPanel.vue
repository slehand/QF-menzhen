<template>
  <section class="ops">
    <header>
      <div><h2>异常处置工作台</h2><p>固定统计时点，核对证据，复核执行结果。</p></div>
      <el-button :loading="busy" @click="load">查询结果</el-button>
    </header>
    <div class="filters">
      <el-date-picker v-model="date" type="date" value-format="YYYY-MM-DD" :clearable="false" aria-label="业务日期" />
      <el-select v-model="stage" clearable placeholder="处理阶段" style="width:145px">
        <el-option v-for="s in stages" :key="s" :label="label(s)" :value="s"/>
      </el-select>
      <el-input v-model="owner" clearable placeholder="负责人账号编号" style="width:155px"/>
      <el-select v-model="category" clearable placeholder="异常类别" style="width:155px">
        <el-option v-for="s in kinds" :key="s" :label="label(s)" :value="s"/>
      </el-select>
      <el-button type="primary" :loading="busy" @click="action('scan',{id:null,version:0})">新建核对批次</el-button>
      <el-button :loading="busy" @click="scanNotices">扫描到期通知</el-button>
    </div>
    <el-alert v-if="message" show-icon type="success" :title="message"/>
    <el-alert v-if="error" show-icon type="error" :title="error"/>
    <h3>科室复盘</h3>
    <el-table :data="data.stats?.departments || []">
      <el-table-column prop="name" label="科室" width="95"/>
      <el-table-column prop="affected" label="受影响预约"/>
      <el-table-column prop="entered" label="进入改约流程"/>
      <el-table-column prop="rebooked" label="改约成功"/>
      <el-table-column label="改约成功率"><template #default="{ row }">{{ ratio(row.rebooked,row.entered) }}</template></el-table-column>
      <el-table-column prop="waiting" label="待联系（未结案）" min-width="145"/>
      <el-table-column prop="first_contact_pending" label="其中待首次联系" min-width="135"/>
      <el-table-column label="明细" width="85"><template #default="{row}"><el-button link @click="drill(row.id)">下钻</el-button></template></el-table-column>
    </el-table>
    <p v-if="data.stats">临期闭环 {{ data.stats.batch.closed }}/{{ data.stats.batch.due }}（{{ ratio(data.stats.batch.closed,data.stats.batch.due) }}）
      · 已签到 {{ data.stats.visits.checked_in }} · 未到诊 {{ data.stats.visits.no_show }}
      <el-button link @click="drill()">全部脱敏明细</el-button>
    </p>
    <h3>差异与处理</h3>
    <el-table :data="data.issues || []">
      <el-table-column prop="id" label="差异单" width="85"/>
      <el-table-column prop="business_id" label="业务号" width="90"/>
      <el-table-column label="类别" width="130"><template #default="{ row }">{{ label(row.issue_kind) }}</template></el-table-column>
      <el-table-column label="阶段" width="110"><template #default="{ row }">{{ label(row.status) }}</template></el-table-column>
      <el-table-column prop="owner_id" label="责任人" width="85"/>
      <el-table-column prop="as_of" label="统计时点" min-width="130"/>
      <el-table-column label="操作" min-width="175"><template #default="{row}">
        <el-button link @click="detail(row.id)">查看证据</el-button>
        <el-button link v-for="step in possible(row.status)" :key="step" @click="prompt(step,row)">{{ label(step) }}</el-button>
      </template></el-table-column>
    </el-table>
    <h3>通知与回执</h3>
    <el-table :data="data.notices || []">
      <el-table-column prop="id" label="任务号" width="85"/>
      <el-table-column prop="business_id" label="业务号" width="90"/>
      <el-table-column prop="business_version" label="版本" width="70"/>
      <el-table-column label="状态" width="110"><template #default="{ row }">{{ label(row.status) }}</template></el-table-column>
      <el-table-column prop="attempts" label="发送次数" width="95"/>
      <el-table-column prop="last_error" label="异常" min-width="150"/>
      <el-table-column prop="receipt" label="回执" min-width="140"/>
    </el-table>
    <el-dialog v-model="visible" :title="title" width="min(900px,95vw)">
      <el-button v-if="exportable" @click="exportDetail">导出脱敏明细</el-button>
      <p v-if="detailData?.issue">原始证据、最新记录和事件时间线</p>
      <pre>{{ JSON.stringify(detailData,null,2) }}</pre>
    </el-dialog>
  </section>
</template>

<script setup>
import { ElMessageBox } from 'element-plus'
import { clinicRequest } from '@/api/clinic'
import useUserStore from '@/store/modules/user'
const roles=useUserStore().roles
const desk=roles.some(r=>['admin','qf_desk'].includes(r))
const reviewer=roles.some(r=>['admin','qf_reviewer'].includes(r))
const date=ref(new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date()))
const stage=ref('')
const owner=ref('')
const category=ref('')
const busy=ref(false)
const message=ref('')
const error=ref('')
const data=ref({})
const detailData=ref(null), visible=ref(false), title=ref(''), exportable=ref(false)
const pending=new Map()
const stages=['OPEN','ASSIGNED','PROPOSED','APPROVED','EXECUTED','VERIFIED','CLOSED','ESCALATED']
const kinds=['MISSING_LINK','STATE_MISMATCH','AMOUNT_MISMATCH','COUNT_MISMATCH','NOTICE_RECOVERY']
const labels={
  OPEN:'待分派',ASSIGNED:'办理中',PROPOSED:'待审核',APPROVED:'已审核',EXECUTED:'待复核',VERIFIED:'复核通过',
  CLOSED:'已关闭',ESCALATED:'已升级',QUEUED:'待发送',RETRY:'待重试',UNKNOWN:'结果未知',SENT:'已送达',SUPERSEDED:'已失效',
  MISSING_LINK:'关联缺失',STATE_MISMATCH:'状态不一致',AMOUNT_MISMATCH:'金额不一致',COUNT_MISMATCH:'数量不一致',NOTICE_RECOVERY:'通知待恢复',
  assign:'分派',propose:'提案',review:'审核',execute:'执行',verify:'复核',close:'关闭',escalate:'升级','take-over':'接管'
}
const label=x=>labels[x]||x
const ratio=(a,b)=>Number(b)?((a/b)*100).toFixed(1)+'%':'—'
function possible(status) {
  const next={ OPEN:desk?'assign':'',ASSIGNED:desk?'propose':'',PROPOSED:reviewer?'review':'',
    APPROVED:desk?'execute':'',EXECUTED:reviewer?'verify':'',VERIFIED:reviewer?'close':'',ESCALATED:desk?'take-over':'' }
  return [next[status], desk&&!['ESCALATED','CLOSED'].includes(status)?'escalate':''].filter(Boolean)
}
async function request(path,options) {
  const response=await clinicRequest('/operations-v4'+path,options)
  const body=await response.json()
  if (body?.code && body.code!==200) throw new Error(body.msg||body.message)
  return body
}
async function load() {
  error.value=''
  const q=new URLSearchParams({date:date.value})
  if(stage.value) q.set('stage',stage.value)
  if(owner.value.trim()) q.set('owner',owner.value.trim())
  if(category.value) q.set('category',category.value)
  try { data.value=await request('?'+q) } catch(e) { error.value=e.message }
}
async function action(name,row,extra) {
  if(busy.value) return
  busy.value=true
  error.value=''
  const input={action:name,business_id:row.id,expected_version:row.version,business_day:date.value,...extra}
  const key=JSON.stringify(input)
  if(!pending.has(key)) pending.set(key,crypto.randomUUID().replaceAll('-',''))
  try {
    const outcome=await request('/actions',{method:'POST',body:JSON.stringify({...input,request_id:pending.get(key)})})
    pending.delete(key)
    await load()
    message.value='已记录 '+label(outcome.status)+' · 追踪编号 '+outcome.trace_id
  } catch(e) { error.value=e.message }
  finally { busy.value=false }
}
async function prompt(name,row) {
  try {
    const {value}=await ElMessageBox.prompt('填写处理依据、证据或关闭说明',label(name),{
      inputValidator: t=>typeof t==='string' && t.trim().length>0 && t.length<=350 || '请输入 1 至 350 个字符'
    })
    const args={note:value.trim()}
    if(['assign','escalate','take-over'].includes(name)) {
      const result=await ElMessageBox.prompt('填写负责人的系统用户编号，留空为当前账号','岗位分派',{
        inputValidator:t=>!t||/^\d+$/.test(t)||'请使用数字编号'
      })
      if(result.value) args.owner_id=Number(result.value)
    }
    if(name==='propose') {
      const {value:proposal}=await ElMessageBox.prompt('通知补发填写 NOTICE_RETRY，证据复核填写 VERIFY_ONLY','选择动作',{
        inputValidator:t=>['NOTICE_RETRY','VERIFY_ONLY'].includes(t)||'请输入受支持的动作'
      })
      args.proposal=proposal
    }
    await action(name,row,args)
  } catch { /* 取消操作 */ }
}
async function scanNotices() {
  try { await request('/scan-notices',{method:'POST'}); await load() }
  catch(e){ error.value=e.message }
}
async function detail(id) {
  try {
    detailData.value=await request('/issues/'+id)
    title.value='核对差异与事件'; exportable.value=false; visible.value=true
  } catch(e){ error.value=e.message }
}
async function drill(id) {
  try {
    detailData.value=await request('/drill?'+new URLSearchParams({date:date.value,...(id?{department:id}:{})}))
    title.value='统计明细 · '+date.value; exportable.value=true; visible.value=true
  } catch(e){ error.value=e.message }
}
function exportDetail() {
  const url=URL.createObjectURL(new Blob([JSON.stringify(detailData.value,null,2)],{type:'application/json'}))
  const link=document.createElement('a')
  link.href=url
  link.download='门诊核对明细-'+date.value+'.json'
  link.click()
  setTimeout(()=>URL.revokeObjectURL(url),1000)
}
watch([date,stage,category],load)
load()
</script>

<style scoped>
.ops { padding:10px 0 22px }
.ops header,.filters { display:flex; flex-wrap:wrap; align-items:center; gap:12px }
.ops header { justify-content:space-between }
.ops h2 { margin:0; color:#14705e }
.ops p { color:var(--el-text-color-secondary) }
.filters { margin:16px 0 }
.el-alert { margin:8px 0 }
pre { background:var(--el-fill-color-light); border-radius:8px; padding:14px; max-height:58vh; overflow:auto; white-space:pre-wrap; }
</style>
