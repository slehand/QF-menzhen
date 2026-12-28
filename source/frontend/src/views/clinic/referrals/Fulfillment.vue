<template>
  <div class="toolbar">
    <el-date-picker v-model="range" type="daterange" range-separator="至" value-format="YYYY-MM-DD" :clearable="false"/>
    <el-button type="primary" :loading="busy" @click="load()">实时核对</el-button>
    <template v-if="desk">
      <el-button :disabled="busy" @click="load('freeze')">保存核对快照</el-button>
      <el-select v-model="chosen" placeholder="读取本人历史快照" style="width:270px" @change="load('history')">
        <el-option v-for="h in history" :key="h.id" :label="date(h.as_of)+' · '+h.id.slice(-6)" :value="h.id"/>
      </el-select>
    </template>
  </div>
  <el-alert v-if="error" type="error" :title="error" @close="error=''"/>
  <template v-if="report">
    <p>{{report.from}} 至 {{report.to}} · {{report.rule_version}} · {{report.snapshot_id?'固定快照 '+report.snapshot_id:'实时结果'}} · 截至 {{date(report.as_of)}}</p>
    <small>按当前岗位可见范围计算。百分比为分子除以分母，分母为零时显示 —。点击指标查看逐单依据。</small>
    <div class="metrics">
      <button v-for="m in report.metrics" :key="m.key" :class="{active:key===m.key}" @click="key=m.key">
        {{m.title}}
        <strong>{{m.percent==null?'—':m.percent+'%'}}</strong>
        {{m.numerator}} / {{m.denominator}} · 排除 {{m.excluded}} · 拒绝 {{m.rejected}}
      </button>
    </div>
    <el-alert :title="active.rule" type="info" show-icon :closable="false"/>
    <el-table :data="details" empty-text="本期无可见记录">
      <el-table-column prop="no" label="业务凭证 / 申请号" min-width="300"/>
      <el-table-column label="统计时间" width="175"><template #default="{row}">{{date(row.occurred)}}</template></el-table-column>
      <el-table-column label="状态" min-width="145"><template #default="{row}">{{states[row.status] || row.status}} · v{{row.version}}</template></el-table-column>
      <el-table-column label="计入方式" min-width="115"><template #default="{row}">{{!row.included?'排除':row.success?'分子及分母':'仅分母'}}</template></el-table-column>
      <el-table-column label="院区 ID" prop="campus_id" width="88"/>
    </el-table>
  </template>
</template>

<script setup>
import { request } from './request'
const props=defineProps(['desk'])
const day=d=>[d.getFullYear(),d.getMonth()+1,d.getDate()].map(x=>String(x).padStart(2,'0')).join('-')
const date=t=>t.replace('T',' ').slice(0,19)
const now=new Date()
const range=ref([day(new Date(now.getFullYear(),now.getMonth(),1)),day(now)])
const key=ref('referral'),report=ref(),busy=ref(false),error=ref(''),history=ref([]),chosen=ref()
const states={ACCEPTED:'已接收',SUBMITTED:'已提交',WAIT_PATIENT:'待确认',WITHDRAWN:'已撤回',REJECTED:'已拒绝',
  REQUESTED:'待预约',HELD:'已保留',EXPIRED:'已过期',RELEASED:'已释放',CONFIRMED:'已确认',ARRIVED:'已到场',
  ASSIGNED:'待报到',NO_SHOW:'未到场',RESCHEDULED:'已改期',COMPLETED:'行政交接完成',PENDING_AUTH:'待授权',
  PARTIAL_COMPLETED:'部分结案',PENDING_RECEIVE:'待接收',NEED_SUPPLEMENT:'待补交',PARTIAL_ACCEPTED:'部分接收'}
const active=computed(()=>report.value.metrics.find(m=>m.key===key.value))
const details=computed(()=>report.value.details.filter(r=>r.metric===key.value))
async function load(mode) {
  if (busy.value) return
  busy.value=true
  error.value=''
  report.value=null
  try {
    const [from,to]=range.value
    const path='/fulfillment/snapshots'
    const data=mode==='history'?await request(path+'/'+chosen.value):
      mode==='freeze'?await request(path,{from,to}):await request('/fulfillment/summary?'+new URLSearchParams({from,to}))
    report.value=data
    range.value=[data.from,data.to]
    chosen.value=data.snapshot_id
    if (props.desk) history.value=await request(path)
  } catch(e) { error.value=e.message }
  finally { busy.value=false }
}
onMounted(load)
defineExpose({load})
</script>

<style scoped>
.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:14px;margin:18px 0}
button{border:1px solid var(--el-border-color);border-radius:8px;padding:16px;background:var(--el-bg-color);color:var(--el-text-color-regular);text-align:left;cursor:pointer}
button.active,button:hover{border-color:var(--el-color-primary);background:var(--el-color-primary-light-9)}
strong{display:block;font-size:24px;margin:10px 0;color:var(--el-color-primary)}
small{color:var(--el-text-color-secondary)}
</style>
