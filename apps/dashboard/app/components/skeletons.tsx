import { Skeleton } from "./ui/skeleton";

/** Baru terlihat setelah 150 ms, supaya halaman yang cepat dimuat tidak berkedip. */
function Pending({ children }: { children: React.ReactNode }) {
  return (
    <div
      role="status"
      className="animate-in fade-in fill-mode-backwards delay-150"
    >
      <span className="sr-only">Memuat halaman</span>
      <Skeleton className="mb-8 h-9 w-48" />
      {children}
    </div>
  );
}

function ListPending() {
  return (
    <Pending>
      {[0, 1, 2, 3].map((row) => (
        <div key={row} className="flex gap-4 border-b py-5">
          <Skeleton className="h-8 w-11" />
          <div className="grid flex-1 gap-2">
            <Skeleton className="h-5 w-32" />
            <Skeleton className="h-5 w-full max-w-lg" />
          </div>
        </div>
      ))}
    </Pending>
  );
}

function ConversationPending() {
  return (
    <Pending>
      <Skeleton className="mb-8 h-32 w-full" />
      <Skeleton className="mb-4 h-16 w-3/5" />
      <Skeleton className="mb-4 ml-auto h-16 w-3/5" />
      <Skeleton className="h-16 w-2/5" />
    </Pending>
  );
}

function FormPending() {
  return (
    <Pending>
      <Skeleton className="mb-8 h-16 w-3/5" />
      <Skeleton className="mb-2 h-5 w-32" />
      <Skeleton className="mb-6 h-11 w-full" />
      <Skeleton className="mb-2 h-5 w-32" />
      <Skeleton className="h-32 w-full" />
    </Pending>
  );
}

export function PageSkeleton({ path }: { path: string }) {
  if (path.startsWith("/percakapan/")) return <ConversationPending />;
  if (path.startsWith("/pertanyaan/")) return <FormPending />;
  return <ListPending />;
}
