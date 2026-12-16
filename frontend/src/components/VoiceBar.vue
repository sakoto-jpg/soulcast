<script setup lang="ts">
import { computed } from 'vue'
import { useAudioPlayer } from '../composables/useAudioPlayer'
import type { MessageItem } from '../types'

const props = defineProps<{
  message: MessageItem
}>()

const emit = defineEmits<{
  retry: [messageId: number]
}>()

const { playingId, toggle } = useAudioPlayer()
const isPlaying = computed(() => playingId.value === props.message.id)

function onPlayClick() {
  if (props.message.audio_url) {
    toggle(props.message.id, props.message.audio_url, props.message.emotion || '')
  }
}
</script>

<template>
  <div v-if="message.audio_status !== 'none'" class="mt-1.5">
    <button
      v-if="message.audio_status === 'ready' && message.audio_url"
      type="button"
      @click="onPlayClick"
      class="inline-flex items-center gap-2 px-3 py-1.5 rounded-xl text-xs bg-white border border-neutral-200/90 text-neutral-700 hover:bg-neutral-50 active:scale-[0.98] transition shadow-xs"
    >
      <span class="flex items-end gap-0.5 h-3">
        <span
          class="w-0.5 rounded-full bg-emerald-500 transition-all"
          :class="isPlaying ? 'h-3 animate-pulse' : 'h-1.5'"
        />
        <span
          class="w-0.5 rounded-full bg-emerald-500 transition-all"
          :class="isPlaying ? 'h-2 animate-pulse' : 'h-2.5'"
        />
        <span
          class="w-0.5 rounded-full bg-emerald-500 transition-all"
          :class="isPlaying ? 'h-3 animate-pulse' : 'h-2'"
        />
      </span>
      <span>{{ isPlaying ? '播放中...' : '点击播放语音' }}</span>
    </button>

    <span
      v-else-if="message.audio_status === 'pending'"
      class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-xl text-[11px] bg-white/70 text-neutral-400 border border-neutral-200/60"
    >
      <span class="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-ping" />
      语音合成中...
    </span>

    <button
      v-else-if="message.audio_status === 'failed'"
      type="button"
      @click="emit('retry', message.id)"
      class="inline-flex items-center gap-1 px-2.5 py-1 rounded-xl text-[11px] bg-red-50 text-red-500 border border-red-200/70 hover:bg-red-100 transition"
    >
      语音失败，点击重试
    </button>
  </div>
</template>
