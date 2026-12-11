import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { defaultSystemFeatures } from '@/types/feature'
import AutoSetup from '../page'

const mocks = vi.hoisted(() => ({
  replace: vi.fn(),
  redirect: vi.fn(() => { throw new Error('NEXT_REDIRECT') }),
  params: new URLSearchParams(),
  fetchSetupStatus: vi.fn(),
  autoInstall: vi.fn(),
  autoLogin: vi.fn(),
}))

vi.mock('@/next/navigation', () => ({
  useRouter: () => ({ replace: mocks.replace }),
  useSearchParams: () => mocks.params,
  redirect: mocks.redirect,
}))
vi.mock('@/service/common', () => mocks)
vi.mock('@/service/system-features', () => ({
  systemFeaturesQueryOptions: () => ({ queryKey: ['features'], staleTime: Infinity, queryFn: vi.fn() }),
}))

function renderPage(enabled = true) {
  const client = new QueryClient()
  client.setQueryData(['features'], { ...defaultSystemFeatures, enable_auto_setup: enabled })
  return render(<QueryClientProvider client={client}><AutoSetup /></QueryClientProvider>)
}

describe('Automatic setup', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mocks.params.delete('redirect_url')
    mocks.fetchSetupStatus.mockResolvedValue({ step: 'finished' })
    mocks.autoInstall.mockResolvedValue({ result: 'success' })
    mocks.autoLogin.mockResolvedValue({ result: 'success' })
  })

  it('should install before signing in on the first visit', async () => {
    mocks.fetchSetupStatus.mockResolvedValue({ step: 'not_started' })
    renderPage()
    expect(screen.getByRole('status')).toBeInTheDocument()
    await waitFor(() => expect(mocks.replace).toHaveBeenCalledWith('/apps'))
    expect(mocks.autoInstall).toHaveBeenCalledBefore(mocks.autoLogin)
    expect(mocks.autoLogin).toHaveBeenCalledOnce()
  })

  it('should skip installation and return to the requested page', async () => {
    mocks.params.set('redirect_url', '/datasets')
    renderPage()
    await waitFor(() => expect(mocks.replace).toHaveBeenCalledWith('/datasets'))
    expect(mocks.autoInstall).not.toHaveBeenCalled()
  })

  it('should allow a retry after installation fails', async () => {
    mocks.fetchSetupStatus.mockResolvedValue({ step: 'not_started' })
    mocks.autoInstall.mockRejectedValueOnce(new Error('setup failed'))
    renderPage()
    expect(await screen.findByRole('alert')).toBeInTheDocument()
    expect(mocks.autoLogin).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button'))
    await waitFor(() => expect(mocks.replace).toHaveBeenCalledWith('/apps'))
    expect(mocks.autoInstall).toHaveBeenCalledTimes(2)
  })

  it('should return to sign-in when disabled', () => {
    expect(() => renderPage(false)).toThrow('NEXT_REDIRECT')
    expect(mocks.redirect).toHaveBeenCalledWith('/signin')
    expect(mocks.fetchSetupStatus).not.toHaveBeenCalled()
  })
})
