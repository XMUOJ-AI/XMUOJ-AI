<template>
  <div class="rating" role="group" aria-label="评价这次建议">
    <span>这次建议怎么样？</span>
    <button v-for="(label, value) in choices" :key="value" type="button" :disabled="saving"
      :aria-pressed="selected === value" @click="save(value)">{{ label }}</button>
    <span v-if="error" role="alert">{{ error }}</span>
    <span v-else-if="selected" role="status">评价已保存</span>
  </div>
</template>
<script>
  import { contractRequest, errorText } from '@/api/agent'

  export default {
    props: { runId: { type: String, required: true } },
    data () {
      return { choices: { helpful: '有帮助', need_simpler: '希望更简单', incorrect: '有错误' },
        saving: false, selected: '', error: '', sequence: 0 }
    },
    computed: { identity () { return JSON.stringify([this.$store.getters.user.id, this.runId]) } },
    watch: { identity () { this.sequence++; this.selected = this.error = ''; this.saving = false } },
    beforeUnmount () { this.sequence++ },
    methods: {
      async save (rating) {
        if (this.saving || !this.runId || !this.$store.getters.user.id) return
        const identity = this.identity
        const sequence = ++this.sequence
        const current = () => sequence === this.sequence && identity === this.identity
        this.error = ''; this.saving = true
        try {
          const result = await contractRequest('post', 'agent/v1/runs/' + encodeURIComponent(this.runId) + '/feedback', { rating })
          if (!current()) return
          if (result.run_id !== this.runId || result.rating !== rating) throw new Error('未能确认评价结果，请重试。')
          this.selected = rating
        } catch (error) {
          if (current()) this.error = errorText(error)
        } finally { if (current()) this.saving = false }
      }
    }
  }
</script>
<style scoped>
.rating { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 12px 0; font-size: 13px; color: #52657c; }
button { padding: 4px 9px; border-radius: 5px; color: inherit; border: 1px solid #c8d4e5; background: white; cursor: pointer; }
button[aria-pressed=true], button:hover { color: #125dad; background: #edf6ff; border-color: #4186cc; }
[role=alert] { color: #9c461b; }
</style>
