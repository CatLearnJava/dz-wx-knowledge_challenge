import { ref } from 'vue'
import { storeToRefs } from 'pinia'
import { isLoggedIn } from '../services/api'
import { useUserStore } from '../stores/user'

const AVATAR_MAX_SIZE_BYTES = 5 * 1024 * 1024
const AVATAR_ALLOWED_EXTENSIONS = ['jpg', 'jpeg', 'png', 'webp']
const AVATAR_ALLOWED_MIME_TYPES = [
  'image/jpeg',
  'image/jpg',
  'image/png',
  'image/webp',
]

function getFileExtension(path: string): string {
  const cleanPath = path.split('?')[0].split('#')[0]
  const dotIndex = cleanPath.lastIndexOf('.')
  return dotIndex >= 0 ? cleanPath.slice(dotIndex + 1).toLowerCase() : ''
}

function validateAvatarFile(
  filePath: string,
  size?: number,
  mimeType?: string,
): boolean {
  if (size !== undefined) {
    if (size <= 0) {
      uni.showToast({ title: '头像文件不能为空', icon: 'none' })
      return false
    }
    if (size > AVATAR_MAX_SIZE_BYTES) {
      uni.showToast({ title: '头像图片大小不能超过 5MB', icon: 'none' })
      return false
    }
  }
  const extension = getFileExtension(filePath)
  if (extension) {
    if (!AVATAR_ALLOWED_EXTENSIONS.includes(extension)) {
      uni.showToast({ title: '头像仅支持 JPG、PNG、WEBP 图片', icon: 'none' })
      return false
    }
    return true
  }
  const normalizedMime = (mimeType || '').toLowerCase()
  if (normalizedMime && !AVATAR_ALLOWED_MIME_TYPES.includes(normalizedMime)) {
    uni.showToast({ title: '头像仅支持 JPG、PNG、WEBP 图片', icon: 'none' })
    return false
  }
  return true
}

function getLocalFileSize(filePath: string): Promise<number | undefined> {
  return new Promise((resolve) => {
    try {
      const fs = uni.getFileSystemManager?.()
      if (!fs) {
        resolve(undefined)
        return
      }
      fs.getFileInfo({
        filePath,
        success: (res) => resolve(res.size),
        fail: () => resolve(undefined),
      })
    } catch {
      resolve(undefined)
    }
  })
}

export function useAvatarUpload() {
  const userStore = useUserStore()
  const { userInfo } = storeToRefs(userStore)

  const savingAvatar = ref(false)
  const avatarPreviewVisible = ref(false)
  const avatarActionVisible = ref(false)
  const cropVisible = ref(false)
  const cropSource = ref('')

  async function saveAvatar(
    avatarUrl: string,
    fileInfo?: { size?: number; mimeType?: string },
  ) {
    if (savingAvatar.value) return
    const fileSize =
      fileInfo?.size !== undefined
        ? fileInfo.size
        : await getLocalFileSize(avatarUrl)
    if (!validateAvatarFile(avatarUrl, fileSize, fileInfo?.mimeType)) return

    savingAvatar.value = true
    uni.showLoading({ title: '头像上传中...', mask: true })
    try {
      // 小程序 chooseAvatar 返回的是临时文件路径，需上传后端转存 COS 得到永久地址
      await userStore.uploadAvatar({ filePath: avatarUrl })
      uni.hideLoading()
      avatarActionVisible.value = false
      avatarPreviewVisible.value = false
      uni.showToast({ title: '头像已更新', icon: 'none' })
    } catch (err) {
      uni.hideLoading()
      uni.showToast({
        title: err instanceof Error ? err.message : '头像更新失败，请稍后重试',
        icon: 'none',
      })
    } finally {
      savingAvatar.value = false
    }
  }

  function closeAvatarActions() {
    avatarActionVisible.value = false
  }

  function closeAvatarPreview() {
    avatarActionVisible.value = false
    avatarPreviewVisible.value = false
  }

  function openAvatarActions() {
    if (!isLoggedIn.value || savingAvatar.value) return
    avatarActionVisible.value = true
  }

  function handlePreviewAvatar() {
    const avatarUrl = userInfo.value.avatar_url
    if (!avatarUrl) {
      if (isLoggedIn.value) openAvatarActions()
      return
    }
    avatarActionVisible.value = false
    avatarPreviewVisible.value = true
  }

  function handleChooseAvatar(event: {
    detail?: { avatarUrl?: string }
    avatarUrl?: string
  }) {
    if (!isLoggedIn.value) return
    const avatarUrl = event?.detail?.avatarUrl || event?.avatarUrl
    avatarActionVisible.value = false
    if (!avatarUrl) return
    void saveAvatar(avatarUrl)
  }

  function pickAvatarImage(sourceType: 'camera' | 'album') {
    if (!isLoggedIn.value || savingAvatar.value) return
    closeAvatarActions()
    uni.chooseImage({
      count: 1,
      sizeType: ['compressed'],
      sourceType: [sourceType],
      success: (res) => {
        const rawTempFiles = res.tempFiles as unknown
        const tempFile = (
          Array.isArray(rawTempFiles) ? rawTempFiles[0] : rawTempFiles
        ) as { path?: string; size?: number; type?: string } | undefined
        const filePath = res.tempFilePaths?.[0] || tempFile?.path
        if (!filePath) return
        // 进入裁剪页前先关闭预览层，避免真机上预览层盖住裁剪组件
        avatarPreviewVisible.value = false
        cropSource.value = filePath
        cropVisible.value = true
      },
      fail: (err) => {
        const errMsg = (err as { errMsg?: string })?.errMsg || ''
        if (!errMsg.includes('cancel')) {
          uni.showToast({ title: '选择图片失败，请重试', icon: 'none' })
        }
      },
    })
  }

  function handleTakePhoto() {
    pickAvatarImage('camera')
  }

  function handleChooseFromAlbum() {
    pickAvatarImage('album')
  }

  function handleCropCancel() {
    cropVisible.value = false
    cropSource.value = ''
    if (userInfo.value.avatar_url) {
      avatarPreviewVisible.value = true
    }
  }

  function handleCropConfirm(filePath: string) {
    cropVisible.value = false
    cropSource.value = ''
    if (!filePath) return
    void saveAvatar(filePath, { mimeType: 'image/jpeg' })
  }

  return {
    savingAvatar,
    avatarPreviewVisible,
    avatarActionVisible,
    cropVisible,
    cropSource,
    closeAvatarActions,
    closeAvatarPreview,
    openAvatarActions,
    handlePreviewAvatar,
    handleChooseAvatar,
    handleTakePhoto,
    handleChooseFromAlbum,
    handleCropCancel,
    handleCropConfirm,
  }
}
