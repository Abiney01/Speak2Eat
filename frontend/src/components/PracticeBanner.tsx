import type { Room } from "livekit-client";
import { useAgentStatus } from "../hooks/useAgentStatus";
import { Banner, FlaskIcon, Icon } from "./ui";

interface PracticeBannerProps {
  room?: Room | null;
  wide?: boolean;
}

export function PracticeBanner({ room, wide = false }: PracticeBannerProps) {
  const { orderingMode } = useAgentStatus(room);

  if (orderingMode !== "simulated") {
    return null;
  }

  return (
    <div
      className={
        wide
          ? "mx-auto max-w-page px-4 pt-3 sm:px-8 lg:w-[85%] lg:max-w-none lg:px-0"
          : "mx-auto max-w-page px-4 pt-3 sm:px-8"
      }
    >
      <Banner
        variant="info"
        title="Practice mode"
        icon={
          <Icon size="sm">
            <FlaskIcon />
          </Icon>
        }
      >
        You&apos;re ordering in a simulated environment. No real order will be
        placed.
      </Banner>
    </div>
  );
}
