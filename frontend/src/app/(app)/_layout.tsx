import { Redirect, Stack } from 'expo-router';

import { useOnboardingStore } from '@/stores/onboarding';
import { colors } from '@/theme/tokens';

export default function AppLayout() {
  const completed = useOnboardingStore((state) => state.completed);

  if (!completed) {
    return <Redirect href="/(onboarding)/welcome" />;
  }

  return (
    <Stack
      screenOptions={{
        headerShown: false,
        contentStyle: { backgroundColor: colors.ground },
        animation: 'slide_from_right',
      }}
    />
  );
}
