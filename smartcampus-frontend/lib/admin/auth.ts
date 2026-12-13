import { useSyncExternalStore } from "react";
import { apiConfig } from "@/lib/config";
import type { Etablissement } from "@/types";

export type Role = "admin" | "candidat";

export interface SessionUser {
  id: string;
  email: string;
  nom: string;
  role: Role;
  etablissement: Etablissement | null;
}

export const ROLE_LABELS: Record<Role, string> = {
  admin: "Administrateur",
  candidat: "Candidat",
};

const SESSION_KEY = "smartcampus.auth.session.v1";
const TOKEN_KEY = "smartcampus.auth.token.v1";
const listeners = new Set<() => void>();
let cachedRaw: string | null | undefined;
let cachedUser: SessionUser | null = null;

interface BackendAuthResponse {
  access_token: string;
  user: BackendUser;
}

interface BackendUser {
  id: string;
  email: string;
  nom: string;
  prenom: string;
  role: Role;
}

function isBackendAuthResponse(value: unknown): value is BackendAuthResponse {
  if (!value || typeof value !== "object") return false;
  const response = value as Partial<BackendAuthResponse>;
  const user = response.user;
  return (
    typeof response.access_token === "string" &&
    !!user &&
    typeof user.id === "string" &&
    typeof user.email === "string" &&
    typeof user.nom === "string" &&
    typeof user.prenom === "string" &&
    (user.role === "admin" || user.role === "candidat")
  );
}

function isSessionUser(value: unknown): value is SessionUser {
  if (!value || typeof value !== "object") return false;
  const user = value as Partial<SessionUser>;
  return (
    typeof user.id === "string" &&
    typeof user.email === "string" &&
    typeof user.nom === "string" &&
    (user.role === "admin" || user.role === "candidat")
  );
}

function isBackendUser(value: unknown): value is BackendUser {
  if (!value || typeof value !== "object") return false;
  const user = value as Partial<BackendUser>;
  return (
    typeof user.id === "string" &&
    typeof user.email === "string" &&
    typeof user.nom === "string" &&
    typeof user.prenom === "string" &&
    (user.role === "admin" || user.role === "candidat")
  );
}

function getSnapshot(): SessionUser | null {
  try {
    const raw = sessionStorage.getItem(SESSION_KEY);
    if (raw !== cachedRaw) {
      cachedRaw = raw;
      const parsed: unknown = raw ? JSON.parse(raw) : null;
      cachedUser = isSessionUser(parsed) ? parsed : null;
    }
  } catch {
    cachedRaw = null;
    cachedUser = null;
  }
  return cachedUser;
}

function subscribe(callback: () => void) {
  listeners.add(callback);
  return () => listeners.delete(callback);
}

/** undefined means the browser session has not hydrated yet. */
export function useSession(): SessionUser | null | undefined {
  return useSyncExternalStore<SessionUser | null | undefined>(
    subscribe,
    getSnapshot,
    () => undefined,
  );
}

function storeSession(user: SessionUser, token: string): void {
  const raw = JSON.stringify(user);
  sessionStorage.setItem(SESSION_KEY, raw);
  sessionStorage.setItem(TOKEN_KEY, token);
  cachedRaw = raw;
  cachedUser = user;
  listeners.forEach((listener) => listener());
}

function userFromResponse(user: BackendUser): SessionUser {
  return {
    id: user.id,
    email: user.email,
    nom: `${user.prenom} ${user.nom}`.trim(),
    role: user.role,
    etablissement: null,
  };
}

async function authenticate(
  path: "/api/v1/auth/login" | "/api/v1/auth/register",
  payload: Record<string, string>,
): Promise<{ ok: true; user: SessionUser } | { ok: false; error: string }> {
  if (!apiConfig.isConfigured) {
    return {
      ok: false,
      error: "Le backend d’authentification n’est pas configuré.",
    };
  }

  let response: Response;
  try {
    response = await fetch(
      `${apiConfig.baseUrl.replace(/\/+$/, "")}${path}`,
      {
        method: "POST",
        headers: {
          Accept: "application/json",
          "Content-Type": "application/json",
        },
        body: JSON.stringify(payload),
      },
    );
  } catch {
    return {
      ok: false,
      error: "Impossible de joindre le backend. Vérifiez qu’il est démarré.",
    };
  }

  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }

  if (!response.ok) {
    if (response.status === 404) {
      return {
        ok: false,
        error:
          "Aucun compte n’a encore été créé avec cette adresse e-mail.",
      };
    }
    if (response.status === 401) {
      return {
        ok: false,
        error: extractApiError(body, "Mot de passe incorrect."),
      };
    }
    if (response.status === 409) {
      return {
        ok: false,
        error: "Un compte existe déjà avec cette adresse e-mail.",
      };
    }
    if (body && typeof body === "object") {
      const error = body as {
        error?: { message?: unknown };
        detail?: unknown;
      };
      const message =
        typeof error.error?.message === "string"
          ? error.error.message
          : typeof error.detail === "string"
            ? error.detail
            : null;
      if (message) return { ok: false, error: message };
    }
    return {
      ok: false,
      error: `La requête d’authentification a échoué (${response.status}).`,
    };
  }

  if (!isBackendAuthResponse(body)) {
    return {
      ok: false,
      error: "Réponse d’authentification invalide du backend.",
    };
  }

  const user = userFromResponse(body.user);
  try {
    storeSession(user, body.access_token);
  } catch {
    return {
      ok: false,
      error: "La session n’a pas pu être enregistrée dans ce navigateur.",
    };
  }
  return { ok: true, user };
}

export function loginSession(
  email: string,
  password: string,
): Promise<{ ok: true; user: SessionUser } | { ok: false; error: string }> {
  return authenticate("/api/v1/auth/login", {
    email: email.trim(),
    password,
  });
}

export function registerSession(input: {
  prenom: string;
  nom: string;
  email: string;
  password: string;
}): Promise<{ ok: true; user: SessionUser } | { ok: false; error: string }> {
  return authenticate("/api/v1/auth/register", {
    prenom: input.prenom.trim(),
    nom: input.nom.trim(),
    email: input.email.trim().toLowerCase(),
    password: input.password,
    langue_preferee: "fr",
  });
}

export function getAccessToken(): string | null {
  try {
    return sessionStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export async function verifySession(): Promise<SessionUser | null> {
  const token = getAccessToken();
  if (!token) {
    return null;
  }
  if (!apiConfig.isConfigured) {
    console.warn("La vérification de session est indisponible : backend non configuré.");
    return getSnapshot();
  }

  let response: Response;
  try {
    response = await fetch(
      `${apiConfig.baseUrl.replace(/\/+$/, "")}/api/v1/auth/me`,
      { headers: { Accept: "application/json", Authorization: `Bearer ${token}` } },
    );
  } catch (error) {
    console.warn("La vérification de session a échoué; la session locale est conservée.", error);
    return getSnapshot();
  }

  if (!response.ok) {
    if (response.status === 401 || response.status === 403) {
      logout();
      return null;
    }
    console.warn(
      `La vérification de session a échoué (${response.status}); la session locale est conservée.`,
    );
    return getSnapshot();
  }

  let body: unknown = null;
  try {
    body = await response.json();
  } catch (error) {
    console.warn("Réponse de vérification de session invalide; session locale conservée.", error);
    return getSnapshot();
  }
  if (!isBackendUser(body)) {
    console.warn("Réponse de vérification de session invalide; session locale conservée.");
    return getSnapshot();
  }

  const user = userFromResponse(body);
  const raw = JSON.stringify(user);
  try {
    if (sessionStorage.getItem(SESSION_KEY) !== raw) {
      sessionStorage.setItem(SESSION_KEY, raw);
      cachedRaw = raw;
      cachedUser = user;
      listeners.forEach((listener) => listener());
    }
  } catch {
    logout();
    return null;
  }
  return user;
}

export function logout(): void {
  try {
    sessionStorage.removeItem(SESSION_KEY);
    sessionStorage.removeItem(TOKEN_KEY);
  } catch {
    cachedRaw = undefined;
    cachedUser = null;
    listeners.forEach((listener) => listener());
    return;
  }
  cachedRaw = null;
  cachedUser = null;
  listeners.forEach((listener) => listener());
}

export function canAccess(
  user: SessionUser,
  etablissement: Etablissement,
): boolean {
  return user.role === "admin" && Boolean(etablissement);
}

function extractApiError(body: unknown, fallback: string): string {
  if (body && typeof body === "object") {
    const error = body as {
      error?: { message?: unknown };
      detail?: unknown;
    };
    if (typeof error.error?.message === "string") return error.error.message;
    if (typeof error.detail === "string") return error.detail;
  }
  return fallback;
}

export async function requestPasswordReset(
  email: string,
): Promise<
  | { ok: true; message: string; devResetUrl: string | null }
  | { ok: false; error: string; notFound?: boolean }
> {
  if (!apiConfig.isConfigured) {
    return {
      ok: false,
      error: "Le backend d’authentification n’est pas configuré.",
    };
  }

  let response: Response;
  try {
    response = await fetch(
      `${apiConfig.baseUrl.replace(/\/+$/, "")}/api/v1/auth/forgot-password`,
      {
        method: "POST",
        headers: {
          Accept: "application/json",
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ email: email.trim().toLowerCase() }),
      },
    );
  } catch {
    return {
      ok: false,
      error: "Impossible de joindre le backend. Vérifiez qu’il est démarré.",
    };
  }

  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }

  if (!response.ok) {
    return {
      ok: false,
      notFound: response.status === 404,
      error: extractApiError(
        body,
        response.status === 404
          ? "Aucun compte n’a encore été créé avec cette adresse e-mail."
          : `Impossible d’envoyer la demande (${response.status}).`,
      ),
    };
  }

  const data = body as {
    message?: string;
    dev_reset_url?: string | null;
  };
  return {
    ok: true,
    message:
      data.message ??
      "Si un compte est associé à cette adresse e-mail, un lien de réinitialisation vient d’être envoyé.",
    devResetUrl: data.dev_reset_url ?? null,
  };
}

export async function confirmPasswordReset(
  token: string,
  newPassword: string,
): Promise<{ ok: true; message: string } | { ok: false; error: string }> {
  if (!apiConfig.isConfigured) {
    return {
      ok: false,
      error: "Le backend d’authentification n’est pas configuré.",
    };
  }

  let response: Response;
  try {
    response = await fetch(
      `${apiConfig.baseUrl.replace(/\/+$/, "")}/api/v1/auth/reset-password`,
      {
        method: "POST",
        headers: {
          Accept: "application/json",
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ token: token.trim(), new_password: newPassword }),
      },
    );
  } catch {
    return {
      ok: false,
      error: "Impossible de joindre le backend. Vérifiez qu’il est démarré.",
    };
  }

  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }

  if (!response.ok) {
    return {
      ok: false,
      error: extractApiError(
        body,
        `Impossible de réinitialiser le mot de passe (${response.status}).`,
      ),
    };
  }

  const data = body as { message?: string };
  return {
    ok: true,
    message: data.message ?? "Votre mot de passe a été modifié avec succès.",
  };
}

export async function changePassword(
  currentPassword: string,
  newPassword: string,
): Promise<{ ok: true; message: string } | { ok: false; error: string }> {
  const token = getAccessToken();
  if (!apiConfig.isConfigured || !token) {
    return {
      ok: false,
      error: "Vous devez être connecté pour changer votre mot de passe.",
    };
  }

  let response: Response;
  try {
    response = await fetch(
      `${apiConfig.baseUrl.replace(/\/+$/, "")}/api/v1/auth/change-password`,
      {
        method: "POST",
        headers: {
          Accept: "application/json",
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          current_password: currentPassword,
          new_password: newPassword,
        }),
      },
    );
  } catch {
    return {
      ok: false,
      error: "Impossible de joindre le backend. Vérifiez qu’il est démarré.",
    };
  }

  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }

  if (!response.ok) {
    return {
      ok: false,
      error:
        response.status === 404
          ? "Cette route n’est pas disponible sur le backend actuellement démarré. Redémarrez ou reconstruisez le backend, puis réessayez."
          : extractApiError(
              body,
              `Impossible de changer le mot de passe (${response.status}).`,
            ),
    };
  }

  const data = body as { message?: string };
  return {
    ok: true,
    message: data.message ?? "Votre mot de passe a été modifié avec succès.",
  };
}
