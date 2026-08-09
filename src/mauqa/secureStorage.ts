import * as SecureStore from 'expo-secure-store';
import { Platform } from 'react-native';

// -------------------------------------------------------------------
// expo-secure-store has no web implementation — calling it there throws
// "getValueWithKeyAsync is not a function". This wrapper picks the OS
// keychain (SecureStore) on native and localStorage on web, so callers
// don't need to know which platform they're on.
// -------------------------------------------------------------------

export async function setItemAsync(key: string, value: string): Promise<void> {
  if (Platform.OS === 'web') {
    localStorage.setItem(key, value);
    return;
  }
  await SecureStore.setItemAsync(key, value);
}

export async function getItemAsync(key: string): Promise<string | null> {
  if (Platform.OS === 'web') {
    return localStorage.getItem(key);
  }
  return SecureStore.getItemAsync(key);
}

export async function deleteItemAsync(key: string): Promise<void> {
  if (Platform.OS === 'web') {
    localStorage.removeItem(key);
    return;
  }
  await SecureStore.deleteItemAsync(key);
}
