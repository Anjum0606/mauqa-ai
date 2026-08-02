import { Stack } from 'expo-router';
import { SafeAreaProvider } from 'react-native-safe-area-context';

// The chat screen draws its own header, so the router header stays hidden.
export default function RootLayout() {
  return (
    <SafeAreaProvider>
      <Stack screenOptions={{ headerShown: false }} />
    </SafeAreaProvider>
  );
}
