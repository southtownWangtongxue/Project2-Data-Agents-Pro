/**
 * pages/Login.tsx —— 登录页(2026-10-20 重做)
 *
 * 从「单列窄卡片」改为**左右分栏**:
 * - 左:品牌主张(LOGO / 扫光标题 / 逐词浮现简介 / 4 项能力清单)+ 版本信息
 * - 右:登录卡(标题区 / 内联错误条 / 图标输入 / 记住账号 / 渐变主按钮 / 页脚)
 * - 窄屏(<lg)自动折叠为单列:品牌压缩进卡片顶部
 *
 * 视觉:延续驾驶舱单深色(Aurora 极光 + 径向辉光 + 网格遮罩),
 * 卡片用 SpotlightCard 聚光表面;文案层级靠字号/明度区分,不加分隔线。
 */
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, Checkbox, Form, Input, App as AntApp } from 'antd'
import Aurora from '@/components/bits/Aurora'
import Icon, { type IconName } from '@/components/bits/Icon'
import ShinyText from '@/components/bits/reactbits/ShinyText'
import BlurText from '@/components/bits/reactbits/BlurText'
import SpotlightCard from '@/components/bits/reactbits/SpotlightCard'
import { useAuthStore } from '@/stores/auth'

/** README 项目定位 */
const INTRO = '面向业务人员的多智能体数据分析平台 · 用自然语言对话即可查询、分析与可视化企业数据'

/** 能力清单:图标 + 标题 + 一句说明 */
const FEATURES: { icon: IconName; title: string; desc: string }[] = [
  { icon: 'database', title: 'Text-to-SQL', desc: '自然语言直连业务库' },
  { icon: 'flowChart', title: '多智能体协作', desc: '分析 / 检索 / 报告分工' },
  { icon: 'shieldCheck', title: '人工审批', desc: '写操作二次确认' },
  { icon: 'speed', title: '流式响应', desc: '思考与工具过程可见' },
]

const REMEMBER_KEY = 'rememberUserName'

export default function Login() {
  const [form] = Form.useForm()
  const navigate = useNavigate()
  const { login, loading } = useAuthStore()
  const { message } = AntApp.useApp()
  const [err, setErr] = useState('')
  const [remember, setRemember] = useState(() => !!localStorage.getItem(REMEMBER_KEY))

  const initialValues = useMemo(
    () => ({ user_name: localStorage.getItem(REMEMBER_KEY) || '' }),
    [],
  )

  const onFinish = async (values: { user_name: string; password: string }) => {
    setErr('')
    try {
      await login(values.user_name, values.password)
      if (remember) localStorage.setItem(REMEMBER_KEY, values.user_name)
      else localStorage.removeItem(REMEMBER_KEY)
      navigate('/chat', { replace: true })
    } catch (e) {
      const text = (e as Error).message || '登录失败'
      setErr(text)
      message.error(text)
    }
  }

  /* 品牌区:桌面端左栏 / 窄屏卡片顶部复用 */
  const brand = (
    <div className="flex flex-col gap-5">
      <div className="flex items-center gap-4">
        <div
          className="w-14 h-14 rounded-2xl flex items-center justify-center flex-shrink-0"
          style={{
            background: 'linear-gradient(145deg, rgba(139,111,255,0.22), rgba(139,111,255,0.06))',
            border: '1px solid rgba(139,111,255,0.35)',
            boxShadow: '0 10px 32px rgba(112,86,248,0.28), inset 0 1px 0 rgba(255,255,255,0.10)',
          }}
        >
          <img src="/logo.png" alt="DataAgent Pro" width={34} height={34} className="rounded-lg" />
        </div>
        <div>
          <ShinyText
            text="DataAgent Pro"
            color="#E6EDF3"
            shineColor="#C4B5FD"
            speed={2.6}
            delay={1.2}
            shineWidth={28}
            softness={0.9}
            glow={0.35}
            className="text-[26px] font-semibold tracking-tight leading-tight"
          />
          <div className="text-[12.5px] text-[var(--text-3)] mt-0.5">智能业务数据交互平台</div>
        </div>
      </div>

      <BlurText
        className="text-[13.5px] leading-[1.9] text-[var(--text-2)] max-w-[420px]"
        text={INTRO}
        trigger="load"
        animateBy="words"
        delay={70}
        stepDuration={0.4}
        blur={8}
        distance={20}
        effect="blur"
        staggerFrom="start"
      />

      <div className="grid grid-cols-2 gap-x-6 gap-y-4 max-w-[440px]">
        {FEATURES.map(f => (
          <div key={f.title} className="flex items-start gap-2.5">
            <span
              className="w-7 h-7 rounded-lg flex items-center justify-center flex-shrink-0 mt-0.5"
              style={{ background: 'rgba(139,111,255,0.10)', border: '1px solid rgba(139,111,255,0.20)' }}
            >
              <Icon name={f.icon} size={14} color="var(--brand-light)" />
            </span>
            <span className="min-w-0">
              <span className="block text-[12.5px] text-[var(--text-1)] font-medium">{f.title}</span>
              <span className="block text-[11.5px] text-[var(--text-3)] mt-0.5">{f.desc}</span>
            </span>
          </div>
        ))}
      </div>

      <div className="mono text-[11px] text-[var(--text-3)] opacity-70 pt-1">
        v0.1.0 · 内部平台 · 仅授权账号可访问
      </div>
    </div>
  )

  const formBody = (
    <>
      {/* 标题区 */}
      <div className="mb-6">
        <h1 className="text-[19px] font-semibold text-[var(--text-1)] leading-tight">登录</h1>
        <p className="text-[12.5px] text-[var(--text-3)] mt-1">使用平台账号进入数据工作台</p>
      </div>

      {/* 内联错误条(与 toast 并存:错误停留可见,不随 toast 消失) */}
      {err && (
        <div
          className="flex items-start gap-2 px-3 py-2 rounded-lg mb-4 text-[12px]"
          style={{
            background: 'rgba(255,90,90,0.08)',
            border: '1px solid rgba(255,90,90,0.28)',
            color: 'var(--danger, #ff6b6b)',
          }}
          role="alert"
        >
          <Icon name="warn" size={13} className="mt-0.5 flex-shrink-0" />
          <span className="leading-relaxed">{err}</span>
        </div>
      )}

      <Form form={form} layout="vertical" onFinish={onFinish} initialValues={initialValues} requiredMark={false}>
        <Form.Item
          name="user_name"
          label={<span className="text-[12px] text-[var(--text-3)]">账号</span>}
          rules={[{ required: true, message: '请输入账号' }]}
        >
          <Input
            size="large"
            placeholder="用户名"
            autoFocus
            autoComplete="username"
            prefix={<Icon name="user" size={14} color="var(--text-3)" />}
            style={{ height: 42 }}
          />
        </Form.Item>

        <Form.Item
          name="password"
          label={<span className="text-[12px] text-[var(--text-3)]">密码</span>}
          rules={[{ required: true, message: '请输入密码' }]}
        >
          <Input.Password
            size="large"
            placeholder="密码"
            autoComplete="current-password"
            prefix={<Icon name="shield" size={14} color="var(--text-3)" />}
            style={{ height: 42 }}
          />
        </Form.Item>

        {/* 记住账号 + 忘记密码提示 */}
        <div className="flex items-center justify-between mb-4 -mt-1">
          <Checkbox
            checked={remember}
            onChange={e => setRemember(e.target.checked)}
            style={{ fontSize: 12.5 }}
          >
            <span className="text-[12.5px] text-[var(--text-2)]">记住账号</span>
          </Checkbox>
          <span className="text-[12px] text-[var(--text-3)]">忘记密码请联系管理员</span>
        </div>

        <Button
          type="primary"
          htmlType="submit"
          size="large"
          block
          loading={loading}
          className="login-submit"
          style={{
            background: 'linear-gradient(135deg, #7056F8 0%, #8B6FFF 100%)',
            borderColor: 'transparent',
            height: 44,
            fontSize: 14,
            letterSpacing: '0.04em',
            boxShadow: '0 8px 24px -6px rgba(112,86,248,0.6)',
          }}
        >
          登 录
        </Button>
      </Form>

      <div className="mt-6 text-center text-[11.5px] text-[var(--text-3)] opacity-80">
        首次使用请由管理员开通账号
      </div>
    </>
  )

  return (
    <div className="login-page relative h-full w-full overflow-y-auto flex px-4 py-8 sm:py-10">
      {/* 背景层固定(不随内容滚动) */}
      <div aria-hidden className="pointer-events-none fixed inset-0">
        <Aurora />

        {/* 氛围层:左上品牌紫辉光 + 右下冷色辉光 + 细网格(不抢内容) */}
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0"
          style={{
            background:
              'radial-gradient(900px 520px at 18% 12%, rgba(112,86,248,0.16), transparent 62%),' +
              'radial-gradient(760px 480px at 86% 88%, rgba(56,189,248,0.08), transparent 60%)',
          }}
        />
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 opacity-[0.35]"
          style={{
            backgroundImage:
              'linear-gradient(to right, rgba(255,255,255,0.035) 1px, transparent 1px),' +
              'linear-gradient(to bottom, rgba(255,255,255,0.035) 1px, transparent 1px)',
            backgroundSize: '64px 64px',
            maskImage: 'radial-gradient(ellipse at 50% 40%, #000 30%, transparent 78%)',
            WebkitMaskImage: 'radial-gradient(ellipse at 50% 40%, #000 30%, transparent 78%)',
          }}
        />
      </div>

      <div className="relative m-auto w-full max-w-[1040px] grid lg:grid-cols-[1fr_416px] gap-10 lg:gap-16 items-center rise-in">
        {/* 左侧品牌区(窄屏隐藏,内容压缩进卡片) */}
        <div className="hidden lg:block">{brand}</div>

        {/* 登录卡 */}
        <div className="w-full max-w-[416px] mx-auto lg:mx-0">
          <SpotlightCard
            spotlightColor="#8B6FFF"
            intensity={0.2}
            spotlightSize={360}
            proximity={140}
            borderGlow={0.7}
            className="p-7 sm:p-8 shadow-2xl backdrop-blur"
            style={{
              ['--spotlight-card-surface' as string]: 'var(--cockpit-800)',
              ['--spotlight-card-border' as string]: 'var(--border)',
              borderRadius: 18,
            }}
          >
            {/* 窄屏品牌头 */}
            <div className="lg:hidden mb-6">
              <div className="flex items-center gap-3">
                <img src="/logo.png" alt="DataAgent Pro" width={40} height={40} className="rounded-xl" />
                <div>
                  <div className="text-[17px] font-semibold text-[var(--text-1)]">DataAgent Pro</div>
                  <div className="text-[11.5px] text-[var(--text-3)]">智能业务数据交互平台</div>
                </div>
              </div>
            </div>

            {formBody}
          </SpotlightCard>
        </div>
      </div>
    </div>
  )
}
