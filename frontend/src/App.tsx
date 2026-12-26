import { useCallback, useEffect, useRef, useState } from "react";
import { useQueryClient, type InfiniteData } from "@tanstack/react-query";
import type { OrderListResponse } from "./api";
import { AddressChip } from "./components/AddressChip";
import { AppShell } from "./components/AppShell";
import { CartPanel } from "./components/CartPanel";
import { MobileCartBar } from "./components/MobileCartBar";
import { OrderHistoryList } from "./components/OrderHistoryList";
import { PracticeBanner } from "./components/PracticeBanner";
import { UserMenu } from "./components/UserMenu";
import { VoicePanel } from "./components/VoicePanel";
import { Icon, Skeleton, useToast } from "./components/ui";
import { useAgentStatus } from "./hooks/useAgentStatus";
import {
  useCurrentUser,
  useDeleteAccount,
  useLogout,
} from "./hooks/useAuth";
import { useCart } from "./hooks/useCart";
import { useCheckout } from "./hooks/useCheckout";
import { useHeaderInsight } from "./hooks/useHeaderInsight";
import { useOperator } from "./hooks/useOperators";
import { ordersQueryKey } from "./hooks/useOrders";
import { useProfile } from "./hooks/useProfile";
import {
  VoiceSessionProvider,
  useVoiceSession,
} from "./hooks/useVoiceSession";
import { CheckoutPage } from "./pages/CheckoutPage";
import { HistoryPage } from "./pages/HistoryPage";
import { OperatorPage } from "./pages/OperatorPage";
import { ProfilePage } from "./pages/ProfilePage";

function HomeSessionView({
  onSwitchOperator,
}: {
  onSwitchOperator: () => void;
}) {
  const { data: user } = useCurrentUser();
  const { data: profile } = useProfile();
  const { selectedOperator } = useOperator();
  const logoutMutation = useLogout();
  const deleteAccountMutation = useDeleteAccount();
  const queryClient = useQueryClient();
  const { disconnect, cancelOrderRedirect, registerOrderRedirectHandler } =
    useVoiceSession();
  const { showToast } = useToast();
  const { orderingMode, agentState, message: agentMessage } = useAgentStatus();
  const limitToastShownRef = useRef(false);

  useEffect(() => {
    if (agentState === "session_limit") {
      if (!limitToastShownRef.current) {
        limitToastShownRef.current = true;
        showToast(
          agentMessage || "Session limit crossed. Try again with a new session.",
        );
      }
    } else if (agentState !== null) {
      limitToastShownRef.current = false;
    }
  }, [agentState, agentMessage, showToast]);
  const cart = useCart();
  const {
    checkout,
    orderResult,
    isSending,
    requestCheckout,
    sendConfirm,
    sendCancel,
    removeItem,
    clearCheckout,
  } = useCheckout();
  const [pathname, setPathname] = useState(() => window.location.pathname);
  const pathnameRef = useRef(pathname);
  const [highlightState, setHighlightState] = useState<{
    active: boolean;
    previousTopOrderId: number | null;
    wasEmptyBefore: boolean;
  }>({ active: false, previousTopOrderId: null, wasEmptyBefore: false });
  const [pendingCheckoutNav, setPendingCheckoutNav] = useState(false);
  const headerInsightQuery = useHeaderInsight(
    user?.user_id ?? null,
    pathname === "/",
  );

  useEffect(() => {
    pathnameRef.current = pathname;
  }, [pathname]);

  useEffect(() => {
    const onPopState = () => {
      const next = window.location.pathname;
      if (pathnameRef.current === "/checkout" && next !== "/checkout") {
        cancelOrderRedirect();
      }
      if (pathnameRef.current === "/history" && next !== "/history") {
        setHighlightState({
          active: false,
          previousTopOrderId: null,
          wasEmptyBefore: false,
        });
      }
      setPathname(next);
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, [cancelOrderRedirect]);

  const navigate = useCallback(
    (to: "/" | "/checkout" | "/history" | "/profile") => {
      if (to !== "/history") {
        cancelOrderRedirect();
      }
      if (pathnameRef.current === "/history" && to !== "/history") {
        setHighlightState({
          active: false,
          previousTopOrderId: null,
          wasEmptyBefore: false,
        });
      }
      if (window.location.pathname !== to) {
        window.history.pushState({}, "", to);
      }
      setPathname(to);
    },
    [cancelOrderRedirect],
  );

  const openHomeFromPlaced = useCallback(
    (orderRef: string | null) => {
      const cached = queryClient.getQueryData<InfiniteData<OrderListResponse>>(
        ordersQueryKey(user?.user_id ?? null),
      );
      const firstPageItems = cached?.pages[0]?.items;
      const topId = firstPageItems?.[0]?.id ?? null;
      const wasEmptyBefore =
        cached !== undefined && (firstPageItems?.length ?? 0) === 0;
      clearCheckout();
      setHighlightState({
        active: orderRef !== null,
        previousTopOrderId: topId,
        wasEmptyBefore,
      });
      navigate("/");
    },
    [clearCheckout, navigate, queryClient, user?.user_id],
  );

  useEffect(() => {
    return registerOrderRedirectHandler((orderRef) => {
      if (pathnameRef.current !== "/checkout") return;
      openHomeFromPlaced(orderRef);
    });
  }, [openHomeFromPlaced, registerOrderRedirectHandler]);

  useEffect(() => {
    if (pendingCheckoutNav && (checkout || (orderResult?.conflicts?.length ?? 0) > 0)) {
      setPendingCheckoutNav(false);
      navigate("/checkout");
    }
  }, [pendingCheckoutNav, checkout, orderResult, navigate]);

  const handleCheckoutClick = useCallback(() => {
    if (checkout) {
      navigate("/checkout");
      return;
    }
    setPendingCheckoutNav(true);
    void requestCheckout();
  }, [checkout, navigate, requestCheckout]);

  const handleLogout = useCallback(async () => {
    disconnect();
    await logoutMutation.mutateAsync();
    showToast("Signed out.");
  }, [disconnect, logoutMutation, showToast]);

  const handleDeleteAccount = useCallback(
    async (password: string) => {
      await deleteAccountMutation.mutateAsync(password);
      disconnect();
      showToast("Account deleted.");
    },
    [deleteAccountMutation, disconnect, showToast],
  );

  const operatorLabel =
    selectedOperator?.provider === "ZOMATO"
      ? "Zomato"
      : selectedOperator?.provider === "SWIGGY"
        ? "Swiggy"
        : undefined;

  const headerRight =
    user && selectedOperator ? (
      <UserMenu
        displayName={profile?.name ?? user.email}
        email={user.email}
        operatorLabel={operatorLabel}
        isPracticeMode={
          orderingMode === "simulated" || selectedOperator.mode === "mock"
        }
        onProfile={() => navigate("/profile")}
        onHistory={() => navigate("/history")}
        onSwitchOperator={onSwitchOperator}
        onLogout={() => void handleLogout()}
        onDeleteAccount={handleDeleteAccount}
        isDeleting={deleteAccountMutation.isPending}
      />
    ) : (
      <span className="text-sm text-ink-soft">Voice preview</span>
    );

  if (pathname === "/profile") {
    return (
      <ProfilePage
        right={headerRight}
        onBack={() => navigate("/")}
        onNavigateHistory={() => navigate("/history")}
      />
    );
  }

  if (pathname === "/history") {
    return (
      <HistoryPage
        right={headerRight}
        highlightNewest={highlightState.active}
        previousTopOrderId={highlightState.previousTopOrderId}
        wasEmptyBefore={highlightState.wasEmptyBefore}
        onClearHighlight={() =>
          setHighlightState({
            active: false,
            previousTopOrderId: null,
            wasEmptyBefore: false,
          })
        }
        onBack={() => navigate("/")}
      />
    );
  }

  if (pathname === "/checkout") {
    return (
      <CheckoutPage
        cart={cart}
        checkout={checkout}
        orderResult={orderResult}
        isSending={isSending}
        isCheckoutOnly={agentState === "checkout_only"}
        onConfirm={sendConfirm}
        onCancel={async () => {
          const ok = await sendCancel();
          if (ok) showToast("Order cancelled.");
          return ok;
        }}
        onRemoveItem={removeItem}
        onBackToVoice={() => {
          cancelOrderRedirect();
          clearCheckout();
          navigate("/");
        }}
        onViewOrdersNow={() => {
          cancelOrderRedirect();
          openHomeFromPlaced(orderResult?.order_ref ?? null);
        }}
      />
    );
  }

  return (
    <AppShell
      banner={<PracticeBanner wide />}
      center={user ? <AddressChip /> : undefined}
      right={headerRight}
      userName={profile?.name}
      onLogoClick={() => navigate("/")}
      wide
      showInsight={Boolean(user)}
      insightCards={headerInsightQuery.data?.cards}
      insightLoading={headerInsightQuery.isLoading}
      insightError={headerInsightQuery.isError}
      footer={
        <div className="flex justify-center border-t border-line pt-4 pb-20 md:pb-0">
          <div className="flex max-w-2xl items-start gap-2 text-left text-sm text-ink-soft">
            <Icon size="sm" className="mt-0.5 shrink-0 text-ink-soft">
              <svg viewBox="0 0 20 20" fill="none">
                <path
                  d="M10 2.5 4 5v4.5c0 4 2.6 7.3 6 8.5 3.4-1.2 6-4.5 6-8.5V5l-6-2.5Z"
                  stroke="currentColor"
                  strokeWidth="1.5"
                  strokeLinejoin="round"
                />
              </svg>
            </Icon>
            <p>
              Privacy notice: hosted speech-to-text sends your voice to OpenAI
              during a session. Speak2Eat stores your account email,
              preferences, and orders until you delete them (transcripts are not
              stored by default). Use &ldquo;Delete my data&rdquo; above to
              erase all stored data at any time.
            </p>
          </div>
        </div>
      }
    >
      <div className="my-6 grid grid-cols-1 gap-8 sm:my-10 md:my-auto md:grid-cols-[55fr_45fr] lg:grid-cols-[68fr_32fr] md:items-center">
        <VoicePanel
          onReviewOrder={handleCheckoutClick}
          cartItemCount={cart?.items.length ?? 0}
        />
        <aside className="hidden flex-col gap-6 md:flex">
          <CartPanel cart={cart} onCheckout={handleCheckoutClick} />
          <OrderHistoryList
            compact
            onViewAll={() => navigate("/history")}
          />
        </aside>
      </div>
      <MobileCartBar cart={cart} onCheckout={handleCheckoutClick} />
    </AppShell>
  );
}

export function App() {
  useCurrentUser();
  useProfile();
  const { selectedOperator, isLoading: isOperatorLoading } = useOperator();
  const [showOperatorPicker, setShowOperatorPicker] = useState(false);

  if (isOperatorLoading) {
    return (
      <main className="min-h-screen bg-bg text-ink flex items-center justify-center px-4">
        <div className="w-full max-w-md space-y-3">
          <Skeleton label="Loading food apps" className="h-8 w-44" />
          <Skeleton className="h-44 w-full rounded-panel" />
        </div>
      </main>
    );
  }

  if (!selectedOperator || showOperatorPicker) {
    return (
      <OperatorPage
        onContinue={() => setShowOperatorPicker(false)}
        onBack={selectedOperator ? () => setShowOperatorPicker(false) : undefined}
      />
    );
  }

  return (
    <VoiceSessionProvider>
      <HomeSessionView
        onSwitchOperator={() => setShowOperatorPicker(true)}
      />
    </VoiceSessionProvider>
  );
}
