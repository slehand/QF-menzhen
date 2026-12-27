<template>
  <div class="toolbar">
    <el-select v-model="campus" placeholder="全部院区" clearable style="width:190px">
      <el-option v-for="c in campuses" :key="c.id" :label="c.name" :value="c.id" />
    </el-select>
    <el-button v-if="editable" type="primary" icon="Plus" @click="edit()">新增服务</el-button>
  </div>
  <el-table :data="rows.filter(s => !campus || s.campus_id===campus)" stripe empty-text="暂无开放服务">
    <el-table-column prop="campus" label="院区" min-width="120" />
    <el-table-column label="服务项目" min-width="170">
      <template #default="{row}">{{ row.name }} <small>v{{ row.version }}</small></template>
    </el-table-column>
    <el-table-column label="科室 / 医生" min-width="130">
      <template #default="{row}">{{row.department}} · {{row.doctor}}</template>
    </el-table-column>
    <el-table-column label="每日受理" width="130">
      <template #default="{row}">{{row.begins.slice(0,5)}} – {{row.ends.slice(0,5)}}</template>
    </el-table-column>
    <el-table-column prop="conditions" label="受理条件" min-width="220" />
    <el-table-column v-if="editable" label="状态" width="80">
      <template #default="{row}"><el-tag :type="row.active?'success':'info'">{{row.active?'启用':'停用'}}</el-tag></template>
    </el-table-column>
    <el-table-column v-if="editable" label="操作" width="75" fixed="right">
      <template #default="{row}"><el-button link type="primary" @click="edit(row)">编辑</el-button></template>
    </el-table-column>
  </el-table>
  <el-dialog v-model="open" :title="form.id?'编辑服务':'新增服务'" width="min(540px,96vw)" destroy-on-close>
    <el-alert v-if="error" type="error" :title="error" @close="error=''" />
    <el-form label-width="90px" :model="form" @submit.prevent>
      <el-form-item label="院区" required>
        <el-select v-model="form.campus_id" :disabled="!!form.id">
          <el-option v-for="c in campuses" :key="c.id" :label="c.name" :value="c.id" />
        </el-select>
      </el-form-item>
      <el-form-item label="服务名称" required><el-input v-model.trim="form.name" maxlength="80" placeholder="输入服务名称" /></el-form-item>
      <el-form-item label="科室医生" required>
        <el-select v-model="form.doctor_id" placeholder="选择科室与医生">
          <el-option v-for="d in doctors" :key="d.id" :label="d.department+' · '+d.name" :value="d.id" />
        </el-select>
      </el-form-item>
      <el-form-item label="受理时段" required>
        <el-time-picker v-model="times" is-range format="HH:mm" value-format="HH:mm:ss" :clearable="false" />
      </el-form-item>
      <el-form-item label="受理条件" required><el-input v-model.trim="form.conditions" type="textarea" :rows="3" maxlength="300" show-word-limit /></el-form-item>
      <el-form-item label="启用"><el-switch v-model="form.active" /></el-form-item>
    </el-form>
    <el-alert v-if="form.id" type="info" :closable="false" title="保存后发布新版本，已办结转介保留原规则。"/>
    <template #footer>
      <el-button @click="open=false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="save">保存服务</el-button>
    </template>
  </el-dialog>
</template>
<script setup>
import { ElMessage } from 'element-plus'
import { request } from './request'
const props=defineProps(['campuses','rows','editable'])
const emit=defineEmits(['refresh'])
const campus=ref(), form=ref({}), times=ref([]), doctors=ref([])
const open=ref(false), saving=ref(false), error=ref('')
async function edit(row) {
  error.value=''
  form.value=row ? {...row,active:!!row.active} : {campus_id:campus.value || undefined,active:true}
  times.value=row ? [row.begins,row.ends] : ['08:00:00','17:00:00']
  open.value=true
  try { doctors.value=await request('/management/doctors') }
  catch(e) { error.value=e.message }
}
async function save() {
  const {id,campus_id,doctor_id,name,conditions,active,version}=form.value
  const [begins,ends]=times.value
  if (!campus_id || !doctor_id || !name || !conditions || begins>=ends) {
    error.value='请填写必填项，结束时间应晚于开始时间。'
    return
  }
  saving.value=true
  try {
    const result=await request('/management/campus-services'+(id?'/'+id:''),{
      campus_id,doctor_id,name,conditions,active,begins,ends,expected_version:version
    },id?'PUT':'POST')
    ElMessage.success('服务已保存，当前版本 v'+result.version)
    open.value=false
    emit('refresh')
  } catch(e) { error.value=e.message }
  finally { saving.value=false }
}
</script>
