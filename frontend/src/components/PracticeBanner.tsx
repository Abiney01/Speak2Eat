import type { Room } from "livekit-client";
import { useAgentStatus } from "../hooks/useAgentStatus";
import { Banner } from "./ui";

export interface PracticeBannerProps {
  room?: Room | null;
}

export function PracticeBanner({ room }: PracticeBannerProps) {
  const { orderingEnabled } = useAgentStatus(room);

  if (orderingEnabled === true) {
    return null;
  }

  return (
    <div className="mx-auto max-w-page px-4 pt-3 sm:px-8">
      <Banner variant="alert">
        Practice mode. Orders are not sent to Swiggy.
      </Banner>
    </div>
  );
}
