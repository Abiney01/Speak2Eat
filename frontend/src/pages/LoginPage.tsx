import { useRef, useState, type FormEvent } from "react";
import { ApiError } from "../api";
import {
  Banner,
  BrandMark,
  Button,
  EyeIcon,
  EyeOffIcon,
  Field,
  Icon,
  LockIcon,
  MailIcon,
  Panel,
  Tabs,
  TextInput,
  useToast,
} from "../components/ui";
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
  const [showPassword, setShowPassword] = useState(false);
  const [showForgotInfo, setShowForgotInfo] = useState(false);
  const [emailError, setEmailError] = useState<string | undefined>();
  const [passwordError, setPasswordError] = useState<string | undefined>();
  const [formError, setFormError] = useState<string | null>(null);

  const emailRef = useRef<HTMLInputElement>(null);
  const passwordRef = useRef<HTMLInputElement>(null);

  const loginMutation = useLogin();
  const registerMutation = useRegister();
  const { showToast } = useToast();

  const isSubmitting = loginMutation.isPending || registerMutation.isPending;

  function switchMode(nextMode: AuthMode) {
    setMode(nextMode);
    setEmailError(undefined);
    setPasswordError(undefined);
    setFormError(null);
    setShowForgotInfo(false);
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
        showToast("Signed in.");
      } else {
        await registerMutation.mutateAsync({ email: trimmedEmail, password });
        showToast("Account created.");
      }
      setPassword("");
    } catch (error) {
      setFormError(formatSubmitError(error, mode));
    }
  }

  return (
    <main className="flex min-h-screen items-center overflow-x-clip bg-bg px-4 py-6 text-ink sm:px-8">
      <div className="mx-auto grid w-full max-w-page grid-cols-1 items-center gap-10 md:grid-cols-2 lg:gap-16">
        <section className="flex flex-col items-start gap-6">
          <BrandMark size="lg" animated />
          <div className="space-y-3">
            <h1 className="text-3xl font-semibold tracking-tight text-ink sm:text-4xl">
              Order food with your voice
            </h1>
            <p className="max-w-md text-base text-ink-soft">
              A simple and hands-free way to find dishes, build your order and
              check out.
            </p>
          </div>
        </section>

        <Panel className="w-full max-w-md justify-self-center space-y-4 p-5 sm:p-6 md:justify-self-end">
          <Tabs
            aria-label="Account access"
            fullWidth
            value={mode}
            onValueChange={(id) => switchMode(id as AuthMode)}
            items={[
              { id: "login", label: "Sign in" },
              { id: "register", label: "Create account" },
            ]}
          />

          <div className="space-y-1">
            <h2 className="text-xl font-semibold tracking-tight text-ink">
              {mode === "login"
                ? "Sign in to Speak2Eat"
                : "Create your account"}
            </h2>
            <p className="text-sm text-ink-soft">
              {mode === "login"
                ? "Continue to your account"
                : "Get started with voice ordering"}
            </p>
          </div>

          {formError && <Banner variant="alert">{formError}</Banner>}

          <form
            onSubmit={(e) => void handleSubmit(e)}
            noValidate
            className="space-y-3.5"
          >
            <Field label="Email address" error={emailError}>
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
                className="border-line hover:border-line-strong/70 focus:border-line-strong focus-visible:outline-line-strong"
                leadingIcon={
                  <Icon size="sm">
                    <MailIcon />
                  </Icon>
                }
              />
            </Field>

            <Field
              label="Password"
              hint={`Minimum ${MIN_PASSWORD_LENGTH} characters`}
              error={passwordError}
            >
              <TextInput
                ref={passwordRef}
                type={showPassword ? "text" : "password"}
                autoComplete={
                  mode === "login" ? "current-password" : "new-password"
                }
                value={password}
                onChange={(e) => {
                  setPassword(e.target.value);
                  if (passwordError) setPasswordError(undefined);
                }}
                disabled={isSubmitting}
                className="border-line hover:border-line-strong/70 focus:border-line-strong focus-visible:outline-line-strong"
                leadingIcon={
                  <Icon size="sm">
                    <LockIcon />
                  </Icon>
                }
                trailing={
                  <button
                    type="button"
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    aria-pressed={showPassword}
                    onClick={() => setShowPassword((prev) => !prev)}
                    className="inline-flex min-h-11 min-w-11 cursor-pointer items-center justify-center rounded-field text-ink-soft transition-colors motion-reduce:transition-none hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-line-strong"
                  >
                    <Icon size="sm">
                      {showPassword ? <EyeOffIcon /> : <EyeIcon />}
                    </Icon>
                  </button>
                }
              />
            </Field>

            <Button
              type="submit"
              variant="primary"
              size="lg"
              loading={isSubmitting}
              className="w-full focus-visible:outline-line-strong"
            >
              {mode === "login" ? "Sign in" : "Create account"}
            </Button>
          </form>

          {mode === "login" && (
            <div className="flex flex-col items-center gap-2">
              <button
                type="button"
                onClick={() => setShowForgotInfo((prev) => !prev)}
                className="min-h-11 cursor-pointer rounded-field px-3 text-sm font-medium text-ink-soft underline-offset-4 hover:text-ink hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-line-strong"
              >
                Forgot password?
              </button>
              {showForgotInfo && (
                <Banner variant="info" className="w-full">
                  Password reset isn&apos;t available yet.
                </Banner>
              )}
            </div>
          )}
        </Panel>
      </div>
    </main>
  );
}
