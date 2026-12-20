import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";

type CompanyRel = {
  id: number;
  name: string;
  inn: string;
  base_url: string;
  asl_belgi_token: string;
};

type ManagerProfile = {
  id: number;
  username: string;
  email: string;
  first_name: string;
  last_name: string;
  phone_number: string;
  photo: string | null;
  user_type: string;
  company_rel: CompanyRel;
  created_at: string;
};

type User = {
  email: string;
  name: string;
  id: number;
  username: string;
  first_name: string;
  last_name: string;
  phone_number: string;
  photo: string | null;
  user_type: string;
  company_id: number;
  company_rel: CompanyRel;
  manager: ManagerProfile | null;
  manager_id: number | null;
  user_1c_id: number | null;
  user_1c_login: string;
  user_1c_password: string;
  created_at: string;
};

type AuthCtx = {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
  accessToken: string | null;
};

const Ctx = createContext<AuthCtx | null>(null);
const KEY = "distr.auth";

import { API } from "./api";
import { clearResourceCache } from "./resource-cache";

type LoginResponse = {
  id: number;
  access_token: string;
  expires_in: string;
  user_id: number;
  created_at: string;
  updated_at: string | null;
};

type ProfileResponse = {
  id: number;
  username: string;
  email: string;
  first_name: string;
  last_name: string;
  phone_number: string;
  photo: string | null;
  user_type: string;
  company_id: number;
  company_rel: CompanyRel;
  manager: ManagerProfile | null;
  manager_id: number | null;
  user_1c_id: number;
  user_1c_login: string;
  user_1c_password: string;
  created_at: string;
};

type StoredSession = {
  user: User;
  access_token: string;
  expires_in: string;
  user_id: number;
};

function profileToUser(p: ProfileResponse): User {
  return {
    ...p,
    name: `${p.first_name} ${p.last_name}`.trim() || p.username,
  };
}

async function fetchProfile(token: string): Promise<User> {
    const res = await fetch(API.profile, {
    headers: {
      accept: "application/json",
      Authorization: `Bearer ${token}`,
    },
  });
  if (!res.ok) throw new Error("Failed to fetch profile");
  const data: ProfileResponse = await res.json();
  return profileToUser(data);
}

/** Saqlangan sessiya (muddati o'tmagan bo'lsa). Brauzerdan tashqarida — null. */
function readStoredSession(): StoredSession | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(KEY);
    if (!raw) return null;
    const session: StoredSession = JSON.parse(raw);
    if (!session.access_token || new Date(session.expires_in) <= new Date()) {
      window.localStorage.removeItem(KEY);
      return null;
    }
    return session;
  } catch {
    try {
      window.localStorage.removeItem(KEY);
    } catch {
      // localStorage mavjud emas
    }
    return null;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  // Sessiya birinchi chizishdayoq o'qiladi: sahifa yangilanganda foydalanuvchi
  // /login ga otilib, keyin qaytarilmaydi — o'zi turgan sahifada qoladi.
  const [stored] = useState(readStoredSession);
  const [user, setUser] = useState<User | null>(() => (stored?.user?.id ? stored.user : null));
  const [accessToken, setAccessToken] = useState<string | null>(
    () => stored?.access_token ?? null,
  );
  const [loading, setLoading] = useState(() => !!stored && !stored.user?.id);
  // Joriy token: profil javobi kelguncha foydalanuvchi chiqib ketgan bo'lsa, javob e'tiborga olinmaydi.
  const tokenRef = useRef<string | null>(stored?.access_token ?? null);

  useEffect(() => {
    if (!stored) return;
    fetchProfile(stored.access_token)
      .then((u) => {
        if (tokenRef.current !== stored.access_token) return;
        const updated: StoredSession = { ...stored, user: u };
        window.localStorage.setItem(KEY, JSON.stringify(updated));
        // Profil o'zgarmagan bo'lsa obyekt almashtirilmaydi — aks holda `user` ga
        // bog'liq barcha sahifalar ma'lumotni ikkinchi marta yuklab olardi.
        setUser((prev) => (prev && JSON.stringify(prev) === JSON.stringify(u) ? prev : u));
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [stored]);

  const login = useCallback(async (email: string, password: string) => {
    const res = await fetch(API.login, {
      method: "POST",
      headers: { accept: "application/json", "Content-Type": "application/json" },
      body: JSON.stringify({ email, password, device_id: "web", firebase_token: "" }),
    });

    if (!res.ok) {
      const text = await res.text().catch(() => "");
      throw new Error(text || `Login failed (${res.status})`);
    }

    const data: LoginResponse = await res.json();
    tokenRef.current = data.access_token;
    setAccessToken(data.access_token);

    const u = await fetchProfile(data.access_token);
    const session: StoredSession = {
      user: u,
      access_token: data.access_token,
      expires_in: data.expires_in,
      user_id: data.user_id,
    };
    window.localStorage.setItem(KEY, JSON.stringify(session));
    setUser(u);
  }, []);

  const logout = useCallback(() => {
    window.localStorage.removeItem(KEY);
    tokenRef.current = null;
    clearResourceCache();
    setUser(null);
    setAccessToken(null);
  }, []);

  const value = useMemo(
    () => ({ user, login, logout, accessToken, loading }),
    [user, login, logout, accessToken, loading],
  );

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth() {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
