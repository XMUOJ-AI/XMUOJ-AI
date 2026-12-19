import { beforeEach, expect, test, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import KnowledgeReadings from '../src/pages/oj/views/knowledge/KnowledgeReadings.vue'

const request = vi.hoisted(() => vi.fn())
vi.mock('@/api/agent', () => ({ contractRequest: request, errorText: error => error.message }))

const article = { chunk_id: 'article-1', title: '队列', excerpt: '<b>先进先出</b>' }
const point = { code: 'bfs', name: '广度优先搜索' }
const create = () => mount(KnowledgeReadings, { props: { point }, global: { mocks: { $store: { getters: { user: { id: 42 } } } } } })
beforeEach(() => { request.mockReset() })

test('readings only search on submit, label fallback and render plain text', async () => {
  const wrapper = create()
  await wrapper.find('input').setValue('  逐层访问  ')
  expect(request).not.toHaveBeenCalled()
  request.mockResolvedValue({ method: 'topic', articles: [article] })
  await wrapper.find('form').trigger('submit')
  await flushPromises()
  expect(request).toHaveBeenCalledWith('post', 'learning/readings', { knowledge_code: 'bfs', query: '逐层访问' })
  expect(wrapper.text()).toContain('没有直接匹配')
  expect(wrapper.find('b').exists()).toBe(false)
  expect(wrapper.text()).toContain(article.excerpt)
  await wrapper.find('input').setValue('下一次查询')
  expect(wrapper.text()).not.toContain(article.excerpt)
  wrapper.unmount()
})

test('switching topics ignores delayed results and clears the original question', async () => {
  let finish
  request.mockImplementation(() => new Promise(resolve => { finish = resolve }))
  const wrapper = create()
  await wrapper.find('input').setValue('旧问题')
  await wrapper.find('form').trigger('submit')
  await wrapper.setProps({ point: { code: 'dfs', name: '深度优先搜索' } })
  finish({ method: 'semantic', articles: [article] })
  await flushPromises()
  expect(wrapper.find('input').element.value).toBe('')
  expect(wrapper.find('article').exists()).toBe(false)
  wrapper.unmount()
})
