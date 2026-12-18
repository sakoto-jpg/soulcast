<script setup lang="ts">
import { ref } from 'vue'
import type { LifeLogItem, SurfItemData } from '../types'
import MemoryPanel from './MemoryPanel.vue'

defineProps<{
  open: boolean
  logs: LifeLogItem[]
  surfItems: SurfItemData[]
  triggering: boolean
  triggeringSurf: boolean
  characterId: string
  characterName: string
}>()

const emit = defineEmits<{
  close: []
  triggerLife: [forceProactive: boolean]
  triggerSurf: [forceShare: boolean]
}>()

const activeTab = ref<'life' | 'surf' | 'memory'>('life')
const disputedCount = ref(0)

const sourceLabelMap: Record<string, string> = {
  self_replay: '直播回放',
  self_video: '主号投稿',
  self_dynamic: '主号动态',
  self_search: 'B站自搜',
}
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="fixed inset-0 z-50 flex justify-end">
      <div class="fixed inset-0 bg-black/30 backdrop-blur-[1px]" @click="emit('close')" />

      <aside class="relative w-full max-w-md bg-white h-full shadow-2xl flex flex-col z-10">
        <div class="safe-top border-b border-neutral-100 shrink-0">
          <div class="flex items-center justify-between px-4 pt-3.5 pb-2.5">
            <div>
              <h2 class="font-semibold text-neutral-900 text-base">{{ characterName }}的动态与见闻</h2>
              <p class="text-xs text-neutral-400 mt-0.5">后台自动生成，聊天时会自然带入</p>
            </div>
            <button
              type="button"
              @click="emit('close')"
              class="w-9 h-9 rounded-lg text-neutral-400 hover:text-neutral-700 hover:bg-neutral-100 flex items-center justify-center"
            >
              ✕
            </button>
          </div>
          <div class="px-4 pb-2.5 flex gap-2">
            <button
              type="button"
              @click="activeTab = 'life'"
              class="px-3 py-1 rounded-lg text-xs font-medium transition"
              :class="activeTab === 'life' ? 'bg-emerald-500 text-white' : 'bg-neutral-100 text-neutral-600'"
            >
              生活碎片 ({{ logs.length }})
            </button>
            <button
              type="button"
              @click="activeTab = 'surf'"
              class="px-3 py-1 rounded-lg text-xs font-medium transition"
              :class="activeTab === 'surf' ? 'bg-pink-500 text-white' : 'bg-neutral-100 text-neutral-600'"
            >
              B站冲浪 ({{ surfItems.length }})
            </button>
            <button
              type="button"
              @click="activeTab = 'memory'"
              class="px-3 py-1 rounded-lg text-xs font-medium transition flex items-center gap-1"
              :class="activeTab === 'memory' ? 'bg-indigo-600 text-white' : 'bg-neutral-100 text-neutral-600'"
            >
              <span>长期记忆</span>
              <span
                v-if="disputedCount > 0"
                class="px-1.5 py-0.2 rounded-full text-[10px] font-semibold"
                :class="activeTab === 'memory' ? 'bg-amber-300 text-amber-950' : 'bg-amber-500 text-white'"
              >
                {{ disputedCount }}
              </span>
            </button>
          </div>
        </div>

        <!-- Tab 1: 生活碎片 -->
        <div v-if="activeTab === 'life'" class="flex-1 overflow-y-auto p-4 space-y-3">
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

        <!-- Tab 2: B 站冲浪见闻 -->
        <div v-else-if="activeTab === 'surf'" class="flex-1 overflow-y-auto p-4 space-y-3">
          <div v-if="surfItems.length === 0" class="text-center py-12 text-neutral-400 text-sm">
            最近还没有 B 站冲浪见闻<br />
            <span class="text-xs">在设置中粘贴 B 站 Cookie 后，可点击下方按钮立刻冲浪</span>
          </div>

          <div
            v-for="item in surfItems"
            :key="item.id"
            class="p-3 rounded-xl bg-neutral-50 border border-neutral-100 space-y-1.5"
          >
            <div class="flex items-center justify-between gap-2 text-[11px]">
              <span class="px-1.5 py-0.5 rounded bg-pink-50 text-pink-600 border border-pink-200/70 font-medium">
                {{ sourceLabelMap[item.source_type] || 'B站' }}
              </span>
              <span v-if="item.shared" class="text-emerald-600">已主动分享</span>
              <span v-else class="text-neutral-400">静默见闻</span>
            </div>
            <a
              :href="item.url"
              target="_blank"
              rel="noopener noreferrer"
              class="block text-xs font-semibold text-neutral-800 hover:text-pink-600 leading-snug"
            >
              {{ item.title }} ↗
            </a>
            <p class="text-xs text-neutral-600 leading-relaxed">{{ item.summary }}</p>
            <p class="text-[11px] text-neutral-400">{{ item.author }}</p>
          </div>
        </div>

        <!-- Tab 3: 长期记忆治理 -->
        <MemoryPanel
          v-else
          :character-id="characterId"
          :character-name="characterName"
          :active="open && activeTab === 'memory'"
          @disputed-count="disputedCount = $event"
        />

        <div v-if="activeTab !== 'memory'" class="safe-bottom border-t border-neutral-100 bg-neutral-50/70 shrink-0">
          <div v-if="activeTab === 'life'" class="p-3 flex gap-2">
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
          <div v-else class="p-3 flex gap-2">
            <button
              type="button"
              :disabled="triggeringSurf"
              @click="emit('triggerSurf', false)"
              class="flex-1 py-2.5 px-3 rounded-xl text-xs font-medium bg-pink-500 text-white hover:bg-pink-600 disabled:opacity-50 transition"
            >
              {{ triggeringSurf ? '冲浪中...' : '立刻冲浪一次' }}
            </button>
            <button
              type="button"
              :disabled="triggeringSurf"
              @click="emit('triggerSurf', true)"
              class="py-2.5 px-3 rounded-xl text-xs font-medium bg-white text-neutral-700 border border-neutral-200 hover:bg-neutral-100 disabled:opacity-50 transition"
              title="冲浪并强制发送一条带卡片的主动分享"
            >
              测试分享卡片
            </button>
          </div>
        </div>
      </aside>
    </div>
  </Teleport>
</template>
