// Only qa.sh can prepare and verify this synthetic student. Keep the input and code in memory.
const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const { chromium } = require('playwright')

const port = Number(process.argv[2])
assert(Number.isInteger(port) && port > 0 && port <= 65535)
const origin = 'https://127.0.0.1:' + port
const { mode, user, original, changed, correct, mutant } = JSON.parse(readFileSync(0, 'utf8'))
assert(/^qa_web_[0-9a-f]{10}$/.test(user) && original.length === 32 && changed.length === 28)
let stage = 'launch'
let explicitCheck = false
const result = { user, logins: [], attempts: [], submission_posts: 0, automatic_runs: 0, rule_requests: 0, errors: [] }

async function post (page, endpoint, trigger) {
  const [response] = await Promise.all([
    page.waitForResponse(r => r.request().method() === 'POST' && new URL(r.url()).pathname === endpoint),
    trigger()
  ])
  const payload = await response.json()
  assert(response.ok() && !payload.error)
  return payload.data
}

async function login (browser, password) {
  stage = 'login'
  const context = await browser.newContext({
    ignoreHTTPSErrors: true, serviceWorkers: 'block', viewport: { width: 1360, height: 950 }, locale: 'zh-CN'
  })
  const page = await context.newPage()
  page.setDefaultTimeout(15000)
  await page.route('**/*', route => {
    const url = route.request().url()
    return url.startsWith(origin + '/') || url.startsWith('data:') ? route.continue() : route.abort()
  })
  page.on('pageerror', e => result.errors.push([stage, e.name]))
  page.on('request', r => {
    if (r.method() === 'POST' && new URL(r.url()).pathname === '/api/submission') result.submission_posts++
    if (r.method() === 'POST' && new URL(r.url()).pathname === '/api/agent/v1/runs') {
      if (explicitCheck) result.rule_requests++
      else result.automatic_runs++
    }
  })
  page.on('response', r => {
    if (!r.url().startsWith(origin + '/api/') || r.status() < 400) return
    if (new URL(r.url()).pathname === '/api/recommendation/path' && r.status() === 404) return
    result.errors.push([stage, r.status()])
  })
  await page.goto(origin + '/problem')
  await page.locator('#oj-navigation .btn-menu button').first().click()
  const dialog = page.locator('.ivu-modal:visible')
  await dialog.locator('input[type=text]').first().fill(user)
  await dialog.locator('input[type=password]').fill(password)
  await post(page, '/api/login', () => dialog.locator('.footer button.btn').click())
  await page.locator('.drop-menu-title').waitFor()
  result.logins.push(password.length)
  return page
}

async function changePassword (page) {
  stage = 'change password'
  await page.goto(origin + '/setting/account')
  const form = page.locator('.setting-main .left')
  const inputs = form.locator('input[type=password]')
  for (const [i, value] of [original, changed, changed].entries()) await inputs.nth(i).fill(value)
  await post(page, '/api/change_password', () => form.getByRole('button', { name: '更新密码' }).click())
  result.changed_password = true
  await page.context().close()
}

async function edit (page, source) {
  stage = 'choose language'
  const submit = page.locator('#submit-code')
  const language = submit.locator('.ivu-select').first()
  if (!(await language.locator('.ivu-select-selected-value').innerText()).includes('Python3')) {
    await language.locator('.ivu-select-selection').click()
    await page.locator('.ivu-select-item:visible').filter({ hasText: 'Python3' }).first().click()
  }
  stage = 'enter code'
  await submit.locator('.CodeMirror-lines').click()
  await page.keyboard.press('ControlOrMeta+a')
  await page.keyboard.press('Backspace')
  await page.keyboard.insertText(source)
}

async function submit (page, expected, interruptRead = false) {
  stage = 'submit'
  const editor = page.locator('#submit-code')
  const posts = result.submission_posts
  let lost
  if (interruptRead) {
    stage = 'lose submission receipt'
    await page.route(origin + '/api/submission', async route => {
      const response = await route.fetch({ maxRedirects: 0, maxRetries: 0 })
      lost = (await response.json()).data?.submission_id
      return route.abort('internetdisconnected')
    }, { times: 1 })
    await editor.locator('button.ivu-btn-warning').click()
    await editor.locator('.pending-receipt').waitFor()
    assert(lost)
    stage = 'recover submission receipt'
    await page.reload()
    await editor.locator('.pending-receipt').waitFor()
    assert.equal(result.submission_posts, posts + 1)
    assert((await editor.locator('button.ivu-btn-warning').innerText()).includes('重试提交'))
  }
  const data = await post(page, '/api/submission', () => editor.locator('button.ivu-btn-warning').click())
  assert(data.submission_id)
  if (interruptRead) {
    assert.equal(data.submission_id, lost)
    result.recovered_original_receipt = true
    stage = 'recover verdict'
    const receipt = url => url.origin === origin && url.pathname === '/api/submission' && url.searchParams.get('id') === String(data.submission_id)
    await page.route(receipt, route => {
      assert.equal(route.request().method(), 'GET')
      return route.abort('internetdisconnected')
    }, { times: 1 })
    const retry = editor.locator('button.refresh-verdict')
    await retry.waitFor()
    assert((await editor.locator('.judge-note').innerText()).includes('无需重新提交'))
    const resumed = page.waitForResponse(r => r.request().method() === 'GET' && receipt(new URL(r.url())))
    await retry.click()
    assert((await resumed).ok())
    assert.equal(result.submission_posts, posts + 2)
    result.retried_verdict_without_resubmitting = true
  }
  stage = 'judge'
  const verdict = editor.locator('.status .ivu-tag').filter({ hasText: expected })
  await verdict.waitFor({ timeout: 30000 })
  result.attempts.push(expected)
  assert.equal(result.automatic_runs, 0)
  return verdict
}

async function reminder (page) {
  stage = 'thought'
  await page.goto(origin + '/problem/XMUOJ-LIGHTS')
  const entry = page.locator('.live-guidance')
  const thought = entry.locator('textarea')
  await thought.fill('我想核对人数刚好达到要求的边界。如果连续两次正好相等呢？')
  const ask = entry.getByRole('button', { name: '提交思考，获取下一步引导' })
  assert(await ask.isDisabled())
  await edit(page, 'print(-1)\n')
  const close = entry.getByRole('button', { name: '关闭提醒' })
  for (let i = 0; i < 3; i++) {
    await submit(page, '答案错误')
    if (i < 2) assert.equal(await close.count(), 0)
  }
  stage = 'dismiss reminder'
  await close.click()
  await close.waitFor({ state: 'hidden' })
  result.dismissed_after_three = true
  stage = 'timer'
  assert(await ask.isDisabled())
  const end = Date.now() + 195000
  while (await ask.isDisabled() && Date.now() < end) await page.waitForTimeout(900)
  assert(await ask.isEnabled())
  await page.waitForTimeout(1100)
  assert.equal(await close.count(), 0)
  result.waited_until_available = true
  await thought.fill('')
  assert(await ask.isDisabled())
  result.empty_explanation_disabled = true
}

async function practice (page) {
  stage = 'reading search'
  await page.goto(origin + '/knowledge/demo_bfs')
  const form = page.locator('.readings')
  await form.locator('input').fill('每一条路花的时间都一样，有几步能到目的地？')
  await form.getByRole('button', { name: '查找资料' }).click()
  await form.locator('article').first().waitFor()
  assert((await form.locator('.reading-method').innerText()).includes('按问题含义'))
  result.articles = await form.locator('article h3').allTextContents()
  assert.equal(result.articles.length, 3)
  await page.goto(origin + '/problem/XMUOJ-BFS')
  await page.getByText('当前未启用生成引导', { exact: false }).first().waitFor()
  await page.locator('#submit-code .CodeMirror').waitFor()
  const statement = await page.locator('#problem-content').boundingBox()
  assert(statement && statement.y >= 0 && statement.y < page.viewportSize().height)
  assert.equal(await page.locator('#submit-code :focus').count(), 0)
  result.opened_at_statement = true
  await edit(page, mutant)
  const tag = await submit(page, '答案错误', true)
  stage = 'open self-check'
  await tag.click()
  const box = page.locator('details.live-analysis')
  await box.locator('summary').click()
  const rules = box.getByRole('button', { name: '查看本次提交自查建议' })
  await rules.waitFor()
  assert.equal(result.automatic_runs, 0)
  stage = 'explicit self-check'
  explicitCheck = true
  await post(page, '/api/agent/v1/runs', () => rules.click())
  explicitCheck = false
  await box.getByText('本地规则检查', { exact: false }).first().waitFor({ timeout: 20000 })
  await box.getByText('先只画一个站', { exact: false }).first().waitFor()
  assert.equal(result.rule_requests, 1)
  result.matched_self_check = true
  await page.goto(origin + '/problem/XMUOJ-BFS')
  await edit(page, correct)
  await submit(page, '答案正确')
  stage = 'review'
  await page.goto(origin + '/user-home?tab=learning-feedback')
  await page.locator('section.review article').first().waitFor()
  await page.getByText(/1 次通过/).first().waitFor()
  await page.locator('section.review blockquote').first().waitFor()
  result.review = true
  stage = 'plan'
  await page.goto(origin + '/user-home?tab=learning-path&target=demo_bfs')
  await page.getByRole('button', { name: '生成目标路径' }).click()
  const exercise = page.locator('.live-path article a[href*="/problem/"]')
  await exercise.first().waitFor()
  const hrefs = await exercise.evaluateAll(links => links.map(link => link.getAttribute('href')))
  assert(!hrefs.some(h => h.includes('/problem/XMUOJ-BFS')))
  assert.equal(new Set(hrefs).size, hrefs.length)
  result.next_problem_count = hrefs.length
  await exercise.first().click()
  await page.locator('#submit-code .CodeMirror').waitFor()
  result.open_next = true
}

async function main () {
  const browser = await chromium.launch({ channel: process.env.QA_BROWSER_CHANNEL || 'chrome', headless: true })
  try {
    const page = await login(browser, original)
    if (mode === 'reminder') {
      await reminder(page)
    } else {
      assert.equal(mode, 'browser')
      await changePassword(page)
      await practice(await login(browser, changed))
    }
    assert.equal(result.automatic_runs, 0)
    assert.equal(result.submission_posts, result.attempts.length + Number(mode === 'browser'))
    assert.deepEqual(result.errors, [])
  } finally {
    await browser.close()
  }
  console.log(JSON.stringify(result))
}

main().catch(e => {
  console.error('Browser acceptance failed', stage, e.name, result.errors)
  process.exitCode = 1
})
