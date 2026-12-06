import type { Room } from "livekit-client";
import { useAgentStatus } from "../hooks/useAgentStatus";
import { Banner } from "./ui";

export interface PracticeBannerProps {
  room?: Room | null;
}

export function PracticeBanner({ room }: PracticeBannerProps) {
  const { orderingMode } = useAgentStatus(room);

  if (orderingMode === "live") {
    return null;
  }

  const copy =
    orderingMode === "simulated"
      ? "Practice mode: orders are simulated, nothing is sent to Swiggy"
      : "Practice mode: orders can't be placed";

  return (
    <div className="mx-auto max-w-page px-4 pt-3 sm:px-8">
      <Banner variant="alert">{copy}</Banner>
    </div>
  );
}
