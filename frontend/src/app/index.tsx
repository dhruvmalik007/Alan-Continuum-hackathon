import { Redirect } from 'expo-router';

import { useOnboardingStore } from '@/stores/onboarding';

export default function Index() {
  const completed = useOnboardingStore((state) => state.completed);

  return (
    <Redirect
      href={completed ? '/(app)/home' : '/(onboarding)/welcome'}
    />
  );
}
