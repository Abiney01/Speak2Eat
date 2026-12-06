import type { Room } from "livekit-client";
import { useAgentStatus } from "../hooks/useAgentStatus";
import { Banner } from "./ui";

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
      <Banner variant="info">
        Practice mode: orders are simulated, nothing is sent to Swiggy.
      </Banner>
    </div>
  );
}
