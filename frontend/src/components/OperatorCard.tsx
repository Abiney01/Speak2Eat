import type { OperatorProvider, OperatorStatus } from "../api";
import { Badge, Button, Panel } from "./ui";

export interface OperatorCardProps {
  operator: OperatorStatus;
  isSelected?: boolean;
  isDisconnecting?: boolean;
  onConnect: (provider: OperatorProvider) => void;
  onDisconnect?: (provider: OperatorProvider) => void;
  onSelect?: (provider: OperatorProvider) => void;
}

export function OperatorCard({
  operator,
  isSelected = false,
  isDisconnecting = false,
  onConnect,
  onDisconnect,
  onSelect,
}: OperatorCardProps) {
  const statusText = operator.connected
    ? isSelected
      ? "Connected · Selected"
      : "Connected"
    : "Not connected";

  return (
    <Panel className="flex flex-col gap-4 p-5">
      <div className="flex items-start justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h2 className="text-xl font-semibold text-ink">{operator.label}</h2>
          <p className={operator.connected ? "text-sm font-medium text-ink" : "text-sm text-ink-soft"}>
            {statusText}
          </p>
        </div>
        <Badge variant="neutral">Practice mode</Badge>
      </div>

      <div className="flex flex-wrap items-center gap-3 pt-1">
        {operator.connected ? (
          <>
            {onSelect && (
              <Button
                variant={isSelected ? "secondary" : "primary"}
                onClick={() => onSelect(operator.provider)}
                disabled={isDisconnecting}
              >
                {isSelected ? `Continue with ${operator.label}` : `Use ${operator.label}`}
              </Button>
            )}
            {onDisconnect && (
              <Button
                variant="ghost"
                loading={isDisconnecting}
                onClick={() => onDisconnect(operator.provider)}
              >
                Disconnect
              </Button>
            )}
          </>
        ) : (
          <Button
            variant="primary"
            onClick={() => onConnect(operator.provider)}
          >
            Connect
          </Button>
        )}
      </div>
    </Panel>
  );
}
