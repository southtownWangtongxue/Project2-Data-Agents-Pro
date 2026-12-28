import { defineConfig } from 'vitepress'

export default defineConfig({
  title: 'DataAgent Pro',
  description: '智能业务数据交互平台文档',
  lang: 'zh-CN',
  // 归档正文可能含过期相对资源，不参与站点构建；仅 archive/index.md 作为索引
  srcExclude: [
    'archive/reference/**',
    'archive/plans/**',
    'archive/root/**',
    'archive/qa/**',
    'archive/handover/**',
    'archive/tests/**',
    'superpowers/**',
  ],
  ignoreDeadLinks: [
    /^https?:\/\/localhost/,
    '/archive/index',
  ],
  themeConfig: {
    nav: [
      { text: '首页', link: '/' },
      { text: '上手', link: '/guide/quick-start' },
      { text: '理解系统', link: '/guide/architecture' },
      { text: '使用与集成', link: '/api/introduction' },
      { text: '知识库', link: '/knowledge/openwiki' },
      { text: '二次开发', link: '/develop/frontend-dev' },
      { text: '归档', link: '/archive/' },
    ],
    sidebar: {
      '/guide/': [
        {
          text: '上手',
          items: [
            { text: '快速开始', link: '/guide/quick-start' },
            { text: 'Docker 部署', link: '/guide/deployment' },
          ],
        },
        {
          text: '理解系统',
          items: [
            { text: '架构设计', link: '/guide/architecture' },
            { text: '运行时与流式协议', link: '/guide/runtime' },
          ],
        },
      ],
      '/api/': [
        {
          text: '使用与集成',
          items: [
            { text: 'API 鉴权与访问控制', link: '/api/introduction' },
            { text: '对话与审批接口', link: '/api/chat-api' },
            { text: '安全机制与审批流', link: '/advanced/security' },
            { text: 'RAG 与知识库配置', link: '/advanced/rag-config' },
            { text: '数据库接入与方言扩展', link: '/advanced/database-access' },
          ],
        },
      ],
      '/advanced/': [
        { text: 'API 鉴权', link: '/api/introduction' },
        { text: '对话与审批接口', link: '/api/chat-api' },
        { text: '安全机制与审批流', link: '/advanced/security' },
        { text: 'RAG 与知识库配置', link: '/advanced/rag-config' },
        { text: '数据库接入与方言扩展', link: '/advanced/database-access' },
      ],
      '/knowledge/': [
        {
          text: '知识库',
          items: [
            { text: 'OpenWiki GitOps', link: '/knowledge/openwiki' },
            { text: '空间与权限', link: '/knowledge/permissions' },
            { text: 'RAG 与知识库配置', link: '/advanced/rag-config' },
          ],
        },
      ],
      '/develop/': [
        {
          text: '二次开发',
          items: [
            { text: '前端开发指南', link: '/develop/frontend-dev' },
            { text: 'Agent 开发指南', link: '/develop/agent-dev' },
            { text: '文档系统与写作规范', link: '/develop/documentation' },
            { text: '对话界面对齐官方样板间', link: '/reference/chat-ui-playground-alignment' },
          ],
        },
      ],
      '/reference/': [
        { text: '对话界面对齐官方样板间', link: '/reference/chat-ui-playground-alignment' },
        { text: '归档说明', link: '/archive/' },
      ],
      '/archive/': [
        { text: '归档说明', link: '/archive/' },
      ],
    },
    socialLinks: [
      { icon: 'github', link: 'https://github.com/southtownWangtongxue/Project2-Data-Agents-Pro' },
    ],
  },
})
