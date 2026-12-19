import { afterEach, expect, test, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { h, ref } from 'vue'
import { createStore } from 'vuex'
import Problem from '../src/pages/oj/views/problem/Problem.vue'
import katex from '../src/plugins/katex'
import api from '@oj/api'

const pending = vi.hoisted(() => [])
vi.mock('@oj/api', () => ({ default: {
  getProblem: vi.fn(() => new Promise(resolve => pending.push(resolve))),
  submitCode: vi.fn(), getSubmission: vi.fn(),
  submissionExists: vi.fn(() => Promise.resolve({ data: { data: false } }))
} }))
vi.mock('../src/store', () => ({ types: { CHANGE_CONTEST_ITEM_VISIBLE: 'visibility' } }))
vi.mock('../src/pages/oj/components/CodeMirror.vue', () => ({ default: { render: () => null } }))
vi.mock('../src/pages/oj/views/problem/ProblemGuidance.vue', () => ({ default: { render: () => null } }))
vi.mock('@/i18n', () => ({ default: { t: key => key } }))

const Slot = { inheritAttrs: false, setup (_, { slots }) { return () => h('div', slots.default && slots.default()) } }
const fixture = (id, samples) => ({
  id, _id: String(1000 + id), title: 'Mock ' + id,
  description: '<span>计算 $a+b$。</span>', input_description: '<span>输入 $a$ 和 $b$。</span>', output_description: '<span>输出 $a+b$。</span>',
  hint: '<span>考虑 $0$。</span>', source: '练习 $x$', samples,
  created_by: { username: 'teacher' }, template: {}, languages: ['C++'], tags: ['模拟'],
  io_mode: { io_mode: 'File IO', input: 'input.txt', output: 'output.txt' }, can_download_test_case: true
})

const mountProblem = (hiddenResults = false, studentId = 23) => {
  pending.length = 0
  const route = ref({ name: 'problem-details', params: { problemID: '1001', contestID: hiddenResults ? '7' : undefined }, query: {} })
  const store = createStore({
    state: { contest: { contest: {} } },
    getters: { user: () => ({ id: studentId }), problemSubmitDisabled: () => false, contestRuleType: () => hiddenResults ? 'OI' : 'ACM', OIContestRealTimePermission: () => !hiddenResults, contestStatus: () => '0', canViewContestRank: () => false, isAuthenticated: () => true },
    mutations: { visibility () {} }, actions: { changeDomTitle () {} }
  })
  const wrapper = mount(Problem, {
    global: {
      plugins: [store, katex, { install (app) { Object.defineProperty(app.config.globalProperties, '$route', { get: () => route.value }) } }],
      mocks: { $error: vi.fn(), $Modal: { success: vi.fn() }, $t: key => key, $i18n: { t: key => key }, $Loading: { start () {}, finish () {}, error () {} } },
      directives: { clipboard: {} },
      stubs: Object.fromEntries(['Panel', 'Card', 'Row', 'Col', 'Button', 'Icon', 'Tag', 'Tooltip', 'Poptip', 'Input', 'VerticalMenu', 'VerticalMenuItem', 'ECharts', 'Modal', 'RouterLink', 'Alert'].map(name => [name, Slot]))
    }
  })
  return { wrapper, route }
}

test('real Problem math leaves preserve Vue anchors during load, sample changes and route changes', async () => {
  const { wrapper, route } = mountProblem()
  expect(pending).toHaveLength(1)
  pending.shift()({ data: { data: fixture(1, [{ input: '1 2', output: '3' }, { input: '2 3', output: '5' }]) } })
  await flushPromises()
  expect(wrapper.findAll('.sample')).toHaveLength(2)
  expect(wrapper.findAll('#problem-content .katex').length).toBeGreaterThanOrEqual(6)
  expect(wrapper.get('#problem-content').text()).toContain('input.txt')

  // Remove and restore adjacent v-if/v-for fragments after KaTeX has changed leaf DOM.
  await wrapper.setData({ problem: { ...wrapper.vm.problem, samples: [], hint: '', source: '', can_download_test_case: false, io_mode: { io_mode: 'Standard IO' } } })
  expect(wrapper.findAll('.sample')).toHaveLength(0)
  expect(wrapper.get('#problem-content').text()).not.toContain('input.txt')
  route.value = { name: 'problem-details', params: { problemID: '1002' }, query: {} }
  await flushPromises()
  expect(pending).toHaveLength(1)
  const next = fixture(2, [{ input: '8 9', output: '17' }])
  next.source = '<img src=x onerror=alert(1)> literal source'
  pending.shift()({ data: { data: next } })
  await flushPromises()
  expect(wrapper.findAll('.sample')).toHaveLength(1)
  expect(wrapper.get('.sample').text()).toContain('8 9')
  expect(wrapper.get('#problem-content').text()).not.toContain('2 3')
  expect(wrapper.get('#problem-content').text()).toContain('<img src=x onerror=alert(1)> literal source')
  expect(wrapper.find('#problem-content img').exists()).toBe(false)
  await wrapper.setData({ problem: fixture(3, [{ input: '3', output: '6' }, { input: '4', output: '8' }, { input: '5', output: '10' }]) })
  expect(wrapper.findAll('.sample')).toHaveLength(3)
  expect(wrapper.get('#problem-content').text()).not.toContain('literal source')
  expect(wrapper.findAll('#problem-content .katex').length).toBeGreaterThanOrEqual(6)
  wrapper.unmount()
})

let active
afterEach(() => {
  active?.unmount()
  active = null
  window.localStorage.clear()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

const reply = data => ({ data: { data } })
const result = (value, id = 'job-a') => reply({ id, result: value, statistic_info: {} })
const ready = async (hiddenResults = false) => {
  api.submitCode.mockReset().mockResolvedValue(reply({ submission_id: 'job-a' }))
  api.getSubmission.mockReset()
  const { wrapper, route } = mountProblem(hiddenResults)
  active = wrapper
  pending.shift()(reply(fixture(1, [])))
  await flushPromises()
  await wrapper.setData({ code: 'print(3)' })
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  return { vm: wrapper.vm, route, wrapper }
}

test('a missing receipt warns the student without repeating the submission or guessing a verdict', async () => {
  const { vm } = await ready()
  api.submitCode.mockRejectedValueOnce(new Error('timeout'))
  vm.submitCode()
  await flushPromises()
  await vi.advanceTimersByTimeAsync(60000)
  expect(vm.$error).toHaveBeenCalledWith('m.Submission_unconfirmed')
  expect(vm.submitting).toBe(false)
  expect(vm.submitted).toBe(false)
  expect(vm.statusVisible).toBe(false)
  expect(vm.code).toBe('print(3)')
  expect(api.getSubmission).not.toHaveBeenCalled()
  expect(api.submitCode).toHaveBeenCalledTimes(1)
})

test('manual retry after reopening an unconfirmed draft keeps its key until receipt', async () => {
  const { vm, wrapper } = await ready()
  api.submitCode.mockRejectedValueOnce(new Error('timeout'))
  vm.submitCode()
  await flushPromises()
  const key = api.submitCode.mock.calls[0][1]
  expect(key).toMatch(/^web-/)
  expect(wrapper.get('.pending-receipt').text()).toContain('m.Practice_retry_note')
  wrapper.unmount()
  const other = mountProblem(false, 24).wrapper
  pending.shift()(reply(fixture(1, [])))
  await flushPromises()
  expect(other.vm.code).toBe('')
  expect(other.vm.canRetryPractice).toBe(false)
  await other.setData({ code: 'different student' })
  other.vm.saveDraft({ problemID: '1001' })
  other.unmount()
  active = mountProblem().wrapper
  pending.shift()(reply(fixture(1, [])))
  await flushPromises()
  expect(active.vm.code).toBe('print(3)')
  expect(active.vm.canRetryPractice).toBe(true)
  expect(api.submitCode).toHaveBeenCalledTimes(1)
  active.vm.submitCode()
  await flushPromises()
  expect(api.submitCode.mock.calls[1][1]).toBe(key)
  expect(active.vm.canRetryPractice).toBe(false)
  api.getSubmission.mockResolvedValueOnce(result(-1))
  await vi.advanceTimersByTimeAsync(2000)
  active.vm.submitCode()
  expect(api.submitCode.mock.calls[2][1]).not.toBe(key)
})

test('changing the code or language after a lost POST starts a new attempt', async () => {
  const { vm, wrapper } = await ready()
  api.submitCode.mockRejectedValue(new Error('offline'))
  for (const edit of [{}, { code: 'print(4)' }, { language: 'Python3' }]) {
    await wrapper.setData(edit)
    expect(vm.canRetryPractice).toBe(false)
    vm.submitCode()
    await flushPromises()
    expect(vm.canRetryPractice).toBe(true)
  }
  expect(new Set(api.submitCode.mock.calls.map(call => call[1])).size).toBe(3)
  expect(api.getSubmission).not.toHaveBeenCalled()
})

test('a lost status response offers a read-only retry and terminal verdicts do not depend on statistics', async () => {
  const { vm, wrapper } = await ready()
  api.getSubmission.mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce(result(0))
  vm.submitCode()
  vm.submitCode()
  await flushPromises()
  expect(api.submitCode).toHaveBeenCalledTimes(1)
  expect(vm.result.result).toBe(6)
  await vi.advanceTimersByTimeAsync(2000)
  expect(vm.submissionId).toBe('job-a')
  expect(vm.submitted).toBe(true)
  expect(wrapper.get('.status').text()).toContain('m.Judge_refresh_paused')
  vm.checkSubmissionStatus(true)
  await flushPromises()
  expect(api.getSubmission).toHaveBeenLastCalledWith('job-a')
  expect(api.submitCode).toHaveBeenCalledTimes(1)
  expect(vm.result.result).toBe(0)
  expect(vm.submitted).toBe(false)
  expect(vm.code).toBe('print(3)')
  await vi.advanceTimersByTimeAsync(30000)
  expect(api.getSubmission).toHaveBeenCalledTimes(2)
})

test('a busy judge backs off and eventually pauses without resubmitting or polling hidden tabs', async () => {
  const { vm } = await ready()
  api.getSubmission.mockResolvedValue(result(7))
  const hidden = vi.spyOn(document, 'hidden', 'get').mockReturnValue(true)
  vm.submitCode()
  await flushPromises()
  await vi.advanceTimersByTimeAsync(8000)
  expect(api.getSubmission).not.toHaveBeenCalled()
  hidden.mockReturnValue(false)
  await vi.advanceTimersByTimeAsync(60000)
  expect(vm.result.result).toBe(7)
  expect(api.getSubmission.mock.calls.length).toBeLessThanOrEqual(12)
  await vi.advanceTimersByTimeAsync(300000)
  expect(vm.pollPaused).toBe(true)
  expect(api.getSubmission.mock.calls.length).toBeLessThanOrEqual(24)
  expect(api.submitCode).toHaveBeenCalledTimes(1)
})

test('switching questions cannot submit the previous problem and restores the correct draft on return', async () => {
  const { vm, route, wrapper } = await ready()
  const go = async id => {
    route.value = { name: 'problem-details', params: { problemID: id }, query: {} }
    await flushPromises()
  }
  await go('1002')
  vm.submitCode()
  expect(api.submitCode).not.toHaveBeenCalled()
  expect(vm.code).toBe('')
  pending.shift()(reply(fixture(2, [])))
  await flushPromises()
  await wrapper.setData({ code: 'print(4)' })
  await go('1001')
  pending.shift()(reply(fixture(1, [])))
  await flushPromises()
  expect(vm.code).toBe('print(3)')
  vm.submitCode()
  expect(api.submitCode).toHaveBeenCalledWith(expect.objectContaining({ code: 'print(3)', problem_id: 1 }), expect.stringMatching(/^web-/))
})

test('an old problem cannot update or restart polling after a route change', async () => {
  const { vm, route } = await ready()
  let finish
  api.getSubmission.mockReturnValue(new Promise(resolve => { finish = resolve }))
  vm.submitCode()
  await flushPromises()
  await vi.advanceTimersByTimeAsync(2000)
  expect(api.getSubmission).toHaveBeenCalledTimes(1)
  route.value = { name: 'problem-details', params: { problemID: '1002' }, query: {} }
  await flushPromises()
  pending.shift()(reply(fixture(2, [])))
  finish(result(7))
  await flushPromises()
  await vi.advanceTimersByTimeAsync(30000)
  expect(vm.problem.id).toBe(2)
  expect(vm.submissionId).toBe('')
  expect(vm.result).toEqual({ result: 9 })
  expect(vm.submitted).toBe(false)
  expect(vm.statusVisible).toBe(false)
  expect(api.getSubmission).toHaveBeenCalledTimes(1)
})

test('a late submit receipt after unmount and a hidden OI result never start a status request', async () => {
  const { vm, wrapper } = await ready()
  let finish
  api.submitCode.mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
  vm.submitCode()
  wrapper.unmount()
  active = null
  finish(reply({ submission_id: 'late' }))
  await flushPromises()
  await vi.advanceTimersByTimeAsync(6000)
  expect(api.getSubmission).not.toHaveBeenCalled()
  vi.useRealTimers()
  const hidden = await ready(true)
  hidden.vm.submitCode()
  await flushPromises()
  await vi.advanceTimersByTimeAsync(6000)
  expect(hidden.vm.submissionExists).toBe(true)
  expect(api.submitCode.mock.calls[0][1]).toBeUndefined()
  expect(api.getSubmission).not.toHaveBeenCalled()
})
