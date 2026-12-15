<script setup lang="ts">
import type { CharacterStatus } from '../types'

defineProps<{
  status: CharacterStatus | null
  otherUnreadCount: number
  typing: boolean
  connected: boolean
  autoPlay: boolean
}>()

const emit = defineEmits<{
  back: []
  toggleTts: []
  toggleAutoPlay: []
  openLife: []
  openSettings: []
}>()
</script>

<template>
  <header class="safe-top bg-wechat-header border-b border-neutral-200/80 select-none shrink-0">
    <div class="h-14 px-2.5 md:px-4 flex items-center justify-between gap-2">
      <!-- 左侧：手机返回按钮 + 头像 + 角色信息 -->
      <div class="flex items-center gap-2 md:gap-3 min-w-0">
        <!-- 手机端返回好友列表 -->
        <button
          type="button"
          @click="emit('back')"
          class="md:hidden inline-flex items-center gap-0.5 h-9 px-1.5 -ml-1 rounded-xl text-neutral-700 active:bg-neutral-200/80 transition-colors shrink-0"
          aria-label="返回好友列表"
        >
          <svg class="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
            <polyline points="15 18 9 12 15 6" />
          </svg>
          <span
            v-if="otherUnreadCount > 0"
            class="min-w-[18px] h-[18px] px-1 rounded-full bg-red-500 text-white text-[10px] font-semibold flex items-center justify-center"
          >
            {{ otherUnreadCount > 99 ? '99+' : otherUnreadCount }}
          </span>
        </button>

        <!-- 头像与连接点 -->
        <div class="relative shrink-0">
          <img
            v-if="status?.avatar"
            :src="status.avatar"
            :alt="status.name"
            class="w-9 h-9 md:w-10 md:h-10 rounded-lg object-cover bg-emerald-100"
          />
          <div
            v-else
            class="w-9 h-9 md:w-10 md:h-10 rounded-lg bg-gradient-to-br from-emerald-400 to-teal-500 text-white font-semibold flex items-center justify-center text-sm md:text-base shadow-sm"
          >
            {{ status?.name?.slice(0, 1) || '豆' }}
          </div>
          <span
            class="absolute -bottom-0.5 -right-0.5 w-2.5 h-2.5 rounded-full border-2 border-wechat-header"
            :class="connected ? 'bg-emerald-500' : 'bg-amber-400'"
            :title="connected ? '已连接' : '重连中'"
          />
        </div>

        <!-- 名字、心情与活动天气 -->
        <div class="min-w-0">
          <div class="flex items-center gap-1.5">
            <h2 class="font-semibold text-neutral-900 text-[15px] md:text-base truncate">
              {{ status?.name || 'SoulCast' }}
            </h2>
            <span
              v-if="status?.mood"
              class="text-[10px] md:text-[11px] px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-700 border border-emerald-200/60 shrink-0"
            >
              {{ status.mood }}
            </span>
          </div>
          <p class="text-[11px] md:text-xs text-neutral-500 truncate mt-0.5">
            <template v-if="typing">对方正在输入...</template>
            <template v-else>
              <span>{{ status?.activity || '在线中' }}</span>
              <span v-if="status?.weather" class="mx-1 text-neutral-300">·</span>
              <span v-if="status?.weather">{{ status.weather }}</span>
            </template>
          </p>
        </div>
      </div>

      <!-- 右侧操作区：手机端紧凑图标，PC 端清晰文字按钮 -->
      <div class="flex items-center gap-1 md:gap-1.5 shrink-0">
        <template v-if="status?.tts_configured !== false">
          <!-- 语音开关 -->
          <button
            type="button"
            @click="emit('toggleTts')"
            class="h-8 w-8 md:h-auto md:w-auto md:px-2.5 md:py-1.5 rounded-lg text-xs font-medium transition-colors border flex items-center justify-center"
            :class="
              status?.tts_enabled
                ? 'bg-emerald-50 text-emerald-700 border-emerald-200 hover:bg-emerald-100'
                : 'bg-white text-neutral-400 md:text-neutral-500 border-neutral-200 hover:bg-neutral-50'
            "
            :title="status?.tts_enabled ? '语音合成：已开启' : '语音合成：已关闭'"
            :aria-label="status?.tts_enabled ? '关闭语音合成' : '开启语音合成'"
          >
            <svg class="w-4 h-4 md:hidden" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5" />
              <path v-if="status?.tts_enabled" d="M15.54 8.46a5 5 0 0 1 0 7.07" />
              <path v-if="status?.tts_enabled" d="M19.07 4.93a10 10 0 0 1 0 14.14" />
              <line v-else x1="23" y1="9" x2="17" y2="15" />
              <line v-if="!status?.tts_enabled" x1="17" y1="9" x2="23" y2="15" />
            </svg>
            <span class="hidden md:inline">{{ status?.tts_enabled ? '语音开' : '语音关' }}</span>
          </button>

          <!-- 自动播放开关 -->
          <button
            v-if="status?.tts_enabled"
            type="button"
            @click="emit('toggleAutoPlay')"
            class="h-8 w-8 md:h-auto md:w-auto md:px-2.5 md:py-1.5 rounded-lg text-xs font-medium transition-colors border flex items-center justify-center"
            :class="
              autoPlay
                ? 'bg-emerald-50 text-emerald-700 border-emerald-200 hover:bg-emerald-100'
                : 'bg-white text-neutral-400 md:text-neutral-500 border-neutral-200 hover:bg-neutral-50'
            "
            :title="autoPlay ? '语音自动播放：开启' : '语音自动播放：手动'"
            :aria-label="autoPlay ? '切换为手动播放' : '切换为自动播放'"
          >
            <svg class="w-4 h-4 md:hidden" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <polygon v-if="autoPlay" points="5 3 19 12 5 21 5 3" />
              <template v-else>
                <rect x="6" y="4" width="4" height="16" />
                <rect x="14" y="4" width="4" height="16" />
              </template>
            </svg>
            <span class="hidden md:inline">{{ autoPlay ? '自动播' : '手动播' }}</span>
          </button>
        </template>
        <span
          v-else
          class="hidden md:inline-block px-2 py-1.5 rounded-lg text-[11px] bg-neutral-100 text-neutral-400 border border-neutral-200/60"
          title="该角色尚未配置语音模型"
        >
          纯文字
        </span>

        <!-- 今日动态 -->
        <button
          type="button"
          @click="emit('openLife')"
          class="h-8 w-8 md:h-auto md:w-auto md:px-2.5 md:py-1.5 rounded-lg text-xs font-medium bg-white text-neutral-700 border border-neutral-200 hover:bg-neutral-50 active:bg-neutral-100 transition-colors flex items-center justify-center"
          title="查看今日生活日志"
          aria-label="今日动态"
        >
          <svg class="w-4 h-4 md:hidden" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="12" cy="12" r="10" />
            <polyline points="12 6 12 12 16 14" />
          </svg>
          <span class="hidden md:inline">动态</span>
        </button>

        <!-- 设置 -->
        <button
          type="button"
          @click="emit('openSettings')"
          class="h-8 w-8 md:h-auto md:w-auto md:px-2.5 md:py-1.5 rounded-lg text-xs font-medium bg-white text-neutral-700 border border-neutral-200 hover:bg-neutral-50 active:bg-neutral-100 transition-colors flex items-center justify-center"
          title="角色与全局系统设置"
          aria-label="设置"
        >
          <svg class="w-4 h-4 md:hidden" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="12" cy="12" r="3" />
            <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
          </svg>
          <span class="hidden md:inline">设置</span>
        </button>
      </div>
    </div>
  </header>
</template>
