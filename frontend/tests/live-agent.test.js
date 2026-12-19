import { beforeEach, expect, test, vi } from 'vitest'
import { nextTick } from 'vue'
import { mount, flushPromises } from '@vue/test-utils'
import { mountLogic, reactiveState } from './componentHarness'
const transport = vi.hoisted(() => vi.fn())
vi.mock('axios', () => ({ default: { create: () => transport } }))
vi.mock('@oj/api', () => ({ default: {} }))
import { requestKey, runAgent, startConversation } from '../src/api/agent'
import { getCurrentPath, refreshPath, validatePath } from '../src/pages/oj/views/user/learningPathApi'
import AgentRun from '../src/pages/oj/components/AgentRun.vue'
import LivePath from '../src/pages/oj/views/user/LiveLearningPath.vue'
import LiveGuidance from '../src/pages/oj/views/problem/LiveProblemGuidance.vue'
import LiveAnalysis from '../src/pages/oj/views/submission/LiveSubmissionAnalysis.vue'
import PrototypePath from '../src/pages/oj/views/user/LearningPath.vue'
import PrototypeGuidance from '../src/pages/oj/views/problem/ProblemGuidance.vue'
import PrototypeAnalysis from '../src/pages/oj/views/submission/SubmissionAnalysis.vue'
import Feedback from '../src/pages/oj/views/user/LearningFeedback.vue'
const result = { summary: '代码说明', sections: [{ title: '求和', explanation: '累加输入', code_refs: ['L1'] }], complexity: { time: 'O(n)', space: 'O(1)', assumptions: [] }, improvement_directions: [], contains_full_solution: false }
const request = { service_type: 'code_explanation', submission_id: 'submission-1' }
const reply = data => ({ status: 200, data: { error: null, data } })
const run = (status, extra = {}) => ({ run_id: 'run-1', service_type: 'code_explanation', status, result: status === 'succeeded' ? result : null, ...extra })
const path = { path_id: 'path-1', status: 'active', target: null, steps: [{ order: 1, knowledge_code: 'basic', knowledge_name: '基础', problem_id: '1002', title: '练习', reason_text: '巩固基础', status: 'pending' }] }
const deferred = () => { let resolve; const promise = new Promise(r => { resolve = r }); return { resolve, promise } }
function context () { return { store: reactiveState({ data: { getters: { user: { id: 1 } } } }), route: reactiveState({ data: { params: { id: 'submission-1' }, query: {} } }), router: { replace: vi.fn(() => Promise.resolve()) } } }
function logic (component, propsData, ctx = context()) { return mountLogic({ ...component, propsData, beforeCreate () { this.$store = ctx.store; this.$route = ctx.route; this.$router = ctx.router } }) }
beforeEach(() => { transport.mockReset(); globalThis.__AI_FEATURES_MOCK__ = false; globalThis.__LEARNING_PATH_MOCK__ = false })
test('real endpoints accept display IDs and exact run body', async () => {
  transport.mockResolvedValueOnce(reply({ conversation_id: 'c1' })); await startConversation('1002')
  expect(transport.mock.calls[0][0]).toMatchObject({ method: 'post', url: 'agent/v1/conversations', data: { problem_id: '1002', service_type: 'socratic_hint' } })
  transport.mockResolvedValueOnce(reply(run('queued'))).mockResolvedValueOnce(reply(run('succeeded')))
  await expect(runAgent(request, { key: 'key-1' }, { wait: () => Promise.resolve() })).resolves.toMatchObject({ result })
  expect(transport.mock.calls[1][0]).toEqual({ method: 'post', url: 'agent/v1/runs', data: { ...request, options: { language: 'zh-CN', detail_level: 'normal' } }, headers: { 'Idempotency-Key': 'key-1' } })
  expect(transport.mock.calls[2][0]).toMatchObject({ method: 'get', url: 'agent/v1/runs/run-1' })
})
test('uncertain POST keeps key and paused polling resumes the same run', async () => {
  const attempt = {}; transport.mockRejectedValueOnce(new Error('network')).mockResolvedValueOnce(reply(run('queued')))
  await expect(runAgent(request, attempt)).rejects.toThrow('network'); const key = attempt.key
  await expect(runAgent(request, attempt, { maxPolls: 0 })).rejects.toMatchObject({ code: 'AGENT_POLL_PAUSED' })
  expect(transport.mock.calls[1][0].headers['Idempotency-Key']).toBe(key)
  transport.mockResolvedValueOnce(reply(run('succeeded'))); await runAgent(request, attempt)
  expect(transport.mock.calls[2][0].method).toBe('get')
})
test('polls are bounded and mismatched run/result identities rejected', async () => {
  transport.mockResolvedValue(reply(run('queued')))
  await expect(runAgent(request, {}, { maxPolls: 2, wait: () => Promise.resolve() })).rejects.toMatchObject({ code: 'AGENT_POLL_PAUSED' })
  expect(transport).toHaveBeenCalledTimes(3)
  transport.mockResolvedValueOnce(reply(run('succeeded', { service_type: 'socratic_hint' })))
  await expect(runAgent(request, {})).rejects.toMatchObject({ code: 'AGENT_INVALID_RESPONSE' })
  transport.mockResolvedValueOnce(reply(run('succeeded', { service_type: 'learning_path_explanation', result: { path_id: 'other', contains_full_solution: false } })))
  await expect(runAgent({ service_type: 'learning_path_explanation', path_id: 'p1' }, {})).rejects.toMatchObject({ code: 'AGENT_INVALID_RESPONSE' })
})
test('context cancellation stops the next poll', async () => {
  let active = true; transport.mockResolvedValueOnce(reply(run('queued')))
  await expect(runAgent(request, {}, { current: () => active, wait: async () => { active = false } })).rejects.toMatchObject({ code: 'AGENT_CANCELLED' })
  expect(transport).toHaveBeenCalledTimes(1)
})
test('backend configuration and terminal failure messages are preserved', async () => {
  transport.mockRejectedValueOnce({ response: { status: 503, data: { error: 'AGENT_DEPENDENCY_NOT_READY', data: { message: '模型服务尚未配置' } } } })
  await expect(runAgent(request, {})).rejects.toMatchObject({ code: 'AGENT_DEPENDENCY_NOT_READY', message: '模型服务尚未配置', status: 503 })
  transport.mockResolvedValueOnce(reply(run('failed', { error_detail: { code: 'AGENT_OUTPUT_SCHEMA_INVALID', message: '模型输出无法使用' } })))
  await expect(runAgent(request, {})).rejects.toMatchObject({ terminal: true, message: '模型输出无法使用' })
})
test('path GET omits unsupported query and explicit refresh uses idempotency', async () => {
  transport.mockResolvedValue(reply(path)); expect(await getCurrentPath()).toEqual(path); await refreshPath('refresh-1')
  expect(transport.mock.calls[0][0]).toEqual({ method: 'get', url: 'recommendation/path', data: undefined, headers: undefined })
  expect(transport.mock.calls[1][0]).toEqual({ method: 'post', url: 'recommendation/refresh', data: {}, headers: { 'Idempotency-Key': 'refresh-1' } })
  expect(() => validatePath({ ...path, steps: [...path.steps, ...path.steps] })).toThrow()
})
test('generation is explicit and late results cannot cross accounts', async () => {
  const pending = deferred(); transport.mockReturnValueOnce(pending.promise)
  const ctx = context(); const vm = logic(AgentRun, { request }, ctx); expect(transport).not.toHaveBeenCalled()
  vm.generate(); ctx.store.getters.user.id = 2; pending.resolve(reply(run('succeeded')))
  await flushPromises(); await nextTick(); expect(vm.result).toBeNull(); expect(vm.busy).toBe(false)
})
test('invalidated runs can be abandoned before explicitly creating a fresh run', async () => {
  const vm = logic(AgentRun, { request }); vm.attempt = { key: 'old-key', runId: 'run-1' }
  transport.mockRejectedValueOnce({ response: { status: 503, data: { error: 'AGENT_DEPENDENCY_NOT_READY', data: { message: '资料已变化，请创建新运行' } } } })
  await vm.generate(); expect(vm.attempt.runId).toBe('run-1'); expect(vm.error).toContain('请创建新运行')
  vm.reset(); expect(vm.attempt).toEqual({}); transport.mockResolvedValueOnce(reply(run('succeeded', { run_id: 'run-2' })))
  await vm.generate(); expect(transport.mock.calls[1][0].method).toBe('post'); expect(transport.mock.calls[1][0].headers['Idempotency-Key']).not.toBe('old-key')
})
test('path shows the probability only for exercises and offers a knowledge link when no exercise fits', async () => {
  const ctx = context()
  const practice = { ...path.steps[0], estimated_pass_rate: 0.651, mastery_level: 'unknown' }
  const replacement = { ...practice, order: 2, knowledge_code: 'queue', knowledge_name: '队列', problem_id: null, title: null, estimated_pass_rate: null }
  transport.mockResolvedValueOnce(reply({ ...path, steps: [practice, replacement] }))
  const wrapper = mount(LivePath, { global: { mocks: { $store: ctx.store, $route: ctx.route }, stubs: {
    RouterLink: { name: 'RouterLink', props: ['to'], template: '<a><slot /></a>' }, Button: true, AgentRun: true, Alert: true
  } } })
  await flushPromises()
  const steps = wrapper.findAll('article')
  expect(steps[0].text()).toContain('预计通过率约 65%')
  expect(steps[0].text()).toContain('待观察')
  expect(steps[1].text()).not.toContain('预计通过率')
  expect(steps[1].text()).toContain('复习队列')
  expect(wrapper.findAllComponents({ name: 'RouterLink' })[1].props('to')).toEqual({ name: 'knowledge-detail', params: { code: 'queue' } })
  expect(transport).toHaveBeenCalledTimes(1)
  expect(() => validatePath({ ...path, steps: [{ ...practice, estimated_pass_rate: 50 }] })).toThrow()
  wrapper.unmount()
})
test('path explains stale links and links to actual display problem IDs', async () => {
  transport.mockResolvedValue(reply(path)); const ctx = context(); ctx.route.query = { path: 'old-path', revision: '3' }
  const vm = logic(LivePath, {}, ctx); await flushPromises(); expect(vm.outdated).toBe(true)
  expect(vm.problemLink(path.steps[0])).toEqual({ name: 'problem-details', params: { problemID: '1002' }, query: { from: 'learning-path', path: 'path-1', step: '1' } })
  vm.viewLatest(); expect(ctx.router.replace).toHaveBeenCalledWith({ query: {} })
})
test('missing paths prompt creation without a hidden POST', async () => {
  transport.mockRejectedValueOnce({ response: { status: 404, data: { error: 'LEARNING_PATH_NOT_FOUND', data: { message: '尚无活动路径' } } } })
  const vm = logic(LivePath, {}); await flushPromises(); expect(vm.empty).toBe(true); expect(transport).toHaveBeenCalledTimes(1)
})
test('guidance excludes contests and discards late conversations after logout', async () => {
  expect(logic(LiveGuidance, { problemId: '1002', contestId: '2' }).canRequest).toBe(false); expect(transport).not.toHaveBeenCalled()
  const pending = deferred(); transport.mockReturnValueOnce(pending.promise); const ctx = context(); const vm = logic(LiveGuidance, { problemId: '1002' }, ctx)
  ctx.store.getters.user.id = null; pending.resolve(reply({ problem_id: '1002', service_type: 'socratic_hint', conversation_id: 'c1', hint_level: 0, max_hint_level: 3, status: 'active', hint_available_time: new Date(0).toISOString() }))
  await flushPromises(); expect(vm.conversation).toBeNull()
})
test('analysis excludes other users and ongoing judging', () => {
  expect(logic(LiveAnalysis, { submission: { id: 's1', user_id: 2, result: 0 } }).state).toBe('forbidden')
  expect(logic(LiveAnalysis, { submission: { id: 's1', user_id: 1, result: 6 } }).state).toBe('pending'); expect(transport).not.toHaveBeenCalled()
})
const review = { user_id: 1, attempts: 2, accepted: 1, version: 'a'.repeat(64), model_available: true,
  topics: [{ code: 'bfs', name: '广度优先搜索', attempts: 2, accepted: 1, problems: 1, mastery: { level: 'unknown', label: '待观察', problems: 1, accepted: 0 }, advice: '再试一道题', source: { title: '队列', excerpt: '先观察队列中每个节点的距离。' } }] }
function mountReview (ctx) {
  return mount(Feedback, { global: { mocks: { $store: ctx.store, $route: ctx.route }, stubs: {
    RouterLink: { template: '<a><slot /></a>' }, Button: { template: '<button><slot /></button>' }
  } } })
}
test('the 30-day profile opens on demand even without recent attempts and clears across accounts', async () => {
  const ctx = context()
  const empty = { ...review, attempts: 0, accepted: 0, topics: [] }
  const profile = { student_id: 1, knowledge_states: [
    { name: '队列', knowledge_code: 'queue', mastery_level: 'mastered', mastery: { level: 'mastered', label: '初步掌握', problems: 4, accepted: 4 } },
    { name: '图搜索', knowledge_code: 'search', mastery_level: 'weak', mastery: { level: 'weak', label: '优先复习', problems: 3, accepted: 1 } }
  ] }
  transport.mockResolvedValueOnce(reply(empty)).mockResolvedValueOnce(reply(profile))
  const wrapper = mountReview(ctx)
  await flushPromises()
  expect(transport).toHaveBeenCalledTimes(1)
  await wrapper.find('.expand').trigger('click'); await flushPromises()
  expect(transport.mock.calls[1][0]).toMatchObject({ method: 'get', url: 'learning/profile' })
  expect(wrapper.find('.mastery-panel li').text()).toContain('图搜索优先复习通过 1 / 3 题')
  expect(wrapper.text()).toContain('初步掌握')
  transport.mockResolvedValueOnce(reply({ ...empty, user_id: 2 })).mockResolvedValueOnce(reply(profile))
  ctx.store.getters.user.id = 2; await flushPromises()
  expect(wrapper.text()).not.toContain('图搜索')
  await wrapper.find('.expand').trigger('click'); await flushPromises()
  expect(wrapper.text()).toContain('账号不符')
  expect(wrapper.text()).not.toContain('图搜索')
  expect(transport.mock.calls.every(([req]) => req.method === 'get')).toBe(true)
  wrapper.unmount()
})
test('live review uses only personal records until an explicit generation request', async () => {
  logic(PrototypePath, {}); logic(PrototypeGuidance, { problemId: '1002' }); logic(PrototypeAnalysis, { submission: { id: 's1', user_id: 1, result: 0 } })
  transport.mockResolvedValueOnce(reply(review))
  const wrapper = mountReview(context())
  await flushPromises()
  expect(wrapper.text()).toContain('广度优先搜索')
  expect(wrapper.text()).toContain(review.topics[0].source.excerpt)
  expect(wrapper.text()).toContain('待观察')
  expect(wrapper.text()).toContain('通过 0 / 1 题')
  expect(wrapper.text()).toContain('不计入正式成绩')
  expect(transport).toHaveBeenCalledTimes(1)
  expect(transport.mock.calls[0][0]).toMatchObject({ method: 'get', url: 'learning/review' })
  const output = { overview: '学习回顾', quote: '队列中每个节点的距离', next_action: '画出每一层', contains_full_solution: false }
  transport.mockResolvedValueOnce(reply(run('succeeded', { service_type: 'learning_review', result: output })))
  await wrapper.find('.agent-run button').trigger('click'); await flushPromises()
  expect(transport.mock.calls[1][0].data).toEqual({ service_type: 'learning_review', knowledge_code: 'bfs', review_version: review.version, options: { language: 'zh-CN', detail_level: 'normal' } })
  expect(wrapper.text()).toContain(output.next_action)
  transport.mockResolvedValueOnce(reply({ run_id: 'run-1', rating: 'helpful' }))
  await wrapper.find('.rating button').trigger('click'); await flushPromises()
  expect(transport.mock.calls[2][0]).toMatchObject({ method: 'post', url: 'agent/v1/runs/run-1/feedback', data: { rating: 'helpful' } })
  expect(wrapper.text()).toContain('评价已保存')
  wrapper.unmount()
})
test('account changes reject late or mismatched reviews and clear results on logout', async () => {
  const pending = deferred(); const ctx = context()
  transport.mockReturnValueOnce(pending.promise).mockResolvedValueOnce(reply(review))
  const wrapper = mountReview(ctx)
  ctx.store.getters.user.id = 2; await flushPromises()
  pending.resolve(reply(review)); await flushPromises()
  expect(wrapper.text()).not.toContain('广度优先搜索')
  expect(wrapper.text()).toContain('账号不符')
  ctx.store.getters.user.id = null; await flushPromises()
  expect(wrapper.text()).toContain('登录后')
  expect(transport).toHaveBeenCalledTimes(2)
  wrapper.unmount()
})
test('no reading or provider still shows advice without a model action', async () => {
  for (const data of [{ ...review, model_available: false }, { ...review, topics: [{ ...review.topics[0], source: null }] }]) {
    transport.mockResolvedValueOnce(reply(data))
    const wrapper = mountReview(context()); await flushPromises()
    expect(wrapper.text()).toContain('再试一道题')
    expect(wrapper.find('.agent-run').exists()).toBe(false)
    wrapper.unmount()
  }
})
test('targeted practice waits for confirmation before changing the active path', async () => {
  transport.mockResolvedValue(reply(path))
  const ctx = context(); ctx.route.query = { target: 'bfs', tab: 'learning-path' }
  const vm = logic(LivePath, {}, ctx); await flushPromises()
  expect(transport).toHaveBeenCalledTimes(1)
  expect(transport.mock.calls[0][0].method).toBe('get')
  await vm.generate()
  expect(transport.mock.calls[1][0].data).toEqual({ target_knowledge_code: 'bfs' })
  expect(ctx.router.replace).toHaveBeenCalledWith({ query: { tab: 'learning-path', path: 'path-1' } })
})

test('live analysis supports backend MLE and PartialAC verdicts', () => {
  for (const result of [3, 8]) expect(logic(LiveAnalysis, { submission: { id: 's1', user_id: 1, result } }).state).toBe('idle')
})
test('initial login preserves deep links and known account switches clear them', async () => {
  transport.mockResolvedValue(reply(path)); const ctx = context(); ctx.store.getters.user.id = null
  ctx.route.query = { path: 'path-1', step: '1' }; const vm = logic(LivePath, {}, ctx)
  expect(transport).not.toHaveBeenCalled(); ctx.store.getters.user.id = 1; await flushPromises()
  expect(ctx.router.replace).not.toHaveBeenCalled(); expect(vm.path.path_id).toBe('path-1'); expect(vm.statusLabel('in_progress')).toBe('进行中')
  ctx.store.getters.user.id = 2; await flushPromises(); expect(ctx.router.replace).toHaveBeenCalledWith({ query: {} })
})

test('idempotency keys work on HTTP origins without randomUUID', () => {
  const randomUUID = vi.spyOn(crypto, 'randomUUID', 'get').mockReturnValue(undefined)
  expect(requestKey()).toMatch(/^web-[a-f0-9]{32}$/)
  randomUUID.mockRestore()
})
test('guidance enforces waiting and level limits while retaining real hint text', async () => {
  const conversation = { problem_id: '1002', service_type: 'socratic_hint', conversation_id: 'conversation-1', hint_level: 0, max_hint_level: 3, status: 'active', hint_available_time: new Date(Date.now() + 60000).toISOString() }
  transport.mockResolvedValue(reply(conversation))
  const vm = logic(LiveGuidance, { problemId: '1002' }); await flushPromises(); vm.thought = '我的理解是先遍历每个输入'
  expect(vm.canRequest).toBe(false); vm.now = Date.now() + 61000; expect(vm.canRequest).toBe(true)
  expect(vm.request).toEqual({ service_type: 'socratic_hint', problem_id: '1002', conversation_id: 'conversation-1', student_explanation: vm.thought })
  const hint = { hint_level: 1, focus: '循环边界', question: '最后一个元素是否被处理？', contains_full_solution: false }
  transport.mockResolvedValue(reply({ ...conversation, hint_level: 3 }))
  vm.acceptHint(hint); await flushPromises(); expect(vm.history[0].result).toEqual(hint); expect(vm.thought).toBe(''); expect(vm.exhausted).toBe(true)
})
test('countdown, repeated failures and dismissing the reminder never request generation', async () => {
  vi.useFakeTimers({ toFake: ['Date', 'setInterval', 'clearInterval'] })
  const ctx = context()
  ctx.store.getters.website = { generation: 'anonymous' }
  transport.mockResolvedValueOnce(reply({ problem_id: '1002', service_type: 'socratic_hint', conversation_id: 'conversation-1',
    hint_level: 0, max_hint_level: 3, status: 'active', hint_available_time: new Date(Date.now() + 180000).toISOString() }))
  const wrapper = mount(LiveGuidance, { props: { problemId: '1002' }, global: {
    mocks: { $store: ctx.store }, stubs: { Alert: true, Button: { template: '<button><slot /></button>' } }
  } })
  try {
    await flushPromises()
    await wrapper.find('textarea').setValue('我准备先找一个最小样例')
    for (const id of ['a', 'a', 'b']) await wrapper.setProps({ submission: { id, user_id: 1, result: -1 } })
    expect(wrapper.find('aside').exists()).toBe(false)
    await wrapper.setProps({ submission: { id: 'c', user_id: 1, result: 1 } })
    expect(wrapper.find('aside').exists()).toBe(true)
    await wrapper.find('aside button').trigger('click')
    expect(wrapper.find('aside').exists()).toBe(false)
    vi.advanceTimersByTime(181000); await nextTick()
    expect(wrapper.vm.canRequest).toBe(true)
    expect(transport.mock.calls.map(([req]) => req.url)).toEqual(['agent/v1/conversations'])
    const question = { hint_level: 1, focus: '理解题意', question: '你需要求出什么？', contains_full_solution: false }
    transport.mockResolvedValueOnce(reply(run('succeeded', { service_type: 'socratic_hint', result: question })))
    const button = wrapper.find('.agent-run button')
    await Promise.all([button.trigger('click'), button.trigger('click')])
    await flushPromises()
    expect(transport.mock.calls.filter(([req]) => req.url === 'agent/v1/runs')).toHaveLength(1)
  } finally { wrapper.unmount(); vi.useRealTimers() }
})

test('disabled generation keeps local checks available and suppresses model requests', async () => {
  const ctx = context(); ctx.store.getters.website = { generation: 'disabled' }
  const guidance = logic(LiveGuidance, { problemId: '1002' }, ctx)
  const explanation = logic(AgentRun, { request: { service_type: 'learning_path_explanation', path_id: 'path-1' } }, ctx)
  await explanation.generate()
  expect(guidance.enabled).toBe(false)
  expect(transport).not.toHaveBeenCalled()
  const checks = logic(AgentRun, { request }, ctx)
  transport.mockResolvedValueOnce(reply(run('succeeded')))
  await checks.generate()
  expect(checks.result).toEqual(result)
  expect(transport).toHaveBeenCalledTimes(1)
})
