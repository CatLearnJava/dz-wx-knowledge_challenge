<script setup lang="ts">
import { computed, ref } from 'vue'
import { storeToRefs } from 'pinia'
import { isLoggedIn } from '../../services/api'
import { useUserStore } from '../../stores/user'

const userStore = useUserStore()
const { userInfo } = storeToRefs(userStore)

const editing = ref(false)
const draft = ref('')
const saving = ref(false)

const nickname = computed(() => userInfo.value.nickname || '学习者')

function startEdit() {
  if (!isLoggedIn.value || saving.value) return
  draft.value = userInfo.value.nickname || ''
  editing.value = true
}

function cancelEdit() {
  if (saving.value) return
  editing.value = false
  draft.value = ''
}

function handleInput(event: Event) {
  const detail = (event as unknown as { detail?: { value?: string } }).detail
  draft.value = detail?.value ?? ''
}

async function handleSave() {
  if (saving.value) return
  const trimmed = draft.value.trim()
  if (!trimmed) {
    uni.showToast({ title: '昵称不能为空', icon: 'none' })
    return
  }
  if (trimmed.length > 100) {
    uni.showToast({ title: '昵称最多 100 个字符', icon: 'none' })
    return
  }
  if (trimmed === userInfo.value.nickname) {
    editing.value = false
    draft.value = ''
    return
  }

  saving.value = true
  try {
    await userStore.updateProfile({ nickname: trimmed })
    editing.value = false
    draft.value = ''
    uni.showToast({ title: '昵称已更新', icon: 'none' })
  } catch (err) {
    uni.showToast({
      title: err instanceof Error ? err.message : '保存失败，请稍后重试',
      icon: 'none',
    })
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <view class="nickname-editor">
    <view v-if="editing" class="nickname-editor__form">
      <input
        class="nickname-editor__input"
        type="nickname"
        :value="draft"
        maxlength="100"
        placeholder="请输入昵称"
        :focus="editing"
        confirm-type="done"
        @input="handleInput"
        @confirm="handleSave"
      />
      <view class="nickname-editor__actions">
        <view class="nickname-editor__action" @click="handleSave">
          <text>{{ saving ? '保存中...' : '保存' }}</text>
        </view>
        <view
          class="nickname-editor__action nickname-editor__action--cancel"
          @click="cancelEdit"
        >
          <text>取消</text>
        </view>
      </view>
    </view>
    <view
      v-else
      class="nickname-editor__name-row"
      :class="{ 'is-editable': isLoggedIn }"
      @click="startEdit"
    >
      <text class="nickname-editor__name">{{ nickname }}</text>
      <text v-if="isLoggedIn" class="nickname-editor__name-edit">✎</text>
    </view>
  </view>
</template>

<style lang="scss" scoped>
.nickname-editor {
  display: flex;
  flex-direction: column;
  align-items: center;
  width: 100%;
}

.nickname-editor__form {
  display: flex;
  flex-direction: column;
  align-items: center;
  width: 100%;
  margin-bottom: 8rpx;
}

.nickname-editor__input {
  width: 380rpx;
  height: 68rpx;
  padding: 0 20rpx;
  border-radius: var(--radius-pill);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  font-size: 28rpx;
  color: var(--color-text);
  text-align: center;
  box-sizing: border-box;
}

.nickname-editor__actions {
  display: flex;
  gap: 16rpx;
  margin-top: 12rpx;
}

.nickname-editor__action {
  padding: 10rpx 28rpx;
  border-radius: var(--radius-pill);
  background: var(--color-primary-gradient);
  color: var(--color-on-primary);
  font-size: 24rpx;
}

.nickname-editor__action--cancel {
  background: var(--color-surface-muted);
  color: var(--color-text-secondary);
  border: 2rpx solid var(--color-border);
}

.nickname-editor__name-row {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8rpx;
  margin-bottom: 8rpx;
  padding: 4rpx 16rpx;
  border-radius: var(--radius-pill);
}

.nickname-editor__name-row.is-editable {
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
}

.nickname-editor__name {
  font-size: 36rpx;
  font-weight: 700;
  color: var(--color-text);
}

.nickname-editor__name-edit {
  font-size: 24rpx;
  color: var(--color-text-tertiary);
}
</style>
