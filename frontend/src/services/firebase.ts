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

export interface GoogleWorkspaceGrant {
  accessToken: string;
  email: string;
  displayName: string;
  expiresAt: number;
}

const DEFAULT_WORKSPACE_SCOPES = [
  'https://www.googleapis.com/auth/drive.readonly',
  'https://www.googleapis.com/auth/drive.file',
  'https://www.googleapis.com/auth/calendar.events',
  'https://www.googleapis.com/auth/userinfo.email',
];

interface GisTokenResponse {
  access_token?: string;
  expires_in?: number | string;
  error?: string;
  error_description?: string;
}

interface GisWindow extends Window {
  google?: {
    accounts?: {
      oauth2?: {
        initTokenClient: (cfg: {
          client_id: string;
          scope: string;
          prompt?: string;
          callback: (resp: GisTokenResponse) => void;
          error_callback?: (err: { type?: string; message?: string }) => void;
        }) => { requestAccessToken: (opts?: { prompt?: string }) => void };
      };
    };
  };
}

let gisScriptPromise: Promise<void> | null = null;

function loadGoogleIdentityScript(): Promise<void> {
  const win = window as GisWindow;
  if (win.google?.accounts?.oauth2) return Promise.resolve();
  if (gisScriptPromise) return gisScriptPromise;

  gisScriptPromise = new Promise<void>((resolve, reject) => {
    const existing = document.querySelector<HTMLScriptElement>('script[src="https://accounts.google.com/gsi/client"]');
    if (existing) {
      existing.addEventListener('load', () => resolve(), { once: true });
      existing.addEventListener('error', () => reject(new Error('Failed loading Google Identity Services.')), {
        once: true,
      });
      return;
    }
    const script = document.createElement('script');
    script.src = 'https://accounts.google.com/gsi/client';
    script.async = true;
    script.defer = true;
    script.onload = () => resolve();
    script.onerror = () => {
      gisScriptPromise = null;
      reject(new Error('Failed loading Google Identity Services script.'));
    };
    document.head.appendChild(script);
  });
  return gisScriptPromise;
}

export async function connectGoogleWorkspaceWithClientId(
  clientId: string,
  scopes: string[] = DEFAULT_WORKSPACE_SCOPES,
): Promise<GoogleWorkspaceGrant> {
  await loadGoogleIdentityScript();
  const win = window as GisWindow;
  const oauth2 = win.google?.accounts?.oauth2;
  if (!oauth2) {
    throw new Error('Google Identity Services OAuth client is unavailable.');
  }

  const mergedScopes = Array.from(new Set([...scopes, 'https://www.googleapis.com/auth/userinfo.email']));

  const tokenResp = await new Promise<GisTokenResponse>((resolve, reject) => {
    const tokenClient = oauth2.initTokenClient({
      client_id: clientId,
      scope: mergedScopes.join(' '),
      prompt: 'consent select_account',
      callback: (resp) => {
        if (resp.error || !resp.access_token) {
          reject(new Error(resp.error_description || resp.error || 'Google authorization was cancelled.'));
          return;
        }
        resolve(resp);
      },
      error_callback: (err) => {
        reject(new Error(err?.message || err?.type || 'Google popup closed or blocked.'));
      },
    });
    tokenClient.requestAccessToken({ prompt: 'consent select_account' });
  });

  const accessToken = tokenResp.access_token!;
  const expiresSec = Number(tokenResp.expires_in) || 3600;
  let email = '';
  let displayName = '';
  try {
    const infoResp = await fetch('https://www.googleapis.com/oauth2/v3/userinfo', {
      headers: { Authorization: `Bearer ${accessToken}` },
    });
    if (infoResp.ok) {
      const info = await infoResp.json();
      email = String(info.email || '');
      displayName = String(info.name || '');
    }
  } catch {
    // optional profile lookup failure does not block Drive/Calendar token usage
  }

  return {
    accessToken,
    email,
    displayName,
    expiresAt: Date.now() + Math.max(60, expiresSec - 120) * 1000,
  };
}

export async function connectGoogleWorkspace(
  serverConfig?: FirebaseWebConfig | null,
): Promise<GoogleWorkspaceGrant> {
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
  provider.addScope('https://www.googleapis.com/auth/drive.readonly');
  provider.addScope('https://www.googleapis.com/auth/drive.file');
  provider.addScope('https://www.googleapis.com/auth/calendar.events');
  provider.setCustomParameters({ prompt: 'consent select_account' });

  const result = await signInWithPopup(auth, provider);
  const credential = GoogleAuthProvider.credentialFromResult(result);
  const accessToken = credential?.accessToken;
  if (!accessToken) {
    throw new Error('Google did not return an OAuth access token for Drive and Calendar.');
  }
  return {
    accessToken,
    email: result.user.email || '',
    displayName: result.user.displayName || '',
    // Google OAuth access tokens typically live ~3600s; use 50 minutes safe TTL
    expiresAt: Date.now() + 50 * 60 * 1000,
  };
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
