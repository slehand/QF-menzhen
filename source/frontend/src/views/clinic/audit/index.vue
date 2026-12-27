<template>
  <main class="workspace">
    <h1>对话审计</h1>
    <p>最近 100 轮 · 记录意图、事件、引用和工具结果。</p>
    <el-button :loading="loading" @click="reload">刷新</el-button>
    <el-alert v-if="error" :title="error" type="error" show-icon />
    <el-table :data="rows" stripe row-key="trace" empty-text="暂无审计记录">
      <el-table-column prop="created_at" label="时间" min-width="190" />
      <el-table-column prop="trace" label="追踪编号" min-width="170" />
      <el-table-column prop="subject" label="脱敏账号" min-width="170" />
      <el-table-column prop="intent" label="意图" min-width="95" />
      <el-table-column prop="events" label="事件" min-width="140" />
      <el-table-column prop="codes" label="业务码" min-width="140" />
      <el-table-column prop="sources" label="来源" min-width="90" />
      <el-table-column prop="tools" label="工具结果" min-width="145" />
    </el-table>
  </main>
</template>
<script setup>
import { onMounted, ref } from 'vue'
import { clinicRequest } from '@/api/clinic'
const rows = ref([])
const loading = ref(false)
const error = ref('')
async function reload() {
  loading.value = true
  error.value = ''
  try {
    const data = await (await clinicRequest('/audit')).json()
    if (!Array.isArray(data)) throw new Error(data.msg || '审计读取失败')
    rows.value = data
  } catch (e) { error.value = e.message }
  finally { loading.value = false }
}
onMounted(reload)
</script>
<style scoped>
.workspace{padding:25px clamp(15px,4vw,55px);background:#f5f8f6;min-height:calc(100vh - 84px)}h1{font-size:25px;color:#193d35;margin:0 0 10px}p{color:#4a635b}.el-button,.el-alert{margin-bottom:13px}
</style>
