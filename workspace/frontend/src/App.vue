<script setup>
import { onMounted, ref, watch } from 'vue'
import { fetchSummary, fetchTickets, updateStatus, STATUS_LABELS, NEXT_ACTIONS } from './api.js'

const TODAY = '2026-12-29'
const status = ref('')
const priority = ref('')
const keyword = ref('')
const page = ref(1)
const size = 10

const summary = ref(null)
const rows = ref([])
const total = ref(0)
const error = ref('')
const loading = ref(false)

async function loadSummary() {
  summary.value = await fetchSummary(TODAY)
}

async function loadTickets() {
  loading.value = true
  error.value = ''
  try {
    const data = await fetchTickets({
      status: status.value,
      priority: priority.value,
      q: keyword.value,
      page: page.value,
      size
    })
    rows.value = data.items
    total.value = data.total
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}

async function move(ticket, next) {
  error.value = ''
  try {
    await updateStatus(ticket.id, next)
    await Promise.all([loadSummary(), loadTickets()])
  } catch (e) {
    error.value = e.message
  }
}

watch([status, priority], () => {
  page.value = 1
  loadTickets()
})

onMounted(async () => {
  try {
    await loadSummary()
  } catch (e) {
    error.value = e.message
  }
  await loadTickets()
})
</script>

<template>
  <div class="wrap">
    <h2>Support Desk · 客服工单台</h2>

    <div v-if="error" class="err">{{ error }}</div>

    <div class="cards" v-if="summary">
      <div class="card"><div class="k">工单总数</div><div class="v">{{ summary.total }}</div></div>
      <div class="card"><div class="k">今日到期（{{ summary.date }}）</div><div class="v">{{ summary.dueToday }}</div></div>
      <div class="card"><div class="k">已逾期未闭环</div><div class="v">{{ summary.overdue }}</div></div>
      <div class="card"><div class="k">待处理 / 处理中</div>
        <div class="v">{{ summary.byStatus.open }} / {{ summary.byStatus.pending }}</div></div>
    </div>

    <div class="filters">
      <select v-model="status">
        <option value="">全部状态</option>
        <option value="open">待处理</option>
        <option value="pending">处理中</option>
        <option value="resolved">已解决</option>
        <option value="closed">已关闭</option>
      </select>
      <select v-model="priority">
        <option value="">全部优先级</option>
        <option value="urgent">紧急</option>
        <option value="high">高</option>
        <option value="normal">普通</option>
        <option value="low">低</option>
      </select>
      <input v-model="keyword" placeholder="搜索标题 / 客户" @keyup.enter="page = 1; loadTickets()" />
      <button class="ghost" @click="page = 1; loadTickets()">查询</button>
    </div>

    <table>
      <thead>
        <tr>
          <th>#</th><th>标题</th><th>客户</th><th>渠道</th><th>优先级</th><th>状态</th><th>负责人</th><th>到期</th><th></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="t in rows" :key="t.id">
          <td>{{ t.id }}</td>
          <td>{{ t.subject }}</td>
          <td>{{ t.customer }}</td>
          <td>{{ t.channel }}</td>
          <td><span class="tag" :class="t.priority">{{ t.priority }}</span></td>
          <td>{{ STATUS_LABELS[t.status] }}</td>
          <td>{{ t.assignee || '未分配' }}</td>
          <td>{{ t.dueAt.slice(0, 16).replace('T', ' ') }}</td>
          <td>
            <button v-for="n in NEXT_ACTIONS[t.status]" :key="n" class="ghost" @click="move(t, n)">
              → {{ STATUS_LABELS[n] }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td colspan="9">{{ loading ? '加载中…' : '暂无工单' }}</td>
        </tr>
      </tbody>
    </table>

    <div class="pager">
      <button class="ghost" :disabled="page <= 1" @click="page--; loadTickets()">上一页</button>
      <span>第 {{ page }} 页 / 共 {{ total }} 条</span>
      <button class="ghost" :disabled="page * size >= total" @click="page++; loadTickets()">下一页</button>
    </div>
  </div>
</template>
