import { useRef, useState, type FormEvent } from "react";
import { ApiError } from "../api";
import { Banner, Button, Field, Panel, TextInput } from "../components/ui";
import { useLogin, useRegister } from "../hooks/useAuth";

type AuthMode = "login" | "register";

const MIN_PASSWORD_LENGTH = 10;
const MAX_PASSWORD_LENGTH = 128;

function isValidEmail(value: string): boolean {
  const trimmed = value.trim();
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmed);
}

function formatSubmitError(error: unknown, mode: AuthMode): string {
  if (error instanceof ApiError) {
    if (error.status === 429) {
      return "Too many attempts, try again in a minute.";
    }
    if (mode === "login" && (error.status === 400 || error.status === 401)) {
      return "Invalid email or password.";
    }
    if (mode === "register" && error.status === 409) {
      return "Unable to create account with those details.";
    }
    return error.message;
  }
  return mode === "login"
    ? "Invalid email or password."
    : "Unable to complete registration.";
}

export function LoginPage() {
  const [mode, setMode] = useState<AuthMode>("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [emailError, setEmailError] = useState<string | undefined>();
  const [passwordError, setPasswordError] = useState<string | undefined>();
  const [formError, setFormError] = useState<string | null>(null);

  const emailRef = useRef<HTMLInputElement>(null);
  const passwordRef = useRef<HTMLInputElement>(null);

  const loginMutation = useLogin();
  const registerMutation = useRegister();

  const isSubmitting = loginMutation.isPending || registerMutation.isPending;

  function switchMode(nextMode: AuthMode) {
    setMode(nextMode);
    setEmailError(undefined);
    setPasswordError(undefined);
    setFormError(null);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);

    const trimmedEmail = email.trim();
    let nextEmailError: string | undefined;
    let nextPasswordError: string | undefined;

    if (!trimmedEmail || !isValidEmail(trimmedEmail)) {
      nextEmailError = "Enter a valid email address.";
    }

    if (!password) {
      nextPasswordError = "Enter your password.";
    } else if (mode === "register" && password.length < MIN_PASSWORD_LENGTH) {
      nextPasswordError = `Password must be at least ${MIN_PASSWORD_LENGTH} characters.`;
    } else if (password.length > MAX_PASSWORD_LENGTH) {
      nextPasswordError = `Password must be ${MAX_PASSWORD_LENGTH} characters or fewer.`;
    }

    setEmailError(nextEmailError);
    setPasswordError(nextPasswordError);

    if (nextEmailError) {
      emailRef.current?.focus();
      return;
    }
    if (nextPasswordError) {
      passwordRef.current?.focus();
      return;
    }

    try {
      if (mode === "login") {
        await loginMutation.mutateAsync({ email: trimmedEmail, password });
      } else {
        await registerMutation.mutateAsync({ email: trimmedEmail, password });
      }
      setPassword("");
    } catch (error) {
      setFormError(formatSubmitError(error, mode));
    }
  }

  return (
    <main className="min-h-screen bg-bg text-ink flex items-center justify-center px-4 py-8">
      <div className="w-full max-w-md space-y-6">
        <header className="space-y-1">
          <h1 className="text-3xl font-semibold tracking-tight">Speak2Eat</h1>
          <p className="text-base text-ink-soft">
            Voice food ordering that remembers what you like.
          </p>
        </header>

        <Panel className="space-y-5">
          <div
            role="tablist"
            aria-label="Account access"
            className="grid grid-cols-2 gap-2 rounded-field bg-bg p-1 border border-line"
          >
            <button
              type="button"
              role="tab"
              aria-selected={mode === "login"}
              onClick={() => switchMode("login")}
              className={[
                "min-h-11 rounded-field px-3 text-sm font-medium transition-colors duration-150 ease-out cursor-pointer",
                "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink",
                mode === "login"
                  ? "bg-surface text-ink border border-line"
                  : "text-ink-soft hover:text-ink",
              ].join(" ")}
            >
              Sign in
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === "register"}
              onClick={() => switchMode("register")}
              className={[
                "min-h-11 rounded-field px-3 text-sm font-medium transition-colors duration-150 ease-out cursor-pointer",
                "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink",
                mode === "register"
                  ? "bg-surface text-ink border border-line"
                  : "text-ink-soft hover:text-ink",
              ].join(" ")}
            >
              Create account
            </button>
          </div>

          {formError && <Banner variant="alert">{formError}</Banner>}

          <form onSubmit={(e) => void handleSubmit(e)} noValidate className="space-y-4">
            <Field label="Email" error={emailError}>
              <TextInput
                ref={emailRef}
                type="email"
                autoComplete="email"
                value={email}
                onChange={(e) => {
                  setEmail(e.target.value);
                  if (emailError) setEmailError(undefined);
                }}
                placeholder="you@example.com"
                disabled={isSubmitting}
              />
            </Field>

            <Field
              label="Password"
              hint={`At least ${MIN_PASSWORD_LENGTH} characters.`}
              error={passwordError}
            >
              <TextInput
                ref={passwordRef}
                type="password"
                autoComplete={mode === "login" ? "current-password" : "new-password"}
                value={password}
                onChange={(e) => {
                  setPassword(e.target.value);
                  if (passwordError) setPasswordError(undefined);
                }}
                disabled={isSubmitting}
              />
            </Field>

            <Button
              type="submit"
              variant="primary"
              size="lg"
              loading={isSubmitting}
              className="w-full"
            >
              {mode === "login" ? "Sign in" : "Create account"}
            </Button>
          </form>
        </Panel>
      </div>
    </main>
  );
}
