import { ref } from 'vue'
import { apiRequest, captureAuthSession } from './api.js'

export function useAnalysisHistory() {
  const items = ref([]), loading = ref(false), error = ref(''), hasMore = ref(false)
  const selected = ref(null), detailLoading = ref(false), detailError = ref('')
  let listVersion = 0, detailVersion = 0, offset = 0
  const load = async (append = false) => {
    const version = ++listVersion, isCurrent = captureAuthSession()
    loading.value = true
    error.value = ''
    const start = append ? offset : 0
    try {
      const response = await apiRequest(`/analysis/history?offset=${start}&limit=20`)
      if (!response.ok) throw new Error(await response.text())
      const data = await response.json()
      if (!isCurrent() || version !== listVersion) return
      items.value = append ? [...items.value, ...data.items] : data.items
      offset = start + data.items.length
      hasMore.value = data.hasMore
    } catch (e) {
      if (isCurrent() && version === listVersion) error.value = e.message || '历史记录加载失败'
    } finally {
      if (isCurrent() && version === listVersion) loading.value = false
    }
  }
  const open = async item => {
    const version = ++detailVersion, isCurrent = captureAuthSession()
    selected.value = { ...item, content: '' }
    detailLoading.value = true
    detailError.value = ''
    try {
      const response = await apiRequest(`/analysis/history/${item.mediaId}/${item.digest}`)
      if (!response.ok) throw new Error(await response.text())
      const data = await response.json()
      if (!isCurrent() || version !== detailVersion) return
      selected.value = { ...item, ...data, updatedAt: item.updatedAt }
      if (!data.available) detailError.value = data.error || '这条分析暂时无法读取'
    } catch (e) {
      if (isCurrent() && version === detailVersion) detailError.value = e.message || '分析加载失败'
    } finally {
      if (isCurrent() && version === detailVersion) detailLoading.value = false
    }
  }
  const back = () => {
    detailVersion += 1
    selected.value = null
    detailLoading.value = false
    detailError.value = ''
  }
  const dispose = () => {
    listVersion += 1
    back()
    items.value = []
  }
  return { items, loading, error, hasMore, selected, detailLoading, detailError, load, open, back, dispose }
}
