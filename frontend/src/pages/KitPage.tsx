import { useState } from "react";
import {
  Badge,
  Banner,
  Button,
  EmptyState,
  Field,
  IconButton,
  Money,
  Panel,
  Sheet,
  Skeleton,
  Spinner,
  Switch,
  TextInput,
} from "../components/ui";

function MicIcon() {
  return (
    <svg aria-hidden="true" viewBox="0 0 20 20" fill="none" className="h-5 w-5">
      <path
        d="M10 3a2.5 2.5 0 0 0-2.5 2.5v4a2.5 2.5 0 0 0 5 0v-4A2.5 2.5 0 0 0 10 3Z"
        stroke="currentColor"
        strokeWidth="1.75"
      />
      <path
        d="M5 9.5a5 5 0 0 0 10 0M10 14.5V17"
        stroke="currentColor"
        strokeWidth="1.75"
        strokeLinecap="round"
      />
    </svg>
  );
}

function KitShowcase({ themeLabel }: { themeLabel: string }) {
  const [inputValue, setInputValue] = useState("Paneer wrap");
  const [switchOn, setSwitchOn] = useState(true);
  const [switchOff, setSwitchOff] = useState(false);
  const [sheetOpen, setSheetOpen] = useState(false);

  return (
    <section className="bg-bg text-ink p-6 sm:p-8 rounded-panel border border-line space-y-8">
      <header className="flex items-center justify-between border-b border-line pb-4">
        <h2 className="text-2xl font-semibold">{themeLabel}</h2>
        <Badge variant="neutral">Dev kit</Badge>
      </header>

      <div className="space-y-3">
        <h3 className="text-lg font-semibold">Buttons</h3>
        <div className="flex flex-wrap items-center gap-3">
          <Button variant="primary">Primary</Button>
          <Button variant="secondary">Secondary</Button>
          <Button variant="ghost">Ghost</Button>
          <Button variant="go">Confirm order</Button>
          <Button variant="danger">Remove item</Button>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Button size="sm">Small</Button>
          <Button size="md">Medium</Button>
          <Button size="lg">Large</Button>
          <Button loading>Placing order</Button>
          <Button disabled>Disabled</Button>
        </div>
      </div>

      <div className="space-y-3">
        <h3 className="text-lg font-semibold">Icon buttons and spinners</h3>
        <div className="flex flex-wrap items-center gap-3">
          <IconButton aria-label="Start microphone" variant="primary" size="lg">
            <MicIcon />
          </IconButton>
          <IconButton aria-label="Secondary action" variant="secondary">
            <MicIcon />
          </IconButton>
          <IconButton aria-label="Ghost action" variant="ghost">
            <MicIcon />
          </IconButton>
          <IconButton aria-label="Danger action" variant="danger">
            <MicIcon />
          </IconButton>
          <IconButton aria-label="Loading action" loading>
            <MicIcon />
          </IconButton>
          <IconButton aria-label="Disabled action" disabled>
            <MicIcon />
          </IconButton>
          <Spinner size="sm" label="Small spinner" />
          <Spinner size="md" label="Medium spinner" />
          <Spinner size="lg" label="Large spinner" />
        </div>
      </div>

      <div className="space-y-3">
        <h3 className="text-lg font-semibold">Money</h3>
        <div className="flex flex-wrap items-center gap-6 text-lg font-medium">
          <Money amount={0} />
          <Money amount={140} />
          <Money amount={1250} />
          <Money amount={125000} />
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <Field label="Dish search" hint="Type a dish name or restaurant.">
          <TextInput
            value={inputValue}
            onChange={(e) => setInputValue(e.target.value)}
            placeholder="Search dishes"
          />
        </Field>
        <Field label="Delivery note" error="Delivery note is too long.">
          <TextInput defaultValue="Extra spicy" />
        </Field>
        <Field label="Disabled field" hint="Unavailable right now.">
          <TextInput defaultValue="Cash on delivery" disabled />
        </Field>
      </div>

      <div className="space-y-3">
        <h3 className="text-lg font-semibold">Switches</h3>
        <div className="flex flex-wrap items-center gap-6">
          <Switch
            checked={switchOn}
            onCheckedChange={setSwitchOn}
            label="Voice confirmations"
          />
          <Switch
            checked={switchOff}
            onCheckedChange={setSwitchOff}
            label="Save order history"
          />
          <Switch
            checked={false}
            onCheckedChange={() => {}}
            label="Disabled switch"
            disabled
          />
        </div>
      </div>

      <div className="space-y-3">
        <h3 className="text-lg font-semibold">Badges and banners</h3>
        <div className="flex flex-wrap items-center gap-3">
          <Badge variant="neutral">Neutral</Badge>
          <Badge variant="live">Listening</Badge>
          <Badge variant="alert">Cart changed</Badge>
        </div>
        <div className="space-y-3">
          <Banner
            variant="info"
            title="Practice mode"
            action={<Button variant="secondary" size="sm">Details</Button>}
          >
            Orders are not sent to Swiggy.
          </Banner>
          <Banner
            variant="alert"
            title="Cart changed"
            action={<Button variant="danger" size="sm">Review</Button>}
          >
            Your cart changed since I last read it out. Listen again, then confirm.
          </Banner>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <Panel className="space-y-3">
          <h3 className="text-lg font-semibold">Panel and skeleton</h3>
          <Skeleton label="Loading cart items" className="h-5 w-2/3" />
          <Skeleton className="h-4 w-full" />
          <Skeleton className="h-4 w-4/5" />
        </Panel>
        <Panel>
          <EmptyState
            title="Your cart is empty."
            description="Say what you feel like eating."
            action={<Button variant="secondary" size="sm">Browse history</Button>}
          />
        </Panel>
      </div>

      <div className="space-y-3">
        <h3 className="text-lg font-semibold">Sheet</h3>
        <Button variant="secondary" onClick={() => setSheetOpen(true)}>
          Open confirmation sheet
        </Button>
        <Sheet
          open={sheetOpen}
          onClose={() => setSheetOpen(false)}
          title="Confirm your order"
        >
          <div className="space-y-4">
            <p className="text-sm text-ink-soft">
              I read this out loud. Check it here too.
            </p>
            <div className="flex items-center justify-between border-t border-line pt-3 text-base font-semibold">
              <span>Total</span>
              <Money amount={340} />
            </div>
            <div className="flex flex-col sm:flex-row sm:justify-end gap-2 pt-2">
              <Button variant="ghost" onClick={() => setSheetOpen(false)}>
                Cancel
              </Button>
              <Button variant="go" onClick={() => setSheetOpen(false)}>
                Confirm order
              </Button>
            </div>
          </div>
        </Sheet>
      </div>
    </section>
  );
}

export function KitPage() {
  return (
    <main className="min-h-screen bg-bg text-ink px-4 py-8 sm:px-8">
      <div className="mx-auto max-w-6xl space-y-8">
        <header className="space-y-2">
          <h1 className="text-3xl font-semibold">Speak2Eat UI kit</h1>
          <p className="text-base text-ink-soft">
            Dev-only preview of all UI primitives in light and dark themes.
          </p>
        </header>

        <div data-theme="light">
          <KitShowcase themeLabel="Light theme" />
        </div>

        <div data-theme="dark">
          <KitShowcase themeLabel="Dark theme" />
        </div>
      </div>
    </main>
  );
}
