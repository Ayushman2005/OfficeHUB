import type { FirebaseApp } from 'firebase/app';
import type { FirebaseWebConfig } from '@/types';

export function getEnvFirebaseConfig(): FirebaseWebConfig | null {
  const apiKey = import.meta.env.VITE_FIREBASE_API_KEY;
  const projectId = import.meta.env.VITE_FIREBASE_PROJECT_ID;
  if (!apiKey || !projectId) return null;
  return {
    apiKey,
    authDomain: import.meta.env.VITE_FIREBASE_AUTH_DOMAIN || `${projectId}.firebaseapp.com`,
    projectId,
    appId: import.meta.env.VITE_FIREBASE_APP_ID || '',
    storageBucket: import.meta.env.VITE_FIREBASE_STORAGE_BUCKET || '',
    messagingSenderId: import.meta.env.VITE_FIREBASE_MESSAGING_SENDER_ID || '',
  };
}

async function getOrInitFirebaseApp(config: FirebaseWebConfig): Promise<FirebaseApp> {
  const { getApp, getApps, initializeApp } = await import('firebase/app');
  if (getApps().length > 0) return getApp();
  return initializeApp(config);
}

export async function signInWithFirebaseGoogle(serverConfig?: FirebaseWebConfig | null): Promise<string> {
  const cfg = getEnvFirebaseConfig() || serverConfig || null;
  if (!cfg || !cfg.apiKey || !cfg.projectId) {
    throw new Error(
      'Firebase Google Sign-In is not configured yet. Set FIREBASE_PROJECT_ID and FIREBASE_API_KEY in .env.',
    );
  }

  const app = await getOrInitFirebaseApp(cfg);
  const { getAuth, GoogleAuthProvider, signInWithPopup } = await import('firebase/auth');
  const auth = getAuth(app);
  const provider = new GoogleAuthProvider();
  provider.setCustomParameters({ prompt: 'select_account' });

  const credential = await signInWithPopup(auth, provider);
  return await credential.user.getIdToken();
}

export async function signOutFirebaseIfInitialized(): Promise<void> {
  try {
    const { getApp, getApps } = await import('firebase/app');
    if (getApps().length === 0) return;
    const { getAuth, signOut } = await import('firebase/auth');
    await signOut(getAuth(getApp()));
  } catch {
    // ignore sign-out errors if Firebase was not signed in
  }
}
