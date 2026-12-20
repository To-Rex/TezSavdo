// /login va /admin/login sahifalari uchun umumiy qismlar.
import {
  useId,
  useState,
  type InputHTMLAttributes,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import { Eye, EyeOff, LoaderCircle, Moon, Sun } from "lucide-react";
import { LANGS, useSettings } from "@/lib/settings";
import { cn } from "@/lib/utils";

export const APP_NAME = "MX Nasiya Savdo";

type Translate = ReturnType<typeof useSettings>["t"];

/** Backend javobini (`{"detail": "..."}`) foydalanuvchi tilidagi xabarga aylantiradi. */
export function describeLoginError(raw: string | null | undefined, t: Translate): string {
  let detail = (raw ?? "").trim();
  try {
    const parsed = JSON.parse(detail);
    if (typeof parsed?.detail === "string") detail = parsed.detail;
  } catch {
    // JSON emas — matnning o'zi ishlatiladi
  }
  const text = detail.toLowerCase();
  // HTML xato sahifasi yoki juda uzun javob (masalan, proksi 502) foydalanuvchiga ko'rsatilmaydi.
  if (text.startsWith("<") || text.length > 200) return t("loginUnavailable");
  if (text.includes("incorrect username or password")) return t("loginFailed");
  if (text.includes("not active")) return t("accountInactive");
  if (text.includes("too many")) return t("tooManyAttempts");
  if (
    !text ||
    text.includes("internal server error") ||
    text.includes("failed to fetch") ||
    text.includes("networkerror") ||
    text.includes("load failed")
  ) {
    return t("loginUnavailable");
  }
  return detail;
}

const focusRing = "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/50";

/** Kirish sahifasi karkasi: yuqorida boshqaruv, o'rtada belgi + sarlavha + forma. */
export function AuthLayout({
  className,
  start,
  end,
  mark,
  title,
  subtitle,
  children,
}: {
  className?: string;
  start?: ReactNode;
  end?: ReactNode;
  mark: ReactNode;
  title: string;
  subtitle: string;
  children: ReactNode;
}) {
  return (
    <div className={cn("flex min-h-dvh flex-col bg-background text-foreground", className)}>
      <header className="flex h-16 shrink-0 items-center justify-between gap-3 px-4 sm:px-6">
        <div className="min-w-0">{start}</div>
        <div className="flex shrink-0 items-center gap-1">{end}</div>
      </header>

      <main className="flex flex-1 items-center justify-center px-5 pb-[7vh] pt-4">
        <div className="auth-in w-full max-w-[360px]">
          <div className="flex flex-col items-center text-center">
            {mark}
            <h1 className="mt-6 text-[26px] font-semibold leading-tight tracking-[-0.02em]">
              {title}
            </h1>
            <p className="mt-2 text-balance text-[15px] leading-snug text-muted-foreground">
              {subtitle}
            </p>
          </div>
          <div className="mt-8">{children}</div>
        </div>
      </main>

      <footer className="flex h-14 shrink-0 items-center justify-center px-5 text-xs text-muted-foreground">
        © {new Date().getFullYear()} {APP_NAME}
      </footer>
    </div>
  );
}

export function LangSwitch({ className }: { className?: string }) {
  const { lang, setLang, t } = useSettings();
  return (
    <div
      role="group"
      aria-label={t("language")}
      className={cn("flex items-center gap-0.5", className)}
    >
      {LANGS.map((l) => (
        <button
          key={l.code}
          type="button"
          title={l.label}
          aria-pressed={lang === l.code}
          onClick={() => setLang(l.code)}
          className={cn(
            "h-8 rounded-md px-2 text-xs font-medium uppercase tracking-wide transition-colors",
            focusRing,
            lang === l.code
              ? "bg-secondary text-foreground"
              : "text-muted-foreground hover:text-foreground",
          )}
        >
          {l.code}
        </button>
      ))}
    </div>
  );
}

export function ThemeToggle({ className }: { className?: string }) {
  const { theme, setTheme, t } = useSettings();
  const next = theme === "dark" ? "light" : "dark";
  return (
    <button
      type="button"
      onClick={() => setTheme(next)}
      title={`${t("theme")}: ${t(next)}`}
      aria-label={`${t("theme")}: ${t(next)}`}
      className={cn(
        "grid h-8 w-8 place-items-center rounded-md text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground",
        focusRing,
        className,
      )}
    >
      {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
    </button>
  );
}

// Telefonlarda 16px — iOS maydonga bosilganda sahifani kattalashtirib yubormasligi uchun.
const inputText = "text-base sm:text-[15px]";

type FieldProps = Omit<InputHTMLAttributes<HTMLInputElement>, "id"> & {
  label: string;
  trailing?: ReactNode;
  hint?: ReactNode;
  /** Yozilgan matndan keyin xira ko'rinadigan davom (masalan `@gmail.com`). */
  ghostSuffix?: string;
};

export function Field({ label, trailing, hint, ghostSuffix, className, ...props }: FieldProps) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="mb-1.5 block text-[13px] font-medium text-foreground/90">
        {label}
      </label>
      <div className="relative">
        <input
          id={id}
          className={cn(
            "auth-input h-11 w-full rounded-[10px] border border-input bg-card px-3.5 text-foreground outline-none transition-[border-color,box-shadow] duration-150 hover:border-foreground/25 focus:border-ring focus:ring-[3px] focus:ring-ring/15 disabled:cursor-not-allowed disabled:opacity-60",
            inputText,
            trailing && "pr-11",
            className,
          )}
          {...props}
        />
        {ghostSuffix && (
          <div
            aria-hidden
            className={cn(
              "pointer-events-none absolute inset-y-0 left-[15px] right-3.5 flex items-center overflow-hidden whitespace-pre",
              inputText,
            )}
          >
            <span className="invisible">{String(props.value ?? "")}</span>
            <span className="text-muted-foreground/60">{ghostSuffix}</span>
          </div>
        )}
        {trailing && <div className="absolute inset-y-0 right-1 flex items-center">{trailing}</div>}
      </div>
      {hint}
    </div>
  );
}

export function PasswordField({
  label,
  onKeyDown,
  onKeyUp,
  onBlur,
  ...props
}: Omit<FieldProps, "trailing" | "hint" | "type" | "ghostSuffix">) {
  const { t } = useSettings();
  const [visible, setVisible] = useState(false);
  const [capsLock, setCapsLock] = useState(false);
  const readCaps = (e: KeyboardEvent<HTMLInputElement>) =>
    setCapsLock(typeof e.getModifierState === "function" && e.getModifierState("CapsLock"));

  return (
    <Field
      label={label}
      type={visible ? "text" : "password"}
      onKeyDown={(e) => {
        readCaps(e);
        onKeyDown?.(e);
      }}
      onKeyUp={(e) => {
        readCaps(e);
        onKeyUp?.(e);
      }}
      onBlur={(e) => {
        setCapsLock(false);
        onBlur?.(e);
      }}
      trailing={
        <button
          type="button"
          tabIndex={-1}
          aria-pressed={visible}
          aria-label={visible ? t("hidePassword") : t("showPassword")}
          title={visible ? t("hidePassword") : t("showPassword")}
          onClick={() => setVisible((v) => !v)}
          className="grid h-9 w-9 place-items-center rounded-lg text-muted-foreground transition-colors hover:text-foreground"
        >
          {visible ? (
            <EyeOff className="h-[17px] w-[17px]" strokeWidth={1.75} />
          ) : (
            <Eye className="h-[17px] w-[17px]" strokeWidth={1.75} />
          )}
        </button>
      }
      hint={
        capsLock ? <p className="mt-1.5 text-xs text-muted-foreground">{t("capsLockOn")}</p> : null
      }
      {...props}
    />
  );
}

export function SubmitButton({ loading }: { loading: boolean }) {
  const { t } = useSettings();
  return (
    <button
      type="submit"
      disabled={loading}
      className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-[10px] bg-primary text-[15px] font-medium text-primary-foreground transition-[background-color,transform] duration-150 hover:bg-primary/90 active:scale-[0.99] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background disabled:cursor-progress disabled:opacity-70"
    >
      {loading && <LoaderCircle className="h-4 w-4 animate-spin" />}
      {loading ? t("signingIn") : t("signIn")}
    </button>
  );
}

export function ErrorNote({ children }: { children: ReactNode }) {
  return (
    <p
      role="alert"
      className="break-words rounded-[10px] bg-destructive/10 px-3.5 py-2.5 text-sm text-destructive"
    >
      {children}
    </p>
  );
}
