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
      <wd-input
        v-model="draft"
        type="nickname"
        :maxlength="100"
        placeholder="请输入昵称"
        :focus="editing"
        confirm-type="done"
        no-border
        custom-class="nickname-editor__input"
        custom-input-class="nickname-editor__input-inner"
        @confirm="handleSave"
      />
      <view class="nickname-editor__actions">
        <wd-button
          type="primary"
          size="small"
          round
          :loading="saving"
          @click="handleSave"
        >
          {{ saving ? '保存中...' : '保存' }}
        </wd-button>
        <wd-button type="info" plain size="small" round @click="cancelEdit">
          取消
        </wd-button>
      </view>
    </view>
    <view
      v-else
      class="nickname-editor__name-row"
      :class="{ 'is-editable': isLoggedIn }"
      @click="startEdit"
    >
      <text class="nickname-editor__name">{{ nickname }}</text>
      <wd-icon
        v-if="isLoggedIn"
        name="edit"
        size="26rpx"
        color="var(--color-text-tertiary)"
        custom-class="nickname-editor__name-edit"
      />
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

:deep(.nickname-editor__input) {
  width: 420rpx;
  height: 68rpx;
  padding: 0 20rpx;
  border-radius: var(--radius-pill);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  box-sizing: border-box;
  overflow: hidden;
}

:deep(.nickname-editor__input .wd-input__body) {
  padding: 0;
}

:deep(.nickname-editor__input-inner) {
  height: 64rpx;
  font-size: 28rpx;
  color: var(--color-text);
  text-align: center;
}

.nickname-editor__actions {
  display: flex;
  gap: 16rpx;
  margin-top: 12rpx;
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

:deep(.nickname-editor__name-edit) {
  color: var(--color-text-tertiary);
}
</style>
