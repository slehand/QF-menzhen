<template>
  <main class="workspace">
    <h1>门诊业务管理</h1>
    <el-alert v-if="error" :title="error" type="error" show-icon @close="error=''" />
    <el-tabs v-model="tab" @tab-change="reload">
      <el-tab-pane label="医生排班" name="schedules" />
      <el-tab-pane label="预约挂号" name="appointments" />
      <el-tab-pane v-if="canEdit" label="药品批次" name="batches" />
    </el-tabs>
    <div class="toolbar">
      <el-button v-if="canEdit && tab !== 'appointments'" type="primary" @click="edit(null)">新增{{ tab === 'batches' ? '批次' : '排班' }}</el-button>
      <el-button :loading="loading" @click="reload">刷新</el-button>
    </div>
    <el-table v-loading="loading" :data="rows" stripe row-key="id" empty-text="暂无记录">
      <el-table-column v-for="col in columns[tab]" :key="col[0]" :prop="col[0]" :label="col[1]" :min-width="col[2] || 100">
        <template #default="{ row }">
          <el-tag v-if="col[0] === 'status' || col[0] === 'active'" :type="tagType(row[col[0]])">{{ format(row[col[0]]) }}</el-tag>
          <span v-else>{{ row[col[0]] }}</span>
        </template>
      </el-table-column>
      <el-table-column v-if="tab === 'appointments'" label="操作" width="110" fixed="right">
        <template #default="{ row }"><el-button link type="primary" @click="appointment=row">预约详情</el-button></template>
      </el-table-column>
      <el-table-column v-else-if="canEdit" label="操作" width="155">
        <template #default="{ row }">
          <el-button link type="primary" @click="edit(row)">编辑</el-button>
          <el-button v-if="tab === 'batches' || row.active" link type="danger" @click="remove(row)">{{ tab === 'batches' ? '删除' : '停用' }}</el-button>
        </template>
      </el-table-column>
    </el-table>
    <el-dialog :model-value="!!appointment" title="预约详情" width="min(540px, 96vw)" @close="appointment=null">
      <el-descriptions v-if="appointment" :column="1" border>
        <el-descriptions-item v-for="[key,label] in columns.appointments" :key="key" :label="label">{{ format(appointment[key]) }}</el-descriptions-item>
      </el-descriptions>
      <template #footer>
        <el-button @click="appointment=null">关闭</el-button>
        <el-button v-if="user.roles.includes('qf_desk')" type="primary" @click="openReferrals">跨院区服务协同</el-button>
      </template>
    </el-dialog>
    <el-dialog v-model="dialog" :title="dialogTitle" width="min(560px, 96vw)">
      <el-alert v-if="formError" :title="formError" type="error" show-icon @close="formError=''" />
      <el-form label-width="92px" :model="form" @submit.prevent="save">
        <template v-if="tab==='schedules'">
          <el-form-item label="医生"><el-select v-model="form.doctorId" :disabled="!!form.id">
            <el-option v-for="d in references" :key="d.id" :label="d.department + ' · ' + d.name" :value="d.id" />
          </el-select></el-form-item>
          <el-form-item label="排班日期"><input v-model="form.date" type="date" required /></el-form-item>
          <el-form-item label="开始时间"><input v-model="form.start" type="time" required /></el-form-item>
          <el-form-item label="结束时间"><input v-model="form.end" type="time" required /></el-form-item>
          <el-form-item label="容量"><el-input-number v-model="form.capacity" :min="1" :max="500" /></el-form-item>
          <el-form-item label="挂号费"><el-input-number v-model="form.fee" :min="0" :max="999999.99" :precision="2" /></el-form-item>
        </template>
        <template v-else>
          <el-form-item label="模拟物资"><el-select v-model="form.medicineId">
            <el-option v-for="d in references" :key="d.id" :label="d.name" :value="d.id" />
          </el-select></el-form-item>
          <el-form-item label="批号"><el-input v-model.trim="form.lot" maxlength="32" required /></el-form-item>
          <el-form-item label="有效期"><input v-model="form.expires" type="date" required /></el-form-item>
          <el-form-item label="库存数量"><el-input-number v-model="form.quantity" :min="0" :max="2147483647" /></el-form-item>
        </template>
        <el-form-item><el-button type="primary" native-type="submit" :loading="saving">保存</el-button><el-button @click="dialog=false">关闭</el-button></el-form-item>
      </el-form>
    </el-dialog>
  </main>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import useUserStore from '@/store/modules/user'
import { clinicRequest } from '@/api/clinic'

const user = useUserStore()
const router = useRouter()
const appointment = ref(null)
function openReferrals() {
  router.push({ path:'/clinic/referrals', query:{ appointment:appointment.value.id } })
  appointment.value = null
}
const canEdit = computed(() => user.roles.some(role => ['admin','qf_desk'].includes(role)))
const tab = ref('schedules')
const rows = ref([])
const references = ref([])
const loading = ref(false)
const saving = ref(false)
const dialog = ref(false)
const form = ref({})
const error = ref('')
const formError = ref('')
const columns = {
  schedules: [['department','科室'],['doctor','医生'],['date','日期',115],['start','开始'],['end','结束'],['capacity','容量'],['remaining','余号'],['fee','挂号费（元）'],['active','状态']],
  appointments: [['number','凭证号',230],['department','科室'],['doctor','医生'],['date','日期',115],['start','开始'],['status','状态']],
  batches: [['medicine','模拟物资'],['lot','批号'],['expires','有效期',115],['quantity','库存'],['days','剩余天数'],['status','状态']]
}
const dialogTitle = computed(() => (form.value.id ? '编辑' : '新增') + (tab.value === 'batches' ? '批次' : '排班'))
const captions = { BOOKED:'已预约', CANCELLED:'已取消', EXPIRING:'临期', EXPIRED:'已过期', NORMAL:'正常', true:'启用', false:'停用' }
function format(value) { return captions[value] || value }
function tagType(value) {
  if (value === 'EXPIRING') return 'warning'
  if (value === 'EXPIRED') return 'danger'
  return [true,'BOOKED','NORMAL'].includes(value) ? 'success' : 'info'
}
async function reload() {
  const selected = tab.value
  loading.value = true
  error.value = ''
  rows.value = []
  try {
    const data = await (await clinicRequest('/management/' + selected)).json()
    if (selected === tab.value) rows.value = Array.isArray(data) ? data : []
  } catch (e) { if (selected === tab.value) error.value = e.message }
  finally { if (selected === tab.value) loading.value = false }
}
async function edit(row) {
  try {
    const selected = tab.value
    const path = selected === 'batches' ? 'medicines' : 'doctors'
    references.value = await (await clinicRequest('/management/' + path)).json()
    if (selected !== tab.value) return
    form.value = row ? { ...row } : selected === 'batches' ? { quantity: 0 } : { capacity: 10, fee: 15 }
    formError.value = ''
    dialog.value = true
  } catch (e) { error.value = e.message }
}
async function save() {
  saving.value = true
  formError.value = ''
  try {
    const f = form.value
    const data = tab.value === 'batches'
      ? { medicineId: f.medicineId, lot: f.lot, expires: f.expires, quantity: f.quantity }
      : { doctorId: f.doctorId, date: f.date, start: f.start, end: f.end, capacity: f.capacity, fee: f.fee }
    await clinicRequest('/management/' + tab.value + (f.id ? '/' + f.id : ''), {
      method: f.id ? 'PUT' : 'POST', body: JSON.stringify(data)
    })
    dialog.value = false
    ElMessage.success('已保存')
    await reload()
  } catch (e) { formError.value = e.message }
  finally { saving.value = false }
}
async function remove(row) {
  try {
    await ElMessageBox.confirm(tab.value === 'batches' ? '删除此模拟药品批次？' : '停用此排班？', '确认操作')
  } catch { return }
  try {
    await clinicRequest('/management/' + tab.value + '/' + row.id, { method: 'DELETE' })
    await reload()
  } catch (e) { error.value = e.message }
}
onMounted(reload)
</script>

<style scoped>
.workspace{padding:25px clamp(15px,4vw,55px);background:#f5f8f6;min-height:calc(100vh - 84px)}h1{font-size:25px;color:#193d35;margin:0 0 23px}.toolbar{display:flex;gap:8px;margin:0 0 13px}.el-alert{margin-bottom:12px}input{border:1px solid #d6dfda;border-radius:5px;padding:5px 8px;color:#233d37}
</style>
