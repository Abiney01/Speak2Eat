import type { Room } from "livekit-client";
import { useAgentStatus } from "../hooks/useAgentStatus";
import { Banner, Icon } from "./ui";

interface PracticeBannerProps {
  room?: Room | null;
}

export function PracticeBanner({ room }: PracticeBannerProps) {
  const { orderingMode } = useAgentStatus(room);

  if (orderingMode !== "simulated") {
    return null;
  }

  return (
    <div className="mx-auto max-w-page px-4 pt-3 sm:px-8">
      <Banner
        variant="info"
        title="Practice mode"
        icon={
          <Icon size="sm">
            <svg viewBox="0 0 20 20" fill="none">
              <path
                d="M7.5 3.5h5M8.5 3.5v4.2l-3.7 6.2A1.5 1.5 0 0 0 6.1 16h7.8a1.5 1.5 0 0 0 1.3-2.1l-3.7-6.2V3.5"
                stroke="currentColor"
                strokeWidth="1.6"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
              <path
                d="M6.4 12.2h7.2"
                stroke="currentColor"
                strokeWidth="1.5"
                strokeLinecap="round"
              />
            </svg>
          </Icon>
        }
      >
        You&apos;re ordering in a simulated environment. No real order will be
        placed.
      </Banner>
    </div>
  );
}
