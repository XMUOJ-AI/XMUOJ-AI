<template>
  <div id="header" @keydown.esc="expanded = false">
    <div class="small-bar">
      <router-link to="/">{{ website.website_name }}</router-link>
      <button type="button" aria-controls="oj-navigation" :aria-expanded="expanded" @click="expanded = !expanded">
        {{ expanded ? '收起导航' : '导航菜单' }} <span aria-hidden="true">{{ expanded ? '×' : '☰' }}</span>
      </button>
    </div>
    <div v-if="expanded" class="shade" aria-hidden="true" @click="expanded = false"></div>
    <Menu theme="light" mode="horizontal" @on-select="handleRoute" :active-name="activeMenu" id="oj-navigation" class="oj-menu" :class="{ expanded }">
      <div class="logo"><span>{{website.website_name}}</span></div>
      <Menu-item name="/">
        <Icon type="home"></Icon>
        {{$t('m.Home')}}
      </Menu-item>
      <Menu-item name="/problem">
        <Icon type="ios-keypad"></Icon>
        {{$t('m.NavProblems')}}
      </Menu-item>
      <Menu-item name="/contest">
        <Icon type="trophy"></Icon>
        {{$t('m.Contests')}}
      </Menu-item>
      <Menu-item name="/status">
        <Icon type="ios-pulse-strong"></Icon>
        {{$t('m.NavStatus')}}
      </Menu-item>
      <Menu-item v-if="isAuthenticated" name="/knowledge">
        <Icon type="ios-book"></Icon>
        知识点
      </Menu-item>
      <Submenu name="rank">
        <template #title>
          <Icon type="podium"></Icon>
          {{$t('m.Rank')}}
        </template>
        <Menu-item name="/acm-rank">
          {{$t('m.ACM_Rank')}}
        </Menu-item>
        <Menu-item name="/oi-rank">
          {{$t('m.OI_Rank')}}
        </Menu-item>
      </Submenu>
      <Submenu name="about">
        <template #title>
          <Icon type="information-circled"></Icon>
          {{$t('m.About')}}
        </template>
        <Menu-item name="/about">
          {{$t('m.Judger')}}
        </Menu-item>
        <Menu-item name="/FAQ">
          {{$t('m.FAQ')}}
        </Menu-item>
      </Submenu>
      <template v-if="!isAuthenticated">
        <div class="btn-menu">
          <Button type="ghost"
                  ref="loginBtn"
                  shape="circle"
                  @click="handleBtnClick('login')">{{$t('m.Login')}}
          </Button>
          <Button v-if="website.allow_register"
                  type="ghost"
                  shape="circle"
                  @click="handleBtnClick('register')"
                  style="margin-left: 5px;">{{$t('m.Register')}}
          </Button>
        </div>
      </template>
      <template v-else>
        <Dropdown class="drop-menu" @on-click="handleRoute" placement="bottom" trigger="click">
          <Button type="text" class="drop-menu-title">{{ profile.real_name || user.username || $t('m.MyHome') }}
            <Icon type="arrow-down-b"></Icon>
          </Button>
          <template #list><Dropdown-menu>
            <Dropdown-item name="/user-home">{{$t('m.MyHome')}}</Dropdown-item>
            <Dropdown-item name="/status?myself=1">{{$t('m.MySubmissions')}}</Dropdown-item>
            <Dropdown-item name="/setting/profile">{{$t('m.Settings')}}</Dropdown-item>
            <Dropdown-item v-if="isAdminRole" name="/admin">{{$t('m.Management')}}</Dropdown-item>
            <Dropdown-item divided name="/logout">{{$t('m.Logout')}}</Dropdown-item>
          </Dropdown-menu></template>
        </Dropdown>
      </template>
    </Menu>
    <Modal v-model="modalVisible" :width="400">
      <template #header><div class="modal-title">{{$t('m.Welcome_to')}} {{website.website_name_shortcut}}</div></template>
      <component :is="modalStatus.mode" v-if="modalVisible"></component>
      <template #footer><div style="display: none"></div></template>
    </Modal>
  </div>
</template>

<script>
  import { mapGetters, mapActions } from 'vuex'
  import login from '@oj/views/user/Login'
  import register from '@oj/views/user/Register'

  export default {
    components: {
      login,
      register
    },
    data () { return { expanded: false } },
    watch: { '$route' () { this.expanded = false } },
    mounted () {
      if (!this.isAuthenticated && !this.modalVisible) this.getProfile().catch(() => {})
    },
    methods: {
      ...mapActions(['getProfile', 'changeModalStatus']),
      handleRoute (route) {
        this.expanded = false
        if (route && route.indexOf('admin') < 0) {
          this.$router.push(route)
        } else {
          window.open('/admin/')
        }
      },
      handleBtnClick (mode) {
        this.expanded = false
        this.changeModalStatus({
          visible: true,
          mode: mode
        })
      }
    },
    computed: {
      ...mapGetters(['website', 'modalStatus', 'user', 'profile', 'isAuthenticated', 'isAdminRole']),
      // 跟随路由变化
      activeMenu () {
        return '/' + this.$route.path.split('/')[1]
      },
      modalVisible: {
        get () {
          return this.modalStatus.visible
        },
        set (value) {
          this.changeModalStatus({visible: value})
        }
      }
    }
  }
</script>

<style lang="less" scoped>
  #header {
    min-width: 300px;
    position: fixed;
    top: 0;
    left: 0;
    height: auto;
    width: 100%;
    z-index: 1000;
    background-color: #fff;
    box-shadow: 0 1px 5px 0 rgba(0, 0, 0, 0.1);
    .oj-menu {
      background: #fdfdfd;
    }

    .logo {
      margin-left: 2%;
      margin-right: 2%;
      font-size: 20px;
      float: left;
      line-height: 60px;
    }

    .drop-menu {
      float: right;
      margin-right: 30px;
      position: absolute;
      right: 10px;
      &-title {
        font-size: 18px;
      }
    }
    .btn-menu {
      font-size: 16px;
      float: right;
      margin-right: 10px;
    }
  }

  .small-bar, .shade { display: none; }
  @media (max-width: 1199px) {
    #header {
      .small-bar {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 12px;
        padding: 0 16px;
        min-height: 56px;
        border-top: 2px solid #2d8cf0;
        a { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: #26364a; font-size: 18px; }
        button { flex: none; padding: 7px 10px; border: 1px solid #d1e1f1; border-radius: 6px; background: white; color: #24558a; cursor: pointer; }
        span { margin-left: 4px; }
      }
      .shade { position: fixed; inset: 56px 0 0; display: block; background: rgba(15, 31, 53, .3); }
      .oj-menu {
        display: none;
        &.expanded { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); height: auto; }
        .logo { display: none; }
        .drop-menu, .btn-menu {
          grid-column: 1 / -1;
          position: relative;
          right: auto;
          margin: 0;
          padding: 0 12px;
          border-top: 1px solid #e6edf5;
        }
        .drop-menu-title { font-size: 14px; }
        :deep(.ivu-menu-submenu), :deep(.ivu-menu-item) { line-height: 44px; }
      }
    }
  }

  .modal {
    &-title {
      font-size: 18px;
      font-weight: 600;
    }
  }
</style>
