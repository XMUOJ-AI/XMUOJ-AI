<template>
  <div class="mastery-panel">
    <button class="expand" type="button" :aria-expanded="expanded" @click="toggle">
      <span>近 30 天掌握度</span>
      <span>{{ expanded ? '收起 ↑' : '查看各知识点 ↓' }}</span>
    </button>
    <section v-if="expanded" aria-label="近 30 天掌握度">
      <p v-if="loading" role="status">正在读取练习记录…</p>
      <p v-else-if="error" role="alert">{{ error }} <button type="button" @click="load">重试</button></p>
      <p v-else-if="!rows.length">最近 30 天还没有可统计的主知识点练习。完成一道已关联知识点的公开题后再来看看。</p>
      <template v-else>
        <p>每个知识点只看最近 5 道以它为主知识点的不同题目，每题取最新有效结果。少于 3 道时待观察。</p>
        <ul>
          <li v-for="row in rows" :key="row.knowledge_code">
            <router-link :to="{ name: 'knowledge-detail', params: { code: row.knowledge_code } }">{{ row.name }}</router-link>
            <span :class="row.mastery.level">{{ row.mastery.label }}</span>
            <span class="record">通过 {{ row.mastery.accepted }} / {{ row.mastery.problems }} 题</span>
            <router-link :to="{ name: 'user-home', query: { tab: 'learning-path', target: row.knowledge_code } }">规划练习 →</router-link>
          </li>
        </ul>
        <p>通过比例低于 50% 时建议优先复习。通过至少 3 题且比例达到 80% 时显示初步掌握。其余为练习中。使用提示不会扣分。</p>
        <p v-if="limited">本次最多读取 100 个知识点。</p>
      </template>
    </section>
  </div>
</template>
<script>
  import { contractRequest, errorText } from '@/api/agent'
  import { practiceRows } from './practiceMastery'

  export default {
    data () { return { expanded: false, loading: false, limited: false, rows: [], error: '', sequence: 0 } },
    computed: { userId () { return this.$store.getters.user.id } },
    beforeUnmount () { this.sequence++ },
    methods: {
      toggle () {
        this.expanded = !this.expanded
        if (this.expanded) this.load()
        else this.sequence++
      },
      async load () {
        const userId = this.userId
        const sequence = ++this.sequence
        const current = () => sequence === this.sequence && userId === this.userId
        this.loading = true; this.error = ''; this.rows = []
        try {
          const data = await contractRequest('get', 'learning/profile')
          if (!current()) return
          this.rows = practiceRows(data, userId)
          this.limited = data.knowledge_states.length === 100
        } catch (error) {
          if (current()) this.error = errorText(error)
        } finally { if (current()) this.loading = false }
      }
    }
  }
</script>
<style scoped>
.mastery-panel { margin-top: 16px; border: 1px solid #dbe3ee; border-radius: 9px; overflow: hidden; }
button { border: 0; color: #185ba1; cursor: pointer; background: transparent; font: inherit; }
button:focus-visible { outline: 2px solid #185ba1; outline-offset: -3px; }
.expand { display: flex; align-items: center; justify-content: space-between; gap: 8px; width: 100%; padding: 12px 16px; background: #f6f9fc; }
.expand span:first-child { font-weight: 600; color: #243650; }
section { padding: 12px 16px; }
ul { list-style: none; padding: 0; margin: 10px 0; }
li { display: grid; align-items: center; grid-template-columns: minmax(8em, 1fr) 6em 8em auto; padding: 10px 0; gap: 8px; border-top: 1px solid #e5edf6; }
li:last-child { border-bottom: 1px solid #e5edf6; }
li a:first-child { font-weight: 600; }
li span:not(.record) { width: fit-content; border-radius: 5px; font-size: 13px; padding: 1px 8px; }
.unknown { color: #455e73; background: #eef2f6; }
.learning { color: #1b558e; background: #e7f3ff; }
.weak { color: #8a450b; background: #fff2df; }
.mastered { color: #096957; background: #e4f7ef; }
p, .record { color: #52657c; font-size: 13px; }
p[role="alert"] { color: #9c461b; }
@media (max-width: 650px) {
  li { grid-template-columns: minmax(0, 1fr) auto; }
  li span:not(.record), li a:last-child { justify-self: end; }
}
</style>
