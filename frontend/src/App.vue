<script setup lang="ts">
import { onLaunch } from '@dcloudio/uni-app'
import { useTheme } from './composables/useTheme'
import { useUserStore } from './stores/user'

// 何时调用：应用启动时自动执行一次；小程序优先微信登录，失败且允许时回退 mock；
// 全部失败不阻断核心功能，页面按游客态继续（出题仍可调用，只是不落库）。
// 用户资料统一由 Pinia 用户 Store 管理：启动登录后调用一次 GET /users/me。
const { applyNativeTheme } = useTheme()
const userStore = useUserStore()

onLaunch(() => {
  applyNativeTheme()
  void userStore.initialize()
})
</script>

<style lang="scss">
@import './styles/themes.scss';
@import './styles/common.scss';
@import './styles/wot-overrides.scss';

page {
  background-color: var(--color-bg);
  color: var(--color-text);
  font-family: -apple-system, BlinkMacSystemFont, 'Helvetica Neue', 'PingFang SC',
    'Microsoft YaHei', sans-serif;
}
</style>
