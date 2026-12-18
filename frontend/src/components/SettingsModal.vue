<script setup lang="ts">
import { ref, watch } from 'vue'
import type { CharacterConfigPayload, GlobalSettingsData } from '../types'

const props = defineProps<{
  open: boolean
  characterId: string
  characterName: string
}>()

const emit = defineEmits<{
  close: []
  saved: []
}>()

const activeTab = ref<'character' | 'global'>('character')
const charMode = ref<'form' | 'yaml'>('form')
const loading = ref(false)
const saving = ref(false)
const errorMsg = ref('')
const successMsg = ref('')

// 全局设置表单
const globalForm = ref<GlobalSettingsData | null>(null)
const newApiKey = ref('')
const newBiliCookie = ref('')
const testingBili = ref(false)
const biliTestResult = ref('')

// 单角色设置表单
const charPayload = ref<CharacterConfigPayload | null>(null)
const rawYamlDraft = ref('')
const newCorrection = ref('')
const newSearchKeyword = ref('')

function showSuccess(text: string) {
  successMsg.value = text
  window.setTimeout(() => {
    if (successMsg.value === text) successMsg.value = ''
  }, 3000)
}

function formatLocalTime(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}

async function loadAll() {
  if (!props.characterId) return
  loading.value = true
  errorMsg.value = ''
  successMsg.value = ''
  try {
    const [gRes, cRes] = await Promise.all([
      fetch('/api/settings/global'),
      fetch(`/api/characters/${encodeURIComponent(props.characterId)}/config`),
    ])
    if (gRes.ok) {
      globalForm.value = await gRes.json()
      newApiKey.value = ''
      newBiliCookie.value = ''
      biliTestResult.value = ''
    }
    if (cRes.ok) {
      const data = (await cRes.json()) as CharacterConfigPayload
      charPayload.value = data
      rawYamlDraft.value = data.raw_yaml
    }
  } catch {
    errorMsg.value = '加载设置失败，请检查后端连接'
  } finally {
    loading.value = false
  }
}

watch(
  () => [props.open, props.characterId],
  ([isOpen]) => {
    if (isOpen) {
      loadAll()
    }
  },
)

function addCorrection() {
  const text = newCorrection.value.trim()
  if (!text || !charPayload.value) return
  charPayload.value.config.corrections.push(text)
  newCorrection.value = ''
}

function removeCorrection(index: number) {
  if (!charPayload.value) return
  charPayload.value.config.corrections.splice(index, 1)
}

function addSearchKeyword() {
  const kw = newSearchKeyword.value.trim()
  if (!kw || !charPayload.value) return
  if (!charPayload.value.config.surfing_interests.self_search_keywords.includes(kw)) {
    charPayload.value.config.surfing_interests.self_search_keywords.push(kw)
  }
  newSearchKeyword.value = ''
}

function removeSearchKeyword(index: number) {
  if (!charPayload.value) return
  charPayload.value.config.surfing_interests.self_search_keywords.splice(index, 1)
}

async function testBilibiliCookie() {
  testingBili.value = true
  biliTestResult.value = ''
  try {
    const res = await fetch('/api/settings/bilibili-test', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ cookie: newBiliCookie.value.trim() || null }),
    })
    if (res.ok) {
      const data = await res.json()
      biliTestResult.value = data.message || (data.ok ? '连接成功' : '连接失败')
    } else {
      biliTestResult.value = '测试请求失败'
    }
  } catch {
    biliTestResult.value = '网络异常，无法测试'
  } finally {
    testingBili.value = false
  }
}

async function saveGlobal() {
  if (!globalForm.value) return
  saving.value = true
  errorMsg.value = ''
  successMsg.value = ''
  try {
    const body = {
      llm_base_url: globalForm.value.llm_base_url,
      llm_api_key: newApiKey.value.trim() || null,
      llm_model: globalForm.value.llm_model,
      llm_temperature: Number(globalForm.value.llm_temperature),
      tts_enabled: globalForm.value.tts_enabled,
      tts_base_url: globalForm.value.tts_base_url,
      tts_timeout_seconds: Number(globalForm.value.tts_timeout_seconds),
      notify_webhook_url: globalForm.value.notify_webhook_url,
      app_public_url: globalForm.value.app_public_url,
      life_engine_enabled: globalForm.value.life_engine_enabled,
      life_interval_min_minutes: Number(globalForm.value.life_interval_min_minutes),
      life_interval_max_minutes: Number(globalForm.value.life_interval_max_minutes),
      quiet_hours_start: Number(globalForm.value.quiet_hours_start),
      quiet_hours_end: Number(globalForm.value.quiet_hours_end),
      proactive_cooldown_minutes: Number(globalForm.value.proactive_cooldown_minutes),
      recent_chat_cooldown_minutes: Number(globalForm.value.recent_chat_cooldown_minutes),
      user_schedule: globalForm.value.user_schedule,
      bilibili_cookie: newBiliCookie.value.trim() || null,
      surf_engine_enabled: globalForm.value.surf_engine_enabled,
      surf_interval_min_minutes: Number(globalForm.value.surf_interval_min_minutes),
      surf_interval_max_minutes: Number(globalForm.value.surf_interval_max_minutes),
    }
    const res = await fetch('/api/settings/global', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: '保存失败' }))
      errorMsg.value = err.detail || '保存全局设置失败'
      return
    }
    globalForm.value = await res.json()
    newApiKey.value = ''
    newBiliCookie.value = ''
    showSuccess('全局设置已保存并立即生效')
    emit('saved')
  } finally {
    saving.value = false
  }
}

async function saveCharacter() {
  if (!charPayload.value || !props.characterId) return
  saving.value = true
  errorMsg.value = ''
  successMsg.value = ''
  try {
    const body =
      charMode.value === 'yaml'
        ? { raw_yaml: rawYamlDraft.value }
        : {
            meta: {
              ...charPayload.value.config.meta,
              location: {
                ...charPayload.value.config.meta.location,
                latitude: Number(charPayload.value.config.meta.location.latitude),
                longitude: Number(charPayload.value.config.meta.location.longitude),
              },
            },
            tts: charPayload.value.config.tts,
            surfing_interests: charPayload.value.config.surfing_interests,
            corrections: charPayload.value.config.corrections,
            daily_routine: charPayload.value.config.persona.daily_routine,
            relationship: charPayload.value.config.emotional_dynamics.relationship,
            user_nickname: charPayload.value.config.emotional_dynamics.user_nickname,
          }

    const res = await fetch(`/api/characters/${encodeURIComponent(props.characterId)}/config`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: '保存失败' }))
      errorMsg.value = err.detail || '保存角色设置失败'
      return
    }
    const updated = (await res.json()) as CharacterConfigPayload
    charPayload.value = updated
    rawYamlDraft.value = updated.raw_yaml
    showSuccess(`「${updated.config.meta.name}」的配置已保存并热加载`)
    emit('saved')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="fixed inset-0 z-50 flex items-center justify-center sm:p-4">
      <div class="fixed inset-0 bg-black/35 backdrop-blur-[1px]" @click="emit('close')" />

      <div
        class="relative z-10 w-full h-full sm:h-auto sm:max-h-[88vh] sm:max-w-xl bg-white sm:rounded-2xl shadow-2xl flex flex-col overflow-hidden"
      >
        <!-- 顶部标题与 Tab -->
        <div class="safe-top border-b border-neutral-100 shrink-0">
          <div class="px-5 pt-4 pb-3">
          <div class="flex items-center justify-between">
            <h2 class="font-semibold text-neutral-900 text-base">设置中心</h2>
            <button
              type="button"
              @click="emit('close')"
              class="w-9 h-9 rounded-lg text-neutral-400 hover:text-neutral-700 hover:bg-neutral-100 flex items-center justify-center"
            >
              ✕
            </button>
          </div>

          <div class="flex gap-2 mt-3">
            <button
              type="button"
              @click="activeTab = 'character'"
              class="px-3 py-1.5 rounded-lg text-xs font-medium transition-colors"
              :class="
                activeTab === 'character'
                  ? 'bg-emerald-500 text-white'
                  : 'bg-neutral-100 text-neutral-600 hover:bg-neutral-200/70'
              "
            >
              当前角色 · {{ characterName }}
            </button>
            <button
              type="button"
              @click="activeTab = 'global'"
              class="px-3 py-1.5 rounded-lg text-xs font-medium transition-colors"
              :class="
                activeTab === 'global'
                  ? 'bg-emerald-500 text-white'
                  : 'bg-neutral-100 text-neutral-600 hover:bg-neutral-200/70'
              "
            >
              全局系统设置
            </button>
          </div>
          </div>
        </div>

        <!-- 提示栏 -->
        <div v-if="errorMsg" class="px-5 py-2 text-xs bg-red-50 text-red-600 border-b border-red-100 shrink-0">
          {{ errorMsg }}
        </div>
        <div
          v-if="successMsg"
          class="px-5 py-2 text-xs bg-emerald-50 text-emerald-700 border-b border-emerald-100 shrink-0"
        >
          {{ successMsg }}
        </div>

        <!-- 主体滚动区域 -->
        <div class="flex-1 overflow-y-auto px-5 py-4 space-y-5 text-sm">
          <div v-if="loading" class="py-12 text-center text-neutral-400 text-xs">加载配置中...</div>

          <!-- Tab 1: 单角色设置 -->
          <template v-else-if="activeTab === 'character' && charPayload">
            <div class="flex items-center justify-between">
              <span class="text-xs text-neutral-500">
                配置文件：<code class="text-neutral-700">characters/{{ characterId }}.yaml</code>
              </span>
              <div class="inline-flex rounded-lg bg-neutral-100 p-0.5 text-xs">
                <button
                  type="button"
                  @click="charMode = 'form'"
                  class="px-2.5 py-1 rounded-md transition"
                  :class="charMode === 'form' ? 'bg-white text-neutral-900 shadow-xs' : 'text-neutral-500'"
                >
                  表单
                </button>
                <button
                  type="button"
                  @click="charMode = 'yaml'"
                  class="px-2.5 py-1 rounded-md transition"
                  :class="charMode === 'yaml' ? 'bg-white text-neutral-900 shadow-xs' : 'text-neutral-500'"
                >
                  YAML 源码
                </button>
              </div>
            </div>

            <!-- 表单模式 -->
            <template v-if="charMode === 'form'">
              <section class="space-y-3">
                <h3 class="text-xs font-semibold text-neutral-400 uppercase tracking-wider">基础信息与天气位置</h3>
                <div class="grid grid-cols-2 gap-3">
                  <label class="block">
                    <span class="text-xs text-neutral-600">角色名称</span>
                    <input
                      v-model="charPayload.config.meta.name"
                      type="text"
                      class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                    />
                  </label>
                  <label class="block">
                    <span class="text-xs text-neutral-600">对你的称呼</span>
                    <input
                      v-model="charPayload.config.emotional_dynamics.user_nickname"
                      type="text"
                      class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                    />
                  </label>
                </div>
                <label class="block">
                  <span class="text-xs text-neutral-600">头像 URL（留空使用文字头像）</span>
                  <input
                    v-model="charPayload.config.meta.avatar"
                    type="text"
                    placeholder="https://..."
                    class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                  />
                </label>
                <div class="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                  <label class="block">
                    <span class="text-xs text-neutral-600">城市</span>
                    <input
                      v-model="charPayload.config.meta.location.city"
                      type="text"
                      class="mt-1 w-full rounded-lg border border-neutral-200 px-2.5 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                    />
                  </label>
                  <label class="block">
                    <span class="text-xs text-neutral-600">纬度</span>
                    <input
                      v-model.number="charPayload.config.meta.location.latitude"
                      type="number"
                      step="0.0001"
                      class="mt-1 w-full rounded-lg border border-neutral-200 px-2.5 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                    />
                  </label>
                  <label class="block">
                    <span class="text-xs text-neutral-600">经度</span>
                    <input
                      v-model.number="charPayload.config.meta.location.longitude"
                      type="number"
                      step="0.0001"
                      class="mt-1 w-full rounded-lg border border-neutral-200 px-2.5 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                    />
                  </label>
                </div>
              </section>

              <section class="space-y-3 pt-2 border-t border-neutral-100">
                <div class="flex items-center justify-between">
                  <h3 class="text-xs font-semibold text-neutral-400 uppercase tracking-wider">角色语音（TTS）</h3>
                  <label class="inline-flex items-center gap-1.5 text-xs text-neutral-700 cursor-pointer">
                    <input v-model="charPayload.config.tts.enabled" type="checkbox" class="rounded text-emerald-500" />
                    启用该角色语音
                  </label>
                </div>

                <div v-if="charPayload.config.tts.enabled" class="space-y-2.5">
                  <div class="grid grid-cols-2 gap-3">
                    <label class="block">
                      <span class="text-xs text-neutral-600">接口模式</span>
                      <select
                        v-model="charPayload.config.tts.mode"
                        class="mt-1 w-full rounded-lg border border-neutral-200 px-2.5 py-1.5 text-sm bg-white focus:outline-none focus:border-emerald-400"
                      >
                        <option value="alltalk">alltalk（情绪路由 10201）</option>
                        <option value="gptsovits">gptsovits（原生 api_v2 9880）</option>
                      </select>
                    </label>
                    <label class="block">
                      <span class="text-xs text-neutral-600">音色名 (voice)</span>
                      <input
                        v-model="charPayload.config.tts.voice"
                        type="text"
                        placeholder="如 Bekki"
                        class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                      />
                    </label>
                  </div>
                  <label v-if="charPayload.config.tts.mode === 'gptsovits'" class="block">
                    <span class="text-xs text-neutral-600">参考音频路径 (ref_audio_path)</span>
                    <input
                      v-model="charPayload.config.tts.ref_audio_path"
                      type="text"
                      class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                    />
                  </label>
                  <label v-if="charPayload.config.tts.mode === 'gptsovits'" class="block">
                    <span class="text-xs text-neutral-600">参考音频台词 (prompt_text)</span>
                    <input
                      v-model="charPayload.config.tts.prompt_text"
                      type="text"
                      class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                    />
                  </label>
                </div>
              </section>

              <section class="space-y-2.5 pt-2 border-t border-neutral-100">
                <div class="flex items-center justify-between">
                  <h3 class="text-xs font-semibold text-neutral-400 uppercase tracking-wider">B 站冲浪与回放对齐</h3>
                  <label class="inline-flex items-center gap-1.5 text-xs text-neutral-700 cursor-pointer">
                    <input
                      v-model="charPayload.config.surfing_interests.enabled"
                      type="checkbox"
                      class="rounded text-pink-500"
                    />
                    启用该角色冲浪
                  </label>
                </div>
                <label class="block">
                  <span class="text-xs text-neutral-600">主号 B 站 UID（用于拉取自己的投稿/合集直播回放/动态）</span>
                  <input
                    v-model="charPayload.config.surfing_interests.bilibili_uid"
                    type="text"
                    placeholder="如 1660392980"
                    class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                  />
                </label>
                <div class="space-y-1.5">
                  <span class="text-xs text-neutral-600">自搜关键词</span>
                  <div class="flex flex-wrap gap-1.5">
                    <span
                      v-for="(kw, idx) in charPayload.config.surfing_interests.self_search_keywords"
                      :key="idx"
                      class="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-pink-50 text-pink-700 border border-pink-200/70 text-xs"
                    >
                      {{ kw }}
                      <button
                        type="button"
                        @click="removeSearchKeyword(idx)"
                        class="text-pink-400 hover:text-pink-700"
                      >
                        ✕
                      </button>
                    </span>
                  </div>
                  <div class="flex gap-2">
                    <input
                      v-model="newSearchKeyword"
                      type="text"
                      placeholder="添加自搜词，如：恬豆"
                      @keydown.enter.prevent="addSearchKeyword"
                      class="flex-1 rounded-lg border border-neutral-200 px-3 py-1.5 text-xs focus:outline-none focus:border-emerald-400"
                    />
                    <button
                      type="button"
                      @click="addSearchKeyword"
                      class="px-3 py-1.5 rounded-lg text-xs font-medium bg-neutral-100 text-neutral-700 hover:bg-neutral-200 transition"
                    >
                      添加
                    </button>
                  </div>
                </div>
              </section>

              <section class="space-y-2.5 pt-2 border-t border-neutral-100">
                <h3 class="text-xs font-semibold text-neutral-400 uppercase tracking-wider">
                  动态纠偏层（corrections）
                </h3>
                <p class="text-xs text-neutral-400">聊天中发现出戏（OOC）随时追加一条，拥有最高优先级。</p>
                <div v-if="charPayload.config.corrections.length > 0" class="space-y-1.5">
                  <div
                    v-for="(item, idx) in charPayload.config.corrections"
                    :key="idx"
                    class="flex items-center justify-between gap-2 px-3 py-1.5 rounded-lg bg-amber-50/70 border border-amber-200/60 text-xs text-neutral-800"
                  >
                    <span class="break-all">{{ item }}</span>
                    <button
                      type="button"
                      @click="removeCorrection(idx)"
                      class="text-neutral-400 hover:text-red-500 shrink-0"
                    >
                      ✕
                    </button>
                  </div>
                </div>
                <div class="flex gap-2">
                  <input
                    v-model="newCorrection"
                    type="text"
                    placeholder="例如：不要每句话结尾都加波浪号"
                    @keydown.enter.prevent="addCorrection"
                    class="flex-1 rounded-lg border border-neutral-200 px-3 py-1.5 text-xs focus:outline-none focus:border-emerald-400"
                  />
                  <button
                    type="button"
                    @click="addCorrection"
                    class="px-3 py-1.5 rounded-lg text-xs font-medium bg-neutral-100 text-neutral-700 hover:bg-neutral-200 transition"
                  >
                    添加
                  </button>
                </div>
              </section>

              <section class="space-y-2.5 pt-2 border-t border-neutral-100">
                <h3 class="text-xs font-semibold text-neutral-400 uppercase tracking-wider">关系与日常作息</h3>
                <label class="block">
                  <span class="text-xs text-neutral-600">关系定位</span>
                  <input
                    v-model="charPayload.config.emotional_dynamics.relationship"
                    type="text"
                    class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                  />
                </label>
                <label class="block">
                  <span class="text-xs text-neutral-600">日常作息与偏好（供生活引擎参考）</span>
                  <textarea
                    v-model="charPayload.config.persona.daily_routine"
                    rows="3"
                    class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-2 text-xs leading-relaxed focus:outline-none focus:border-emerald-400"
                  />
                </label>
              </section>
            </template>

            <!-- YAML 源码模式 -->
            <template v-else>
              <textarea
                v-model="rawYamlDraft"
                rows="18"
                spellcheck="false"
                class="w-full rounded-xl border border-neutral-200 bg-neutral-50 px-3 py-2.5 font-mono text-xs leading-relaxed text-neutral-800 focus:outline-none focus:border-emerald-400"
              />
            </template>
          </template>

          <!-- Tab 2: 全局系统设置 -->
          <template v-else-if="activeTab === 'global' && globalForm">
            <section class="space-y-3">
              <div class="flex items-center justify-between">
                <h3 class="text-xs font-semibold text-neutral-400 uppercase tracking-wider">生活动态与防打扰</h3>
                <label class="inline-flex items-center gap-1.5 text-xs text-neutral-700 cursor-pointer">
                  <input v-model="globalForm.life_engine_enabled" type="checkbox" class="rounded text-emerald-500" />
                  启用后台生活引擎
                </label>
              </div>

              <div class="grid grid-cols-2 gap-3">
                <label class="block">
                  <span class="text-xs text-neutral-600">随机最小间隔（分钟）</span>
                  <input
                    v-model.number="globalForm.life_interval_min_minutes"
                    type="number"
                    min="5"
                    max="1440"
                    class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                  />
                </label>
                <label class="block">
                  <span class="text-xs text-neutral-600">随机最大间隔（分钟）</span>
                  <input
                    v-model.number="globalForm.life_interval_max_minutes"
                    type="number"
                    min="5"
                    max="1440"
                    class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                  />
                </label>
              </div>

              <div
                v-if="Object.keys(globalForm.next_life_runs).length > 0"
                class="px-3 py-2 rounded-lg bg-emerald-50/70 border border-emerald-200/60 text-xs text-emerald-800 flex flex-wrap gap-x-4 gap-y-1"
              >
                <span class="font-medium">下次随机动态：</span>
                <span v-for="(ts, cid) in globalForm.next_life_runs" :key="cid">
                  {{ cid }} → {{ formatLocalTime(ts) }}
                </span>
              </div>

              <div class="grid grid-cols-2 gap-3">
                <label class="block">
                  <span class="text-xs text-neutral-600">免打扰开始（小时 0-23）</span>
                  <input
                    v-model.number="globalForm.quiet_hours_start"
                    type="number"
                    min="0"
                    max="23"
                    class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                  />
                </label>
                <label class="block">
                  <span class="text-xs text-neutral-600">免打扰结束（小时 0-23）</span>
                  <input
                    v-model.number="globalForm.quiet_hours_end"
                    type="number"
                    min="0"
                    max="23"
                    class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                  />
                </label>
              </div>

              <div class="grid grid-cols-2 gap-3">
                <label class="block">
                  <span class="text-xs text-neutral-600">主动搭话冷却（分钟）</span>
                  <input
                    v-model.number="globalForm.proactive_cooldown_minutes"
                    type="number"
                    min="0"
                    max="2880"
                    class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                  />
                </label>
                <label class="block">
                  <span class="text-xs text-neutral-600">最近对话冷却（分钟）</span>
                  <input
                    v-model.number="globalForm.recent_chat_cooldown_minutes"
                    type="number"
                    min="0"
                    max="1440"
                    class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                  />
                </label>
              </div>
            </section>

            <section class="space-y-3 pt-2 border-t border-neutral-100">
              <h3 class="text-xs font-semibold text-neutral-400 uppercase tracking-wider">我的作息时间点</h3>
              <p class="text-xs text-neutral-400">
                实时注入对话与生活引擎，让角色在饭点、睡前或你忙碌时更贴合你的节奏。
              </p>
              <div class="grid grid-cols-2 gap-3">
                <label class="block">
                  <span class="text-xs text-neutral-600">平时起床时间</span>
                  <input
                    v-model="globalForm.user_schedule.wake_time"
                    type="text"
                    placeholder="08:00"
                    class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                  />
                </label>
                <label class="block">
                  <span class="text-xs text-neutral-600">平时睡觉时间</span>
                  <input
                    v-model="globalForm.user_schedule.sleep_time"
                    type="text"
                    placeholder="23:30"
                    class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                  />
                </label>
              </div>
              <div class="grid grid-cols-3 gap-2.5">
                <label class="block">
                  <span class="text-xs text-neutral-600">早餐时段</span>
                  <input
                    v-model="globalForm.user_schedule.breakfast_range"
                    type="text"
                    placeholder="08:00-09:00"
                    class="mt-1 w-full rounded-lg border border-neutral-200 px-2.5 py-1.5 text-xs focus:outline-none focus:border-emerald-400"
                  />
                </label>
                <label class="block">
                  <span class="text-xs text-neutral-600">午餐时段</span>
                  <input
                    v-model="globalForm.user_schedule.lunch_range"
                    type="text"
                    placeholder="12:00-13:30"
                    class="mt-1 w-full rounded-lg border border-neutral-200 px-2.5 py-1.5 text-xs focus:outline-none focus:border-emerald-400"
                  />
                </label>
                <label class="block">
                  <span class="text-xs text-neutral-600">晚餐时段</span>
                  <input
                    v-model="globalForm.user_schedule.dinner_range"
                    type="text"
                    placeholder="18:30-20:00"
                    class="mt-1 w-full rounded-lg border border-neutral-200 px-2.5 py-1.5 text-xs focus:outline-none focus:border-emerald-400"
                  />
                </label>
              </div>
              <label class="block">
                <span class="text-xs text-neutral-600">作息补充备注（可选）</span>
                <input
                  v-model="globalForm.user_schedule.custom_notes"
                  type="text"
                  placeholder="例如：工作日 9:30-18:30 上班，周末喜欢睡懒觉"
                  class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-1.5 text-xs focus:outline-none focus:border-emerald-400"
                />
              </label>
            </section>

            <section class="space-y-3 pt-2 border-t border-neutral-100">
              <h3 class="text-xs font-semibold text-neutral-400 uppercase tracking-wider">LLM 模型接口</h3>
              <label class="block">
                <span class="text-xs text-neutral-600">Base URL</span>
                <input
                  v-model="globalForm.llm_base_url"
                  type="text"
                  class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                />
              </label>
              <div class="grid grid-cols-2 gap-3">
                <label class="block">
                  <span class="text-xs text-neutral-600">Model</span>
                  <input
                    v-model="globalForm.llm_model"
                    type="text"
                    class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                  />
                </label>
                <label class="block">
                  <span class="text-xs text-neutral-600">Temperature (0-2)</span>
                  <input
                    v-model.number="globalForm.llm_temperature"
                    type="number"
                    step="0.05"
                    min="0"
                    max="2"
                    class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                  />
                </label>
              </div>
              <label class="block">
                <span class="text-xs text-neutral-600">
                  API Key（{{ globalForm.has_api_key ? `当前：${globalForm.llm_api_key_masked}，留空不修改` : '未配置' }}）
                </span>
                <input
                  v-model="newApiKey"
                  type="password"
                  placeholder="留空则保留现有 API Key"
                  class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                />
              </label>
            </section>

            <section class="space-y-3 pt-2 border-t border-neutral-100">
              <div class="flex items-center justify-between">
                <h3 class="text-xs font-semibold text-neutral-400 uppercase tracking-wider">TTS 与推送通道</h3>
                <label class="inline-flex items-center gap-1.5 text-xs text-neutral-700 cursor-pointer">
                  <input v-model="globalForm.tts_enabled" type="checkbox" class="rounded text-emerald-500" />
                  全局语音总开关
                </label>
              </div>
              <div class="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                <label class="block sm:col-span-2">
                  <span class="text-xs text-neutral-600">TTS 服务地址</span>
                  <input
                    v-model="globalForm.tts_base_url"
                    type="text"
                    class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                  />
                </label>
                <label class="block">
                  <span class="text-xs text-neutral-600">超时（秒）</span>
                  <input
                    v-model.number="globalForm.tts_timeout_seconds"
                    type="number"
                    min="5"
                    max="300"
                    class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                  />
                </label>
              </div>
              <label class="block">
                <span class="text-xs text-neutral-600">企业微信 / Apprise 推送 Webhook URL</span>
                <input
                  v-model="globalForm.notify_webhook_url"
                  type="text"
                  placeholder="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=..."
                  class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                />
              </label>
              <label class="block">
                <span class="text-xs text-neutral-600">前端公网/局域网访问链接（推送提醒附带）</span>
                <input
                  v-model="globalForm.app_public_url"
                  type="text"
                  placeholder="http://192.168.1.12:8001"
                  class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                />
              </label>
            </section>

            <section class="space-y-3 pt-2 border-t border-neutral-100">
              <div class="flex items-center justify-between">
                <h3 class="text-xs font-semibold text-neutral-400 uppercase tracking-wider">B 站自主冲浪（Phase 1.5）</h3>
                <label class="inline-flex items-center gap-1.5 text-xs text-neutral-700 cursor-pointer">
                  <input v-model="globalForm.surf_engine_enabled" type="checkbox" class="rounded text-pink-500" />
                  启用后台冲浪调度
                </label>
              </div>
              <div class="grid grid-cols-2 gap-3">
                <label class="block">
                  <span class="text-xs text-neutral-600">冲浪最小间隔（分钟）</span>
                  <input
                    v-model.number="globalForm.surf_interval_min_minutes"
                    type="number"
                    min="15"
                    max="1440"
                    class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                  />
                </label>
                <label class="block">
                  <span class="text-xs text-neutral-600">冲浪最大间隔（分钟）</span>
                  <input
                    v-model.number="globalForm.surf_interval_max_minutes"
                    type="number"
                    min="15"
                    max="1440"
                    class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-1.5 text-sm focus:outline-none focus:border-emerald-400"
                  />
                </label>
              </div>
              <div
                v-if="Object.keys(globalForm.next_surf_runs || {}).length > 0"
                class="px-3 py-2 rounded-lg bg-pink-50/70 border border-pink-200/60 text-xs text-pink-800 flex flex-wrap gap-x-4 gap-y-1"
              >
                <span class="font-medium">下次随机冲浪：</span>
                <span v-for="(ts, cid) in globalForm.next_surf_runs" :key="cid">
                  {{ cid }} → {{ formatLocalTime(ts) }}
                </span>
              </div>
              <label class="block">
                <span class="text-xs text-neutral-600">
                  B 站 Cookie（{{
                    globalForm.has_bilibili_cookie
                      ? `已配置 SESSDATA: ${globalForm.bilibili_cookie_masked}，留空不修改`
                      : '未配置，可直接粘贴 Get cookies.txt LOCALLY 导出全文'
                  }}）
                </span>
                <textarea
                  v-model="newBiliCookie"
                  rows="3"
                  placeholder="直接粘贴 Get cookies.txt LOCALLY 导出的 cookies.txt 原文，或 SESSDATA=...; buvid3=..."
                  class="mt-1 w-full rounded-lg border border-neutral-200 px-3 py-2 font-mono text-xs focus:outline-none focus:border-emerald-400"
                />
              </label>
              <div class="flex items-center gap-3">
                <button
                  type="button"
                  :disabled="testingBili"
                  @click="testBilibiliCookie"
                  class="px-3 py-1.5 rounded-lg text-xs font-medium bg-pink-50 text-pink-700 border border-pink-200 hover:bg-pink-100 disabled:opacity-50 transition"
                >
                  {{ testingBili ? '测试中...' : '测试 B 站连通性' }}
                </button>
                <span v-if="biliTestResult" class="text-xs text-neutral-600">{{ biliTestResult }}</span>
              </div>
            </section>
          </template>
        </div>

        <!-- 底部保存栏 -->
        <div class="safe-bottom border-t border-neutral-100 bg-neutral-50/70 shrink-0">
          <div class="px-5 py-3 flex justify-end gap-2">
            <button
              type="button"
              @click="emit('close')"
              class="px-4 py-2.5 sm:py-2 rounded-xl text-xs font-medium bg-white text-neutral-600 border border-neutral-200 hover:bg-neutral-100 transition"
            >
              关闭
            </button>
            <button
              type="button"
              :disabled="saving || loading"
              @click="activeTab === 'character' ? saveCharacter() : saveGlobal()"
              class="px-4 py-2.5 sm:py-2 rounded-xl text-xs font-medium bg-emerald-500 text-white hover:bg-emerald-600 disabled:opacity-50 transition"
            >
              {{ saving ? '保存中...' : activeTab === 'character' ? '保存角色设置' : '保存全局设置' }}
            </button>
          </div>
        </div>
      </div>
    </div>
  </Teleport>
</template>
