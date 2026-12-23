/**
 * v-debounce 自定义指令：给元素绑定防抖 click（H5 通过 addEventListener 实现）。
 *
 * 用法：
 *   v-debounce="{ handler: handleGenerate, delay: 300 }"
 *   v-debounce="handleGenerate"
 *
 * 说明：
 * - 小程序端若指令宿主不支持 DOM addEventListener，指令会静默跳过；
 *   页面层仍保留 loading 期间忽略提交的兜底逻辑，保证不会重复请求。
 * - 卸载时自动清理监听与定时器。
 */

import type { Directive } from 'vue'

export interface DebounceBinding {
  handler: (event?: Event) => void
  delay?: number
}

type DebounceValue = DebounceBinding | ((event?: Event) => void)

interface DebounceState {
  handler?: (event?: Event) => void
  delay: number
  timer: ReturnType<typeof setTimeout> | null
  listener?: (event: Event) => void
  cleanup?: () => void
}

interface DebounceElement extends HTMLElement {
  __debounceState__?: DebounceState
}

function normalizeBinding(
  value: DebounceValue | undefined,
): { handler?: (event?: Event) => void; delay: number } {
  if (typeof value === 'function') {
    return { handler: value, delay: 300 }
  }
  return {
    handler: value?.handler,
    delay: typeof value?.delay === 'number' && value.delay >= 0 ? value.delay : 300,
  }
}

/**
 * 防抖函数工厂：供小程序端使用（微信小程序编译不支持自定义指令，
 * 模板中用同一套防抖逻辑的 @click 兜底，逻辑与指令保持一致）。
 */
export function createDebouncedHandler(
  handler: (event?: Event) => void,
  delay = 300,
): (event?: Event) => void {
  let timer: ReturnType<typeof setTimeout> | null = null
  return (event?: Event) => {
    if (timer) clearTimeout(timer)
    timer = setTimeout(() => {
      timer = null
      handler(event)
    }, delay)
  }
}

export const debounce: Directive<DebounceElement, DebounceValue> = {
  mounted(el, binding) {
    const { handler, delay } = normalizeBinding(binding.value)
    if (!handler || typeof el.addEventListener !== 'function') return

    const state: DebounceState = { handler, delay, timer: null }
    const listener = (event: Event) => {
      if (state.timer) clearTimeout(state.timer)
      state.timer = setTimeout(() => {
        state.timer = null
        state.handler?.(event)
      }, state.delay)
    }
    state.listener = listener
    state.cleanup = () => {
      if (state.timer) {
        clearTimeout(state.timer)
        state.timer = null
      }
      el.removeEventListener('click', listener)
    }
    el.addEventListener('click', listener)
    el.__debounceState__ = state
  },
  updated(el, binding) {
    const state = el.__debounceState__
    if (!state) return
    const next = normalizeBinding(binding.value)
    if (next.handler) state.handler = next.handler
    if (typeof next.delay === 'number') state.delay = next.delay
  },
  beforeUnmount(el) {
    el.__debounceState__?.cleanup?.()
    delete el.__debounceState__
  },
}
