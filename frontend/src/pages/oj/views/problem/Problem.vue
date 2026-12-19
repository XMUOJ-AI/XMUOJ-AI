<template>
  <div class="flex-container problem-layout">
    <div id="problem-main">
      <div v-if="$route.query.from === 'learning-path'" style="margin-bottom: 16px">
        <router-link :to="{name: 'user-home', query: {tab: 'learning-path', step: $route.query.step, path: $route.query.path, revision: $route.query.revision, mock_path: $route.query.mock_path}}">← 返回学习路径</router-link>
      </div>
      <!--problem main-->
      <Panel :padding="40" shadow>
        <template #title><div>{{problem.title}}</div></template>
        <div id="problem-content" class="markdown-body">
          <p class="title">{{$t('m.Description')}}</p>
          <p class="content" v-katex v-html=problem.description></p>
          <!-- {{$t('m.music')}} -->
          <p class="title">{{$t('m.Input')}} <span v-if="problem.io_mode.io_mode=='File IO'">({{$t('m.FromFile')}}: {{ problem.io_mode.input }})</span></p>
          <p class="content" v-katex v-html=problem.input_description></p>

          <p class="title">{{$t('m.Output')}} <span v-if="problem.io_mode.io_mode=='File IO'">({{$t('m.ToFile')}}: {{ problem.io_mode.output }})</span></p>
          <p class="content" v-katex v-html=problem.output_description></p>

          <div v-for="(sample, index) of problem.samples" :key="index">
            <div class="flex-container sample">
              <div class="sample-input">
                <p class="title">{{$t('m.Sample_Input')}} {{index + 1}}
                  <a class="copy"
                     v-clipboard:copy="sample.input"
                     v-clipboard:success="onCopy"
                     v-clipboard:error="onCopyError">
                    <Icon type="clipboard"></Icon>
                  </a>
                </p>
                <pre>{{sample.input}}</pre>
              </div>
              <div class="sample-output">
                <p class="title">{{$t('m.Sample_Output')}} {{index + 1}}</p>
                <pre>{{sample.output}}</pre>
              </div>
            </div>
          </div>

          <div v-if="problem.hint">
            <p class="title">{{$t('m.Hint')}}</p>
            <Card dis-hover>
              <div class="content" v-katex v-html=problem.hint></div>
            </Card>
          </div>

          <div v-if="problem.source">
            <p class="title">{{$t('m.Source')}}</p>
            <p class="content" v-katex="{text: problem.source}"></p>
          </div>

          <div v-if="problem.can_download_test_case">
            <p class="title" key="info1">{{$t('m.TestCase_Download_Title')}}</p>
            <p class="content" key="info2">{{$t('m.TestCase_Download_Description')}}
              <Button type="ghost" @click="downloadTestCase(problem.id)">{{$t('m.TestCase_Download_Button')}}</Button>
            </p>
          </div>

        </div>
      </Panel>
      <!--problem main end-->
      <ProblemGuidance :submission="result" :problem-id="$route.params.problemID" :contest-id="$route.params.contestID"></ProblemGuidance>
      <Card :padding="20" id="submit-code" dis-hover>
        <CodeMirror v-if="problem.id" :key="editorKey"
                    v-model:value="code"
                    :languages="problem.languages"
                    :language="language"
                    :theme="theme"
                    @resetCode="onResetToTemplate"
                    @changeTheme="onChangeTheme"
                    @changeLang="onChangeLang"></CodeMirror>
        <Row type="flex" justify="space-between">
          <Col :span="10">
            <div class="status" v-if="statusVisible" role="status" aria-live="polite">
              <template v-if="!this.contestID || (this.contestID && OIContestRealTimePermission)">
                <span>{{$t('m.Status')}}</span>
                <Tag type="dot" :color="submissionStatus.color" @click="submissionId && handleRoute('/status/'+submissionId)">
                  {{$t('m.' + submissionStatus.text.replace(/ /g, "_"))}}
                </Tag>
                <router-link v-if="submissionId" :to="'/status/' + submissionId">{{$t('m.View_this_submission')}}</router-link>
                <p v-if="pollPaused" class="judge-note">{{$t('m.Judge_refresh_paused')}}</p>
                <p v-else-if="submitted" class="judge-note">{{$t('m.Judge_received')}}</p>
              </template>
              <template v-else-if="this.contestID && !OIContestRealTimePermission">
                <Alert type="success" show-icon>
                  {{$t('m.Submitted_successfully')}}
                  <a style="margin-left: 8px;" @click="handleRoute(submissionRoute)">查看我的提交</a>
                </Alert>
              </template>
            </div>
            <div v-else-if="canRetryPractice" class="status pending-receipt" role="status">
              <p class="judge-note">{{$t('m.Practice_retry_note')}}</p>
              <router-link :to="submissionRoute">{{$t('m.Submissions')}}</router-link>
            </div>
            <div v-else-if="problem.my_status === 0">
              <Alert type="success" show-icon>{{$t('m.You_have_solved_the_problem')}}</Alert>
            </div>
            <div v-else-if="this.contestID && !OIContestRealTimePermission && submissionExists">
              <Alert type="success" show-icon>
                {{$t('m.You_have_submitted_a_solution')}}
                <a style="margin-left: 8px;" @click="handleRoute(submissionRoute)">查看我的提交</a>
              </Alert>
            </div>
            <div v-if="contestEnded">
              <Alert type="warning" show-icon>{{$t('m.Contest_has_ended')}}</Alert>
            </div>
          </Col>

          <Col :span="12">
            <template v-if="captchaRequired">
              <div class="captcha-container">
                <Tooltip v-if="captchaRequired" content="Click to refresh" placement="top">
                  <img :src="captchaSrc" @click="getCaptchaSrc"/>
                </Tooltip>
                <Input v-model="captchaCode" class="captcha-code"/>
              </div>
            </template>
            <Button v-if="pollPaused" type="primary" class="fl-right refresh-verdict" @click="checkSubmissionStatus(true)">
              {{$t('m.Refresh_verdict')}}
            </Button>
            <Button v-else type="warning" icon="edit" :loading="submitting" @click="submitCode"
                    :disabled="!problem.id || problemSubmitDisabled || submitted"
                    class="fl-right">
              <span v-if="submitting">{{$t('m.Submitting')}}</span>
              <span v-else-if="canRetryPractice">{{$t('m.Retry_practice')}}</span>
              <span v-else>{{$t('m.Submit')}}</span>
            </Button>
          </Col>
        </Row>
      </Card>
    </div>

    <div id="right-column">
      <VerticalMenu @on-click="handleRoute">
        <template v-if="this.contestID">
          <VerticalMenu-item :route="{name: 'contest-problem-list', params: {contestID: contestID}}">
            <Icon type="ios-photos"></Icon>
            {{$t('m.Problems')}}
          </VerticalMenu-item>

          <VerticalMenu-item :route="{name: 'contest-announcement-list', params: {contestID: contestID}}">
            <Icon type="chatbubble-working"></Icon>
            {{$t('m.Announcements')}}
          </VerticalMenu-item>
        </template>

          <VerticalMenu-item :route="submissionRoute">
          <Icon type="navicon-round"></Icon>
            {{ this.contestID && !OIContestRealTimePermission ? '我的提交' : $t('m.Submissions') }}
        </VerticalMenu-item>

        <template v-if="this.contestID">
          <VerticalMenu-item v-if="canViewContestRank && (!this.contestID || OIContestRealTimePermission)"
                             :route="{name: 'contest-rank', params: {contestID: contestID}}">
            <Icon type="stats-bars"></Icon>
            {{$t('m.Rankings')}}
          </VerticalMenu-item>
          <VerticalMenu-item :route="{name: 'contest-details', params: {contestID: contestID}}">
            <Icon type="home"></Icon>
            {{$t('m.View_Contest')}}
          </VerticalMenu-item>
        </template>
      </VerticalMenu>

      <Card id="info">
        <template #title><div class="header">
          <Icon type="information-circled"></Icon>
          <span class="card-title">{{$t('m.Information')}}</span>
        </div></template>
        <ul>
          <li><p>ID</p>
            <p>{{problem._id}}</p></li>
          <li>
            <p>{{$t('m.Time_Limit')}}</p>
            <p>{{problem.time_limit}}MS</p></li>
          <li>
            <p>{{$t('m.Memory_Limit')}}</p>
            <p>{{problem.memory_limit}}MB</p></li>
          <li class="info-separator" aria-hidden="true"></li>
          <li>
            <p>{{$t('m.IOMode')}}</p>
            <p>{{problem.io_mode.io_mode}}</p>
          </li>
          <li>
            <p>{{$t('m.Created')}}</p>
            <p>{{problem.created_by.username}}</p></li>
          <li v-if="problem.difficulty">
            <p>{{$t('m.Level')}}</p>
            <p>{{$t('m.' + problem.difficulty)}}</p></li>
          <li v-if="problem.total_score">
            <p>{{$t('m.Score')}}</p>
            <p>{{problem.total_score}}</p>
          </li>
          <li>
            <p>{{$t('m.Tags')}}</p>
            <p>
              <Poptip trigger="hover" placement="left-end">
                <a>{{$t('m.Show')}}</a>
                <template #content><div>
                  <Tag v-for="tag in problem.tags" :key="tag">{{tag}}</Tag>
                </div></template>
              </Poptip>
            </p>
          </li>
        </ul>
      </Card>

      <Card id="pieChart" :padding="0" v-if="!this.contestID || OIContestRealTimePermission">
        <template #title><div>
          <Icon type="ios-analytics"></Icon>
          <span class="card-title">{{$t('m.Statistic')}}</span>
          <Button v-if="problem.submission_number > 0" type="ghost" size="small" id="detail" @click="graphVisible = !graphVisible">{{$t('m.Details')}}</Button>
        </div></template>
        <div v-if="problem.submission_number > 0" class="echarts">
          <ECharts :options="pie"></ECharts>
        </div>
        <p v-else-if="problem.submission_number === 0" class="empty-statistic">{{$t('m.No_Submission_Yet')}}</p>
      </Card>
    </div>

    <Modal v-model="graphVisible">
      <div id="pieChart-detail">
        <ECharts :options="largePie" :initOptions="largePieInitOpts"></ECharts>
      </div>
      <template #footer><div>
        <Button type="ghost" @click="graphVisible=false">{{$t('m.Close')}}</Button>
      </div></template>
    </Modal>
  </div>
</template>

<script>
  import {mapGetters, mapActions} from 'vuex'
  import {types} from '../../../../store'
  import CodeMirror from '@oj/components/CodeMirror.vue'
  import ProblemGuidance from './ProblemGuidance.vue'
  import storage from '@/utils/storage'
  import { requestKey } from '@/utils/requestKey'
  import {FormMixin} from '@oj/components/mixins'
  import {JUDGE_STATUS, CONTEST_STATUS, buildProblemCodeKey} from '@/utils/constants'
  import api from '@oj/api'
  import {pie, largePie} from './chartData'
  import utils from '@/utils/utils'

  // 只显示这些状态的图形占用
  const filtedStatus = ['-1', '-2', '0', '1', '2', '3', '4', '8']

  const emptyProblem = () => ({
    title: '',
    description: '',
    hint: '',
    my_status: '',
    template: {},
    languages: [],
    created_by: {username: ''},
    tags: [],
    io_mode: {io_mode: 'Standard IO'}
  })

  export default {
    name: 'Problem',
    components: {
      CodeMirror,
      ProblemGuidance
    },
    mixins: [FormMixin],
    data () {
      return {
        statusVisible: false,
        captchaRequired: false,
        graphVisible: false,
        submissionExists: false,
        captchaCode: '',
        captchaSrc: '',
        contestID: '',
        problemID: '',
        submitting: false,
        code: '',
        language: 'C++',
        theme: 'solarized',
        submissionId: '',
        submitted: false,
        pollPaused: false,
        pendingPractice: null,
        refreshStatus: null,
        submissionEpoch: 0,
        problemEpoch: 0,
        result: {
          result: 9
        },
        problem: emptyProblem(),
        pie: pie,
        largePie: largePie,
        // echarts 无法获取隐藏dom的大小，需手动指定
        largePieInitOpts: {
          width: '500',
          height: '440'
        }
      }
    },
    mounted () {
      this.$store.commit(types.CHANGE_CONTEST_ITEM_VISIBLE, {menu: false})
      this.loadDraft(this.$route.params)
      this.init()
    },
    methods: {
      ...mapActions(['changeDomTitle']),
      loadDraft ({problemID, contestID}) {
        this.code = ''
        this.pendingPractice = null
        let draft
        try {
          draft = storage.get(buildProblemCodeKey(problemID, contestID, this.studentId))
          // Older versions stored drafts under the guest key. Never attach a retry to those drafts.
          if (!draft && this.studentId) draft = storage.get(buildProblemCodeKey(problemID, contestID))
        } catch {
          return
        }
        if (typeof draft?.code !== 'string') return
        if (draft.studentId && draft.studentId !== this.studentId) return
        this.language = draft.language
        this.code = draft.code
        this.theme = draft.theme
        if (!contestID && this.studentId && draft.studentId === this.studentId && /^web-[a-f0-9-]{32,36}$/.test(draft.attemptKey)) {
          this.pendingPractice = { key: draft.attemptKey, problemId: draft.problemId, code: draft.code, language: draft.language }
        }
      },
      saveDraft ({problemID, contestID}) {
        if (!this.problem.id || String(this.problem._id) !== String(problemID) || this.contestID !== contestID) return
        try {
          storage.set(buildProblemCodeKey(problemID, contestID, this.studentId), {
            studentId: this.studentId,
            problemId: this.problem.id,
            attemptKey: this.canRetryPractice ? this.pendingPractice.key : undefined,
            code: this.code,
            language: this.language,
            theme: this.theme
          })
        } catch {
          this.$error(this.$i18n.t('m.Draft_not_saved'))
        }
      },
      init () {
        const page = ++this.problemEpoch
        this.$Loading.start()
        this.contestID = this.$route.params.contestID
        this.problemID = this.$route.params.problemID
        let func = this.$route.name === 'problem-details' ? 'getProblem' : 'getContestProblem'
        api[func](this.problemID, this.contestID).then(res => {
          if (page !== this.problemEpoch) return
          this.$Loading.finish()
          let problem = res.data.data
          this.changeDomTitle({title: problem.title})
          const epoch = this.submissionEpoch
          api.submissionExists(problem.id, this.contestID).then(res => {
            if (page === this.problemEpoch && epoch === this.submissionEpoch) this.submissionExists = res.data.data
          })
          problem.languages = problem.languages.sort()
          this.problem = problem
          if (problem.statistic_info) {
            this.changePie(problem)
          }

          // Restore a saved draft before falling back to the problem template.
          if (this.code !== '') {
            return
          }
          // try to load problem template
          this.language = this.problem.languages[0]
          let template = this.problem.template
          if (template && template[this.language]) {
            this.code = template[this.language]
          }
        }, () => {
          if (page === this.problemEpoch) this.$Loading.error()
        })
      },
      changePie (problemData) {
        // 只显示特定的一些状态
        for (let k in problemData.statistic_info) {
          if (filtedStatus.indexOf(k) === -1) {
            delete problemData.statistic_info[k]
          }
        }
        let acNum = problemData.accepted_number
        let data = [
          {name: this.$i18n.t('m.Short_Wrong_Answer'), value: problemData.submission_number - acNum},
          {name: this.$i18n.t('m.Short_Accepted'), value: acNum}
        ]
        this.pie.series[0].data = data
        this.pie.legend.data = [this.$i18n.t('m.Short_Accepted'), this.$i18n.t('m.Short_Wrong_Answer')]
        // 只把大图的AC selected下，这里需要做一下deepcopy
        let data2 = JSON.parse(JSON.stringify(data))
        data2[1].selected = true
        this.largePie.series[1].data = data2

        // 根据结果设置legend,没有提交过的legend不显示
        let legend = Object.keys(problemData.statistic_info).map(ele => this.$i18n.t(JUDGE_STATUS[ele].short))
        if (legend.length === 0) {
          legend.push(this.$i18n.t('m.Short_Accepted'), this.$i18n.t('m.Short_Wrong_Answer'))
        }
        this.largePie.legend.data = legend

        // 把ac的数据提取出来放在最后
        let acCount = problemData.statistic_info['0']
        delete problemData.statistic_info['0']

        let largePieData = []
        Object.keys(problemData.statistic_info).forEach(ele => {
          largePieData.push({name: this.$i18n.t(JUDGE_STATUS[ele].short), value: problemData.statistic_info[ele]})
        })
        largePieData.push({name: this.$i18n.t('m.Short_Accepted'), value: acCount})
        this.largePie.series[0].data = largePieData
      },
      handleRoute (route) {
        this.$router.push(route)
      },
      onChangeLang (newLang) {
        if (this.problem.template[newLang]) {
          if (this.code.trim() === '') {
            this.code = this.problem.template[newLang]
          }
        }
        this.language = newLang
      },
      onChangeTheme (newTheme) {
        this.theme = newTheme
      },
      onResetToTemplate () {
        this.$Modal.confirm({
          content: this.$i18n.t('m.Are_you_sure_you_want_to_reset_your_code'),
          onOk: () => {
            let template = this.problem.template
            if (template && template[this.language]) {
              this.code = template[this.language]
            } else {
              this.code = ''
            }
          }
        })
      },
      stopSubmissionWatch () {
        clearTimeout(this.refreshStatus)
        this.submissionEpoch++
        this.refreshStatus = null
        this.pollPaused = this.submitted = this.submitting = this.statusVisible = false
        this.submissionId = ''
        this.result = {result: 9}
      },
      checkSubmissionStatus (immediate = false) {
        if (!this.submitted || !this.submissionId || (immediate && !this.pollPaused)) return
        clearTimeout(this.refreshStatus)
        const id = this.submissionId
        const epoch = ++this.submissionEpoch
        const current = () => epoch === this.submissionEpoch && this.submissionId === id && this.submitted
        this.pollPaused = false
        let attempts = 0
        // Only poll this receipt. Do not repeat a POST when a status read fails.
        const schedule = () => {
          if (attempts >= 24) {
            this.pollPaused = true
            return
          }
          const delay = attempts < 3 ? 2000 : attempts < 6 ? 4000 : 8000
          this.refreshStatus = setTimeout(read, delay)
        }
        const read = async () => {
          if (!current()) return
          attempts++
          if (document.hidden) return schedule()
          let row
          try {
            const response = await api.getSubmission(id)
            row = response.data.data
          } catch {
            if (current()) this.pollPaused = true
            return
          }
          if (!current()) return
          if (!row || String(row.id) !== String(id) || !Number.isInteger(row.result) || row.result < -2 || row.result > 8) {
            this.pollPaused = true
            return
          }
          this.result = row
          if (row.result === 6 || row.result === 7) return schedule()
          this.submitted = false
          this.refreshStatus = null
          this.init()
        }
        if (immediate) return read()
        schedule()
      },
      submitCode () {
        if (!this.problem.id || this.submitting || this.submitted || this.problemSubmitDisabled) return
        if (this.code.trim() === '') {
          this.$error(this.$i18n.t('m.Code_can_not_be_empty'))
          return
        }
        const epoch = ++this.submissionEpoch
        this.submissionId = ''
        this.result = {result: 9}
        this.submitting = true
        let data = {
          problem_id: this.problem.id,
          language: this.language,
          code: this.code,
          contest_id: this.contestID
        }
        if (this.captchaRequired) {
          data.captcha = this.captchaCode
        }
        const submitFunc = (data, detailsVisible) => {
          if (epoch !== this.submissionEpoch) return
          if (!data.contest_id && this.studentId && !this.canRetryPractice) {
            this.pendingPractice = { key: requestKey(), problemId: data.problem_id, code: data.code, language: data.language }
            this.saveDraft(this.$route.params)
          }
          this.statusVisible = detailsVisible
          api.submitCode(data, this.canRetryPractice ? this.pendingPractice.key : undefined).then(res => {
            if (epoch !== this.submissionEpoch) return
            this.submissionId = res?.data?.data?.submission_id || ''
            this.statusVisible = true
            this.submitting = false
            this.submissionExists = true
            if (!detailsVisible) {
              this.$Modal.success({
                title: this.$i18n.t('m.Success'),
                content: this.$i18n.t('m.Submit_code_successfully')
              })
              return
            }
            if (!this.submissionId) {
              this.statusVisible = false
              this.$error(this.$i18n.t('m.Submission_unconfirmed'))
              return
            }
            if (this.pendingPractice) {
              this.pendingPractice = null
              this.saveDraft(this.$route.params)
            }
            this.result = {result: 6}
            this.submitted = true
            this.checkSubmissionStatus()
          }, res => {
            if (epoch !== this.submissionEpoch) return
            this.submitting = false
            this.statusVisible = false
            const reason = res?.data?.data
            if (typeof reason !== 'string') {
              this.$error(this.$i18n.t('m.Submission_unconfirmed'))
            } else if (reason.startsWith('Captcha is required')) {
              this.captchaRequired = true
            } else if (reason.includes('Test case not found')) {
              this.$error('测试用例不存在，请联系管理员')
            }
            if (this.captchaRequired) this.getCaptchaSrc()
          })
        }

        if (this.contestRuleType === 'OI' && !this.OIContestRealTimePermission) {
          if (this.submissionExists) {
            this.$Modal.confirm({
              title: '',
              content: '<h3>' + this.$i18n.t('m.You_have_submission_in_this_problem_sure_to_cover_it') + '<h3>',
              onOk: () => {
                // 暂时解决对话框与后面提示对话框冲突的问题(否则一闪而过）
                setTimeout(() => {
                  submitFunc(data, false)
                }, 1000)
              },
              onCancel: () => {
                if (epoch === this.submissionEpoch) this.submitting = false
              }
            })
          } else {
            submitFunc(data, false)
          }
        } else {
          submitFunc(data, true)
        }
      },
      onCopy (event) {
        this.$success('Code copied')
      },
      onCopyError (e) {
        this.$error('Failed to copy code')
      },
      downloadTestCase (problemID) {
        let url = '/dl_test_case?problem_id=' + problemID
        utils.downloadFile(url)
      }
    },
    computed: {
      ...mapGetters(['problemSubmitDisabled', 'contestRuleType', 'OIContestRealTimePermission', 'contestStatus', 'canViewContestRank', 'isAuthenticated']),
      contest () {
        return this.$store.state.contest.contest
      },
      contestEnded () {
        return this.contestStatus === CONTEST_STATUS.ENDED
      },
      studentId () {
        return this.$store.getters.user?.id
      },
      canRetryPractice () {
        const attempt = this.pendingPractice
        return !this.contestID && !!attempt && attempt.problemId === this.problem.id &&
          attempt.language === this.language && attempt.code === this.code
      },
      editorKey () {
        return JSON.stringify([this.studentId, this.contestID, this.problemID])
      },
      submissionStatus () {
        return {
          text: JUDGE_STATUS[this.result.result]['name'],
          color: JUDGE_STATUS[this.result.result]['color']
        }
      },
      submissionRoute () {
        if (this.contestID) {
          const query = {problemID: this.problemID}
          if (!this.OIContestRealTimePermission && this.isAuthenticated) {
            query.myself = '1'
          }
          return {name: 'contest-submission-list', query}
        } else {
          return {name: 'submission-list', query: {problemID: this.problemID}}
        }
      }
    },
    beforeUnmount () {
      this.problemEpoch++
      this.stopSubmissionWatch()
    },
    beforeRouteLeave (to, from, next) {
      this.stopSubmissionWatch()

      this.$store.commit(types.CHANGE_CONTEST_ITEM_VISIBLE, {menu: true})
      this.saveDraft(from.params)
      next()
    },
    watch: {
      studentId (current, previous) {
        this.stopSubmissionWatch()
        this.pendingPractice = null
        if (previous) this.code = ''
        if (current && !this.code && this.$route.params.problemID) this.loadDraft(this.$route.params)
        this.submissionExists = false
        if (this.$route.params.problemID) this.init()
      },
      '$route' (to, from) {
        if (to.name !== from.name || !to.params.problemID) return
        if (to.params.problemID !== from.params.problemID || to.params.contestID !== from.params.contestID) {
          this.saveDraft(from.params)
          this.stopSubmissionWatch()
          this.submissionExists = false
          this.problem = emptyProblem()
          this.loadDraft(to.params)
          this.init()
        }
      }
    }
  }
</script>

<style lang="less" scoped>
  .card-title {
    margin-left: 8px;
  }

  .flex-container {
    #problem-main {
      flex: auto;
      margin-right: 18px;
    }
    #right-column {
      flex: none;
      width: 220px;
    }
  }

  #problem-content {
    margin-top: -50px;
    .title {
      font-size: 20px;
      font-weight: 400;
      margin: 25px 0 8px 0;
      color: #3091f2;
      .copy {
        padding-left: 8px;
      }
    }
    p.content {
      margin-left: 25px;
      margin-right: 20px;
      font-size: 15px
    }
    .sample {
      align-items: stretch;
      &-input, &-output {
        width: 50%;
        flex: 1 1 auto;
        display: flex;
        flex-direction: column;
        margin-right: 5%;
      }
      pre {
        flex: 1 1 auto;
        align-self: stretch;
        border-style: solid;
        background: transparent;
      }
    }
  }

  #submit-code {
    margin-top: 20px;
    margin-bottom: 20px;
    .status {
      float: left;
      .judge-note {
        margin-top: 6px;
        color: #43576d;
        line-height: 1.6;
      }
      span {
        margin-right: 10px;
        margin-left: 10px;
      }
    }
    .captcha-container {
      display: inline-block;
      .captcha-code {
        width: auto;
        margin-top: -20px;
        margin-left: 20px;
      }
    }
  }

  #info {
    margin-bottom: 20px;
    margin-top: 20px;
    ul {
      list-style-type: none;
      li {
        border-bottom: 1px dotted #e9eaec;
        margin-bottom: 10px;
        p {
          display: inline-block;
        }
        p:first-child {
          width: 90px;
        }
        p:last-child {
          float: right;
        }
      }
    }
  }

  .fl-right {
    float: right;
  }

  #pieChart {
    .empty-statistic {
      padding: 20px 14px;
      text-align: center;
    }
    .echarts {
      height: 250px;
      width: 210px;
    }
    #detail {
      position: absolute;
      right: 10px;
      top: 10px;
    }
  }

  #pieChart-detail {
    margin-top: 20px;
    width: 500px;
    height: 440px;
  }
  .flex-container #problem-main { min-width: 0; }
  @media (max-width: 900px) {
    .problem-layout {
      flex-direction: column;
      #problem-main, #right-column { flex: none; width: 100%; margin: 0; }
      #right-column :deep(.vertical-menu) { width: 100%; }
    }
    #problem-main :deep(.ivu-card-body) { padding: 16px !important; }
    #problem-main :deep(.panel-title) { padding: 0; font-size: 19px; line-height: 1.5; }
    #problem-content {
      margin-top: -16px;
      overflow-wrap: anywhere;
      .title { margin-top: 16px; font-size: 17px; }
      p.content { margin: 0; }
      .sample .sample-input, .sample .sample-output { flex: 1; min-width: 0; margin-right: 0; }
      .sample { gap: 12px; }
      .sample pre { overflow-x: auto; }
    }
    #submit-code :deep(.ivu-col) { width: 100%; flex: 0 0 100%; max-width: 100%; }
    #submit-code .status { margin-bottom: 12px; }
    #pieChart .echarts { margin: auto; }
    #pieChart-detail { width: 100%; }
  }
</style>
