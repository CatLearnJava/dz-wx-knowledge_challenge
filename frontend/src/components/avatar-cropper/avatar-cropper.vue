<script setup lang="ts">
import { computed, getCurrentInstance, nextTick, onMounted, ref } from 'vue'

const props = defineProps<{
  src: string
}>()

const emit = defineEmits<{
  (event: 'cancel'): void
  (event: 'confirm', filePath: string): void
}>()

const CANVAS_ID = 'avatarCropCanvas'
const CANVAS_SIZE = 300
const MAX_SCALE_MULTIPLIER = 4

const instance = getCurrentInstance()
const windowWidth = uni.getSystemInfoSync().windowWidth || 375
const cropSize = ref(Math.min(windowWidth - 48, 360))

const imageWidth = ref(0)
const imageHeight = ref(0)
const scale = ref(1)
const offsetX = ref(0)
const offsetY = ref(0)
const loadingImage = ref(true)
const exporting = ref(false)
const boxRect = ref({ left: 0, top: 0 })

type TouchPoint = { clientX: number; clientY: number }

const minScale = computed(() => {
  if (!imageWidth.value || !imageHeight.value) return 1
  return Math.max(
    cropSize.value / imageWidth.value,
    cropSize.value / imageHeight.value,
  )
})

const displayWidth = computed(() => imageWidth.value * scale.value)
const displayHeight = computed(() => imageHeight.value * scale.value)

const boxStyle = computed(() => ({
  width: `${cropSize.value}px`,
  height: `${cropSize.value}px`,
}))

const imageWrapStyle = computed(() => ({
  width: `${displayWidth.value}px`,
  height: `${displayHeight.value}px`,
  transform: `translate3d(${offsetX.value}px, ${offsetY.value}px, 0)`,
}))

function clampValue(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value))
}

function clampOffset(x: number, y: number) {
  const minX = cropSize.value - displayWidth.value
  const minY = cropSize.value - displayHeight.value
  return {
    x: clampValue(x, Math.min(minX, 0), 0),
    y: clampValue(y, Math.min(minY, 0), 0),
  }
}

function resetTransform() {
  if (!imageWidth.value || !imageHeight.value) return
  const initialScale = minScale.value
  scale.value = initialScale
  const width = imageWidth.value * initialScale
  const height = imageHeight.value * initialScale
  offsetX.value = (cropSize.value - width) / 2
  offsetY.value = (cropSize.value - height) / 2
}

function updateBoxRect() {
  uni
    .createSelectorQuery()
    .in(instance?.proxy)
    .select('.avatar-crop__box')
    .boundingClientRect((rect) => {
      const target = Array.isArray(rect) ? rect[0] : rect
      if (target && typeof target.left === 'number' && typeof target.top === 'number') {
        boxRect.value = { left: target.left, top: target.top }
      }
    })
    .exec()
}

function loadImage() {
  loadingImage.value = true
  uni.getImageInfo({
    src: props.src,
    success: (info) => {
      imageWidth.value = info.width
      imageHeight.value = info.height
      resetTransform()
      loadingImage.value = false
    },
    fail: () => {
      loadingImage.value = false
      uni.showToast({ title: '图片读取失败，请重试', icon: 'none' })
      emit('cancel')
    },
  })
}

onMounted(() => {
  loadImage()
  void nextTick(() => {
    updateBoxRect()
  })
  // 部分真机首帧布局稍晚，补一次位置查询，保证双指缩放锚点坐标准确
  setTimeout(() => {
    updateBoxRect()
  }, 120)
})

function getTouchPoints(event: TouchEvent): TouchPoint[] {
  const touches = event.touches || []
  const points: TouchPoint[] = []
  for (let i = 0; i < touches.length; i += 1) {
    const touch = touches[i]
    if (touch) {
      points.push({ clientX: touch.clientX, clientY: touch.clientY })
    }
  }
  return points
}

let gesture: 'none' | 'drag' | 'pinch' = 'none'
let dragStartX = 0
let dragStartY = 0
let dragStartOffsetX = 0
let dragStartOffsetY = 0
let pinchStartDistance = 1
let pinchStartScale = 1
let pinchAnchorImageX = 0
let pinchAnchorImageY = 0

function initDrag(touch: TouchPoint) {
  gesture = 'drag'
  dragStartX = touch.clientX
  dragStartY = touch.clientY
  dragStartOffsetX = offsetX.value
  dragStartOffsetY = offsetY.value
}

function initPinch(touches: TouchPoint[]) {
  const first = touches[0]
  const second = touches[1]
  if (!first || !second) return
  gesture = 'pinch'
  const dx = second.clientX - first.clientX
  const dy = second.clientY - first.clientY
  pinchStartDistance = Math.hypot(dx, dy) || 1
  pinchStartScale = scale.value
  const midX = (first.clientX + second.clientX) / 2 - boxRect.value.left
  const midY = (first.clientY + second.clientY) / 2 - boxRect.value.top
  pinchAnchorImageX = (midX - offsetX.value) / scale.value
  pinchAnchorImageY = (midY - offsetY.value) / scale.value
}

function handleTouchStart(event: TouchEvent) {
  if (boxRect.value.left === 0 && boxRect.value.top === 0) {
    updateBoxRect()
  }
  const touches = getTouchPoints(event)
  if (touches.length === 1) {
    initDrag(touches[0])
  } else if (touches.length >= 2) {
    initPinch(touches)
  }
}

function handleTouchMove(event: TouchEvent) {
  if (loadingImage.value) return
  const touches = getTouchPoints(event)
  if (touches.length === 1) {
    if (gesture !== 'drag') initDrag(touches[0])
    const touch = touches[0]
    const dx = touch.clientX - dragStartX
    const dy = touch.clientY - dragStartY
    const clamped = clampOffset(
      dragStartOffsetX + dx,
      dragStartOffsetY + dy,
    )
    offsetX.value = clamped.x
    offsetY.value = clamped.y
    return
  }
  if (touches.length >= 2) {
    if (gesture !== 'pinch') initPinch(touches)
    const first = touches[0]
    const second = touches[1]
    if (!first || !second) return
    const distance =
      Math.hypot(second.clientX - first.clientX, second.clientY - first.clientY) ||
      1
    const nextScale = clampValue(
      pinchStartScale * (distance / pinchStartDistance),
      minScale.value,
      minScale.value * MAX_SCALE_MULTIPLIER,
    )
    scale.value = nextScale
    const midX = (first.clientX + second.clientX) / 2 - boxRect.value.left
    const midY = (first.clientY + second.clientY) / 2 - boxRect.value.top
    const clamped = clampOffset(
      midX - pinchAnchorImageX * nextScale,
      midY - pinchAnchorImageY * nextScale,
    )
    offsetX.value = clamped.x
    offsetY.value = clamped.y
  }
}

function handleTouchEnd() {
  gesture = 'none'
}

function handleConfirm() {
  if (exporting.value || loadingImage.value || !imageWidth.value) return
  exporting.value = true
  const ctx = uni.createCanvasContext(CANVAS_ID, instance?.proxy)
  const sx = clampValue(-offsetX.value / scale.value, 0, Math.max(0, imageWidth.value - cropSize.value / scale.value))
  const sy = clampValue(-offsetY.value / scale.value, 0, Math.max(0, imageHeight.value - cropSize.value / scale.value))
  const sw = cropSize.value / scale.value
  ctx.setFillStyle('#ffffff')
  ctx.fillRect(0, 0, CANVAS_SIZE, CANVAS_SIZE)
  ctx.drawImage(props.src, sx, sy, sw, sw, 0, 0, CANVAS_SIZE, CANVAS_SIZE)
  ctx.draw(false, () => {
    uni.canvasToTempFilePath(
      {
        canvasId: CANVAS_ID,
        x: 0,
        y: 0,
        width: CANVAS_SIZE,
        height: CANVAS_SIZE,
        destWidth: 600,
        destHeight: 600,
        fileType: 'jpg',
        quality: 0.9,
        success: (res) => {
          exporting.value = false
          emit('confirm', res.tempFilePath)
        },
        fail: () => {
          exporting.value = false
          uni.showToast({ title: '裁剪失败，请重试', icon: 'none' })
        },
      },
      instance?.proxy,
    )
  })
}
</script>

<template>
  <view class="avatar-crop" @touchmove.stop.prevent>
    <view class="avatar-crop__topbar">
      <view class="avatar-crop__cancel" @click="emit('cancel')">
        <text>取消</text>
      </view>
      <text class="avatar-crop__title">裁剪头像</text>
      <view class="avatar-crop__placeholder" />
    </view>

    <view class="avatar-crop__body">
      <view
        class="avatar-crop__box"
        :style="boxStyle"
        @touchstart="handleTouchStart"
        @touchmove.stop.prevent="handleTouchMove"
        @touchend="handleTouchEnd"
        @touchcancel="handleTouchEnd"
      >
        <view class="avatar-crop__image-wrap" :style="imageWrapStyle">
          <image class="avatar-crop__image" :src="src" mode="scaleToFill" />
        </view>
        <view v-if="loadingImage" class="avatar-crop__loading">
          <text>图片加载中...</text>
        </view>
      </view>
      <text class="avatar-crop__hint">拖动图片或双指缩放，调整正方形裁剪区域</text>
    </view>

    <view class="avatar-crop__footer">
      <view
        class="avatar-crop__confirm"
        :class="{ 'is-disabled': exporting || loadingImage }"
        @click="handleConfirm"
      >
        <text>{{ exporting ? '处理中...' : '使用' }}</text>
      </view>
    </view>

    <canvas canvas-id="avatarCropCanvas" class="avatar-crop__canvas" />
  </view>
</template>

<style lang="scss" scoped>
.avatar-crop {
  position: fixed;
  top: 0;
  right: 0;
  bottom: 0;
  left: 0;
  z-index: 2500;
  display: flex;
  flex-direction: column;
  background-color: #000;
}

.avatar-crop__topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: calc(var(--status-bar-height) + 16rpx) 32rpx 16rpx;
}

.avatar-crop__cancel {
  min-width: 96rpx;
  color: #fff;
  font-size: 30rpx;
}

.avatar-crop__title {
  color: #fff;
  font-size: 32rpx;
  font-weight: 600;
}

.avatar-crop__placeholder {
  width: 96rpx;
}

.avatar-crop__body {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 0 24rpx;
}

.avatar-crop__box {
  position: relative;
  overflow: hidden;
  background-color: #111;
  box-shadow: inset 0 0 0 2rpx rgba(255, 255, 255, 0.9);
  touch-action: none;
}

.avatar-crop__image-wrap {
  position: absolute;
  top: 0;
  left: 0;
  will-change: transform;
}

.avatar-crop__image {
  display: block;
  width: 100%;
  height: 100%;
}

.avatar-crop__loading {
  position: absolute;
  top: 0;
  right: 0;
  bottom: 0;
  left: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background-color: rgba(0, 0, 0, 0.45);
  color: #fff;
  font-size: 26rpx;
}

.avatar-crop__hint {
  margin-top: 28rpx;
  color: rgba(255, 255, 255, 0.65);
  font-size: 24rpx;
}

.avatar-crop__footer {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  padding: 24rpx 40rpx calc(32rpx + env(safe-area-inset-bottom));
}

.avatar-crop__confirm {
  display: flex;
  align-items: center;
  justify-content: center;
  min-width: 160rpx;
  height: 72rpx;
  padding: 0 32rpx;
  border-radius: 999rpx;
  background-color: var(--color-primary);
  color: #fff;
  font-size: 30rpx;
  font-weight: 600;
}

.avatar-crop__confirm.is-disabled {
  opacity: 0.5;
}

.avatar-crop__canvas {
  position: fixed;
  top: -9999px;
  left: -9999px;
  width: 300px;
  height: 300px;
}
</style>
