<script setup lang="ts">
import type { LifeLogItem } from '../types'

defineProps<{
  open: boolean
  logs: LifeLogItem[]
  triggering: boolean
  characterName: string
}>()

const emit = defineEmits<{
  close: []
  triggerLife: [forceProactive: boolean]
}>()
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="fixed inset-0 z-50 flex justify-end">
      <div class="fixed inset-0 bg-black/30 backdrop-blur-[1px]" @click="emit('close')" />

      <aside class="relative w-full max-w-sm bg-white h-full shadow-2xl flex flex-col z-10">
        <div class="safe-top border-b border-neutral-100 shrink-0">
          <div class="flex items-center justify-between px-4 py-3.5">
          <div>
            <h2 class="font-semibold text-neutral-900 text-base">{{ characterName }}的今日动态</h2>
            <p class="text-xs text-neutral-400 mt-0.5">后台生活引擎实时生成，聊天时会自然带入</p>
          </div>
          <button
            type="button"
            @click="emit('close')"
            class="w-9 h-9 rounded-lg text-neutral-400 hover:text-neutral-700 hover:bg-neutral-100 flex items-center justify-center"
          >
            ✕
          </button>
          </div>
        </div>

        <div class="flex-1 overflow-y-auto p-4 space-y-3">
          <div v-if="logs.length === 0" class="text-center py-12 text-neutral-400 text-sm">
            今天还没有生成生活碎片<br />
            <span class="text-xs">可以点击下方按钮手动触发一条看看效果</span>
          </div>

          <div
            v-for="log in logs"
            :key="log.id"
            class="p-3 rounded-xl bg-neutral-50 border border-neutral-100"
          >
            <div class="flex items-center justify-between text-xs mb-1.5">
              <span class="font-semibold text-emerald-700">{{ log.time_label }} · {{ log.activity }}</span>
              <span class="px-1.5 py-0.5 rounded bg-white text-neutral-500 border border-neutral-200/70">
                {{ log.mood }}
              </span>
            </div>
            <p class="text-sm text-neutral-700 leading-relaxed">{{ log.content }}</p>
            <p v-if="log.weather_snapshot" class="text-[11px] text-neutral-400 mt-1.5">
              {{ log.weather_snapshot }}
            </p>
          </div>
        </div>

        <div class="safe-bottom border-t border-neutral-100 bg-neutral-50/70 shrink-0">
          <div class="p-3 flex gap-2">
            <button
              type="button"
              :disabled="triggering"
              @click="emit('triggerLife', false)"
              class="flex-1 py-2.5 px-3 rounded-xl text-xs font-medium bg-emerald-500 text-white hover:bg-emerald-600 disabled:opacity-50 transition"
            >
              {{ triggering ? '生成中...' : '生成一条生活碎片' }}
            </button>
            <button
              type="button"
              :disabled="triggering"
              @click="emit('triggerLife', true)"
              class="py-2.5 px-3 rounded-xl text-xs font-medium bg-white text-neutral-700 border border-neutral-200 hover:bg-neutral-100 disabled:opacity-50 transition"
              title="强制附带一次主动找你聊天测试"
            >
              测试主动搭话
            </button>
          </div>
        </div>
      </aside>
    </div>
  </Teleport>
</template>
