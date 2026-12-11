'use client'
import { useSuspenseQuery } from '@tanstack/react-query'
import { redirect, useSearchParams } from '@/next/navigation'
import { systemFeaturesQueryOptions } from '@/service/system-features'
import NormalForm from './normal-form'
import OneMoreStep from './one-more-step'

const SignIn = () => {
  const searchParams = useSearchParams()
  const { data: systemFeatures } = useSuspenseQuery(systemFeaturesQueryOptions())
  if (systemFeatures.enable_auto_setup) {
    const target = searchParams.get('redirect_url')
    redirect(target ? `/auto-setup?redirect_url=${encodeURIComponent(target)}` : '/auto-setup')
  }
  const step = searchParams.get('step')

  if (step === 'next')
    return <OneMoreStep />
  return <NormalForm />
}

export default SignIn
