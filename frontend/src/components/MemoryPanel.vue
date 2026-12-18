<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { MemoryItem, MemoryScope, MemorySourceItem, MemoryType } from '../types'

const props = defineProps<{
  characterId: string
  characterName: string
  active: boolean
}>()

const emit = defineEmits<{
  disputedCount: [count: number]
}>()

const memories = ref<MemoryItem[]>([])
const loading = ref(false)
const summarizing = ref(false)
const errorMsg = ref('')
const statusFilter = ref<'active' | 'disputed' | 'superseded' | 'archived'>('active')
const scopeFilter = ref<'all' | MemoryScope>('all')
const searchQuery = ref('')

// 来源展开缓存
const expandedSourceIds = ref<Record<number, boolean>>({})
const sourcesCache = ref<Record<number, MemorySourceItem[]>>({})
const loadingSourceIds = ref<Record<number, boolean>>({})

// 手动新增表单
const showAddForm = ref(false)
const addSaving = ref(false)
const addForm = ref<{
  scope: MemoryScope
  mem_type: MemoryType
  content: string
  importance: number
  event_at: string
}>({
  scope: 'user',
  mem_type: 'fact',
  content: '',
  importance: 0.75,
  event_at: '',
})

// 单条编辑状态
const editingId = ref<number | null>(null)
const editSaving = ref(false)
const editForm = ref<{
  content: string
  scope: MemoryScope
  mem_type: MemoryType
  importance: number
  as_supersede: boolean
}>({
  content: '',
  scope: 'user',
  mem_type: 'fact',
  importance: 0.75,
  as_supersede: false,
})

// 删除二次确认状态
const deletingId = ref<number | null>(null)
const deleteHard = ref(false)
const busyId = ref<number | null>(null)

const scopeLabels: Record<MemoryScope, string> = {
  self: '关于她',
  user: '关于我',
  shared: '共同经历',
  external_perception: '公众评价',
  unknown: '未分类',
}

const scopeBadgeClass: Record<MemoryScope, string> = {
  self: 'bg-indigo-50 text-indigo-700 border-indigo-200/80',
  user: 'bg-emerald-50 text-emerald-700 border-emerald-200/80',
  shared: 'bg-amber-50 text-amber-700 border-amber-200/80',
  external_perception: 'bg-pink-50 text-pink-700 border-pink-200/80',
  unknown: 'bg-neutral-100 text-neutral-600 border-neutral-200/80',
}

const typeLabels: Record<MemoryType, string> = {
  fact: '事实',
  preference: '偏好',
  episode: '经历',
  relationship: '关系',
  observation: '观察',
  daily_summary: '摘要',
}

const sourceTypeLabels: Record<string, string> = {
  chat: '聊天',
  manual: '手动录入',
  bilibili_replay: 'B站回放',
  bilibili_video: 'B站投稿',
  bilibili_dynamic: 'B站动态',
  bilibili_clip: 'B站切片',
  legacy: '历史记录',
}

const evidenceLabels: Record<string, string> = {
  direct_statement: '直接陈述',
  subtitle: '字幕原话',
  official_summary: 'AI总结',
  metadata: '简介元数据',
  audience_comment: '观众评论',
  inference: '推断',
}

const statusCounts = computed(() => {
  const counts = { active: 0, disputed: 0, superseded: 0, archived: 0 }
  for (const m of memories.value) {
    if (m.status in counts) {
      counts[m.status as keyof typeof counts] += 1
    }
  }
  return counts
})

const filteredMemories = computed(() => {
  const q = searchQuery.value.trim().toLowerCase()
  return memories.value.filter((m) => {
    if (m.status !== statusFilter.value) return false
    if (scopeFilter.value !== 'all' && m.scope !== scopeFilter.value) return false
    if (q && !m.content.toLowerCase().includes(q)) return false
    return true
  })
})

function formatDate(m: MemoryItem): string {
  const raw = m.event_at || m.observed_at || m.created_at
  return raw ? raw.slice(0, 10) : ''
}

async function loadMemories() {
  if (!props.characterId) return
  loading.value = true
  errorMsg.value = ''
  try {
    const res = await fetch(
      `/api/memories?character_id=${encodeURIComponent(props.characterId)}&status=all&limit=150`
    )
    if (!res.ok) throw new Error('加载记忆失败')
    memories.value = await res.json()
    emit('disputedCount', statusCounts.value.disputed)
  } catch (e: any) {
    errorMsg.value = e?.message || '加载记忆失败'
  } finally {
    loading.value = false
  }
}

watch(
  () => [props.characterId, props.active] as const,
  ([cid, isActive], prev) => {
    const prevCid = prev?.[0]
    if (cid !== prevCid) {
      expandedSourceIds.value = {}
      sourcesCache.value = {}
      editingId.value = null
      deletingId.value = null
      showAddForm.value = false
    }
    if (cid && (isActive || cid !== prevCid)) {
      loadMemories()
    }
  },
  { immediate: true }
)

async function toggleSources(memoryId: number) {
  const next = !expandedSourceIds.value[memoryId]
  expandedSourceIds.value[memoryId] = next
  if (!next || sourcesCache.value[memoryId]) return

  loadingSourceIds.value[memoryId] = true
  try {
    const res = await fetch(
      `/api/memories/${memoryId}/sources?character_id=${encodeURIComponent(props.characterId)}`
    )
    if (res.ok) {
      sourcesCache.value[memoryId] = await res.json()
    }
  } finally {
    loadingSourceIds.value[memoryId] = false
  }
}

async function handleCreate() {
  const text = addForm.value.content.trim()
  if (text.length < 2) {
    errorMsg.value = '请输入至少 2 个字的记忆内容'
    return
  }
  addSaving.value = true
  errorMsg.value = ''
  try {
    const res = await fetch('/api/memories', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        character_id: props.characterId,
        scope: addForm.value.scope,
        mem_type: addForm.value.mem_type,
        content: text,
        importance: addForm.value.importance,
        event_at: addForm.value.event_at.trim(),
      }),
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: '添加失败' }))
      throw new Error(err.detail || '添加失败')
    }
    addForm.value.content = ''
    addForm.value.event_at = ''
    showAddForm.value = false
    statusFilter.value = 'active'
    await loadMemories()
  } catch (e: any) {
    errorMsg.value = e?.message || '添加记忆失败'
  } finally {
    addSaving.value = false
  }
}

function startEdit(m: MemoryItem) {
  editingId.value = m.id
  deletingId.value = null
  editForm.value = {
    content: m.content,
    scope: m.scope,
    mem_type: m.mem_type,
    importance: m.importance,
    as_supersede: false,
  }
}

async function saveEdit(m: MemoryItem) {
  const text = editForm.value.content.trim()
  if (text.length < 2) {
    errorMsg.value = '记忆内容过短'
    return
  }
  editSaving.value = true
  errorMsg.value = ''
  try {
    const res = await fetch(`/api/memories/${m.id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        character_id: props.characterId,
        content: text,
        scope: editForm.value.scope,
        mem_type: editForm.value.mem_type,
        importance: editForm.value.importance,
        as_supersede: m.status === 'active' && editForm.value.as_supersede,
      }),
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: '保存失败' }))
      throw new Error(err.detail || '保存失败')
    }
    editingId.value = null
    delete sourcesCache.value[m.id]
    await loadMemories()
  } catch (e: any) {
    errorMsg.value = e?.message || '保存失败'
  } finally {
    editSaving.value = false
  }
}

async function handleToggleArchive(m: MemoryItem) {
  busyId.value = m.id
  errorMsg.value = ''
  try {
    const nextStatus = m.status === 'archived' ? 'active' : 'archived'
    const res = await fetch(`/api/memories/${m.id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        character_id: props.characterId,
        status: nextStatus,
      }),
    })
    if (!res.ok) throw new Error('状态更新失败')
    await loadMemories()
  } catch (e: any) {
    errorMsg.value = e?.message || '状态更新失败'
  } finally {
    busyId.value = null
  }
}

async function handleResolve(m: MemoryItem, resolution: 'keep_this' | 'keep_both') {
  busyId.value = m.id
  errorMsg.value = ''
  try {
    const res = await fetch(`/api/memories/${m.id}/resolve`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        character_id: props.characterId,
        resolution,
      }),
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: '裁决失败' }))
      throw new Error(err.detail || '裁决失败')
    }
    await loadMemories()
  } catch (e: any) {
    errorMsg.value = e?.message || '裁决失败'
  } finally {
    busyId.value = null
  }
}

function askDelete(m: MemoryItem) {
  deletingId.value = m.id
  deleteHard.value = false
  editingId.value = null
}

async function confirmDelete(m: MemoryItem) {
  busyId.value = m.id
  errorMsg.value = ''
  try {
    const qs = `character_id=${encodeURIComponent(props.characterId)}&hard=${deleteHard.value ? 'true' : 'false'}`
    const res = await fetch(`/api/memories/${m.id}?${qs}`, { method: 'DELETE' })
    if (!res.ok) throw new Error('删除失败')
    deletingId.value = null
    delete sourcesCache.value[m.id]
    await loadMemories()
  } catch (e: any) {
    errorMsg.value = e?.message || '删除失败'
  } finally {
    busyId.value = null
  }
}

async function handleSummarizeToday() {
  summarizing.value = true
  errorMsg.value = ''
  try {
    const res = await fetch(
      `/api/memories/summarize?character_id=${encodeURIComponent(props.characterId)}`,
      { method: 'POST' }
    )
    if (!res.ok) throw new Error('总结失败')
    await loadMemories()
  } catch (e: any) {
    errorMsg.value = e?.message || '总结今日对话失败'
  } finally {
    summarizing.value = false
  }
}
</script>

<template>
  <div class="flex-1 flex flex-col min-h-0">
    <!-- 顶部筛选区 -->
    <div class="px-4 pt-3 pb-2.5 border-b border-neutral-100 space-y-2 shrink-0 bg-white">
      <div class="flex flex-wrap gap-1.5">
        <button
          type="button"
          @click="statusFilter = 'active'"
          class="px-2.5 py-1 rounded-lg text-[11px] font-medium transition"
          :class="statusFilter === 'active' ? 'bg-indigo-600 text-white' : 'bg-neutral-100 text-neutral-600'"
        >
          生效中 ({{ statusCounts.active }})
        </button>
        <button
          type="button"
          @click="statusFilter = 'disputed'"
          class="px-2.5 py-1 rounded-lg text-[11px] font-medium transition"
          :class="
            statusFilter === 'disputed'
              ? 'bg-amber-500 text-white'
              : statusCounts.disputed > 0
                ? 'bg-amber-50 text-amber-700 border border-amber-200'
                : 'bg-neutral-100 text-neutral-600'
          "
        >
          待裁决 ({{ statusCounts.disputed }})
        </button>
        <button
          type="button"
          @click="statusFilter = 'superseded'"
          class="px-2.5 py-1 rounded-lg text-[11px] font-medium transition"
          :class="statusFilter === 'superseded' ? 'bg-neutral-700 text-white' : 'bg-neutral-100 text-neutral-600'"
        >
          历史版本 ({{ statusCounts.superseded }})
        </button>
        <button
          type="button"
          @click="statusFilter = 'archived'"
          class="px-2.5 py-1 rounded-lg text-[11px] font-medium transition"
          :class="statusFilter === 'archived' ? 'bg-neutral-700 text-white' : 'bg-neutral-100 text-neutral-600'"
        >
          已归档 ({{ statusCounts.archived }})
        </button>
      </div>

      <div class="flex gap-2">
        <select
          v-model="scopeFilter"
          class="text-xs rounded-lg border border-neutral-200 bg-neutral-50 px-2 py-1.5 text-neutral-700 focus:outline-none focus:border-indigo-400"
        >
          <option value="all">全部主体</option>
          <option value="self">关于{{ characterName }}</option>
          <option value="user">关于我</option>
          <option value="shared">共同经历</option>
          <option value="external_perception">公众评价</option>
          <option value="unknown">未分类</option>
        </select>
        <input
          v-model="searchQuery"
          type="text"
          placeholder="搜索记忆关键词..."
          class="flex-1 text-xs rounded-lg border border-neutral-200 bg-neutral-50 px-2.5 py-1.5 text-neutral-700 focus:outline-none focus:border-indigo-400"
        />
      </div>

      <p v-if="errorMsg" class="text-[11px] text-red-600 bg-red-50 px-2.5 py-1.5 rounded-lg">
        {{ errorMsg }}
      </p>
    </div>

    <!-- 手动新增表单（折叠） -->
    <div v-if="showAddForm" class="px-4 py-3 bg-indigo-50/50 border-b border-indigo-100 space-y-2 shrink-0">
      <div class="flex items-center justify-between">
        <span class="text-xs font-semibold text-indigo-800">手动录入长期记忆</span>
        <button type="button" @click="showAddForm = false" class="text-xs text-neutral-400 hover:text-neutral-600">
          收起
        </button>
      </div>
      <div class="grid grid-cols-2 gap-2">
        <select
          v-model="addForm.scope"
          class="text-xs rounded-lg border border-neutral-200 bg-white px-2 py-1.5 text-neutral-700"
        >
          <option value="user">关于我 (user)</option>
          <option value="self">关于{{ characterName }} (self)</option>
          <option value="shared">共同经历 (shared)</option>
          <option value="external_perception">公众评价</option>
        </select>
        <select
          v-model="addForm.mem_type"
          class="text-xs rounded-lg border border-neutral-200 bg-white px-2 py-1.5 text-neutral-700"
        >
          <option value="fact">事实</option>
          <option value="preference">偏好</option>
          <option value="episode">经历</option>
          <option value="relationship">关系</option>
          <option value="observation">观察</option>
        </select>
      </div>
      <textarea
        v-model="addForm.content"
        rows="2"
        placeholder="输入一条简洁明确的长期记忆，例如：用户最近在准备嵌入式语音硬件项目"
        class="w-full text-xs rounded-lg border border-neutral-200 bg-white px-2.5 py-1.5 text-neutral-800 focus:outline-none focus:border-indigo-400 resize-none"
      />
      <div class="flex items-center justify-between gap-2">
        <input
          v-model="addForm.event_at"
          type="text"
          placeholder="事件日期（可选 YYYY-MM-DD）"
          class="flex-1 text-[11px] rounded-lg border border-neutral-200 bg-white px-2 py-1 text-neutral-700"
        />
        <button
          type="button"
          :disabled="addSaving"
          @click="handleCreate"
          class="px-3 py-1.5 rounded-lg text-xs font-medium bg-indigo-600 text-white hover:bg-indigo-700 disabled:opacity-50"
        >
          {{ addSaving ? '保存中...' : '确认写入' }}
        </button>
      </div>
    </div>

    <!-- 记忆列表 -->
    <div class="flex-1 overflow-y-auto p-4 space-y-3">
      <div v-if="loading" class="text-center py-10 text-xs text-neutral-400">正在加载记忆...</div>

      <div v-else-if="filteredMemories.length === 0" class="text-center py-12 text-neutral-400 text-sm">
        当前筛选下暂无记忆<br />
        <span class="text-xs">可切换状态/主体，或点击下方手动添加</span>
      </div>

      <div
        v-for="m in filteredMemories"
        :key="m.id"
        class="p-3 rounded-xl border space-y-2"
        :class="
          m.status === 'disputed'
            ? 'bg-amber-50/40 border-amber-200'
            : 'bg-neutral-50 border-neutral-100'
        "
      >
        <!-- 元数据头部 -->
        <div class="flex items-center justify-between gap-2 text-[11px]">
          <div class="flex items-center flex-wrap gap-1.5">
            <span class="px-1.5 py-0.5 rounded border font-medium" :class="scopeBadgeClass[m.scope]">
              {{ m.scope === 'self' ? `关于${characterName}` : scopeLabels[m.scope] }}
            </span>
            <span class="px-1.5 py-0.5 rounded bg-white text-neutral-500 border border-neutral-200/70">
              {{ typeLabels[m.mem_type] || m.mem_type }}
            </span>
            <span class="text-neutral-400">{{ evidenceLabels[m.evidence_level] || m.evidence_level }}</span>
          </div>
          <span class="text-neutral-400 shrink-0">{{ formatDate(m) }}</span>
        </div>

        <!-- 正文或编辑框 -->
        <div v-if="editingId === m.id" class="space-y-2 pt-1">
          <textarea
            v-model="editForm.content"
            rows="3"
            class="w-full text-xs rounded-lg border border-indigo-300 bg-white px-2.5 py-1.5 text-neutral-800 focus:outline-none resize-none"
          />
          <div class="grid grid-cols-2 gap-2">
            <select
              v-model="editForm.scope"
              class="text-[11px] rounded-lg border border-neutral-200 bg-white px-2 py-1 text-neutral-700"
            >
              <option value="self">关于{{ characterName }}</option>
              <option value="user">关于我</option>
              <option value="shared">共同经历</option>
              <option value="external_perception">公众评价</option>
              <option value="unknown">未分类</option>
            </select>
            <select
              v-model="editForm.mem_type"
              class="text-[11px] rounded-lg border border-neutral-200 bg-white px-2 py-1 text-neutral-700"
            >
              <option value="fact">事实</option>
              <option value="preference">偏好</option>
              <option value="episode">经历</option>
              <option value="relationship">关系</option>
              <option value="observation">观察</option>
              <option value="daily_summary">摘要</option>
            </select>
          </div>
          <label v-if="m.status === 'active'" class="flex items-center gap-1.5 text-[11px] text-neutral-600 select-none">
            <input v-model="editForm.as_supersede" type="checkbox" class="rounded border-neutral-300" />
            <span>作为新版本修正（保留原记忆为历史版本）</span>
          </label>
          <div class="flex justify-end gap-2">
            <button
              type="button"
              @click="editingId = null"
              class="px-2.5 py-1 rounded-lg text-[11px] bg-white border border-neutral-200 text-neutral-600"
            >
              取消
            </button>
            <button
              type="button"
              :disabled="editSaving"
              @click="saveEdit(m)"
              class="px-2.5 py-1 rounded-lg text-[11px] bg-indigo-600 text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              {{ editSaving ? '保存中...' : '保存修改' }}
            </button>
          </div>
        </div>
        <p v-else class="text-xs text-neutral-800 leading-relaxed whitespace-pre-wrap">{{ m.content }}</p>

        <!-- 冲突提示与裁决按钮 -->
        <div
          v-if="m.status === 'disputed'"
          class="p-2 rounded-lg bg-amber-100/60 border border-amber-200/80 space-y-1.5"
        >
          <p class="text-[11px] text-amber-900">
            冲突待裁决{{ m.metadata?.conflict_reason ? `：${m.metadata.conflict_reason}` : '' }}
            <span v-if="m.metadata?.conflict_with?.length" class="text-amber-700">
              （关联记忆 #{{ m.metadata.conflict_with.join(', #') }}）
            </span>
          </p>
          <div class="flex gap-2">
            <button
              type="button"
              :disabled="busyId === m.id"
              @click="handleResolve(m, 'keep_this')"
              class="px-2.5 py-1 rounded-lg text-[11px] font-medium bg-amber-600 text-white hover:bg-amber-700 disabled:opacity-50"
            >
              保留此条
            </button>
            <button
              type="button"
              :disabled="busyId === m.id"
              @click="handleResolve(m, 'keep_both')"
              class="px-2.5 py-1 rounded-lg text-[11px] font-medium bg-white text-amber-800 border border-amber-300 hover:bg-amber-50 disabled:opacity-50"
            >
              两条都保留
            </button>
          </div>
        </div>

        <!-- 底部元信息与操作按钮 -->
        <div class="flex items-center justify-between gap-2 pt-0.5 text-[11px]">
          <button
            type="button"
            @click="toggleSources(m.id)"
            class="text-indigo-600 hover:text-indigo-800 font-medium"
          >
            {{ expandedSourceIds[m.id] ? '收起来源' : `${m.source_count || 1} 个来源 ▾` }}
          </button>

          <div class="flex items-center gap-2 text-neutral-500">
            <button
              v-if="m.status === 'active' || m.status === 'archived'"
              type="button"
              @click="startEdit(m)"
              class="hover:text-indigo-600"
            >
              编辑
            </button>
            <button
              v-if="m.status === 'active' || m.status === 'archived'"
              type="button"
              :disabled="busyId === m.id"
              @click="handleToggleArchive(m)"
              class="hover:text-neutral-800"
            >
              {{ m.status === 'archived' ? '恢复' : '归档' }}
            </button>
            <button type="button" @click="askDelete(m)" class="hover:text-red-600">删除</button>
          </div>
        </div>

        <!-- 删除二次确认条 -->
        <div
          v-if="deletingId === m.id"
          class="p-2 rounded-lg bg-red-50 border border-red-200/80 space-y-1.5 text-[11px]"
        >
          <p class="text-red-700 font-medium">确认删除这条记忆？</p>
          <label class="flex items-center gap-1.5 text-neutral-600 select-none">
            <input v-model="deleteHard" type="checkbox" class="rounded border-red-300" />
            <span>彻底物理删除（同步清除来源记录与全文索引）</span>
          </label>
          <div class="flex justify-end gap-2">
            <button
              type="button"
              @click="deletingId = null"
              class="px-2 py-0.5 rounded bg-white border border-neutral-200 text-neutral-600"
            >
              取消
            </button>
            <button
              type="button"
              :disabled="busyId === m.id"
              @click="confirmDelete(m)"
              class="px-2.5 py-0.5 rounded bg-red-600 text-white hover:bg-red-700 disabled:opacity-50"
            >
              确认删除
            </button>
          </div>
        </div>

        <!-- 多来源证据链展开 -->
        <div
          v-if="expandedSourceIds[m.id]"
          class="pt-2 border-t border-neutral-200/70 space-y-1.5 text-[11px]"
        >
          <p v-if="loadingSourceIds[m.id]" class="text-neutral-400">正在加载来源证据...</p>
          <p v-else-if="!sourcesCache[m.id]?.length" class="text-neutral-400">暂无来源记录</p>
          <div
            v-for="src in sourcesCache[m.id] || []"
            :key="src.id"
            class="p-2 rounded-lg bg-white border border-neutral-200/70 space-y-0.5"
          >
            <div class="flex items-center justify-between text-neutral-500">
              <span>
                {{ sourceTypeLabels[src.source_type] || src.source_type }} ·
                {{ evidenceLabels[src.evidence_level] || src.evidence_level }}
              </span>
              <span>{{ (src.observed_at || src.created_at).slice(0, 10) }}</span>
            </div>
            <p v-if="src.snippet" class="text-neutral-700 leading-snug">{{ src.snippet }}</p>
            <div class="flex items-center gap-2 text-[10px] text-neutral-400">
              <span v-if="src.source_ref">引用：{{ src.source_ref }}</span>
              <a
                v-if="src.metadata?.url"
                :href="src.metadata.url"
                target="_blank"
                rel="noopener noreferrer"
                class="text-pink-600 hover:underline"
              >
                查看原视频 ↗
              </a>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- 底部操作栏 -->
    <div class="safe-bottom border-t border-neutral-100 bg-neutral-50/70 shrink-0 p-3 flex gap-2">
      <button
        type="button"
        @click="showAddForm = !showAddForm"
        class="flex-1 py-2.5 px-3 rounded-xl text-xs font-medium bg-indigo-600 text-white hover:bg-indigo-700 transition"
      >
        {{ showAddForm ? '收起录入表单' : '+ 手动添加记忆' }}
      </button>
      <button
        type="button"
        :disabled="summarizing"
        @click="handleSummarizeToday"
        class="py-2.5 px-3 rounded-xl text-xs font-medium bg-white text-neutral-700 border border-neutral-200 hover:bg-neutral-100 disabled:opacity-50 transition"
        title="立即从今天的聊天记录提炼长期记忆"
      >
        {{ summarizing ? '提炼中...' : '总结今日对话' }}
      </button>
    </div>
  </div>
</template>
