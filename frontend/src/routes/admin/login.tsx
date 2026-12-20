import { createFileRoute, Link, Navigate, useNavigate } from "@tanstack/react-router";
import { useState, type FormEvent } from "react";
import { ArrowLeft, ShieldCheck } from "lucide-react";
import { useAdminAuth } from "@/features/admin/auth";
import { useSettings } from "@/lib/settings";
import {
  AuthLayout,
  ErrorNote,
  Field,
  LangSwitch,
  PasswordField,
  SubmitButton,
} from "@/features/auth/login-ui";

export const Route = createFileRoute("/admin/login")({
  component: AdminLoginPage,
});

function AdminLoginPage() {
  const { isAuthenticated, login } = useAdminAuth();
  const { t } = useSettings();
  const navigate = useNavigate();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState(false);

  if (isAuthenticated) return <Navigate to="/admin/users" />;

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setIsLoading(true);
    setError(false);
    const result = await login(username, password);
    setIsLoading(false);

    if (!result.ok) {
      setError(true);
      return;
    }
    navigate({ to: "/admin/users" });
  };

  return (
    // Admin kirish sahifasi mavzudan qat'i nazar qora — oddiy kirish sahifasidan shu bilan ajraladi.
    <AuthLayout
      className="dark admin-zone"
      start={
        <Link
          to="/login"
          className="inline-flex h-8 max-w-full items-center gap-1.5 rounded-md px-2 text-[13px] text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/50"
        >
          <ArrowLeft className="h-3.5 w-3.5 shrink-0" />
          <span className="truncate">{t("goToMainSite")}</span>
        </Link>
      }
      end={<LangSwitch />}
      mark={
        <span className="grid h-14 w-14 place-items-center rounded-2xl border border-border bg-card">
          <ShieldCheck className="h-6 w-6" strokeWidth={1.5} />
        </span>
      }
      title={t("adminPanel")}
      subtitle={t("adminLoginSubtitle")}
    >
      <form onSubmit={onSubmit} className="space-y-4">
        {error && <ErrorNote>{t("loginFailed")}</ErrorNote>}
        <Field
          label={t("username")}
          name="username"
          autoComplete="username"
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          autoFocus
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          required
          disabled={isLoading}
        />
        <PasswordField
          label={t("password")}
          name="password"
          autoComplete="current-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
          disabled={isLoading}
        />
        <div className="pt-2">
          <SubmitButton loading={isLoading} />
        </div>
      </form>
    </AuthLayout>
  );
}
