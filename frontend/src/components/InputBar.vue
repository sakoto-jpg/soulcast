<script setup lang="ts">
import { ref } from 'vue'

defineProps<{
  disabled: boolean
}>()

const emit = defineEmits<{
  send: [content: string]
  focus: []
}>()

const draft = ref('')
const textareaRef = ref<HTMLTextAreaElement | null>(null)

function adjustHeight() {
  const el = textareaRef.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = Math.min(el.scrollHeight, 120) + 'px'
}

function submit() {
  const text = draft.value.trim()
  if (!text) return
  emit('send', text)
  draft.value = ''
  if (textareaRef.value) {
    textareaRef.value.style.height = 'auto'
  }
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
    e.preventDefault()
    submit()
  }
}
</script>

<template>
  <footer class="safe-bottom bg-wechat-header border-t border-neutral-200/80 shrink-0">
    <div class="px-3 md:px-4 py-2.5 flex items-end gap-2">
      <textarea
        ref="textareaRef"
        v-model="draft"
        rows="1"
        enterkeyhint="send"
        :disabled="disabled"
        placeholder="发条消息聊聊..."
        @focus="emit('focus')"
        @input="adjustHeight"
        @keydown="onKeydown"
        class="flex-1 resize-none rounded-xl bg-white px-3.5 py-2.5 text-base sm:text-[15px] text-neutral-900 placeholder-neutral-400 border border-neutral-200/80 focus:outline-none focus:border-emerald-400 max-h-[120px] leading-snug"
      />
      <button
        type="button"
        :disabled="disabled || !draft.trim()"
        @click="submit"
        class="px-4 py-2.5 rounded-xl text-sm font-medium bg-emerald-500 text-white hover:bg-emerald-600 active:bg-emerald-700 disabled:bg-neutral-300 disabled:cursor-not-allowed transition shrink-0"
      >
        发送
      </button>
    </div>
  </footer>
</template>
