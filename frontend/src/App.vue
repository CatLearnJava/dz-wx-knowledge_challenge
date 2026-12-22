<script setup lang="ts">
import { onLaunch } from '@dcloudio/uni-app'
import { ensureMockLogin } from './services/modules/auth'

// 何时调用：应用启动时自动执行一次，本地开发用预置学员账号换 token；
// 失败不阻断核心功能，页面按游客态继续（出题仍可调用，只是不落库）。
onLaunch(() => {
  void ensureMockLogin()
})
</script>

<style lang="scss">
page {
  background-color: #f7f3ee;
  color: #2b2118;
  font-family: -apple-system, BlinkMacSystemFont, 'Helvetica Neue', 'PingFang SC',
    'Microsoft YaHei', sans-serif;
}
</style>
