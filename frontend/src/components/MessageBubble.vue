<script setup lang="ts">
import type { MessageItem } from '../types'
import VoiceBar from './VoiceBar.vue'

defineProps<{
  message: MessageItem
  timeDivider: string | null
  avatarText: string
  avatarUrl: string
}>()

const emit = defineEmits<{
  retryTts: [messageId: number]
}>()
</script>

<template>
  <div>
    <!-- 微信风格时间分割线 -->
    <div v-if="timeDivider" class="flex justify-center my-4">
      <span class="text-[11px] text-neutral-500 bg-black/[0.06] px-2.5 py-0.5 rounded-md">
        {{ timeDivider }}
      </span>
    </div>

    <!-- 用户消息（右侧） -->
    <div v-if="message.role === 'user'" class="flex justify-end items-start gap-2.5 mb-3">
      <div class="max-w-[78%] md:max-w-[620px] flex flex-col items-end">
        <div
          class="px-3.5 py-2.5 rounded-2xl rounded-tr-sm bg-wechat-bubble text-neutral-900 text-[15px] leading-relaxed whitespace-pre-wrap break-words shadow-xs"
        >
          {{ message.content }}
        </div>
      </div>
      <div
        class="w-9 h-9 rounded-lg bg-neutral-700 text-white text-xs font-medium flex items-center justify-center shrink-0 select-none"
      >
        我
      </div>
    </div>

    <!-- 角色消息（左侧） -->
    <div v-else class="flex justify-start items-start gap-2.5 mb-3">
      <img
        v-if="avatarUrl"
        :src="avatarUrl"
        class="w-9 h-9 rounded-lg object-cover shrink-0 bg-emerald-100"
      />
      <div
        v-else
        class="w-9 h-9 rounded-lg bg-gradient-to-br from-emerald-400 to-teal-500 text-white text-sm font-semibold flex items-center justify-center shrink-0 select-none"
      >
        {{ avatarText }}
      </div>

      <div class="max-w-[78%] md:max-w-[620px] flex flex-col items-start">
        <span
          v-if="message.source !== 'chat'"
          class="text-[10px] text-emerald-600 mb-0.5 ml-1"
        >
          {{ message.source === 'proactive_surf' ? '冲浪分享' : '主动找你' }}
        </span>
        <div
          class="px-3.5 py-2.5 rounded-2xl rounded-tl-sm bg-white text-neutral-900 text-[15px] leading-relaxed whitespace-pre-wrap break-words shadow-xs"
        >
          {{ message.content }}
        </div>
        <VoiceBar :message="message" @retry="(id) => emit('retryTts', id)" />
      </div>
    </div>
  </div>
</template>
