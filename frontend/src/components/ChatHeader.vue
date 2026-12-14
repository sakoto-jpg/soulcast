<script setup lang="ts">
import type { CharacterStatus } from '../types'

defineProps<{
  status: CharacterStatus | null
  typing: boolean
  connected: boolean
  autoPlay: boolean
}>()

const emit = defineEmits<{
  toggleTts: []
  toggleAutoPlay: []
  openLife: []
}>()
</script>

<template>
  <header class="flex items-center justify-between px-4 py-3 bg-wechat-header border-b border-neutral-200/80 select-none shrink-0">
    <div class="flex items-center gap-3 min-w-0">
      <div class="relative shrink-0">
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
      </div>

      <div class="min-w-0">
        <div class="flex items-center gap-2">
          <h1 class="font-semibold text-neutral-900 text-base truncate">
            {{ status?.name || 'SoulCast' }}
          </h1>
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
        class="px-2 py-1.5 rounded-lg text-xs font-medium transition-colors border"
        :class="
          autoPlay
            ? 'bg-emerald-50 text-emerald-700 border-emerald-200 hover:bg-emerald-100'
            : 'bg-white text-neutral-500 border-neutral-200 hover:bg-neutral-50'
        "
        title="语音合成完成后自动顺序播放"
      >
        {{ autoPlay ? '自动播' : '手动播' }}
      </button>

      <button
        type="button"
        @click="emit('openLife')"
        class="px-2.5 py-1.5 rounded-lg text-xs font-medium bg-white text-neutral-700 border border-neutral-200 hover:bg-neutral-50 transition-colors"
        title="查看今日生活日志"
      >
        今日动态
      </button>
    </div>
  </header>
</template>
