<script setup lang="ts">
import { onLaunch } from '@dcloudio/uni-app'
import { ensureLogin } from './services/modules/auth'
import { useTheme } from './composables/useTheme'

// 何时调用：应用启动时自动执行一次；小程序优先微信登录，失败且允许时回退 mock；
// 全部失败不阻断核心功能，页面按游客态继续（出题仍可调用，只是不落库）。
const { applyNativeTheme } = useTheme()

onLaunch(() => {
  applyNativeTheme()
  void ensureLogin()
})
</script>

<style lang="scss">
@import './styles/themes.scss';
@import './styles/common.scss';

page {
  background-color: var(--color-bg);
  color: var(--color-text);
  font-family: -apple-system, BlinkMacSystemFont, 'Helvetica Neue', 'PingFang SC',
    'Microsoft YaHei', sans-serif;
}
</style>
