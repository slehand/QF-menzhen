<template>
  <div class="toolbar">
    <el-select v-model="campus" placeholder="全部院区" clearable style="width:170px">
      <el-option v-for="c in campuses" :key="c.id" :label="c.name" :value="c.id"/>
    </el-select>
    <el-radio-group v-model="mode">
      <el-radio-button value="slots">资源时段</el-radio-button>
      <el-radio-button value="resources">资源清单</el-radio-button>
    </el-radio-group>
    <el-button type="primary" icon="Plus" @click="edit(false)">新增资源</el-button>
    <el-button type="primary" plain @click="edit(true)">添加时段</el-button>
  </div>
  <el-alert v-if="error" :title="error" type="error" @close="error=''"/>
  <el-table :key="mode" :data="visible" stripe empty-text="暂无资源，请添加">
    <el-table-column prop="campus" label="院区" min-width="110"/>
    <el-table-column label="类型" width="80"><template #default="{row}">{{kinds[row.kind]}}</template></el-table-column>
    <el-table-column prop="name" label="资源名称" min-width="125"/>
    <template v-if="mode==='slots'">
      <el-table-column label="服务时段" min-width="210">
        <template #default="{row}">{{period(row)}}</template>
      </el-table-column>
      <el-table-column prop="capacity" label="容量" width="70"/>
      <el-table-column prop="held" label="保留" width="70"/>
      <el-table-column prop="booked" label="已约" width="70"/>
      <el-table-column prop="remaining" label="余量" width="70"/>
    </template>
    <el-table-column label="状态" width="105">
      <template #default="{row}">
        <el-tag :type="row.active && row.enabled!==false?'success':'info'">{{row.enabled===false?'资源停用':row.active?'启用':'停用'}}</el-tag>
      </template>
    </el-table-column>
    <el-table-column label="操作" width="80" fixed="right">
      <template #default="{row}">
        <el-button link :type="row.active?'danger':'primary'" @click="toggle(row)">{{row.active?'停用':'启用'}}</el-button>
      </template>
    </el-table-column>
  </el-table>
  <el-dialog v-model="open" :title="slot?'添加时段':'新增资源'" width="min(500px,96vw)">
    <el-alert v-if="formError" type="error" :title="formError" @close="formError=''"/>
    <el-form label-width="85px">
      <el-form-item label="所属院区">
        <el-select v-model="form.campus_id" @change="form.resource_id=null">
          <el-option v-for="c in campuses" :key="c.id" :value="c.id" :label="c.name"/>
        </el-select>
      </el-form-item>
      <template v-if="slot">
        <el-form-item label="资源">
          <el-select v-model="form.resource_id">
            <el-option v-for="r in resources.filter(r=>r.active && r.campus_id===form.campus_id)" :key="r.id"
              :value="r.id" :label="kinds[r.kind]+' · '+r.name"/>
          </el-select>
        </el-form-item>
        <el-form-item label="服务日期"><el-date-picker v-model="day" value-format="YYYY-MM-DD" :clearable="false"/></el-form-item>
        <el-form-item label="时段"><el-time-picker v-model="times" is-range format="HH:mm" value-format="HH:mm:ss" :clearable="false"/></el-form-item>
        <el-form-item label="容量"><el-input-number v-model="form.capacity" :min="1" :max="100" :precision="0"/></el-form-item>
        <el-alert type="info" :closable="false" title="同一组合的设备、场地、人员需设置相同起止时间。"/>
      </template>
      <template v-else>
        <el-form-item label="类型"><el-radio-group v-model="form.kind"><el-radio v-for="(name,k) in kinds" :key="k" :value="k">{{name}}</el-radio></el-radio-group></el-form-item>
        <el-form-item label="名称"><el-input v-model.trim="form.name" maxlength="60"/></el-form-item>
      </template>
    </el-form>
    <template #footer>
      <el-button @click="open=false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="save">保存</el-button>
    </template>
  </el-dialog>
</template>
<script setup>
import { ElMessage, ElMessageBox } from 'element-plus'
import { request, kinds, period } from './request'
defineProps(['campuses'])
const mode=ref('slots'), campus=ref(), resources=ref([]), slots=ref([])
const slot=ref(false), form=ref({}), times=ref([]), day=ref(), open=ref(false), saving=ref(false)
const error=ref(''), formError=ref('')
const visible=computed(()=>(mode.value==='slots'?slots.value:resources.value).filter(r=>!campus.value || r.campus_id===campus.value))
async function load() {
  error.value=''
  try {
    resources.value=await request('/exam-resources')
    slots.value=await request('/resource-slots')
  } catch(e) { error.value=e.message }
}
function edit(isSlot) {
  slot.value=isSlot
  form.value={campus_id:campus.value||undefined,kind:'EQUIPMENT',capacity:1}
  times.value=['11:00:00','11:30:00']
  day.value=''
  open.value=true
  formError.value=''
}
async function save() {
  saving.value=true
  try {
    const body={...form.value}
    if (!body.campus_id || (slot.value && (!day.value || !body.resource_id))) throw new Error('请补齐院区、资源及日期')
    if (slot.value) {
      body.begins=day.value+'T'+times.value[0]
      body.ends=day.value+'T'+times.value[1]
    }
    await request(slot.value?'/resource-slots':'/exam-resources',body)
    mode.value=slot.value?'slots':'resources'
    campus.value=body.campus_id
    open.value=false
    ElMessage.success('保存成功')
    await load()
  } catch(e) { formError.value=e.message }
  finally { saving.value=false }
}
async function toggle(r) {
  const path=mode.value==='slots'?'/resource-slots/':'/exam-resources/'
  try { await ElMessageBox.confirm((r.active?'停用':'启用')+' '+r.name+' '+(r.begins?period(r):'全部时段')+'？','变更可用状态') }
  catch { return }
  try {
    await request(path+r.id,{active:!r.active,expected_version:r.version},'PUT')
    await load()
  } catch(e) { error.value=e.message }
}
onMounted(load)
defineExpose({load})
</script>
