import { Platform, Linking } from 'react-native';
import {
  getRecordingPermissionsAsync,
  requestRecordingPermissionsAsync,
} from 'expo-audio';
import * as Notifications from 'expo-notifications';

import type { PermissionState } from '@/types';

function toState(granted: boolean, status: string): PermissionState {
  if (granted) return 'granted';
  return status === 'undetermined' ? 'unknown' : 'denied';
}

export async function readMicrophonePermission(): Promise<PermissionState> {
  if (Platform.OS === 'web') return 'unavailable';
  try {
    const permission = await getRecordingPermissionsAsync();
    return toState(permission.granted, permission.status);
  } catch {
    return 'unknown';
  }
}

export async function requestMicrophonePermission(): Promise<PermissionState> {
  if (Platform.OS === 'web') return 'unavailable';
  try {
    const permission = await requestRecordingPermissionsAsync();
    return toState(permission.granted, permission.status);
  } catch {
    return 'denied';
  }
}

export async function readNotificationPermission(): Promise<PermissionState> {
  try {
    const permission = await Notifications.getPermissionsAsync();
    return toState(permission.granted, permission.status);
  } catch {
    return 'unknown';
  }
}

export async function requestNotificationPermission(): Promise<PermissionState> {
  try {
    const permission = await Notifications.requestPermissionsAsync();
    return toState(permission.granted, permission.status);
  } catch {
    return 'denied';
  }
}

export async function openAppSettings(): Promise<void> {
  if (Platform.OS === 'web') return;
  try {
    await Linking.openSettings();
  } catch {
    // The settings deep link is unavailable on some OEM builds. The screen still
    // tells the patient which permission to enable.
  }
}
