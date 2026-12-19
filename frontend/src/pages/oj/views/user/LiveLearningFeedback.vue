<template>
  <section class="review" aria-label="学习反馈" aria-live="polite">
    <header>
      <h2>近 7 天练习回顾</h2>
      <Button size="small" :disabled="loading || !userId" @click="load">刷新记录</Button>
    </header>
    <PracticeMastery v-if="userId && !loading" :key="userId" />
    <p v-if="!userId">登录后可以查看自己的练习记录。</p>
    <p v-else-if="loading" role="status">正在读取判题记录…</p>
    <p v-else-if="error" role="alert">{{ error }}</p>
    <template v-else-if="report">
      <div v-if="!report.attempts" class="empty">
        <h3>近 7 天还没有可复盘的练习</h3>
        <p>这里统计已关联知识点、完成判题和评分的公开练习。比赛、编译错误和系统故障不计入。</p>
        <router-link :to="{ name: 'problem-list' }">去题库练习 →</router-link>
      </div>
      <template v-else>
        <div class="summary">
          <span><strong>{{ report.attempts }}</strong> 次有效提交</span>
          <span><strong>{{ report.accepted }}</strong> 次通过</span>
          <router-link :to="{ name: 'user-home', query: { tab: 'learning-path' } }">查看学习路径 →</router-link>
        </div>
        <p class="note">{{ report.truncated ? '仅统计最近 50 次。' : '' }}同一次提交可能关联多个知识点，总次数只计一次。以下按未通过次数优先列出最多三个知识点。</p>
        <article v-for="topic in report.topics" :key="topic.code">
          <header>
            <h3><router-link :to="{ name: 'knowledge-detail', params: { code: topic.code } }">{{ topic.name }} ↗</router-link></h3>
            <span class="note">{{ topic.problems }} 道题 · {{ topic.attempts }} 次提交 · {{ topic.accepted }} 次通过</span>
          </header>
          <p v-if="topic.mastery" class="mastery">
            <strong>{{ topic.mastery.label }}</strong>
            近 30 天主知识点练习通过 {{ topic.mastery.accepted }} / {{ topic.mastery.problems }} 题
          </p>
          <p>{{ topic.advice }}</p>
          <template v-if="topic.source">
            <blockquote><strong>{{ topic.source.title }}</strong><p>{{ topic.source.excerpt }}</p></blockquote>
            <AgentRun v-if="report.model_available && topic.source.excerpt.trim().length >= 8"
              :request="{ service_type: 'learning_review', knowledge_code: topic.code, review_version: report.version }"
              label="按练习记录生成复习建议" />
            <p v-else class="note">当前无法生成 AI 建议，可以先按上面的资料复习。</p>
          </template>
          <p v-else class="note">暂时没有可引用的课程资料，可从知识点详情查看前置知识和关联题目。</p>
          <router-link class="target" :to="{ name: 'user-home', query: { tab: 'learning-path', target: topic.code } }">以此为目标规划练习 →</router-link>
        </article>
        <p v-if="report.topics.some(t => t.mastery)" class="note">掌握度取最近 5 道不同题的最新有效结果。少于 3 道时显示“待观察”。仅供练习参考，不计入正式成绩。</p>
      </template>
    </template>
  </section>
</template>
<script>
  import PracticeMastery from './PracticeMastery.vue'
  import { validMastery } from './practiceMastery'
  import AgentRun from '@oj/components/AgentRun.vue'
  import { contractRequest, errorText } from '@/api/agent'

  function validCounts (item) {
    return item && Number.isInteger(item.attempts) && item.attempts >= 0 && item.attempts <= 50 &&
      Number.isInteger(item.accepted) && item.accepted >= 0 && item.accepted <= item.attempts
  }

  export default {
    components: { AgentRun, PracticeMastery },
    data () { return { report: null, loading: false, error: '', sequence: 0 } },
    computed: { userId () { return this.$store.getters.user.id } },
    watch: { userId: { immediate: true, handler () { this.load() } } },
    beforeUnmount () { this.sequence++ },
    methods: {
      async load () {
        const sequence = ++this.sequence
        const userId = this.userId
        const current = () => sequence === this.sequence && userId === this.userId
        this.report = null; this.error = ''; this.loading = Boolean(userId)
        if (!userId) return
        try {
          const data = await contractRequest('get', 'learning/review')
          if (!current()) return
          if (!validCounts(data) || String(data.user_id) !== String(userId) || !/^[a-f0-9]{64}$/.test(data.version) ||
            !Array.isArray(data.topics) || data.topics.length > 3 || Boolean(data.attempts) !== Boolean(data.topics.length) ||
            !data.topics.every(t => validCounts(t) && (t.mastery === undefined || validMastery(t.mastery)) && t.attempts <= data.attempts && t.code && t.name && t.advice &&
              Number.isInteger(t.problems) && t.problems > 0 && t.problems <= t.attempts &&
              (t.source === null || (t.source && t.source.title && typeof t.source.excerpt === 'string')))) {
            throw new Error('记录与当前账号不符或内容不完整，请刷新记录。')
          }
          this.report = data
        } catch (error) {
          if (current()) this.error = errorText(error)
        } finally { if (current()) this.loading = false }
      }
    }
  }
</script>
<style scoped>
.review { padding: 20px 4px; color: #243650; line-height: 1.75; overflow-wrap: anywhere; }
header, .summary { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px 18px; }
h2 { font-size: 19px; } h3 { font-size: 16px; } p { margin: 8px 0; }
.summary, .empty { margin: 16px 0 10px; padding: 18px; background: #f0f6ff; border-radius: 10px; }
.summary strong { font-size: 24px; margin-right: 4px; }
.summary a { margin-left: auto; } .note { color: #52657c; font-size: 13px; }
article { margin-top: 18px; padding: 18px; border: 1px solid #dbe3ee; border-radius: 10px; }
.mastery { font-size: 13px; color: #425975; }
.mastery strong { background: #edf4ff; color: #1d518e; border-radius: 5px; margin-right: 6px; padding: 3px 7px; }
blockquote { margin: 12px 0; padding: 12px 16px; background: #f3f8f8; border-left: 3px solid #218478; }
blockquote p { margin-bottom: 0; white-space: pre-wrap; }
.target { display: inline-block; margin-top: 10px; }
[role="alert"] { color: #9c461b; }
@media (max-width: 900px) {
  .review { padding: 16px 12px; }
  .summary, .empty, article { padding: 12px; }
  .mastery strong { display: inline-block; }
  blockquote { padding: 10px 12px; }
}
</style>
