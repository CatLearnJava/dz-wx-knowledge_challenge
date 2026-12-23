/**
 * 主题元数据：与 styles/themes.scss 中的 .theme-* class 一一对应。
 * 颜色 token 以 themes.scss 的 CSS 变量为准，这里只存放 JS 侧需要的值与展示元信息
 * （如原生导航栏颜色、canvas 圆环渐变颜色、主题切换预览色）。
 */

export type ThemeId = 'warm' | 'ocean'

export interface ThemeMeta {
  id: ThemeId
  name: string
  className: string
  /** 主题切换选项的预览渐变 */
  previewGradient: string
  /** wot-design-uni wd-circle 的进度渐变色（canvas 需要真实色值） */
  ringGradient: { start: string; end: string }
  /** wd-circle 轨道颜色（canvas 需要真实色值） */
  ringTrackColor: string
  navBackgroundColor: string
  navFrontColor: '#000000' | '#ffffff'
  backgroundColor: string
}

export const DEFAULT_THEME_ID: ThemeId = 'warm'

export const THEMES: Record<ThemeId, ThemeMeta> = {
  warm: {
    id: 'warm',
    name: '暖橙',
    className: 'theme-warm',
    previewGradient: 'linear-gradient(135deg, #ff9f5a 0%, #f06d2f 100%)',
    ringGradient: { start: '#ff9f5a', end: '#f06d2f' },
    ringTrackColor: '#f0e3d5',
    navBackgroundColor: '#f8f4ef',
    navFrontColor: '#000000',
    backgroundColor: '#f8f4ef',
  },
  ocean: {
    id: 'ocean',
    name: '海盐蓝',
    className: 'theme-ocean',
    previewGradient: 'linear-gradient(135deg, #56a6ea 0%, #2f7fd6 100%)',
    ringGradient: { start: '#56a6ea', end: '#2f7fd6' },
    ringTrackColor: '#dbe6f0',
    navBackgroundColor: '#f3f7fb',
    navFrontColor: '#000000',
    backgroundColor: '#f3f7fb',
  },
}

export const THEME_OPTIONS: ThemeMeta[] = [THEMES.warm, THEMES.ocean]

export function normalizeThemeId(value: unknown): ThemeId {
  return value === 'ocean' ? 'ocean' : DEFAULT_THEME_ID
}
