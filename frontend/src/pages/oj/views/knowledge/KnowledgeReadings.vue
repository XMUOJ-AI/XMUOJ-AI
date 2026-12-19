<template>
  <section class="readings" aria-labelledby="reading-title">
    <div class="reading-heading">
      <h2 id="reading-title">查找复习资料</h2>
      <span>站内检索 · 不调用生成模型</span>
    </div>
    <form @submit.prevent="search">
      <input v-model="query" type="search" :aria-label="'在' + point.name + '中查找资料'" :placeholder="'输入关于' + point.name + '的问题或关键词'" maxlength="500">
      <button type="submit" :disabled="busy || !query.trim()">{{ busy ? '查找中…' : '查找资料' }}</button>
    </form>
    <div aria-live="polite">
      <p v-if="error" role="alert">{{ error }}</p>
      <template v-else-if="response">
        <p v-if="!response.articles.length">本知识点下暂时没有匹配的公开资料。可以换个关键词，或查看下方的前置知识点。</p>
        <template v-else>
          <p class="reading-method">{{ method }}</p>
          <article v-for="hit in response.articles" :key="hit.chunk_id">
            <h3>{{ hit.title }}</h3>
            <p>{{ hit.excerpt }}</p>
          </article>
        </template>
      </template>
    </div>
  </section>
</template>
<script>
  import { contractRequest, errorText } from '@/api/agent'

  export default {
    props: { point: { type: Object, required: true } },
    data () { return { query: '', error: '', response: null, busy: false, epoch: 0 } },
    computed: {
      identity () { return JSON.stringify([this.$store.getters.user?.id, this.point.code]) },
      method () {
        return { semantic: '按问题含义和关键词查找', keyword: '按关键词查找', topic: '没有直接匹配，以下是同一知识点的相关资料' }[this.response.method]
      }
    },
    watch: {
      identity () { this.query = ''; this.clear() },
      query () { this.clear() }
    },
    beforeUnmount () { this.epoch++ },
    methods: {
      clear () { this.epoch++; this.response = null; this.error = ''; this.busy = false },
      async search () {
        if (!this.query.trim() || this.busy) return
        this.clear()
        const version = this.epoch; const identity = this.identity; const query = this.query
        const current = () => this.epoch === version && this.identity === identity && this.query === query
        this.busy = true
        try {
          const data = await contractRequest('post', 'learning/readings', { knowledge_code: this.point.code, query: query.trim() })
          if (!current()) return
          if (!['semantic', 'topic', 'keyword'].includes(data.method) || !Array.isArray(data.articles) ||
            data.articles.some(item => !item?.chunk_id || typeof item.title !== 'string' || typeof item.excerpt !== 'string')) throw new Error('资料暂时无法显示，请稍后再试。')
          this.response = data
        } catch (error) { if (current()) this.error = errorText(error) }
        finally { if (current()) this.busy = false }
      }
    }
  }
</script>
<style scoped>
.readings { margin-top: 20px; padding: 24px 26px; background: #fff; border: 1px solid #e4eaf2; border-radius: 10px; }
.reading-heading, form { display: flex; align-items: center; gap: 12px; }
.reading-heading { justify-content: space-between; flex-wrap: wrap; }
h2 { font-size: 18px; }
span, .reading-method { color: #53687d; font-size: 13px; }
form { margin-top: 15px; }
input, button { font: inherit; border-radius: 6px; min-height: 40px; }
input { flex: 1; min-width: 0; border: 1px solid #cbd7e6; padding: 0 12px; }
button { color: white; background: #2164b3; padding: 0 18px; border: 0; cursor: pointer; }
button:disabled { background: #e7eef7; color: #536781; cursor: default; }
article { padding: 15px 0 2px; margin-top: 12px; border-top: 1px solid #e4eaf2; }
h3 { font-size: 16px; }
p { margin-top: 10px; line-height: 1.8; white-space: pre-wrap; overflow-wrap: anywhere; }
[role="alert"] { color: #953b20; }
@media (max-width: 520px) { .readings { padding: 16px; } form { flex-direction: column; align-items: stretch; } }
</style>
