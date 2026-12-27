<template>
  <main class="clinic-home">
    <section class="clinic-hero" aria-labelledby="clinic-title">
      <div class="hero-text">
        <p class="hero-label">青枫门诊</p>
        <h1 id="clinic-title">智能挂号与就诊服务</h1>
        <p class="hero-description">查询出诊安排和实时余号，了解报到指引，在线办理与管理本人的门诊预约。</p>
        <RouterLink v-if="auth.hasPermi('clinic:chat')" class="hero-button" to="/clinic/assistant">
          进入门诊智能助手 <el-icon><ArrowRight /></el-icon>
        </RouterLink>
      </div>
      <div class="flow-panel">
        <h2>如何办理预约</h2>
        <ol>
          <li v-for="(step, index) in steps" :key="step.title">
            <span aria-hidden="true" class="step-number">{{ index + 1 }}</span>
            <div>
              <strong>{{ step.title }}</strong>
              <p>{{ step.detail }}</p>
            </div>
          </li>
        </ol>
      </div>
    </section>

    <section class="home-section" aria-labelledby="services-title">
      <h2 id="services-title">门诊服务</h2>
      <div class="service-grid">
        <article v-for="service in services" :key="service.title" class="service-card">
          <el-icon class="service-icon"><component :is="service.icon" /></el-icon>
          <h3>{{ service.title }}</h3>
          <p>{{ service.detail }}</p>
        </article>
      </div>
      <nav v-if="auth.hasPermiOr(['clinic:operations', 'clinic:audit'])" class="staff-links" aria-label="工作入口">
        <RouterLink v-if="auth.hasPermi('clinic:operations')" to="/clinic/operations">
          门诊业务管理 <el-icon><ArrowRight /></el-icon>
        </RouterLink>
        <RouterLink v-if="auth.hasPermi('clinic:audit')" to="/clinic/audit">
          对话审计 <el-icon><ArrowRight /></el-icon>
        </RouterLink>
      </nav>
    </section>

    <section class="support-section" aria-labelledby="support-title">
      <div>
        <h2 id="support-title">支持青枫门诊实训项目</h2>
        <p>如愿意支持本实训项目，可自愿扫码。挂号和就诊请通过门诊服务渠道办理。</p>
      </div>
      <div class="support-codes">
        <button v-for="code in supportCodes" :key="code.label" type="button" @click="openCode(code)">
          <img :src="code.image" :alt="code.label + '项目支持二维码'" />
          <span>{{ code.label }}</span>
        </button>
      </div>
    </section>

    <el-dialog v-model="codeVisible" :title="activeCode ? activeCode.label + ' · 项目支持' : '项目支持'" width="min(420px, 92vw)">
      <img v-if="activeCode" class="full-code" :src="activeCode.image" :alt="activeCode.label + '项目支持二维码'" />
    </el-dialog>
  </main>
</template>

<script setup>
import { ArrowRight, Calendar, ChatDotRound, Tickets } from '@element-plus/icons-vue'
import auth from '@/plugins/auth'
import alipay from '@/assets/images/qf-support-alipay.jpg'
import wechat from '@/assets/images/qf-support-wechat.jpg'

const steps = [
  { title: '查询排班', detail: '按科室、日期或医生了解可用场次。' },
  { title: '核对预览', detail: '确认就诊日期、时段和费用等信息。' },
  { title: '提交确认', detail: '办理成功后，可以查看本人预约凭证。' }
]

const services = [
  { icon: ChatDotRound, title: '就诊咨询', detail: '查询报到地点、就诊材料和门诊服务规则。' },
  { icon: Calendar, title: '医生排班', detail: '查看可预约时段、医生和当前余号。' },
  { icon: Tickets, title: '预约管理', detail: '办理挂号、核对凭证，或按规则取消本人预约。' }
]

const supportCodes = [{ label: '支付宝', image: alipay }, { label: '微信支付', image: wechat }]
const activeCode = ref(null)
const codeVisible = ref(false)

function openCode(code) {
  activeCode.value = code
  codeVisible.value = true
}
</script>

<style scoped>
.clinic-home {
  --surface: #fff;
  --page: #f4f8f6;
  --ink: #122f2a;
  --muted: #4b6660;
  --line: #dce9e3;
  --accent: #166759;
  --soft: #e7f3ed;
  min-height: calc(100vh - 85px);
  padding: clamp(16px, 3vw, 42px);
  color: var(--ink);
  background: var(--page);
}

:global(html.dark) .clinic-home {
  --surface: #1b2926;
  --page: #131e1b;
  --ink: #e2f2ea;
  --muted: #aec5bb;
  --line: #345047;
  --accent: #a0e2cd;
  --soft: #29433b;
}

.clinic-hero,
.home-section,
.support-section {
  max-width: 1240px;
  margin-inline: auto;
}

.clinic-hero {
  display: grid;
  grid-template-columns: minmax(0, 1.45fr) minmax(280px, 1fr);
  gap: clamp(20px, 4vw, 56px);
  align-items: center;
  padding: clamp(24px, 4vw, 56px);
  border-radius: 24px;
  background: linear-gradient(125deg, #103b33 10%, #1a6152 100%);
  color: #fff;
}

.hero-label {
  margin: 0 0 14px;
  color: #a6e0c9;
  font-size: 14px;
  font-weight: 700;
  letter-spacing: .14em;
}

.clinic-hero h1 {
  margin: 0;
  font-size: clamp(31px, 4vw, 58px);
  line-height: 1.15;
  letter-spacing: -.03em;
}

.hero-description {
  max-width: 35em;
  margin: 20px 0 26px;
  color: #d5e9e0;
  font-size: 16px;
  line-height: 1.8;
}

.hero-button,
.staff-links a {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 9px;
  border-radius: 10px;
  font-weight: 600;
}

.hero-button {
  padding: 12px 16px;
  background: #e3f5eb;
  color: #113f34;
}

.hero-button:hover {
  background: #fff;
}

.flow-panel {
  padding: 23px;
  border: 1px solid rgb(219 250 234 / .28);
  border-radius: 16px;
  background: rgb(255 255 255 / .09);
}

.flow-panel h2,
.home-section h2,
.support-section h2 {
  margin: 0 0 16px;
  font-size: 21px;
}

.flow-panel ol {
  display: grid;
  gap: 15px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.flow-panel li {
  display: flex;
  gap: 12px;
  align-items: flex-start;
}

.step-number {
  display: grid;
  width: 27px;
  height: 27px;
  flex: none;
  place-items: center;
  border-radius: 50%;
  background: #c8eddc;
  color: #104a3b;
  font-size: 13px;
  font-weight: 700;
}

.flow-panel p {
  margin: 3px 0 0;
  color: #dcf0e7;
  font-size: 13px;
  line-height: 1.6;
}

.home-section {
  margin-top: 29px;
}

.service-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
}

.service-card,
.support-section {
  border: 1px solid var(--line);
  border-radius: 16px;
  background: var(--surface);
}

.service-card {
  padding: 20px;
}

.service-icon {
  width: 36px;
  height: 36px;
  border-radius: 9px;
  background: var(--soft);
  color: var(--accent);
  font-size: 20px;
}

.service-card h3 {
  margin: 14px 0 7px;
  font-size: 17px;
}

.service-card p,
.support-section p {
  margin: 0;
  color: var(--muted);
  font-size: 14px;
  line-height: 1.7;
}

.staff-links {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 16px;
}

.staff-links a {
  padding: 9px 12px;
  background: var(--soft);
  color: var(--accent);
}

.support-section {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 22px;
  margin-top: 24px;
  padding: 22px;
}

.support-section h2 {
  margin-bottom: 6px;
}

.support-codes {
  display: flex;
  gap: 12px;
}

.support-codes button {
  display: grid;
  gap: 6px;
  justify-items: center;
  padding: 7px 7px 8px;
  border: 1px solid var(--line);
  border-radius: 9px;
  background: var(--surface);
  color: var(--ink);
  font-size: 13px;
  cursor: pointer;
}

.support-codes button:hover {
  border-color: var(--accent);
}

.support-codes img {
  display: block;
  width: 90px;
  height: 124px;
  object-fit: contain;
}

.full-code {
  display: block;
  max-width: 100%;
  max-height: min(680px, 70vh);
  margin: auto;
}

.clinic-home a:focus-visible,
.support-codes button:focus-visible {
  outline: 2px solid #3eac91;
  outline-offset: 3px;
}

@media (max-width: 760px) {
  .clinic-hero,
  .service-grid {
    grid-template-columns: 1fr;
  }
}
</style>
