import { useEffect } from 'react';
import { Stack } from 'expo-router';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { StatusBar } from 'expo-status-bar';
import * as SplashScreen from 'expo-splash-screen';

import { useOnboardingStore } from '@/stores/onboarding';
import { useAuthStore } from '@/stores/auth';
import { colors } from '@/theme/tokens';

void SplashScreen.preventAutoHideAsync().catch(() => {});

export default function RootLayout() {
  const hydrate = useOnboardingStore((state) => state.hydrate);
  const hydrated = useOnboardingStore((state) => state.hydrated);
  const bootstrapAuth = useAuthStore((state) => state.bootstrap);

  useEffect(() => {
    void hydrate();
    void bootstrapAuth();
  }, [hydrate, bootstrapAuth]);

  useEffect(() => {
    if (hydrated) {
      void SplashScreen.hideAsync().catch(() => {});
    }
  }, [hydrated]);

  if (!hydrated) {
    return null;
  }

  return (
    <SafeAreaProvider>
      <StatusBar style="dark" />
      <Stack
        screenOptions={{
          headerShown: false,
          contentStyle: { backgroundColor: colors.ground },
        }}
      />
    </SafeAreaProvider>
  );
}
