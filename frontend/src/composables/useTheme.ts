/**
 * 主题组合式函数：读写本地存储 appTheme，提供当前主题 class 与切换方法。
 *
 * 何时调用：
 * - 各页面根节点绑定 themeClass；
 * - 页面 onShow 时调用 applyNativeTheme() 同步原生导航栏颜色；
 * - “我的”页主题色行调用 setTheme(id) 切换并持久化。
 */

import { computed, ref } from 'vue'
import {
  DEFAULT_THEME_ID,
  normalizeThemeId,
  THEME_OPTIONS,
  THEMES,
  type ThemeId,
  type ThemeMeta,
} from '../theme/themes'

export const THEME_STORAGE_KEY = 'appTheme'

function readStoredTheme(): ThemeId {
  try {
    return normalizeThemeId(uni.getStorageSync(THEME_STORAGE_KEY))
  } catch {
    return DEFAULT_THEME_ID
  }
}

// 模块级共享状态：任一页面切换主题后，其他页面同步感知
const themeId = ref<ThemeId>(readStoredTheme())

export function useTheme() {
  const theme = computed<ThemeMeta>(() => THEMES[themeId.value])
  const themeClass = computed(() => THEMES[themeId.value].className)

  function applyNativeTheme(target?: ThemeMeta) {
    const meta = target ?? THEMES[themeId.value]
    // #ifndef H5
    uni.setNavigationBarColor({
      frontColor: meta.navFrontColor,
      backgroundColor: meta.navBackgroundColor,
      fail: () => undefined,
    })
    // #endif
  }

  function setTheme(id: ThemeId) {
    const next = normalizeThemeId(id)
    themeId.value = next
    try {
      uni.setStorageSync(THEME_STORAGE_KEY, next)
    } catch {
      // 存储失败时仍保持当前内存态生效
    }
    applyNativeTheme(THEMES[next])
  }

  return {
    themeId,
    theme,
    themeClass,
    themeOptions: THEME_OPTIONS,
    setTheme,
    applyNativeTheme,
  }
}
