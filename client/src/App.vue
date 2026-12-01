<template>
  <div class="app-stage">
    <div class="ambient-noise"></div>
    <div class="ambient-glow"></div>

    <nav class="product-rail" aria-label="主导航">
      <button class="rail-logo" type="button" @click="goDashboard('home')" title="PIVideo · Harness" aria-label="PIVideo 首页"><svg viewBox="0 0 24 24" width="30" height="30" aria-hidden="true"><path d="M5 4a2 2 0 0 1 3-1l13 7a2 2 0 0 1 0 4L8 21a2 2 0 0 1-3-2z" fill="currentColor"/><path d="m10 8 7 4-7 4z" fill="white"/></svg></button>
      <div class="rail-main-nav" role="group" aria-label="主功能">
        <button
          v-for="nav in dashboardNav.slice(0, 4)"
          :key="nav.id"
          type="button"
          class="rail-button rail-nav-button"
          :class="{ active: activeDashboardNav === nav.id }"
          :aria-current="activeDashboardNav === nav.id ? 'page' : undefined"
          :title="nav.label"
          :aria-label="nav.label"
          @click="goDashboard(nav.id)"
        >
          <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path :d="nav.path"/></svg>
        </button>

        <div class="rail-engineering-shell" @mouseenter="engineeringExpanded = true" @mouseleave="engineeringExpanded = false" @focusout="closeEngineeringOnBlur" @keydown.esc.stop="engineeringExpanded = false">
          <button
            type="button"
            class="rail-button rail-nav-button rail-engineering-trigger"
            :class="{ active: engineeringNav.some(n => n.id === activeDashboardNav), open: engineeringExpanded }"
            :aria-expanded="engineeringExpanded"
            aria-controls="engineering-popover"
            title="工程中心"
            aria-label="工程中心"
            @click="goDashboard('mcp')" @keydown.down.prevent="openEngineeringMenu"
          >
            <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="2.3"/><rect x="14" y="3" width="7" height="7" rx="2.3"/><rect x="3" y="14" width="7" height="7" rx="2.3"/><rect x="14" y="14" width="7" height="7" rx="2.3"/></svg>
          </button>
          <transition name="rail-pop">
            <div v-if="engineeringExpanded" id="engineering-popover" class="rail-engineering-popover" role="group" aria-label="工程中心页面">
              <button
                v-for="nav in engineeringNav"
                :key="nav.id"
                type="button"
                :class="{ active: activeDashboardNav === nav.id }"
                :aria-current="activeDashboardNav === nav.id ? 'page' : undefined"
                :title="nav.label"
                @click="goDashboard(nav.id)"
              >
                <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path :d="nav.path"/></svg>
                <span>{{ nav.label }}</span>
              </button>
            </div>
          </transition>
        </div>
      </div>
      <div v-if="currentUser" class="rail-account">
        <button type="button" class="rail-button rail-logout" @click="logout" title="退出登录" aria-label="退出登录"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M10 20H7Q4 20 4 17V7Q4 4 7 4H10M15 8L19 12 15 16M19 12H9"/></svg></button>
      </div>
    </nav>
    <main class="main-container">
      <header class="global-topbar" :class="{ 'global-topbar-home': !showHistory && dashboardView === 'home' }" :inert="sidebar.visible">
        <div v-if="!showHistory && dashboardView === 'home'" class="hero-brand">PIVideo <span>· Harness</span></div>
        <template v-if="!sidebar.visible">
          <div class="global-account-actions">
            <template v-if="currentUser">
              <button type="button" class="rail-button report-bell header-notification" :aria-expanded="notificationsOpen" :aria-label="`报告通知，${unreadCount} 条未读`" title="报告通知" @click="toggleNotifications">
                      <svg width="23" height="23" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M9 18h6m-5 4h4M8 14a6 6 0 1 1 8 0c-1 1-1 2-1 3H9c0-1 0-2-1-3Z"/></svg>
                      <span v-if="unreadCount" class="report-badge">{{ unreadCount }}</span>
                    </button>
              <div class="header-user account-initial" role="img" :aria-label="`当前用户：${accountName}`" :title="accountName" :style="accountAvatarStyle">
                {{ accountInitial }}
              </div>
            </template>
            <button v-else type="button" class="rail-button header-login" @click="openAuthModal" title="登录 / 注册" aria-label="登录 / 注册"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><circle cx="12" cy="8" r="4"/><path d="M4 21v-2a8 8 0 0 1 16 0v2"/></svg></button>
            <aside v-if="notificationsOpen && currentUser" class="report-notifications" aria-label="研究报告通知" @keydown.esc.stop="notificationsOpen = false">
                <header><h2>报告通知</h2><button type="button" class="report-close" @click="notificationsOpen = false" aria-label="关闭通知">×</button></header>
                <div class="report-notification-tools">
                  <span>{{ unreadCount ? `${unreadCount} 条未读` : '暂无未读' }}</span>
                  <button type="button" class="report-refresh" :disabled="notificationLoading" @click="refreshNotifications" title="刷新" aria-label="刷新通知"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 7v5h-5M4 17v-5h5M5.5 8a7 7 0 0 1 12-2L20 9M4 15l2.5 3a7 7 0 0 0 12-2"/></svg></button>
                  <button type="button" :disabled="!unreadCount" @click="markAllRead">全部已读</button>
                </div>
                <p v-if="notificationError" role="alert">{{ notificationError }}</p>
                <p v-else-if="notificationLoading && !notificationItems.length">正在同步报告…</p>
                <p v-else-if="!notificationItems.length">暂无已生成的研究报告。</p>
                <button v-for="item in notificationItems" :key="reportKey(item)" type="button" class="report-notification-item" :class="{ 'report-is-unread': !isReportRead(item) }" :title="`${item.filename} · ${item.title}`" @click="openNotification(item)">
                  <span class="report-row-icon" aria-hidden="true"><svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6M8 13h8M8 17h5"/></svg></span>
                  <span class="report-row-copy">
                    <span class="report-notification-title">{{ item.title }}</span>
                    <span class="report-row-meta"><span>{{ formatTime(item.updatedAt) }}</span><span :class="{ 'report-review-warning': item.warning }">{{ item.warning ? '待核验' : '审核通过' }}</span></span>
                  </span>
                  <span class="report-row-end"><span v-if="!isReportRead(item)" class="report-unread-dot" aria-label="未读"></span><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m9 18 6-6-6-6"/></svg></span>
                </button>
                <button type="button" class="report-all" @click="goDashboard('history')">全部历史报告 →</button>
              </aside>
          </div>
        </template>
      </header>
      <AnalysisHistory v-if="showHistory && currentUser" :key="`${currentUser.id}:${historyOpenVersion}`" :initial-item="historyTarget" @close="goDashboard('home')" />
      <section v-show="!showHistory && dashboardView === 'home'" class="hero-section">
        <div class="product-intro">
          <h1 class="slogan-main">智能视频理解与检索平台</h1>
          <p class="slogan-sub">基于 Pi Agent 与 Harness 架构，提供智能视频分析、语义检索和可靠的任务执行能力。</p>
        </div>
        <img class="hero-art" src="./assets/hero-art.webp" alt="" />
      </section>
      <div v-show="!showHistory && ['home','library'].includes(dashboardView)" class="dashboard-grid" :class="{'library-view': dashboardView === 'library', 'home-dashboard': dashboardView === 'home'}">
          <section v-show="dashboardView === 'home'" class="dashboard-upload" aria-label="导入视频">
        <div class="upload-wrapper">
          <input
              type="file"
              id="file-input"
              @change="handleFileChange"
              accept=".mp4,.mov,.mkv,.avi,.webm,.m4v"
              hidden
          />

          <div
              class="upload-magnet"
              :class="{ 'processing': uploading, 'is-dragover': isDragOver }"
              @dragenter.prevent="handleDragEnter"
              @dragover.prevent="isDragOver = true"
              @dragleave.prevent="handleDragLeave"
              @drop.prevent="handleDrop"
          >
            <div class="split-container" v-if="!uploading">

              <label for="file-input" class="skew-pane pane-local">
                <div class="pane-content unskew">
                  <div class="magnet-icon">
                    <svg width="42" height="42" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="17 8 12 3 7 8"></polyline><line x1="12" y1="3" x2="12" y2="15"></line></svg>
                  </div>
                  <div class="magnet-copy"><span class="magnet-title">上传本地视频</span>
                  <span class="magnet-desc">{{ isDragOver ? '松手上传' : '点击 / 拖拽本地文件' }}</span></div>
                </div>
              </label>

              <div class="split-gap"></div>

              <div class="skew-pane pane-url">
                <div class="pane-content unskew">
                  <div class="magnet-icon">
                    <svg width="42" height="42" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7"/></svg>
                  </div>
                  <div class="magnet-copy"><span class="magnet-title">导入视频链接</span>
                  <span class="magnet-desc">B站 / YouTube / 抖音</span>

                  <div class="url-input-box" @click.stop>
                    <input
                        v-model="videoUrl"
                        type="text"
                        inputmode="url"
                        autocomplete="off"
                        spellcheck="false"
                        placeholder="粘贴视频链接..."
                        aria-label="视频链接"
                        :disabled="uploading"
                        @keyup.enter="handleUrlUpload"
                    />
                    <button class="url-go-btn" :disabled="uploading" @click="handleUrlUpload" aria-label="解析视频链接">
                      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><polyline points="9 18 15 12 9 6"></polyline></svg>
                    </button>
                  </div>
                  </div>
                </div>
              </div>

            </div>

            <div class="magnet-content busy" v-else>
              <div class="quantum-loader"></div>
              <span class="busy-text">{{ uploadProgress.label }}</span>
              <span v-if="uploadProgress.filename" class="busy-file">{{ uploadProgress.filename }}</span>
              <div
                  v-if="uploadProgress.percent !== null"
                  class="upload-progress"
                  role="progressbar"
                  aria-label="视频上传进度"
                  aria-valuemin="0"
                  aria-valuemax="100"
                  :aria-valuenow="uploadProgress.percent"
              >
                <span :style="{ width: `${uploadProgress.percent}%` }"></span>
              </div>
              <span v-if="uploadProgress.detail" class="busy-stat" aria-live="polite">{{ uploadProgress.detail }}</span>
              <span v-if="uploadProgress.warning" class="busy-warning" role="status">{{ uploadProgress.warning }}</span>
              <div v-if="uploadAbort" class="busy-actions">
                <button type="button" @click="cancelUpload">取消上传</button>
              </div>
            </div>

            <div class="border-glow"></div>
          </div>

          <div v-if="resumableFile && !uploading" class="upload-resume" role="status">
            <span>{{ resumeHint }}</span>
            <button type="button" @click="resumeUpload">继续上传</button>
            <button type="button" @click="discardResumableUpload">重新开始</button>
          </div>
        </div>

      </section>

      <section id="video-library" class="workspace-section" :class="{'unified-page': dashboardView === 'library'}">
        <template v-if="dashboardView === 'library'">
          <div class="resource-page-heading"><div class="resource-page-copy"><span class="resource-eyebrow">VIDEO LIBRARY</span><h1>视频资料库</h1><p>统一管理视频资源，随时开启研究与内容探索。</p></div><svg class="page-illustration" viewBox="0 0 110 90" aria-hidden="true"><circle cx="55" cy="44" r="41" fill="#f0edf9"/><rect x="24" y="13" width="59" height="45" rx="7" fill="#ded8f3" transform="rotate(10 52 34)"/><rect x="15" y="27" width="76" height="50" rx="7" fill="#fff" stroke="#bcb1df" stroke-width="1.5"/><rect x="23" y="35" width="60" height="34" rx="4" fill="#eeebf8"/><path d="M47 42l16 10-16 10z" fill="#8b7dc4"/><path d="M94 10v8m-4-4h8" stroke="#b5a9de" stroke-width="1.5"/></svg></div>
        </template>
        <div class="section-header">
          <div class="library-title">
            <h3>{{ dashboardView === 'library' ? '全部视频' : '最近视频' }}</h3>
            <div class="count-chip">{{ list.length }} 个视频</div>
          </div>
          <button v-if="dashboardView === 'home'" type="button" class="view-all" @click="goDashboard('video-library')">查看全部 <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m9 6 6 6-6 6"/></svg></button>
          <label v-else class="library-search">
            <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg>
            <input v-model="searchQuery" type="search" placeholder="搜索视频名称" aria-label="搜索视频名称" />
          </label>
        </div>
        <div v-if="dashboardView === 'library' && dashboardVideos.length" class="resource-list-label"><span>视频资源</span><span>快捷操作</span></div>
        <div class="card-grid">
          <div v-for="item in dashboardVideos" :key="item.id" class="project-card">

            <button
                class="delete-btn"
                :disabled="deletingId === item.id"
                :title="deletingId === item.id ? '正在删除…' : '删除视频'"
                :aria-label="`删除 ${item.filename}`"
                @click.stop="deleteItem(item)"
            >
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <polyline points="3 6 5 6 21 6"></polyline><path d="M19 6l-1 14H6L5 6"></path><path d="M8 6V4h8v2"></path>
              </svg>
            </button>
            <div class="card-meta">
              <div class="meta-icon">
                <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="m16 10 6-4v12l-6-4"/><rect x="2" y="5" width="14" height="14" rx="3"/></svg>
              </div>
              <div class="meta-info">
                <div class="filename-mask" :title="item.filename">{{ item.filename }}</div>
                <div class="meta-tags">
                  <span class="time-tag">{{ formatTime(item.uploadTime) }}</span>
                  <span
                      class="status-indicator"
                      :class="cardStatusClass(item)"
                      :title="cardStatusTitle(item)"
                  >
                    {{ cardStatusLabel(item) }}
                  </span>
                </div>
              </div>
            </div>

            <div class="action-dock library-actions library-entry-actions">
              <button type="button" class="dock-item library-primary" :disabled="item.status !== 'COMPLETED'" @click="openAgent(item)">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="5" width="16" height="15" rx="3"/><path d="M12 2v3M9 11h.01M15 11h.01M9 16h6"/></svg>
                <span>打开研究工作台</span>
              </button>
              <button type="button" class="dock-item library-watch" :disabled="item.status !== 'COMPLETED'" @click="openVideo(item)">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="m10 8 6 4-6 4z"/></svg>
                <span>查看视频</span>
              </button>
            </div>
          </div>
        </div>
        <div v-if="list.length > 0 && visibleList.length === 0" class="library-empty">
          <p>没有找到“{{ searchQuery }}”</p>
          <button type="button" @click="searchQuery = ''">清除搜索</button>
        </div>
      <div v-if="currentUser && (listError || !list.length)" class="library-empty" role="status">
        <p>{{ listLoading ? '正在加载视频资料库…' : listError || '还没有视频，上传本地文件或粘贴视频链接即可开始分析。' }}</p>
        <button v-if="listError" type="button" :disabled="listLoading" @click="fetchList({ notify: true })">重新加载</button>
      </div>

      <div v-if="!currentUser" class="library-empty"><p>登录后查看你的视频资料库。</p><button type="button" @click="openAuthModal">登录 / 注册</button></div>
      </section>

        <section v-show="dashboardView === 'home'" class="skills-preview engineering-preview">
          <h2>Agent 工程中心</h2><p>查看工具、技能与执行治理能力。</p>
          <button v-for="nav in engineeringNav" :key="nav.id" type="button" class="engineering-link" @click="goDashboard(nav.id)"><svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path :d="nav.path"/></svg><span><strong>{{nav.label}}</strong><small>{{nav.description}}</small></span><span class="engineering-chevron" aria-hidden="true"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m9 6 6 6-6 6"/></svg></span></button>
        </section>
      </div>
      <EngineeringCenter v-if="!showHistory && engineeringNav.some(n => n.id === dashboardView) && currentUser" :key="`${currentUser.id}:${dashboardView}`" :page="dashboardView" :videos="list" :demo="DEMO_MODE" @navigate="goDashboard" />
      <section v-if="!showHistory && dashboardView === 'research'" class="research-select unified-page">
        <div class="resource-page-heading"><div class="resource-page-copy"><span class="resource-eyebrow">RESEARCH WORKSPACE</span><h1>研究工作台</h1><p>从视频内容出发，探索知识、形成结论、追溯证据。</p></div><svg class="page-illustration" viewBox="0 0 110 90" aria-hidden="true"><circle cx="55" cy="44" r="41" fill="#f0edf9"/><rect x="23" y="8" width="56" height="70" rx="6" fill="#fff" stroke="#bcb1df" stroke-width="1.5"/><rect x="32" y="19" width="35" height="7" rx="2" fill="#d4cbed"/><path d="M32 34h32m-32 9h32m-32 9h24m-24 9h24" stroke="#d1c8e8" stroke-width="3" stroke-linecap="round"/><circle cx="77" cy="57" r="17" fill="#c9bdec" stroke="#fff" stroke-width="3"/><circle cx="75" cy="54" r="6" fill="none" stroke="#7562b3" stroke-width="2"/><path d="m80 59 6 6" stroke="#7562b3" stroke-width="3" stroke-linecap="round"/><path d="M94 10v8m-4-4h8" stroke="#b5a9de" stroke-width="1.5"/></svg></div>
        <div class="research-capabilities"><div class="research-capability"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h13a2 2 0 0 1 2 2z"/></svg><div><strong>智能问答</strong><p>快速理解视频内容</p></div></div><div class="research-capability"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6M8 13h8m-8 4h5"/></svg><div><strong>深度研究</strong><p>提炼知识与研究结论</p></div></div><div class="research-capability"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10zM9 12l2 2 4-4"/></svg><div><strong>证据核验</strong><p>回溯原始视频片段</p></div></div></div>
        <div class="research-list-heading"><div><h2>开始研究</h2><p>选择一个视频，进入研究工作台</p></div><span>{{ readyVideos.length }} 个可研究视频</span></div>
        <div v-if="!readyVideos.length" class="research-empty"><p>{{ listLoading ? '正在加载视频…' : listError || '暂无处理完成的视频，请先上传或等待视频处理完成。' }}</p><button v-if="listError" type="button" @click="fetchList({ notify: true })">重新加载</button><button v-else type="button" @click="goDashboard('home')">返回首页</button></div>
        <button v-for="item in readyVideos" :key="item.id" type="button" class="research-choice" :aria-label="`打开研究工作台：${item.filename}`" @click="openAgent(item)"><span class="choice-icon"><svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><path d="m16 10 6-4v12l-6-4"/><rect x="2" y="5" width="14" height="14" rx="3"/></svg></span><span class="choice-info"><strong>{{ item.filename }}</strong><small class="choice-meta"><span>{{ formatTime(item.uploadTime) }}</span><span class="choice-ready">READY</span></small></span><span class="choice-action"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14m-6-6 6 6-6 6"/></svg></span></button>
      </section>

        <transition name="toast-pop">
          <div
              v-if="message"
              class="notification-bar"
              :class="{ 'error': messageIsError }"
              :role="messageIsError ? 'alert' : 'status'"
              :aria-live="messageIsError ? 'assertive' : 'polite'"
              :title="messageIsError ? '点击关闭这条提示' : null"
              @click="dismissMessage"
          >
            {{ message }}
          </div>
        </transition>
      <div class="sidebar-backdrop" v-if="sidebar.visible" @click="closeSidebar"></div>
      <div
          ref="sidebarPanel"
          class="sidebar-panel"
          :class="{ 'is-open': sidebar.visible, 'workspace-panel': sidebar.type === 'ai', 'playback-panel': sidebar.type === 'playback' }"
          :inert="!sidebar.visible"
          role="dialog"
          aria-modal="true"
          tabindex="-1"
          :aria-label="sidebar.title || '任务详情'"
          @keydown="trapPanelFocus($event, sidebarPanel)"
      >
        <div class="sidebar-header">
          <div class="sidebar-title">
            <span class="icon" v-if="sidebar.type === 'ai'">
              <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12h2"></path><path d="M20 12h2"></path><path d="M12 2v2"></path><path d="M12 20v2"></path><path d="M20.2 6.47l-1.4 1.4"></path><path d="M15.9 5.35l-1.4-1.4"></path><path d="M9 11a3 3 0 1 0 6 0a3 3 0 0 0-6 0"></path></svg>
            </span>
            <span class="icon" v-else>
              <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><line x1="16" y1="13" x2="8" y2="13"></line><line x1="16" y1="17" x2="8" y2="17"></line><polyline points="10 9 9 9 8 9"></polyline></svg>
            </span>
            {{ sidebar.title }}
          </div>
          <div class="sidebar-header-actions">
            <button class="close-btn" @click="closeSidebar" aria-label="关闭分析面板">×</button>
          </div>
        </div>
        <div ref="sidebarBody" class="sidebar-body" :class="{ 'workspace-body': sidebar.type === 'ai' }">
          <section v-if="sidebar.type === 'playback'" class="video-detail-page">
            <button type="button" class="video-back" @click="closeSidebar"><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m15 18-6-6 6-6"/></svg>返回视频资料库</button>
            <video v-if="sidebar.visible && sidebar.playbackUrl" :src="sidebar.playbackUrl" controls playsinline preload="metadata" @error="handlePlaybackError"></video>
            <div v-else-if="sidebar.playbackLoading" class="playback-loading-placeholder" role="status"><span class="playback-spinner" aria-hidden="true"></span><span>正在载入视频…</span></div>
            <div v-else-if="sidebar.playbackError" role="alert"><p>{{ sidebar.playbackError }}</p><button type="button" @click="retryPlayback">重新加载</button></div>
            <div v-if="playbackItem" class="video-detail-actions" role="group" aria-label="视频操作">
              <button type="button" @click="transcribe(playbackItem.id)">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="5" y="3" width="14" height="18" rx="3"/><path d="M9 8h6M9 12h6M9 16h4"/></svg><span>提取文字</span>
              </button>
              <button type="button" @click="downloadAudio(playbackItem)">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v12m-4-4 4 4 4-4M4 16v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/></svg><span>下载音频</span>
              </button>
              <button type="button" class="video-research-entry" @click="openAgent(playbackItem)">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="5" width="16" height="15" rx="3"/><path d="M12 2v3M9 11h.01M15 11h.01M9 16h6"/></svg><span>打开研究工作台</span>
              </button>
            </div>
          </section>
          <div v-if="sidebar.type === 'ai'" class="workspace-source">
          <div v-if="sidebar.type === 'ai'" class="video-evidence">
            <video
                v-if="sidebar.visible && sidebar.playbackUrl"
                ref="videoPlayer"
                :key="`${sidebar.mediaId}:${sidebar.playbackUrl}`"
                :src="sidebar.playbackUrl"
                @loadedmetadata="updateVideoDuration"
                @durationchange="updateVideoDuration"
                @emptied="videoDurationMs = null"
                controls
                playsinline
                preload="metadata"
                @error="handlePlaybackError"
            ></video>
            <div v-else-if="sidebar.playbackLoading" class="video-evidence-loading">正在载入原视频...</div>
            <div v-else-if="sidebar.playbackError" class="video-evidence-error" role="alert">
              <span>{{ sidebar.playbackError }}</span>
              <button type="button" @click="retryPlayback">重新加载</button>
            </div>
            <p v-if="sidebar.playbackUrl"><span v-if="videoDurationMs !== null">原视频时长 {{ formatEvidenceTime(videoDurationMs) }} · </span>点击时间戳定位对应画面</p>
          </div>
            <section class="workspace-card">
              <span class="workspace-kicker">当前研究范围</span>
              <h3>视频 #{{ sidebar.mediaId }}</h3>
              <p>工具仅访问当前授权视频，研究证据可定位到原视频。</p>
            </section>
            <section class="workspace-card">
              <span class="workspace-kicker">已注册能力 · 非实时调用记录</span>
              <h3>Skills 与 MCP</h3>
              <details><summary>视频研究 · video-research</summary>
                <p>语义检索、视频元数据、时间戳上下文</p><small>search_video_segments · get_video_metadata · get_segment_context</small>
              </details>
              <details><summary>任务查询 · task-monitor</summary>
                <p>视频元数据、转录状态、分析状态</p><small>get_video_metadata · get_transcription_status · get_analysis_status</small>
              </details>
              <details><summary>历史研究 · research-memory</summary>
                <p>读取已保存的报告与审核状态。</p><small>get_analysis_history · get_analysis_report</small>
              </details>
              <p>具体选择由服务端路由决定。</p>
            </section>
            <section class="workspace-card">
              <span class="workspace-kicker">研究保障 · Harness</span>
              <details><summary>可靠性机制</summary>
                <p>工具权限与 Capability、结构校验、有限纠错、双层审核。</p>
                <p>工具 / Token / 时间预算、Evidence Cache、SingleFlight、MCP 连接复用、Tool Receipt、Run Ledger。</p>
                <p>实际审核结果见深度研究详情。</p>
              </details>
            </section>
          </div>
          <div v-if="sidebar.type !== 'playback'" class="workspace-main">
            <div v-if="sidebar.type === 'ai'" class="workspace-tabs" aria-label="工作方式">
              <button type="button" :aria-pressed="sidebar.workspaceTab === 'ask'" @click="sidebar.workspaceTab = 'ask'">
                <svg class="workspace-tab-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h13a2 2 0 0 1 2 2z"/></svg>
                <span class="workspace-tab-copy"><strong>智能问答</strong><small>快速查询视频内容</small></span>
              </button>
              <button type="button" :aria-pressed="sidebar.workspaceTab === 'research'" @click="sidebar.workspaceTab = 'research'">
                <svg class="workspace-tab-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h6M14 2v6h6l-6-6M20 8v3M8 11h4M8 15h3"/><circle cx="17" cy="16" r="4"/><path d="m20 19 2 2"/></svg>
                <span class="workspace-tab-copy"><strong>深度研究</strong><small>{{ sidebar.loading ? '运行中' : sidebar.content ? '已有报告' : '生成结构化证据报告' }}</small></span>
              </button>
            </div>
            <section v-if="sidebar.type === 'ai' && sidebar.workspaceTab === 'ask'" class="workspace-quick">
              <div class="workspace-quick-intro workspace-mode-heading">
                <h2>关于这个视频，你想了解什么？</h2>
                <p>快速查询视频内容、任务状态或历史报告。</p>
              </div>
              <div class="workspace-suggestions">
                <button type="button" :disabled="sidebar.quickLoading" :class="{ active: sidebar.quickPrompt === '当前视频的文字提取任务完成了吗？' }" :aria-pressed="sidebar.quickPrompt === '当前视频的文字提取任务完成了吗？'" @click="sidebar.quickPrompt = '当前视频的文字提取任务完成了吗？'"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 8v4l3 2M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z"/></svg><strong>查询转录状态</strong><span>文字提取进度</span></button>
                <button type="button" :disabled="sidebar.quickLoading" :class="{ active: sidebar.quickPrompt === '这个视频讲了哪些主要知识点？请给出时间戳。' }" :aria-pressed="sidebar.quickPrompt === '这个视频讲了哪些主要知识点？请给出时间戳。'" @click="sidebar.quickPrompt = '这个视频讲了哪些主要知识点？请给出时间戳。'"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 3h12a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2ZM8 8h8M8 12h8M8 16h5"/></svg><strong>了解视频内容</strong><span>知识点与时间戳</span></button>
                <button type="button" :disabled="sidebar.quickLoading" :class="{ active: sidebar.quickPrompt === '请查询当前视频有哪些历史分析报告。' }" :aria-pressed="sidebar.quickPrompt === '请查询当前视频有哪些历史分析报告。'" @click="sidebar.quickPrompt = '请查询当前视频有哪些历史分析报告。'"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 19h16M7 15v-4M12 15V5M17 15V8"/></svg><strong>查看历史报告</strong><span>已有研究成果</span></button>
              </div>
              <form class="workspace-question" @submit.prevent="submitQuickQuestion">
                <textarea v-model="sidebar.quickPrompt" :disabled="sidebar.quickLoading" maxlength="500" aria-label="智能问答问题" placeholder="输入你的问题…" @keydown.ctrl.enter.prevent="submitQuickQuestion" @keydown.meta.enter.prevent="submitQuickQuestion"></textarea>
                <div class="workspace-question-actions">
                  <button class="agent-run-btn" type="submit" :disabled="sidebar.quickLoading || !sidebar.quickPrompt.trim()">{{ sidebar.quickLoading ? (sidebar.quickStopping ? '正在停止…' : sidebar.quickStatus === 'PREPARING' ? '正在登记…' : 'Agent 正在处理…') : '发送问题' }}</button>
                  <button v-if="sidebar.quickLoading" class="quick-stop-btn" type="button" :disabled="sidebar.quickStopping" @click="stopQuickQuestion">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" aria-hidden="true"><rect x="6" y="6" width="12" height="12" rx="2"/></svg>
                    {{ sidebar.quickStopping ? '等待停止确认' : '停止生成' }}
                  </button>
                </div>
              </form>
              <p v-if="sidebar.quickError" class="inline-error" role="alert">{{ sidebar.quickError }}</p>
              <p v-else-if="sidebar.quickStopError" class="inline-error" role="alert">{{ sidebar.quickStopError }}</p>
              <p v-else-if="sidebar.quickNotice || sidebar.quickLoading" class="workspace-helper-text" role="status">{{ sidebar.quickNotice || '正在等待 Agent 返回结果，不会启动深度研究。' }}</p>
              <section v-if="sidebar.quickAnswer" class="workspace-card workspace-answer" aria-live="polite">
                <div class="workspace-answer-head">
                  <div>
                    <h3>Agent 回答</h3>
                    <p>本次问答结果与视频证据。</p>
                  </div>
                  <span class="answer-badge">快速问答</span>
                </div>
                <AgentAnswer :view="sidebar.quickView" :legacy="sidebar.quickAnswer" :duration-ms="videoDurationMs" @seek="seekToEvidence" />
                <AgentExecution v-if="sidebar.quickMeta?.execution" :run="sidebar.quickMeta.execution" />
                <p v-else-if="sidebar.quickMeta" class="runtime-note">本次请求耗时 {{ (sidebar.quickMeta.elapsedMs / 1000).toFixed(1) }} 秒<span v-if="sidebar.quickMeta.toolCalls !== null"> · 工具调用尝试 {{ sidebar.quickMeta.toolCalls }} 次</span> · 暂无详细执行记录</p>
                <small class="runtime-note">说明：轻量问答主要用于快速获取答案，不经过深度研究的 Critic 审核流程。</small>
              </section>
            </section>
            <div v-show="sidebar.type !== 'ai' || sidebar.workspaceTab === 'research'" class="workspace-research">
          <div v-if="sidebar.type === 'ai' && sidebar.mode === 'compose'" class="agent-composer">
            <header class="research-composer-heading workspace-mode-heading">
              <h2>设定你的研究目标</h2>
              <p>通过深度分析与证据核验，将视频内容转化为结构化研究成果。</p>
            </header>
            <div class="research-field-heading"><h3>分析模式</h3><span>决定研究产物的形式</span></div>
            <div class="goal-presets agent-mode-row research-mode-picker" aria-label="分析模式">
              <button
                  v-for="m in analysisModes"
                  :key="m.value"
                  type="button"
                  :class="{ active: sidebar.analysisMode === m.value }"
                  :aria-pressed="sidebar.analysisMode === m.value"
                  :title="m.description"
                  @click="sidebar.analysisMode = m.value"
              >
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                  <path v-if="m.value === 'AUTO'" d="m12 3 2.4 6.6L21 12l-6.6 2.4L12 21l-2.4-6.6L3 12l6.6-2.4L12 3ZM20 2v4m-2-2h4"/>
                  <path v-else-if="m.value === 'GENERAL'" d="M4 4h16v16H4zM8 9h8M8 13h8M8 17h5"/>
                  <path v-else-if="m.value === 'LEARNING'" d="m2 9 10-5 10 5-10 5-10-5Zm4 2v6c4 3 8 3 12 0v-6m4-2v7"/>
                  <path v-else-if="m.value === 'REVIEW'" d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10zM9 12l2 2 4-4"/>
                  <path v-else d="m13 6 5 5M4 20l5-1 12-12-5-5L4 14l-1 7Z"/>
                </svg>
                <strong>{{ m.title }}</strong>
                <span>{{ ({ AUTO: 'AI 智能选择', GENERAL: '结论与证据', LEARNING: '知识点与自测', REVIEW: '观点与漏洞', CREATION: '灵感与脚本' })[m.value] || m.description }}</span>
              </button>
            </div>
            <div class="research-mode-note" aria-live="polite">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7h.01" stroke-linecap="round"/></svg>
              <span>{{ analysisModes.find(m => m.value === sidebar.analysisMode)?.description || '选择适合研究目标的分析模式' }}</span>
            </div>
            <div class="research-field-heading research-goal-heading"><h3>研究目标</h3><span>告诉 Agent 你希望从视频中得到什么产物</span></div>
            <p v-if="sidebar.error" class="inline-error" role="alert">{{ sidebar.error }}</p>
            <textarea
                v-model="sidebar.goal"
                aria-label="分析目标"
                maxlength="500"
                placeholder="例如：梳理核心观点，给出带时间戳的证据和可执行建议（Ctrl / ⌘ + Enter 提交）"
                @keydown.ctrl.enter.prevent="submitAgent"
                @keydown.meta.enter.prevent="submitAgent"
            ></textarea>
            <p v-if="sidebar.goal.length > 400" class="field-counter">已输入 {{ sidebar.goal.length }} / 500 字</p>
            <div class="research-field-heading"><h3>快捷研究模板</h3><span>选择模板，快速填写目标</span></div>
            <div class="goal-presets research-template-list" aria-label="快捷研究模板">
              <button
                  v-for="(preset, index) in goalPresets"
                  :key="preset.title"
                  type="button"
                  :class="{ active: sidebar.goal === preset.prompt }"
                  :aria-pressed="sidebar.goal === preset.prompt"
                  @click="sidebar.goal = preset.prompt"
              >
                <svg class="research-template-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                  <path v-if="index === 0" d="M12 6c-3-3-7-3-10-2v15c4-1 7 0 10 2 3-2 6-3 10-2V4c-3-1-7-1-10 2Zm0 0v15"/>
                  <path v-else-if="index === 1" d="M8 4H5v17h14V4h-3M9 2h6v5H9zM8 11h8M8 15h8"/>
                  <path v-else d="m3 6 2 2 3-4m3 3h10M3 13l2 2 3-4m3 3h10M3 20l2 2 3-4m3 3h10"/>
                </svg>
                <span class="research-template-copy"><strong>{{ preset.title }}</strong><span>{{ preset.description }}</span></span>
                <svg class="research-template-indicator" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path v-if="sidebar.goal === preset.prompt" d="m5 12 4 4L19 6"/><path v-else d="M7 17 17 7M7 7h10v10"/></svg>
              </button>
            </div>
            <div class="research-submit-row">
              <button type="button" class="agent-run-btn" :disabled="!sidebar.goal.trim()" @click="submitAgent">
                {{ sidebar.error ? '重新分析' : '开始深度研究' }}
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14m-6-6 6 6-6 6"/></svg>
              </button>
            </div>
          </div>

          <div v-else-if="sidebar.loading" class="agent-running">
            <div class="loading-state">
              <div class="quantum-loader small"></div>
              <p aria-live="polite">{{ loadingHeadline }}</p>
              <p v-if="sidebar.streamOffline" class="stream-offline" role="status">
                连接中断，正在自动重连（第 {{ sidebar.streamRetry }} 次）· 任务仍在服务端继续
              </p>
              <p class="loading-hint">可以关闭本面板，任务会在后台继续，完成后会通知你</p>
              <button v-if="sidebar.researchTaskId" type="button" class="quick-stop-btn" :disabled="sidebar.researchStopping || sidebar.researchStatus === 'STOP_REQUESTED'" @click="stopResearch">{{ sidebar.researchStopping || sidebar.researchStatus === 'STOP_REQUESTED' ? '正在停止研究…' : '停止研究' }}</button>
              <p v-if="sidebar.researchStopError" class="inline-error" role="alert">{{ sidebar.researchStopError }}</p>
            </div>
            <div v-if="sidebar.plan?.tasks?.length" class="agent-meta-block">
              <span class="meta-label">任务计划</span>
              <ol><li v-for="task in sidebar.plan.tasks" :key="task">{{ formatPlanTimestamps(task) }}</li></ol>
            </div>
            <div v-if="traceStages.length" class="agent-meta-block">
              <span class="meta-label">已完成阶段</span>
              <div class="stage-list"><span v-for="stage in traceStages" :key="stage[0]">{{ stage[0] }} · {{ stage[1] }}</span></div>
            </div>
          </div>

          <div v-else>
            <div v-if="sidebar.type === 'ai'">
              <p v-if="sidebar.error" class="inline-error" role="alert">{{ sidebar.error }}</p>
              <div class="result-actions">
                <button type="button" @click="startNewAnalysis">更换产物</button>
                <button type="button" :disabled="!sidebar.content" @click="copyResult">复制结果</button>
                <button type="button" :disabled="!sidebar.content" @click="downloadResult">导出 Markdown</button>
              </div>
              <div class="evidence-search">
                <div class="evidence-search-form">
                  <input
                      v-model="sidebar.evidenceQuery"
                      aria-label="视频证据检索"
                      maxlength="500"
                      placeholder="定位 PPT、字幕、代码或某段讲解"
                      @keyup.enter="searchEvidence"
                  />
                  <button type="button" :disabled="sidebar.evidenceLoading || !sidebar.evidenceQuery.trim()" @click="searchEvidence">
                    {{ sidebar.evidenceLoading ? '检索中' : '定位证据' }}
                  </button>
                </div>
                <p v-if="sidebar.evidenceError" class="evidence-search-error" aria-live="polite">{{ sidebar.evidenceError }}</p>
                <div v-if="sidebar.evidenceResults.length" class="evidence-search-results" aria-live="polite">
                  <button
                      v-for="hit in sidebar.evidenceResults"
                      :key="`${hit.startMs}-${hit.endMs}`"
                      type="button"
                      :title="hit.snippet || '该时间段暂无可展示文本'"
                      @click="seekToEvidence(hit.startMs)"
                  >
                    <strong>{{ formatEvidenceTime(hit.startMs) }}</strong>
                    <small>{{ formatEvidenceSource(hit.source) }}</small>
                    <span>{{ hit.snippet || '该时间段暂无可展示文本' }}</span>
                  </button>
                </div>
              </div>
              <div class="markdown-content" v-html="renderedMarkdown" @click="seekEvidence"></div>
              <details v-if="sidebar.plan?.tasks?.length || traceStages.length || sidebar.evaluation" class="agent-inspector">
                <summary>执行轨迹与审核详情</summary>
                <div class="agent-inspector-content">
                <div v-if="sidebar.plan?.tasks?.length" class="agent-meta-block">
                  <span class="meta-label">Planner 任务</span>
                  <ol><li v-for="task in sidebar.plan.tasks" :key="task">{{ formatPlanTimestamps(task) }}</li></ol>
                </div>
                <div v-if="traceStages.length" class="agent-meta-block">
                  <span class="meta-label">执行轨迹</span>
                  <div class="stage-list"><span v-for="stage in traceStages" :key="stage[0]">{{ stage[0] }} · {{ stage[1] }}</span></div>
                </div>
                <div v-if="sidebar.evaluation && Object.keys(sidebar.evaluation).length" class="quality-row">
                  <span>结构完整 {{ sidebar.evaluation.structuredValid ? '通过' : '待完善' }}</span>
                  <span>证据支持 {{ formatPercent(sidebar.evaluation.evidenceSupportRate) }}</span>
                  <span>Critic {{ sidebar.evaluation.criticPassed === true ? '通过' : sidebar.evaluation.criticPassed === false ? '未通过' : '暂无结果' }}</span>
                </div>
                </div>
              </details>
              <div class="follow-up-box">
                <textarea
                    v-model="sidebar.followUp"
                    aria-label="基于视频继续追问"
                    maxlength="500"
                    placeholder="基于视频继续追问...（Ctrl / ⌘ + Enter 发送）"
                    @keydown.ctrl.enter.prevent="submitFollowUp"
                    @keydown.meta.enter.prevent="submitFollowUp"
                ></textarea>
                <button :disabled="sidebar.followUpLoading || !sidebar.followUp.trim()" @click="submitFollowUp">
                  {{ sidebar.followUpLoading ? '分析中' : '追问' }}
                </button>
              </div>
              <div class="feedback-row">
                <span>这个结果有帮助吗？</span>
                <button :disabled="sidebar.feedbackLoading" :class="{ active: sidebar.feedback === 1 }" :aria-pressed="sidebar.feedback === 1" @click="sendFeedback(1)" title="有帮助">赞</button>
                <button :disabled="sidebar.feedbackLoading" :class="{ active: sidebar.feedback === -1 }" :aria-pressed="sidebar.feedback === -1" @click="sendFeedback(-1)" title="需改进">踩</button>
              </div>
            </div>
            <div v-else class="text-content">
              <button v-if="playbackItem" type="button" class="video-back" @click="openVideo(playbackItem)">← 返回视频播放</button>
              <p v-if="sidebar.error" class="inline-error" role="alert">{{ sidebar.error }}</p>
              <template v-if="sidebar.content">
                <div class="result-actions">
                  <button type="button" @click="copyResult">复制全文</button>
                  <button type="button" @click="downloadResult">导出文本</button>
                </div>
                <p class="text-meta">{{ transcriptMeta }}</p>
                <pre>{{ sidebar.content }}</pre>
              </template>
              <p v-else-if="!sidebar.error" class="text-meta">这个视频还没有可展示的转写文本。</p>
            </div>
          </div>
            </div>
            <RunLedgerHistory v-if="sidebar.type === 'ai' && sidebar.visible && sidebar.mediaId && !DEMO_MODE" :key="sidebar.mediaId" :media-id="sidebar.mediaId" :active="sidebar.visible" :recent-run-id="sidebar.quickLoading ? null : (sidebar.quickMeta?.execution?.runId || sidebar.quickRunId)" />
          </div>
        </div>
      </div>

      <div v-if="showAuthModal" class="auth-backdrop" @click.self="closeAuthModal">
        <div
            ref="authPanel"
            class="auth-panel"
            role="dialog"
            aria-modal="true"
            aria-labelledby="auth-title"
            @keydown="trapAuthFocus"
        >
          <div class="auth-header">
            <h2 id="auth-title" class="auth-title">{{ authMode === 'login' ? '用户登录' : '新用户注册' }}</h2>
            <button class="close-btn" @click="closeAuthModal" aria-label="关闭登录窗口">×</button>
          </div>
          <form class="auth-body" @submit.prevent="handleAuth">
            <div class="input-group">
              <label for="auth-username">用户名</label>
              <input id="auth-username" v-model="authForm.username" type="text" placeholder="输入账号" autocomplete="username" autofocus />
            </div>
            <div class="input-group">
              <label for="auth-password">密码</label>
              <input id="auth-password" v-model="authForm.password" type="password" placeholder="输入密码" :autocomplete="authMode === 'login' ? 'current-password' : 'new-password'" />
            </div>
            <div class="input-group" v-if="authMode === 'register'">
              <label for="auth-nickname">昵称</label>
              <input id="auth-nickname" v-model="authForm.nickname" type="text" placeholder="设置一个好听的名字" autocomplete="nickname" />
            </div>
            <div class="auth-action">
              <button type="submit" class="cyber-btn" :disabled="authLoading">
                <span v-if="!authLoading">{{ authMode === 'login' ? '立即登录' : '提交注册' }}</span>
                <span v-else>请求处理中...</span>
              </button>
            </div>
            <div class="auth-toggle">
              <span class="toggle-text">{{ authMode === 'login' ? '没有账号?' : '已有账号?' }}</span>
              <button type="button" class="toggle-link" :disabled="authLoading" @click="switchAuthMode()">{{ authMode === 'login' ? '去注册' : '去登录' }}</button>
            </div>
            <p
                v-if="authMessage"
                class="auth-msg"
                :class="{'error': authError}"
                :role="authError ? 'alert' : 'status'"
                aria-live="polite"
            >{{ authMessage }}</p>
          </form>
        </div>
      </div>
    </main>
  </div>
</template>

<script setup>
import { computed, nextTick, ref, watch, onMounted, onUnmounted } from 'vue'
import { apiRequest, captureAuthSession, clearAuthToken, hasAuthToken, setAuthToken } from './api'
import {
  forgetUploadProgress,
  formatBytes,
  formatDurationText,
  hasUploadProgress,
  uploadVideoInChunks,
  validateVideoFile
} from './chunkUpload'
import { DEMO_ITEM } from './demoData'
import { createTaskStreams } from './taskEvents'
import { useAnalysisWorkspace } from './useAnalysisWorkspace'
import AnalysisHistory from './AnalysisHistory.vue'
import AgentAnswer from './AgentAnswer.vue'
import AgentExecution from './AgentExecution.vue'
import RunLedgerHistory from './RunLedgerHistory.vue'
import EngineeringCenter from './EngineeringCenter.vue'
import { readableEvidenceMarkdown, formatEvidenceSource, formatPlanTimestamps } from './evidencePresentation.js'

// --- 变量定义 ---
const DEMO_MODE = new URLSearchParams(window.location.search).has('demo')
const MESSAGE_TIMEOUT_MS = 4000
const file = ref(null)
const videoUrl = ref('')
const message = ref('')
const messageIsError = ref(false)
const uploading = ref(false)
const uploadProgress = ref({ label: '准备上传', filename: '', percent: null, detail: '', warning: '' })
const uploadAbort = ref(null)
const resumableFile = ref(null)
const resumableChunks = ref({ done: 0, total: 0 })
const list = ref([])
const listLoading = ref(false)
const listError = ref('')
let listRequestVersion = 0
let uploadRequestVersion = 0
let authRequestVersion = 0
const searchQuery = ref('')
const videoPlayer = ref(null)
const videoDurationMs = ref(null)
const updateVideoDuration = event => {
  if (event.currentTarget !== videoPlayer.value) return
  const duration = event.currentTarget.duration
  videoDurationMs.value = Number.isFinite(duration) && duration > 0 ? Math.floor(duration * 1000) : null
}
const sidebarPanel = ref(null)
const sidebarBody = ref(null)
const authPanel = ref(null)
const deletingId = ref(null)
const activeTasks = ref([])
const elapsedSeconds = ref(0)
const visibleList = computed(() => {
  const query = searchQuery.value.trim().toLocaleLowerCase()
  if (!query) return list.value
  return list.value.filter(item => item.filename?.toLocaleLowerCase().includes(query))
})
const dashboardView = ref('home')
const activeDashboardNav = ref('home')
const engineeringExpanded = ref(false)
const engineeringNav = [
  { id:'mcp', label:'MCP 工具', description:'工具目录 · 通信与调用', path:'M8.5 3.5V8M15.5 3.5V8M7 8H17Q18 8 18 9V11A6 6 0 0 1 6 11V9Q6 8 7 8ZM12 17V21' },
  { id:'skill', label:'Skill 技能', description:'任务路由 · 技能与权限', path:'M12 6.5Q8 3.5 4.5 5Q3.5 5.4 3.5 6.5V17.5Q3.5 19 5 18.5Q8.5 17.5 12 20Q15.5 17.5 19 18.5Q20.5 19 20.5 17.5V6.5Q20.5 5.4 19.5 5Q16 3.5 12 6.5V20' },
  { id:'harness', label:'Harness 治理', description:'预算 · 缓存 · 运行账本', path:'M12 3.5 19 6Q20 6.4 20 7.5V12Q20 17 12 21Q4 17 4 12V7.5Q4 6.4 5 6ZM8.8 12 11 14.2 15.5 9.8' }
]
const dashboardNav = [
  { id: 'home', label: '首页', path: 'M3.8 10.5 10.5 4.6Q12 3.3 13.5 4.6L20.2 10.5M5.5 9.3V18Q5.5 20 7.5 20H9.5V15.8Q9.5 14.8 10.5 14.8H13.5Q14.5 14.8 14.5 15.8V20H16.5Q18.5 20 18.5 18V9.3' },
  { id: 'video-library', label: '视频资料库', path: 'M7 4.5H17A4 4 0 0 1 21 8.5V15.5A4 4 0 0 1 17 19.5H7A4 4 0 0 1 3 15.5V8.5A4 4 0 0 1 7 4.5ZM10 9Q10 8.4 10.6 8.8L15 11.5Q15.8 12 15 12.5L10.6 15.2Q10 15.6 10 15Z' },
  { id: 'research', label: '研究工作台', path: 'M8 4H16A5 5 0 0 1 21 9V13A5 5 0 0 1 16 18H11L7 21Q6 21.5 6 20V17.6A5 5 0 0 1 3 13V9A5 5 0 0 1 8 4ZM8.5 11H15.5M12 7.5V14.5' },
  { id: 'history', label: '历史记录', path: 'M4 9A8.5 8.5 0 1 1 4.7 17M4 4.5V9.5H9M12 7.5V12L15.5 14.5' },
  ...engineeringNav
]
const railGroups = [
  { id: 'workspace', label: '工作空间', items: dashboardNav.slice(0, 4) },
  { id: 'engineering', label: 'Agent 工程', items: engineeringNav }
]
function closeEngineeringOnBlur(event) {
  if (!event.currentTarget.contains(event.relatedTarget)) engineeringExpanded.value = false
}
async function openEngineeringMenu() {
  engineeringExpanded.value = true
  await nextTick()
  document.querySelector('#engineering-popover button')?.focus()
}
const readyVideos = computed(() => list.value.filter(item => item.status === 'COMPLETED'))
const dashboardVideos = computed(() => dashboardView.value === 'home' ? [...list.value].sort((a,b) => (Date.parse(b.uploadTime) || 0) - (Date.parse(a.uploadTime) || 0)).slice(0,4) : visibleList.value)
async function goDashboard(target) {
  if (['history','research','mcp','skill','harness'].includes(target) && !currentUser.value) { openAuthModal(); return }
  closeSidebar()
  notificationsOpen.value = false
  historyTarget.value = null
  historyOpenVersion.value += 1
  engineeringExpanded.value = false
  activeDashboardNav.value = target
  showHistory.value = target === 'history'
  dashboardView.value = target === 'video-library' ? 'library' : ['research','mcp','skill','harness'].includes(target) ? target : 'home'
  searchQuery.value = ''
  await nextTick()
  window.scrollTo({ top: 0, behavior: 'auto' })
}
const isDragOver = ref(false)
const currentUser = ref(null)
const accountName = computed(() => String(currentUser.value?.nickname || currentUser.value?.username || '用户').trim() || '用户')
const accountInitial = computed(() => Array.from(accountName.value)[0].toUpperCase())
const accountAvatarStyle = computed(() => {
  return { background: '#ffffff', color: '#595d70', borderColor: '#cbc9d4' }
})
const showHistory = ref(false)
const historyTarget = ref(null)
const historyOpenVersion = ref(0)
const notificationsOpen = ref(false)
const notificationItems = ref([])
const notificationError = ref('')
const notificationLoading = ref(false)
const readReports = ref(new Set())
let notificationVersion = 0
let notificationTimer = null
const reportKey = item => JSON.stringify([item.mediaId, item.digest, item.updatedAt])
const readStorageKey = () => `pivideo:read-reports:v1:${currentUser.value?.id ?? currentUser.value?.username}`
const isReportRead = item => readReports.value.has(reportKey(item))
const unreadCount = computed(() => notificationItems.value.filter(item => !isReportRead(item)).length)
const saveReadReports = keys => {
  readReports.value = new Set([...readReports.value, ...keys])
  try { localStorage.setItem(readStorageKey(), JSON.stringify([...readReports.value])) } catch {}
}
const markAllRead = () => saveReadReports(notificationItems.value.map(reportKey))
const refreshNotifications = async () => {
  if (!currentUser.value || DEMO_MODE || !hasAuthToken()) return
  const version = ++notificationVersion
  const isCurrent = captureAuthSession()
  notificationLoading.value = true
  notificationError.value = ''
  try {
    const response = await apiRequest('/analysis/history?offset=0&limit=50', { cache: 'no-store' })
    if (!response.ok) throw new Error(await response.text())
    const data = await response.json()
    if (!isCurrent() || version !== notificationVersion) return
    if (!Array.isArray(data?.items)) throw new Error('报告列表格式不正确')
    notificationItems.value = data.items.filter(item => item.available === true && Number.isSafeInteger(item.mediaId) && /^[a-f0-9]{64}$/.test(item.digest))
  } catch (error) {
    if (isCurrent() && version === notificationVersion) notificationError.value = '报告通知同步失败，请刷新重试。'
  } finally {
    if (isCurrent() && version === notificationVersion) notificationLoading.value = false
  }
}
const toggleNotifications = () => {
  notificationsOpen.value = !notificationsOpen.value
  if (notificationsOpen.value) refreshNotifications()
}
const openNotification = item => {
  saveReadReports([reportKey(item)])
  closeSidebar()
  notificationsOpen.value = false
  historyTarget.value = { ...item }
  historyOpenVersion.value += 1
  activeDashboardNav.value = 'history'
  dashboardView.value = 'home'
  showHistory.value = true
  nextTick(() => window.scrollTo({ top: 0, behavior: 'auto' }))
}
watch(currentUser, user => {
  notificationVersion += 1
  notificationsOpen.value = false
  notificationItems.value = []
  notificationError.value = ''
  notificationLoading.value = false
  readReports.value = new Set()
  clearInterval(notificationTimer)
  if (!user || DEMO_MODE) return
  try {
    const saved = JSON.parse(localStorage.getItem(readStorageKey()) || '[]')
    if (Array.isArray(saved)) readReports.value = new Set(saved.filter(x => typeof x === 'string'))
  } catch {}
  refreshNotifications()
  notificationTimer = setInterval(() => {
    if (!document.hidden && !notificationLoading.value) refreshNotifications()
  }, 30000)
})
const showAuthModal = ref(false)
const authMode = ref('login')
const authLoading = ref(false)
const authMessage = ref('')
const authError = ref(false)
const authForm = ref({ username: '', password: '', nickname: '' })
const taskStreams = createTaskStreams({
  onActiveChange: tasks => { activeTasks.value = tasks }
})
let dragDepth = 0
let messageTimer = null
let elapsedTimer = null
let lastUploadProgress = {}
let focusBeforeAuth = null
let focusBeforeSidebar = null

// --- 状态展示 ---
const activeTaskOf = mediaId => activeTasks.value.find(task => String(task.id) === String(mediaId))

const cardStatusClass = item => {
  if (activeTaskOf(item.id)) return 'processing'
  return mediaStatusClass(item.status)
}
const cardStatusLabel = item => {
  const task = activeTaskOf(item.id)
  if (task) return task.type === 'ai' ? 'ANALYZING' : 'TRANSCRIBING'
  return mediaStatusLabel(item.status)
}
const cardStatusTitle = item => {
  const task = activeTaskOf(item.id)
  if (!task) return null
  return task.type === 'ai'
    ? 'AI 分析正在后台执行，完成后会提示你'
    : '文字提取正在后台执行，完成后会提示你'
}
const actionTitle = (item, label) => item.status === 'COMPLETED'
  ? null
  : `视频尚未处理完成，暂时无法${label}`

const elapsedLabel = computed(() => {
  const total = elapsedSeconds.value
  if (total < 1) return ''
  const minutes = String(Math.floor(total / 60)).padStart(2, '0')
  return `${minutes}:${String(total % 60).padStart(2, '0')}`
})

const loadingHeadline = computed(() => {
  const fallback = sidebar.value.type === 'ai'
    ? 'Agent 正在分析视频证据'
    : '正在识别视频语音'
  const headline = sidebar.value.statusMessage || fallback
  // 用“已等待”而不是“已运行”：接管历史任务时计时是从打开面板算起的。
  return elapsedLabel.value ? `${headline} · 已等待 ${elapsedLabel.value}` : headline
})

const transcriptMeta = computed(() => {
  const length = sidebar.value.content?.length || 0
  if (!length) return ''
  return `共 ${length.toLocaleString('zh-CN')} 字`
})

const resumeHint = computed(() => {
  const target = resumableFile.value
  if (!target) return ''
  const { done, total } = resumableChunks.value
  const progress = total ? `已完成 ${Math.round((done / total) * 100)}%` : '已保留上传进度'
  return `${target.name} ${progress}，可继续未完成的上传`
})

// --- 核心业务逻辑 ---

const handleDragEnter = () => {
  dragDepth += 1
  isDragOver.value = true
}

// 拖过子元素也会触发 dragleave，用进出计数避免提示文案反复闪烁。
const handleDragLeave = () => {
  dragDepth = Math.max(0, dragDepth - 1)
  if (!dragDepth) isDragOver.value = false
}

const resetDragState = () => {
  dragDepth = 0
  isDragOver.value = false
}

/** 统一入口：登录、格式、体积三道校验全部在进入上传态之前完成。 */
const startUpload = async (selectedFile, extraFileCount = 0) => {
  if (uploading.value) {
    showMsg('已有上传任务在进行，请等当前任务结束', true)
    return
  }
  if (!currentUser.value) {
    showMsg('⚠️ 权限受限：请先登录系统', true)
    openAuthModal()
    return
  }
  if (!selectedFile) return
  const invalid = validateVideoFile(selectedFile)
  if (invalid) {
    showMsg(`⚠️ ${invalid}`, true)
    return
  }
  if (extraFileCount > 0) {
    showMsg(`一次只处理一个视频，已选择 ${selectedFile.name}，其余 ${extraFileCount} 个已忽略`)
  }
  file.value = selectedFile
  videoUrl.value = ''
  await uploadFile()
}

const handleFileChange = async (e) => {
  const selected = e.target.files
  await startUpload(selected?.[0], Math.max(0, (selected?.length || 0) - 1))
  e.target.value = ''
}

const handleDrop = async (e) => {
  resetDragState()
  const dropped = e.dataTransfer?.files
  if (!dropped?.length) return
  await startUpload(dropped[0], dropped.length - 1)
}

const buildUploadWarning = progress => {
  if (progress.retryingCount) {
    return `网络不稳定，正在重试 ${progress.retryingCount} 个分片（第 ${progress.retryAttempt}/${progress.retryMaxAttempts} 次）`
  }
  if (progress.resumedChunks) {
    return `已续传：跳过 ${progress.resumedChunks} 个此前完成的分片`
  }
  return ''
}

const applyUploadProgress = progress => {
  lastUploadProgress = progress
  const merging = progress.phase === 'merging'
  const detail = [`${formatBytes(progress.uploadedBytes)} / ${formatBytes(progress.totalBytes)}`]
  detail.push(`分片 ${progress.completedChunks}/${progress.totalChunks}`)
  if (!merging && progress.bytesPerSecond) {
    detail.push(`${formatBytes(progress.bytesPerSecond)}/s`)
    const eta = formatDurationText(progress.etaSeconds)
    if (eta) detail.push(`剩余约 ${eta}`)
  }
  uploadProgress.value = {
    label: merging ? '分片已全部送达，正在服务端合并' : '正在安全上传',
    filename: file.value?.name || uploadProgress.value.filename,
    percent: progress.percent,
    detail: detail.join(' · '),
    warning: buildUploadWarning(progress)
  }
}

const rememberResumableUpload = target => {
  if (!target || !hasUploadProgress(target, currentUser.value?.id)) {
    resumableFile.value = null
    return
  }
  resumableFile.value = target
  resumableChunks.value = {
    done: lastUploadProgress.completedChunks || 0,
    total: lastUploadProgress.totalChunks || 0
  }
}

const uploadFile = async () => {
  const target = file.value
  if (!target) return
  if (DEMO_MODE) {
    showMsg('演示模式：已模拟完成分片上传')
    return
  }

  const controller = new AbortController()
  const requestVersion = ++uploadRequestVersion
  const isCurrentSession = captureAuthSession()
  const isCurrentUpload = () => requestVersion === uploadRequestVersion && isCurrentSession()
  uploadAbort.value = controller
  uploading.value = true
  resumableFile.value = null
  lastUploadProgress = {}
  const uploadUserId = currentUser.value?.id
  uploadProgress.value = {
    label: hasUploadProgress(target, uploadUserId) ? '正在核对已上传分片' : '准备分片上传',
    filename: target.name,
    percent: 0,
    detail: `0 B / ${formatBytes(target.size)}`,
    warning: ''
  }

  try {
    const uploadedMedia = await uploadVideoInChunks(target, progress => {
      if (isCurrentUpload()) applyUploadProgress(progress)
    }, controller.signal, uploadUserId)
    if (!isCurrentUpload()) return
    resumableFile.value = null
    showMsg(`✅ ${target.name} 上传完成`)
    await fetchList({ notify: true })
    if (!isCurrentUpload()) return
    openAgent(uploadedMedia)
  } catch (error) {
    if (!isCurrentUpload()) return
    rememberResumableUpload(target)
    if (error?.aborted) {
      showMsg('上传已取消，进度已保留，可点“继续上传”接着传')
      return
    }
    console.error(error)
    showMsg(
      resumableFile.value
        ? `❌ 上传中断：${error.message}（进度已保留，可继续上传）`
        : `❌ 上传失败：${error.message}`,
      true
    )
  } finally {
    if (isCurrentUpload()) {
      uploading.value = false
      uploadAbort.value = null
      file.value = null
    }
  }
}

const cancelUpload = () => {
  if (!uploadAbort.value) return
  uploadProgress.value = { ...uploadProgress.value, label: '正在取消上传', warning: '' }
  uploadAbort.value.abort()
}

const resumeUpload = async () => {
  const target = resumableFile.value
  if (!target || uploading.value) return
  file.value = target
  await uploadFile()
}

const discardResumableUpload = () => {
  forgetUploadProgress(resumableFile.value, currentUser.value?.id)
  resumableFile.value = null
  resumableChunks.value = { done: 0, total: 0 }
  showMsg('已清除保留的上传进度，下次将从头开始')
}

const handleUrlUpload = async () => {
  const normalizedUrl = videoUrl.value.trim()
  if (!normalizedUrl) return
  if (uploading.value) {
    showMsg('已有上传任务在进行，请等当前任务结束', true)
    return
  }
  if (DEMO_MODE) {
    videoUrl.value = ''
    showMsg('演示模式：已模拟完成链接解析')
    return
  }

  if (!currentUser.value) {
    showMsg('⚠️ 权限受限：请先登录系统', true)
    openAuthModal()
    return
  }

  let parsedUrl
  try {
    parsedUrl = new URL(normalizedUrl)
  } catch {
    parsedUrl = null
  }
  if (!parsedUrl || !['http:', 'https:'].includes(parsedUrl.protocol)) {
    showMsg('⚠️ 请输入合法的 http/https 链接', true)
    return
  }

  uploading.value = true
  const requestVersion = ++uploadRequestVersion
  const isCurrentSession = captureAuthSession()
  const isCurrentUpload = () => requestVersion === uploadRequestVersion && isCurrentSession()
  uploadProgress.value = {
    label: '正在解析视频链接',
    filename: parsedUrl.hostname,
    percent: null,
    detail: '服务端正在拉取源视频，时长取决于源站速度',
    warning: ''
  }
  messageIsError.value = false
  message.value = '正在解析链接并极速下载 (低码率模式)...'

  const formData = new FormData()
  formData.append('url', normalizedUrl)

  try {
    const res = await apiRequest('/media/upload-url', {
      method: 'POST',
      body: formData
    })
    if (!res.ok) throw new Error(await res.text())
    const uploadedMedia = await res.json()
    if (!isCurrentUpload()) return

    showMsg('✅ 链接资源已入库')
    videoUrl.value = ''
    await fetchList({ notify: true })
    if (!isCurrentUpload()) return
    openAgent(uploadedMedia)
  } catch (error) {
    console.error(error)
    if (!isCurrentUpload()) return
    let errMsg = error.message
    if (errMsg.includes("Unsupported URL")) errMsg = "不支持该平台链接"
    showMsg('❌ 解析失败: ' + errMsg, true)
  } finally {
    if (isCurrentUpload()) uploading.value = false
  }
}

/** 成功提示自动消失；错误提示保留到用户点掉，避免关键失败原因 4 秒后就没了。 */
const showMsg = (msg, isError = false) => {
  clearTimeout(messageTimer)
  messageTimer = null
  message.value = msg
  messageIsError.value = isError
  if (isError) return
  messageTimer = setTimeout(() => {
    if (message.value !== msg) return
    message.value = ''
    messageIsError.value = false
  }, MESSAGE_TIMEOUT_MS)
}

const dismissMessage = () => {
  if (!messageIsError.value) return
  clearTimeout(messageTimer)
  messageTimer = null
  message.value = ''
  messageIsError.value = false
}

const fetchList = async ({ notify = false } = {}) => {
  const requestVersion = ++listRequestVersion
  const isCurrentSession = captureAuthSession()
  const isCurrentRequest = () => requestVersion === listRequestVersion && isCurrentSession()
  if (DEMO_MODE) return list.value
  if (!currentUser.value) {
    list.value = []
    return list.value
  }
  listLoading.value = true
  listError.value = ''
  try {
    // 带时间戳绕开浏览器缓存，避免删除/新增之后列表还是旧的。
    const res = await apiRequest(`/media/list?_t=${Date.now()}`)
    if (res.status === 401) return null
    if (!res.ok) throw new Error('加载视频列表失败')
    const media = await res.json()
    if (!isCurrentRequest()) return null
    list.value = media
  } catch (error) {
    if (!isCurrentRequest()) return null
    console.error(error)
    listError.value = '视频资料库加载失败，请稍后重试'
    if (notify) showMsg('视频资料库加载失败，请稍后刷新', true)
    return null
  } finally {
    if (isCurrentRequest()) listLoading.value = false
  }
  return list.value
}

const mediaStatusClass = status => ['COMPLETED', 'PROCESSING', 'FAILED'].includes(status)
  ? status.toLowerCase()
  : 'unknown'
const mediaStatusLabel = status => ({
  COMPLETED: 'READY',
  PROCESSING: 'PROCESSING',
  FAILED: 'FAILED'
})[status] || 'PENDING'

const {
  sidebar,
  goalPresets,
  analysisModes,
  traceStages,
  renderedMarkdown,
  renderedQuickAnswer,
  transcribe,
  closeSidebar,
  openAgent,
  openVideo,
  submitAgent,
  stopResearch,
  submitQuickQuestion,
  stopQuickQuestion,
  startNewAnalysis,
  showDemoResult,
  submitFollowUp,
  searchEvidence,
  sendFeedback,
  retryPlayback,
  handlePlaybackError,
  resetWorkspace,
  discardMediaWorkspace,
  formatPercent
} = useAnalysisWorkspace({
  demoMode: DEMO_MODE,
  taskStreams,
  showMessage: showMsg,
  refreshMediaList: fetchList,
  findMediaItem: id => list.value.find(item => item.id === id),
  onResearchCompleted: () => refreshNotifications(),
  onAnswerAppended: () => scrollToLatestAnswer()
})

const playbackItem = computed(() => list.value.find(item => item.id === sidebar.value.mediaId))
watch(() => [sidebar.value.mediaId, sidebar.value.playbackUrl, sidebar.value.visible], () => { videoDurationMs.value = null }, {flush:'sync'})

/** 追问的答案追加在长文末尾，主动滚过去，否则用户会以为“点了没反应”。 */
const scrollToLatestAnswer = async () => {
  await nextTick()
  const container = sidebarBody.value?.querySelector('.markdown-content')
  if (!container) return
  const headings = container.querySelectorAll('h2, h3')
  const anchor = headings.length ? headings[headings.length - 1] : container.lastElementChild
  anchor?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

const seekVideo = seconds => {
  if (!Number.isFinite(seconds)) return
  const player = videoPlayer.value
  if (!player) {
    if (sidebar.value.playbackError) {
      showMsg('原视频加载失败，无法跳转，可先点“重新加载”', true)
    } else if (sidebar.value.playbackLoading) {
      showMsg('原视频还在载入，稍等一下再点这个时间戳')
    } else {
      showMsg('这个视频暂时没有可播放的原片，无法跳转', true)
    }
    return
  }
  if (player.readyState === 0) {
    player.addEventListener('loadedmetadata', () => seekVideo(seconds), { once: true })
    return
  }
  const duration = player.duration
  const maxTime = Number.isFinite(duration) ? Math.max(0, duration - 0.1) : Number.MAX_SAFE_INTEGER
  player.currentTime = Math.min(Math.max(0, seconds), maxTime)
  player.play().catch(() => {})
  player.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
}

const seekEvidence = event => {
  const link = event.target.closest('a[href^="#video-t="]')
  if (!link) return
  event.preventDefault()
  seekVideo(Number(link.getAttribute('href').split('=')[1]))
}

const seekToEvidence = timestampMs => seekVideo(Number(timestampMs) / 1000)
const formatEvidenceTime = timestampMs => {
  const seconds = Math.max(0, Math.floor(Number(timestampMs) / 1000))
  const hours = Math.floor(seconds / 3600)
  const minutes = Math.floor((seconds % 3600) / 60)
  const time = `${String(minutes).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`
  return hours ? `${String(hours).padStart(2, '0')}:${time}` : time
}

/** Clipboard API 在非 HTTPS 环境不可用，这里保留一条降级路径，避免“复制失败”变成死路。 */
const copyToClipboard = async text => {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    // 继续走下面的降级方案。
  }
  try {
    const scratch = document.createElement('textarea')
    scratch.value = text
    scratch.setAttribute('readonly', '')
    scratch.style.position = 'fixed'
    scratch.style.top = '0'
    scratch.style.opacity = '0'
    document.body.appendChild(scratch)
    scratch.select()
    const copied = document.execCommand('copy')
    document.body.removeChild(scratch)
    return copied
  } catch {
    return false
  }
}

const copyResult = async () => {
  const content = sidebar.value.type === 'ai' ? readableEvidenceMarkdown(sidebar.value.content) : sidebar.value.content
  if (!content) {
    showMsg('还没有可复制的内容', true)
    return
  }
  const label = sidebar.value.type === 'ai' ? '分析结果' : '转写全文'
  if (await copyToClipboard(content)) showMsg(`${label}已复制`)
  else showMsg('复制失败，请手动选中内容后复制', true)
}

const resultFileBaseName = () => {
  const title = sidebar.value.title || ''
  const raw = title.split(' · ').slice(1).join(' · ') || title
  const cleaned = raw.replace(/\.[^/.]+$/, '').replace(/[\\/:*?"<>|]/g, '_').trim()
  return cleaned || (sidebar.value.type === 'ai' ? 'analysis' : 'transcript')
}

const downloadResult = () => {
  const content = sidebar.value.type === 'ai' ? readableEvidenceMarkdown(sidebar.value.content) : sidebar.value.content
  if (!content) {
    showMsg('还没有可导出的内容', true)
    return
  }
  const isMarkdown = sidebar.value.type === 'ai'
  const blob = new Blob([content], {
    type: isMarkdown ? 'text/markdown;charset=utf-8' : 'text/plain;charset=utf-8'
  })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `${resultFileBaseName()}.${isMarkdown ? 'md' : 'txt'}`
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  // 立刻 revoke 在部分浏览器会导致下载拿不到内容，延后一拍更稳。
  setTimeout(() => URL.revokeObjectURL(url), 0)
  showMsg(`已导出 ${link.download}`)
}

const deleteItem = async (item) => {
  if (DEMO_MODE) {
    list.value = list.value.filter(i => i.id !== item.id)
    discardMediaWorkspace(item.id)
    showMsg('演示任务已移除')
    return
  }
  if (deletingId.value) return
  const runningTask = activeTaskOf(item.id)
  const warning = runningTask
    ? '\n\n注意：该视频还有任务正在后台执行，删除后这次的结果会丢失。'
    : ''
  if (!confirm(`确认要永久删除 "${item.filename}" 吗？${warning}`)) return
  deletingId.value = item.id
  const isCurrentSession = captureAuthSession()
  try {
    const res = await apiRequest(`/media/delete?id=${item.id}`, { method: 'DELETE' })
    const text = await res.text()
    if (!isCurrentSession()) return
    if (res.ok) {
      listRequestVersion += 1
      listLoading.value = false
      showMsg(`已删除 ${item.filename}`)
      list.value = list.value.filter(i => i.id !== item.id)
      discardMediaWorkspace(item.id)
    } else {
      showMsg('❌ ' + text, true)
    }
  } catch (e) {
    if (!isCurrentSession()) return
    showMsg('❌ 删除请求失败', true)
  } finally {
    if (isCurrentSession()) deletingId.value = null
  }
}

const formatTime = (timeStr) => {
  if (!timeStr) return '--'
  const date = new Date(timeStr)
  if (Number.isNaN(date.getTime())) return '--'
  return `${date.getMonth() + 1}/${date.getDate()} ${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`
}

const downloadAudio = async (item) => {
  if (DEMO_MODE) {
    showMsg(`演示模式：${item.filename} 音频已准备`)
    return
  }
  let fileName = item.filename || 'audio.mp3';
  fileName = fileName.replace(/\.[^/.]+$/, "") + ".mp3";
  try {
    showMsg('正在转码并下载...')
    const res = await apiRequest(`/analysis/download?id=${item.id}`)
    // 失败时后端返回的是 JSON 信封，api.js 会把 message 解包给 text()，
    // 这里读出来向上抛，避免把“视频不存在 / 无权访问 / 转码失败”统一显示成同一句话。
    if (!res.ok) throw new Error((await res.text()) || '请稍后重试')
    const blob = await res.blob()
    const downloadUrl = window.URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = downloadUrl
    link.download = fileName
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    window.URL.revokeObjectURL(downloadUrl)
    showMsg('✅ 下载完成')
  } catch (e) {
    showMsg('音频下载失败：' + (e?.message || '请稍后重试'), true)
  }
}

const restoreFocus = element => {
  if (element?.isConnected && typeof element.focus === 'function') element.focus()
}

const openAuthModal = () => {
  if (showAuthModal.value) return
  focusBeforeAuth = document.activeElement
  showAuthModal.value = true
  authMessage.value = ''
  authForm.value = { username: '', password: '', nickname: '' }
}
const closeAuthModal = () => {
  authRequestVersion += 1
  authLoading.value = false
  showAuthModal.value = false
  restoreFocus(focusBeforeAuth)
  focusBeforeAuth = null
}
const closeActiveOverlay = () => {
  if (showAuthModal.value) closeAuthModal()
  else if (sidebar.value.visible) closeSidebar()
}
const handleKeydown = event => {
  if (event.key !== 'Escape') return
  if (notificationsOpen.value && !showAuthModal.value) {
    notificationsOpen.value = false
    return
  }
  closeActiveOverlay()
}

/** 弹窗内循环 Tab，键盘用户不会一路跳到被遮住的背景里。 */
const trapAuthFocus = event => {
  trapPanelFocus(event, authPanel.value)
}
const trapPanelFocus = (event, panel) => {
  if (event.key !== 'Tab' || !panel) return
  const focusable = [...panel.querySelectorAll('button, input, textarea, select, a[href], summary, [tabindex]:not([tabindex="-1"])')]
    .filter(element => !element.disabled && element.offsetParent !== null)
  if (!focusable.length) return
  const first = focusable[0]
  const last = focusable[focusable.length - 1]
  const active = document.activeElement
  if (event.shiftKey && (active === first || active === panel || !panel.contains(active))) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && active === last) {
    event.preventDefault()
    first.focus()
  }
}

const switchAuthMode = ({ keepMessage = false } = {}) => {
  authMode.value = authMode.value === 'login' ? 'register' : 'login'
  if (!keepMessage) authMessage.value = ''
}
const handleAuth = async () => {
  if (authLoading.value) return
  if (!authForm.value.username || !authForm.value.password) {
    authMessage.value = '请输入完整的账号和密码'
    authError.value = true
    return
  }
  authLoading.value = true
  authMessage.value = ''
  const requestVersion = ++authRequestVersion
  const mode = authMode.value
  const endpoint = mode === 'login' ? '/user/login' : '/user/register'
  try {
    const res = await apiRequest(endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(authForm.value)
    })
    if (requestVersion !== authRequestVersion) return
    if (!res.ok) {
      const message = await res.text()
      if (requestVersion !== authRequestVersion) return
      authMessage.value = message || `请求失败（HTTP ${res.status}）`
      authError.value = true
      return
    }
    const data = await res.json().catch(() => null)
    if (requestVersion !== authRequestVersion) return
    if (!data?.userInfo) {
      authMessage.value = '服务端返回异常，请稍后重试'
      authError.value = true
      return
    }
    if (mode === 'login') {
      setAuthToken(data.token)
      currentUser.value = data.userInfo
      localStorage.setItem('user', JSON.stringify(data.userInfo))
      closeAuthModal()
      showMsg(`欢迎回来，${data.userInfo.nickname}`)
      fetchList({ notify: true })
    } else {
      authMessage.value = '注册成功，账号密码已保留，直接点“立即登录”即可'
      authError.value = false
      switchAuthMode({ keepMessage: true })
    }
  } catch (e) {
    if (requestVersion !== authRequestVersion) return
    console.error(e)
    authMessage.value = e?.message || '网络连接错误'
    authError.value = true
  } finally {
    if (requestVersion === authRequestVersion) authLoading.value = false
  }
}
/** 退出与登录失效走同一套清理，避免两处漏掉不同的字段。 */
const resetSessionState = () => {
  uploadRequestVersion += 1
  listRequestVersion += 1
  authRequestVersion += 1
  authLoading.value = false
  deletingId.value = null
  listLoading.value = false
  listError.value = ''
  uploadAbort.value?.abort()
  uploadAbort.value = null
  taskStreams.stopAll()
  resetWorkspace()
  notificationVersion += 1
  notificationsOpen.value = false
  notificationItems.value = []
  historyTarget.value = null
  clearInterval(notificationTimer)
  currentUser.value = null
  showHistory.value = false
  dashboardView.value = 'home'
  activeDashboardNav.value = 'home'
  list.value = []
  searchQuery.value = ''
  videoUrl.value = ''
  file.value = null
  resumableFile.value = null
  resumableChunks.value = { done: 0, total: 0 }
  uploading.value = false
  localStorage.removeItem('user')
}

const logout = () => {
  if (hasAuthToken()) {
    apiRequest('/user/logout', { method: 'POST' }).catch(() => {})
  }
  resetSessionState()
  clearAuthToken()
  showMsg('已退出系统')
}

const handleAuthExpired = () => {
  resetSessionState()
  showMsg('登录状态已失效，请重新登录', true)
  openAuthModal()
}

const handleNotificationVisibility = () => {
  if (!document.hidden && currentUser.value) refreshNotifications()
}

const handleOnline = () => {
  showMsg('网络已恢复，正在同步最新状态')
  if (currentUser.value) { fetchList(); refreshNotifications() }
}

const handleOffline = () => {
  showMsg('网络已断开：上传会自动重试，后台任务会在恢复后继续', true)
}

// 上传中误关标签页会白丢已传分片，这里让浏览器先问一句。
const handleBeforeUnload = event => {
  if (!uploading.value) return
  event.preventDefault()
  event.returnValue = ''
}

// 打开弹层时挂上标记类，锁背景滚动的规则只在窄屏生效（见样式里的说明）。
const overlayOpen = computed(() => sidebar.value.visible || showAuthModal.value)
watch(overlayOpen, open => {
  document.body.classList.toggle('overlay-open', open)
})

watch(() => sidebar.value.visible, async visible => {
  if (visible) {
    notificationsOpen.value = false
    focusBeforeSidebar = document.activeElement
    await nextTick()
    sidebarPanel.value?.focus()
    return
  }
  restoreFocus(focusBeforeSidebar)
  focusBeforeSidebar = null
})

// 长任务给一个时间锚点，用户才不会怀疑是不是卡死了。
watch(() => sidebar.value.loading, loading => {
  clearInterval(elapsedTimer)
  elapsedTimer = null
  elapsedSeconds.value = 0
  if (!loading) return
  const startedAt = Date.now()
  elapsedTimer = setInterval(() => {
    elapsedSeconds.value = Math.floor((Date.now() - startedAt) / 1000)
  }, 1000)
})

onMounted(() => {
  window.addEventListener('auth-expired', handleAuthExpired)
  window.addEventListener('keydown', handleKeydown)
  document.addEventListener('visibilitychange', handleNotificationVisibility)
  window.addEventListener('online', handleOnline)
  window.addEventListener('offline', handleOffline)
  window.addEventListener('beforeunload', handleBeforeUnload)
  if (DEMO_MODE) {
    currentUser.value = { id: 1, nickname: 'Agent Demo' }
    list.value = [DEMO_ITEM]
    openAgent(DEMO_ITEM)
    showDemoResult()
    return
  }
  const savedUser = localStorage.getItem('user')
  if (savedUser && hasAuthToken()) {
    try {
      currentUser.value = JSON.parse(savedUser)
    } catch(e) {}
  }
  fetchList({ notify: Boolean(currentUser.value) })
})
onUnmounted(() => {
  notificationVersion += 1
  clearInterval(notificationTimer)
  uploadRequestVersion += 1
  listRequestVersion += 1
  authRequestVersion += 1
  resetWorkspace()
  window.removeEventListener('auth-expired', handleAuthExpired)
  window.removeEventListener('keydown', handleKeydown)
  document.removeEventListener('visibilitychange', handleNotificationVisibility)
  window.removeEventListener('online', handleOnline)
  window.removeEventListener('offline', handleOffline)
  window.removeEventListener('beforeunload', handleBeforeUnload)
  clearTimeout(messageTimer)
  clearInterval(elapsedTimer)
  uploadAbort.value?.abort()
  document.body.classList.remove('overlay-open')
  taskStreams.stopAll()
})
</script>

<style>
/* 字体已改为 index.html 里的非阻塞 <link> 加载，此处不再用 @import 阻塞首屏 CSSOM */

:root { --shadow-float: 0 8px 24px rgba(0,0,0,.08); --shadow-glow-lime: none; }

* { box-sizing: border-box; margin: 0; padding: 0; }

html, body, #app {
  margin: 0 !important; padding: 0 !important; width: 100vw !important;
  max-width: 100vw !important; min-height: 100vh !important;
  overflow-x: hidden; background-color: var(--bg-deep);
}


.app-stage { position: relative; z-index: 1; width: 100%; min-height: 100vh; color: var(--text-main); font-family: 'Space Grotesk', 'Noto Sans SC', monospace; }

.ambient-noise { position: fixed; top: 0; left: 0; width: 100%; height: 100%; background-image: url("data:image/svg+xml,%3Csvg viewBox='0 0 200 200' xmlns='http://www.w3.org/2000/svg'%3E%3Cfilter id='noiseFilter'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.65' numOctaves='3' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23noiseFilter)' opacity='0.05'/%3E%3C/svg%3E"); pointer-events: none; z-index: -1; }
.ambient-glow { position: fixed; top: -20%; left: 20%; width: 60vw; height: 60vh; background: radial-gradient(circle, rgba(38, 38, 38, 0.08) 0%, rgba(250, 250, 250, 0) 70%); pointer-events: none; z-index: -2; }

/* 导航 */
.navbar { position: sticky; top: 0; z-index: 100; width: 100%; padding: 1.2rem 0; background: rgba(250, 250, 250, 0.85); backdrop-filter: blur(12px); border-bottom: 1px solid var(--border-tech); }
.nav-content { max-width: 1400px; margin: 0 auto; padding: 0 2rem; display: flex; justify-content: space-between; align-items: center; }
.brand { display: flex; align-items: center; flex-shrink: 0; }
.brand-video {
  display: inline-flex; align-items: baseline; white-space: nowrap;
  font-family: 'Space Grotesk', 'Segoe UI', sans-serif;
  font-size: 1.65rem; line-height: 1.1; letter-spacing: -0.055em;
  font-kerning: normal; -webkit-font-smoothing: antialiased;
}
.brand-name { color: #171717; font-weight: 700; }
.brand-separator { color: var(--accent-lime); font-weight: 500; margin: 0 0.045em; }
.brand-harness { color: #525252; font-weight: 500; letter-spacing: -0.045em; }

.nav-controls { display: flex; align-items: center; gap: 15px; flex-wrap: wrap; }
@media (max-width: 600px) {
  .nav-content { flex-wrap: wrap; gap: 14px; }
  .nav-controls { width: 100%; justify-content: space-between; gap: 10px; }
}
.auth-btn { background: transparent; border: 1px solid var(--border-tech); color: var(--accent-lime); padding: 6px 16px; border-radius: 4px; font-family: 'Noto Sans SC', sans-serif; font-weight: 700; cursor: pointer; display: flex; align-items: center; gap: 8px; transition: all 0.3s; font-size: 0.85rem; }
.auth-btn:hover { background: rgba(38, 38, 38, 0.1); border-color: var(--accent-lime); box-shadow: 0 0 10px rgba(38, 38, 38, 0.12); }
.user-profile { display: flex; align-items: center; gap: 10px; min-width: 0; font-family: monospace; font-size: 0.9rem; color: var(--text-main); }
.user-name { color: var(--text-main); max-width: 200px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.user-avatar { display: inline-flex; align-items: center; justify-content: center; width: 32px; height: 32px; border-radius: 999px; background: linear-gradient(135deg, #eef2ff, #e0e7ff); border: 1px solid rgba(129, 140, 248, 0.22); color: #4f46e5; font-size: 0.82rem; font-weight: 700; box-shadow: 0 8px 18px rgba(79, 70, 229, 0.08); }
.history-nav-btn { min-height: 42px; border-radius: 8px; }
.logout-btn { background: none; border: none; color: var(--text-sub); cursor: pointer; padding: 4px; display: flex; align-items: center; flex-shrink: 0; transition: color 0.3s; }
.logout-btn:hover { color: #b91c1c; }
.logout-btn:focus-visible,.history-nav-btn:focus-visible { outline: 2px solid var(--accent-lime); outline-offset: 3px; }

/* Hero */
.main-container { max-width: 1200px; margin: 0 auto; padding: 4rem 2rem; }
.hero-section { text-align: center; margin-bottom: 6rem; animation: slideUpFade 0.8s forwards; }
.slogan-main { font-family: 'Syncopate', sans-serif; font-size: clamp(2.5rem, 6vw, 4.5rem); font-weight: 700; margin-bottom: 0.5rem; text-shadow: 0 0 20px rgba(38, 38, 38, 0.12); }
.slogan-sub { font-size: 1.1rem; color: var(--text-sub); letter-spacing: 2px; margin-bottom: 3rem; }

/* === [START] 核心重构：Upload Wrapper (Physical Skew) === */
.upload-wrapper { max-width: 800px; margin: 0 auto; perspective: 1000px; opacity: 0; animation: slideUpFade 0.8s 0.2s forwards; }

.upload-magnet {
  position: relative; height: 300px;
  background: var(--bg-card);
  border-radius: 16px;
  box-shadow: var(--shadow-float);
  border: 2px solid var(--border-tech);
  overflow: hidden; /* 必须隐藏溢出 */
  transition: all 0.3s;
}
.upload-magnet:hover { border-color: var(--accent-lime); box-shadow: var(--shadow-glow-lime); transform: translateY(-5px); }

/* 容器布局 */
.split-container {
  display: flex; height: 100%; width: 100%;
  position: relative; overflow: hidden;
}

/* 左右面板 (物理倾斜) */
.skew-pane {
  flex: 1; height: 100%; position: relative; cursor: pointer;
  background: rgba(250, 250, 250, 0.5); /* 默认深色底 */
  transition: all 0.4s ease;
  display: flex; align-items: center; justify-content: center;
  z-index: 1;
  /* 核心：直接对容器进行 skew，而不是 clip-path */
  transform: skewX(-10deg);
}

/* 增加左右面板的宽度，确保覆盖边缘 */
.pane-local { margin-left: -20px; padding-right: 20px; border-right: 2px solid var(--accent-lime); }
.pane-url { margin-right: -20px; padding-left: 20px; }

/* 鼠标悬停逻辑：只改变背景色，不加外发光，防止穿模 */
.skew-pane:hover {
  background: rgba(38, 38, 38, 0.05); /* 极淡的绿色背景，限制在斜框内 */
  z-index: 10;
}

/* 中间缝隙 */
.split-gap { width: 4px; background: transparent; transform: skewX(-10deg); }

/* 内容回正 */
.pane-content {
  /* 必须反向 skew 回来，否则文字是斜的 */
  transform: skewX(10deg);
  display: flex; flex-direction: column; align-items: center;
  z-index: 2; transition: transform 0.3s;
}
.skew-pane:hover .pane-content { transform: skewX(10deg) scale(1.05); }

/* 互斥变暗 */
.split-container:has(.skew-pane:hover) .skew-pane:not(:hover) { opacity: 0.3; filter: grayscale(1); }

.magnet-icon { color: var(--accent-lime); margin-bottom: 1rem; filter: drop-shadow(0 0 5px var(--accent-lime)); }
.magnet-title { font-size: 1.4rem; font-weight: 700; letter-spacing: 1px; margin-bottom: 5px; font-family: 'Dela Gothic One', sans-serif; }
.magnet-desc { font-size: 0.8rem; color: var(--text-sub); font-family: monospace; }

/* URL 输入框 (需回正) */
.url-input-box {
  display: flex; margin-top: 15px; border-bottom: 2px solid var(--border-tech);
  transition: all 0.3s; position: relative; z-index: 30;
}
.skew-pane:hover .url-input-box { border-color: var(--accent-lime); }
.url-input-box input {
  background: transparent; border: none; outline: none; color: var(--text-main);
  font-family: monospace; padding: 8px 5px; width: 180px; font-size: 0.9rem;
}
.url-go-btn {
  background: transparent; border: none; color: var(--accent-lime); cursor: pointer;
  padding: 0 8px; opacity: 0.7; transition: all 0.3s;
}
.url-go-btn:hover { opacity: 1; transform: translateX(3px); }

/* 处理中状态 */
.magnet-content.busy {
  height: 100%; width: 100%; display: flex; flex-direction: column; align-items: center; justify-content: center;
  background: var(--bg-card); position: relative; z-index: 50;
}
.busy-text { margin-top: 15px; color: var(--accent-lime); font-family: monospace; animation: pulse-lime 2s infinite; }
.busy-file { max-width: 80%; margin-top: 8px; color: var(--text-sub); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.upload-progress { width: min(320px, 72%); height: 4px; margin-top: 20px; background: var(--border-tech); overflow: hidden; }
.upload-progress span { display: block; height: 100%; background: var(--accent-lime); transition: width 0.25s ease; }
.busy-stat { max-width: 82%; margin-top: 10px; color: var(--text-sub); font-family: monospace; font-size: 0.78rem; text-align: center; }
.busy-warning { max-width: 82%; margin-top: 8px; color: #b91c1c; font-family: monospace; font-size: 0.78rem; text-align: center; }
.busy-actions { margin-top: 16px; }
.busy-actions button { border: 1px solid var(--border-tech); border-radius: 4px; background: transparent; color: var(--text-sub); padding: 7px 14px; font-size: 0.8rem; cursor: pointer; transition: all 0.3s; }
.busy-actions button:hover { border-color: #b91c1c; color: #b91c1c; }
/* === [END] 重构结束 === */

.upload-resume {
  margin-top: 16px; display: flex; flex-wrap: wrap; align-items: center; justify-content: center; gap: 10px;
  padding: 12px 16px; background: var(--bg-card); border: 1px solid var(--border-tech);
  border-left: 2px solid var(--accent-lime); color: var(--text-sub); font-size: 0.85rem; text-align: left;
}
.upload-resume button { border: 1px solid var(--border-tech); border-radius: 4px; background: transparent; color: var(--accent-lime); padding: 6px 12px; cursor: pointer; }
.upload-resume button:hover { border-color: var(--accent-lime); background: rgba(38, 38, 38, 0.08); }

.notification-bar { margin-top: 2rem; display: inline-block; background: var(--accent-lime); color: var(--text-inverse); padding: 10px 24px; font-weight: 700; border-radius: 4px; clip-path: polygon(5% 0%, 100% 0%, 95% 100%, 0% 100%); }
.notification-bar.error { background: #b91c1c; color: #fff; cursor: pointer; }

.quantum-loader { width: 50px; height: 50px; border: 4px solid var(--border-tech); border-top-color: var(--accent-lime); border-radius: 50%; animation: spin 0.8s linear infinite; margin-bottom: 1rem; box-shadow: 0 0 10px var(--accent-lime); }
.quantum-loader.small { width: 30px; height: 30px; margin: 0 auto; }

/* Workspace */
.workspace-section { opacity: 0; animation: slideUpFade 0.8s 0.4s forwards; }
.section-header { display: flex; align-items: center; justify-content: space-between; gap: 20px; margin-bottom: 2rem; border-bottom: 2px solid var(--border-tech); padding-bottom: 12px; }
.library-title { display: flex; align-items: center; gap: 12px; }
.section-header h3 { font-size: 1.5rem; font-weight: 700; }
.count-chip { background: var(--border-tech); padding: 4px 10px; border-radius: 4px; font-size: 0.75rem; font-family: monospace; }
.library-search { width: min(320px, 42vw); display: flex; align-items: center; gap: 9px; padding: 8px 11px; border: 1px solid var(--border-tech); background: #f5f5f5; color: var(--text-sub); }
.library-search:focus-within { border-color: var(--accent-lime); color: var(--accent-lime); }
.library-search input { width: 100%; border: 0; outline: 0; background: transparent; color: var(--text-main); font: inherit; }
.library-empty { padding: 52px 20px; text-align: center; color: var(--text-sub); border: 1px dashed var(--border-tech); }
.library-empty button { margin-top: 12px; border: 0; background: transparent; color: var(--accent-lime); cursor: pointer; }
.card-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 20px; }
.project-card { background: var(--bg-card); border-radius: 12px; box-shadow: 0 2px 10px rgba(0,0,0,0.3); border: 1px solid var(--border-tech); overflow: hidden; transition: transform 0.2s; position: relative; }
.project-card:hover { transform: translateY(-2px); border-color: var(--accent-lime); }
.card-meta { display: flex; gap: 1.5rem; padding: 1.5rem; align-items: center; border-bottom: 1px solid var(--border-tech); background: rgba(250, 250, 250, 0.5); }
.meta-icon { width: 56px; height: 56px; background: rgba(38, 38, 38, 0.05); border: 1px solid var(--accent-lime); border-radius: 8px; display: flex; align-items: center; justify-content: center; color: var(--accent-lime); }
.filename-mask { font-size: 1.1rem; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 180px; }
.meta-tags { display: flex; gap: 12px; font-size: 0.85rem; font-family: monospace; margin-top: 5px; }
.time-tag { color: var(--text-sub); }
.status-indicator { font-weight: 600; padding: 2px 8px; border-radius: 4px; }
.status-indicator.completed { color: var(--accent-lime); border: 1px solid var(--accent-lime); background: rgba(38, 38, 38, 0.1); }
.status-indicator.processing { color: var(--accent-purple); border: 1px solid var(--accent-purple); animation: blink 1s infinite; }
.status-indicator.failed { color: #b91c1c; border: 1px solid #b91c1c; background: rgba(185, 28, 28, 0.08); }
.status-indicator.unknown { color: var(--text-sub); border: 1px solid var(--border-tech); }

.action-dock { display: grid; grid-template-columns: 1fr 1fr 1.5fr; gap: 12px; padding: 12px; background: rgba(250, 250, 250, 0.5); }
.dock-item { position: relative; border: 1px solid var(--border-tech); background: var(--bg-card); border-radius: 8px; padding: 16px; display: flex; align-items: center; justify-content: center; gap: 10px; cursor: pointer; transition: all 0.3s; color: var(--text-sub); font-family: monospace; overflow: hidden; }
.dock-item:hover:not(:disabled) { color: var(--accent-lime); border-color: var(--accent-lime); background: rgba(38, 38, 38, 0.05); }
.dock-item:disabled { opacity: 0.3; cursor: not-allowed; }
.dock-item.ai-core { border-color: var(--accent-purple); color: var(--accent-purple); }
.dock-item.ai-core .label-group { display: flex; flex-direction: column; align-items: flex-start; z-index: 1; }
.dock-item.ai-core .item-sub { font-size: 0.75rem; color: var(--accent-purple); opacity: 0.8; }
.dock-item.ai-core:hover:not(:disabled) { border-color: var(--accent-lime); color: var(--text-inverse); background: var(--accent-lime); }
.dock-item.ai-core:hover:not(:disabled) .item-sub { color: var(--text-inverse); }

/* Sidebar */
.sidebar-backdrop { position: fixed; top: 0; left: 0; width: 100%; height: 100%; background: rgba(0,0,0,0.6); backdrop-filter: blur(4px); z-index: 998; }
.sidebar-panel { position: fixed; top: 0; right: -920px; width: 880px; max-width: calc(100vw - 24px); height: 100%; background: var(--bg-card); border-left: 2px solid var(--accent-lime); z-index: 999; transition: right 0.4s cubic-bezier(0.19, 1, 0.22, 1); display: flex; flex-direction: column; box-shadow: -10px 0 40px rgba(0,0,0,0.8); }
.sidebar-panel.is-open { right: 0; }
.sidebar-header { padding: 20px 30px; border-bottom: 1px solid var(--border-tech); display: flex; justify-content: space-between; align-items: center; background: rgba(250, 250, 250, 0.9); }
.sidebar-title { font-size: 1.4rem; font-weight: 700; color: var(--text-main); display: flex; align-items: center; gap: 10px; }
.icon { color: var(--accent-lime); display: flex; align-items: center; }
.close-btn { width: 40px; height: 40px; background: none; border: none; color: var(--text-sub); cursor: pointer; transition: color 0.3s; font-size: 1.35rem; }
.close-btn:hover { color: var(--accent-lime); }
.sidebar-body { flex: 1; overflow-y: auto; padding: 30px; }
.loading-state { display: flex; flex-direction: column; align-items: center; justify-content: center; height: 100%; color: var(--text-sub); gap: 20px; }
.markdown-content, .text-content { line-height: 1.8; color: var(--text-main); font-size: 0.95rem; }
.text-content pre { white-space: pre-wrap; font-family: monospace; background: #f5f5f5; padding: 15px; border-radius: 8px; border: 1px solid var(--border-tech); color: #404040; }
.text-meta { margin-bottom: 10px; color: var(--text-sub); font-family: monospace; font-size: 0.8rem; }
.markdown-content h1, .markdown-content h2, .markdown-content h3 { color: var(--accent-lime); margin-top: 1.5em; margin-bottom: 0.5em; font-family: 'Space Grotesk', sans-serif; }
.markdown-content h1 { border-bottom: 1px solid var(--border-tech); padding-bottom: 10px; }
.markdown-content ul { padding-left: 20px; }
.markdown-content li { margin-bottom: 8px; color: #404040; }
.markdown-content strong { color: var(--accent-lime); font-weight: 700; }
.markdown-content p { margin-bottom: 1em; }
.markdown-content a[href^="#video-t="] { display: inline-block; padding: 1px 6px; border: 1px solid rgba(38, 38, 38, 0.12); color: var(--accent-lime); text-decoration: none; font-family: monospace; }
.markdown-content a[href^="#video-t="]:hover { background: var(--accent-lime); color: var(--text-inverse); }
.result-actions { display: flex; justify-content: flex-end; gap: 8px; margin-bottom: 18px; }
.result-actions button { border: 1px solid var(--border-tech); background: transparent; color: var(--text-sub); padding: 8px 10px; cursor: pointer; }
.result-actions button:hover:not(:disabled) { border-color: var(--accent-lime); color: var(--accent-lime); }
.result-actions button:disabled { opacity: 0.4; cursor: not-allowed; }

/* Agent workspace */
.video-evidence { margin: -30px -30px 28px; background: var(--ui-muted); border-bottom: 1px solid var(--border-tech); }
.video-evidence video { display: block; width: 100%; max-height: 420px; aspect-ratio: 16 / 9; background: #000; object-fit: contain; }
.video-evidence p, .video-evidence-loading { padding: 10px 30px; color: var(--text-sub); font-size: 0.8rem; }
.video-evidence-loading { min-height: 110px; display: grid; place-items: center; }
.video-evidence-error { min-height: 110px; padding: 18px 30px; display: flex; align-items: center; justify-content: center; gap: 12px; color: #b91c1c; }
.video-evidence-error button { border: 1px solid #b91c1c; background: transparent; color: #b91c1c; padding: 6px 10px; border-radius: 4px; cursor: pointer; }
.agent-composer { display: flex; flex-direction: column; gap: 18px; }
.agent-caption { color: var(--text-sub); line-height: 1.7; }
.inline-error { padding: 11px 12px; border-left: 2px solid #b91c1c; background: rgba(185, 28, 28, 0.08); color: #b91c1c; line-height: 1.5; }
.agent-composer textarea, .follow-up-box textarea {
  width: 100%; min-height: 130px; resize: vertical; background: #f5f5f5; color: var(--text-main);
  border: 1px solid var(--border-tech); border-radius: 6px; padding: 14px; line-height: 1.6; outline: none;
}
.agent-composer textarea:focus, .follow-up-box textarea:focus { border-color: var(--accent-lime); }
.field-counter { color: var(--text-sub); font-family: monospace; font-size: 0.76rem; text-align: right; }
.goal-presets { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; }
.goal-presets button, .feedback-row button {
  border: 1px solid var(--border-tech); border-radius: 4px; background: transparent; color: var(--text-sub);
  padding: 7px 10px; cursor: pointer;
}
.goal-presets button { min-height: 82px; padding: 12px; text-align: left; }
.goal-presets strong, .goal-presets span { display: block; }
.goal-presets strong { margin-bottom: 6px; color: var(--text-main); }
.goal-presets span { font-size: 0.76rem; line-height: 1.45; }
.goal-presets button:hover, .goal-presets button.active, .feedback-row button:hover, .feedback-row button.active {
  color: var(--accent-lime); border-color: var(--accent-lime); background: rgba(38, 38, 38, 0.08);
}
.goal-presets button:hover strong, .goal-presets button.active strong { color: var(--accent-lime); }
.agent-run-btn {
  border: 0; border-radius: 4px; padding: 13px 18px; background: var(--accent-lime); color: var(--text-inverse);
  font-weight: 700; cursor: pointer;
}
.agent-run-btn:disabled, .follow-up-box button:disabled { opacity: 0.4; cursor: not-allowed; }
.evidence-search { margin: 18px 0 24px; }
.evidence-search-form { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 8px; }
.evidence-search-form input {
  min-width: 0; border: 1px solid var(--border-tech); border-radius: 4px; background: #f5f5f5;
  color: var(--text-main); padding: 10px 12px; outline: none;
}
.evidence-search-form input:focus { border-color: var(--accent-lime); }
.evidence-search-form button, .evidence-search-results button {
  border: 1px solid var(--border-tech); border-radius: 4px; background: transparent;
  color: var(--text-sub); padding: 9px 11px; cursor: pointer;
}
.evidence-search-form button:hover, .evidence-search-results button:hover { border-color: var(--accent-lime); color: var(--accent-lime); }
.evidence-search-form button:disabled { opacity: 0.4; cursor: not-allowed; }
.evidence-search-error { margin-top: 8px; color: #b91c1c; font-size: 0.82rem; }
.evidence-search-results { display: grid; gap: 6px; margin-top: 8px; }
.evidence-search-results button { display: grid; grid-template-columns: 58px 70px minmax(0, 1fr); gap: 10px; text-align: left; }
.evidence-search-results strong { color: var(--accent-lime); }
.evidence-search-results small { color: var(--accent-purple); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.evidence-search-results span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.agent-running { display: flex; flex-direction: column; gap: 20px; }
.agent-running .loading-state { min-height: 210px; height: auto; }
.loading-state p { max-width: 34rem; text-align: center; }
.stream-offline { color: #b91c1c; font-family: monospace; font-size: 0.82rem; }
.loading-hint { color: var(--text-sub); font-size: 0.8rem; opacity: 0.85; }
.agent-inspector { margin-top: 28px; border-top: 1px solid var(--border-tech); padding-top: 16px; }
.agent-inspector summary { color: var(--text-sub); cursor: pointer; font-weight: 600; padding: 8px 0; }
.agent-inspector summary:hover { color: var(--accent-lime); }
.agent-inspector-content { padding-top: 14px; }
.agent-meta-block { margin-bottom: 18px; padding: 14px; background: #f5f5f5; border-left: 2px solid var(--accent-lime); }
.meta-label { display: block; color: var(--accent-lime); font-size: 0.78rem; font-weight: 700; margin-bottom: 10px; }
.agent-meta-block ol { padding-left: 20px; color: #404040; }
.agent-meta-block li { margin: 7px 0; }
.plan-editor { display: grid; gap: 8px; margin-top: 12px; }
.plan-editor-row { display: grid; grid-template-columns: minmax(0, 1fr) 34px; gap: 8px; }
.plan-editor input { min-width: 0; border: 1px solid var(--border-tech); background: #f5f5f5; color: var(--text-main); padding: 9px 10px; }
.plan-editor button, .plan-edit-trigger { border: 1px solid var(--border-tech); background: transparent; color: var(--text-sub); padding: 7px 10px; cursor: pointer; }
.plan-editor button:hover, .plan-edit-trigger:hover { color: var(--accent-lime); border-color: var(--accent-lime); }
.plan-editor-actions { display: flex; justify-content: flex-end; gap: 8px; }
.plan-edit-trigger { margin-top: 8px; }
.stage-list { display: flex; flex-wrap: wrap; gap: 8px; }
.stage-list span, .quality-row span {
  border: 1px solid var(--border-tech); border-radius: 4px; padding: 6px 8px; color: var(--text-sub); font-size: 0.78rem;
}
.quality-row { display: flex; flex-wrap: wrap; gap: 8px; }
.follow-up-box { display: grid; grid-template-columns: 1fr auto; gap: 10px; margin-top: 24px; }
.follow-up-box textarea { min-height: 76px; }
.follow-up-box button {
  align-self: stretch; min-width: 76px; border: 1px solid var(--accent-lime); border-radius: 4px;
  background: rgba(38, 38, 38, 0.08); color: var(--accent-lime); cursor: pointer;
}
.feedback-row { display: flex; align-items: center; gap: 8px; margin-top: 18px; color: var(--text-sub); font-size: 0.85rem; }

/* 登录框 */
.auth-backdrop { position: fixed; top: 0; left: 0; width: 100%; height: 100%; background: rgba(0,0,0,0.8); backdrop-filter: blur(5px); z-index: 2000; display: flex; justify-content: center; align-items: center; }
.auth-panel { width: 400px; max-width: 90vw; background: var(--bg-card); border: 1px solid var(--border-tech); border-top: 2px solid var(--accent-lime); box-shadow: 0 20px 50px rgba(0,0,0,0.8); display: flex; flex-direction: column; animation: slideUpFade 0.3s forwards; }
.auth-header { padding: 20px; border-bottom: 1px solid var(--border-tech); display: flex; justify-content: space-between; align-items: center; background: rgba(250, 250, 250, 0.9); }
.auth-title { font-family: 'Noto Sans SC', sans-serif; font-size: 1.2rem; color: var(--text-main); font-weight: 700; letter-spacing: 1px; }
.auth-body { padding: 30px; }
.input-group { margin-bottom: 20px; }
.input-group label { display: block; font-family: 'Noto Sans SC', monospace; color: var(--text-sub); font-size: 0.75rem; margin-bottom: 8px; letter-spacing: 1px; }
.input-group input { width: 100%; background: #f5f5f5; border: 1px solid var(--border-tech); padding: 12px; color: var(--text-main); font-family: monospace; font-size: 1rem; outline: none; transition: all 0.3s; }
.input-group input:focus { border-color: var(--accent-lime); box-shadow: 0 0 10px rgba(38, 38, 38, 0.12); }
.cyber-btn { width: 100%; background: var(--text-main); color: var(--bg-deep); border: none; padding: 12px; font-weight: 700; font-family: 'Noto Sans SC', sans-serif; cursor: pointer; transition: all 0.3s; clip-path: polygon(5% 0%, 100% 0%, 95% 100%, 0% 100%); margin-bottom: 20px; }
.cyber-btn:hover:not(:disabled) { background: var(--accent-lime); color: var(--text-inverse); box-shadow: 0 0 20px rgba(38, 38, 38, 0.12); }
.cyber-btn:disabled { opacity: 0.5; cursor: not-allowed; }
.auth-toggle { text-align: center; font-size: 0.85rem; font-family: 'Noto Sans SC', sans-serif; color: var(--text-sub); }
.toggle-link { background: none; border: none; color: var(--accent-lime); cursor: pointer; font-weight: 700; margin-left: 5px; text-decoration: underline; }
.toggle-link:hover { color: #171717; }
.auth-msg { margin-top: 15px; text-align: center; font-family: 'Noto Sans SC', monospace; font-size: 0.8rem; color: var(--accent-lime); }
.auth-msg.error { color: #b91c1c; }

/* 删除按钮 */
.delete-btn {
  position: absolute; top: 10px; right: 10px; background: transparent; border: none;
  width: 36px; height: 36px; color: #737373; cursor: pointer; opacity: 0; transition: color 0.2s ease, opacity 0.2s ease; z-index: 10;
}
.project-card:hover .delete-btn, .delete-btn:focus-visible { opacity: 1; }
.delete-btn:hover:not(:disabled) { color: #b91c1c; }
.delete-btn:disabled { cursor: progress; opacity: 0.5; }
.url-input-box input:disabled, .url-go-btn:disabled { opacity: 0.5; cursor: not-allowed; }

@media (max-width: 720px) {
  .navbar { padding: 0.8rem 0; }
  .nav-content { padding: 0 1rem; }
  .brand-video { font-size: clamp(1.05rem, 4.5vw, 1.25rem); }
  .auth-btn { padding: 6px 10px; }
  .main-container { padding: 2.5rem 1rem; }
  .hero-section { margin-bottom: 3rem; }
  .slogan-main { font-size: 2rem; }
  .slogan-sub { margin-bottom: 2rem; }
  .upload-magnet { height: auto; min-height: 420px; border-radius: 8px; }
  .split-container { flex-direction: column; }
  .skew-pane, .pane-local, .pane-url { min-height: 210px; margin: 0; padding: 0; transform: none; }
  .pane-local { border-right: 0; border-bottom: 1px solid var(--accent-lime); }
  .pane-content, .skew-pane:hover .pane-content { transform: none; }
  .split-gap { display: none; }
  .card-grid { grid-template-columns: 1fr; }
  .section-header { align-items: stretch; flex-direction: column; }
  .library-search { width: 100%; }
  .action-dock { grid-template-columns: 1fr; }
  .filename-mask { max-width: 55vw; }
  .sidebar-panel { width: 100%; max-width: 100vw; right: -100vw; }
  .sidebar-header { padding: 16px 18px; }
  .sidebar-title { font-size: 1rem; max-width: calc(100vw - 70px); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .sidebar-body { padding: 20px 16px; }
  .video-evidence { margin: -20px -16px 22px; }
  .video-evidence p, .video-evidence-loading { padding-left: 16px; padding-right: 16px; }
  .goal-presets { grid-template-columns: 1fr; }
  .goal-presets button { min-height: 68px; }
  .result-actions { justify-content: stretch; }
  .result-actions button { flex: 1; padding: 9px 4px; font-size: 0.76rem; }
  .evidence-search-form { grid-template-columns: 1fr; }
  .evidence-search-results button { grid-template-columns: 56px minmax(0, 1fr); }
  .evidence-search-results small { display: none; }
  .follow-up-box { grid-template-columns: 1fr; }
  .follow-up-box button { min-height: 44px; }
  .delete-btn { opacity: 1; }
  .upload-resume { flex-direction: column; align-items: stretch; text-align: center; }
  .upload-resume button { min-height: 40px; }
  .busy-stat, .busy-warning { max-width: 92%; }
  /*
    移动端侧栏铺满整屏，背景还能滚动会非常割裂，这里锁住。
    只在窄屏生效：移动端滚动条是浮层式的，隐藏溢出不会让内容横向跳动；
    桌面端滚动条占布局宽度，锁滚动会带来 15px 左右的位移，所以不动。
  */
  body.overlay-open { overflow: hidden; }
}

@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation-duration: 0.01ms !important; animation-iteration-count: 1 !important; scroll-behavior: auto !important; transition-duration: 0.01ms !important; }
}

@keyframes spin { to { transform: rotate(360deg); } }
@keyframes slideUpFade { from { opacity: 0; transform: translateY(40px); } to { opacity: 1; transform: translateY(0); } }
@keyframes pulse-lime { 0% { opacity: 0.5; box-shadow: 0 0 5px var(--accent-lime); } 100% { opacity: 1; box-shadow: 0 0 15px var(--accent-lime); } }
@keyframes blink { 50% { opacity: 0.5; } }

/* PIVideo workspace: restrained, full-width research surface. */
.sidebar-body:not(.workspace-body) .workspace-main { padding: 0; overflow: visible; }
.main-container { max-width: 1440px; padding-top: 2.5rem; }
.hero-section { text-align: left; margin-bottom: 3rem; }
.upload-wrapper { max-width: none; perspective: none; }
.upload-magnet { height: 230px; border-width: 1px; box-shadow: none; }
.upload-magnet:hover { transform: none; box-shadow: none; }
.skew-pane, .pane-content, .skew-pane:hover .pane-content { transform: none; }
.pane-local, .pane-url { margin: 0; padding: 0; }
.pane-local { border-right: 1px solid var(--border-tech); }
.split-container:has(.skew-pane:hover) .skew-pane:not(:hover) { opacity: 1; filter: none; }
.magnet-title { font-family: inherit; font-size: 1.1rem; }
.magnet-icon { filter: none; }
@media (max-width: 768px) { .upload-magnet { height: auto; min-height: 420px; } .main-container { padding: 2rem 1rem; } }


.ambient-noise, .ambient-glow { display: none; }
.slogan-main { font-family: 'Noto Sans SC', sans-serif; font-size: clamp(1.8rem, 3.5vw, 2.8rem); text-shadow: none; }
.workspace-panel { width: min(1500px, 100vw); max-width: 100vw; right: -100vw; border-left: 1px solid var(--border-tech); }
.workspace-body { display: grid; grid-template-columns: minmax(270px, 34%) minmax(0, 1fr); padding: 0; overflow: hidden; min-height: 0; }
.workspace-source, .workspace-main { min-width: 0; min-height: 0; overflow-y: auto; padding: 24px; }
.workspace-source { border-right: 1px solid var(--border-tech); background: var(--bg-deep); }
.workspace-source .video-evidence { margin: 0 0 18px; border: 1px solid var(--border-tech); border-radius: 10px; overflow: hidden; }
.workspace-source .video-evidence p { padding: 10px; }
.workspace-card { border: 1px solid var(--border-tech); border-radius: 10px; padding: 16px; margin-bottom: 14px; background: var(--bg-card); }
.workspace-card h3 { margin: 7px 0 10px; font-size: 1rem; }
.workspace-card p, .workspace-quick > p { font-size: .9rem; color: var(--text-sub); line-height: 1.7; margin-bottom: 8px; }
.workspace-card details { padding: 8px 0; font-size: .9rem; }
.workspace-card summary { cursor: pointer; }
.workspace-card details small { display: block; color: var(--text-sub); overflow-wrap: anywhere; font-size: .75rem; }
.workspace-kicker { color: var(--accent-lime); font-size: .75rem; letter-spacing: .04em; }
.workspace-tabs { display: flex; gap: 10px; border-bottom: 1px solid var(--border-tech); margin-bottom: 24px; padding-bottom: 12px; }
.workspace-tabs button, .workspace-suggestions button { background: transparent; color: var(--text-main); border: 1px solid var(--border-tech); border-radius: 8px; padding: 10px 14px; cursor: pointer; font: inherit; }
.workspace-tabs button[aria-pressed="true"] { border-color: var(--accent-lime); color: var(--accent-lime); background: #eeeeee; }
.workspace-tabs small { color: var(--text-sub); margin-left: 6px; }
.workspace-quick h2 { font-size: 1.5rem; margin: 12px 0; }
.workspace-suggestions { display: flex; flex-wrap: wrap; gap: 8px; margin: 20px 0; }
.workspace-question { display: grid; gap: 12px; margin-bottom: 22px; }
.workspace-question textarea { width: 100%; min-height: 130px; resize: vertical; background: var(--bg-deep); color: var(--text-main); border: 1px solid var(--border-tech); border-radius: 10px; padding: 14px; font: inherit; }
.workspace-question textarea:focus { outline: 1px solid var(--accent-lime); }
.workspace-answer .markdown-content {
  line-height: 1.8;
  font-size: 0.95rem;
  overflow-wrap: anywhere;
  color: var(--text-main);
}

.workspace-answer .markdown-content p {
  white-space: normal;
  margin: 0 0 12px;
}

.workspace-answer .markdown-content strong {
  font-weight: 700;
  color: #171717;
}

.workspace-answer .markdown-content code {
  background: rgba(38, 38, 38, 0.1);
  color: #262626;
  padding: 2px 6px;
  border-radius: 4px;
  font-family: Consolas, monospace;
  font-size: 0.9em;
}

.workspace-answer .markdown-content ul,
.workspace-answer .markdown-content ol {
  padding-left: 24px;
  margin: 10px 0;
}

.workspace-answer .markdown-content li {
  margin-bottom: 6px;
}

.workspace-answer .markdown-content pre {
  background: #fafafa;
  padding: 14px;
  border-radius: 8px;
  overflow-x: auto;
}

.workspace-answer .markdown-content pre code {
  background: transparent;
  padding: 0;
}
.workspace-answer small { color: var(--text-sub); display: block; margin-top: 14px; }
.workspace-research { min-width: 0; }
@media (max-width: 900px) { .workspace-body { display: block; overflow-y: auto; } .workspace-source, .workspace-main { overflow: visible; padding: 16px; } .workspace-source { border-right: 0; border-bottom: 1px solid var(--border-tech); } .workspace-source .video-evidence video { max-height: 260px; } }

/* ======================================
   视频资料库 V2
   ====================================== */

.card-grid {
  grid-template-columns: repeat(
    auto-fill, minmax(min(100%, 320px), 1fr)
  );
  gap: 22px;
}

.project-card {
  background: #ffffff;
  border: 1px solid #e5e5e5;
  border-radius: 16px;
  box-shadow: none;
  transition: border-color 0.2s,
              transform 0.2s,
              box-shadow 0.2s;
}

.project-card:hover {
  border-color: #262626;
  transform: translateY(-3px);
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.2);
}

/* 视频基本信息 */

.project-card .card-meta {
  padding: 22px 20px;
  gap: 16px;
}

.project-card .meta-info {
  flex: 1;
  min-width: 0;
  padding-right: 18px;
}

.project-card .filename-mask {
  max-width: 100%;
  font-size: 1rem;
  font-weight: 600;
  line-height: 1.6;
}

.project-card .meta-tags {
  flex-wrap: wrap;
  gap: 8px;
}

.project-card .meta-icon {
  flex-shrink: 0;
  background: rgba(38, 38, 38, 0.08);
  border-color: rgba(38, 38, 38, 0.12);
  color: #262626;
}

/* 操作区域 */

.project-card .library-actions {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px 20px 20px;
  background: transparent;
  border-top: 1px solid #e5e5e5;
}

/* 核心操作：打开研究工作台 */

.library-actions .library-primary {
  display: flex;
  flex-direction: row;
  align-items: center;
  justify-content: center;
  gap: 10px;
  width: 100%;
  min-height: 52px;
  height: auto;
  padding: 12px 16px;
  background: var(--ui-primary);
  color: var(--ui-primary-text);
  border: 1px solid var(--ui-primary);
  border-radius: 9px;
  font-family: inherit;
  font-size: 0.95rem;
  font-weight: 700;
  white-space: nowrap;
  writing-mode: horizontal-tb;
  cursor: pointer;
  box-shadow: none;
}

.library-actions .library-primary:not(:disabled):hover {
  background: var(--ui-primary-hover);
  border-color: var(--ui-primary-hover);
  color: var(--ui-primary-text);
  transform: none;
}

.library-primary svg {
  flex-shrink: 0;
}

.library-arrow {
  margin-left: auto;
}

/* 次要操作：文字提取与音频下载 */

.library-secondary {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.library-secondary .dock-item {
  display: flex;
  flex-direction: row;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-width: 0;
  min-height: 40px;
  height: auto;
  padding: 10px 8px;
  color: #737373;
  background: transparent;
  border: 1px solid #e5e5e5;
  border-radius: 8px;
  font-family: inherit;
  font-size: 0.85rem;
  white-space: nowrap;
  writing-mode: horizontal-tb;
  cursor: pointer;
}

.library-secondary .dock-item svg {
  flex-shrink: 0;
}

.library-actions .dock-item span {
  white-space: nowrap;
  writing-mode: horizontal-tb;
}

.library-secondary .dock-item:not(:disabled):hover {
  color: #262626;
  background: rgba(38, 38, 38, 0.05);
  border-color: #262626;
  transform: none;
}

/* 禁用状态 */

.library-actions .dock-item:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

/* 键盘操作焦点 */

.library-actions button:focus-visible {
  outline: 2px solid #262626;
  outline-offset: 3px;
}

/* 窄屏适配 */

@media (max-width: 768px) {
  .card-grid {
    grid-template-columns: 1fr;
  }

  .project-card .library-actions {
    padding: 14px;
  }

  .project-card .card-meta {
    padding: 18px 14px;
  }
}

/* Light monochrome presentation; existing layout and event bindings are retained. */
.app-stage { font-family: var(--ui-font); }
.brand { gap: 10px; color: #171717; }
.brand-play { flex-shrink: 0; }
.brand-video { font-family: var(--ui-font); font-size: 1.35rem; letter-spacing: -.035em; align-items: center; }
.brand-separator { margin: 0 .35em; color: #737373; }
.brand-harness { letter-spacing: -.025em; }
.navbar { background: rgba(250,250,250,.96); padding: 1rem 0; }
.main-container { padding-top: 3rem; }
.slogan-main { font-family: var(--ui-font); font-size: clamp(1.65rem, 3vw, 2.4rem); letter-spacing: -.035em; line-height: 1.35; }
.slogan-sub { letter-spacing: normal; line-height: 1.8; margin: .75rem 0 2rem; font-size: 1rem; }
.hero-section, .upload-wrapper, .workspace-section { animation: none; opacity: 1; }
.upload-magnet { background: #fff; border-radius: 14px; }
.skew-pane { background: #fff; }
.skew-pane:hover { background: #f5f5f5; }
.split-gap, .border-glow { display: none; }
.magnet-icon svg { width: 32px; height: 32px; }
.magnet-desc, .url-input-box input, .user-profile, .meta-tags, .count-chip, .dock-item, .input-group input { font-family: var(--ui-font); }
.url-input-box { border: 1px solid #e5e5e5; border-radius: 8px; background: #f5f5f5; padding: 2px 8px; }
.auth-btn { border-radius: 8px; font-weight: 500; }
.auth-btn:hover, .input-group input:focus, .cyber-btn:hover:not(:disabled), .quantum-loader { box-shadow: none; }
.project-card, .project-card:hover { box-shadow: none; transform: none; }
.card-meta, .action-dock { background: #fff; }
.library-search { border-radius: 8px; }
.auth-panel { border-radius: 14px; overflow: hidden; box-shadow: 0 20px 50px rgba(0,0,0,.12); }
.auth-backdrop, .sidebar-backdrop { background: rgba(0,0,0,.35); }
.sidebar-panel { box-shadow: -10px 0 40px rgba(0,0,0,.12); }
.cyber-btn, .notification-bar { clip-path: none; border-radius: 8px; }
.status-indicator.processing, .busy-text { animation: none; }
.video-evidence { background: #f5f5f5; }
.video-evidence video { background: #000; }
@media (max-width: 768px) { .main-container { padding: 2rem 1rem; } .brand-video { font-size: 1.1rem; } .upload-magnet { min-height: 390px; } .pane-local { border-right: 0; border-bottom: 1px solid var(--border-tech); } }

/* Unified light theme: explicit surfaces for the library, dialogs and both Agent modes. */
.app-stage { color: var(--ui-text); background: var(--ui-bg); color-scheme: light; }
.project-card, .project-card .card-meta, .project-card .library-actions,
.sidebar-panel, .sidebar-header, .workspace-main, .workspace-card, .auth-panel {
  background: var(--ui-surface); color: var(--ui-text); border-color: var(--ui-border);
}
.workspace-panel { width: 100vw; max-width: 100vw; }
.workspace-body { flex: 1 1 auto; min-height: 0; background: var(--ui-surface); }
.workspace-source { background: var(--ui-bg); color: var(--ui-text); border-color: var(--ui-border); }
.workspace-source, .workspace-main { scrollbar-color: #d4d4d8 transparent; scrollbar-width: thin; }
.workspace-card { box-shadow: none; }
.sidebar-title, .workspace-quick h2, .workspace-card h3, .workspace-card summary { color: var(--ui-text); }
.workspace-kicker, .meta-label { color: var(--ui-secondary); font-weight: 600; }
.workspace-card p, .workspace-quick > p, .agent-caption { color: var(--ui-secondary); }
.workspace-tabs button, .workspace-suggestions button, .goal-presets button,
.result-actions button, .plan-editor button, .plan-edit-trigger, .feedback-row button,
.evidence-search-form button, .evidence-search-results button {
  background: var(--ui-surface); border: 1px solid var(--ui-border); color: var(--ui-text); border-radius: 8px;
}
.workspace-tabs button[aria-pressed="true"], .goal-presets button.active, .feedback-row button.active {
  background: var(--ui-primary-soft); border-color: var(--ui-primary); color: var(--ui-primary);
}
.workspace-tabs button[aria-pressed="true"] small, .goal-presets button.active strong { color: var(--ui-primary); }
.workspace-suggestions button:hover:not(:disabled), .workspace-tabs button:hover,
.result-actions button:hover:not(:disabled), .plan-editor button:hover:not(:disabled) {
  background: var(--ui-muted); border-color: #a1a1aa;
}
.workspace-question textarea, .agent-composer textarea, .follow-up-box textarea,
.evidence-search-form input, .plan-editor input, .input-group input {
  background: var(--ui-bg); color: var(--ui-text); border: 1px solid var(--ui-border); border-radius: 9px;
}
.workspace-question textarea:focus, .agent-composer textarea:focus, .follow-up-box textarea:focus,
.evidence-search-form input:focus, .plan-editor input:focus, .input-group input:focus {
  border-color: var(--ui-primary); outline: 2px solid var(--ui-primary-soft); outline-offset: 1px;
}
.library-actions .library-primary, .agent-run-btn, .follow-up-box button, .cyber-btn {
  background: var(--ui-primary); color: var(--ui-primary-text); border: 1px solid var(--ui-primary);
  border-radius: 9px; font-family: var(--ui-font); font-weight: 600;
}
.library-actions .library-primary:not(:disabled):hover, .agent-run-btn:not(:disabled):hover,
.follow-up-box button:not(:disabled):hover, .cyber-btn:not(:disabled):hover {
  background: var(--ui-primary-hover); border-color: var(--ui-primary-hover); color: var(--ui-primary-text); box-shadow: none;
}
.library-actions .library-primary:disabled, .agent-run-btn:disabled, .follow-up-box button:disabled, .cyber-btn:disabled {
  background: #e4e4e7; color: #71717a; border-color: #e4e4e7; opacity: 1; cursor: not-allowed;
}
.library-secondary .dock-item { background: var(--ui-surface); color: var(--ui-secondary); border-color: var(--ui-border); }
.status-indicator.completed { background: var(--ui-muted); color: var(--ui-secondary); border-color: #d4d4d8; }
.video-evidence { background: var(--ui-muted); border-color: var(--ui-border); }
.video-evidence video { background: #000; }
.video-evidence-error, .inline-error { background: var(--ui-danger-soft); color: var(--ui-danger); }
.video-evidence-error { padding: 16px; overflow-wrap: anywhere; }
.video-evidence-error button { flex-shrink: 0; border-radius: 7px; background: var(--ui-surface); }
.agent-meta-block, .workspace-answer .markdown-content pre, .text-content pre { background: var(--ui-muted); border-color: var(--ui-border); }
.markdown-content h1, .markdown-content h2, .markdown-content h3 { font-family: var(--ui-font); color: var(--ui-text); }
.markdown-content a[href^="#video-t="] { color: var(--ui-primary); background: var(--ui-primary-soft); border-color: #cbd8e8; border-radius: 4px; }
.markdown-content a[href^="#video-t="]:hover { background: var(--ui-primary); color: #fff; }
.close-btn:hover { background: var(--ui-muted); border-radius: 8px; }
.delete-btn { opacity: 1; }
@media (max-width: 900px) { .workspace-body { overflow-y: auto; } .workspace-source, .workspace-main { overflow: visible; } .workspace-tabs { flex-wrap: wrap; } }


/* V3: layered light theme */

.navbar { background: #fff; border-bottom: 1px solid var(--ui-divider); box-shadow: 0 2px 8px #253b5710; }
.main-container { padding-top: 2rem; }
.hero-section { margin-bottom: 2.25rem; }
.slogan-main { color: var(--ui-text); font-size: clamp(1.65rem, 2.7vw, 2.25rem); }
.slogan-sub { color: var(--ui-secondary); margin-bottom: 1.5rem; }
.upload-magnet, .upload-magnet:hover { height: 190px; border: 0; border-radius: 0; background: transparent; box-shadow: none; overflow: visible; }
.split-container { gap: 20px; overflow: visible; }
.skew-pane, .pane-local, .pane-url { border: 1px solid var(--ui-border); border-radius: 14px; background: #fff; box-shadow: var(--ui-shadow); }
.skew-pane:hover { background: #f7faff; border-color: var(--ui-primary); }
.magnet-icon { display: grid; place-items: center; width: 52px; height: 52px; border-radius: 12px; background: var(--ui-primary-soft); color: var(--ui-primary); margin-bottom: 10px; }
.url-input-box { background: var(--ui-muted); border: 1px solid var(--ui-border); }
.magnet-content.busy { border: 1px solid var(--ui-border); border-radius: 14px; box-shadow: var(--ui-shadow); }
.section-header { border-bottom: 1px solid var(--ui-divider); margin-bottom: 1.5rem; }
.library-search { background: #fff; border-color: var(--ui-border); }
.count-chip { background: var(--ui-primary-soft); color: var(--ui-primary); }
.project-card { border-color: var(--ui-border); box-shadow: var(--ui-shadow); }
.project-card:hover { border-color: var(--ui-primary); box-shadow: 0 5px 18px #253b5714; }
.project-card .meta-icon { background: var(--ui-primary-soft); color: var(--ui-primary); border-color: var(--ui-border); }
.project-card .library-actions { background: #f8fafc; border-top: 1px solid var(--ui-border); }
.library-secondary .dock-item { border-color: var(--ui-divider); }
.sidebar-header { background: #fff; border-bottom: 1px solid var(--ui-divider); box-shadow: 0 2px 8px #253b570b; z-index: 1; }
.workspace-source { background: var(--ui-panel); border-right: 1px solid var(--ui-divider); padding: 20px; }
.workspace-main { background: #f8fafc; padding: 24px; }
.workspace-card, .workspace-source .video-evidence { border-color: var(--ui-border); box-shadow: var(--ui-shadow); }
.workspace-card { background: #fff; }
.workspace-kicker { color: var(--ui-primary); }
.workspace-tabs { border-bottom: 1px solid var(--ui-divider); }
.workspace-tabs button[aria-pressed="true"] { background: var(--ui-primary); color: #fff; border-color: var(--ui-primary); }
.workspace-tabs button[aria-pressed="true"] small { color: #e3ebf5; }
.workspace-tabs button[aria-pressed="true"]:hover { background: var(--ui-primary-hover); color: #fff; }
.workspace-quick, .workspace-research { background: #fff; border: 1px solid var(--ui-border); border-radius: 14px; padding: 24px; box-shadow: var(--ui-shadow); }
.workspace-question textarea, .agent-composer textarea, .follow-up-box textarea { background: #f8fafc; border-color: var(--ui-divider); }
.workspace-suggestions button { background: var(--ui-muted); }
.agent-meta-block { border-left-color: var(--ui-primary); }
.library-actions .library-primary:disabled, .agent-run-btn:disabled, .follow-up-box button:disabled, .cyber-btn:disabled { background: #e0e6ee; border-color: #d2dbe6; color: #657489; }
@media (max-width: 900px) { .workspace-source { border-right: 0; border-bottom: 1px solid var(--ui-divider); } .workspace-main { padding: 16px; } .workspace-quick, .workspace-research { padding: 16px; } }
@media (max-width: 768px) { .upload-magnet, .upload-magnet:hover { height: auto; min-height: 0; } .split-container { gap: 12px; } .skew-pane { min-height: 175px; } .pane-local { border-bottom: 1px solid var(--ui-border); } }


/* V4: compact telemetry-inspired surfaces, with the original workflow retained. */
.app-stage { background: var(--ui-bg); }
.navbar { border-color: var(--ui-border); box-shadow: 0 1px 4px #18233408; }
.main-container { max-width: 1440px; padding: 22px 28px 40px; }
.hero-section { margin-bottom: 16px; }
.product-intro { background: #fff; border: 1px solid var(--ui-border); border-radius: 14px; padding: 22px 24px; box-shadow: var(--ui-shadow); margin-bottom: 16px; }
.slogan-main { font-size: clamp(1.45rem, 2.5vw, 2rem); margin: 0; line-height: 1.4; }
.slogan-sub { margin: 8px 0 0; font-size: .92rem; }
.upload-magnet, .upload-magnet:hover { height: 232px; }
.split-container { gap: 20px; }
.skew-pane, .pane-local, .pane-url { border: 1px solid var(--ui-border); border-radius: 16px; box-shadow: 0 10px 26px rgba(24, 35, 52, 0.08); }
.pane-local { background: linear-gradient(135deg, #f7f6ff 0%, #ffffff 72%); }
.pane-url { background: linear-gradient(135deg, #edf4fe 0%, #ffffff 72%); }
.skew-pane:hover { background: #f0f6ff; border-color: var(--ui-primary); box-shadow: 0 14px 30px rgba(40, 101, 189, 0.14); }
.pane-content { padding: 18px 20px; }
.magnet-icon { width: 56px; height: 56px; border-radius: 14px; margin-bottom: 14px; }
.magnet-icon svg { width: 30px; height: 30px; }
.magnet-title { font-size: 1.38rem; font-weight: 800; letter-spacing: -0.01em; margin-bottom: 8px; }
.magnet-desc { font-size: 0.96rem; color: #627185; }
.workspace-section { background: #fff; border: 1px solid var(--ui-border); border-radius: 14px; padding: 20px; box-shadow: var(--ui-shadow); }
.section-header { border-bottom: 1px solid var(--ui-border); margin-bottom: 16px; padding-bottom: 12px; }
.project-card { border-top: 3px solid var(--ui-primary); border-radius: 10px; }
.project-card:hover { box-shadow: 0 4px 14px #2865bd12; }
.project-card .library-actions { background: #f7f9fc; }
.status-indicator.completed { color: #187451; background: #e8f7ee; border-color: #b7dfc8; }
.workspace-body { background: var(--ui-bg); }
.workspace-source { background: var(--ui-panel); border-right: 1px solid var(--ui-divider); padding: 16px; }
.workspace-main { background: var(--ui-bg); padding: 18px; }
.workspace-card { border-radius: 12px; margin-bottom: 12px; }
.workspace-tabs { background: #fff; border: 1px solid var(--ui-border); padding: 10px; border-radius: 12px; margin-bottom: 14px; }
.workspace-tabs button[aria-pressed="true"] { background: var(--ui-primary-soft); color: var(--ui-primary); border-color: #8bafde; }
.workspace-tabs button[aria-pressed="true"] small { color: var(--ui-primary); }
.workspace-tabs button[aria-pressed="true"]:hover { background: #dceafd; color: var(--ui-primary); }
.workspace-quick, .workspace-research { padding: 20px; border-radius: 12px; }
.workspace-kicker { letter-spacing: .055em; }
.workspace-question textarea, .agent-composer textarea, .follow-up-box textarea { background: #f8fafc; border-color: var(--ui-divider); }
.workspace-source .video-evidence { background: #e6edf6; }
.library-actions .library-primary, .agent-run-btn, .follow-up-box button, .cyber-btn { box-shadow: 0 2px 4px #2865bd15; }
@media (max-width: 900px) { .workspace-source { border-right: 0; border-bottom: 1px solid var(--ui-divider); } }
@media (max-width: 768px) { .main-container { padding: 14px 12px 24px; } .product-intro, .workspace-section { padding: 16px; } .upload-magnet, .upload-magnet:hover { height: auto; } .skew-pane { min-height: 182px; } .pane-content { padding: 16px 14px; } .magnet-icon { width: 48px; height: 48px; margin-bottom: 10px; } .magnet-icon svg { width: 26px; height: 26px; } .magnet-title { font-size: 1.18rem; } .magnet-desc { font-size: .9rem; } .workspace-main, .workspace-source { padding: 12px; } .workspace-quick, .workspace-research { padding: 14px; } }


/* Approved reference: actual dashboard structure, not just recoloring. */
.app-stage { --ui-primary:#706bb6; --ui-primary-hover:#5c569e; --ui-primary-soft:#eeebfa; --ui-bg:#f0eff5; --ui-panel:#f0eff8; --ui-border:#e5e2ed; --ui-divider:#dcd8e8; --ui-text:#202238; --ui-secondary:#666778; --ui-muted:#f5f4f8; background:radial-gradient(ellipse at 78% 9%, #faf7fc 0,transparent 44%),linear-gradient(135deg,#efedf6,#f8f7fa 54%,#edecf4); padding:18px 18px 18px 112px; }
.product-rail { position:fixed; z-index:101; top:18px; bottom:18px; left:18px; width:74px; border-radius:24px; background:rgba(255,255,255,.73); display:flex; align-items:center; flex-direction:column; gap:12px; padding:18px 9px; }
.rail-button,.rail-logo { width:50px;height:50px;display:grid;place-items:center;border:0;border-radius:15px;background:transparent;color:#646579;cursor:pointer; }
.rail-logo { color:#706bb6;margin-bottom:12px; }.rail-button:hover,.rail-button.active {background:#e9e6f8;color:#5149a5;}
.navbar { position:relative; top:auto;background:transparent;border:0;box-shadow:none;backdrop-filter:none;padding:12px 0 16px; }
.nav-content { max-width:1440px;padding:0 22px; }.brand-video {font-size:1.45rem;}.brand {color:#23243b;}.brand-name {color:#23243b;}.brand-harness {color:#696977;}.user-avatar {background:#e7e3f7;color:#5f57a3;border:0;box-shadow:none;}.auth-btn {border-color:#e2deec;background:#ffffff80;border-radius:12px;}
.main-container {max-width:1440px;padding:0 20px 22px;}
.hero-section {position:relative;min-height:285px;display:flex;align-items:center;isolation:isolate;overflow:hidden;margin:0 0 14px;text-align:left;border-radius:25px;padding:30px 20px;}
.hero-section .product-intro {position:relative;z-index:1;background:none;border:none;box-shadow:none;padding:0;margin:0;width:57%;}.slogan-main {font-size:clamp(1.7rem,3.15vw,2.8rem);font-weight:750;line-height:1.35;letter-spacing:-.035em;}.slogan-sub {font-size:1rem;line-height:1.8;max-width:580px;margin:12px 0 23px;color:#666778;}.hero-art {position:absolute;right:-2%;top:0;width:51%;height:100%;object-fit:contain;mix-blend-mode:multiply;mask-image:radial-gradient(ellipse at center,#000 53%,transparent 79%);pointer-events:none;z-index:0;}.hero-launch {display:inline-flex;align-items:center;gap:12px;border:0;border-radius:15px;padding:14px 23px;background:linear-gradient(115deg,#817bc4,#6965ad);color:white;font-weight:600;cursor:pointer;box-shadow:0 5px 14px #6158a42b;}.hero-launch:hover {background:#5e58a5;}
.dashboard-grid {display:grid;grid-template-columns:minmax(0,1.04fr) minmax(0,1fr);gap:18px;align-items:start;}.dashboard-left,.dashboard-right {display:flex;flex-direction:column;gap:18px;min-width:0;}.dashboard-upload,.workspace-section,.research-preview,.skills-preview {background:rgba(255,255,255,.78);border:1px solid #ffffffd9;border-radius:24px;box-shadow:0 9px 30px #514a8210;min-width:0;padding:22px;}.dashboard-upload {padding:18px;}.dashboard-upload .upload-wrapper {width:100%;}.dashboard-upload .upload-magnet,.dashboard-upload .upload-magnet:hover {height:218px;min-height:0;}.dashboard-upload .split-container {gap:13px;}.dashboard-upload .skew-pane {border:1px solid #e9e5f0;border-radius:19px;box-shadow:none;min-width:0;}.dashboard-upload .pane-local {background:#f1eef9;}.dashboard-upload .pane-url {background:linear-gradient(135deg,#f7f3f8,#f3f1f5);}.dashboard-upload .skew-pane:hover {background:#eae5f8;border-color:#bbb2e1;}.dashboard-upload .pane-content {padding:12px 8px;width:100%;min-width:0;}.dashboard-upload .magnet-icon {width:50px;height:50px;background:transparent;color:#454362;margin-bottom:9px;}.dashboard-upload .magnet-icon svg {width:34px;height:34px;}.dashboard-upload .magnet-title {font-size:1.15rem;font-weight:650;letter-spacing:0;}.dashboard-upload .magnet-desc {font-size:.82rem;color:#777586;text-align:center;}.dashboard-upload .url-input-box {width:95%;max-width:240px;margin-top:10px;background:#ffffffb8;border-color:#ded9e9;}.dashboard-upload .url-input-box input {width:100%;min-width:0;font-size:.78rem;}.dashboard-upload .notification-bar {margin:12px 0 0;display:block;background:#eeebfa;color:#504788;}.dashboard-upload .notification-bar.error {background:#fff0f0;color:#a32035;}
.workspace-section {margin:0;scroll-margin-top:20px;}.section-header {padding-bottom:13px;margin-bottom:6px;border-color:#efedf3;gap:10px;flex-wrap:wrap;}.library-title h3 {font-size:1.18rem;}.count-chip {background:#efedf8;color:#6b65a5;}.library-search {max-width:100%;width:180px;}.library-search input {min-width:0;width:100%;}.card-grid {display:flex;flex-direction:column;gap:0;}.project-card,.project-card:hover {display:block;border:0;border-bottom:1px solid #eceaf1;border-radius:0;box-shadow:none;background:transparent;transform:none;}.project-card:last-child {border-bottom:0;}.project-card .card-meta {padding:14px 0 8px;gap:12px;background:transparent;}.project-card .meta-icon {width:86px;height:54px;background:linear-gradient(145deg,#e8e3f9,#dcdcf0);border:0;border-radius:10px;color:#7770b5;}.project-card .filename-mask {font-size:.93rem;}.project-card .library-actions {padding:4px 0 13px;border:0;background:transparent;display:flex;flex-direction:row;flex-wrap:wrap;gap:7px;align-items:center;}.library-actions .library-primary {width:auto;min-height:34px;padding:7px 10px;font-size:.78rem;font-weight:600;border-radius:9px;}.library-actions .library-primary svg {width:15px;height:15px;}.library-actions .library-secondary {display:flex;gap:6px;flex:1;}.library-secondary .dock-item {min-height:34px;padding:6px 8px;font-size:.75rem;border-color:#e4e0ec;border-radius:8px;white-space:nowrap;}.library-secondary .dock-item svg {width:14px;height:14px;}.delete-btn {right:0;top:12px;}.library-empty {margin:12px 0;padding:12px;}
.research-preview,.skills-preview {overflow:hidden;position:relative;isolation:isolate;}.research-preview h2,.skills-preview h2 {display:flex;align-items:center;gap:10px;font-size:1.25rem;font-weight:700;color:#23243b;}.research-preview h2 svg {color:#8178c8;}.skills-preview h2 svg {color:#569477;}.research-preview p,.skills-preview p {font-size:.88rem;line-height:1.7;color:#666778;margin:9px 0 18px;}.preview-tabs {display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:9px;}.preview-tabs button {padding:13px 5px;border-radius:14px;border:1px solid #ece8f3;color:#3f3b55;background:#faf9fc;cursor:pointer;font-size:.87rem;}.preview-tabs button:first-child {background:#e9e5f9;color:#5446a1;}.preview-tabs button:hover {background:#dfdaf5;}.workspace-art {display:block;width:100%;height:175px;object-fit:contain;object-position:center bottom;margin-top:16px;mix-blend-mode:multiply;mask-image:radial-gradient(ellipse at center,#000 55%,transparent 85%);}.skills-preview {background:radial-gradient(ellipse at 100% 100%,#dcece4 0,transparent 65%),#ffffffc9;}.skill-pills {display:flex;gap:8px;flex-wrap:wrap;}.skill-pills span {border-radius:18px;border:1px solid #e4e7e7;background:#ffffff90;padding:9px 11px;font-size:.77rem;color:#454b50;}.skills-preview details {margin-top:13px;font-size:.8rem;color:#626d69;}.skills-preview summary {cursor:pointer;}.skills-preview details p {margin:7px 0 0;}
.workspace-source {background:#efedf6;}.workspace-main {background:#f7f6fa;}.workspace-card,.workspace-quick,.workspace-research,.workspace-tabs {border-radius:18px;border-color:#e2deed;box-shadow:0 4px 18px #514a820a;}.workspace-tabs button[aria-pressed="true"] {background:#e9e5f8;color:#5e54a4;border-color:#ccc4e8;}.workspace-tabs button[aria-pressed="true"] small {color:#5e54a4;}
@media(max-width:1050px){.app-stage {padding-left:92px;}.product-rail {width:62px;left:12px;}.main-container{padding:0 8px 22px;}.dashboard-grid {grid-template-columns:minmax(0,1fr) minmax(0,.92fr);}.dashboard-upload,.research-preview,.skills-preview,.workspace-section{padding:16px;}.dashboard-upload .magnet-title{font-size:1rem;}.library-actions .library-secondary{flex:none;}}
@media(max-width:780px){.app-stage{padding:10px 10px 10px 66px;}.product-rail{left:8px;top:10px;bottom:10px;width:48px;padding:8px 3px;border-radius:17px;}.rail-button,.rail-logo{width:39px;height:39px;}.nav-content{padding:0 6px;}.hero-section{min-height:210px;padding:18px 6px;}.hero-section .product-intro{width:100%;}.hero-art{opacity:.18;width:75%;}.dashboard-grid{grid-template-columns:1fr;}.dashboard-upload .upload-magnet,.dashboard-upload .upload-magnet:hover{height:auto;}.dashboard-upload .skew-pane{min-height:180px;}.dashboard-upload .split-container{flex-direction:column;}.dashboard-upload .pane-content{padding:12px;}.nav-controls{width:auto;}.user-name{display:none;}.brand-video{font-size:1.1rem;}}


/* Approved narrow-rail homepage: full-width import row and a 60/40 lower grid. */
.app-stage {padding:16px 24px 24px 98px;background:radial-gradient(ellipse at 86% 9%,#e6e1fb 0,transparent 42%),linear-gradient(125deg,#f2eff9,#f7f6fb 48%,#eeedf8);}
.product-rail {left:12px;top:12px;bottom:12px;width:68px;padding:12px 6px;gap:10px;border-radius:20px;background:#ffffff80;border:1px solid #ffffffb0;overflow-y:auto;}
.rail-logo,.rail-button {width:48px;height:48px;flex-shrink:0;border-radius:14px;}.rail-logo{margin-bottom:12px;color:#8b79dc;}.rail-button.active{background:#e1daf9;color:#6552c7;}.rail-button:hover{background:#eeeafa;color:#6552c7;}
.rail-account{margin-top:auto;display:flex;flex-direction:column;align-items:center;gap:8px;padding-top:15px;border-top:1px solid #e1ddec;width:100%;}.rail-account .user-avatar{width:36px;height:36px;font-size:.9rem;flex-shrink:0;}.rail-account .user-name{display:block;max-width:100%;font-size:.72rem;color:#39364a;text-align:center;}.rail-logout:hover{color:#a72b43;background:#fce9ef;}
.main-container{max-width:1500px;padding:0 12px 20px;}.hero-section{min-height:215px;margin-bottom:14px;padding:16px 16px 24px;}.hero-section .product-intro{width:67%;}.hero-brand{font-size:.85rem;font-weight:700;color:#393451;letter-spacing:.015em;margin-bottom:12px;}.hero-brand span{font-weight:450;color:#746e86;}.slogan-main{font-size:clamp(1.6rem,3vw,2.65rem);font-weight:750;}.slogan-sub{max-width:780px;margin:14px 0 0;font-size:.98rem;}.hero-art{right:-1%;width:42%;height:100%;opacity:.86;}
.dashboard-grid{grid-template-columns:minmax(0,1.65fr) minmax(0,1fr);gap:20px;align-items:stretch;}.dashboard-grid.library-view{grid-template-columns:minmax(0,1fr);}.dashboard-upload{grid-column:1/-1;padding:0;border:none;box-shadow:none;background:transparent;}.dashboard-upload .upload-magnet,.dashboard-upload .upload-magnet:hover{height:190px;}.dashboard-upload .split-container{gap:20px;}.dashboard-upload .skew-pane{border:2px solid #ffffffd9;border-radius:22px;box-shadow:0 8px 22px #63539d12;}.dashboard-upload .pane-local{background:radial-gradient(ellipse at 100% 100%,#d9cdf8 0,transparent 53%),linear-gradient(125deg,#f8f4ff,#ede4fa);}.dashboard-upload .pane-url{background:radial-gradient(ellipse at 100% 100%,#c6d8fa 0,transparent 52%),linear-gradient(125deg,#f2f7ff,#e1eafb);}.dashboard-upload .skew-pane:hover,.dashboard-upload .is-dragover .pane-local{border-color:#a99cdb;box-shadow:0 8px 26px #63539d24;}.dashboard-upload .pane-content{flex-direction:row;justify-content:center;align-items:center;gap:22px;padding:20px;}.dashboard-upload .magnet-icon{flex:none;width:82px;height:82px;background:#ffffff90;color:#7965d5;border-radius:22px;margin:0;box-shadow:0 6px 18px #7e69cb16;}.dashboard-upload .magnet-icon svg{width:44px;height:44px;}.magnet-copy{display:flex;flex-direction:column;align-items:flex-start;min-width:0;border-left:1px solid #bdb2e7;padding-left:22px;}.dashboard-upload .magnet-title{font-size:clamp(1.15rem,2vw,1.8rem);font-weight:700;color:#22223b;}.dashboard-upload .magnet-desc{font-size:.91rem;text-align:left;color:#66647e;}.dashboard-upload .url-input-box{width:100%;max-width:350px;margin-top:12px;background:#fff;border:1px solid #ded9f1;border-radius:13px;}.dashboard-upload .url-go-btn{color:#7564c8;}.dashboard-upload .url-input-box input{font-size:.85rem;}
.workspace-section,.skills-preview{padding:22px;border-radius:23px;background:#ffffffc9;}.section-header{align-items:center;}.view-all{background:none;border:0;color:#6b5bb0;cursor:pointer;font-size:.85rem;white-space:nowrap;}.view-all:hover{text-decoration:underline;}.project-card,.project-card:hover{display:flex;align-items:center;gap:8px;padding:10px 24px 10px 0;position:relative;}.project-card .card-meta{flex:1;min-width:0;border:0;padding:0;}.project-card .meta-icon{width:78px;height:48px;}.project-card .meta-info{padding:0;}.project-card .filename-mask{font-size:.91rem;}.project-card .library-actions{padding:0;flex:none;}.library-actions .library-secondary{flex:none;}.project-card .delete-btn{top:50%;right:0;transform:translateY(-50%);width:23px;height:28px;}.library-view .project-card .meta-icon{width:86px;height:54px;}.library-view .library-search{width:250px;}.skills-preview{background:#ffffffc9;}.skill-pills{display:flex;flex-direction:column;gap:12px;}.skills-preview .skill-pills details{margin:0;border:1px solid #e2deee;border-radius:14px;padding:14px;background:#f8f7fc;}.skills-preview .skill-pills summary{color:#343148;font-size:.88rem;}.skills-preview .skill-pills details p{color:#666778;}
.research-select{background:#ffffffcf;border-radius:24px;padding:28px;max-width:960px;margin:20px auto;box-shadow:0 8px 28px #514a8210;}.research-select h1{font-size:1.8rem;}.research-intro{color:#666778;margin:12px 0 24px;}.research-choice{display:flex;align-items:center;gap:15px;width:100%;padding:16px;border:1px solid #e6e0f1;border-radius:14px;background:#faf9fd;color:#28253c;text-align:left;cursor:pointer;margin:10px 0;}.research-choice:hover{background:#eeebfa;border-color:#b9a9e4;}.choice-icon{display:grid;place-items:center;background:#e9e3fa;color:#7261c3;width:44px;height:44px;border-radius:11px;flex:none;}.choice-info{display:flex;flex-direction:column;gap:5px;flex:1;min-width:0;overflow-wrap:anywhere;}.choice-info small{color:#69677c;}.research-empty{padding:20px;background:#f7f5fb;border-radius:14px;color:#666778;}.research-empty button{margin-top:12px;padding:9px 15px;background:#706bb6;color:white;border:0;border-radius:10px;cursor:pointer;}
.main-container > .notification-bar{position:fixed;bottom:22px;left:50%;transform:translateX(-50%);z-index:1100;max-width:calc(100vw - 35px);width:max-content;background:#eeebfa;color:#504788;box-shadow:0 5px 20px #514a8222;}.main-container > .notification-bar.error{background:#fff0f0;color:#a32035;}
@media(max-width:1100px){.dashboard-grid{grid-template-columns:minmax(0,1.4fr) minmax(0,1fr);}.project-card,.project-card:hover{flex-wrap:wrap;}.project-card .card-meta{flex-basis:100%;}.project-card .delete-btn{top:28px;}.dashboard-upload .pane-content{gap:14px;padding:14px;}.magnet-copy{padding-left:14px;}.dashboard-upload .magnet-icon{width:62px;height:62px;}.dashboard-upload .magnet-icon svg{width:34px;height:34px;}}
@media(max-width:780px){.app-stage{padding:10px 10px 16px 67px;}.product-rail{left:7px;width:50px;top:8px;bottom:8px;padding:8px 3px;gap:8px;}.rail-button,.rail-logo{width:40px;height:40px;}.rail-account .user-avatar{width:32px;height:32px;}.main-container{padding:0 3px 16px;}.hero-section{min-height:180px;padding:12px 5px;}.hero-section .product-intro{width:100%;}.hero-art{opacity:.14;width:68%;}.dashboard-grid{grid-template-columns:minmax(0,1fr);gap:14px;}.dashboard-upload .upload-magnet,.dashboard-upload .upload-magnet:hover{height:auto;}.dashboard-upload .split-container{gap:12px;flex-direction:column;}.dashboard-upload .skew-pane{min-height:155px;height:auto;}.dashboard-upload .pane-content{padding:14px 10px;}.dashboard-upload .magnet-title{font-size:1.12rem;}.dashboard-upload .magnet-desc{font-size:.8rem;}.dashboard-upload .magnet-icon{width:50px;height:50px;border-radius:14px;}.dashboard-upload .magnet-icon svg{width:29px;height:29px;}.magnet-copy{padding-left:12px;}.workspace-section,.skills-preview,.research-select{padding:16px;}.project-card .meta-icon{width:50px;height:44px;}.library-secondary .dock-item{font-size:.7rem;padding:5px;}.research-choice{padding:10px;}}


/* Final shared dashboard sizing. */
.hero-brand {font-size:clamp(1.5rem,2.2vw,2rem);font-weight:750;letter-spacing:-.035em;margin-bottom:16px;color:#22223b;}
.hero-brand span {font-weight:500;color:#66647e;}
.dashboard-grid,.dashboard-grid.library-view {grid-template-columns:minmax(0,1fr);}
.dashboard-grid .workspace-section {grid-column:1/-1;}
.dashboard-upload .upload-magnet,.dashboard-upload .upload-magnet:hover {height:220px;}
.dashboard-upload .split-container {gap:20px;}
.dashboard-upload .skew-pane {margin:0;padding:0;flex:1 1 0;}
.dashboard-upload .pane-content {display:grid;grid-template-columns:88px minmax(0,1fr);align-items:center;justify-content:start;gap:24px;padding:24px 34px;width:100%;box-sizing:border-box;max-width:520px;}
.dashboard-upload .magnet-icon {width:88px;height:88px;margin:0;justify-self:start;}
.dashboard-upload .magnet-icon svg {width:46px;height:46px;}
.dashboard-upload .magnet-copy {padding-left:24px;width:100%;box-sizing:border-box;}
.dashboard-upload .magnet-title {font-size:clamp(1.2rem,2vw,1.85rem);line-height:1.3;margin:0 0 8px;}
.dashboard-upload .magnet-desc {font-size:1rem;line-height:1.45;}
.dashboard-upload .url-input-box {min-height:44px;max-width:none;margin-top:14px;}
.dashboard-upload .url-input-box input {font-size:1rem;}
.dashboard-upload .url-go-btn {min-width:42px;min-height:42px;}
.main-container > .dashboard-grid.library-view,.main-container > .research-select,.main-container > .history-page {margin-top:12px;}
.workspace-section .section-header,.research-select .section-header {min-height:64px;box-sizing:border-box;align-items:center;padding:0 0 20px;margin:0 0 20px;border-bottom:1px solid var(--ui-divider);}
.library-title h3,.research-select h1 {font-size:var(--page-title-size);font-weight:700;line-height:1.3;margin:0;letter-spacing:-.025em;}
.research-intro {font-size:1rem;margin:8px 0 0;color:var(--ui-secondary);}
.workspace-section .library-search,.library-view .library-search {width:min(360px,100%);min-height:50px;padding:12px 16px;box-sizing:border-box;border-radius:12px;}
.library-search input {font-size:1rem;}
.library-search svg {width:20px;height:20px;flex:none;}
.workspace-section .view-all {font-size:1rem;min-height:46px;padding:10px 16px;border:1px solid var(--ui-border);border-radius:12px;background:#faf9fd;}
.workspace-section .card-grid {gap:12px;}
.workspace-section .project-card,.workspace-section .project-card:hover,.workspace-section .project-card:last-child {min-height:var(--page-row-height);box-sizing:border-box;display:flex;flex-wrap:nowrap;align-items:center;gap:20px;padding:18px 64px 18px 20px;background:#faf9fd;border:1px solid var(--ui-border);border-radius:14px;box-shadow:none;}
.workspace-section .project-card:hover {border-color:#c8bfe8;}
.workspace-section .project-card .card-meta {flex:1 1 0;min-width:0;gap:16px;}
.workspace-section .project-card .meta-icon,.research-select .choice-icon {width:88px;height:64px;flex:none;border-radius:12px;background:linear-gradient(145deg,#e8e3f9,#dcdcf0);color:#7770b5;}
.workspace-section .project-card .filename-mask,.research-select .choice-info strong {font-size:1.15rem;font-weight:650;line-height:1.4;}
.workspace-section .meta-tags,.research-select .choice-info small {font-size:.95rem;color:var(--ui-secondary);}
.workspace-section .library-secondary {gap:10px;}
.workspace-section .library-secondary .dock-item {min-height:48px;padding:11px 16px;font-size:1rem;border-radius:12px;gap:8px;}
.workspace-section .library-secondary .dock-item svg {width:20px;height:20px;}
.workspace-section .project-card .delete-btn {right:14px;top:50%;width:40px;height:40px;transform:translateY(-50%);}
.research-select .research-choice {min-height:var(--page-row-height);margin:0 0 12px;padding:18px 20px;gap:16px;background:#faf9fd;border:1px solid var(--ui-border);border-radius:14px;font:inherit;box-sizing:border-box;}
.research-select .research-choice:hover {background:#eeebfa;border-color:#b9a9e4;}
.research-choice > span:last-child {font-size:1.5rem;color:var(--ui-primary);}
@media(max-width:1000px){.dashboard-upload .pane-content{grid-template-columns:64px minmax(0,1fr);padding:18px;gap:16px;}.dashboard-upload .magnet-icon{width:64px;height:64px;}.dashboard-upload .magnet-icon svg{width:34px;height:34px;}.dashboard-upload .magnet-copy{padding-left:16px;}.workspace-section .project-card,.workspace-section .project-card:hover{flex-wrap:wrap;}.workspace-section .project-card .card-meta{flex-basis:100%;}.workspace-section .project-card .library-actions{margin-left:104px;}}
@media(max-width:780px){.dashboard-upload .upload-magnet,.dashboard-upload .upload-magnet:hover{height:auto;}.dashboard-upload .skew-pane{min-height:172px;}.dashboard-upload .pane-content{grid-template-columns:48px minmax(0,1fr);padding:14px;gap:12px;}.dashboard-upload .magnet-icon{width:48px;height:48px;}.dashboard-upload .magnet-icon svg{width:28px;height:28px;}.dashboard-upload .magnet-copy{padding-left:12px;}.dashboard-upload .magnet-desc{font-size:.85rem;}.workspace-section .project-card,.workspace-section .project-card:hover,.workspace-section .project-card:last-child{flex-wrap:wrap;padding:14px 46px 14px 12px;gap:12px;}.workspace-section .project-card .meta-icon,.research-select .choice-icon{width:54px;height:48px;}.workspace-section .project-card .library-actions{margin-left:0;}.workspace-section .library-secondary{flex-wrap:wrap;}.workspace-section .library-secondary .dock-item{font-size:.9rem;padding:9px 12px;min-height:44px;}.workspace-section .project-card .filename-mask,.research-select .choice-info strong{font-size:1rem;}.workspace-section .project-card .delete-btn{right:4px;}.research-select .research-choice{padding:14px 12px;}}

/* Restore the home capability panel without changing the shared subpage layout. */
.dashboard-grid:not(.library-view) {grid-template-columns:minmax(0,1.65fr) minmax(0,1fr);}
.dashboard-grid:not(.library-view) .workspace-section {grid-column:auto;}
.dashboard-grid .skills-preview {min-width:0;padding:var(--page-padding);}
.skills-preview .skill-pills summary {font-size:1rem;line-height:1.5;}
.skills-preview .skill-pills details {padding:16px;}
@media(max-width:1200px){.dashboard-grid:not(.library-view){grid-template-columns:minmax(0,1fr);}.dashboard-grid:not(.library-view) .workspace-section{grid-column:1/-1;}}

/* V3: functional hierarchy and report navigation */
.workspace-section .project-card .library-entry-actions {display:flex;flex-direction:row;gap:10px;align-items:center;border:0;background:transparent;padding:0;flex-wrap:wrap;}
.library-entry-actions .library-primary,.library-entry-actions .library-watch {width:auto;min-height:46px;height:auto;padding:10px 14px;display:flex;align-items:center;justify-content:center;gap:8px;white-space:nowrap;font-size:14px;font-weight:600;}
.library-entry-actions .library-watch {background:var(--ui-surface);color:var(--ui-primary);border:1px solid var(--ui-border);border-radius:10px;}
.library-entry-actions svg {flex:none;}
.workspace-panel .sidebar-title {font-size:22px;font-weight:600;line-height:1.4;overflow-wrap:anywhere;}
.workspace-panel .workspace-tabs {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;padding:0;border:0;background:transparent;box-shadow:none;margin:0 0 18px;}
.workspace-panel .workspace-tabs button {display:flex;flex-direction:column;align-items:flex-start;justify-content:center;gap:6px;min-height:84px;padding:14px 18px;font-size:21px;font-weight:600;line-height:1.4;background:var(--ui-surface);border:1px solid var(--ui-border);border-radius:12px;color:var(--ui-text);}
.workspace-panel .workspace-tabs button small {margin:0;font-size:13px;font-weight:400;color:var(--ui-secondary);}
.workspace-panel .workspace-tabs button[aria-pressed=true],.workspace-panel .workspace-tabs button[aria-pressed=true]:hover {background:var(--ui-primary);color:white;border-color:var(--ui-primary);}
.workspace-panel .workspace-tabs button[aria-pressed=true] small {color:white;}
.workspace-panel .workspace-quick h2,.workspace-panel .workspace-answer > h3 {font-size:18px;font-weight:600;line-height:1.5;margin:0 0 12px;}
.workspace-panel .workspace-answer > h3 {padding-bottom:12px;border-bottom:1px solid var(--ui-divider);}
.workspace-panel .workspace-question textarea {min-height:108px;font-size:15px;line-height:1.7;}
.workspace-panel .markdown-content {font-size:15px;line-height:1.8;color:var(--ui-text);overflow-wrap:anywhere;}
.workspace-panel .markdown-content :is(h1,h2,h3,h4,h5,h6) {font-family:inherit;font-weight:600;line-height:1.5;letter-spacing:0;color:var(--ui-text);margin:18px 0 10px;border:0;padding:0;}
.workspace-panel .markdown-content h1 {font-size:18px;}
.workspace-panel .markdown-content h2 {font-size:17px;}
.workspace-panel .markdown-content :is(h3,h4,h5,h6) {font-size:16px;}
.workspace-panel .markdown-content > :first-child {margin-top:0;}
.workspace-panel .markdown-content strong {font-weight:600;color:var(--ui-text);}
.workspace-panel .markdown-content :is(p,li) {font-size:15px;line-height:1.8;color:var(--ui-text);}
.workspace-panel .markdown-content table {display:block;max-width:100%;overflow-x:auto;border-collapse:collapse;font-size:14px;margin:12px 0;}
.workspace-panel .markdown-content :is(th,td) {padding:8px 10px;border:1px solid var(--ui-border);min-width:90px;vertical-align:top;overflow-wrap:normal;}
.workspace-panel .markdown-content th {background:var(--ui-primary-soft);font-weight:600;}
.workspace-panel .workspace-source .workspace-card {padding:14px;margin-bottom:12px;}
.workspace-panel .workspace-source .workspace-card h3 {font-size:16px;font-weight:600;}
.workspace-panel .workspace-source .workspace-card :is(p,summary,small) {font-size:13px;line-height:1.6;overflow-wrap:anywhere;}
.workspace-panel .workspace-answer .stage-list,.workspace-panel .workspace-answer > small {font-size:12px;color:var(--ui-secondary);}
.report-bell {position:relative;}
.report-badge {position:absolute;right:1px;top:0;background:#b94055;color:white;font-size:11px;line-height:18px;min-width:18px;padding:0 3px;border-radius:12px;}
.report-notifications {position:fixed;left:86px;bottom:24px;width:min(400px,calc(100vw - 100px));max-height:min(680px,85vh);overflow:auto;z-index:950;padding:18px;background:var(--ui-surface);color:var(--ui-text);border:1px solid var(--ui-border);border-radius:16px;box-shadow:0 14px 48px #28253c26;}
.report-notifications header,.report-notification-tools {display:flex;align-items:center;justify-content:space-between;gap:8px;}
.report-notifications h2 {font-size:18px;font-weight:600;margin:0;}
.report-notifications button {font:inherit;cursor:pointer;color:var(--ui-primary);border:0;background:transparent;padding:6px;}
.report-notification-tools {margin:12px 0;color:var(--ui-secondary);font-size:12px;flex-wrap:wrap;}
.report-notifications .report-notification-item {display:grid;gap:6px;width:100%;text-align:left;padding:12px 10px;border-top:1px solid var(--ui-divider);font-size:13px;color:var(--ui-secondary);overflow-wrap:anywhere;}
.report-notification-item:hover {background:var(--ui-primary-soft);}
.report-notification-title {font-size:15px;font-weight:600;color:var(--ui-text);}
.report-unread-dot {display:inline-block;width:8px;height:8px;border-radius:50%;background:var(--ui-primary);margin-right:6px;}
.report-notification-item small {color:var(--ui-primary);font-size:12px;}
.report-notifications .report-all {width:100%;margin-top:10px;border-top:1px solid var(--ui-divider);padding-top:12px;}
.video-detail-page {max-width:960px;margin:0 auto;padding:24px;display:grid;gap:18px;}
.video-detail-page video {display:block;width:100%;max-height:65vh;background:#111;border-radius:12px;}
.video-back,.video-detail-actions button {padding:12px 16px;border:1px solid var(--ui-border);border-radius:10px;background:var(--ui-surface);color:var(--ui-primary);cursor:pointer;font:inherit;}
.video-back {justify-self:start;}
.video-detail-actions {display:flex;gap:12px;flex-wrap:wrap;}
.video-detail-actions .video-research-entry {background:var(--ui-primary);color:white;}
@media(max-width:780px){.report-notifications{left:62px;width:calc(100vw - 76px);box-sizing:border-box;}.workspace-panel .workspace-tabs button{font-size:18px;padding:12px;min-height:72px;}.workspace-section .project-card .library-entry-actions{margin-left:0;}.video-detail-page{padding:12px;}}

/* ======================================
   V3.1 按钮颜色、尺寸与字体统一
   ====================================== */

/* 首页、视频资料库：两个操作按钮等宽 */

.workspace-section .project-card .library-entry-actions {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  width: 340px;
  max-width: 100%;
  flex: 0 0 auto;
  gap: 10px;
  padding: 0;
}

/* 统一两个按钮的基础样式 */

.workspace-section .library-entry-actions .dock-item {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-direction: row;
  gap: 8px;
  width: 100%;
  min-width: 0;
  height: 46px;
  min-height: 46px;
  padding: 10px 12px;
  box-sizing: border-box;
  border: 1px solid #e5e2ed;
  border-radius: 10px;
  font-family: inherit;
  font-size: 14px;
  font-weight: 500;
  line-height: 1.5;
  white-space: nowrap;
  color: #6b5ba8;
  box-shadow: none;
  transform: none;
  transition: background 0.2s, border-color 0.2s;
}

/* 打开研究工作台：浅紫色 */

.workspace-section .library-entry-actions .library-primary {
  background: #f1eef9;
  border-color: #ddd6ef;
  color: #6b5ba8;
}

.workspace-section .library-entry-actions .library-primary:not(:disabled):hover {
  background: #eae5f8;
  border-color: #bbb2e1;
  color: #6b5ba8;
  box-shadow: none;
  transform: none;
}

/* 查看视频：白色 */

.workspace-section .library-entry-actions .library-watch {
  background: #ffffff;
  border-color: #e5e2ed;
  color: #6b5ba8;
}

.workspace-section .library-entry-actions .library-watch:not(:disabled):hover {
  background: #f7f5fc;
  border-color: #bbb2e1;
  color: #6b5ba8;
  box-shadow: none;
  transform: none;
}

/* 两个按钮图标大小统一 */

.workspace-section .library-entry-actions .dock-item svg {
  width: 18px;
  height: 18px;
  flex-shrink: 0;
}

/* 禁用状态 */

.workspace-section .library-entry-actions .dock-item:disabled {
  background: #f3f2f5;
  border-color: #e5e2ed;
  color: #a5a2b0;
  opacity: 0.7;
  cursor: not-allowed;
}


/* ======================================
   智能问答与深度研究
   ====================================== */

.workspace-panel .workspace-tabs button {
  min-height: 84px;
  padding: 14px 18px;
  background: #ffffff;
  border: 1px solid #e5e2ed;
  border-radius: 12px;
  font-family: inherit;
  font-size: 20px;
  font-weight: 600;
  color: #343148;
  box-shadow: none;
  transition: background 0.2s, border-color 0.2s;
}

/* 未选中的按钮悬停 */

.workspace-panel .workspace-tabs button:hover {
  background: #f7f5fc;
  border-color: #ddd6ef;
  color: #343148;
}

/* 选中的按钮使用浅紫色 */

.workspace-panel .workspace-tabs button[aria-pressed="true"] {
  background: #f1eef9;
  border-color: #d4cbe9;
  color: #6b5ba8;
}

.workspace-panel .workspace-tabs button[aria-pressed="true"]:hover {
  background: #eae5f8;
  border-color: #bbb2e1;
  color: #6b5ba8;
}

/* 功能副标题 */

.workspace-panel .workspace-tabs button small {
  font-size: 13px;
  font-weight: 400;
  color: #777586;
}

.workspace-panel .workspace-tabs button[aria-pressed="true"] small {
  color: #81759e;
}


/* ======================================
   视频播放页面操作按钮
   ====================================== */

.video-detail-actions {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}

.video-detail-actions button {
  width: 100%;
  min-height: 46px;
  padding: 10px 12px;
  box-sizing: border-box;
  background: #ffffff;
  border: 1px solid #e5e2ed;
  border-radius: 10px;
  font-family: inherit;
  font-size: 14px;
  font-weight: 500;
  color: #6b5ba8;
  box-shadow: none;
  transition: background 0.2s, border-color 0.2s;
}

.video-detail-actions button:hover {
  background: #f7f5fc;
  border-color: #bbb2e1;
}

/* 播放页面的研究工作台入口 */

.video-detail-actions .video-research-entry {
  background: #f1eef9;
  border-color: #ddd6ef;
  color: #6b5ba8;
}

.video-detail-actions .video-research-entry:hover {
  background: #eae5f8;
  border-color: #bbb2e1;
}


/* ======================================
   窄屏适配
   ====================================== */

@media (max-width: 780px) {
  .workspace-section .project-card .library-entry-actions {
    width: 100%;
    margin-left: 0;
  }

  .workspace-panel .workspace-tabs button {
    min-height: 72px;
    padding: 12px;
    font-size: 18px;
  }

  .video-detail-actions {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .video-detail-actions .video-research-entry {
    grid-column: 1 / -1;
  }
}

@media (max-width: 480px) {
  .workspace-section .project-card .library-entry-actions {
    grid-template-columns: 1fr;
  }
}

/* ======================================
   V3.2 按钮对比度与配色优化
   ====================================== */

/* 首页与资料库：统一字体、边框和视觉权重 */

.workspace-section .library-entry-actions .dock-item {
  font-size: 14px;
  font-weight: 600;
  color: #51438f;
  border: 1px solid #c9c4d8;
  box-shadow: 0 1px 2px rgba(55, 45, 90, 0.04);
}

/* 打开研究工作台 */

.workspace-section .library-entry-actions .library-primary {
  background: #ded8f3;
  border-color: #b8acdd;
  color: #51438f;
}

.workspace-section .library-entry-actions .library-primary:not(:disabled):hover {
  background: #d0c7ed;
  border-color: #a99acf;
  color: #51438f;
}

/* 查看视频 */

.workspace-section .library-entry-actions .library-watch {
  background: #ffffff;
  border-color: #c9c4d8;
  color: #51438f;
}

.workspace-section .library-entry-actions .library-watch:not(:disabled):hover {
  background: #eeeaf8;
  border-color: #b8acdd;
  color: #51438f;
}


/* ======================================
   智能问答与深度研究
   ====================================== */

/* 未选中的功能入口 */

.workspace-panel .workspace-tabs button {
  background: #ffffff;
  border: 1px solid #c9c4d8;
  color: #343148;
  font-weight: 600;
}

.workspace-panel .workspace-tabs button:hover {
  background: #f0edf9;
  border-color: #b8acdd;
  color: #51438f;
}

/* 当前选中的功能入口 */

.workspace-panel .workspace-tabs button[aria-pressed="true"] {
  background: #ded8f3;
  border-color: #b8acdd;
  color: #51438f;
}

.workspace-panel .workspace-tabs button[aria-pressed="true"]:hover {
  background: #d0c7ed;
  border-color: #a99acf;
  color: #51438f;
}

.workspace-panel .workspace-tabs button small {
  color: #716b82;
  font-weight: 400;
}

.workspace-panel .workspace-tabs button[aria-pressed="true"] small {
  color: #63568e;
}


/* ======================================
   视频播放页面操作按钮
   ====================================== */

/* 提取文字、下载音频 */

.video-detail-actions button {
  background: #f5f3fa;
  border: 1px solid #c9c4d8;
  color: #51438f;
  font-size: 14px;
  font-weight: 600;
  box-shadow: 0 1px 2px rgba(55, 45, 90, 0.04);
}

.video-detail-actions button:not(:disabled):hover {
  background: #e9e4f6;
  border-color: #b8acdd;
  color: #51438f;
}

/* 打开研究工作台 */

.video-detail-actions .video-research-entry {
  background: #ded8f3;
  border-color: #b8acdd;
  color: #51438f;
}

.video-detail-actions .video-research-entry:not(:disabled):hover {
  background: #d0c7ed;
  border-color: #a99acf;
  color: #51438f;
}


/* ======================================
   统一禁用状态
   ====================================== */

.workspace-section .library-entry-actions .dock-item:disabled,
.video-detail-actions button:disabled {
  background: #efedf2;
  border-color: #dedbe5;
  color: #a09baa;
  opacity: 0.7;
  cursor: not-allowed;
}


/* ======================================
   键盘焦点样式
   ====================================== */

.library-entry-actions button:focus-visible,
.workspace-tabs button:focus-visible,
.video-detail-actions button:focus-visible {
  outline: 2px solid #9b8acb;
  outline-offset: 3px;
}

/* ======================================
   V3.4 视频资料库：极简文件列表
   ====================================== */

/* 去除卡片感 */

.workspace-section .card-grid {
  gap: 0;
}

.workspace-section .project-card {
  background: transparent;
  border: 0;
  border-bottom: 1px solid #e5e7eb;
  border-radius: 0;
  box-shadow: none;
  padding: 18px 12px;
  transition: background 0.2s ease;
}

.workspace-section .project-card:hover {
  background: #f5f6f8;
  border-color: #e5e7eb;
  box-shadow: none;
  transform: none;
}


/* 视频图标：取消方形背景 */

.workspace-section .project-card .meta-icon {
  width: 48px;
  height: 48px;
  min-width: 48px;
  background: transparent;
  border: 0;
  border-radius: 0;
  color: #64748b;
  box-shadow: none;
}

.workspace-section .project-card .meta-icon svg {
  width: 28px;
  height: 28px;
  color: #64748b;
}


/* 视频基本信息 */

.workspace-section .project-card .card-meta {
  gap: 16px;
  padding: 0;
  background: transparent;
  border: 0;
}

.workspace-section .project-card .filename-mask {
  color: #1e293b;
  font-size: 17px;
  font-weight: 600;
  line-height: 1.6;
}

.workspace-section .project-card .time-tag {
  color: #94a3b8;
  font-size: 13px;
  font-weight: 400;
}


/* 操作区域 */

.workspace-section .project-card .library-entry-actions {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  width: 320px;
  max-width: 100%;
  gap: 16px;
  background: transparent;
  border: 0;
  padding: 0;
}


/* 统一操作按钮 */

.workspace-section .library-entry-actions .dock-item {
  height: 42px;
  min-height: 42px;
  padding: 8px 12px;
  border-radius: 8px;
  font-size: 14px;
  font-weight: 500;
  box-shadow: none;
}


/* 核心功能：研究工作台 */

.workspace-section .library-entry-actions .library-primary {
  background: #ded8f3;
  color: #51438f;
  border: 1px solid transparent;
}

.workspace-section .library-entry-actions .library-primary:not(:disabled):hover {
  background: #d0c7ed;
  color: #51438f;
  border-color: transparent;
  box-shadow: none;
  transform: none;
}


/* 查看视频：白底、中性灰边框 */

.workspace-section .library-entry-actions .library-watch {
  background: #ffffff;
  border: 1px solid #c4c9d2;
  color: #475569;
}

.workspace-section .library-entry-actions .library-watch:not(:disabled):hover {
  background: #f1f3f5;
  border-color: #9ca3af;
  color: #334155;
  box-shadow: none;
  transform: none;
}


/* 状态：去掉标签方框 */

.workspace-section .project-card .status-indicator {
  background: transparent;
  border: 0;
  border-radius: 0;
  padding: 0;
  box-shadow: none;
  font-size: 12px;
  font-weight: 500;
}


/* 状态圆点，继承原有状态颜色 */

.workspace-section .project-card .status-indicator::before {
  content: "";
  display: inline-block;
  width: 6px;
  height: 6px;
  margin-right: 6px;
  border-radius: 50%;
  background: currentColor;
  vertical-align: middle;
}


/* 删除按钮 */

.workspace-section .project-card .delete-btn {
  background: transparent;
  border: 0;
  color: #9ca3af;
  box-shadow: none;
}

.workspace-section .project-card .delete-btn:not(:disabled):hover {
  background: #fef2f2;
  color: #dc2626;
}


/* 禁用状态 */

.workspace-section .library-entry-actions .dock-item:disabled {
  background: transparent;
  border-color: transparent;
  color: #a1a1aa;
  opacity: 0.6;
  cursor: not-allowed;
}


/* 窄屏适配 */

@media (max-width: 780px) {
  .workspace-section .project-card {
    padding: 16px 8px;
  }

  .workspace-section .project-card .library-entry-actions {
    width: 100%;
  }
}
@media (max-width: 480px) {
  .workspace-section .project-card .library-entry-actions {
    grid-template-columns: 1fr;
  }
}

/* V3.6: shared top-right notifications and account */
.global-topbar {
  display: flex;
  justify-content: flex-end;
  align-items: center;
  min-height: 52px;
  margin-bottom: 10px;
  padding: 0 12px;
  position: relative;
  z-index: 102;
}
.global-account-actions {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
  flex-shrink: 0;
}
.global-account-actions .rail-button,
.global-account-actions .header-user {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 42px;
  height: 42px;
  min-width: 42px;
  min-height: 42px;
  padding: 0;
  box-sizing: border-box;
  flex: 0 0 42px;
  border: 1px solid #cbc9d4;
  border-radius: 11px;
  background: #ffffff;
  color: #595d70;
  box-shadow: 0 1px 3px rgba(30, 41, 59, 0.06);
}
.global-account-actions .rail-button svg,
.global-account-actions .header-user svg {
  width: 22px;
  height: 22px;
  flex-shrink: 0;
}
.global-account-actions .rail-button:hover,
.global-account-actions .rail-button[aria-expanded="true"] {
  background: #ded8f3;
  border-color: #b8acdd;
  color: #51438f;
}
.global-account-actions .rail-button:focus-visible {
  outline: 2px solid #9b8acb;
  outline-offset: 2px;
}
.global-account-actions .report-notifications {
  position: absolute;
  top: calc(100% + 10px);
  right: 0;
  left: auto;
  bottom: auto;
  width: min(400px, calc(100vw - 100px));
  max-height: min(680px, calc(100vh - 100px));
  box-sizing: border-box;
  z-index: 950;
  background: #fff;
}
.sidebar-header {
  position: relative;
  z-index: 2;
  gap: 12px;
}
.sidebar-header .sidebar-title {
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
}
.sidebar-header-actions {
  display: flex;
  align-items: center;
  gap: 14px;
  flex-shrink: 0;
}
.sidebar-header-actions .close-btn { flex-shrink: 0; }
@media (max-width: 780px) {
  .global-topbar { min-height: 44px; padding: 0 4px; }
  .global-account-actions { gap: 8px; }
  .sidebar-header-actions { gap: 8px; }
  .sidebar-header .sidebar-title { white-space: normal; font-size: 16px; }
  .sidebar-header-actions .report-notifications { right: -32px; width: min(400px, calc(100vw - 48px)); }
}

/* V3.8: brand and account controls share the home header. */
.global-topbar.global-topbar-home {
  justify-content: space-between;
  gap: 12px;
  min-height: 42px;
  margin-bottom: 0;
  padding: 18px 16px 0;
}
.global-topbar-home .hero-brand {
  margin: 0;
  min-width: 0;
  line-height: 1.25;
  overflow-wrap: anywhere;
}
.global-topbar-home + .hero-section,
.global-topbar-home ~ .hero-section {
  min-height: 150px;
  padding-top: 4px;
  padding-bottom: 16px;
}
@media (max-width: 780px) {
  .global-topbar.global-topbar-home { padding: 12px 5px 0; gap: 8px; }
  .global-topbar-home .hero-brand { font-size: clamp(1rem, 3.2vw, 1.5rem); }
  .global-topbar-home ~ .hero-section { min-height: 133px; padding-top: 4px; padding-bottom: 10px; }
}

/* V3.9: compact report notifications and account initials */
.global-account-actions .account-initial {
  font-size: 19px;
  font-weight: 600;
  line-height: 1;
  font-family: inherit;
  cursor: default;
}
.global-account-actions .report-notifications {
  width: min(360px, calc(100vw - 76px));
  padding: 16px;
  border: 1px solid #e1e3e8;
  border-radius: 14px;
  box-shadow: 0 10px 32px rgba(30, 41, 59, .12);
  font-family: inherit;
  font-size: 13px;
  line-height: 1.5;
  text-align: left;
}
.report-notifications header h2 {
  font-family: inherit;
  font-size: 16px;
  font-weight: 600;
  line-height: 1.5;
  letter-spacing: 0;
  color: #253044;
  margin: 0;
}
.report-notifications .report-close {
  width: 28px;
  height: 28px;
  padding: 0;
  color: #64748b;
  font-size: 20px;
  line-height: 1;
  border-radius: 6px;
}
.report-notifications .report-notification-tools {
  justify-content: flex-start;
  gap: 10px;
  margin: 8px 0;
  padding-bottom: 8px;
  color: #64748b;
  font-size: 12px;
  border-bottom: 1px solid #e8eaee;
}
.report-notification-tools > span { margin-right: auto; }
.report-notifications .report-notification-tools button {
  font-size: 12px;
  color: #61528c;
  padding: 4px;
  font-weight: 500;
  line-height: 1.5;
}
.report-notifications .report-notification-tools button:disabled { opacity: .45; cursor: default; }
.report-notifications .report-refresh { display: inline-flex; align-items: center; justify-content: center; }
.report-notifications .report-notification-item {
  display: grid;
  grid-template-columns: 22px minmax(0, 1fr) 22px;
  align-items: start;
  gap: 10px;
  padding: 12px 4px;
  width: 100%;
  border: 0;
  border-bottom: 1px solid #edf0f3;
  border-radius: 0;
  background: #fff;
  color: #64748b;
  text-align: left;
  box-shadow: none;
}
.report-notifications .report-notification-item:hover { background: #f5f5f8; }
.report-row-icon { display: flex; align-items: center; padding-top: 2px; color: #64748b; }
.report-row-copy { display: grid; gap: 5px; min-width: 0; }
.report-notifications .report-notification-title {
  font-size: 14px;
  font-weight: 500;
  line-height: 1.5;
  color: #263246;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  overflow-wrap: anywhere;
}
.report-notifications .report-is-unread .report-notification-title { font-weight: 600; }
.report-row-meta { display: flex; flex-wrap: wrap; gap: 6px 10px; font-size: 12px; color: #64748b; }
.report-row-meta .report-review-warning { color: #9a661f; }
.report-row-end { display: flex; align-items: center; justify-content: flex-end; gap: 3px; padding-top: 3px; }
.report-notifications .report-unread-dot { width: 6px; height: 6px; margin: 0; flex-shrink: 0; background: #756bb5; }
.report-notifications .report-all { margin-top: 6px; padding: 10px 0 2px; border: 0; color: #61528c; font-size: 13px; font-weight: 500; }
.report-notifications button:focus-visible { outline: 2px solid #9b8acb; outline-offset: 2px; }
.report-notifications > p { font-size: 13px; color: #64748b; margin: 12px 0; }
@media (max-width: 780px) {
  .sidebar-header-actions .report-notifications { right: -32px; width: min(360px, calc(100vw - 48px)); }
}


/* V3.11 — Resource list: one surface, no nested cards or boxed actions. */
#video-library.workspace-section {
  align-self: start;
  min-height: 0;
  background: #fff;
  border: 0;
  border-radius: 18px;
  box-shadow: none;
  padding: 22px;
  container-type: inline-size;
}
#video-library .section-header {
  min-height: 0;
  padding: 0 0 16px;
  margin: 0;
  border-bottom: 1px solid #e9e9ef;
}
#video-library .library-title h3 { font-size: 22px; font-weight: 600; }
#video-library.unified-page .library-title h3 { font-size: var(--page-title-size, 2rem); font-weight: 700; line-height: 1.3; letter-spacing: -.025em; }
#video-library .count-chip { background: transparent; color: #64748b; padding: 0; border: 0; font-size: 14px; }
#video-library .view-all { background: transparent; border: 0; box-shadow: none; padding: 8px 0 8px 8px; min-height: 36px; font-size: 16px; color: #6555a0; text-decoration: none; }
#video-library .card-grid { gap: 0; }
#video-library .project-card,
#video-library .project-card:hover,
#video-library .project-card:last-child {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto 32px;
  align-items: center;
  gap: 16px;
  min-height: 76px;
  padding: 14px 0;
  background: transparent;
  border: 0;
  border-bottom: 1px solid #e9e9ef;
  border-radius: 0;
  box-shadow: none;
  transform: none;
  overflow: visible;
}
#video-library .project-card:last-child { border-bottom: 0; }
#video-library .project-card .card-meta { grid-column: 1; grid-row: 1; display: flex; gap: 12px; padding: 0; min-width: 0; }
#video-library .project-card .meta-icon { width: 32px; height: 36px; min-width: 32px; color: #64748b; background: transparent; border: 0; box-shadow: none; }
#video-library .project-card .meta-icon svg { width: 26px; height: 26px; color: inherit; }
#video-library .project-card .meta-info { min-width: 0; flex: 1; padding: 0; }
#video-library .project-card .filename-mask { max-width: 100%; font-size: 17px; font-weight: 600; line-height: 1.5; color: #1e293b; }
#video-library .project-card .meta-tags { gap: 9px; margin-top: 4px; flex-wrap: wrap; align-items: center; }
#video-library .project-card .time-tag { font-size: 13px; color: #64748b; }
#video-library .project-card .library-entry-actions {
  grid-column: 2; grid-row: 1;
  display: flex; flex-wrap: nowrap; align-items: center;
  width: auto; max-width: 100%; gap: 16px; margin: 0; padding: 0;
  border: 0; background: transparent;
}
#video-library .library-entry-actions .dock-item {
  display: inline-flex; align-items: center; justify-content: center; gap: 6px;
  width: auto; min-width: 0; min-height: 40px; height: auto;
  padding: 8px 0; border: 0; border-radius: 0;
  background: transparent; box-shadow: none; transform: none;
  font-family: inherit; font-size: 16px; font-weight: 500; line-height: 1.5;
  white-space: nowrap;
}
#video-library .library-entry-actions .library-primary { color: #59478f; font-weight: 600; }
#video-library .library-entry-actions .library-watch { color: #475569; }
#video-library .library-entry-actions .dock-item svg { width: 20px; height: 20px; flex-shrink: 0; }
#video-library .library-entry-actions .library-action-arrow { width: 15px; height: 15px; }
#video-library .library-entry-actions .dock-item:not(:disabled):hover { background: transparent; border: 0; box-shadow: none; transform: none; color: #423279; }
#video-library .library-entry-actions .dock-item,
#video-library .library-entry-actions .dock-item span,
#video-library .view-all,
#video-library .view-all:hover,
#video-library .view-all:active,
#video-library .view-all:focus { text-decoration: none; }
#video-library .view-all:hover { color: #423279; }
#video-library .library-entry-actions .dock-item:active,
#video-library .view-all:active { opacity: .75; }
#video-library .project-card .status-indicator { font-size: 13px; }
#video-library .library-entry-actions .dock-item:disabled { background: transparent; color: #9ca3af; opacity: .65; cursor: not-allowed; }
#video-library .project-card .delete-btn { grid-column: 3; grid-row: 1; position: static; transform: none; width: 32px; height: 40px; opacity: 1; background: transparent; border: 0; box-shadow: none; color: #9298a3; }
#video-library .project-card .delete-btn:not(:disabled):hover { color: #dc2626; background: transparent; }
#video-library button:focus-visible { outline: 2px solid #8b79bd; outline-offset: 3px; border-radius: 4px; }
/* Stack the actions below metadata based on the actual list width, not viewport. */
@container (max-width: 680px) {
  #video-library .project-card, #video-library .project-card:hover, #video-library .project-card:last-child {
    grid-template-columns: minmax(0, 1fr) 32px; gap: 4px 12px;
  }
  #video-library .project-card .library-entry-actions { grid-column: 1 / -1; grid-row: 2; padding-left: 44px; flex-wrap: wrap; gap: 8px 20px; }
  #video-library .project-card .delete-btn { grid-column: 2; grid-row: 1; }
}
@container (max-width: 320px) {
  #video-library .project-card .library-entry-actions { padding-left: 0; }
}
/* Same neutral white account surface on every page. */
.global-account-actions .account-initial { background: #fff; color: #595d70; border-color: #cbc9d4; }


/* V3.13 — Research selection shares the flat resource-list visual language. */
.research-select.unified-page { min-height: 0; box-shadow: none; }
.research-select .research-choice,
.research-select .research-choice:hover {
  display: flex; align-items: center; gap: 12px;
  width: 100%; min-height: 76px; margin: 0; padding: 14px 0;
  background: transparent; border: 0; border-bottom: 1px solid #e9e9ef;
  border-radius: 0; box-shadow: none; transform: none; text-decoration: none;
}
.research-select .research-choice:last-child { border-bottom: 0; }
.research-select .choice-icon {
  width: 32px; height: 36px; min-width: 32px;
  color: #64748b; background: transparent; border: 0; border-radius: 0; box-shadow: none;
}
.research-select .choice-icon svg { width: 26px; height: 26px; }
.research-select .choice-info { gap: 4px; }
.research-select .choice-info strong { font-size: 17px; font-weight: 600; line-height: 1.5; color: #1e293b; }
.research-select .choice-info .choice-meta { display: flex; align-items: center; flex-wrap: wrap; gap: 9px; font-size: 13px; color: #64748b; }
.research-select .choice-ready { color: #278464; font-size: 13px; }
.research-select .choice-ready::before { content: ''; display: inline-block; width: 6px; height: 6px; border-radius: 50%; background: currentColor; margin-right: 6px; vertical-align: middle; }
.research-select .research-choice .choice-action { display: inline-flex; align-items: center; gap: 8px; flex-shrink: 0; color: #59478f; font-size: 16px; font-weight: 600; white-space: nowrap; }
.research-select .research-choice:hover .choice-action { color: #423279; }
.research-select .research-choice:active .choice-action { opacity: .75; }
.research-select .research-choice:focus-visible { outline: 2px solid #8b79bd; outline-offset: 3px; border-radius: 4px; }
.research-select .research-choice * { text-decoration: none; }
@media (max-width: 600px) {
  .research-select .research-choice { flex-wrap: wrap; }
  .research-select .choice-info { flex-basis: calc(100% - 44px); }
  .research-select .research-choice .choice-action { margin-left: 44px; }
}


/* V3.14 — Compact, centered upload progress and arrow-only research entry. */
.dashboard-upload .upload-magnet.processing,
.dashboard-upload .upload-magnet.processing:hover {
  height: auto;
  min-height: 220px;
  display: flex;
  align-items: stretch;
  transform: none;
}
.dashboard-upload .upload-magnet.processing .magnet-content.busy {
  box-sizing: border-box;
  width: 100%;
  height: auto;
  min-height: 220px;
  padding: 24px 20px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  background: #fff;
  border: 1px solid #e5e7eb;
  border-radius: 14px;
  text-align: center;
  font-family: inherit;
}
.dashboard-upload .busy .quantum-loader {
  box-sizing: border-box;
  width: 32px;
  height: 32px;
  border: 3px solid #e7e4ef;
  border-top-color: #756bb5;
  margin: 0 0 4px;
  flex-shrink: 0;
  box-shadow: none;
}
.dashboard-upload .busy .busy-text {
  margin: 0;
  font-family: inherit;
  font-size: 15px;
  font-weight: 600;
  line-height: 1.5;
  color: #343148;
  animation: none;
}
.dashboard-upload .busy .busy-file {
  max-width: min(100%, 520px);
  margin: 0;
  font-size: 14px;
  line-height: 1.5;
  color: #64748b;
  white-space: normal;
  overflow-wrap: anywhere;
}
.dashboard-upload .busy .upload-progress {
  width: min(360px, 100%);
  height: 5px;
  margin: 4px 0 0;
  border-radius: 999px;
  background: #e9e7ef;
  flex-shrink: 0;
}
.dashboard-upload .busy .upload-progress span {
  background: #8c80c7;
  border-radius: inherit;
}
.dashboard-upload .busy .busy-stat,
.dashboard-upload .busy .busy-warning {
  max-width: min(100%, 520px);
  margin: 0;
  font-family: inherit;
  font-size: 12px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}
.dashboard-upload .busy .busy-stat { color: #64748b; }
.dashboard-upload .busy .busy-warning { color: #b45309; }
.dashboard-upload .busy .busy-actions { margin: 4px 0 0; }
.dashboard-upload .busy .busy-actions button {
  min-height: 32px;
  padding: 5px 12px;
  font-family: inherit;
  font-size: 13px;
  line-height: 1.5;
  color: #64748b;
  border: 1px solid #d5d8df;
  border-radius: 7px;
  background: #fff;
}
.dashboard-upload .busy .busy-actions button:hover { color: #b91c1c; border-color: #e2b7b7; }
.research-select .research-choice .choice-action {
  width: 28px;
  height: 36px;
  justify-content: center;
  margin-left: 0;
}
.research-select .research-choice .choice-action svg { width: 22px; height: 22px; }
@media (max-width: 600px) {
  .research-select .research-choice { flex-wrap: nowrap; }
  .research-select .choice-info { flex: 1; min-width: 0; }
  .dashboard-upload .upload-magnet.processing .magnet-content.busy { padding: 20px 14px; }
}


/* V3.16 shared resource-page visual system */
.resource-page-heading { display:flex; align-items:center; justify-content:space-between; gap:24px; padding:0 0 24px; margin:0 0 24px; border-bottom:1px solid #e8e7ed; }
.resource-page-copy { min-width:0; }
.resource-eyebrow { display:block; font-size:12px; font-weight:600; letter-spacing:.11em; color:#756bb5; margin:0 0 8px; }
.resource-page-heading .resource-page-copy h1 { font-size:var(--page-title-size, clamp(24.8px,2.5vw,32px)); font-weight:700; line-height:1.3; letter-spacing:-.025em; color:#202238; margin:0 0 8px; }
.resource-page-heading .resource-page-copy p { font-size:15px; line-height:1.7; font-weight:400; color:#64748b; margin:0; }
.page-illustration { width:112px; height:92px; flex:0 0 auto; }
@media(max-width:600px){.resource-page-heading{gap:12px;padding-bottom:18px;margin-bottom:18px}.page-illustration{width:68px;height:60px}.resource-page-heading .resource-page-copy p{font-size:14px}}

#video-library.unified-page .section-header { padding:0 0 14px; border:0; gap:12px; }
#video-library.unified-page .library-title h3 { font-size:20px; font-weight:600; letter-spacing:0; }
#video-library.unified-page .library-search { background:#f8f8fa; border:1px solid #e4e4eb; box-shadow:none; }
.resource-list-label { display:flex; justify-content:space-between; background:#f7f7fa; color:#64748b; font-size:13px; font-weight:500; padding:10px 14px; border-radius:6px; }
#video-library.unified-page .project-card:hover,.research-select .research-choice:hover { background:#f8f7fb; }
.research-capabilities { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:18px; background:#f6f4fb; padding:22px; border-radius:12px; margin:0 0 28px; }
.research-capability { display:flex; align-items:flex-start; gap:12px; min-width:0; }
.research-capability svg { width:25px; height:25px; flex-shrink:0; color:#756bb5; }
.research-capability strong { font-size:16px; font-weight:600; color:#202a3b; }
.research-capability p { font-size:13px; line-height:1.6; color:#64748b; margin:5px 0 0; }
.research-list-heading { display:flex; align-items:center; justify-content:space-between; gap:12px; padding-bottom:14px; border-bottom:1px solid #e8e9ee; }
.research-list-heading h2 { margin:0; color:#202a3b; font-size:20px; font-weight:600; }
.research-list-heading p,.research-list-heading>span { font-size:13px; color:#64748b; margin:5px 0 0; }
@media(max-width:780px){.research-capabilities{grid-template-columns:1fr;gap:16px;padding:16px}.resource-list-label{padding:10px 6px}}


/* V3.17 — Align resource pages with the existing history page. */
.app-stage .main-container > .dashboard-grid.library-view {
  margin-top: 0;
}
.app-stage .main-container #video-library.unified-page,
.app-stage .main-container > .research-select.unified-page {
  margin: 0;
  padding: var(--page-padding, 28px);
  border: 1px solid #ffffffd9;
  border-radius: var(--page-radius, 24px);
  background: #ffffffd9;
  box-shadow: 0 9px 30px #514a8210;
}
/* Same heading geometry as AnalysisHistory.vue. */
#video-library.unified-page .resource-page-heading,
.research-select.unified-page .resource-page-heading {
  align-items: center;
  gap: 24px;
  padding: 0 0 24px;
  margin: 0 0 24px;
}
/* Equal columns, with each icon/text group centred in its own column. */
.research-capabilities {
  grid-template-columns: repeat(3, minmax(0, 1fr));
  align-items: center;
  gap: 18px;
  padding: 22px;
}
.research-capability {
  flex-direction: row;
  justify-content: center;
  align-items: center;
  text-align: left;
  min-width: 0;
}
.research-capability > div {
  min-width: 0;
}
@media (max-width: 780px) {
  .research-capabilities {
    grid-template-columns: 1fr;
    gap: 16px;
    padding: 16px;
  }
  .research-capability { justify-content: flex-start; }
}
@media (max-width: 600px) {
  #video-library.unified-page .resource-page-heading,
  .research-select.unified-page .resource-page-heading {
    gap: 12px;
    padding-bottom: 18px;
    margin-bottom: 18px;
  }
}


/* V3.18: symmetric upload dividers and lightweight workspace navigation. */
.dashboard-upload .magnet-copy {
  position: relative;
  border-left: 0;
}
.dashboard-upload .magnet-copy::before {
  content: "";
  position: absolute;
  left: 0;
  top: 50%;
  transform: translateY(-50%);
  width: 1px;
  height: 120px;
  background: #bdb2d8;
  pointer-events: none;
}
.workspace-panel .workspace-tabs {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0;
  padding: 0;
  margin: 0 0 18px;
  border: 0;
  border-bottom: 1px solid #e1ddea;
  border-radius: 0;
  background: transparent;
  box-shadow: none;
}
.workspace-panel .workspace-tabs button,
.workspace-panel .workspace-tabs button:hover,
.workspace-panel .workspace-tabs button[aria-pressed="true"],
.workspace-panel .workspace-tabs button[aria-pressed="true"]:hover {
  position: relative;
  display: flex;
  flex-direction: row;
  align-items: center;
  justify-content: center;
  gap: 12px;
  min-width: 0;
  min-height: 78px;
  padding: 12px 8px 16px;
  border: 0;
  border-radius: 0;
  background: transparent;
  box-shadow: none;
  color: #343148;
  transform: none;
  text-align: left;
}
.workspace-panel .workspace-tabs button::after {
  content: "";
  position: absolute;
  bottom: -1px;
  left: 0;
  right: 0;
  height: 3px;
  border-radius: 3px 3px 0 0;
  background: #8170bd;
  opacity: 0;
  transition: opacity .18s ease;
}
.workspace-panel .workspace-tabs button[aria-pressed="true"]::after { opacity: 1; }
.workspace-panel .workspace-tabs button[aria-pressed="true"],
.workspace-panel .workspace-tabs button[aria-pressed="true"]:hover,
.workspace-panel .workspace-tabs button:hover { color: #65539c; }
.workspace-panel .workspace-tabs .workspace-tab-icon {
  width: 26px;
  height: 26px;
  flex: 0 0 26px;
  color: #818796;
}
.workspace-panel .workspace-tabs button[aria-pressed="true"] .workspace-tab-icon,
.workspace-panel .workspace-tabs button:hover .workspace-tab-icon { color: #7560b0; }
.workspace-panel .workspace-tabs .workspace-tab-copy {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}
.workspace-panel .workspace-tabs .workspace-tab-copy strong {
  font-size: 19px;
  font-weight: 600;
  line-height: 1.4;
}
.workspace-panel .workspace-tabs button small,
.workspace-panel .workspace-tabs button[aria-pressed="true"] small {
  margin: 0;
  font-size: 13px;
  font-weight: 400;
  line-height: 1.5;
  color: #716b82;
}
@media (max-width: 780px) {
  .dashboard-upload .magnet-copy::before { height: 96px; }
  .workspace-panel .workspace-tabs button { gap: 8px; min-height: 68px; }
  .workspace-panel .workspace-tabs .workspace-tab-copy strong { font-size: 16px; }
  .workspace-panel .workspace-tabs .workspace-tab-icon { width: 22px; height: 22px; flex-basis: 22px; }
}
@media (prefers-reduced-motion: reduce) {
  .workspace-panel .workspace-tabs button::after { transition: none; }
}


/* V3.19: Spacious workspace navigation and research composer */
.workspace-panel .workspace-tabs { margin-bottom: 22px; }
.workspace-panel .workspace-tabs button,
.workspace-panel .workspace-tabs button:hover,
.workspace-panel .workspace-tabs button[aria-pressed="true"],
.workspace-panel .workspace-tabs button[aria-pressed="true"]:hover {
  min-height: 108px; padding: 22px 12px 24px; gap: 16px;
}
.workspace-panel .workspace-tabs .workspace-tab-copy strong { font-size: 24px; font-weight: 700; }
.workspace-panel .workspace-tabs .workspace-tab-icon { width: 34px; height: 34px; flex-basis: 34px; }
.workspace-panel .workspace-tabs button small,
.workspace-panel .workspace-tabs button[aria-pressed="true"] small { font-size: 14px; }
.workspace-panel .workspace-quick h2,
.workspace-panel .research-composer-heading h2 {
  font-size: clamp(20px, 2vw, 26px); line-height: 1.4; font-weight: 700;
  color: #202238; letter-spacing: -.025em; margin: 0 0 8px;
}
.workspace-panel .agent-composer { gap: 18px; }
.research-composer-heading { padding-bottom: 18px; border-bottom: 1px solid #e8e7ed; }
.research-composer-heading p { margin: 0; font-size: 14px; line-height: 1.7; color: #64748b; }
.research-field-heading { display: flex; align-items: baseline; justify-content: space-between; gap: 8px 16px; flex-wrap: wrap; }
.research-field-heading h3 { margin: 0; font-size: 17px; font-weight: 600; color: #202a3b; }
.research-field-heading > span { color: #64748b; font-size: 13px; line-height: 1.6; }
.workspace-panel .research-mode-picker { display: grid; grid-template-columns: repeat(5,minmax(0,1fr)); gap: 5px; }
.workspace-panel .research-mode-picker button,
.workspace-panel .research-mode-picker button:hover,
.workspace-panel .research-mode-picker button.active {
  position: relative; display: flex; flex-direction: column; align-items: center;
  justify-content: center; text-align: center; min-width: 0; min-height: 116px;
  padding: 12px 4px 18px; gap: 7px; border: 0; border-radius: 10px;
  background: transparent; box-shadow: none; transform: none; color: #64748b;
}
.workspace-panel .research-mode-picker button:hover { background: #f6f4fa; }
.workspace-panel .research-mode-picker button.active { background: #eeebf8; color: #65539c; }
.workspace-panel .research-mode-picker button.active::after { content: ""; position: absolute; bottom: 7px; left: 50%; transform: translateX(-50%); width: 22px; height: 3px; border-radius: 3px; background: #8170bd; }
.workspace-panel .research-mode-picker svg { width: 25px; height: 25px; flex-shrink: 0; }
.workspace-panel .research-mode-picker strong { font-size: 16px; font-weight: 600; margin: 0; color: #202a3b; }
.workspace-panel .research-mode-picker button.active strong { color: #65539c; }
.workspace-panel .research-mode-picker button span { font-size: 12px; line-height: 1.45; color: #64748b; overflow-wrap: anywhere; }
.research-mode-note { display: flex; align-items: center; gap: 10px; padding: 11px 13px; margin-top: -6px; background: #f7f6fa; border-radius: 8px; font-size: 13px; line-height: 1.6; color: #656277; }
.research-mode-note svg { width: 18px; height: 18px; flex-shrink: 0; color: #8170bd; }
.research-goal-heading { margin-top: 5px; }
.workspace-panel .research-template-list { display: flex; flex-direction: column; gap: 0; }
.workspace-panel .research-template-list button,
.workspace-panel .research-template-list button:hover,
.workspace-panel .research-template-list button.active {
  display: flex; align-items: center; gap: 13px; min-height: 62px;
  padding: 12px 10px; text-align: left; background: transparent; border: 0;
  border-bottom: 1px solid #eeedf2; border-radius: 0; box-shadow: none; transform: none;
}
.workspace-panel .research-template-list button:last-child { border-bottom: 0; }
.workspace-panel .research-template-list button:hover { background: #f7f6fa; }
.workspace-panel .research-template-list .research-template-icon { width: 23px; height: 23px; flex-shrink: 0; color: #8170bd; }
.workspace-panel .research-template-copy { flex: 1; min-width: 0; }
.workspace-panel .research-template-copy strong { font-size: 15px; font-weight: 600; margin-bottom: 4px; color: #202a3b; }
.workspace-panel .research-template-copy > span { font-size: 13px; color: #64748b; }
.workspace-panel .research-template-list button.active strong { color: #65539c; }
.workspace-panel .research-template-indicator { width: 19px; height: 19px; flex-shrink: 0; color: #8170bd; }
.workspace-panel .research-mode-picker button:focus-visible,
.workspace-panel .research-template-list button:focus-visible { outline: 2px solid #8170bd; outline-offset: 2px; }
.research-submit-row { display: flex; justify-content: flex-end; }
.research-submit-row .agent-run-btn { display: inline-flex; align-items: center; justify-content: center; gap: 12px; width: auto; min-width: 164px; border-radius: 9px; }
.research-submit-row svg { width: 19px; height: 19px; }
@media (max-width: 780px) {
  .workspace-panel .workspace-tabs button,
  .workspace-panel .workspace-tabs button:hover,
  .workspace-panel .workspace-tabs button[aria-pressed="true"],
  .workspace-panel .workspace-tabs button[aria-pressed="true"]:hover { min-height: 90px; padding: 14px 5px 18px; gap: 8px; }
  .workspace-panel .workspace-tabs .workspace-tab-copy strong { font-size: 19px; }
  .workspace-panel .workspace-tabs .workspace-tab-icon { width: 25px; height: 25px; flex-basis: 25px; }
  .workspace-panel .workspace-tabs button small { font-size: 12px; }
}
.workspace-panel .agent-composer { container-type: inline-size; }
@container (max-width: 440px) {
  .workspace-panel .research-mode-picker { grid-template-columns: repeat(3,minmax(0,1fr)); }
  .workspace-panel .research-mode-picker button { min-height: 98px; }
}

.engineering-preview .engineering-link{display:flex;align-items:center;gap:15px;width:100%;border:0;border-bottom:1px solid #eeeaf4;background:none;padding:17px 4px;text-align:left;color:#7561ae;cursor:pointer}.engineering-link>span:nth-child(2){flex:1;min-width:0}.engineering-link strong,.engineering-link small{display:block}.engineering-link strong{font-size:1rem;color:#343047}.engineering-link small{font-size:.8rem;color:#777486;margin-top:4px}.engineering-link:hover{background:#f5f1fa}.product-rail .rail-button,.product-rail .rail-logo{flex-shrink:0}

/* V3.22.2 — one compact rail; floating menu does not affect layout */
.product-rail{width:68px;padding:12px 8px;gap:10px;overflow:visible;align-items:center}
.product-rail .rail-logo,.product-rail .rail-button{width:46px;height:46px;border-radius:13px;flex-shrink:0}
.product-rail .rail-logo{margin-bottom:8px;color:#8975cb}
.product-rail .rail-main-nav{display:flex;flex-direction:column;align-items:center;gap:9px;width:100%}
.product-rail .rail-nav-button{color:#686878;background:transparent;transition:background .16s ease,color .16s ease}
.product-rail .rail-nav-button svg,.product-rail .rail-logout svg{width:24px;height:24px;stroke-width:1.65}
.product-rail .rail-nav-button:hover,.product-rail .rail-nav-button.active{background:#eae5f8;color:#7058b5}
.product-rail .rail-engineering-shell{position:relative;width:100%;display:flex;justify-content:center}
.product-rail .rail-engineering-popover{position:absolute;left:100%;top:0;z-index:105;width:182px;padding:7px;border:1px solid #e7e1f0;border-radius:13px;background:#fff;box-shadow:0 10px 30px #35235c20;display:grid;gap:3px}
.product-rail .rail-engineering-popover button{display:flex;align-items:center;gap:10px;padding:11px 12px;border:0;border-radius:8px;background:none;color:#625a73;font:inherit;font-size:13px;text-align:left;cursor:pointer}
.product-rail .rail-engineering-popover button svg{width:20px;height:20px;flex-shrink:0}
.product-rail .rail-engineering-popover button:hover,.product-rail .rail-engineering-popover button.active{background:#f0ebfa;color:#7058b5}
.product-rail .rail-account{margin-top:auto;border:0;padding-top:8px}
.product-rail button:focus-visible{outline:2px solid #8d79c6;outline-offset:-2px}
.rail-pop-enter-active,.rail-pop-leave-active{transition:opacity .15s ease,transform .15s ease}
.rail-pop-enter-from,.rail-pop-leave-to{opacity:0;transform:translateX(-4px)}
@media(max-width:780px){.product-rail{width:50px;padding:8px 3px}.product-rail .rail-button,.product-rail .rail-logo{width:40px;height:40px}.product-rail .rail-nav-button svg,.product-rail .rail-logout svg{width:22px;height:22px}}
@media(max-height:550px){.product-rail .rail-main-nav{gap:3px}.product-rail .rail-button,.product-rail .rail-logo{height:36px}.product-rail .rail-logo{margin-bottom:0}.product-rail .rail-engineering-popover{top:auto;bottom:0}}
/* Stable disclosure controls across existing workspace and ledger components. */
.app-stage :is(.agent-inspector,.workspace-card,.skills-preview,.run-inspector,.receipt-row,.ledger-history) details>summary,
.app-stage :is(.run-inspector,.receipt-row,.ledger-history,.workspace-card) >summary{list-style:none;position:relative;padding-right:38px;min-height:38px;box-sizing:border-box}
.app-stage :is(.agent-inspector,.workspace-card,.skills-preview,.run-inspector,.receipt-row,.ledger-history) summary::-webkit-details-marker{display:none}
.app-stage :is(.agent-inspector,.workspace-card,.skills-preview,.run-inspector,.receipt-row,.ledger-history) summary::marker{content:''}
.app-stage :is(.agent-inspector,.workspace-card,.skills-preview,.run-inspector,.receipt-row,.ledger-history) details>summary::after,
.app-stage :is(.run-inspector,.receipt-row,.ledger-history,.workspace-card)>summary::after{content:'';position:absolute;right:12px;top:50%;width:9px;height:9px;border-right:2px solid #8170b5;border-bottom:2px solid #8170b5;transform:translateY(-70%) rotate(45deg);transition:transform .18s ease;pointer-events:none}
.app-stage :is(.agent-inspector,.workspace-card,.skills-preview,.run-inspector,.receipt-row,.ledger-history) details[open]>summary::after,
.app-stage details[open]:is(.run-inspector,.receipt-row,.ledger-history,.workspace-card)>summary::after{content:'';transform:translateY(-30%) rotate(225deg)}
@media(prefers-reduced-motion:reduce){.rail-pop-enter-active,.rail-pop-leave-active,.product-rail button,.app-stage summary::after{transition:none!important}}

/* V3.22.3 — consistent optical size across main navigation */
.product-rail .rail-main-nav>.rail-nav-button,.product-rail .rail-engineering-trigger{display:grid;place-items:center}
.product-rail .rail-nav-button>svg,.product-rail .rail-logout>svg{width:24px;height:24px;stroke-width:1.65;stroke-linecap:round;stroke-linejoin:round;flex-shrink:0;display:block}
@media(max-width:780px){.product-rail .rail-nav-button>svg,.product-rail .rail-logout>svg{width:22px;height:22px}}
/* V3.22.4 — rounded navigation icon family */
.product-rail .rail-nav-button>svg,.product-rail .rail-logout>svg{stroke-width:1.9;stroke-linecap:round;stroke-linejoin:round}
.product-rail .rail-engineering-popover button svg{stroke-width:1.9;stroke-linecap:round;stroke-linejoin:round}

/* === v3.22.7 workspace refinement === */
.workspace-panel .workspace-tabs {
  display: grid;
  grid-template-columns: repeat(2, minmax(240px, 360px));
  justify-content: start;
  gap: 16px;
  margin-bottom: 18px;
}
.workspace-panel .workspace-tabs button,
.workspace-panel .workspace-tabs button:hover,
.workspace-panel .workspace-tabs button[aria-pressed="true"],
.workspace-panel .workspace-tabs button[aria-pressed="true"]:hover {
  min-height: 78px;
  padding: 14px 18px 14px;
  border-radius: 16px;
}
.workspace-panel .workspace-tabs .workspace-tab-copy strong {
  font-size: 18px;
  font-weight: 700;
}
.workspace-panel .workspace-tabs .workspace-tab-icon {
  width: 28px;
  height: 28px;
  flex-basis: 28px;
}
.workspace-panel .workspace-tabs button small,
.workspace-panel .workspace-tabs button[aria-pressed="true"] small {
  font-size: 13px;
  line-height: 1.45;
}
.workspace-quick-intro p {
  margin-top: 6px;
  color: var(--ui-secondary);
  line-height: 1.7;
}
.workspace-question-actions {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
}
.workspace-helper-text {
  color: var(--ui-secondary);
  margin-top: 10px;
}
.workspace-answer-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 12px;
}
.workspace-answer-head h3 {
  margin-bottom: 6px;
}
.workspace-answer-head p {
  margin: 0;
  color: var(--ui-secondary);
  line-height: 1.7;
}
.answer-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 8px 12px;
  border-radius: 999px;
  background: #f0ebff;
  color: #6f5db2;
  border: 1px solid #dfd5ff;
  font-size: 12px;
  font-weight: 700;
  white-space: nowrap;
}
.workspace-runtime-overview {
  margin-top: 24px;
  padding-top: 20px;
  border-top: 1px solid #ece7f7;
}
.runtime-overview-head h4 {
  margin: 0 0 6px;
  font-size: 18px;
  font-weight: 700;
  color: var(--ui-text);
}
.runtime-overview-head p {
  margin: 0 0 14px;
  color: var(--ui-secondary);
  line-height: 1.7;
}
.runtime-overview-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
}
.runtime-overview-card {
  padding: 18px;
  border: 1px solid #e8e2f4;
  border-radius: 16px;
  background: linear-gradient(180deg, #fcfbff 0%, #f7f4fd 100%);
}
.runtime-kicker {
  display: inline-block;
  margin-bottom: 12px;
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.08em;
  color: #8877ba;
}
.runtime-chip-row {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 14px;
}
.runtime-chip {
  display: inline-flex;
  align-items: center;
  padding: 8px 12px;
  border-radius: 999px;
  background: #efeafd;
  color: #5e52a0;
  font-size: 13px;
  font-weight: 600;
}
.runtime-chip.muted {
  background: #f3f4f7;
  color: #7d8390;
}
.runtime-card-copy {
  margin: 0 0 14px;
  color: var(--ui-secondary);
  line-height: 1.7;
}
.runtime-detail {
  border-top: 1px solid #ece7f7;
  padding-top: 12px;
}
.runtime-detail summary {
  cursor: pointer;
  list-style: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  font-weight: 600;
  color: #5f54a4;
  user-select: none;
}
.runtime-detail summary::-webkit-details-marker {
  display: none;
}
.runtime-detail summary::after {
  content: '⌄';
  font-size: 16px;
  transition: transform .2s ease;
}
.runtime-detail[open] summary::after {
  transform: rotate(180deg);
}
.runtime-detail > :not(summary) {
  margin-top: 14px;
}
.runtime-note {
  display: block;
  margin-top: 14px;
  color: var(--ui-secondary);
  line-height: 1.7;
}
@media (max-width: 980px) {
  .workspace-panel .workspace-tabs {
    grid-template-columns: 1fr 1fr;
  }
  .runtime-overview-grid {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 720px) {
  .workspace-panel .workspace-tabs {
    grid-template-columns: 1fr;
  }
  .workspace-panel .workspace-tabs button,
  .workspace-panel .workspace-tabs button:hover,
  .workspace-panel .workspace-tabs button[aria-pressed="true"],
  .workspace-panel .workspace-tabs button[aria-pressed="true"]:hover {
    min-height: 72px;
    padding: 12px 14px;
  }
  .workspace-answer-head {
    flex-direction: column;
    align-items: flex-start;
  }
}


/* Compact workspace navigation */
.workspace-panel .workspace-tabs{grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin-bottom:16px}
.workspace-panel .workspace-tabs button,.workspace-panel .workspace-tabs button:hover,.workspace-panel .workspace-tabs button[aria-pressed="true"],.workspace-panel .workspace-tabs button[aria-pressed="true"]:hover{min-height:60px;padding:8px 12px 12px;gap:10px}
.workspace-panel .workspace-tabs .workspace-tab-copy strong{font-size:17px}.workspace-panel .workspace-tabs .workspace-tab-icon{width:24px;height:24px;flex-basis:24px}.workspace-panel .workspace-tabs button small,.workspace-panel .workspace-tabs button[aria-pressed="true"] small{font-size:12px}
@media(max-width:560px){.workspace-panel .workspace-tabs button small{display:none}.workspace-panel .workspace-tabs .workspace-tab-copy strong{font-size:15px}}

/* Shared typography for both workspace modes. */
.workspace-panel .workspace-mode-heading {
  margin: 0;
  padding: 0 0 16px;
  border-bottom: 1px solid #e8e7ed;
}
.workspace-panel .workspace-mode-heading h2 {
  font-family: inherit;
  font-size: 24px;
  font-weight: 700;
  line-height: 1.4;
  letter-spacing: -.025em;
  color: #202437;
  margin: 0 0 8px;
  padding: 0;
}
.workspace-panel .workspace-mode-heading p {
  font-family: inherit;
  font-size: 14px;
  font-weight: 400;
  line-height: 1.7;
  letter-spacing: normal;
  color: #747b89;
  margin: 0;
  padding: 0;
}
.workspace-panel .workspace-quick-intro { margin-bottom: 18px; }
@media (max-width: 560px) {
  .workspace-panel .workspace-mode-heading h2 { font-size: 20px; }
  .workspace-panel .workspace-mode-heading p { font-size: 13px; }
}

/* Step 185: precise cancellation, same purple-white visual language. */
.workspace-panel .workspace-question-actions { align-items:center; gap:10px; flex-wrap:wrap; }
.workspace-panel .workspace-question-actions .agent-run-btn { flex:1; width:auto; min-width:140px; }
.quick-stop-btn { display:inline-flex;align-items:center;justify-content:center;gap:7px;min-height:42px;padding:9px 15px;border:1px solid #cfc4e5;border-radius:9px;background:#f5f1fb;color:#7965ad;font:inherit;font-weight:600;white-space:nowrap;cursor:pointer; }
.quick-stop-btn svg { width:18px;height:18px;flex:none; }
.quick-stop-btn:hover:not(:disabled) { background:#ece5f8;border-color:#aa99ce; }
.quick-stop-btn:disabled { opacity:.62;cursor:default; }
.quick-stop-btn:focus-visible {outline:2px solid #8974bf;outline-offset:2px;}

/* V3.23: equal-height homepage cards, quiet navigation, matching mode selectors. */
.dashboard-grid.home-dashboard { align-items: stretch; }
.dashboard-grid.home-dashboard > #video-library,
.dashboard-grid.home-dashboard > .engineering-preview { align-self: stretch; height: auto; margin: 0; min-width: 0; box-sizing: border-box; }
.dashboard-grid.home-dashboard > #video-library { display: flex; flex-direction: column; }
#video-library .view-all { display: inline-flex; align-items: center; gap: 5px; }
.engineering-preview .engineering-link { border-radius: 8px; padding: 17px 4px; transition: background .18s ease; }
.engineering-preview .engineering-link:last-of-type { border-bottom: 0; }
.engineering-preview .engineering-link:hover { background: #f5f2fb; }
.engineering-preview .engineering-chevron { display: grid; place-items: center; width: 28px; height: 28px; flex: 0 0 28px; border-radius: 50%; background: #f0ecfa; color: #7561ae; transition: background .18s ease; }
.engineering-preview .engineering-link:hover .engineering-chevron { background: #e6def7; }
.engineering-preview .engineering-link:focus-visible { outline: 2px solid #8974bf; outline-offset: 2px; }
#video-library .library-entry-actions .library-primary { padding: 7px 10px; min-height: 36px; border-radius: 9px; background: #f4f1fa; }
#video-library .library-entry-actions .library-primary:not(:disabled):hover { background: #ebe5f8; border-radius: 9px; }
#video-library .library-entry-actions .library-primary:disabled { background: transparent; }
.workspace-panel .workspace-suggestions { display: grid; grid-template-columns: repeat(3,minmax(0,1fr)); gap: 5px; margin: 0 0 18px; }
.workspace-panel .workspace-suggestions button,
.workspace-panel .workspace-suggestions button:hover:not(:disabled),
.workspace-panel .workspace-suggestions button.active { position: relative; display: flex; flex-direction: column; align-items: center; justify-content: center; text-align: center; min-width: 0; min-height: 116px; padding: 12px 4px 18px; gap: 7px; border: 0; border-radius: 10px; background: transparent; box-shadow: none; transform: none; color: #64748b; }
.workspace-panel .workspace-suggestions button:hover:not(:disabled) { background: #f6f4fa; }
.workspace-panel .workspace-suggestions button.active { background: #eeebf8; color: #65539c; }
.workspace-panel .workspace-suggestions button.active::after { content: ''; position: absolute; bottom: 7px; left: 50%; transform: translateX(-50%); width: 22px; height: 3px; border-radius: 3px; background: #8170bd; }
.workspace-panel .workspace-suggestions svg { width: 25px; height: 25px; flex-shrink: 0; }
.workspace-panel .workspace-suggestions strong { font-size: 16px; font-weight: 600; color: #202a3b; line-height: 1.4; }
.workspace-panel .workspace-suggestions button.active strong { color: #65539c; }
.workspace-panel .workspace-suggestions button span { font-size: 12px; line-height: 1.45; color: #64748b; overflow-wrap: anywhere; }
.workspace-panel .workspace-suggestions button:focus-visible { outline: 2px solid #8974bf; outline-offset: 2px; }
.workspace-panel .workspace-suggestions button:disabled { opacity: .55; cursor: not-allowed; }
@media(max-width:560px) { .workspace-panel .workspace-suggestions button { min-height: 98px; } .workspace-panel .workspace-suggestions strong { font-size: 13px; } }


/* V3.23.2 — playback action toolbar */
.video-detail-page .video-detail-actions { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:12px 20px; padding:14px 0 4px; border-top:1px solid #ececf1; }
.video-detail-page .playback-utilities { display:flex; align-items:center; flex-wrap:wrap; gap:8px; }
.video-detail-page .video-detail-actions button { display:inline-flex; align-items:center; justify-content:center; gap:9px; width:auto; min-height:44px; padding:10px 16px; border:0; border-radius:9px; background:transparent; color:#475569; font-size:14px; font-weight:500; line-height:1.5; box-shadow:none; white-space:nowrap; cursor:pointer; }
.video-detail-page .video-detail-actions button svg { width:21px; height:21px; flex-shrink:0; }
.video-detail-page .video-detail-actions .playback-utilities button:hover:not(:disabled) { background:#f3f4f6; color:#202a3b; border:0; }
.video-detail-page .video-detail-actions .video-research-entry { background:#7561ae; color:#fff; font-weight:600; padding:11px 20px; border:0; margin-left:auto; }
.video-detail-page .video-detail-actions .video-research-entry:hover:not(:disabled) { background:#65529c; color:#fff; border:0; }
.video-detail-page .video-detail-actions button:focus-visible { outline:2px solid #8974bf; outline-offset:3px; }
.video-detail-page .video-detail-actions button:disabled { opacity:.55; cursor:not-allowed; }
@media(max-width:560px) { .video-detail-page .video-detail-actions { justify-content:flex-start; } .video-detail-page .video-detail-actions .video-research-entry { margin-left:0; } .video-detail-page .video-detail-actions button { padding:9px 11px; font-size:13px; } }

/* V3.23.3 — borderless video back action */
.video-detail-page .video-back, .app-stage .video-back {
  border: 0; background: transparent; box-shadow: none;
  border-radius: 0; padding: 6px 0; color: #7561ae;
  transition: color .18s ease;
}
.app-stage .video-back:hover { background: transparent; box-shadow: none; color: #51408b; }
.app-stage .video-back:focus-visible { outline: 2px solid #8974bf; outline-offset: 4px; }

/* V3.23.4 — balanced playback action strip */
.video-detail-page .video-back {display:inline-flex;align-items:center;justify-self:start;gap:5px;font-weight:500;color:#697184;min-height:32px;}
.video-detail-page .video-back:hover {color:#65539c;}
.video-detail-page .video-detail-actions {display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:0;padding:12px 0 0;border-top:1px solid #eeedf2;align-items:stretch;}
.video-detail-page .video-detail-actions button,.video-detail-page .video-detail-actions .video-research-entry {position:relative;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:9px;min-height:76px;width:100%;margin:0;padding:12px 4px;border:0;border-radius:10px;background:transparent;color:#536174;font-size:14px;font-weight:500;box-shadow:none;white-space:normal;text-align:center;transform:none;}
.video-detail-page .video-detail-actions button svg {width:25px;height:25px;}
.video-detail-page .video-detail-actions button+button::before {content:'';position:absolute;left:0;top:22%;height:56%;width:1px;background:#eceaf1;pointer-events:none;}
.video-detail-page .video-detail-actions .video-research-entry {color:#6955a5;font-weight:600;}
.video-detail-page .video-detail-actions button:hover:not(:disabled),.video-detail-page .video-detail-actions .video-research-entry:hover:not(:disabled) {background:#f6f4fa;color:#65539c;border:0;box-shadow:none;transform:none;}
.video-detail-page .playback-loading-placeholder {aspect-ratio:16/9;max-height:65vh;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:12px;background:#f7f7fa;border-radius:12px;color:#737b89;font-size:14px;}
.playback-spinner {width:26px;height:26px;border:2px solid #e5e1ef;border-top-color:#8974bf;border-radius:50%;animation:playback-spin .8s linear infinite;}
@keyframes playback-spin {to{transform:rotate(360deg)}}
@media(prefers-reduced-motion:reduce){.playback-spinner{animation:none}}
@media(max-width:560px){.video-detail-page .video-detail-actions button,.video-detail-page .video-detail-actions .video-research-entry{font-size:12px;min-height:70px;}.video-detail-page .video-detail-actions button svg{width:22px;height:22px;}}

/* V3.23.5 — compact, centered quick actions and balanced question input */
.workspace-panel .workspace-quick .workspace-suggestions {
  width: 84%; max-width: 720px; margin: 0 auto 16px;
  grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px;
}
.workspace-panel .workspace-quick .workspace-suggestions button,
.workspace-panel .workspace-quick .workspace-suggestions button:hover:not(:disabled),
.workspace-panel .workspace-quick .workspace-suggestions button.active {
  min-height: 88px; padding: 8px 4px 13px; gap: 4px;
}
.workspace-panel .workspace-quick .workspace-suggestions svg { width: 22px; height: 22px; }
.workspace-panel .workspace-quick .workspace-suggestions strong { font-size: 15px; line-height: 1.4; }
.workspace-panel .workspace-quick .workspace-suggestions button span { font-size: 12px; line-height: 1.4; }
.workspace-panel .workspace-quick .workspace-suggestions button.active::after { bottom: 4px; }
.workspace-panel .workspace-quick .workspace-question textarea {
  box-sizing: border-box; width: 100%; height: 150px; min-height: 150px;
  padding: 16px; resize: vertical;
}
@media (max-width: 560px) {
  .workspace-panel .workspace-quick .workspace-suggestions { width: 100%; gap: 4px; }
  .workspace-panel .workspace-quick .workspace-suggestions strong { font-size: 13px; }
  .workspace-panel .workspace-quick .workspace-suggestions button span { font-size: 11px; }
  .workspace-panel .workspace-quick .workspace-question textarea { height: 140px; min-height: 140px; }
}
</style>
