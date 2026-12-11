'use client'

import { Button } from '@langgenius/dify-ui/button'
import { useSuspenseQuery } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import useDocumentTitle from '@/hooks/use-document-title'
import { redirect, useRouter, useSearchParams } from '@/next/navigation'
import { autoInstall, autoLogin, fetchSetupStatus } from '@/service/common'
import { systemFeaturesQueryOptions } from '@/service/system-features'
import { resolvePostLoginRedirect } from '../signin/utils/post-login-redirect'

const AutoSetupForm = () => {
  const { t } = useTranslation('login')
  useDocumentTitle(t('autoSetupTitle'))
  const router = useRouter()
  const searchParams = useSearchParams()
  const [phase, setPhase] = useState<'installing' | 'signing-in' | 'failed'>('installing')
  const started = useRef(false)

  const run = useCallback(async () => {
    try {
      const setup = await fetchSetupStatus()
      if (setup.step !== 'finished')
        await autoInstall()
      setPhase('signing-in')
      await autoLogin()
      const target = resolvePostLoginRedirect(searchParams)
      router.replace(target?.startsWith('/') && !/^\/[/\\]/.test(target) ? target : '/apps')
    }
    catch {
      setPhase('failed')
    }
  }, [router, searchParams])

  useEffect(() => {
    if (!started.current) {
      started.current = true
      void run()
    }
  }, [run])

  const retry = () => {
    setPhase('installing')
    void run()
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-background-default">
      <div className="w-full max-w-md p-6">
        <h1 className="title-4xl-semi-bold text-text-primary">{t('autoSetupTitle')}</h1>
        <p className="mt-1 text-sm text-text-secondary">{t('autoSetupDesc')}</p>
        <div className="mt-8">
          {phase === 'failed'
            ? (
                <>
                  <p role="alert" className="text-sm text-text-destructive">{t('autoSetupFailed')}</p>
                  <Button variant="primary" className="mt-4 w-full" onClick={retry}>{t('autoSetupRetry')}</Button>
                </>
              )
            : <p role="status">{phase === 'installing' ? t('autoSetupInstalling') : t('autoSetupSigningIn')}</p>}
        </div>
      </div>
    </main>
  )
}

export default function AutoSetup() {
  const { data: systemFeatures } = useSuspenseQuery(systemFeaturesQueryOptions())
  if (!systemFeatures.enable_auto_setup)
    redirect('/signin')
  return <AutoSetupForm />
}
