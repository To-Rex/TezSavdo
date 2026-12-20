import { createFileRoute, useNavigate, useRouter } from "@tanstack/react-router";
import { useEffect, useState, type FormEvent } from "react";
import { useAuth } from "@/lib/auth";
import { useSettings } from "@/lib/settings";
import {
  APP_NAME,
  AuthLayout,
  ErrorNote,
  Field,
  LangSwitch,
  PasswordField,
  SubmitButton,
  ThemeToggle,
  describeLoginError,
} from "@/features/auth/login-ui";

export const Route = createFileRoute("/login")({
  component: LoginPage,
});

function LoginPage() {
  const { user, login } = useAuth();
  const { t } = useSettings();
  const navigate = useNavigate();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (user) navigate({ to: "/dashboard" });
  }, [user, navigate]);

  // Foydalanuvchi login-parol yozayotgan paytda bosh sahifa kodi oldindan
  // yuklab qo'yiladi — "Kirish" bosilgach sahifa kutmasdan ochiladi.
  useEffect(() => {
    const timer = window.setTimeout(() => {
      router.preloadRoute({ to: "/dashboard" }).catch(() => {});
    }, 600);
    return () => window.clearTimeout(timer);
  }, [router]);

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!email || !password) return;
    setLoading(true);
    setError(null);
    const loginEmail = email.includes("@") ? email : `${email}@gmail.com`;
    try {
      await login(loginEmail, password);
      navigate({ to: "/dashboard" });
    } catch (err) {
      setError((err instanceof Error && err.message) || "Login failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <AuthLayout
      end={
        <>
          <LangSwitch />
          <ThemeToggle />
        </>
      }
      mark={
        <img
          src="/logo.png"
          alt={APP_NAME}
          width={56}
          height={56}
          className="h-14 w-14 select-none [filter:drop-shadow(0_1px_2px_rgb(0_0_0/0.1))_drop-shadow(0_4px_8px_rgb(0_0_0/0.05))] dark:[filter:none]"
        />
      }
      title={t("welcomeBack")}
      subtitle={t("signInSubtitle")}
    >
      <form onSubmit={onSubmit} className="space-y-4">
        {error && <ErrorNote>{describeLoginError(error, t)}</ErrorNote>}
        <Field
          label={t("loginOrEmail")}
          type="text"
          name="username"
          autoComplete="username"
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          autoFocus
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          required
          disabled={loading}
          ghostSuffix={email && !email.includes("@") ? "@gmail.com" : undefined}
        />
        <PasswordField
          label={t("password")}
          name="password"
          autoComplete="current-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
          disabled={loading}
        />
        <div className="pt-2">
          <SubmitButton loading={loading} />
        </div>
      </form>
    </AuthLayout>
  );
}
