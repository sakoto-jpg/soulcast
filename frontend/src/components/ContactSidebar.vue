<script setup lang="ts">
import type { CharacterSummary } from '../types'

defineProps<{
  characters: CharacterSummary[]
  activeCharacterId: string
  unreadCounts: Record<string, number>
  connected: boolean
  online: boolean
}>()

const emit = defineEmits<{
  select: [characterId: string]
  openSettings: []
}>()

function formatPreviewTime(iso?: string): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const now = new Date()
  const sameDay =
    d.getFullYear() === now.getFullYear() &&
    d.getMonth() === now.getMonth() &&
    d.getDate() === now.getDate()
  if (sameDay) {
    return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
  }
  return `${d.getMonth() + 1}/${d.getDate()}`
}
</script>

<template>
  <aside
    class="w-full md:w-[280px] lg:w-[300px] h-full bg-white md:border-r border-neutral-200/80 flex flex-col shrink-0 select-none"
  >
    <!-- 顶部栏 -->
    <div class="safe-top bg-wechat-header border-b border-neutral-200/80 shrink-0">
      <div class="h-14 px-4 flex items-center justify-between">
        <div class="flex items-center gap-2.5 min-w-0">
          <img src="/icon.svg" alt="SoulCast" class="w-7 h-7 rounded-lg shrink-0" />
          <div class="min-w-0">
            <div class="flex items-center gap-2">
              <h1 class="font-semibold text-neutral-900 text-base tracking-tight">SoulCast</h1>
              <span
                class="w-2 h-2 rounded-full shrink-0"
                :class="!online ? 'bg-red-500' : connected ? 'bg-emerald-500' : 'bg-amber-400'"
                :title="!online ? '网络已断开' : connected ? '已连接' : '连接中'"
              />
            </div>
          </div>
        </div>

        <button
          type="button"
          @click="emit('openSettings')"
          class="w-9 h-9 rounded-xl text-neutral-600 hover:bg-neutral-200/70 active:bg-neutral-200 flex items-center justify-center transition-colors"
          title="系统与角色设置"
          aria-label="设置"
        >
          <svg class="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="12" cy="12" r="3" />
            <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
          </svg>
        </button>
      </div>
    </div>

    <!-- 断网提示条（手机端停留在列表页时也可见） -->
    <div
      v-if="!online"
      class="px-4 py-1.5 text-xs bg-amber-50 text-amber-800 border-b border-amber-200/80 flex items-center justify-center gap-1.5 shrink-0 md:hidden"
    >
      <span class="w-1.5 h-1.5 rounded-full bg-amber-500 shrink-0" />
      当前网络已断开，恢复后将自动重连
    </div>

    <!-- 好友列表 -->
    <div class="flex-1 overflow-y-auto divide-y divide-neutral-100 safe-bottom">
      <div
        v-if="characters.length === 0"
        class="py-16 text-center text-neutral-400 text-sm"
      >
        暂无角色配置
      </div>

      <button
        v-for="ch in characters"
        :key="ch.id"
        type="button"
        @click="emit('select', ch.id)"
        class="w-full flex items-center gap-3 px-4 py-3 text-left transition-colors active:bg-neutral-100"
        :class="
          ch.id === activeCharacterId
            ? 'md:bg-emerald-50/80 hover:bg-emerald-50/90'
            : 'hover:bg-neutral-50'
        "
      >
        <!-- 头像与未读角标 -->
        <div class="relative shrink-0">
          <img
            v-if="ch.avatar"
            :src="ch.avatar"
            :alt="ch.name"
            class="w-11 h-11 rounded-xl object-cover bg-emerald-100"
          />
          <div
            v-else
            class="w-11 h-11 rounded-xl bg-gradient-to-br from-emerald-400 to-teal-500 text-white font-semibold flex items-center justify-center text-base shadow-sm"
          >
            {{ ch.name.slice(0, 1) }}
          </div>

          <span
            v-if="(unreadCounts[ch.id] || 0) > 0"
            class="absolute -top-1.5 -right-1.5 min-w-[18px] h-[18px] px-1 rounded-full bg-red-500 text-white text-[10px] font-semibold flex items-center justify-center border-2 border-white"
          >
            {{ unreadCounts[ch.id] > 99 ? '99+' : unreadCounts[ch.id] }}
          </span>
        </div>

        <!-- 角色名、时间与消息预览 -->
        <div class="flex-1 min-w-0">
          <div class="flex items-center justify-between gap-2">
            <div class="flex items-center gap-1.5 min-w-0">
              <span class="font-medium text-[15px] text-neutral-900 truncate">
                {{ ch.name }}
              </span>
              <span
                v-if="ch.mood"
                class="text-[10px] px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-700 border border-emerald-200/50 shrink-0"
              >
                {{ ch.mood }}
              </span>
            </div>
            <span class="text-[11px] text-neutral-400 shrink-0">
              {{ formatPreviewTime(ch.last_message_at) }}
            </span>
          </div>

          <div class="flex items-center justify-between gap-2 mt-1">
            <p class="text-xs text-neutral-500 truncate">
              {{ ch.last_message || ch.activity || '点击开始聊天' }}
            </p>
            <span
              class="text-[10px] px-1.5 py-0.5 rounded shrink-0"
              :class="
                ch.tts_configured
                  ? 'bg-neutral-100 text-neutral-500'
                  : 'bg-neutral-100/70 text-neutral-400'
              "
            >
              {{ ch.tts_configured ? '语音' : '纯文' }}
            </span>
          </div>
        </div>
      </button>
    </div>
  </aside>
</template>
