import { useEffect, useRef, useState } from "react";
import {
  Avatar,
  Badge,
  Banner,
  BrandMark,
  Button,
  Chip,
  EmptyState,
  Field,
  Icon,
  IconButton,
  IconTile,
  Money,
  PageHeader,
  Panel,
  PriceRow,
  QtyStepper,
  Select,
  Sheet,
  Skeleton,
  Spinner,
  Switch,
  Tabs,
  TextInput,
  useToast,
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

function SearchIcon() {
  return (
    <svg aria-hidden="true" viewBox="0 0 20 20" fill="none" className="h-4 w-4">
      <circle cx="9" cy="9" r="5.5" stroke="currentColor" strokeWidth="1.6" />
      <path
        d="M13.2 13.2 16.5 16.5"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
    </svg>
  );
}

function InfoIcon() {
  return (
    <svg aria-hidden="true" viewBox="0 0 20 20" fill="none" className="h-4 w-4">
      <circle cx="10" cy="10" r="7.5" stroke="currentColor" strokeWidth="1.6" />
      <path
        d="M10 9v4.5M10 6.5h.01"
        stroke="currentColor"
        strokeWidth="1.75"
        strokeLinecap="round"
      />
    </svg>
  );
}

function KitShowcase({ themeLabel }: { themeLabel: string }) {
  const [inputValue, setInputValue] = useState("Paneer wrap");
  const [showPassword, setShowPassword] = useState(false);
  const [switchOn, setSwitchOn] = useState(true);
  const [switchOff, setSwitchOff] = useState(false);
  const [sheetOpen, setSheetOpen] = useState(false);
  const [activeTab, setActiveTab] = useState("cart");
  const [cuisine, setCuisine] = useState("north-indian");
  const [selectedChip, setSelectedChip] = useState(true);
  const [chips, setChips] = useState(["No onion", "Extra spicy"]);
  const [qty, setQty] = useState(2);
  const { showToast } = useToast();
  const seededToastRef = useRef(false);

  useEffect(() => {
    if (import.meta.env.DEV && !seededToastRef.current) {
      seededToastRef.current = true;
      showToast("Sample notification.");
    }
  }, [showToast]);

  return (
    <section className="bg-bg text-ink p-4 sm:p-8 rounded-panel border border-line space-y-8">
      <div className="space-y-8">
        <PageHeader
          onBack={() => {}}
          backLabel="Back to home"
          right={
            <div className="flex items-center gap-2">
              <Badge variant="neutral">{themeLabel}</Badge>
              <Avatar name="Abiney Yadav" />
            </div>
          }
        />

        <div className="flex flex-wrap items-center gap-4 border-b border-line pb-4">
          <BrandMark size="sm" />
          <BrandMark size="md" />
          <IconTile variant="tint" size="sm">
            <Icon size="sm">
              <MicIcon />
            </Icon>
          </IconTile>
          <IconTile variant="surface" size="md">
            <Icon size="md">
              <SearchIcon />
            </Icon>
          </IconTile>
          <IconTile variant="alert" size="md">
            <Icon size="md">
              <InfoIcon />
            </Icon>
          </IconTile>
        </div>

        <div className="space-y-3">
          <h3 className="text-lg font-semibold">Tabs and chips</h3>
          <div className="flex flex-wrap items-center gap-4">
            <Tabs
              aria-label={`${themeLabel} sections`}
              value={activeTab}
              onValueChange={setActiveTab}
              items={[
                { id: "cart", label: "Cart", badge: <Badge variant="tint">2</Badge> },
                { id: "history", label: "History" },
                { id: "profile", label: "Profile" },
              ]}
            />
          </div>
          <div className="flex flex-wrap items-center gap-2.5">
            <Chip
              selected={selectedChip}
              onSelect={() => setSelectedChip((prev) => !prev)}
            >
              Vegetarian
            </Chip>
            <Chip selected={false} onSelect={() => {}}>
              South Indian
            </Chip>
            {chips.map((label) => (
              <Chip
                key={label}
                onRemove={() =>
                  setChips((prev) => prev.filter((item) => item !== label))
                }
              >
                {label}
              </Chip>
            ))}
            {import.meta.env.DEV && (
              <Chip
                selected={selectedChip}
                onSelect={() => setSelectedChip((prev) => !prev)}
                onRemove={() => {}}
              >
                Hyderabadi
              </Chip>
            )}
          </div>
        </div>

        <div className="space-y-3">
          <h3 className="text-lg font-semibold">Buttons</h3>
          <div className="flex flex-wrap items-center gap-3">
            <Button variant="primary">Primary</Button>
            <Button variant="tint">Tint</Button>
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
          <h3 className="text-lg font-semibold">Money, stepper, and price rows</h3>
          <Panel className="max-w-md space-y-3">
            <div className="flex items-center justify-between gap-3">
              <span className="text-sm font-medium text-ink">Paneer tikka wrap</span>
              <QtyStepper qty={qty} itemName="Paneer tikka wrap" onChangeQty={setQty} />
            </div>
            <div className="flex items-center justify-between gap-3">
              <span className="text-sm font-medium text-ink">Read-only item</span>
              <QtyStepper qty={1} itemName="Read-only item" />
            </div>
            <div className="border-t border-line pt-3 space-y-1.5">
              <PriceRow label="Subtotal" amount={290} />
              <PriceRow label="Delivery fee" amount={50} />
              <PriceRow label="Total" amount={340} emphasis />
            </div>
          </Panel>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
          <Field label="Dish search" hint="Type a dish name or restaurant.">
            <TextInput
              value={inputValue}
              onChange={(e) => setInputValue(e.target.value)}
              leadingIcon={<SearchIcon />}
              placeholder="Search dishes"
            />
          </Field>
          <Field label="Password" hint="Trailing slot example.">
            <TextInput
              type={showPassword ? "text" : "password"}
              defaultValue="secret-passphrase"
              trailing={
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => setShowPassword((prev) => !prev)}
                >
                  {showPassword ? "Hide" : "Show"}
                </Button>
              }
            />
          </Field>
          <Field label="Cuisine" hint="Styled native select.">
            <Select
              value={cuisine}
              onChange={(e) => setCuisine(e.target.value)}
              leadingIcon={<SearchIcon />}
            >
              <option value="north-indian">North Indian</option>
              <option value="south-indian">South Indian</option>
              <option value="coastal">Coastal</option>
            </Select>
          </Field>
          <Field label="Delivery note" error="Delivery note is too long.">
            <TextInput defaultValue="Extra spicy" />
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
            <Badge variant="tint">2 items</Badge>
            <Badge variant="practice">Practice</Badge>
            <Badge variant="live">Listening</Badge>
            <Badge variant="alert">Cart changed</Badge>
          </div>
          <div className="space-y-3">
            <Banner
              variant="info"
              icon={<InfoIcon />}
              title="Practice mode"
              action={
                <Button variant="secondary" size="sm">
                  Details
                </Button>
              }
            >
              Orders are simulated, nothing is sent to Swiggy.
            </Banner>
            <Banner
              variant="alert"
              icon={<InfoIcon />}
              title="Cart changed"
              action={
                <Button variant="danger" size="sm">
                  Review
                </Button>
              }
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
              icon={<SearchIcon />}
              title="Your cart is empty."
              description="Say what you feel like eating."
              action={
                <Button variant="secondary" size="sm">
                  Browse history
                </Button>
              }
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
            Dev-only preview of all UI primitives.
          </p>
        </header>

        <KitShowcase themeLabel="Light theme" />
      </div>
    </main>
  );
}
