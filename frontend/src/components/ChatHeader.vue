<script setup lang="ts">
import { ref } from 'vue'
import type { CharacterStatus, CharacterSummary } from '../types'

defineProps<{
  status: CharacterStatus | null
  characters: CharacterSummary[]
  unreadIds: string[]
  typing: boolean
  connected: boolean
  autoPlay: boolean
}>()

const emit = defineEmits<{
  toggleTts: []
  toggleAutoPlay: []
  openLife: []
  openSettings: []
  selectCharacter: [characterId: string]
}>()

const menuOpen = ref(false)

function choose(id: string) {
  menuOpen.value = false
  emit('selectCharacter', id)
}
</script>

<template>
  <header class="relative flex items-center justify-between px-4 py-3 bg-wechat-header border-b border-neutral-200/80 select-none shrink-0">
    <div class="flex items-center gap-3 min-w-0">
      <button
        type="button"
        @click="characters.length > 1 && (menuOpen = !menuOpen)"
        class="relative shrink-0 text-left"
        :class="characters.length > 1 ? 'cursor-pointer' : 'cursor-default'"
        :title="characters.length > 1 ? '点击切换角色' : ''"
      >
        <img
          v-if="status?.avatar"
          :src="status.avatar"
          :alt="status.name"
          class="w-10 h-10 rounded-lg object-cover bg-emerald-100"
        />
        <div
          v-else
          class="w-10 h-10 rounded-lg bg-gradient-to-br from-emerald-400 to-teal-500 text-white font-semibold flex items-center justify-center text-base shadow-sm"
        >
          {{ status?.name?.slice(0, 1) || '豆' }}
        </div>
        <span
          class="absolute -bottom-0.5 -right-0.5 w-2.5 h-2.5 rounded-full border-2 border-wechat-header"
          :class="connected ? 'bg-emerald-500' : 'bg-amber-400'"
          :title="connected ? '已连接' : '重连中'"
        />
        <span
          v-if="unreadIds.length > 0"
          class="absolute -top-1 -right-1 w-2.5 h-2.5 rounded-full bg-red-500 border-2 border-wechat-header"
          title="其他角色有新消息"
        />
      </button>

      <div class="min-w-0">
        <div class="flex items-center gap-1.5">
          <button
            type="button"
            @click="characters.length > 1 && (menuOpen = !menuOpen)"
            class="flex items-center gap-1 font-semibold text-neutral-900 text-base truncate"
            :class="characters.length > 1 ? 'hover:text-emerald-700 transition-colors' : 'cursor-default'"
          >
            <span class="truncate">{{ status?.name || 'SoulCast' }}</span>
            <span v-if="characters.length > 1" class="text-[11px] text-neutral-400">▾</span>
          </button>
          <span
            v-if="status?.mood"
            class="text-[11px] px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-700 border border-emerald-200/60 shrink-0"
          >
            {{ status.mood }}
          </span>
        </div>
        <p class="text-xs text-neutral-500 truncate mt-0.5">
          <template v-if="typing">对方正在输入...</template>
          <template v-else>
            <span>{{ status?.activity || '在线中' }}</span>
            <span v-if="status?.weather" class="mx-1 text-neutral-300">·</span>
            <span v-if="status?.weather">{{ status.weather }}</span>
          </template>
        </p>
      </div>
    </div>

    <div class="flex items-center gap-1.5 shrink-0">
      <template v-if="status?.tts_configured !== false">
        <button
          type="button"
          @click="emit('toggleTts')"
          class="px-2.5 py-1.5 rounded-lg text-xs font-medium transition-colors border"
          :class="
            status?.tts_enabled
              ? 'bg-emerald-50 text-emerald-700 border-emerald-200 hover:bg-emerald-100'
              : 'bg-white text-neutral-500 border-neutral-200 hover:bg-neutral-50'
          "
          title="切换克隆语音合成"
        >
          {{ status?.tts_enabled ? '语音开' : '语音关' }}
        </button>

        <button
          v-if="status?.tts_enabled"
          type="button"
          @click="emit('toggleAutoPlay')"
          class="px-2.5 py-1.5 rounded-lg text-xs font-medium transition-colors border"
          :class="
            autoPlay
              ? 'bg-emerald-50 text-emerald-700 border-emerald-200 hover:bg-emerald-100'
              : 'bg-white text-neutral-500 border-neutral-200 hover:bg-neutral-50'
          "
          title="语音合成完成后自动顺序播放"
        >
          {{ autoPlay ? '自动播' : '手动播' }}
        </button>
      </template>
      <span
        v-else
        class="px-2 py-1.5 rounded-lg text-[11px] bg-neutral-100 text-neutral-400 border border-neutral-200/60"
        title="该角色尚未配置语音模型"
      >
        纯文字
      </span>

      <button
        type="button"
        @click="emit('openLife')"
        class="px-2.5 py-1.5 rounded-lg text-xs font-medium bg-white text-neutral-700 border border-neutral-200 hover:bg-neutral-50 transition-colors"
        title="查看今日生活日志"
      >
        动态
      </button>

      <button
        type="button"
        @click="emit('openSettings')"
        class="px-2.5 py-1.5 rounded-lg text-xs font-medium bg-white text-neutral-700 border border-neutral-200 hover:bg-neutral-50 transition-colors"
        title="角色与全局系统设置"
      >
        设置
      </button>
    </div>

    <!-- 角色切换下拉面板 -->
    <div
      v-if="menuOpen"
      class="fixed inset-0 z-30"
      @click="menuOpen = false"
    />
    <div
      v-if="menuOpen"
      class="absolute left-3 top-[60px] z-40 w-56 rounded-xl bg-white shadow-xl border border-neutral-200/80 py-1.5 overflow-hidden"
    >
      <div class="px-3 py-1 text-[11px] text-neutral-400">切换聊天对象</div>
      <button
        v-for="ch in characters"
        :key="ch.id"
        type="button"
        @click="choose(ch.id)"
        class="w-full flex items-center justify-between px-3 py-2 text-left text-sm hover:bg-neutral-50 transition-colors"
        :class="ch.id === status?.id ? 'bg-emerald-50/70 text-emerald-800 font-medium' : 'text-neutral-800'"
      >
        <div class="flex items-center gap-2.5 min-w-0">
          <div
            class="w-7 h-7 rounded-md bg-gradient-to-br from-emerald-400 to-teal-500 text-white text-xs font-semibold flex items-center justify-center shrink-0"
          >
            {{ ch.name.slice(0, 1) }}
          </div>
          <span class="truncate">{{ ch.name }}</span>
          <span
            v-if="unreadIds.includes(ch.id)"
            class="w-2 h-2 rounded-full bg-red-500 shrink-0"
          />
        </div>
        <span class="text-[11px] text-neutral-400 shrink-0">
          {{ ch.tts_configured ? '语音' : '纯文' }}
        </span>
      </button>
    </div>
  </header>
</template>
